"""Regent's dispatch: send work to project sessions, or start new ones."""

from typing import Annotated, Any, Optional

from pydantic import Field
from pydantic_ai import RunContext
from pydantic_ai.messages import ModelRequest, UserPromptPart

from suzent.a2a import agent_bridge
from suzent.core.agent_deps import AgentDeps
from suzent.core.focal_agent import FOCAL_CHAT_ID, is_focal_chat
from suzent.database import get_database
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


def users_words_this_turn(ctx: RunContext[AgentDeps]) -> str:
    """What the user typed to Regent in this turn, without injected context.

    Wake-ups and session reports arrive as system reminders, so a turn they
    started has no words of the user's and nothing is quoted.
    """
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
                text = strip_system_reminders(_prompt_text(part)).strip()
                if text:
                    words.append(text)
    return "\n\n".join(words)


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
            Field(description="With agent_id='new': title of the new session."),
        ] = None,
        task_title: Annotated[
            Optional[str],
            Field(
                description="With agent_id='new': create a task bound to the new session."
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
    ) -> ToolResult:
        current_chat_id = _require_chat_id(ctx)
        if not is_focal_chat(get_database().get_chat(current_chat_id)):
            return ToolResult.error_result(
                ToolErrorCode.PERMISSION_DENIED,
                "agent_dispatch belongs to Regent; use agent_send.",
            )
        user_words = users_words_this_turn(ctx) if include_user_message else ""
        content = handoff_text(user_words, message.strip())
        if agent_id == NEW_AGENT_ID:
            return self._start_primary_session(
                current_chat_id,
                content,
                project_id,
                title,
                task_title,
                acp_agent_id,
                note=message.strip(),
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
        return await self._deliver(current_chat_id, agent_id, content, False)

    @staticmethod
    def _start_primary_session(
        current_chat_id: str,
        message: str,
        project_ref: Optional[str],
        title: Optional[str],
        task_title: Optional[str],
        acp_agent_id: Optional[str] = None,
        note: str = "",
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
        chat_title = (title or "").strip() or task_title or (note or message)[:60]
        new_chat_id = db.create_chat(
            title=chat_title,
            config=config,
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

        record, _ = enqueue_agent_message(
            sender_chat_id=current.id,
            target_chat_id=new_chat_id,
            content=message,
        )
        summary = f"Started session '{new_chat_id}' in project '{project.slug}'"
        summary += f" on ACP agent '{acp_agent_id}'." if acp_agent_id else "."
        if task is not None:
            summary += f" Bound task [#{task.id}]."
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
                "status": record["status"],
            },
        )
