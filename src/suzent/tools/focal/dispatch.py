"""Regent's dispatch: send work to project sessions, or start new ones."""

import mimetypes
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import Field
from pydantic_ai import RunContext
from pydantic_ai.messages import ModelRequest, UserPromptPart

from suzent.a2a import agent_bridge
from suzent.core.agent_deps import AgentDeps
from suzent.core.focal_agent import FOCAL_CHAT_ID, is_focal_chat
from suzent.core.providers.helpers import get_enabled_models_from_db
from suzent.database import generate_chat_title, get_database
from suzent.tools.agents.agent_lifecycle_tools import (
    NEW_AGENT_ID,
    AgentSendTool,
    _require_chat_id,
)
from suzent.tools.base import ToolErrorCode, ToolResult

# The desktop splits a hand-off on these lines (lib/focalAgent.ts), so the
# session shows the user's words as theirs and Regent's note as Regent's.
USER_WORDS_HEADER = "[The user's own words to Regent]"
REGENT_NOTE_HEADER = "[Regent's note]"

_MAX_DISPATCH_ATTACHMENTS = 10
_MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024  # 25 MB per forwarded file


def users_words_this_turn(ctx: RunContext[AgentDeps]) -> str:
    """What the user typed to Regent in this turn, without injected context.

    Wake-ups and session reports arrive as system reminders, so a turn they
    started has no words of the user's and nothing is quoted.
    """
    from suzent.core.chat_processor import _strip_attachment_annotations
    from suzent.core.system_reminder import strip_system_reminders

    start = getattr(ctx.deps, "turn_start_index", None)
    if start is None:
        return ""
    words: list[str] = []
    for message in list(getattr(ctx, "messages", None) or [])[start:]:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if isinstance(part, UserPromptPart):
                stripped = _strip_attachment_annotations(_prompt_text(part))
                text = strip_system_reminders(stripped).strip()
                if text:
                    words.append(text)
    return "\n\n".join(words)


def user_attachments_this_turn(ctx: RunContext[AgentDeps]) -> list[str]:
    """Paths of files/images the user attached to Regent in this turn."""
    from suzent.core.chat_processor import _extract_attachment_files

    start = getattr(ctx.deps, "turn_start_index", None)
    if start is None:
        return []
    paths: list[str] = []
    seen: set[str] = set()
    for message in list(getattr(ctx, "messages", None) or [])[start:]:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if not isinstance(part, UserPromptPart):
                continue
            for item in _extract_attachment_files(_prompt_text(part)):
                path = str(item.get("path") or "").strip()
                if path and path not in seen:
                    seen.add(path)
                    paths.append(path)
    return paths


def _resolve_attachment_path(ctx: RunContext[AgentDeps], raw_path: str) -> Path:
    resolver = getattr(ctx.deps, "path_resolver", None)
    if resolver is not None and raw_path.startswith(
        ("/workspace/", "/shared/", "/mnt/")
    ):
        return Path(resolver.resolve(raw_path)).resolve()
    return Path(raw_path).expanduser().resolve()


def _resolve_dispatch_attachments(
    ctx: RunContext[AgentDeps],
    attachments: Optional[list[str]],
    *,
    include_user_message: bool,
) -> list[dict[str, Any]] | ToolResult:
    """Validate and resolve file paths into forwarded attachment descriptors."""
    explicit = attachments is not None
    raw_paths = (
        list(attachments)
        if explicit
        else (user_attachments_this_turn(ctx) if include_user_message else [])
    )
    if not raw_paths:
        return []
    if len(raw_paths) > _MAX_DISPATCH_ATTACHMENTS:
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            f"At most {_MAX_DISPATCH_ATTACHMENTS} attachments may be forwarded at once.",
        )

    resolved_items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_paths:
        cleaned = str(raw or "").strip()
        if not cleaned:
            if explicit:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Attachment paths must be non-empty strings.",
                )
            continue
        try:
            path = _resolve_attachment_path(ctx, cleaned)
        except Exception as exc:
            if explicit:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_PATH,
                    f"Invalid attachment path '{cleaned}': {exc}",
                )
            continue
        if not path.exists():
            if explicit:
                return ToolResult.error_result(
                    ToolErrorCode.FILE_NOT_FOUND,
                    f"Attachment not found: '{cleaned}'.",
                )
            continue
        if not path.is_file():
            if explicit:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Attachment must be a file, not a directory: '{cleaned}'.",
                )
            continue
        size = path.stat().st_size
        if size > _MAX_ATTACHMENT_BYTES:
            if explicit:
                return ToolResult.error_result(
                    ToolErrorCode.FILE_TOO_LARGE,
                    f"Attachment '{path.name}' exceeds the 25 MB limit.",
                )
            continue
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        resolved_items.append(
            {
                "source_path": key,
                "filename": path.name,
                "mime_type": mime_type,
                "size": size,
            }
        )
    return resolved_items


