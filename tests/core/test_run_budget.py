"""Tests for the pacing notes a run with a time budget receives."""

import time

import pytest

from pydantic_ai import Agent, RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from suzent.core.agent_deps import AgentDeps
from suzent.tools.capability import ToolResultContextCapability
from suzent.core.run_budget import (
    BudgetLevel,
    RunBudgetCapability,
    budget_level,
    budget_note,
    clamp_command_timeout,
)

TOTAL = 1000.0


def _run(
    steps: list[tuple[str, dict]],
    deps: AgentDeps,
    capabilities: tuple = (),
) -> tuple[list[list[ModelMessage]], list[ModelMessage]]:
    """Run an agent that makes ``steps`` tool calls, one per model request."""
    seen: list[list[ModelMessage]] = []
    pending = list(steps)

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(list(messages))
        if not pending:
            return ModelResponse(parts=[TextPart("done")])
        name, args = pending.pop(0)
        return ModelResponse(parts=[ToolCallPart(name, args)])

    agent = Agent(
        FunctionModel(model),
        deps_type=AgentDeps,
        capabilities=[*capabilities, RunBudgetCapability()],
    )

    @agent.tool
    def wait(ctx: RunContext[AgentDeps], seconds: float) -> str:
        if ctx.deps.run_deadline is not None:
            ctx.deps.run_deadline -= seconds
        return "waited"

    @agent.tool
    def write_file(ctx: RunContext[AgentDeps], seconds: float) -> dict:
        ctx.deps.run_deadline -= seconds
        return {"success": True, "message": "saved"}

    result = agent.run_sync("Build it", deps=deps)
    return seen, result.all_messages()


def _budgeted_deps() -> AgentDeps:
    return AgentDeps(run_deadline=time.monotonic() + TOTAL, run_budget_total=TOTAL)


def _tail_notes(request_messages: list[ModelMessage]) -> list[str]:
    return [
        part.content
        for part in request_messages[-1].parts
        if isinstance(part, UserPromptPart) and "Build it" not in str(part.content)
    ]


def test_no_deadline_sends_no_note():
    seen, _ = _run([("wait", {"seconds": 1})], AgentDeps())

    assert all(not _tail_notes(messages) for messages in seen)


def test_each_threshold_is_sent_once_as_it_is_crossed():
    seen, history = _run(
        [
            ("wait", {"seconds": 100}),
            ("wait", {"seconds": 450}),
            ("wait", {"seconds": 10}),
            ("wait", {"seconds": 250}),
            ("wait", {"seconds": 100}),
            ("wait", {"seconds": 10}),
        ],
        _budgeted_deps(),
    )

    first, *_ = seen[0][-1].parts
    assert "Build it" in first.content
    sent = [_tail_notes(messages) for messages in seen]
    assert "Time budget: about 16m 40s" in sent[0][0]
    assert sent[1] == []
    assert "Time check: 9m 10s used" in sent[2][0]
    assert sent[3] == []
    assert "Don't start anything" in sent[4][0]
    assert "Time is nearly up" in sent[5][0]
    assert sent[6] == []


def test_crossings_in_one_step_send_only_the_latest():
    seen, _ = _run([("wait", {"seconds": 900})], _budgeted_deps())

    assert len(_tail_notes(seen[1])) == 1
    assert "Time is nearly up" in _tail_notes(seen[1])[0]


@pytest.mark.parametrize(
    "capabilities", [(), (ToolResultContextCapability(),)], ids=["shared", "copied"]
)
def test_note_goes_on_the_last_request_and_stays_in_history(capabilities):
    seen, history = _run(
        [("wait", {"seconds": 600}), ("wait", {"seconds": 1})],
        _budgeted_deps(),
        capabilities,
    )

    for earlier, later in zip(seen, seen[1:]):
        assert later[: len(earlier)] == earlier
    assert "Time check" in str(history[2].parts[-1].content)


def test_half_note_follows_whether_a_file_was_saved():
    unsaved, _ = _run([("wait", {"seconds": 600})], _budgeted_deps())
    saved, _ = _run([("write_file", {"seconds": 600})], _budgeted_deps())

    assert "no saved result yet" in _tail_notes(unsaved[1])[0]
    assert "Keep your working result intact" in _tail_notes(saved[1])[0]


def test_notes_already_in_history_are_not_sent_again():
    deps = _budgeted_deps()
    deps.run_deadline -= 600
    _, history = _run([("wait", {"seconds": 1})], deps)

    resumed = _budgeted_deps()
    resumed.run_deadline -= 610
    seen: list[list[ModelMessage]] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(list(messages))
        return ModelResponse(parts=[TextPart("done")])

    Agent(
        FunctionModel(model), deps_type=AgentDeps, capabilities=[RunBudgetCapability()]
    ).run_sync("Go on", deps=resumed, message_history=history)

    assert not any("Time" in str(note) for note in _tail_notes(seen[0]))


def test_budget_levels():
    assert budget_level(TOTAL, 900) is BudgetLevel.START
    assert budget_level(TOTAL, 500) is BudgetLevel.HALF
    assert budget_level(TOTAL, 250) is BudgetLevel.THREE_QUARTERS
    assert budget_level(TOTAL, 120) is BudgetLevel.FINAL
    assert budget_level(3600, 360) is BudgetLevel.FINAL
    assert budget_note(BudgetLevel.FINAL, TOTAL, -5, False).startswith(
        "Time is nearly up: 0s left."
    )


def test_command_timeout_is_clamped_to_the_deadline():
    assert clamp_command_timeout(600, None) == 600
    assert clamp_command_timeout(600, time.monotonic() + 100) in (69, 70)
    assert clamp_command_timeout(60, time.monotonic() + 1000) == 60
    assert clamp_command_timeout(600, time.monotonic() + 10) == 5


def test_deps_take_the_deadline_from_the_turn_config():
    from suzent.core.context_injection import _run_budget

    before = time.monotonic()
    deadline, total = _run_budget(
        {"time_budget_sec": 600, "time_budget_remaining_sec": 500}
    )

    assert before + 500 <= deadline <= time.monotonic() + 500
    assert total == 600
    assert _run_budget({}) == (None, None)
    assert _run_budget(None) == (None, None)
    assert _run_budget({"time_budget_remaining_sec": True}) == (None, None)
