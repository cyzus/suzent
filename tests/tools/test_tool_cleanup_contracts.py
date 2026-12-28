from types import SimpleNamespace

import pytest

from suzent.core.subagent_runner import SubAgentTask
from suzent.tools.base import ToolErrorCode, ToolResult
from suzent.tools.skill_tool import SkillTool
from suzent.tools.agents.agent_tool import AgentTool
from suzent.tools.registry import expand_tool_dependencies


class _DummySkillManager:
    def __init__(self, content=None):
        self.content = content

    def get_skill_content(self, skill_name, sandbox_enabled):
        return self.content

    def get_skill_descriptions(self):
        return "skill-a, skill-b"


@pytest.mark.asyncio
async def test_spawn_subagent_returns_structured_background_result(monkeypatch):
    async def fake_spawn_subagent(**kwargs):
        return SimpleNamespace(
            task_id="sub_12345678",
            status="queued",
            result_summary=None,
            error=None,
            chat_id="subagent-sub_12345678",
            parent_chat_id=kwargs["parent_chat_id"],
            tools_allowed=["BashTool"],
        )

    monkeypatch.setattr(
        "suzent.core.subagent_runner._resolve_tool_names",
        lambda tools_allowed: (["BashTool"], []),
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner.spawn_subagent",
        fake_spawn_subagent,
    )

    tool = AgentTool()
    ctx = SimpleNamespace(deps=SimpleNamespace(chat_id="chat-1"))

    result = await tool.forward(
        ctx,
        description="Inspect the workspace",
        tools_allowed=["BashTool"],
    )

    assert result.success
    assert result.metadata["task_id"] == "sub_12345678"
    assert result.metadata["resolved_tools"] == ["BashTool"]


@pytest.mark.asyncio
async def test_spawn_subagent_reports_background_scheduling_failure(monkeypatch):
    async def fake_spawn_subagent(**kwargs):
        return SimpleNamespace(
            task_id="sub_failed",
            status="failed",
            result_summary=None,
            error="Background task limit reached",
            chat_id="subagent-sub_failed",
            parent_chat_id=kwargs["parent_chat_id"],
            tools_allowed=[],
        )

    monkeypatch.setattr(
        "suzent.core.subagent_runner._resolve_tool_names",
        lambda tools_allowed: ([], []),
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner.spawn_subagent",
        fake_spawn_subagent,
    )

    result = await AgentTool().forward(
        SimpleNamespace(deps=SimpleNamespace(chat_id="chat-1")),
        description="Inspect the workspace",
        tools_allowed=[],
    )

    assert not result.success
    assert result.error_code == ToolErrorCode.EXECUTION_FAILED
    assert result.metadata["status"] == "failed"
    assert result.metadata["error"] == "Background task limit reached"


@pytest.mark.asyncio
async def test_spawn_subagent_rejects_unrecognized_tools(monkeypatch):
    monkeypatch.setattr(
        "suzent.core.subagent_runner._resolve_tool_names",
        lambda tools_allowed: ([], list(tools_allowed)),
    )
    monkeypatch.setattr(
        "suzent.tools.registry.list_available_tools",
        lambda: ["BashTool", "ProcessTool"],
    )

    tool = AgentTool()
    ctx = SimpleNamespace(deps=SimpleNamespace(chat_id="chat-1"))

    result = await tool.forward(
        ctx,
        description="Inspect the workspace",
        tools_allowed=["NopeTool"],
    )

    assert not result.success
    assert result.error_code == ToolErrorCode.INVALID_ARGUMENT
    assert result.metadata["unrecognized_tools"] == ["NopeTool"]


@pytest.mark.asyncio
async def test_spawn_subagent_legacy_shell_deny_removes_all_shell_tools(monkeypatch):
    captured = {}

    async def fake_spawn_subagent(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            task_id="sub_12345678",
            status="queued",
            result_summary=None,
            error=None,
            chat_id="subagent-sub_12345678",
            parent_chat_id=kwargs["parent_chat_id"],
            tools_allowed=kwargs["tools_allowed"],
        )

    monkeypatch.setattr(
        "suzent.tools.registry.list_available_tools",
        lambda: [
            "ReadFileTool",
            "RunCommandTool",
            "StartCommandTool",
            "CheckCommandTool",
            "StopCommandTool",
        ],
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner.spawn_subagent",
        fake_spawn_subagent,
    )

    result = await AgentTool().forward(
        SimpleNamespace(deps=SimpleNamespace(chat_id="chat-1")),
        description="Inspect files without shell access",
        tools_denied=["BashTool"],
    )

    assert result.success
    assert captured["tools_allowed"] == ["ReadFileTool"]
    assert result.metadata["resolved_tools"] == ["ReadFileTool"]


@pytest.mark.asyncio
async def test_spawn_subagent_rejects_disabled_model(monkeypatch):
    monkeypatch.setattr(
        "suzent.tools.agents.agent_tool.get_enabled_models_from_db",
        lambda: ["openai/gpt-4.1", "gemini/gemini-2.5-pro"],
    )

    tool = AgentTool()
    ctx = SimpleNamespace(deps=SimpleNamespace(chat_id="chat-1"))

    result = await tool.forward(
        ctx,
        description="Give an independent opinion",
        tools_allowed=[],
        model_override="anthropic/claude-sonnet-4",
    )

    assert not result.success
    assert result.error_code == ToolErrorCode.INVALID_ARGUMENT
    assert result.metadata["model_override"] == "anthropic/claude-sonnet-4"
    assert result.metadata["enabled_models"] == [
        "openai/gpt-4.1",
        "gemini/gemini-2.5-pro",
    ]


