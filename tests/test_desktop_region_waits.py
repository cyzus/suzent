import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from suzent.desktop.elements import (
    THUMB_HEIGHT,
    THUMB_WIDTH,
    CaptureRegion,
    DesktopFrame,
    ElementTable,
)
from suzent.desktop.session import DesktopSession

pytestmark = pytest.mark.asyncio


@pytest.fixture
def session():
    win = SimpleNamespace(pid=7, window_id=8, app_name="Test", title="Test")
    driver = SimpleNamespace(
        find_window=AsyncMock(return_value=win), observe=AsyncMock()
    )
    sess = DesktopSession(
        driver=driver,
        permission_mode_resolver=lambda _: None,
        denial_policy_resolver=lambda *a, **kw: None,
    )
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    sess.store.latest_table = ElementTable(
        "initial", 1, 7, 8, "Test", "Test", region, {}
    )
    return sess


@pytest.mark.parametrize(
    "line",
    [
        "wait_stable 0 0 0 100",
        "wait_change -1 0 1 2",
        "wait_change 1 2 3 1001",
        "wait_change 0 0 1 1 5001",
        "wait_stable 0 0 1 1 200 200",
        "wait_change 0 0 1 1\npress enter",
        "wait_change 0 0 1 1 200 100",
    ],
)
async def test_invalid_before_dispatch(session, line):
    assert (await session.execute_lines(line)).startswith("invalid_argument:")
    session.driver.find_window.assert_not_awaited()
    session.driver.observe.assert_not_awaited()


@pytest.mark.parametrize(
    "verb, pid, expected",
    [
        ("wait_change", 7, "ok:"),
        ("wait_stable", 7, "ok:"),
        ("wait_stable", 9, "timeout:"),
        ("wait_change", 9, "timeout:"),
    ],
)
async def test_scoped_samples(session, verb, pid, expected):
    table = session.store.latest_table
    session.store.exposed_table = table

    async def observe(store, **kw):
        assert store is not session.store
        assert kw["window_id"] == 8 and not kw["full_desktop_frame"]
        seq = session.driver.observe.await_count
        half = THUMB_WIDTH * THUMB_HEIGHT // 2
        pixels = bytes(half) + bytes([255 * (seq % 2)]) * half
        return DesktopFrame(
            seq, b"jpg", table.region, time.monotonic(), pixels, pid, 8
        ), table

    session.driver.observe.side_effect = observe
    line = (
        "wait_change 0 500 1000 1000 400"
        if verb == "wait_change"
        else "wait_stable 0 0 1000 500 400 75"
    )
    assert (await session.execute_lines(line)).startswith(expected)
    assert session.store.exposed_table is table
    assert session.store.latest_frame is None


async def test_observation_denied(session):
    session._denial_policy_resolver = lambda _, action, args: (
        "blocked" if action == "observe" else None
    )
    assert (await session.execute_lines("wait_change 0 0 500 500")).startswith(
        "denied:"
    )
    session.driver.observe.assert_not_awaited()


async def test_abort_busy_cleanup(session):
    entered = asyncio.Event()

    async def blocked(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    session.driver.observe.side_effect = blocked
    task = asyncio.create_task(session.execute_lines("wait_change 0 0 500 500 5000"))
    await asyncio.wait_for(entered.wait(), 1)
    assert session.reactive_owner is task and session.reactive_status == "wait_change"
    assert (await session.execute_lines("press enter")).startswith("busy:")
    session.request_abort()
    assert (await asyncio.wait_for(task, 1)).startswith("stopped:")
    assert session.reactive_owner is None and session.reactive_status == ""
