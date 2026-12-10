from types import SimpleNamespace

import pytest

from suzent.core import chat_status, focal_agent
from suzent.core.focal_agent import (
    FOCAL_CHAT_ID,
    FOCAL_TOOL_NAMES,
    get_or_create_focal_chat,
)
from suzent.database import ChatDatabase
from suzent.tools.agents import agent_lifecycle_tools
from suzent.tools.base import ToolErrorCode
from suzent.tools.focal import board
from suzent.tools.focal.board import FocalBoardTool


@pytest.fixture
def db(temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch) -> ChatDatabase:
    for module in (chat_status, focal_agent, agent_lifecycle_tools, board):
        monkeypatch.setattr(module, "get_database", lambda: temp_db)
    monkeypatch.setattr(focal_agent, "running_chat_ids", lambda: set())
    monkeypatch.setattr(board, "_agent_is_active", lambda _cid: False)
    monkeypatch.setattr(board, "_pending_question_chats", lambda: set())
    monkeypatch.setattr(board, "_remote_transport", lambda _aid: None)
    monkeypatch.setattr(board, "_invalidate_sandbox_sessions", lambda _cids: None)
    return temp_db


def _ctx(chat_id: str) -> SimpleNamespace:
    return SimpleNamespace(deps=SimpleNamespace(chat_id=chat_id))


def test_focal_board_tool_is_focal_only_and_registered(db) -> None:
    assert "FocalBoardTool" in FOCAL_TOOL_NAMES
    assert FocalBoardTool.group == ""
    assert FocalBoardTool.deferrable is False

    get_or_create_focal_chat()
    user_chat = db.create_chat("Regular chat", {})
    result = FocalBoardTool().forward(
        _ctx(user_chat), action="create_project", name="Nope"
    )
    assert not result.success
    assert result.error_code == ToolErrorCode.PERMISSION_DENIED


def test_update_task_closes_stale_task_and_unblocks_dependent(db) -> None:
    get_or_create_focal_chat()
    project_id = db.create_project("Infra", "infra")
    chat_id = db.create_chat("Migrate DB", {}, project_id=project_id)
    first = db.create_task(
        project_id, "Run migration", "", chat_id=chat_id, status="in_progress"
    )
    second = db.create_task(
        project_id,
        "Verify rows",
        "",
        chat_id=chat_id,
        status="blocked",
        blocked_by=[first.id],
    )
    db.update_task(
        second.id,
        status="blocked",
        waiting_kind="dependency",
        waiting_reason="Waiting on #1",
    )

    res = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="update_task",
        task_id=first.id,
        status="completed",
        result_summary="Already completed earlier.",
    )
    assert res.success, res.message
    assert res.metadata["status"] == "completed"
    assert db.get_task(first.id).status == "completed"
    assert db.get_task(first.id).result_summary == "Already completed earlier."
    assert db.get_task(second.id).status == "pending"


def test_update_task_validations(db) -> None:
    get_or_create_focal_chat()
    project_id = db.create_project("App", "app")
    task = db.create_task(project_id, "Ship", "", status="in_progress")

    missing_id = FocalBoardTool().forward(_ctx(FOCAL_CHAT_ID), action="update_task")
    assert not missing_id.success
    assert missing_id.error_code == ToolErrorCode.INVALID_ARGUMENT

    not_found = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="update_task", task_id=9999, status="cancelled"
    )
    assert not not_found.success
    assert not_found.error_code == ToolErrorCode.NOT_FOUND

    no_fields = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="update_task", task_id=task.id
    )
    assert not no_fields.success
    assert no_fields.error_code == ToolErrorCode.INVALID_ARGUMENT

    vague_block = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="update_task", task_id=task.id, status="blocked"
    )
    assert not vague_block.success
    assert vague_block.error_code == ToolErrorCode.INVALID_ARGUMENT

    # Hidden focal project task cannot be touched.
    focal_project = db.get_project_by_slug(db.FOCAL_PROJECT_SLUG)
    hidden_task = db.create_task(focal_project.id, "Secret", "")
    denied = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="update_task",
        task_id=hidden_task.id,
        status="cancelled",
    )
    assert not denied.success
    assert denied.error_code == ToolErrorCode.PERMISSION_DENIED


