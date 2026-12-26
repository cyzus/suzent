from datetime import datetime, timezone
from typing import Annotated, Any, List, Literal, Optional

from pydantic import BaseModel, Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.core.focal_agent import (
    ATTENTION_WAITING_KINDS,
    notify_focal_of_blocked_task,
    notify_focal_of_finished_session,
)
from suzent.core.project_context import resolve_project_id
from suzent.database import get_database
from suzent.database.models import TaskModel
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.tools.tasks.project_scope import reject_bad_dependencies

logger = get_logger(__name__)

_CLOSED = ("completed", "cancelled")
_COPIED_FIELDS = (
    "kind",
    "assignee",
    "description",
    "active_form",
    "waiting_kind",
    "waiting_reason",
    "next_action",
    "result_summary",
    "result_path",
)


class TaskUpdate(BaseModel):
    task_id: int = Field(description="ID of the step or task to update")
    status: Optional[
        Literal["pending", "in_progress", "blocked", "completed", "cancelled"]
    ] = Field(
        default=None,
        description=(
            "New status. Use blocked when execution cannot continue, and provide "
            "waiting_kind, waiting_reason and next_action; a blocked step becomes a "
            "task. When completing a task, provide result_summary, and result_path "
            "if a file was produced."
        ),
    )
    kind: Optional[Literal["task"]] = Field(
        default=None,
        description="Turn a step into a durable project task",
    )
    assignee: Optional[str] = Field(default=None, description="Agent ID or 'main'")
    description: Optional[str] = Field(
        default=None, description="Replace task description"
    )
    add_blocks: Optional[List[int]] = Field(
        default=None, description="Additional task IDs this task blocks"
    )
    add_blocked_by: Optional[List[int]] = Field(
        default=None, description="Additional task IDs that block this task"
    )
    active_form: Optional[str] = Field(
        default=None, description="Current progress, in plain language"
    )
    waiting_kind: Optional[Literal["user", "dependency", "paused", "error"]] = Field(
        default=None,
        description="Why blocked: user input, dependency, explicit pause, or failed recovery",
    )
    waiting_reason: Optional[str] = Field(
        default=None, description="Explain what prevents progress"
    )
    next_action: Optional[str] = Field(
        default=None, description="Concrete action needed to continue"
    )
    result_summary: Optional[str] = Field(
        default=None, description="Completed outcome and validation summary"
    )
    result_path: Optional[str] = Field(
        default=None, description="Path to the output file in this chat's workspace"
    )


