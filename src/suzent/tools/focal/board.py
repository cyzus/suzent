"""Regent's board governance: stale tasks, session states, projects and next steps.

Only Regent is equipped with this tool, and it refuses any other chat. It
provides reversible, non-destructive governance actions across visible user
projects — never hard-deleting projects, sessions, or tasks.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.core.chat_status import (
    _pending_question_chats,
    is_tracked_chat,
    notify_chat_status_changed,
    set_resolved,
)
from suzent.core.focal_agent import (
    ATTENTION_WAITING_KINDS,
    is_focal_chat,
    is_focal_chat_id,
)
from suzent.core.regent_next_steps import MAX_NEXT_STEPS, dismissed_titles
from suzent.database import ChatModel, ProjectModel, get_database
from suzent.database.models import NextStepModel
from suzent.logger import get_logger
from suzent.tools.agents.agent_lifecycle_tools import (
    _accessible_agent,
    _agent_is_active,
    _remote_transport,
)
from suzent.tools.base import Tool, ToolErrorCode, ToolResult

logger = get_logger(__name__)

BoardAction = Literal[
    "update_task",
    "resolve_session",
    "reopen_session",
    "archive_session",
    "create_project",
    "move_session",
    "suggest_next_steps",
]
TaskStatus = Literal["pending", "in_progress", "blocked", "completed", "cancelled"]
WaitingKind = Literal["user", "dependency", "paused", "error"]


class NextStep(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=80,
        description=(
            "The work, as an instruction the user would give you, in their "
            "language: 'Run the full iOS build for the approval fix'."
        ),
    )
    why: str = Field(
        min_length=1,
        max_length=160,
        description="One sentence on why now, naming what it is based on.",
    )
    project: str = Field(default="", description="Id or slug of its project, if any.")


_SLUG_RE = re.compile(r"[^a-z0-9]+")
_MAX_PROJECT_NAME_CHARS = 120


def _slugify(name: str) -> str:
    slug = _SLUG_RE.sub("-", name.lower()).strip("-")
    return slug or "project"


def _normalize_slug(value: Optional[str], fallback_name: str) -> str:
    raw = (value or "").strip()
    return _slugify(raw or fallback_name)


def _normalize_working_directory(
    value: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    if value is None:
        return None, None
    raw = value.strip()
    if not raw:
        return None, None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        return None, "'working_directory' must be an absolute path."
    resolved = path.resolve()
    if not resolved.is_dir():
        return None, f"Folder not found: {resolved}"
    return str(resolved), None


def _invalidate_sandbox_sessions(chat_ids: list[str]) -> None:
    try:
        from suzent.sandbox import SandboxManager

        for chat_id in chat_ids:
            SandboxManager.invalidate_session(chat_id)
    except Exception as exc:
        logger.debug("Failed to invalidate sandbox sessions for moved chats: {}", exc)


def _has_active_work(chat_ids: list[str]) -> bool:
    """Whether any chat in *chat_ids* has a live turn, running command, or active child sub-agent."""
    from suzent.core.background_commands import get_background_commands
    from suzent.core.subagent_runner import list_active_tasks

    id_set = set(chat_ids)
    if any(_agent_is_active(cid) for cid in chat_ids):
        return True
    if any(
        getattr(task, "parent_chat_id", None) in id_set
        or getattr(task, "chat_id", None) in id_set
        for task in list_active_tasks()
    ):
        return True
    bg = get_background_commands()
    return any(
        cmd.get("status") == "running"
        for cid in chat_ids
        for cmd in bg.list_tasks(chat_id=cid)
    )


def _resolve_visible_project(ref: str) -> Optional[ProjectModel]:
    db = get_database()
    project = db.get_project(ref) or db.get_project_by_slug(ref)
    if project is None or project.archived or project.slug in db.HIDDEN_PROJECT_SLUGS:
        return None
    return project


def _resolve_governable_session(
    agent_id: Optional[str], current_chat_id: str
) -> ChatModel | ToolResult:
    ref = (agent_id or "").strip()
    if not ref:
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            "agent_id is required for this board action.",
        )
    if _remote_transport(ref) is not None:
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            "Board actions apply only to local project sessions, not remote peers.",
        )
    target = _accessible_agent(ref, current_chat_id)
    if target is None:
        return ToolResult.error_result(
            ToolErrorCode.NOT_FOUND, f"Session '{ref}' not found."
        )
    if is_focal_chat(target):
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            "Cannot apply session board actions to Regent itself.",
        )
    platform = str((target.config or {}).get("platform") or "").lower()
    if platform == "subagent":
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            "Sub-agent sessions follow their parent session and cannot be governed separately.",
        )
    return target


class FocalBoardTool(Tool):
    """Govern the cross-project board: tidy stale tasks, resolve/archive sessions, create projects, move sessions, and suggest next steps.

    Only Regent is equipped with it, and it refuses any other chat. All actions
    are non-destructive and reversible — nothing is hard-deleted.
    """

    name = "FocalBoardTool"
    display_name = "Manage board"
    tool_name = "manage_board"
    # Not user-configurable and not discoverable through ToolSearch: Focal only.
    group = ""
    deferrable = False
    session_guidance = (
        "Use manage_board to keep the cross-project board clean without deleting "
        "anything: close stale tasks with action='update_task' (status='completed' "
        "or 'cancelled'), clear a stale WAITING ON USER flag with "
        "action='resolve_session' (or undo with 'reopen_session'), tuck away a "
        "finished idle session with action='archive_session', create a new project "
        "with action='create_project', or move a session to another project with "
        "action='move_session'. Never resolve or archive a session that is still "
        "running or holding a live tool approval or user question. "
        "Use action='suggest_next_steps' for work nobody has started that clearly "
        "follows from what is on the board or in the user's own words: a check that "
        "was skipped, a follow-up a finished session left, something the user said "
        "they would do. Look before suggesting: read the session when its summary "
        "is not enough. Suggest nothing rather than something generic, never what "
        "a session is already doing or already asks the user, and do not announce "
        "suggestions in chat: the panel shows them. When the user starts one, its "
        "text arrives as their message; dispatch it like any other request."
    )

    def forward(
        self,
        ctx: RunContext[AgentDeps],
        action: Annotated[
            BoardAction,
            Field(
                description=(
                    "'update_task': update/close a task in any visible project. "
                    "'resolve_session': clear WAITING ON USER and mark a session resolved. "
                    "'reopen_session': undo resolve or archive on a session. "
                    "'archive_session': archive an idle session with no open tasks. "
                    "'create_project': create a new project. "
                    "'move_session': move an idle session to another project. "
                    "'suggest_next_steps': replace the work suggested on the user's "
                    "to-do panel; nothing begins until they press Start."
                )
            ),
        ],
        task_id: Annotated[
            Optional[int],
            Field(description="For 'update_task': numeric task ID."),
        ] = None,
        status: Annotated[
            Optional[TaskStatus],
            Field(
                description=(
                    "For 'update_task': new task status ('pending', 'in_progress', "
                    "'blocked', 'completed', or 'cancelled')."
                )
            ),
        ] = None,
        result_summary: Annotated[
            Optional[str],
            Field(
                description="For 'update_task': short summary explaining completion or cancellation."
            ),
        ] = None,
        active_form: Annotated[
            Optional[str],
            Field(
                description="For 'update_task': updated present-continuous progress text."
            ),
        ] = None,
        waiting_kind: Annotated[
            Optional[WaitingKind],
            Field(
                description=(
                    "For 'update_task' when status='blocked': why blocked "
                    "('user', 'dependency', 'paused', or 'error')."
                )
            ),
        ] = None,
        waiting_reason: Annotated[
            Optional[str],
            Field(
                description="For 'update_task' when status='blocked': concise blocker reason."
            ),
        ] = None,
        next_action: Annotated[
            Optional[str],
            Field(
                description="For 'update_task' when status='blocked': concrete next step."
            ),
        ] = None,
        agent_id: Annotated[
            Optional[str],
            Field(
                description=(
                    "For 'resolve_session', 'reopen_session', 'archive_session', "
                    "or 'move_session': target local session ID."
                )
            ),
        ] = None,
        project_id: Annotated[
            Optional[str],
            Field(description="For 'move_session': destination project ID or slug."),
        ] = None,
        name: Annotated[
            Optional[str],
            Field(description="For 'create_project': human-readable project name."),
        ] = None,
        slug: Annotated[
            Optional[str],
            Field(
                description=(
                    "For 'create_project': optional URL-safe slug (auto-derived from name if omitted)."
                )
            ),
        ] = None,
        working_directory: Annotated[
            Optional[str],
            Field(
                description=(
                    "For 'create_project': optional existing absolute host directory path "
                    "for the new project."
                )
            ),
        ] = None,
        next_steps: Annotated[
            Optional[list[NextStep]],
            Field(
                max_length=MAX_NEXT_STEPS,
                description=(
                    "For 'suggest_next_steps': most useful first. An empty list "
                    "clears the suggestions."
                ),
            ),
        ] = None,
    ) -> ToolResult:
        current_chat_id = ctx.deps.chat_id or ""
        if not is_focal_chat_id(current_chat_id):
            return ToolResult.error_result(
                ToolErrorCode.PERMISSION_DENIED,
                "manage_board belongs to Regent.",
            )

        if action == "update_task":
            return self._update_task(
                task_id=task_id,
                status=status,
                result_summary=result_summary,
                active_form=active_form,
                waiting_kind=waiting_kind,
                waiting_reason=waiting_reason,
                next_action=next_action,
            )
        if action == "resolve_session":
            return self._resolve_session(agent_id, current_chat_id)
        if action == "reopen_session":
            return self._reopen_session(agent_id, current_chat_id)
        if action == "archive_session":
            return self._archive_session(agent_id, current_chat_id)
        if action == "create_project":
            return self._create_project(name, slug, working_directory)
        if action == "move_session":
            return self._move_session(agent_id, project_id, current_chat_id)
        if action == "suggest_next_steps":
            return self._suggest_next_steps(next_steps, current_chat_id)

        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            f"Unknown action {action!r}.",
        )

    @staticmethod
    def _suggest_next_steps(
        steps: Optional[list[NextStep]], current_chat_id: str
    ) -> ToolResult:
        if steps is None:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "next_steps is required for action='suggest_next_steps'.",
            )
        dismissed = {title.casefold() for title in dismissed_titles()}
        rows: list[NextStepModel] = []
        for step in steps:
            title = " ".join(step.title.split())
            if title.casefold() in dismissed:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"The user already turned down '{title}'. Leave it out.",
                )
            project_id = None
            if ref := step.project.strip():
                project = _resolve_visible_project(ref)
                if project is None:
                    return ToolResult.error_result(
                        ToolErrorCode.NOT_FOUND, f"Project '{ref}' not found."
                    )
                project_id = project.id
            rows.append(
                NextStepModel(
                    title=title, why=" ".join(step.why.split()), project_id=project_id
                )
            )
        get_database().replace_next_steps(rows)
        notify_chat_status_changed(current_chat_id)
        logger.info("Regent suggested {} next steps", len(rows))
        return ToolResult.success_result(
            f"{len(rows)} next steps are on the user's to-do panel."
            if rows
            else "The user's to-do panel has no suggestions now.",
            metadata={"action": "suggest_next_steps", "count": len(rows)},
        )

    @staticmethod
    def _update_task(
        *,
        task_id: Optional[int],
        status: Optional[TaskStatus],
        result_summary: Optional[str],
        active_form: Optional[str],
        waiting_kind: Optional[WaitingKind],
        waiting_reason: Optional[str],
        next_action: Optional[str],
    ) -> ToolResult:
        if task_id is None:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "task_id is required for action='update_task'.",
            )
        db = get_database()
        task = db.get_task(task_id)
        if task is None:
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, f"Task [#{task_id}] not found."
            )
        project = db.get_project(task.project_id)
        if project is None or project.slug in db.HIDDEN_PROJECT_SLUGS:
            return ToolResult.error_result(
                ToolErrorCode.PERMISSION_DENIED,
                f"Task [#{task_id}] does not belong to a visible project.",
            )

        updates: dict[str, Any] = {}
        for key, value in (
            ("status", status),
            ("result_summary", result_summary),
            ("active_form", active_form),
            ("waiting_kind", waiting_kind),
            ("waiting_reason", waiting_reason),
            ("next_action", next_action),
        ):
            if value is not None:
                updates[key] = value

        if not updates:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "Provide at least one field to update (such as status or result_summary).",
            )

        effective_status = updates.get("status", task.status)
        if effective_status == "blocked":
            effective_kind = updates.get("waiting_kind", task.waiting_kind)
            effective_reason = (
                updates.get("waiting_reason")
                if "waiting_reason" in updates
                else task.waiting_reason
            )
            if not effective_kind or not (effective_reason or "").strip():
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Setting status='blocked' requires waiting_kind and waiting_reason.",
                )

        updated = db.update_task(task_id, **updates)
        if updated is None:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Failed to update task [#{task_id}].",
            )
        if updated.chat_id:
            notify_chat_status_changed(updated.chat_id)

        summary = f"Task [#{updated.id}] updated ({updated.status}) in project '{project.slug}'."
        if updated.result_summary:
            summary += f" Summary: {updated.result_summary}"
        return ToolResult.success_result(
            summary,
            metadata={
                "action": "update_task",
                "task_id": updated.id,
                "project_id": updated.project_id,
                "project_slug": project.slug,
                "chat_id": updated.chat_id,
                "status": updated.status,
            },
        )

    @staticmethod
    def _resolve_session(agent_id: Optional[str], current_chat_id: str) -> ToolResult:
        target = _resolve_governable_session(agent_id, current_chat_id)
        if isinstance(target, ToolResult):
            return target
        if not is_tracked_chat(target):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' is not a tracked project session.",
            )
        if _agent_is_active(target.id):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' is currently running; wait for it to finish or stop it first.",
            )
        if (target.config or {}).get("_pending_approvals"):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' is holding a pending tool approval; only the user can answer it (or stop the session).",
            )
        if target.id in _pending_question_chats():
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' is waiting on a live user question; only the user can answer it (or stop the session).",
            )

        if not set_resolved(target.id, True):
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, f"Session '{target.id}' not found."
            )

        db = get_database()
        open_blocked = [
            task
            for task in db.list_tasks(project_id=target.project_id, chat_id=target.id)
            if task.status == "blocked" and task.waiting_kind in ATTENTION_WAITING_KINDS
        ]
        msg = f"Session '{target.id}' ({target.title or 'Untitled'}) marked resolved; WAITING ON USER cleared."
        if open_blocked:
            ids = ", ".join(f"#{task.id}" for task in open_blocked)
            msg += (
                f" Note: blocked task(s) {ids} remain bound to this session; "
                "update or close them with manage_board(action='update_task', ...) if no longer needed."
            )
        return ToolResult.success_result(
            msg,
            metadata={
                "action": "resolve_session",
                "agent_id": target.id,
                "agent_title": target.title,
                "open_blocked_task_ids": [task.id for task in open_blocked],
            },
        )

    @staticmethod
    def _reopen_session(agent_id: Optional[str], current_chat_id: str) -> ToolResult:
        target = _resolve_governable_session(agent_id, current_chat_id)
        if isinstance(target, ToolResult):
            return target
        db = get_database()
        unarchived = False
        if target.archived:
            db.update_chat(target.id, archived=False, reindex=False)
            unarchived = True
        set_resolved(target.id, False)
        if unarchived:
            notify_chat_status_changed(target.id)
        detail = "unarchived and reopened" if unarchived else "reopened"
        return ToolResult.success_result(
            f"Session '{target.id}' ({target.title or 'Untitled'}) {detail}.",
            metadata={
                "action": "reopen_session",
                "agent_id": target.id,
                "agent_title": target.title,
                "unarchived": unarchived,
            },
        )

    @staticmethod
    def _archive_session(agent_id: Optional[str], current_chat_id: str) -> ToolResult:
        target = _resolve_governable_session(agent_id, current_chat_id)
        if isinstance(target, ToolResult):
            return target
        if not is_tracked_chat(target):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' is not a tracked project session and cannot be archived here.",
            )
        db = get_database()
        related_chat_ids = [
            target.id,
            *db.get_subagent_chat_ids_for_parent_chat(target.id),
        ]
        if _has_active_work(related_chat_ids):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' (or a child sub-agent / background command) is currently running; wait for it to finish or stop it first.",
            )
        if (target.config or {}).get("_pending_approvals"):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' is holding a pending tool approval and cannot be archived.",
            )
        if target.id in _pending_question_chats():
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' has an unanswered live question and cannot be archived.",
            )

        open_tasks = db.list_tasks(project_id=target.project_id, chat_id=target.id)
        if open_tasks:
            ids = ", ".join(f"#{task.id}" for task in open_tasks)
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' still has open task(s) ({ids}). "
                "Close or cancel them with manage_board(action='update_task', ...) before archiving.",
            )

        if target.archived:
            set_resolved(target.id, True)
            return ToolResult.success_result(
                f"Session '{target.id}' is already archived.",
                metadata={
                    "action": "archive_session",
                    "agent_id": target.id,
                    "agent_title": target.title,
                    "archived": True,
                },
            )

        if not db.update_chat(target.id, archived=True, reindex=False):
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, f"Session '{target.id}' not found."
            )
        set_resolved(target.id, True)
        try:
            import asyncio
            from suzent.core.worktree_manager import cleanup_chat_worktree_if_safe

            loop = asyncio.get_running_loop()
            loop.create_task(
                cleanup_chat_worktree_if_safe(
                    target.id,
                    config=dict(target.config or {}),
                    working_directory=target.working_directory,
                    reason="archive",
                )
            )
        except RuntimeError:
            pass
        return ToolResult.success_result(
            f"Session '{target.id}' ({target.title or 'Untitled'}) archived (reversible via reopen_session).",
            metadata={
                "action": "archive_session",
                "agent_id": target.id,
                "agent_title": target.title,
                "archived": True,
            },
        )

    @staticmethod
    def _create_project(
        name: Optional[str],
        slug: Optional[str],
        working_directory: Optional[str],
    ) -> ToolResult:
        clean_name = (name or "").strip()
        if not clean_name:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "name is required for action='create_project'.",
            )
        if len(clean_name) > _MAX_PROJECT_NAME_CHARS:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Project name must be at most {_MAX_PROJECT_NAME_CHARS} characters.",
            )

        normalized_slug = _normalize_slug(slug, clean_name)
        db = get_database()
        if normalized_slug in db.SYSTEM_PROJECT_SLUGS:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Slug '{normalized_slug}' is reserved for a system project.",
            )

        existing = db.get_project_by_slug(normalized_slug)
        if existing is not None:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"A project with slug '{normalized_slug}' already exists (id '{existing.id}', name '{existing.name}').",
                metadata={
                    "existing_project_id": existing.id,
                    "existing_project_slug": existing.slug,
                },
            )

        resolved_wd, wd_error = _normalize_working_directory(working_directory)
        if wd_error:
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, wd_error)

        project_id = db.create_project(name=clean_name, slug=normalized_slug)
        if resolved_wd:
            db.update_project(project_id, working_directory=resolved_wd)
        project = db.get_project(project_id)
        if project is None:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, "Created project could not be loaded."
            )

        msg = f"Created project '{project.name}' (slug `{project.slug}`, id `{project.id}`)."
        if project.working_directory:
            msg += f" Working directory: {project.working_directory}"
        return ToolResult.success_result(
            msg,
            metadata={
                "action": "create_project",
                "project_id": project.id,
                "project_slug": project.slug,
                "project_name": project.name,
                "working_directory": project.working_directory,
            },
        )

    @staticmethod
    def _move_session(
        agent_id: Optional[str],
        project_ref: Optional[str],
        current_chat_id: str,
    ) -> ToolResult:
        target = _resolve_governable_session(agent_id, current_chat_id)
        if isinstance(target, ToolResult):
            return target
        ref = (project_ref or "").strip()
        if not ref:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "project_id is required for action='move_session'.",
            )
        db = get_database()
        dest = _resolve_visible_project(ref)
        if dest is None:
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, f"Project '{ref}' not found."
            )
        if dest.slug == db.SOCIAL_PROJECT_SLUG and not db._is_social_platform(
            target.config
        ):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "Only social channel sessions belong in the system 'social' project.",
            )

        if target.project_id == dest.id:
            return ToolResult.success_result(
                f"Session '{target.id}' is already in project '{dest.slug}'.",
                metadata={
                    "action": "move_session",
                    "agent_id": target.id,
                    "agent_title": target.title,
                    "project_id": dest.id,
                    "project_slug": dest.slug,
                    "project_name": dest.name,
                    "moved": False,
                },
            )

        moved_chat_ids = [
            target.id,
            *db.get_subagent_chat_ids_for_parent_chat(target.id),
        ]
        if _has_active_work(moved_chat_ids):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Session '{target.id}' (or a child sub-agent / background command) is currently running; wait for it to finish or stop it before moving.",
            )
        if any(
            bool((chat.config or {}).get("heartbeat_enabled"))
            for cid in moved_chat_ids
            if (chat := db.get_chat(cid)) is not None
        ):
            conflict = db.find_heartbeat_enabled_chat_in_project(
                dest.id, exclude_chat_ids=set(moved_chat_ids)
            )
            if conflict is not None:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Heartbeat is already enabled on session '{conflict.title}' ({conflict.id}) "
                    f"in project '{dest.slug}'. Disable it there before moving.",
                )

        if not db.link_chat_to_project(target.id, dest.id):
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, f"Session '{target.id}' not found."
            )
        _invalidate_sandbox_sessions(moved_chat_ids)
        notify_chat_status_changed(target.id)

        return ToolResult.success_result(
            f"Moved session '{target.id}' ({target.title or 'Untitled'}) to project '{dest.name}' (`{dest.slug}`).",
            metadata={
                "action": "move_session",
                "agent_id": target.id,
                "agent_title": target.title,
                "project_id": dest.id,
                "project_slug": dest.slug,
                "project_name": dest.name,
                "moved": True,
            },
        )
