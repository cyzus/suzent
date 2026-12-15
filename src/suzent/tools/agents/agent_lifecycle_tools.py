"""Tools for discovering, reading, messaging, and stopping agent sessions."""

import asyncio
import time
from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from pydantic import Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.core.focal_agent import FOCAL_CHAT_ID, is_focal_chat
from suzent.database import ChatModel, get_database
from suzent.a2a import agent_bridge
from suzent.a2a.agent_bridge import A2ABridgeError
from suzent.nodes.agent_transport import (
    PeerAgentTransport,
    PeerAgentTransportError,
    get_peer_agent_transport,
)
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.tools.recall.session_search_tool import (
    TranscriptRole,
    _parse_role_filter,
)

_MAX_TRANSCRIPT_CHARS = 20_000
_HIDDEN_AGENT_PLATFORMS = {"dream", "subagent_wakeup"}
NEW_AGENT_ID = "new"


def _require_chat_id(ctx: RunContext[AgentDeps]) -> Optional[str]:
    return ctx.deps.chat_id or None


def _remote_transport(agent_id: str) -> Optional[PeerAgentTransport]:
    transport = get_peer_agent_transport()
    return transport if transport.peer_id(agent_id) else None


def _resolve_agent_chat(agent_id: str) -> Optional[ChatModel]:
    """Resolve a stable chat ID, accepting legacy sub-agent task IDs."""
    db = get_database()
    chat = db.get_chat(agent_id)
    if chat is not None:
        return chat
    records = db.list_subagent_task_records(task_id=agent_id, limit=1)
    return db.get_chat(records[0]["chat_id"]) if records else None


def _accessible_agent(agent_id: str, current_chat_id: str) -> Optional[ChatModel]:
    db = get_database()
    current = db.get_chat(current_chat_id)
    target = _resolve_agent_chat(agent_id)
    if current is None or target is None:
        return None
    platform = str((target.config or {}).get("platform") or "").lower()
    if platform in _HIDDEN_AGENT_PLATFORMS:
        return None
    if target.id == current.id:
        return target
    if is_focal_chat(current):
        return target
    if current.project_id and target.project_id == current.project_id:
        return target
    return None


def _sendable_agent(agent_id: str, current_chat_id: str) -> Optional[ChatModel]:
    """An agent this chat may message: any it can access, plus the Focal Agent.

    Any session may report to the Focal Agent, but not read its conversation,
    which spans every project, or stop its turns.
    """
    target = _accessible_agent(agent_id, current_chat_id)
    if target is not None:
        return target
    focal = _resolve_agent_chat(agent_id)
    if (
        focal is not None
        and is_focal_chat(focal)
        and get_database().get_chat(current_chat_id)
    ):
        return focal
    return None


def _agent_kind(chat: ChatModel) -> str:
    platform = str((chat.config or {}).get("platform") or "").lower()
    if platform == "subagent":
        return "subagent"
    if platform == "cron":
        return "cron"
    if platform == "suzent":
        return "remote"
    if platform == "focal":
        return "focal"
    if platform in {"social", "telegram", "slack", "discord", "feishu", "wechat"}:
        return "social"
    return "interactive"


def _agent_is_active(chat_id: str) -> bool:
    from suzent.core.run_state import is_running
    from suzent.core.stream_registry import is_background_streaming, stream_controls
    from suzent.core.subagent_runner import list_active_tasks

    control = stream_controls.get(chat_id)
    if control is not None and not control.completed_event.is_set():
        return True
    if is_running(chat_id) or is_background_streaming(chat_id):
        return True
    return any(task.chat_id == chat_id for task in list_active_tasks())


def _elapsed_from_timestamp(started: Any) -> tuple[Optional[int], Optional[str]]:
    """Compute non-negative elapsed seconds and formatted label from a datetime or ISO string."""
    from suzent.utils import format_elapsed

    if started is None:
        return None, None
    try:
        if isinstance(started, str):
            dt = datetime.fromisoformat(started)
        elif isinstance(started, datetime):
            dt = started
        else:
            return None, None
        now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
        seconds = max(0, int((now - dt).total_seconds()))
        return seconds, format_elapsed(seconds)
    except (ValueError, TypeError):
        return None, None


