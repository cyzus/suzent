import pytest

from suzent.core import run_resume
from suzent.service import runtime
from suzent.service.resource_guard import ResourceGuard


def test_resource_guard_requires_sustained_overage() -> None:
    guard = ResourceGuard(max_rss_bytes=100, consecutive_limit=3)

    assert guard.observe(101) is False
    assert guard.observe(150) is False
    assert guard.observe(99) is False
    assert guard.observe(101) is False
    assert guard.observe(101) is False
    assert guard.observe(101) is True


def test_resource_guard_remains_tripped_after_limit() -> None:
    guard = ResourceGuard(max_rss_bytes=100, consecutive_limit=1)

    assert guard.observe(101) is True
    assert guard.observe(102) is True


def test_resource_guard_limit_follows_the_first_sample() -> None:
    guard = ResourceGuard(consecutive_limit=1, floor_bytes=100)

    assert guard.observe(300) is False
    assert guard.max_rss_bytes == 600
    assert guard.observe(500) is False
    assert guard.observe(601) is True


def test_resource_guard_floor_covers_a_small_start() -> None:
    guard = ResourceGuard(consecutive_limit=1, floor_bytes=1000)

    assert guard.observe(10) is False
    assert guard.max_rss_bytes == 1000


def test_resource_guard_waits_for_running_turns() -> None:
    guard = ResourceGuard(max_rss_bytes=100, consecutive_limit=2)

    assert guard.observe(101, busy=True) is False
    assert guard.observe(101, busy=True) is False
    assert guard.observe(101) is True


def test_a_recycled_service_exits_for_its_supervisor_to_restart(monkeypatch) -> None:
    class Exited(Exception):
        pass

    def fake_exit(code: int) -> None:
        raise Exited(code)

    released: list[bool] = []
    monkeypatch.setenv("SUZENT_RUN_MODE", "service")
    monkeypatch.setattr(runtime, "release_active_lock", lambda: released.append(True))
    monkeypatch.setattr(run_resume.os, "_exit", fake_exit)

    with pytest.raises(Exited) as exited:
        run_resume.relaunch_backend(25314)

    assert exited.value.args == (run_resume.RESTART_EXIT_CODE,)
    assert run_resume.RESTART_EXIT_CODE == 75
    assert released == [True]
