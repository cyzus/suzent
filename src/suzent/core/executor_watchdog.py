"""Report what the default executor's workers are doing when it stops taking work.

Routes push blocking calls through ``asyncio.to_thread``. When every worker is
stuck, the event loop keeps turning, so the loop watchdog stays quiet, yet every
such route hangs. Probing the executor names the call that pinned the workers.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import traceback
from collections import Counter

from suzent.logger import get_logger

logger = get_logger(__name__)

# ThreadPoolExecutor names its workers "<prefix>_<n>", and asyncio's default
# executor uses the prefix "asyncio".
_WORKER_PREFIX = "asyncio_"
_MAX_STACKS = 5
_MAX_FRAMES = 15


def executor_worker_stacks() -> str:
    """The default executor workers' stacks, identical ones counted together."""
    frames = sys._current_frames()
    stacks: Counter[str] = Counter()
    for thread in threading.enumerate():
        if not thread.name.startswith(_WORKER_PREFIX):
            continue
        frame = frames.get(thread.ident) if thread.ident is not None else None
        if frame is None:
            continue
        stacks["".join(traceback.format_stack(frame)[-_MAX_FRAMES:])] += 1
    if not stacks:
        return "no executor workers found"
    workers = sum(stacks.values())
    parts = [f"{workers} worker(s), {len(stacks)} distinct stack(s)"]
    for stack, count in stacks.most_common(_MAX_STACKS):
        parts.append(f"--- {count} worker(s) at:\n{stack}")
    if len(stacks) > _MAX_STACKS:
        parts.append(f"--- {len(stacks) - _MAX_STACKS} more stack(s) omitted")
    return "\n".join(parts)


def watch_default_executor(
    loop: asyncio.AbstractEventLoop,
    stall_s: float = 20.0,
    repeat_s: float = 60.0,
    interval_s: float = 5.0,
) -> threading.Thread:
    """Start a thread that logs the workers' stacks while the executor is stuck."""

    def watch() -> None:
        while True:
            submitted = threading.Event()
            done = threading.Event()

            def submit() -> None:
                try:
                    loop.run_in_executor(None, done.set)
                except RuntimeError:
                    # The executor is shutting down with the server.
                    done.set()
                submitted.set()

            try:
                loop.call_soon_threadsafe(submit)
            except RuntimeError:
                return
            # A blocked loop is the loop watchdog's to report.
            if not submitted.wait(stall_s):
                continue
            started = time.monotonic()
            if not done.wait(stall_s):
                while True:
                    logger.warning(
                        "Default executor has not started queued work for {:.0f}s; "
                        "asyncio.to_thread callers are waiting. Workers:\n{}",
                        time.monotonic() - started,
                        executor_worker_stacks(),
                    )
                    if done.wait(repeat_s):
                        break
                logger.warning(
                    "Default executor recovered after {:.0f}s",
                    time.monotonic() - started,
                )
            time.sleep(interval_s)

    thread = threading.Thread(target=watch, name="executor-watchdog", daemon=True)
    thread.start()
    return thread