def _clip_label(text: Any, limit: int = 80) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _runtime_activity(chat_id: str) -> dict[str, Any]:
    """Read-only snapshot of live turn duration, background commands, and running sub-agents."""
    from suzent.core.background_commands import get_background_commands
    from suzent.core.stream_registry import stream_controls
    from suzent.core.subagent_runner import list_active_tasks
    from suzent.utils import format_elapsed

    turn_elapsed_seconds: Optional[int] = None
    turn_elapsed: Optional[str] = None
    control = stream_controls.get(chat_id)
    if control is not None and not control.completed_event.is_set():
        started_mono = getattr(control, "started_at", None)
        if isinstance(started_mono, (int, float)):
            turn_elapsed_seconds = max(0, int(time.monotonic() - started_mono))
            turn_elapsed = format_elapsed(turn_elapsed_seconds)

    running_commands: list[dict[str, Any]] = []
    for cmd in get_background_commands().list_tasks(chat_id=chat_id):
        if cmd.get("status") != "running":
            continue
        elapsed_seconds, elapsed = _elapsed_from_timestamp(cmd.get("started_at"))
        running_commands.append(
            {
                "command_id": cmd.get("command_id"),
                "description": _clip_label(
                    cmd.get("description") or cmd.get("command_id")
                ),
                "started_at": cmd.get("started_at"),
                "elapsed_seconds": elapsed_seconds,
                "elapsed": elapsed,
            }
        )

    running_subagents: list[dict[str, Any]] = []
    for task in list_active_tasks():
        if getattr(task, "chat_id", None) == chat_id and turn_elapsed_seconds is None:
            turn_elapsed_seconds, turn_elapsed = _elapsed_from_timestamp(
                getattr(task, "started_at", None)
            )
        if getattr(task, "parent_chat_id", None) != chat_id:
            continue
        started = getattr(task, "started_at", None)
        elapsed_seconds, elapsed = _elapsed_from_timestamp(started)
        running_subagents.append(
            {
                "task_id": getattr(task, "task_id", None),
                "chat_id": getattr(task, "chat_id", None),
                "description": _clip_label(getattr(task, "description", "")),
                "status": getattr(task, "status", "running"),
                "started_at": (
                    started.astimezone().isoformat()
                    if isinstance(started, datetime)
                    else None
                ),
                "elapsed_seconds": elapsed_seconds,
                "elapsed": elapsed,
            }
        )

    return {
        "turn_elapsed": turn_elapsed,
        "turn_elapsed_seconds": turn_elapsed_seconds,
        "running_commands": running_commands,
        "running_subagents": running_subagents,
    }


def _agent_record(chat: ChatModel) -> dict[str, Any]:
    config = chat.config or {}
    active = _agent_is_active(chat.id)
    runtime = _runtime_activity(chat.id)
    return {
        "agent_id": chat.id,
        "title": chat.title,
        "kind": _agent_kind(chat),
        "status": "active" if active else "idle",
        "project_id": chat.project_id,
        "parent_agent_id": config.get("parent_chat_id"),
        "updated_at": chat.updated_at.isoformat() if chat.updated_at else None,
        **runtime,
    }


def _with_project_summary(
    record: dict[str, Any], chat: Optional[ChatModel] = None
) -> dict[str, Any]:
    """Add project, open tasks, and waiting-state metadata for governance & filtering."""
    from suzent.core.chat_status import _pending_question_chats, chat_state
    from suzent.core.focal_agent import ATTENTION_WAITING_KINDS

    db = get_database()
    project_id = record.get("project_id")
    project = (
        db.get_project(project_id)
        if project_id and hasattr(db, "get_project")
        else None
    )
    tasks = (
        db.list_tasks(project_id=project_id, chat_id=record["agent_id"])
        if project_id and hasattr(db, "list_tasks")
        else []
    )
    target_chat = chat if chat is not None else db.get_chat(record["agent_id"])
    config = (target_chat.config or {}) if target_chat is not None else {}
    status_row = (
        db.get_chat_status(record["agent_id"])
        if hasattr(db, "get_chat_status")
        else None
    )
    blocked_task = next(
        (
            task
            for task in tasks
            if task.status == "blocked" and task.waiting_kind in ATTENTION_WAITING_KINDS
        ),
        None,
    )
    board_state, waiting_kind, waiting_reason = chat_state(
        running=record.get("status") == "active",
        holds_question=record["agent_id"] in _pending_question_chats(),
        holds_approval=bool(config.get("_pending_approvals")),
        blocked_task=blocked_task,
        status=status_row,
    )
    enriched: dict[str, Any] = {
        **record,
        "board_state": board_state,
        "waiting_kind": waiting_kind,
        "waiting_reason": waiting_reason,
    }
    if project_id:
        enriched.update(
            {
                "project_slug": project.slug if project else None,
                "project_name": project.name if project else None,
                "tasks": [
                    {
                        "id": task.id,
                        "title": task.title,
                        "status": task.status,
                        "waiting_kind": task.waiting_kind,
                        "waiting_reason": task.waiting_reason,
                    }
                    for task in tasks
                ],
            }
        )
    return enriched