class TaskUpdateTool(Tool):
    name: str = "TaskUpdateTool"
    tool_name: str = "update_task"
    group: ToolGroup = ToolGroup.TASKS

    def forward(
        self,
        ctx: RunContext[AgentDeps],
        updates: Annotated[
            List[TaskUpdate],
            Field(
                min_length=1,
                description="One entry per step or task; put related changes in one call.",
            ),
        ],
    ) -> ToolResult:
        """Update the status, ownership, description, or dependencies of steps or tasks.

        Keep tasks current as you work. When pausing for a user decision, approval,
        or input, set status='blocked' with waiting_kind='user'; never imply that
        execution continues while waiting. If the user abandons a task, mark it
        cancelled. Reuse existing tasks rather than creating duplicates.
        """
        db = get_database()
        chat_id = ctx.deps.chat_id
        # Check every entry first, so a bad one leaves the whole list untouched.
        targets, refused = self._resolve_targets(db, chat_id, updates)
        if refused:
            return refused

        applied: list[tuple[TaskModel, TaskModel]] = []
        for task, update in zip(targets, updates):
            updated = db.update_task(task.id, **self._changes(task, update, chat_id))
            if not updated:
                return ToolResult.error_result(
                    ToolErrorCode.UNKNOWN_ERROR,
                    f"Failed to update [#{task.id}]; {len(applied)} earlier "
                    "update(s) in this call were saved.",
                )
            applied.append((task, updated))

        self._notify_focal(applied, chat_id)
        return ToolResult.success_result(self._summary(db, applied))

    @staticmethod
    def _resolve_targets(
        db: Any, chat_id: str, updates: List[TaskUpdate]
    ) -> tuple[list[TaskModel], Optional[ToolResult]]:
        ids = [update.task_id for update in updates]
        if len(set(ids)) != len(ids):
            return [], ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "Each task can appear only once per call.",
            )
        project_id = resolve_project_id(chat_id)
        targets: list[TaskModel] = []
        for update in updates:
            task = db.get_task(update.task_id)
            if not task:
                return [], ToolResult.error_result(
                    ToolErrorCode.NOT_FOUND, f"Task [#{update.task_id}] not found."
                )
            if not project_id or task.project_id != project_id:
                return [], ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Task [#{task.id}] does not belong to the current project.",
                )
            if task.kind == "step" and task.chat_id != chat_id:
                return [], ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Step [#{task.id}] belongs to another chat.",
                )
            linked = [*(update.add_blocks or []), *(update.add_blocked_by or [])]
            stays_step = (
                task.kind == "step" and not update.kind and update.status != "blocked"
            )
            if linked and stays_step:
                return [], ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Step [#{task.id}] cannot have dependencies. "
                    "Set kind='task' to promote it.",
                )
            if refused := reject_bad_dependencies(db, project_id, linked):
                return [], refused
            targets.append(task)
        return targets, None

    @staticmethod
    def _changes(task: TaskModel, update: TaskUpdate, chat_id: str) -> dict[str, Any]:
        changes: dict[str, Any] = {
            field: value
            for field in _COPIED_FIELDS
            if (value := getattr(update, field)) is not None
        }
        if not task.chat_id:
            changes["chat_id"] = chat_id
        if update.status is not None:
            changes["status"] = update.status
            changes["completed_at"] = (
                datetime.now(timezone.utc) if update.status == "completed" else None
            )
            # A wait outlives the turn, and only tasks reach the board and Regent.
            if update.status == "blocked":
                changes["kind"] = "task"
        if update.add_blocks:
            changes["blocks"] = list(set(task.blocks) | set(update.add_blocks))
        if update.add_blocked_by:
            changes["blocked_by"] = list(
                set(task.blocked_by) | set(update.add_blocked_by)
            )
        return changes

    @staticmethod
    def _notify_focal(applied: list[tuple[TaskModel, TaskModel]], chat_id: str) -> None:
        finished_chats: set[str] = set()
        for task, updated in applied:
            if updated.kind == "step":
                continue
            newly_needs_user = (
                updated.status == "blocked"
                and updated.waiting_kind in ATTENTION_WAITING_KINDS
                and (
                    task.status != "blocked"
                    or task.waiting_kind != updated.waiting_kind
                    or task.waiting_reason != updated.waiting_reason
                )
            )
            if newly_needs_user:
                notify_focal_of_blocked_task(updated, updated.chat_id or chat_id)
            if (
                updated.chat_id
                and updated.status in _CLOSED
                and task.status not in _CLOSED
            ):
                finished_chats.add(updated.chat_id)
        for finished_chat in finished_chats:
            notify_focal_of_finished_session(finished_chat)

    @staticmethod
    def _summary(db: Any, applied: list[tuple[TaskModel, TaskModel]]) -> str:
        lines = []
        for task, updated in applied:
            line = f"[#{updated.id}] {updated.title} — {updated.status}"
            if task.kind == "step" and updated.kind == "task":
                line += " (now a project task)"
            lines.append(line)
        msg = "Updated:\n" + "\n".join(lines)

        finished = [
            updated
            for _, updated in applied
            if updated.kind != "step" and updated.status == "completed"
        ]
        if finished and not db.list_tasks(project_id=finished[0].project_id):
            msg += (
                "\n\n**All project tasks completed.** Use manage_goal(action='status') "
                "to verify the goal or manage_goal(action='clear') to close it."
            )
        return msg
