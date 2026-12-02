"""The agent's restart_suzent tool."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from suzent.core import run_resume
from suzent.tools import restart_tool
from suzent.tools.restart_tool import RestartSuzentTool


def _ctx(chat_id: str = "chat-1", stateless: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        deps=SimpleNamespace(chat_id=chat_id, stateless=stateless),
        tool_call_id="call-1",
        messages=["history"],
    )


@pytest.fixture
def requested(monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(run_resume, "_relaunch_supported", True)
    monkeypatch.setattr(run_resume, "request_restart", lambda *args: calls.append(args))
    monkeypatch.setattr(restart_tool, "SHUTDOWN_WAIT_SECONDS", 0)
    return calls


async def test_broken_code_refuses_the_restart(monkeypatch, requested):
    async def failing():
        return False, "SyntaxError: invalid syntax"

    monkeypatch.setattr(restart_tool, "preflight", failing)

    result = await RestartSuzentTool().forward(_ctx(), reason="load my edit")

    assert result.success is False
    assert "SyntaxError" in result.message
    assert requested == []


async def test_loading_code_restarts_with_the_run_saved(monkeypatch, requested):
    async def passing():
        return True, "Suzent code loads."

    monkeypatch.setattr(restart_tool, "preflight", passing)

    await RestartSuzentTool().forward(_ctx(), reason="load my edit")

    assert requested == [("chat-1", "call-1", ["history"])]


async def test_sub_agents_cannot_restart(requested):
    result = await RestartSuzentTool().forward(
        _ctx(stateless=True), reason="load my edit"
    )

    assert result.success is False
    assert requested == []


async def test_backend_not_started_by_suzent_cannot_restart(monkeypatch, requested):
    monkeypatch.setattr(run_resume, "_relaunch_supported", False)

    result = await RestartSuzentTool().forward(_ctx(), reason="load my edit")

    assert result.success is False
    assert requested == []


async def test_preflight_loads_the_code_on_disk():
    ok, output = await restart_tool.preflight()

    assert ok, output
    assert "Suzent code loads." in output
