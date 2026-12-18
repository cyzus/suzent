"""Helpers for running non-interactive subprocesses safely on Windows and POSIX.

Why not plain ``subprocess.run(..., timeout=...)``?

1. Omitting ``stdin`` lets child processes inherit the backend's ``stdin``. When
   the backend is launched by the desktop app with a piped ``stdin`` and a
   reader thread blocked on it, Windows's named-pipe driver (``npfs.sys``)
   serializes handle queries against the pending read. Wrapper-based tools like
   Git for Windows (``cmd\\git.exe`` -> ``mingw64\\bin\\git.exe``) query
   ``stdin`` during CRT startup and deadlock at 0% CPU.
2. When ``subprocess.run(..., timeout=...)`` times out on Windows, CPython calls
   ``process.kill()`` — which terminates only the wrapper process, not any
   grandchild — and then calls ``process.communicate()`` **with no timeout**.
   If a grandchild still holds the write end of ``stdout``/``stderr``, the
   calling ``asyncio.to_thread`` worker thread blocks forever, eventually
   starving the entire default executor.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


def _kill_process_tree(proc: subprocess.Popen[Any]) -> None:
    """Terminate *proc* and its descendants so pipes close promptly on timeout."""
    if os.name == "nt" and proc.pid:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5.0,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass
    try:
        proc.kill()
    except OSError:
        pass


def run_non_interactive(
    cmd: Sequence[str],
    *,
    cwd: Path | str | None = None,
    timeout: float | None = None,
    env: Mapping[str, str] | None = None,
    text: bool = True,
    encoding: str | None = "utf-8",
    errors: str | None = "replace",
    creationflags: int | None = None,
    cleanup_timeout: float = 1.0,
) -> subprocess.CompletedProcess[Any]:
    """Run a non-interactive subprocess with ``stdin=DEVNULL`` and bounded
    process-tree cleanup on timeout.
    """
    if creationflags is None:
        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        )

    popen_kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd is not None else None,
        "env": dict(env) if env is not None else None,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": text,
        "creationflags": creationflags,
    }
    if text:
        popen_kwargs["encoding"] = encoding
        popen_kwargs["errors"] = errors

    argv = list(cmd)
    proc = subprocess.Popen(argv, **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _kill_process_tree(proc)
        # Drain with a bounded timeout instead of subprocess.run()'s unbounded
        # post-kill communicate(), which hangs forever on Windows if any
        # descendant still holds stdout/stderr open.
        try:
            out, err = proc.communicate(timeout=cleanup_timeout)
            exc.output = out
            exc.stderr = err
        except subprocess.TimeoutExpired:
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
            try:
                proc.wait(timeout=cleanup_timeout)
            except subprocess.TimeoutExpired:
                pass
        raise

    return subprocess.CompletedProcess(
        args=argv,
        returncode=proc.returncode,
        stdout=stdout,
        stderr=stderr,
    )
