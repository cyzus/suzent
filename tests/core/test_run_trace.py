"""Tests for recording what an agent run does."""

from types import SimpleNamespace

import pytest
from pydantic_ai import Agent
from pydantic_ai.capabilities import ProcessHistory
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from suzent.core import run_trace
from suzent.core.run_trace import RunTraceCapability


@pytest.fixture(autouse=True)
def _no_traces(monkeypatch: pytest.MonkeyPatch):
    run_trace._traces.clear()
    yield
    run_trace._traces.clear()


def _agent(calls: int, *capabilities) -> Agent:
    """An agent that uses its tool ``calls`` times, then answers."""

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        used = info.model_request_parameters and state["used"]
        if used < calls:
            state["used"] += 1
            return ModelResponse([ToolCallPart("look", {"n": used}, f"c{used}")])
        return ModelResponse([TextPart("done")])

    state = {"used": 0}
    agent = Agent(
        FunctionModel(respond), capabilities=[*capabilities, RunTraceCapability()]
    )

    @agent.tool_plain
    def look(n: int) -> str:
        return f"saw {n}"

    return agent


def _kinds(messages: list[dict]) -> list[str]:
    return [part["part_kind"] for m in messages for part in m["parts"]]


async def test_a_traced_run_is_recorded_in_order() -> None:
    run_trace.start("chat")

    await _agent(1).run("Go", deps=SimpleNamespace(chat_id="chat"))

    messages = run_trace.export("chat")["chat"]
    assert _kinds(messages) == ["user-prompt", "tool-call", "tool-return", "text"]
    assert messages[1]["usage"]["output_tokens"] > 0


async def test_compaction_does_not_shorten_the_recording() -> None:
    def compact(messages: list[ModelMessage]) -> list[ModelMessage]:
        if len(messages) <= 3:
            return messages
        summary = ModelRequest([UserPromptPart("summary of earlier work")])
        return [summary, *messages[-2:]]

    run_trace.start("chat")

    await _agent(4, ProcessHistory(compact)).run(
        "Go", deps=SimpleNamespace(chat_id="chat")
    )

    parts = [p for m in run_trace.export("chat")["chat"] for p in m["parts"]]
    called = [p["tool_call_id"] for p in parts if p["part_kind"] == "tool-call"]
    returned = [p["tool_call_id"] for p in parts if p["part_kind"] == "tool-return"]
    assert called == returned == ["c0", "c1", "c2", "c3"]
    assert not any("summary" in str(p.get("content")) for p in parts)


async def test_earlier_turns_and_repeated_requests_are_not_recorded_again() -> None:
    deps = SimpleNamespace(chat_id="chat")
    first = await _agent(0).run("Before", deps=deps)
    run_trace.start("chat")

    await _agent(0).run("Go", deps=deps, message_history=first.all_messages())
    trace = run_trace._traces["chat"]
    request = [ModelRequest([UserPromptPart("Again")])]
    assert len(run_trace._new_parts(trace, request)) == 1
    assert run_trace._new_parts(trace, request) == []

    parts = [p for m in run_trace.export("chat")["chat"] for p in m["parts"]]
    assert [p["content"] for p in parts] == ["Go", "done"]


async def test_other_chats_are_not_recorded() -> None:
    run_trace.start("chat")

    await _agent(0).run("Go", deps=SimpleNamespace(chat_id="other"))

    assert run_trace.export("other") is None
    assert run_trace.export("chat") == {"chat": []}


async def test_sub_agents_are_recorded_under_the_run_that_started_them() -> None:
    run_trace.start("main")
    run_trace.link_subagent("child", "main")
    run_trace.link_subagent("grandchild", "child")
    run_trace.link_subagent("stranger", "untraced")

    await _agent(0).run("Look", deps=SimpleNamespace(chat_id="grandchild"))

    exported = run_trace.export("main")
    assert set(exported) == {"main", "child", "grandchild"}
    assert _kinds(exported["grandchild"]) == ["user-prompt", "text"]


def test_old_traces_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_trace, "MAX_TRACES", 2)
    for chat_id in ("a", "b", "c"):
        run_trace.start(chat_id)

    assert run_trace.export("a") is None
    assert run_trace.export("c") == {"c": []}
