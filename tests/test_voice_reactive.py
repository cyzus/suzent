from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from suzent.voice.realtime import build_front_desk_agent


@pytest.fixture
def live():
    desktop = SimpleNamespace(
        reactive_owner=object(), reactive_status="Tracking target", request_abort=Mock()
    )
    router = SimpleNamespace(
        describe_status=lambda: "state: working",
        delegate=AsyncMock(return_value="steered: updated"),
        cancel_task=AsyncMock(return_value="nothing_running: idle"),
    )
    agent = build_front_desk_agent(router, desktop, desktop_enabled=lambda: True)
    return desktop, router, agent._function_toolset.tools


@pytest.mark.asyncio
async def test_status_reads_live_state_without_interrupting(live):
    desktop, router, tools = live
    status = tools["task_status"].function
    assert await status() == "state: working\ndesktop: Tracking target"
    desktop.reactive_status = ""
    assert await status() == "state: working"
    desktop.request_abort.assert_not_called()
    router.cancel_task.assert_not_awaited()


@pytest.mark.asyncio
async def test_stop_reaches_desktop_even_when_router_idle(live):
    desktop, router, tools = live
    assert (await tools["cancel_task"].function()).startswith("cancelled:")
    desktop.request_abort.assert_called_once()
    router.cancel_task.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("result", ["steered: updated", "busy: retry", "started: new"])
async def test_only_accepted_steer_interrupts_desktop(live, result):
    desktop, router, tools = live
    router.delegate.return_value = result
    assert await tools["delegate"].function("Go left instead") == result
    assert desktop.request_abort.call_count == int(result.startswith("steered:"))


@pytest.mark.asyncio
async def test_steer_does_not_interrupt_replacement_run(live):
    desktop, router, tools = live

    async def replace_owner(request):
        desktop.reactive_owner = object()
        return "steered: updated"

    router.delegate.side_effect = replace_owner
    await tools["delegate"].function("Go left instead")
    desktop.request_abort.assert_not_called()
