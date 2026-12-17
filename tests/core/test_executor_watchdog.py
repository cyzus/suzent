import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from suzent.core import executor_watchdog


def test_reports_the_stack_that_pins_the_executor_and_its_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    warnings: list[str] = []
    reported = threading.Event()
    recovered = threading.Event()

    def warning(message: str, *args) -> None:
        text = message.format(*args)
        warnings.append(text)
        if "has not started" in text:
            reported.set()
        if "recovered" in text:
            recovered.set()

    monkeypatch.setattr(executor_watchdog.logger, "warning", warning)
    loop = asyncio.new_event_loop()
    loop.set_default_executor(
        ThreadPoolExecutor(max_workers=1, thread_name_prefix="asyncio")
    )
    runner = threading.Thread(target=loop.run_forever, daemon=True)
    runner.start()
    release = threading.Event()

    def pinned_by_a_stuck_call() -> None:
        release.wait(10)

    try:
        loop.call_soon_threadsafe(loop.run_in_executor, None, pinned_by_a_stuck_call)
        executor_watchdog.watch_default_executor(
            loop, stall_s=0.2, repeat_s=0.2, interval_s=0.05
        )
        assert reported.wait(5), "the stalled executor was never reported"
        release.set()
        assert recovered.wait(5), "the recovery was never reported"
    finally:
        release.set()
        loop.call_soon_threadsafe(loop.stop)
        runner.join(5)
        loop.close()

    stall = next(text for text in warnings if "has not started" in text)
    assert "1 worker(s)" in stall
    assert "pinned_by_a_stuck_call" in stall


def test_healthy_executor_stays_quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(
        executor_watchdog.logger,
        "warning",
        lambda message, *args: warnings.append(message),
    )
    loop = asyncio.new_event_loop()
    runner = threading.Thread(target=loop.run_forever, daemon=True)
    runner.start()
    try:
        executor_watchdog.watch_default_executor(
            loop, stall_s=0.5, repeat_s=0.5, interval_s=0.01
        )
        threading.Event().wait(0.5)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        runner.join(5)
        loop.close()

    assert warnings == []
