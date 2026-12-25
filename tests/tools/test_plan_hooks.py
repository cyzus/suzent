"""Regression tests for plan_reminder_hook task scoping and budget survival."""

from types import SimpleNamespace

import pytest

from suzent.core import system_reminder as sr
from suzent.tools.plan_hooks import (
    _TASKS_SECTION_MAX_CHARS,
    _build_plan_reminder,
    plan_reminder_hook,
)


def _task(
    task_id: int,
    title: str,
    description: str,
    *,
    chat_id: str | None = None,
    assignee: str | None = None,
    status: str = "in_progress",
    waiting_kind: str | None = None,
    waiting_reason: str | None = None,
    next_action: str | None = None,
    kind: str = "task",
):
    return SimpleNamespace(
        id=task_id,
        kind=kind,
        title=title,
        description=description,
        chat_id=chat_id,
        assignee=assignee,
        status=status,
        blocks=[],
        blocked_by=[],
        waiting_kind=waiting_kind,
        waiting_reason=waiting_reason,
        next_action=next_action,
    )


class _FakeDB:
    def __init__(self, tasks, goal=None):
        self._tasks = tasks
        self._goal = goal

    def get_chat_project_id(self, chat_id: str):
        return "proj-suzent"

    def get_goal(self, project_id: str, chat_id: str | None = None):
        return self._goal

    def list_tasks(self, **kwargs):
        return list(self._tasks)


def test_bound_task_is_prioritized_and_other_tasks_are_compacted(monkeypatch) -> None:
    """Large project backlogs must never push a session's own bound task out of budget."""
    huge_other_tasks = [
        _task(
            idx,
            f"Old project task {idx}",
            f"Long spec for task {idx}: " + ("detail " * 300),
            chat_id=f"other-chat-{idx}",
        )
        for idx in range(1, 22)
    ]
    own_task = _task(
        198,
        "Align Regent status colors",
        "Check every indicator and propose options A/B before editing.",
        chat_id="chat-bound",
        assignee="chat-bound",
    )
    monkeypatch.setattr(
        "suzent.tools.plan_hooks.get_database",
        lambda: _FakeDB([*huge_other_tasks, own_task]),
    )

    text = _build_plan_reminder("chat-bound")

    assert text is not None
    assert "Bound to this session:" in text
    assert "[#198] Align Regent status colors" in text
    assert "(chat-bound)" not in text
    assert "Long spec for task 1:" not in text
    assert len(text) <= _TASKS_SECTION_MAX_CHARS + 600


@pytest.mark.asyncio
async def test_bound_task_survives_system_reminder_budget_with_regent_dispatch(
    monkeypatch,
) -> None:
    """On a Regent-dispatched first turn, the bound task fragment must not be dropped."""
    huge_other_tasks = [
        _task(
            idx,
            f"Backlog item {idx}",
            "x" * 2000,
            chat_id=f"other-{idx}",
        )
        for idx in range(1, 20)
    ]
    own_task = _task(
        199,
        "Audit WAITING ON YOU accuracy",
        "Investigate missed Regent dispatches and noisy reply waits.",
        chat_id="chat-regent-child",
        assignee="chat-regent-child",
    )
    monkeypatch.setattr(
        "suzent.tools.plan_hooks.get_database",
        lambda: _FakeDB([*huge_other_tasks, own_task]),
    )
    monkeypatch.setattr(sr, "_global_hooks", [plan_reminder_hook])
    monkeypatch.setattr(sr, "_per_turn_hooks", [])

    dispatch_msg = "[Agent message from Regent (focal-suzent)]\n[Regent's note]\n" + (
        "Please audit carefully. " * 40
    )
    rendered = await sr.build_combined_reminder(
        "chat-regent-child",
        SimpleNamespace(stateless=False),
        adhoc_reminders=[dispatch_msg],
        display_trigger=[dispatch_msg],
    )

    assert rendered is not None
    assert "[#199] Audit WAITING ON YOU accuracy" in rendered
    assert "Bound to this session:" in rendered


def _goal(**overrides):
    fields = {
        "objective": "Ship it",
        "status": "active",
        "subgoals": ["Write tests"],
        "max_turns": 5,
        "turns_elapsed": 0,
    }
    return SimpleNamespace(**(fields | overrides))


def _plan(monkeypatch, sent, tasks=(), goal=None):
    monkeypatch.setattr(
        "suzent.tools.plan_hooks.get_database", lambda: _FakeDB(list(tasks), goal)
    )
    return _build_plan_reminder("chat", sent)


def test_unchanged_plan_is_sent_as_a_pointer(monkeypatch) -> None:
    tasks = [
        _task(1, "First", "Long description", chat_id="chat", status="pending"),
        _task(2, "Second", "Long description", chat_id="chat"),
    ]
    full = _plan(monkeypatch, [], tasks, _goal())
    # The turn count moves every turn and must not count as a change.
    again = _plan(monkeypatch, [full], tasks, _goal(turns_elapsed=1))

    assert "Write tests" in full and "Long description" in full
    assert "[ACTIVE GOAL] Ship it (1/5 turns used, 4 remaining)" in again
    assert "manage_goal(action='clear')" in again
    assert "[#2] Second" in again
    assert "Long description" not in again and "Write tests" not in again


def test_changed_plan_is_sent_in_full_again(monkeypatch) -> None:
    before = [_task(1, "First", "Details", chat_id="chat", status="pending")]
    after = [_task(1, "First", "Details", chat_id="chat", status="in_progress")]
    first = _plan(monkeypatch, [], before)
    second = _plan(monkeypatch, [first], after)

    assert "Details" in second
    # Only the latest snapshot counts: going back is a change too.
    assert "Details" in _plan(monkeypatch, [first, second], before)


def test_exhausted_goal_is_flagged_even_when_the_plan_is_unchanged(monkeypatch) -> None:
    full = _plan(monkeypatch, [], goal=_goal())
    again = _plan(monkeypatch, [full], goal=_goal(turns_elapsed=5))

    assert "turn budget exhausted" in again


async def test_plan_hook_reads_what_was_sent_from_history(monkeypatch) -> None:
    from pydantic_ai.messages import ModelRequest, UserPromptPart

    tasks = [_task(1, "First", "Details", chat_id="chat")]
    monkeypatch.setattr(
        "suzent.tools.plan_hooks.get_database", lambda: _FakeDB(tasks, _goal())
    )
    monkeypatch.setattr(sr, "_global_hooks", [plan_reminder_hook])
    monkeypatch.setattr(sr, "_per_turn_hooks", [])
    deps = SimpleNamespace(stateless=False, last_messages=[])

    first = await sr.build_combined_reminder("chat", deps)
    deps.last_messages = [ModelRequest(parts=[UserPromptPart(content=first)])]
    second = await sr.build_combined_reminder("chat", deps)
    # Compaction drops the message that carried the snapshot.
    deps.last_messages = []
    third = await sr.build_combined_reminder("chat", deps)

    assert "Details" in first and "Details" in third
    assert "Details" not in second