def _format_runtime_items(record: dict[str, Any]) -> list[str]:
    """Compact summary fragments for running background commands and child sub-agents."""
    parts: list[str] = []
    for cmd in record.get("running_commands") or []:
        dur = f", {cmd['elapsed']}" if cmd.get("elapsed") else ""
        parts.append(f"cmd {cmd['description']!r} ({cmd['command_id']}{dur})")
    for sub in record.get("running_subagents") or []:
        dur = f", {sub['elapsed']}" if sub.get("elapsed") else ""
        parts.append(f"sub-agent {sub['description']!r} ({sub['status']}{dur})")
    return parts


def _format_agent(record: dict[str, Any]) -> str:
    title = str(record.get("title") or "Untitled agent").replace("\n", " ")
    if len(title) > 100:
        title = title[:97] + "..."
    status_label = record["status"]
    if status_label == "active" and record.get("turn_elapsed"):
        status_label = f"active ({record['turn_elapsed']})"
    line = f"- {record['agent_id']} · {record['kind']} · {status_label}"
    if record.get("board_state") == "waiting":
        kind = record.get("waiting_kind") or "reply"
        reason = record.get("waiting_reason")
        line += f" · WAITING ON USER ({kind}{': ' + reason if reason else ''})"
    if record.get("project_slug"):
        line += f" · [{record['project_slug']}]"
    line += f"\n  {title}"
    runtime_parts = _format_runtime_items(record)
    if runtime_parts:
        line += "\n  running: " + "; ".join(runtime_parts)
    for task in record.get("tasks") or []:
        line += f"\n  #{task['id']} {task['status']}: {task['title']}"
        if task.get("waiting_reason"):
            line += f" (waiting on {task['waiting_kind']}: {task['waiting_reason']})"
    if snippet := record.get("snippet"):
        line += f"\n  match: {_clip_label(snippet, 240)}"
    if context := record.get("context"):
        ctx_lines = [
            f"    [{m.get('role', '?')}] {_clip_label(m.get('text', ''), 200)}"
            for m in context[:5]
            if (m.get("text") or "").strip()
        ]
        if ctx_lines:
            line += "\n  context:\n" + "\n".join(ctx_lines)
    return line


def _format_bounded_transcript(
    messages: list[dict[str, str]],
) -> tuple[str, int, bool]:
    """Render recent visible messages without letting one agent exhaust context."""
    from suzent.database.search import bound_message_records

    selected, omitted, message_truncated = bound_message_records(
        messages, _MAX_TRANSCRIPT_CHARS
    )
    prefix = f"[... {omitted} earlier messages omitted ...]\n" if omitted else ""
    lines = [f"[{message['role']}] {message['text']}" for message in selected]
    return prefix + "\n".join(lines), omitted, message_truncated


