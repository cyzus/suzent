from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import psutil
import pytest

from suzent.core import data_dir_lock
from suzent.core.data_dir_lock import DataDirInUse, DataDirLock


@pytest.fixture
def runtime_dir(tmp_path: Path) -> Path:
    return tmp_path / "runtime"


def _lock(runtime_dir: Path) -> DataDirLock:
    return DataDirLock(runtime_dir=runtime_dir, data_dir=runtime_dir.parent)


def _hold_in_subprocess(runtime_dir: Path) -> tuple[subprocess.Popen, int]:
    """A separate process that takes the lock, reports its PID, then waits.

    The PID comes from the holder itself: a venv's python.exe on Windows is a
    launcher that runs the real interpreter as its child.
    """
    script = textwrap.dedent(
        """
        import os
        import sys
        from pathlib import Path
        from suzent.core.data_dir_lock import DataDirLock

        runtime = Path(sys.argv[1])
        DataDirLock(runtime_dir=runtime, data_dir=runtime.parent).acquire()
        print(os.getpid(), flush=True)
        sys.stdin.read()
        """
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script, str(runtime_dir)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    return process, int(process.stdout.readline())


def _kill(process: subprocess.Popen, holder_pid: int) -> None:
    holder = psutil.Process(holder_pid)
    holder.kill()
    holder.wait(timeout=10)
    process.kill()
    process.wait()


def test_acquire_records_this_process_as_owner(runtime_dir):
    lock = _lock(runtime_dir)

    owner = lock.acquire()

    assert lock.held
    assert owner.pid == os.getpid()
    assert lock.read_owner() == owner
    lock.release()
    assert not lock.held
    assert lock.read_owner() is None


def test_second_lock_is_refused_and_names_the_holder(runtime_dir):
    first = _lock(runtime_dir)
    first.acquire()
    try:
        with pytest.raises(DataDirInUse) as refused:
            _lock(runtime_dir).acquire()
    finally:
        first.release()

    assert refused.value.owner is not None
    assert refused.value.owner.pid == os.getpid()
    message = str(refused.value)
    assert f"PID {os.getpid()}" in message
    assert str(runtime_dir.parent) in message


def test_lock_held_by_another_process_is_refused(runtime_dir):
    process, holder_pid = _hold_in_subprocess(runtime_dir)
    try:
        with pytest.raises(DataDirInUse) as refused:
            _lock(runtime_dir).acquire()
        assert refused.value.owner is not None
        assert refused.value.owner.pid == holder_pid
    finally:
        _kill(process, holder_pid)


def test_lock_of_a_killed_process_is_taken_over(runtime_dir):
    process, holder_pid = _hold_in_subprocess(runtime_dir)
    _kill(process, holder_pid)
    # The killed holder never cleaned up: its lock and owner files remain.
    assert (runtime_dir / data_dir_lock.LOCK_FILE_NAME).exists()
    assert (runtime_dir / data_dir_lock.OWNER_FILE_NAME).exists()

    lock = _lock(runtime_dir)
    owner = lock.acquire()

    assert owner.pid == os.getpid()
    assert lock.read_owner() == owner
    lock.release()


def test_acquire_waits_for_a_predecessor_that_is_exiting(runtime_dir):
    predecessor = _lock(runtime_dir)
    predecessor.acquire()
    threading.Timer(0.5, predecessor.release).start()

    started = time.monotonic()
    successor = _lock(runtime_dir)
    successor.acquire(wait_seconds=5.0)

    assert time.monotonic() - started >= 0.4
    successor.release()


def test_relaunch_releases_the_lock_before_the_successor_starts(
    runtime_dir, monkeypatch
):
    from suzent.core import run_resume

    monkeypatch.setattr(
        data_dir_lock, "DataDirLock", lambda: _lock(runtime_dir), raising=True
    )
    data_dir_lock.acquire_for_process(wait_seconds=0)
    seen: dict[str, bool] = {}

    def successor_starts(*_args):
        probe = _lock(runtime_dir)
        probe.acquire()
        seen["successor_got_lock"] = True
        probe.release()
        raise SystemExit(0)

    monkeypatch.delenv("SUZENT_RUN_MODE", raising=False)
    monkeypatch.delenv(run_resume.SUPERVISED_ENV, raising=False)
    # Windows spawns the successor while this process waits; POSIX execs it.
    monkeypatch.setattr(run_resume.subprocess, "call", successor_starts)
    monkeypatch.setattr(run_resume.os, "execv", successor_starts)

    with pytest.raises(SystemExit):
        run_resume.relaunch_backend(8123)

    assert seen == {"successor_got_lock": True}
    assert data_dir_lock._active is None


def test_supervised_restart_releases_the_lock_before_exiting(runtime_dir, monkeypatch):
    from suzent.core import run_resume

    monkeypatch.setattr(
        data_dir_lock, "DataDirLock", lambda: _lock(runtime_dir), raising=True
    )
    data_dir_lock.acquire_for_process(wait_seconds=0)
    monkeypatch.setenv(run_resume.SUPERVISED_ENV, "1")
    exits: list[int] = []

    def fake_exit(code: int) -> None:
        exits.append(code)
        raise SystemExit(code)

    monkeypatch.setattr(run_resume.os, "_exit", fake_exit)

    with pytest.raises(SystemExit):
        run_resume.relaunch_backend(8123)

    assert exits == [run_resume.RESTART_EXIT_CODE]
    successor = _lock(runtime_dir)
    successor.acquire()
    successor.release()


def test_refused_server_leaves_the_holders_log_alone(tmp_path):
    data_dir = tmp_path / "data"
    runtime_dir = data_dir / "runtime"
    runtime_dir.mkdir(parents=True)
    log_file = runtime_dir / "server.log"
    log_file.write_text("holder's log\n", encoding="utf-8")
    before = log_file.stat()
    holder = DataDirLock(runtime_dir=runtime_dir, data_dir=data_dir)
    holder.acquire()
    env = {
        **os.environ,
        "SUZENT_DATA_DIR": str(data_dir),
        "LOG_FILE": str(log_file),
        "SUZENT_PORT": "0",
        "SUZENT_RUN_MODE": "desktop-child",
    }
    try:
        refused = subprocess.run(
            [sys.executable, "-m", "suzent.server"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
    finally:
        holder.release()

    assert refused.returncode == data_dir_lock.DATA_DIR_IN_USE_EXIT_CODE
    assert f"PID {os.getpid()}" in refused.stderr
    assert log_file.read_text(encoding="utf-8") == "holder's log\n"
    assert log_file.stat().st_mtime_ns == before.st_mtime_ns
    assert sorted(path.name for path in runtime_dir.iterdir()) == [
        data_dir_lock.LOCK_FILE_NAME,
        "server.log",
    ]
    assert not (data_dir / "chats.db").exists()


def test_acquire_records_the_control_token_for_stop(runtime_dir, monkeypatch):
    monkeypatch.setenv(data_dir_lock.CONTROL_TOKEN_ENV, "secret-token")
    lock = _lock(runtime_dir)

    lock.acquire()
    try:
        control = lock.read_control()
        assert control == data_dir_lock.BackendControl(
            pid=os.getpid(), token="secret-token"
        )
    finally:
        lock.release()

    assert lock.read_control() is None


def test_acquire_without_a_token_drops_a_stale_one(runtime_dir, monkeypatch):
    monkeypatch.delenv(data_dir_lock.CONTROL_TOKEN_ENV, raising=False)
    runtime_dir.mkdir(parents=True)
    (runtime_dir / data_dir_lock.CONTROL_FILE_NAME).write_text(
        '{"pid": 1, "token": "old"}', encoding="utf-8"
    )
    lock = _lock(runtime_dir)

    lock.acquire()
    try:
        assert lock.read_control() is None
    finally:
        lock.release()
