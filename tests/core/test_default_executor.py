"""The server's default executor must not keep a stopped event loop open."""

from __future__ import annotations

import asyncio
import threading
import time

from suzent.core.default_executor import (
    NonJoiningExecutor,
    install_non_joining_default_executor,
)


def test_asyncio_run_returns_without_waiting_for_a_busy_worker() -> None:
    release = threading.Event()
    started = threading.Event()

    def busy() -> None:
        started.set()
        release.wait(30)

    async def main() -> None:
        install_non_joining_default_executor(asyncio.get_running_loop())
        asyncio.get_running_loop().run_in_executor(None, busy)
        await asyncio.to_thread(started.wait, 5)

    try:
        began = time.monotonic()
        asyncio.run(main())
        assert time.monotonic() - began < 5
    finally:
        release.set()


def test_shutdown_drops_queued_jobs_even_when_asked_to_wait() -> None:
    ran: list[int] = []
    release = threading.Event()
    executor = NonJoiningExecutor(max_workers=1)
    try:
        executor.submit(release.wait, 30)
        queued = executor.submit(ran.append, 1)

        began = time.monotonic()
        executor.shutdown(wait=True)

        assert time.monotonic() - began < 5
        assert queued.cancelled()
    finally:
        release.set()
    assert ran == []


def test_workers_keep_the_asyncio_thread_name() -> None:
    names: list[str] = []

    async def main() -> None:
        install_non_joining_default_executor(asyncio.get_running_loop())
        await asyncio.to_thread(lambda: names.append(threading.current_thread().name))

    asyncio.run(main())

    assert names[0].startswith("asyncio_")