class AgentListTool(Tool):
    """List agent sessions, configured ACP agents, or enabled models."""

    name = "AgentListTool"
    tool_name = "agent_list"
    group = ToolGroup.AGENT

    def forward(
        self,
        ctx: RunContext[AgentDeps],
        status: Annotated[
            Literal["active", "recent", "acp", "models"],
            Field(
                description=(
                    "'active' or 'recent': existing sessions you can message. "
                    "'acp': configured local ACP agents that can run work; the result "
                    "says how to start one. Checks installation only, not "
                    "authentication or handshake. "
                    "'models': enabled LLM model IDs usable for model_override "
                    "(combine with query to filter by provider or name)."
                )
            ),
        ] = "active",
        limit: Annotated[
            int,
            Field(ge=1, le=50, description="Maximum number of items to return."),
        ] = 20,
        project_id: Annotated[
            Optional[str],
            Field(
                description=(
                    "Optional project ID or slug to filter local sessions. "
                    "Omit for all accessible projects; non-Regent sessions are "
                    "always bounded to their own project."
                )
            ),
        ] = None,
        waiting_only: Annotated[
            bool,
            Field(
                description=(
                    "If true, return only local sessions currently waiting on the user "
                    "(approval, live question, blocked task, or pending reply). Use with "
                    "status='recent' to include idle waiting sessions."
                )
            ),
        ] = False,
        has_open_tasks: Annotated[
            bool,
            Field(
                description=(
                    "If true, return only local sessions with at least one open task "
                    "(pending, in_progress, or blocked)."
                )
            ),
        ] = False,
        query: Annotated[
            Optional[str],
            Field(
                description=(
                    "For sessions: full-text search across accessible local sessions "
                    "(SQLite FTS5 syntax; searches both active and past sessions, "
                    "rejected with status='acp'). "
                    "For status='models': case-insensitive space-separated terms "
                    "filtering enabled model IDs (e.g. 'claude opus' or 'gemini')."
                )
            ),
        ] = None,
        role_filter: Annotated[
            Optional[list[TranscriptRole]],
            Field(
                description=(
                    "With query: message roles to include in match context. "
                    "Defaults to ['user', 'assistant']; add 'tool' to include "
                    "tool output in the context window."
                )
            ),
        ] = None,
    ) -> ToolResult:
        project_filter_ref = (project_id or "").strip() or None
        search_query = (query or "").strip() or None
        if status == "models":
            if (
                project_filter_ref
                or waiting_only
                or has_open_tasks
                or role_filter is not None
            ):
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Session filters cannot be used with status='models'.",
                )
            from suzent.core.providers.helpers import get_enabled_models_from_db

            enabled = get_enabled_models_from_db()
            tokens = [tok.lower() for tok in (search_query or "").split() if tok]
            matched = (
                [m for m in enabled if all(tok in m.lower() for tok in tokens)]
                if tokens
                else list(enabled)
            )
            page = matched[:limit]
            has_more = len(matched) > limit
            current_model = getattr(ctx.deps, "model_id", None)
            header = f"Enabled models ({len(matched)} matched of {len(enabled)} enabled"
            if current_model:
                header += f"; current: {current_model}"
            header += "):"
            body = "\n".join(f"- `{m}`" for m in page) or "No matching enabled models."
            footer = ""
            if has_more:
                providers = sorted({m.split("/", 1)[0] for m in matched if "/" in m})
                footer = (
                    f"\nShowing first {len(page)} of {len(matched)}."
                    + (f" Providers: {', '.join(providers)}." if providers else "")
                    + " Pass query='<term>' to narrow results."
                )
            return ToolResult.success_result(
                f"{header}\n{body}{footer}",
                metadata={
                    "models": page,
                    "total_enabled": len(enabled),
                    "total_matched": len(matched),
                    "has_more": has_more,
                },
            )

        current_chat_id = _require_chat_id(ctx)
        db = get_database()
        current = db.get_chat(current_chat_id) if current_chat_id else None
        if current is None:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT, "No current agent is available."
            )

        if status == "acp":
            if (
                project_filter_ref
                or waiting_only
                or has_open_tasks
                or search_query
                or role_filter is not None
            ):
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Session filters and query cannot be used with status='acp'.",
                )
            from suzent.acp.registry import ACPAgentRegistry

            configured = ACPAgentRegistry().list_agents()
            records = [
                {
                    "acp_agent_id": agent.id,
                    "name": agent.name,
                    "description": agent.description,
                    "available": agent.available,
                }
                for agent in configured[:limit]
            ]
            lines = [
                f"- {record['acp_agent_id']} · {record['name']} · "
                f"{'installed' if record['available'] else 'not installed'}"
                + (f"\n  {record['description']}" if record["description"] else "")
                for record in records
            ]
            start = (
                "Start a project session on one with agent_dispatch(agent_id='new', "
                "project_id=..., acp_agent_id=<listed ID>, message=...) — omit "
                "model_override."
                if is_focal_chat(current)
                else "Start with agent(runtime='acp', acp_agent_id=<listed ID>, "
                "description=..., run_in_background=True) — omit subagent_type, "
                "tools_allowed, tools_denied, and model_override. Continue with "
                "agent_send(agent_id=<returned task ID>, message=...)."
            )
            return ToolResult.success_result(
                "Configured ACP agents (installation check only):\n"
                + ("\n".join(lines) or "No ACP agents configured.")
                + f"\n{start} These IDs cannot be messaged. "
                "If not installed, configure it in Settings → ACP Agents.",
                metadata={"acp_agents": records, "has_more": len(configured) > limit},
            )

        focal = is_focal_chat(current)
        resolved_project_id: Optional[str] = None
        if project_filter_ref:
            project = db.get_project(project_filter_ref) or db.get_project_by_slug(
                project_filter_ref
            )
            hidden_slugs = getattr(db, "HIDDEN_PROJECT_SLUGS", set())
            if project is None or project.slug in hidden_slugs:
                return ToolResult.error_result(
                    ToolErrorCode.NOT_FOUND,
                    f"Project '{project_filter_ref}' not found.",
                )
            if not focal and current.project_id != project.id:
                return ToolResult.error_result(
                    ToolErrorCode.PERMISSION_DENIED,
                    "You can only list sessions in your current project.",
                )
            resolved_project_id = project.id

        if search_query:
            roles = _parse_role_filter(role_filter)
            search_limit = max(limit * 4, 50)
            hits = db.search_chat_messages(
                search_query,
                limit=search_limit,
                role_filter=roles,
                exclude_chat_id=current.id,
            )
            records: list[dict[str, Any]] = []
            for hit in hits:
                target = _accessible_agent(str(hit["chat_id"]), current.id)
                if target is None:
                    continue
                if resolved_project_id and target.project_id != resolved_project_id:
                    continue
                rec = _with_project_summary(_agent_record(target), chat=target)
                if waiting_only and rec.get("board_state") != "waiting":
                    continue
                if has_open_tasks and not rec.get("tasks"):
                    continue
                rec["snippet"] = hit.get("snippet") or ""
                rec["context"] = hit.get("context") or []
                records.append(rec)

            has_more = len(records) > limit
            records = records[:limit]
            if not records:
                return ToolResult.success_result(
                    f"No accessible sessions matched '{search_query}'.",
                    metadata={
                        "query": search_query,
                        "match_count": 0,
                        "agents": [],
                        "has_more": False,
                    },
                )
            return ToolResult.success_result(
                f"Found {len(records)} session(s) matching '{search_query}':\n"
                + "\n".join(_format_agent(record) for record in records),
                metadata={
                    "query": search_query,
                    "match_count": len(records),
                    "agents": records,
                    "has_more": has_more,
                },
            )

        local_filters_active = bool(
            resolved_project_id or waiting_only or has_open_tasks
        )
        needs_summary = focal or waiting_only or has_open_tasks

        if status == "recent":
            fetch_limit = None if (waiting_only or has_open_tasks) else limit + 1
            if focal:
                if resolved_project_id:
                    summaries = db.list_chats(
                        limit=fetch_limit, project_id=resolved_project_id
                    )
                else:
                    summaries = db.list_chats(limit=fetch_limit)
                chats = [db.get_chat(summary.id) for summary in summaries]
            elif current.project_id:
                summaries = db.list_chats(
                    limit=fetch_limit,
                    project_id=resolved_project_id or current.project_id,
                )
                chats = [db.get_chat(summary.id) for summary in summaries]
            else:
                chats = [current]
            candidate_chats = [
                chat
                for chat in chats
                if chat is not None
                and str((chat.config or {}).get("platform") or "").lower()
                not in _HIDDEN_AGENT_PLATFORMS
            ]
        else:
            from suzent.core.stream_registry import (
                active_stream_queues,
                background_queues,
                stream_controls,
            )
            from suzent.core.subagent_runner import list_active_tasks

            active_ids = {
                *active_stream_queues,
                *background_queues,
                *stream_controls,
                *(task.chat_id for task in list_active_tasks()),
            }
            chats = [_accessible_agent(agent_id, current.id) for agent_id in active_ids]
            candidate_chats = [
                chat
                for chat in chats
                if chat is not None
                and _agent_is_active(chat.id)
                and (
                    resolved_project_id is None
                    or chat.project_id == resolved_project_id
                )
            ]

        chat_by_id = {chat.id: chat for chat in candidate_chats}
        records = [_agent_record(chat) for chat in candidate_chats]
        if status == "active":
            records.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
        if needs_summary:
            records = [
                _with_project_summary(record, chat=chat_by_id.get(record["agent_id"]))
                for record in records
            ]
        if waiting_only:
            records = [
                record for record in records if record.get("board_state") == "waiting"
            ]
        if has_open_tasks:
            records = [record for record in records if bool(record.get("tasks"))]

        # Both federation paths are delegation targets: Suzent peers reached by
        # pairing, and external agents reached by the open A2A protocol.
        # Local project/waiting/task filters apply only to local sessions.
        if not local_filters_active:
            remote_records = [
                *get_peer_agent_transport().list_agents(),
                *agent_bridge.list_agents(),
            ]
            if status == "active":
                remote_records = [
                    record
                    for record in remote_records
                    if record.get("status") == "ready"
                ]
            records = [*remote_records, *records]

        has_more = len(records) > limit
        records = records[:limit]
        if not records:
            return ToolResult.success_result(
                f"No {status} local or paired remote agents found.",
                metadata={"agents": [], "has_more": False},
            )
        return ToolResult.success_result(
            "Agents:\n" + "\n".join(_format_agent(record) for record in records),
            metadata={"agents": records, "has_more": has_more},
        )