def test_resolve_and_reopen_session_clears_waiting_state(db) -> None:
    get_or_create_focal_chat()
    project_id = db.create_project("Docs", "docs")
    chat_id = db.create_chat("Write README", {}, project_id=project_id)
    db.update_chat_status(
        chat_id,
        waiting_on_user=True,
        waiting_reason="Pick a title",
        regent_told="waiting:Pick a title",
    )

    resolved = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="resolve_session", agent_id=chat_id
    )
    assert resolved.success, resolved.message
    status = db.get_chat_status(chat_id)
    assert status.resolved_at is not None
    assert status.waiting_on_user is False
    assert status.waiting_reason is None
    assert status.regent_told is None

    reopened = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="reopen_session", agent_id=chat_id
    )
    assert reopened.success, reopened.message
    assert db.get_chat_status(chat_id).resolved_at is None


def test_resolve_session_blocks_running_approval_and_question(db, monkeypatch) -> None:
    get_or_create_focal_chat()
    project_id = db.create_project("Ops", "ops")
    chat_id = db.create_chat("Deploy", {}, project_id=project_id)

    # Running session cannot be resolved.
    monkeypatch.setattr(board, "_agent_is_active", lambda cid: cid == chat_id)
    res_running = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="resolve_session", agent_id=chat_id
    )
    assert not res_running.success
    assert "running" in res_running.message.lower()
    monkeypatch.setattr(board, "_agent_is_active", lambda _cid: False)

    # Pending approval cannot be resolved.
    db.merge_chat_config(chat_id, {"_pending_approvals": [{"approvalId": "a1"}]})
    res_approval = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="resolve_session", agent_id=chat_id
    )
    assert not res_approval.success
    assert "approval" in res_approval.message.lower()
    db.merge_chat_config(chat_id, {"_pending_approvals": []})

    # Pending live question cannot be resolved.
    monkeypatch.setattr(board, "_pending_question_chats", lambda: {chat_id})
    res_q = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="resolve_session", agent_id=chat_id
    )
    assert not res_q.success
    assert "question" in res_q.message.lower()
    monkeypatch.setattr(board, "_pending_question_chats", lambda: set())

    # Regent itself cannot be resolved.
    res_self = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="resolve_session", agent_id=FOCAL_CHAT_ID
    )
    assert not res_self.success


def test_archive_session_requires_no_open_tasks_and_is_reversible(db) -> None:
    get_or_create_focal_chat()
    project_id = db.create_project("QA", "qa")
    chat_id = db.create_chat("Old check", {}, project_id=project_id)
    task = db.create_task(
        project_id, "Open work", "", chat_id=chat_id, status="in_progress"
    )

    # Blocked by open task
    blocked = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="archive_session", agent_id=chat_id
    )
    assert not blocked.success
    assert f"#{task.id}" in blocked.message

    # Close the task, then archive
    db.update_task(task.id, status="cancelled")
    archived = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="archive_session", agent_id=chat_id
    )
    assert archived.success, archived.message
    assert db.get_chat(chat_id).archived is True
    assert db.get_chat_status(chat_id).resolved_at is not None

    # Reopen reverses archive
    reopened = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="reopen_session", agent_id=chat_id
    )
    assert reopened.success, reopened.message
    assert reopened.metadata["unarchived"] is True
    assert db.get_chat(chat_id).archived is False
    assert db.get_chat_status(chat_id).resolved_at is None


def test_create_project_and_validation(db, tmp_path) -> None:
    get_or_create_focal_chat()
    work_dir = tmp_path / "repo"
    work_dir.mkdir()

    created = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="create_project",
        name="Mobile Release",
        working_directory=str(work_dir),
    )
    assert created.success, created.message
    assert created.metadata["project_slug"] == "mobile-release"
    assert created.metadata["working_directory"] == str(work_dir.resolve())
    loaded = db.get_project(created.metadata["project_id"])
    assert loaded is not None and loaded.working_directory == str(work_dir.resolve())

    # Duplicate slug fails cleanly with existing metadata
    dup = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="create_project",
        name="Mobile Release 2",
        slug="mobile-release",
    )
    assert not dup.success
    assert dup.metadata["existing_project_id"] == created.metadata["project_id"]

    # Reserved system slug rejected
    reserved = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="create_project", name="Home", slug="default"
    )
    assert not reserved.success
    assert "reserved" in reserved.message.lower()

    # Nonexistent working_directory rejected
    bad_dir = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="create_project",
        name="Bad Dir",
        working_directory=str(tmp_path / "does-not-exist"),
    )
    assert not bad_dir.success