@pytest.mark.asyncio
async def test_spawn_subagent_accepts_effective_fallback_model(monkeypatch):
    captured = {}

    async def fake_spawn_subagent(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            task_id="sub_12345678",
            status="queued",
            result_summary=None,
            error=None,
            chat_id="subagent-sub_12345678",
            parent_chat_id=kwargs["parent_chat_id"],
            tools_allowed=[],
        )

    monkeypatch.setattr(
        "suzent.tools.agents.agent_tool.get_enabled_models_from_db",
        lambda: ["openai/gpt-4.1"],
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner._resolve_tool_names",
        lambda tools_allowed: ([], []),
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner.spawn_subagent",
        fake_spawn_subagent,
    )

    tool = AgentTool()
    ctx = SimpleNamespace(deps=SimpleNamespace(chat_id="chat-1"))

    result = await tool.forward(
        ctx,
        description="Give an independent opinion",
        tools_allowed=[],
        model_override="openai/gpt-4.1",
    )

    assert result.success
    assert captured["model_override"] == "openai/gpt-4.1"


@pytest.mark.asyncio
async def test_spawn_subagent_defaults_to_current_model(monkeypatch):
    captured = {}

    async def fake_spawn_subagent(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            task_id="sub_12345678",
            status="queued",
            result_summary=None,
            error=None,
            chat_id="subagent-sub_12345678",
            parent_chat_id=kwargs["parent_chat_id"],
            tools_allowed=[],
        )

    monkeypatch.setattr(
        "suzent.core.subagent_runner._resolve_tool_names",
        lambda tools_allowed: ([], []),
    )
    monkeypatch.setattr(
        "suzent.core.subagent_runner.spawn_subagent",
        fake_spawn_subagent,
    )

    result = await AgentTool().forward(
        SimpleNamespace(
            deps=SimpleNamespace(chat_id="chat-1", model_id="anthropic/claude-x")
        ),
        description="Search the codebase",
        tools_allowed=[],
    )

    assert result.success
    assert captured["model_override"] == "anthropic/claude-x"


def test_spawn_subagent_guidance_does_not_embed_model_workflow():
    assert "coun" + "cil" not in AgentTool.session_guidance.lower()
    assert "model_override" not in AgentTool.session_guidance


def test_agent_tool_equips_small_lifecycle_dependencies():
    from suzent.tools.names import BUILTIN_TOOL_NAMES

    expanded = expand_tool_dependencies(["AgentTool"])

    # Builtins ride along on every expansion; the lifecycle pull is what this
    # test owns.
    assert [name for name in expanded if name not in BUILTIN_TOOL_NAMES] == [
        "AgentTool",
        "AgentListTool",
        "AgentReadTool",
        "AgentSendTool",
        "AgentStopTool",
    ]


def test_skill_tool_returns_structured_result(monkeypatch):
    dummy_manager = _DummySkillManager(content="# skill content")
    monkeypatch.setattr("suzent.skills.get_skill_manager", lambda: dummy_manager)

    tool = SkillTool()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(skill_manager=dummy_manager, sandbox_enabled=True)
    )

    result = tool.forward(ctx, skill_name="skill-a")

    assert result.success
    assert result.message == "# skill content"
    assert result.metadata["skill_name"] == "skill-a"


def test_tool_result_requires_error_code_for_failures():
    with pytest.raises(ValueError, match="error_code is required"):
        ToolResult(success=False, message="failed")


def _limited_ctx():
    return SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1", subagent_tools=frozenset({"ReadFileTool", "GrepTool"})
        )
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "asked",
    [
        {"subagent_type": "write"},
        {"tools_allowed": ["WriteFileTool"], "run_in_background": True},
        {"tools_denied": ["ReadFileTool"]},
        {},
    ],
)
async def test_a_limited_run_gets_only_its_own_kind_of_subagent(monkeypatch, asked):
    spawned = {}

    async def fake_spawn_subagent(**kwargs):
        spawned.update(kwargs)
        return SubAgentTask(
            task_id="sub_1",
            parent_chat_id="chat-1",
            description="Read",
            tools_allowed=kwargs["tools_allowed"],
            chat_id="subagent-sub_1",
            status="completed",
        )

    monkeypatch.setattr(
        "suzent.core.subagent_runner.spawn_subagent", fake_spawn_subagent
    )

    result = await AgentTool().forward(_limited_ctx(), description="Read", **asked)

    assert result.success
    assert spawned["tools_allowed"] == ["GrepTool", "ReadFileTool"]
    assert spawned["exact_tools"] is True
    assert spawned["run_in_background"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "asked",
    [
        {"runtime": "acp", "acp_agent_id": "codex"},
        {"inherit_context": True},
        {"isolation": "worktree", "isolation_target_path": "/repo"},
        {"cwd": "/"},
    ],
)
async def test_a_limited_run_has_no_other_way_to_start_one(asked):
    result = await AgentTool().forward(_limited_ctx(), description="Read", **asked)

    assert not result.success
    assert result.error_code == ToolErrorCode.INVALID_ARGUMENT
