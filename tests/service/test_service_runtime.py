import os
from types import SimpleNamespace

import pytest

from suzent.service import runtime


class _Lock:
    released = False

    def __init__(self, port: int):
        self.port = port

    def acquire(self):
        return SimpleNamespace(control_token="token", pid=123)

    def release(self) -> None:
        self.released = True


def test_watchdog_recycle_exits_with_failure_for_supervisor_restart(monkeypatch):
    lock = _Lock(25314)
    monkeypatch.setattr(runtime, "ServiceInstanceLock", lambda port: lock)

    def fake_run_module(*_args, **_kwargs) -> None:
        monkeypatch.setenv("SUZENT_SERVICE_RECYCLE", "1")

    monkeypatch.setattr(runtime.runpy, "run_module", fake_run_module)

    with pytest.raises(SystemExit) as exc:
        runtime.run_service()

    assert exc.value.code == 75
    assert lock.released is True


def test_normal_shutdown_returns_successfully(monkeypatch):
    lock = _Lock(25314)
    monkeypatch.setattr(runtime, "ServiceInstanceLock", lambda port: lock)
    monkeypatch.setattr(runtime.runpy, "run_module", lambda *_args, **_kwargs: None)
    monkeypatch.delenv("SUZENT_SERVICE_RECYCLE", raising=False)

    runtime.run_service()

    assert lock.released is True


def test_the_service_names_its_own_log_file(monkeypatch):
    # systemd sends stdout to the journal and the Windows supervisor discards
    # it, so the service cannot rely on its manager to produce the file the
    # console tails.
    monkeypatch.delenv("LOG_FILE", raising=False)
    lock = _Lock(25314)
    monkeypatch.setattr(runtime, "ServiceInstanceLock", lambda port: lock)
    monkeypatch.setattr(runtime.runpy, "run_module", lambda *_args, **_kwargs: None)

    runtime.run_service()

    assert os.environ["LOG_FILE"] == str(runtime.SERVICE_LOG_PATH)


def test_an_explicit_log_file_is_left_alone(monkeypatch, tmp_path):
    chosen = str(tmp_path / "elsewhere.log")
    monkeypatch.setenv("LOG_FILE", chosen)
    lock = _Lock(25314)
    monkeypatch.setattr(runtime, "ServiceInstanceLock", lambda port: lock)
    monkeypatch.setattr(runtime.runpy, "run_module", lambda *_args, **_kwargs: None)

    runtime.run_service()

    assert os.environ["LOG_FILE"] == chosen


def test_bundled_service_writes_no_bytecode(tmp_path):
    import subprocess
    import sys

    code = (
        "import sys, suzent.config.paths as p; "
        "p.bundled_resources_dir = lambda: p.Path('/app'); "
        "sys.dont_write_bytecode = False; "
        "import importlib, suzent.service.runtime as r; importlib.reload(r); "
        "print(sys.dont_write_bytecode)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip().endswith("True")
