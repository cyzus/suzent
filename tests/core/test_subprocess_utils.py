from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from suzent.core.subprocess_utils import run_non_interactive


def test_run_non_interactive_captures_stdout_and_sets_devnull() -> None:
    completed = run_non_interactive(
        [sys.executable, "-c", "import sys; print(sys.stdin.read() == '')"],
        timeout=5.0,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip() == "True"


def test_run_non_interactive_does_not_deadlock_on_blocked_stdin_pipe(
    tmp_path: Path,
) -> None:
    """Even if a thread is blocked reading an open pipe on stdin, child
    processes spawned via run_non_interactive must not inherit it or hang.
    """
    r_fd, w_fd = os.pipe()
    reader = threading.Thread(target=lambda: os.read(r_fd, 1), daemon=True)
    reader.start()
    time.sleep(0.05)

    try:
        t0 = time.monotonic()
        completed = run_non_interactive(
            ["git", "--version"],
            cwd=tmp_path,
            timeout=3.0,
        )
        elapsed = time.monotonic() - t0
        assert completed.returncode == 0
        assert "git version" in completed.stdout.lower()
        assert elapsed < 3.0
    finally:
        os.close(w_fd)
        reader.join(timeout=1.0)
        os.close(r_fd)


def test_run_non_interactive_timeout_kills_process_tree_and_returns_promptly() -> None:
    """A timed-out child that spawns a grandchild inheriting stdout/stderr must
    not wedge the calling thread in an unbounded post-kill communicate().
    """
    parent_code = (
        "import subprocess, sys, time\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "time.sleep(30)\n"
    )
    t0 = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_non_interactive(
            [sys.executable, "-c", parent_code],
            timeout=0.4,
            cleanup_timeout=1.0,
        )
    elapsed = time.monotonic() - t0
    assert elapsed < 8.0, f"timeout cleanup hung for {elapsed:.2f}s"