class AgentReadTool(Tool):
    """Read one accessible agent's bounded visible transcript."""

    name = "AgentReadTool"
    tool_name = "agent_read"
    group = ToolGroup.AGENT

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        agent_id: Annotated[str, Field(description="Stable agent ID from agent_list.")],
        offset: Annotated[
            Optional[int],
            Field(
                ge=0,
                description=(
                    "Optional zero-based offset in the role-filtered messages for "
                    "chronological paging through long sessions. Set 0 to start from "
                    "the beginning; omit for the default bounded recent transcript."
                ),
            ),
        ] = None,
        page_size: Annotated[
            int,
            Field(
                ge=1,
                le=100,
                description="Number of messages per page when offset is set.",
            ),
        ] = 20,
        role_filter: Annotated[
            Optional[list[TranscriptRole]],
            Field(
                description=(
                    "Message roles to include. Defaults to ['user', 'assistant']; "
                    "add 'tool' to include tool output, or pass ['tool'] alone. "
                    "Assistant reasoning is never shown."
                )
            ),
        ] = None,
    ) -> ToolResult:
        current_chat_id = _require_chat_id(ctx)
        roles = _parse_role_filter(role_filter)
        peer_transport = _remote_transport(agent_id)
        if current_chat_id and peer_transport is not None:
            if get_database().get_chat(current_chat_id) is None:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT, "No current agent is available."
                )
            try:
                remote = await peer_transport.read(agent_id)
            except PeerAgentTransportError as exc:
                return ToolResult.error_result(ToolErrorCode.EXECUTION_FAILED, str(exc))
            messages = list(remote.get("messages") or [])
            if role_filter is not None:
                messages = [
                    m for m in messages if str(m.get("role") or "").lower() in roles
                ]
            if offset is not None:
                total_remote = len(messages)
                page_msgs = messages[offset : offset + page_size]
                next_offset = offset + len(page_msgs)
                next_offset = next_offset if next_offset < total_remote else None
                transcript, omitted, message_truncated = _format_bounded_transcript(
                    page_msgs
                )
                return ToolResult.success_result(
                    f"Agent {agent_id} · remote · {remote.get('status', 'idle')}\n"
                    f"Messages: {total_remote} total (offset {offset}, returned {len(page_msgs)}, next_offset={next_offset})\n\n"
                    f"{transcript or '(no visible messages)'}",
                    metadata={
                        "agent_id": agent_id,
                        "kind": "remote",
                        "status": remote.get("status", "idle"),
                        "message_count": len(page_msgs),
                        "total_messages": total_remote,
                        "offset": offset,
                        "next_offset": next_offset,
                        "role_filter": list(roles),
                        "omitted_message_count": omitted,
                        "transcript_truncated": offset > 0
                        or next_offset is not None
                        or omitted > 0
                        or message_truncated,
                    },
                )
            transcript, omitted, message_truncated = _format_bounded_transcript(
                messages
            )
            remote_omitted = int(remote.get("omitted_message_count") or 0)
            if remote_omitted:
                transcript = (
                    f"[... {remote_omitted} earlier messages omitted ...]\n{transcript}"
                )
            return ToolResult.success_result(
                f"Agent {agent_id} · remote · {remote.get('status', 'idle')}\n\n"
                f"{transcript or '(no visible messages)'}",
                metadata={
                    "agent_id": agent_id,
                    "kind": "remote",
                    "status": remote.get("status", "idle"),
                    "message_count": remote.get("message_count", len(messages)),
                    "omitted_message_count": remote.get(
                        "omitted_message_count", omitted
                    ),
                    "transcript_truncated": remote.get(
                        "transcript_truncated", omitted > 0 or message_truncated
                    ),
                },
            )

        target = _accessible_agent(agent_id, current_chat_id or "")
        if current_chat_id is None or target is None:
            return ToolResult.error_result(
                ToolErrorCode.FILE_NOT_FOUND,
                f"Agent '{agent_id}' is not available in the current project.",
            )

        from suzent.database.search import sanitize_messages

        db = get_database()
        record = _with_project_summary(_agent_record(target), chat=target)
        status_label = record["status"]
        if status_label == "active" and record.get("turn_elapsed"):
            status_label = f"active ({record['turn_elapsed']})"
        header_lines = [f"Agent {target.id} · {record['kind']} · {status_label}"]
        if record.get("board_state") == "waiting":
            kind = record.get("waiting_kind") or "reply"
            reason = record.get("waiting_reason")
            header_lines.append(
                f"Waiting on user: {kind}" + (f" — {reason}" if reason else "")
            )
        runtime_parts = _format_runtime_items(record)
        if runtime_parts:
            header_lines.append("Running in background: " + "; ".join(runtime_parts))

        if offset is not None:
            if hasattr(db, "read_chat_session"):
                session_page = db.read_chat_session(
                    target.id, role_filter=roles, offset=offset, page_size=page_size
                )
                page_messages = (session_page or {}).get("messages") or []
                total_messages = int((session_page or {}).get("total_messages") or 0)
                next_offset = (session_page or {}).get("next_offset")
                page_truncated = bool((session_page or {}).get("truncated"))
            else:
                all_messages = sanitize_messages(
                    target.messages or [], role_filter=roles
                )
                total_messages = len(all_messages)
                page_messages = all_messages[offset : offset + page_size]
                next_pos = offset + len(page_messages)
                next_offset = next_pos if next_pos < total_messages else None
                page_truncated = offset > 0 or next_offset is not None

            transcript, omitted, message_truncated = _format_bounded_transcript(
                page_messages
            )
            header_lines.append(
                f"Messages: {total_messages} total "
                f"(offset {offset}, returned {len(page_messages)}, next_offset={next_offset})"
            )
            return ToolResult.success_result(
                "\n".join(header_lines)
                + f"\n\n{transcript or '(no visible messages)'}",
                metadata={
                    **record,
                    "message_count": len(page_messages),
                    "total_messages": total_messages,
                    "offset": offset,
                    "next_offset": next_offset,
                    "role_filter": list(roles),
                    "omitted_message_count": omitted,
                    "transcript_truncated": page_truncated
                    or omitted > 0
                    or message_truncated,
                },
            )

        messages = sanitize_messages(target.messages or [], role_filter=roles)
        transcript, omitted, message_truncated = _format_bounded_transcript(messages)
        if omitted or message_truncated:
            header_lines.append(
                f"Messages: {len(messages)} total (showing recent bounded view; "
                "set offset=0 to page through all messages)"
            )
        return ToolResult.success_result(
            "\n".join(header_lines) + f"\n\n{transcript or '(no visible messages)'}",
            metadata={
                **record,
                "message_count": len(messages),
                "total_messages": len(messages),
                "offset": None,
                "next_offset": None,
                "role_filter": list(roles),
                "omitted_message_count": omitted,
                "transcript_truncated": omitted > 0 or message_truncated,
            },
        )


