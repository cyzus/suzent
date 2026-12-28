"""A run with a closed tool set gets no prompt sections for tools it cannot call.

`exact_tools` registers no deferred tools (see tests/core/test_exact_tools.py),
so a tool outside the named set can never load. A section that only describes
such a tool is dead text: it costs tokens every turn and points the model at
calls that are refused.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import suzent.agent_manager as am
from suzent.prompts import (
    STATIC_INSTRUCTIONS,
    build_static_instructions,
    register_dynamic_instructions,
)
from suzent.tools.registry import get_tool_session_guidance

FILE_TOOLS = frozenset({"ReadFileTool", "WriteFileTool", "RunCommandTool"})


class _FakeAgent:
    def __init__(self) -> None:
        self.functions = []

    def instructions(self, fn):
        self.functions.append(fn)
        return fn


class _FakeManager:
    async def get_core_memory_context(self, **kwargs):
        return "MEMORY"


def _injectors(closed_tool_set):
    agent = _FakeAgent()
    register_dynamic_instructions(
        agent,
        base_instructions="",
        enabled_model_ids=["test/model"],
        current_model_id="test/model",
        closed_tool_set=closed_tool_set,
    )
    return {fn.__name__: fn for fn in agent.functions}


def _ctx():
    return SimpleNamespace(
        deps=SimpleNamespace(
            citation_manager=None,
            memory_manager=_FakeManager(),
            chat_id="c",
            user_id="u",
            sandbox_enabled=True,
            path_resolver=None,
        )
    )


# --- static core -------------------------------------------------------------


def test_an_open_tool_set_keeps_the_static_prompt_unchanged():
    assert build_static_instructions(None) == STATIC_INSTRUCTIONS
    assert "# Tool Discovery" in STATIC_INSTRUCTIONS


def test_a_closed_tool_set_drops_tool_discovery():
    prompt = build_static_instructions(FILE_TOOLS)

    assert "# Tool Discovery" not in prompt
    assert "# Context Precedence" in prompt
    assert "# Verification" in prompt


def test_the_todo_rule_comes_only_with_the_task_tool():
    """It lives in the tool's own guidance, so it is stated once and never
    describes a tool the run does not have."""
    assert "create_tasks" not in STATIC_INSTRUCTIONS
    assert not any(
        "create_tasks" in g for g in get_tool_session_guidance(["ReadFileTool"])
    )
    [rule] = get_tool_session_guidance(["TaskCreateTool"])
    assert "create_tasks" in rule


# --- dynamic sections --------------------------------------------------------


@pytest.mark.asyncio
async def test_an_open_tool_set_keeps_citations_models_and_memory():
    funcs = _injectors(None)

    assert "# Citation Rules" in funcs["inject_citation_rules"](_ctx())
    assert "test/model" in funcs["inject_enabled_models"](_ctx())
    assert await funcs["inject_memory_context"](_ctx()) == "MEMORY"


@pytest.mark.asyncio
async def test_a_closed_tool_set_without_their_tools_drops_them():
    funcs = _injectors(FILE_TOOLS)

    assert funcs["inject_citation_rules"](_ctx()) == ""
    assert funcs["inject_enabled_models"](_ctx()) == ""
    assert await funcs["inject_memory_context"](_ctx()) == ""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "injector"),
    [
        ("WebSearchTool", "inject_citation_rules"),
        ("WebpageTool", "inject_citation_rules"),
        ("AgentTool", "inject_citation_rules"),
        ("AgentTool", "inject_enabled_models"),
        ("MemorySearchTool", "inject_memory_context"),
        ("MemoryUpdateTool", "inject_memory_context"),
    ],
)
async def test_naming_a_sections_tool_brings_it_back(tool, injector):
    result = _injectors(FILE_TOOLS | {tool})[injector](_ctx())
    if injector == "inject_memory_context":
        result = await result

    assert result


# --- wiring -------------------------------------------------------------------


def _build(config):
    captured = {}

    def fake_agent(model, **kwargs):
        captured["instructions"] = kwargs.get("instructions")
        return MagicMock()

    def fake_register(agent, **kwargs):
        captured["closed_tool_set"] = kwargs.get("closed_tool_set")

    with (
        patch.object(am, "create_pydantic_ai_model", return_value=MagicMock()),
        patch.object(am, "get_enabled_models_from_db", return_value=["test/model"]),
        patch.object(am, "_build_mcp_servers", return_value=[]),
        patch.object(am, "Agent", fake_agent),
        patch.object(am, "register_dynamic_instructions", fake_register),
    ):
        am.create_agent({"model": "test/model", **config})
    return captured


def test_exact_tools_hands_its_tool_set_to_the_prompt():
    captured = _build(
        {"tools": ["ReadFileTool", "RunCommandTool"], "exact_tools": True}
    )

    assert captured["closed_tool_set"] == {"ReadFileTool", "RunCommandTool"}
    assert "# Tool Discovery" not in captured["instructions"]


def test_a_normal_agent_keeps_an_open_tool_set():
    captured = _build({"tools": ["ReadFileTool"]})

    assert captured["closed_tool_set"] is None
    assert captured["instructions"] == STATIC_INSTRUCTIONS