def _prompt_text(part: UserPromptPart) -> str:
    content: Any = part.content
    if isinstance(content, str):
        return content
    return "".join(item for item in content if isinstance(item, str))


def handoff_text(user_words: str, note: str) -> str:
    """The user's request word for word, then what Regent adds, each labelled."""
    if not user_words.strip():
        return note
    return f"{USER_WORDS_HEADER}\n{user_words.strip()}\n\n{REGENT_NOTE_HEADER}\n{note}"


class FocalDispatchTool(AgentSendTool):
    """Send work to a project session, or start a new session in a project.

    Only Regent is equipped with it, and it refuses any other chat. Messages
    always go out asynchronously, and replies wake you later.
    """

    name = "FocalDispatchTool"
    display_name = "Dispatch to sessions"
    tool_name = "agent_dispatch"
    # Not user-configurable and not discoverable through ToolSearch: Focal only.
    group = ""
    deferrable = False

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        agent_id: Annotated[
            str,
            Field(
                description=(
                    "Session ID from agent_list, or 'new' with project_id to start "
                    "a session in that project."
                )
            ),
        ],
        message: Annotated[
            str,
            Field(min_length=1, max_length=20_000, description="Message to deliver."),
        ],
        project_id: Annotated[
            Optional[str],
            Field(description="With agent_id='new': target project ID or slug."),
        ] = None,
        title: Annotated[
            Optional[str],
            Field(
                description=(
                    "With agent_id='new': short user-facing sidebar title "
                    "(6-12 Chinese chars or 3-5 English words). Lead with the "
                    "topic in plain language; avoid internal code identifiers "
                    "or file paths, do not repeat the project name, and omit "
                    "dates unless tied to a fixed event or release."
                )
            ),
        ] = None,
        task_title: Annotated[
            Optional[str],
            Field(
                description=(
                    "With agent_id='new': concise actionable title for a task "
                    "bound to the new session."
                )
            ),
        ] = None,
        acp_agent_id: Annotated[
            Optional[str],
            Field(
                description=(
                    "With agent_id='new': run the session on a configured ACP "
                    "agent from agent_list(status='acp'), such as a coding agent, "
                    "instead of Suzent's own. No task_title: ACP agents can't "
                    "update tasks."
                )
            ),
        ] = None,
        include_user_message: Annotated[
            bool,
            Field(
                description=(
                    "Attach the user's own message from this turn word for word, "
                    "with your message as a note after it. Leave on when passing "
                    "on what the user asked; turn off when the work is your own "
                    "idea, such as a nudge."
                )
            ),
        ] = True,
        attachments: Annotated[
            Optional[list[str]],
            Field(
                description=(
                    "Optional local file paths (images or documents) to pass as real "
                    "attachments to the target session (up to 10 files). When omitted "
                    "and include_user_message is true, files attached by the user in "
                    "this turn are forwarded automatically; pass [] to forward none."
                )
            ),
        ] = None,
        model_override: Annotated[
            Optional[str],
            Field(
                description=(
                    "With agent_id='new' (native sessions only; omit with acp_agent_id): "
                    "optional enabled model ID for the new session, from the Models prompt "
                    "section or agent_list(status='models', query=...) (for example "
                    "'openai/gpt-4.1'). "
                    "Invalid or disabled IDs are rejected instead of falling back."
                )
            ),
        ] = None,
        isolation: Annotated[
            Literal["none", "worktree"],
            Field(
                description=(
                    "With agent_id='new': 'none' (default) runs in the project's "
                    "working directory; 'worktree' creates an isolated git worktree "
                    "under ~/.suzent/worktrees on a fresh branch so changes stay "
                    "separate from the main checkout."
                )
            ),
        ] = "none",
    ) -> ToolResult:
        current_chat_id = _require_chat_id(ctx)
        if not is_focal_chat(get_database().get_chat(current_chat_id)):
            return ToolResult.error_result(
                ToolErrorCode.PERMISSION_DENIED,
                "agent_dispatch belongs to Regent; use agent_send.",
            )
        normalized_model = (model_override or "").strip() or None
        if normalized_model and agent_id != NEW_AGENT_ID:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "model_override is only supported when starting a new session (agent_id='new').",
            )
        if isolation != "none" and agent_id != NEW_AGENT_ID:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "isolation is only supported when starting a new session (agent_id='new').",
            )
        resolved_attachments = _resolve_dispatch_attachments(
            ctx, attachments, include_user_message=include_user_message
        )
        if isinstance(resolved_attachments, ToolResult):
            return resolved_attachments
        user_words = users_words_this_turn(ctx) if include_user_message else ""
        content = handoff_text(user_words, message.strip())
        if agent_id == NEW_AGENT_ID:
            return await self._start_primary_session(
                current_chat_id,
                content,
                project_id,
                title,
                task_title,
                acp_agent_id,
                note=message.strip(),
                user_words=user_words,
                attachments=resolved_attachments,
                model_override=normalized_model,
                isolation=isolation,
            )
        # Regent never parks a turn on another agent: a turn held open would
        # also hold back the wake-ups and session reports queued behind it.
        if agent_bridge.parse_address(agent_id):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "External agents answer only by blocking until they finish, "
                "which Regent does not do. Ask a project session to delegate "
                "to this agent instead.",
            )
        return await self._deliver(
            current_chat_id,
            agent_id,
            content,
            False,
            attachments=resolved_attachments or None,
        )

    @staticmethod
    async def _start_primary_session(
        current_chat_id: str,
        message: str,
        project_ref: Optional[str],
        title: Optional[str],
        task_title: Optional[str],
        acp_agent_id: Optional[str] = None,
        note: str = "",
        user_words: str = "",
        attachments: Optional[list[dict[str, Any]]] = None,
        model_override: Optional[str] = None,
        isolation: Literal["none", "worktree"] = "none",
    ) -> ToolResult:
        """Start a primary session in a project and wake it.

        A native session runs in Smart mode. An ACP session runs in Ask mode:
        ACP has no Smart reviewer, so its auto mode would allow every request.
        Unanswered approvals there fail closed after a timeout.
        """
        db = get_database()
        current = db.get_chat(current_chat_id)
        if not project_ref:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "project_id is required when agent_id is 'new'.",
            )
        project = db.get_project(project_ref) or db.get_project_by_slug(project_ref)
        if project is None or project.archived:
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, f"Project '{project_ref}' not found."
            )

        task_title = (task_title or "").strip()
        config: dict[str, object] = {
            "permission_mode": "auto",
            "parent_chat_id": current.id,
            "spawned_by_focal": current.id == FOCAL_CHAT_ID,
        }
        acp_agent_id = (acp_agent_id or "").strip()
        if acp_agent_id:
            if model_override:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "model_override is not supported with acp_agent_id.",
                )
            if task_title:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Leave task_title out for an ACP session: ACP agents can't "
                    "update tasks, so it would stay in progress for good.",
                )
            from suzent.acp.registry import ACPAgentRegistry

            try:
                agent = ACPAgentRegistry().get(acp_agent_id)
            except KeyError:
                return ToolResult.error_result(
                    ToolErrorCode.NOT_FOUND,
                    f"No ACP agent '{acp_agent_id}'; see agent_list(status='acp').",
                )
            if not agent.available:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"ACP agent '{agent.id}' is not installed. Ask the user to set "
                    "it up in Settings → ACP Agents.",
                )
            config.update(
                {
                    "runtime": "acp",
                    "acp_agent_id": agent.id,
                    "permission_mode": "default",
                }
            )
        elif model_override:
            enabled_models = get_enabled_models_from_db()
            if model_override not in enabled_models:
                if len(enabled_models) <= 15:
                    models_list = ", ".join(f"'{m}'" for m in enabled_models)
                    hint = f"Enabled models: {models_list}."
                else:
                    hint = (
                        f"{len(enabled_models)} models are enabled; call "
                        "agent_list(status='models', query=...) to look up valid IDs."
                    )
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"model_override '{model_override}' is not enabled. {hint}",
                    metadata={
                        "model_override": model_override,
                        "enabled_models": enabled_models[:15],
                        "total_enabled_models": len(enabled_models),
                    },
                )
            config["model"] = model_override

        explicit_title = (title or "").strip() or task_title
        if explicit_title:
            chat_title = explicit_title
            config["auto_title"] = False
            config["title_source"] = "dispatch"
        else:
            fallback_source = (note or user_words or message).strip()
            chat_title = generate_chat_title(fallback_source, max_length=32)
            config["title_source"] = "auto_provisional"
        working_directory: Optional[str] = None
        worktree_branch: Optional[str] = None
        worktree_path: Optional[str] = None
        if isolation == "worktree":
            if not project.working_directory:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Project '{project.slug}' has no working directory configured for worktree isolation.",
                )
            import uuid
            from suzent.core.worktree_manager import create_worktree

            chat_uuid = str(uuid.uuid4())
            wt_info, wt_err = await create_worktree(
                project.working_directory,
                slug=f"wt-{chat_uuid[:8]}",
                branch_prefix="suzent",
            )
            if wt_err or wt_info is None:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    wt_err or "Failed to create worktree.",
                )
            working_directory = wt_info.worktree_path
            worktree_branch = wt_info.branch
            worktree_path = wt_info.worktree_path
            config.update(
                {
                    "isolation": "worktree",
                    "worktree_path": wt_info.worktree_path,
                    "worktree_branch": wt_info.branch,
                    "worktree_repo_root": wt_info.repo_root,
                    "worktree_base_commit": wt_info.base_commit,
                    "worktree_created_at": wt_info.created_at,
                }
            )
            if acp_agent_id:
                config["acp_cwd"] = wt_info.worktree_path
        else:
            chat_uuid = None

        new_chat_id = db.create_chat(
            title=chat_title,
            config=config,
            chat_id=chat_uuid,
            working_directory=working_directory,
            project_id=project.id,
        )
        task = (
            db.create_task(
                project_id=project.id,
                chat_id=new_chat_id,
                title=task_title,
                description=message,
                status="in_progress",
                assignee=new_chat_id,
            )
            if task_title
            else None
        )

        from suzent.core.agent_inbox import enqueue_agent_message

        enqueue_kwargs: dict[str, Any] = {
            "sender_chat_id": current.id,
            "target_chat_id": new_chat_id,
            "content": message,
        }
        if attachments:
            enqueue_kwargs["payload"] = {"attachments": attachments}
        record, _ = enqueue_agent_message(**enqueue_kwargs)
        summary = f"Started session '{new_chat_id}' in project '{project.slug}'"
        summary += f" on ACP agent '{acp_agent_id}'." if acp_agent_id else "."
        if worktree_branch:
            summary += f" Isolated worktree branch '{worktree_branch}'."
        if model_override:
            summary += f" Model: {model_override}."
        if task is not None:
            summary += f" Bound task [#{task.id}]."
        if attachments:
            summary += f" Forwarded {len(attachments)} attachment(s)."
        return ToolResult.success_result(
            summary,
            metadata={
                "message_id": record["message_id"],
                "agent_id": new_chat_id,
                "agent_title": chat_title,
                "project_id": project.id,
                "project_slug": project.slug,
                "task_id": task.id if task is not None else None,
                "acp_agent_id": config.get("acp_agent_id"),
                "model_override": model_override,
                "isolation": isolation,
                "worktree_path": worktree_path,
                "worktree_branch": worktree_branch,
                "attachments": [item["filename"] for item in (attachments or [])],
                "status": record["status"],
            },
        )