class AgentSendTool(Tool):
    """Durably send a message to another accessible agent and wake it."""

    name = "AgentSendTool"
    tool_name = "agent_send"
    group = ToolGroup.AGENT

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        agent_id: Annotated[
            str,
            Field(
                description=(
                    "Stable session agent_id from agent_list(active/recent), or the task ID "
                    "returned by agent, including ACP tasks. Sending wakes an idle session. "
                    "Do not pass an acp_agent_id or acp_session_id."
                )
            ),
        ],
        message: Annotated[
            str,
            Field(min_length=1, max_length=20_000, description="Message to deliver."),
        ],
        wait: Annotated[
            bool,
            Field(
                description=(
                    "Wait for the agent's reply and get it as this tool's result. "
                    "Otherwise the call returns at once, and a sub-agent's reply "
                    "wakes you when it is ready. Local agents only."
                )
            ),
        ] = False,
    ) -> ToolResult:
        """Send a message to another agent, such as a sub-agent you spawned.

        A sub-agent keeps its whole history between messages, so use this to
        correct, extend, or question its work rather than spawning a new one.
        """
        return await self._deliver(
            _require_chat_id(ctx), agent_id, message.strip(), wait
        )

    async def _deliver(
        self,
        current_chat_id: Optional[str],
        agent_id: str,
        message: str,
        wait: bool,
        attachments: Optional[list[dict[str, Any]]] = None,
    ) -> ToolResult:
        # External A2A agents settle in one call — message/send blocks until the
        # remote task completes or asks a question — so the reply comes straight
        # back rather than through the durable outbox the Suzent peer path uses.
        if agent_bridge.parse_address(agent_id):
            if attachments:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Attachments are only supported for local sessions.",
                )
            try:
                outcome = await asyncio.to_thread(
                    agent_bridge.delegate, agent_id, message
                )
            except A2ABridgeError as exc:
                return ToolResult.error_result(ToolErrorCode.FILE_NOT_FOUND, str(exc))
            return ToolResult.success_result(
                outcome["summary"],
                metadata={
                    "agent_id": agent_id,
                    "state": outcome["state"],
                    "task_id": outcome.get("task_id"),
                    "transport": "a2a",
                },
            )

        peer_transport = _remote_transport(agent_id)
        if current_chat_id and peer_transport is not None:
            if get_database().get_chat(current_chat_id) is None:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT, "No current agent is available."
                )
            if attachments:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Attachments are only supported for local sessions.",
                )
            if wait:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "wait is not supported for remote agents; send without it.",
                )
            try:
                record, _ = peer_transport.enqueue(
                    agent_id=agent_id,
                    sender_chat_id=current_chat_id,
                    content=message,
                )
            except PeerAgentTransportError as exc:
                return ToolResult.error_result(ToolErrorCode.FILE_NOT_FOUND, str(exc))
            return ToolResult.success_result(
                f"Message queued for remote agent '{agent_id}'.",
                metadata={
                    "message_id": record["message_id"],
                    "agent_id": agent_id,
                    "status": record["status"],
                    "transport": "suzent_peer",
                },
            )

        target = _sendable_agent(agent_id, current_chat_id or "")
        if current_chat_id is None or target is None:
            return ToolResult.error_result(
                ToolErrorCode.FILE_NOT_FOUND,
                f"Agent '{agent_id}' is not available in the current project.",
            )
        if target.id == current_chat_id:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "Use a normal follow-up turn instead of sending to the current agent.",
            )

        if wait:
            return await self._send_and_wait(current_chat_id, target, message)

        from suzent.core.agent_inbox import enqueue_agent_message
        from suzent.core.subagent_runner import is_subagent_of

        if current_chat_id == FOCAL_CHAT_ID:
            from suzent.core.focal_agent import watch_session

            watch_session(target.id)
        enqueue_kwargs: dict[str, Any] = {
            "sender_chat_id": current_chat_id,
            "target_chat_id": target.id,
            "content": message,
        }
        if attachments:
            enqueue_kwargs["payload"] = {"attachments": attachments}
        record, _ = enqueue_agent_message(**enqueue_kwargs)
        reply_note = (
            " Its reply will wake you when it is ready."
            if is_subagent_of(target, current_chat_id)
            or current_chat_id == FOCAL_CHAT_ID
            else ""
        )
        attachment_note = (
            f" Forwarded {len(attachments)} attachment(s)." if attachments else ""
        )
        metadata: dict[str, Any] = {
            "message_id": record["message_id"],
            "agent_id": target.id,
            "agent_title": target.title,
            "status": record["status"],
        }
        if attachments:
            metadata["attachments"] = [item["filename"] for item in attachments]
        return ToolResult.success_result(
            f"Message queued for agent '{target.id}'.{attachment_note}{reply_note}",
            metadata=metadata,
        )

    @staticmethod
    async def _send_and_wait(
        current_chat_id: str, target: ChatModel, message: str
    ) -> ToolResult:
        from suzent.core.agent_inbox import deliver_and_wait
        from suzent.core.subagent_runner import summarize_agent_output

        try:
            reply = await deliver_and_wait(
                sender_chat_id=current_chat_id,
                target_chat_id=target.id,
                content=message,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Agent '{target.id}' failed to answer: {exc}",
            )
        if reply is None:
            return ToolResult.success_result(
                f"Agent '{target.id}' was already working, so your message joined "
                "its current turn instead of getting a reply of its own.",
                metadata={"agent_id": target.id, "status": "injected"},
            )
        # The reply cites sources only the target's chat knows, so render them
        # as plain references, as a sub-agent's result is.
        text, _ = summarize_agent_output(reply.text, reply.citation_sources, target.id)
        return ToolResult.success_result(
            f"Agent '{target.id}' replied:\n{text}",
            metadata={"agent_id": target.id, "status": "replied"},
        )


