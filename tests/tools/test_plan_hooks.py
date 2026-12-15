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
):
    return SimpleNamespace(
        id=task_id,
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
    def __init__(self, tasks):
        self._tasks = tasks

    def get_chat_project_id(self, chat_id: str):
        return "proj-suzent"

    def get_goal(self, project_id: str, chat_id: str | None = None):
        return None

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
    assert "waiting_kind='user'" in text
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