def test_move_session_moves_chat_subagents_and_bound_tasks(db, monkeypatch) -> None:
    get_or_create_focal_chat()
    p1 = db.create_project("Alpha", "alpha")
    p2 = db.create_project("Beta", "beta")
    chat_id = db.create_chat("Feature work", {}, project_id=p1)
    sub_id = db.create_chat(
        "Sub-agent: helper",
        {"platform": "subagent", "parent_chat_id": chat_id},
        project_id=p1,
    )
    task = db.create_task(
        p1, "Build feature", "", chat_id=chat_id, status="in_progress"
    )

    moved = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="move_session", agent_id=chat_id, project_id="beta"
    )
    assert moved.success, moved.message
    assert moved.metadata["moved"] is True
    assert db.get_chat(chat_id).project_id == p2
    assert db.get_chat(sub_id).project_id == p2
    assert db.get_task(task.id).project_id == p2

    # Refuses moving a subagent directly
    sub_move = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="move_session", agent_id=sub_id, project_id="alpha"
    )
    assert not sub_move.success

    # Refuses moving non-social session into social
    social_move = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="move_session",
        agent_id=chat_id,
        project_id="social",
    )
    assert not social_move.success

    # Refuses moving when heartbeat conflicts
    db.merge_chat_config(chat_id, {"heartbeat_enabled": True})
    other_hb = db.create_chat("Alpha HB", {"heartbeat_enabled": True}, project_id=p1)
    assert other_hb
    conflict = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="move_session", agent_id=chat_id, project_id="alpha"
    )
    assert not conflict.success
    assert "heartbeat" in conflict.message.lower()

    # Refuses moving while running
    monkeypatch.setattr(board, "_agent_is_active", lambda cid: cid == chat_id)
    running_move = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="move_session", agent_id=chat_id, project_id="alpha"
    )
    assert not running_move.success
    assert "running" in running_move.message.lower()

    # Refuses moving when parent is idle but a direct child sub-agent is still running
    monkeypatch.setattr(board, "_agent_is_active", lambda cid: cid == sub_id)
    running_child_move = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="move_session", agent_id=chat_id, project_id="alpha"
    )
    assert not running_child_move.success
    assert "running" in running_child_move.message.lower()
    monkeypatch.setattr(board, "_agent_is_active", lambda _cid: False)


def test_moved_task_still_unblocks_dependent_left_in_original_project(db) -> None:
    get_or_create_focal_chat()
    p1 = db.create_project("Origin", "origin")
    p2 = db.create_project("Dest", "dest")
    chat_a = db.create_chat("Prereq session", {}, project_id=p1)
    chat_b = db.create_chat("Dependent session", {}, project_id=p1)

    prereq = db.create_task(
        p1, "Build artifact", "", chat_id=chat_a, status="in_progress"
    )
    dependent = db.create_task(
        p1,
        "Deploy artifact",
        "",
        chat_id=chat_b,
        status="blocked",
        blocked_by=[prereq.id],
    )
    db.update_task(
        dependent.id,
        status="blocked",
        waiting_kind="dependency",
        waiting_reason="Waiting on build",
    )

    moved = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID), action="move_session", agent_id=chat_a, project_id=p2
    )
    assert moved.success, moved.message
    assert db.get_task(prereq.id).project_id == p2
    assert db.get_task(dependent.id).project_id == p1

    # Completing the moved prerequisite must still unblock the dependent in p1.
    completed = FocalBoardTool().forward(
        _ctx(FOCAL_CHAT_ID),
        action="update_task",
        task_id=prereq.id,
        status="completed",
        result_summary="Built",
    )
    assert completed.success, completed.message
    refreshed = db.get_task(dependent.id)
    assert refreshed.status == "pending"
    assert refreshed.blocked_by == []
    assert refreshed.waiting_kind is None