class AgentStopTool(Tool):
    """Stop an active local or paired remote agent session."""

    name = "AgentStopTool"
    tool_name = "agent_stop"
    group = ToolGroup.AGENT

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        agent_id: Annotated[str, Field(description="Stable agent ID from agent_list.")],
    ) -> ToolResult:
        current_chat_id = _require_chat_id(ctx)
        peer_transport = _remote_transport(agent_id)
        if current_chat_id and peer_transport is not None:
            if get_database().get_chat(current_chat_id) is None:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT, "No current agent is available."
                )
            try:
                stopped = await peer_transport.stop(agent_id)
            except PeerAgentTransportError as exc:
                return ToolResult.error_result(ToolErrorCode.EXECUTION_FAILED, str(exc))
            if not stopped:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Remote agent '{agent_id}' is not active.",
                )
            return ToolResult.success_result(
                f"Remote agent '{agent_id}' stopped.",
                metadata={"agent_id": agent_id, "status": "stopping"},
            )

        target = _accessible_agent(agent_id, current_chat_id or "")
        if current_chat_id is None or target is None:
            return ToolResult.error_result(
                ToolErrorCode.FILE_NOT_FOUND,
                f"Agent '{agent_id}' is not available in the current project.",
            )
        if target.id == current_chat_id:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "The current agent cannot stop itself with agent_stop.",
            )
        if not _agent_is_active(target.id):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT, f"Agent '{target.id}' is not active."
            )

        from suzent.core.stream_registry import stop_stream
        from suzent.core.subagent_runner import list_active_tasks, stop_subagent

        subagent_task = next(
            (task for task in list_active_tasks() if task.chat_id == target.id), None
        )
        stopped = (
            await stop_subagent(subagent_task.task_id)
            if subagent_task is not None
            else stop_stream(target.id, reason="Agent stopped by another agent")
        )
        if not stopped:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Failed to stop agent '{target.id}'.",
            )
        return ToolResult.success_result(
            f"Agent '{target.id}' stopped.",
            metadata={"agent_id": target.id, "status": "stopping"},
        )
