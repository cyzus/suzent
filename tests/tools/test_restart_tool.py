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


@pytest.mark.parametrize(
    "command",
    [
        "suzent restart",
        "cd repo && suzent service stop",
        "systemctl --user restart suzent.service",
        "launchctl kickstart -k gui/501/com.suzent.agent",
    ],
)
def test_shell_refuses_commands_that_stop_suzent(command):
    from suzent.tools.shell.shell_tools import RunCommandTool, StartCommandTool

    for tool in (RunCommandTool, StartCommandTool):
        assert tool.invalid_call_reason({"content": command}) is not None


@pytest.mark.parametrize(
    "command",
    ["grep -r suzent src", "suzent status", "systemctl status nginx", "uv run pytest"],
)
def test_shell_allows_other_commands(command):
    from suzent.tools.shell.shell_tools import RunCommandTool

    assert RunCommandTool.invalid_call_reason({"content": command}) is None
