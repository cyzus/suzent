import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from suzent.desktop.actor import WorkingContext
from suzent.desktop.elements import (
    CaptureRegion,
    DesktopFrame,
    ElementTable,
    THUMB_HEIGHT,
    THUMB_WIDTH,
)
from suzent.desktop.runtime import perform
from suzent.desktop.session import DesktopSession
from suzent.permissions.models import PermissionMode


@pytest.fixture
def case():
    session = DesktopSession("reactive-test")
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    frame = DesktopFrame(
        1, b"jpeg", region, 1.0, bytes(THUMB_HEIGHT * THUMB_WIDTH), 7, 8
    )
    table = ElementTable("initial", 1, 7, 8, "Test", "Test", region, {})
    session.observe_for_planner = AsyncMock(return_value=(frame, table, ""))
    session.execute_lines = AsyncMock(return_value="ok: clicked")
    session.last_post_action_frame = frame
    return dict(
        session=session,
        actor=AsyncMock(side_effect=[1, 0]),
        ctx=WorkingContext("navigate", "selected", ("click 100 200",)),
        app="Test",
        window_id=8,
        mode=PermissionMode.AUTO,
    )


@pytest.mark.asyncio
async def test_limited_selector(case):
    session = case["session"]
    assert (await perform(**case))[0].startswith("ok:")
    session.execute_lines.assert_awaited_once()
    assert session.execute_lines.await_args.kwargs["approved_by_tool_gate"] is False
    assert case["actor"].await_args.args[0].remaining == ()
    assert session.reactive_owner is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", ["changed", "invalid", "unsupported", "readonly", "busy"]
)
async def test_reject_before_input(case, kind):
    session = case["session"]
    if kind == "changed":
        frame, table, _ = session.observe_for_planner.return_value
        session.observe_for_planner.side_effect = [
            (frame, table, ""),
            (replace(frame, window_pid=9), table, ""),
        ]
    elif kind == "invalid":
        case["actor"] = AsyncMock(return_value=2)
    elif kind == "unsupported":
        case["ctx"] = replace(case["ctx"], remaining=("type secret",))
    elif kind == "readonly":
        case["mode"] = PermissionMode.PLAN
    else:
        session.reactive_owner = asyncio.current_task()
    assert not (await perform(**case))[0].startswith("ok:")
    session.execute_lines.assert_not_called()


@pytest.mark.asyncio
async def test_interrupt_selector(case):
    started = asyncio.Event()

    async def slow(*args):
        started.set()
        await asyncio.sleep(30)

    case["actor"] = slow
    run = asyncio.create_task(perform(**case))
    await asyncio.wait_for(started.wait(), 1)
    session = case["session"]
    session.request_abort()
    assert (await asyncio.wait_for(run, 1))[0].startswith("stopped:")
    assert not session.reactive_status and session.reactive_owner is None
    session.execute_lines.assert_not_called()
