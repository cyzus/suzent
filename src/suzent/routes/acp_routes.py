"""REST endpoints for local ACP agents and sessions."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.acp import get_acp_manager
from suzent.acp.manager import default_acp_cwd
from suzent.acp.permissions import get_permission_broker
from suzent.acp.transcript_import import load_local_agent_transcript
from suzent.database import get_database

_adopt_locks: dict[tuple[int, str, str], asyncio.Lock] = {}


def _get_adopt_lock(agent_id: str, session_id: str) -> asyncio.Lock:
    key = (id(asyncio.get_running_loop()), agent_id, session_id)
    lock = _adopt_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _adopt_locks[key] = lock
    return lock


def _parse_preserved_datetime(
    raw_updated_at: str = "", raw_mtime: Any = None
) -> datetime | None:
    if raw_updated_at:
        try:
            parsed = datetime.fromisoformat(raw_updated_at.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone().replace(tzinfo=None)
            return parsed
        except ValueError:
            pass
    if isinstance(raw_mtime, (int, float)) and raw_mtime > 0:
        try:
            return datetime.fromtimestamp(float(raw_mtime))
        except (OSError, ValueError):
            pass
    return None


class AuthenticationRequest(BaseModel):
    method_id: str = Field(min_length=1, max_length=256)


async def list_acp_agents(_request: Request) -> JSONResponse:
    manager = get_acp_manager()
    agents = await asyncio.to_thread(
        lambda: [agent.diagnostics() for agent in manager.registry.list_agents()]
    )
    return JSONResponse({"agents": agents})


async def list_acp_sessions(request: Request) -> JSONResponse:
    # Scope to one agent when asked. Without this every agent reported the same
    # total, so the settings tab showed an identical session count on each card.
    agent_id = (request.query_params.get("agent_id") or "").strip()

    db = get_database()
    sessions = []
    for row in db.list_chats_by_config("runtime", "acp"):
        config = row["config"]
        row_agent = config.get("acp_agent_id")
        if agent_id and row_agent != agent_id:
            continue
        sessions.append(
            {
                "chat_id": row["id"],
                "title": row["title"],
                "agent_id": row_agent,
                "session_id": config.get("acp_session_id"),
                "cwd": config.get("acp_cwd") or config.get("cwd"),
                "platform": config.get("platform"),
            }
        )

    active = get_acp_manager().list_active()
    if agent_id:
        active = [item for item in active if item.get("agent_id") == agent_id]
    return JSONResponse({"sessions": sessions, "active": active})


async def create_acp_session(request: Request) -> JSONResponse:
    try:
        data = await request.json()
        agent_id = str(data.get("agent_id") or data.get("agentId") or "").strip()
        if not agent_id:
            return JSONResponse({"error": "agent_id is required"}, status_code=400)
        explicit_cwd = data.get("cwd")
        db = get_database()

        # Attach to the caller's chat when it names one. The chat picker
        # already created a chat before the first send; minting a second one
        # here left every ACP conversation showing up twice in the sidebar
        # (once as "New Chat", once as "ACP Session").
        chat_id = str(data.get("chat_id") or data.get("chatId") or "").strip()
        created_chat = False
        previous_config: dict[str, Any] | None = None

        # Defer the cwd fallback: we need chat_id to resolve the project dir,
        # and chat_id may not be known until the branch below creates one.
        config = dict(data.get("config") or {})
        config.update({"runtime": "acp", "acp_agent_id": agent_id})
        if chat_id:
            existing = db.get_chat(chat_id)
            if existing is None:
                return JSONResponse({"error": "Chat not found"}, status_code=404)
            # The merge below routes the chat to the agent before we know the
            # agent answers. Snapshot the config so a failed handshake can't
            # strand an existing chat on a runtime that never came up.
            previous_config = dict(existing.config or {})
        else:
            chat_id = db.create_chat(
                str(data.get("title") or "ACP Session"),
                config,
                project_id=data.get("project_id") or data.get("projectId"),
            )
            created_chat = True

        cwd = str(explicit_cwd) if explicit_cwd else default_acp_cwd(chat_id)
        config["acp_cwd"] = cwd
        if previous_config is not None:
            db.merge_chat_config(chat_id, config)
        elif created_chat:
            # The chat was just created with a partial config; patch in acp_cwd.
            db.merge_chat_config(chat_id, {"acp_cwd": cwd})

        try:
            managed = await get_acp_manager().create(chat_id, agent_id, cwd)
        except Exception:
            if created_chat:
                db.delete_chat(chat_id)
            elif previous_config is not None:
                db.update_chat(chat_id, config=previous_config)
            raise
        merged_create_cfg: dict[str, Any] = {"acp_session_id": managed.session_id}
        create_opts = getattr(managed, "config_options", None)
        if isinstance(create_opts, list) and create_opts:
            merged_create_cfg["acp_config_options"] = create_opts
        db.merge_chat_config(chat_id, merged_create_cfg)
        return JSONResponse(
            {
                "chat_id": chat_id,
                "agent_id": agent_id,
                "session_id": managed.session_id,
                "cwd": cwd,
                "config_options": create_opts if isinstance(create_opts, list) else [],
            },
            status_code=201,
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def install_acp_agent_adapter(request: Request) -> JSONResponse:
    from suzent.routes.acp_pairing_routes import require_local_operator

    require_local_operator(request)
    try:
        agent_id = request.path_params.get("agent_id")
        if not agent_id:
            return JSONResponse({"error": "agent_id is required"}, status_code=400)
        manager = get_acp_manager()
        try:
            agent = manager.registry.get(agent_id)
        except KeyError:
            return JSONResponse({"error": "Agent not found"}, status_code=404)
        result = await manager.install_adapter(agent_id)
        return JSONResponse({**result, "agent": agent.diagnostics()})
    except TimeoutError:
        return JSONResponse(
            {"error": "Adapter installation timed out; try again"}, status_code=504
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def probe_acp_agent(request: Request) -> JSONResponse:
    return await _check_acp_agent(request)


async def authenticate_acp_agent(request: Request) -> JSONResponse:
    try:
        data = AuthenticationRequest.model_validate(await request.json())
    except (ValidationError, ValueError):
        return JSONResponse({"error": "A valid method_id is required"}, status_code=400)
    return await _check_acp_agent(request, data.method_id)


async def _check_acp_agent(
    request: Request, method_id: str | None = None
) -> JSONResponse:
    try:
        agent_id = request.path_params.get("agent_id")
        if not agent_id:
            return JSONResponse({"error": "agent_id is required"}, status_code=400)

        manager = get_acp_manager()
        try:
            agent = manager.registry.get(agent_id)
        except KeyError:
            return JSONResponse({"error": "Agent not found"}, status_code=404)

        if not agent.available:
            return JSONResponse(
                {"error": "Agent binary not found or unavailable"}, status_code=400
            )

        # Settings probes have no chat workspace; use the default project.
        from suzent.config import CONFIG

        probe_cwd = agent.cwd or str(
            Path(CONFIG.sandbox_data_path).resolve() / "projects" / "default"
        )
        Path(probe_cwd).mkdir(parents=True, exist_ok=True)
        return JSONResponse(await manager.probe(agent_id, probe_cwd, method_id))
    except TimeoutError:
        return JSONResponse(
            {"error": "ACP operation timed out; try again"}, status_code=504
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def resume_acp_session(request: Request) -> JSONResponse:
    try:
        data = await request.json()
        chat_id = str(data.get("chat_id") or data.get("chatId") or "").strip()
        session_id = str(data.get("session_id") or data.get("sessionId") or "").strip()
        if not chat_id or not session_id:
            return JSONResponse(
                {"error": "chat_id and session_id are required"}, status_code=400
            )
        db = get_database()
        chat = db.get_chat(chat_id)
        if chat is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)
        config = dict(chat.config or {})
        agent_id = str(
            data.get("agent_id")
            or data.get("agentId")
            or config.get("acp_agent_id")
            or ""
        ).strip()
        if not agent_id:
            return JSONResponse({"error": "agent_id is required"}, status_code=400)
        cwd = str(
            data.get("cwd")
            or config.get("acp_cwd")
            or config.get("cwd")
            or default_acp_cwd(chat_id)
        )
        managed = await get_acp_manager().resume(chat_id, agent_id, session_id, cwd)
        if not managed.resumed:
            detail = getattr(managed, "load_error", "") or (
                f"{agent_id} does not support loading session {session_id}"
            )
            return JSONResponse({"error": detail}, status_code=422)

        from suzent.acp.runtime import drain_replayed_updates_to_messages

        replayed_messages = drain_replayed_updates_to_messages(managed)
        raw_replayed_title = getattr(managed, "replayed_title", None)
        replayed_title = (
            raw_replayed_title.strip() if isinstance(raw_replayed_title, str) else ""
        )
        existing_chat = db.get_chat(chat_id)
        existing_messages = list(existing_chat.messages or []) if existing_chat else []

        requested_title = str(data.get("title") or "").strip()
        if replayed_title and (
            not requested_title or requested_title.startswith("Session ")
        ):
            requested_title = replayed_title
        if not requested_title and replayed_messages:
            first_user = next(
                (
                    str(m.get("content") or "").strip()
                    for m in replayed_messages
                    if m.get("role") == "user"
                ),
                "",
            )
            if first_user:
                requested_title = (
                    first_user[:79] + "…" if len(first_user) > 80 else first_user
                )
        new_title = (
            requested_title
            if (
                requested_title
                and existing_chat
                and (
                    not existing_chat.title
                    or existing_chat.title in ("New Chat", "ACP Session", "新对话")
                )
            )
            else None
        )
        imported_count = (
            len(replayed_messages)
            if (not existing_messages and replayed_messages)
            else 0
        )
        if imported_count or new_title:
            db.update_chat(
                chat_id,
                title=new_title,
                messages=replayed_messages if imported_count else None,
            )

        merged_resume_cfg: dict[str, Any] = {
            "runtime": "acp",
            "acp_agent_id": agent_id,
            "acp_session_id": managed.session_id,
            "acp_cwd": cwd,
        }
        resume_opts = getattr(managed, "config_options", None)
        if isinstance(resume_opts, list) and resume_opts:
            merged_resume_cfg["acp_config_options"] = resume_opts
        db.merge_chat_config(chat_id, merged_resume_cfg)
        return JSONResponse(
            {
                "chat_id": chat_id,
                "agent_id": agent_id,
                "session_id": managed.session_id,
                "cwd": cwd,
                "imported_messages": imported_count,
                "config_options": resume_opts if isinstance(resume_opts, list) else [],
            }
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def discover_acp_sessions(request: Request) -> JSONResponse:
    """Zero-wakeup discovery of external CLI sessions for an agent and workspace."""
    agent_id = (
        request.query_params.get("agent_id")
        or request.query_params.get("agentId")
        or ""
    ).strip()
    query = (
        request.query_params.get("query") or request.query_params.get("q") or ""
    ).strip()

    cwd = (request.query_params.get("cwd") or "").strip()
    chat_id = (
        request.query_params.get("chat_id") or request.query_params.get("chatId") or ""
    ).strip()
    project_id = (
        request.query_params.get("project_id")
        or request.query_params.get("projectId")
        or ""
    ).strip()
    from suzent.acp.dialects import discover_local_agent_sessions

    try:
        limit = max(1, min(100, int(request.query_params.get("limit") or "15")))
    except ValueError:
        limit = 15

    def scan_disk() -> tuple[str, set[str], list[dict[str, Any]]]:
        # Reads the database and every CLI session file on disk; run off the
        # event loop so the sidebar's discovery never stalls other requests.
        db = get_database()
        resolved_cwd = cwd
        if not resolved_cwd and chat_id:
            resolved_cwd = default_acp_cwd(chat_id)
        if not resolved_cwd and project_id:
            project = db.get_project(project_id)
            if project and project.working_directory:
                resolved_cwd = project.working_directory

        # Filter out sessions already adopted by an existing Suzent chat before applying limit
        adopted: set[str] = set()
        for row in db.list_chats_by_config("runtime", "acp"):
            sid = (row.get("config") or {}).get("acp_session_id")
            if isinstance(sid, str) and sid:
                adopted.add(sid)

        found = discover_local_agent_sessions(
            agent_id or None,
            resolved_cwd or None,
            query=query or None,
            limit=limit,
            exclude_ids=adopted,
        )
        return resolved_cwd, adopted, found

    cwd, adopted_ids, discovered = await asyncio.to_thread(scan_disk)

    # Supplement with standard ACP `session/list` from active (or explicitly
    # requested non-Claude/Codex) ACP agents that advertise sessionCapabilities.list.
    try:
        live_listed = await get_acp_manager().list_agent_sessions(
            agent_id or None,
            cwd or None,
            spawn_if_needed=bool(
                agent_id
                and agent_id.lower()
                not in ("all", "claude-code", "claude-code-api", "claude-acp", "codex")
            ),
        )
    except Exception:
        live_listed = []

    if live_listed:
        seen_sids = {item.get("session_id") for item in discovered} | adopted_ids
        q_norm = query.lower()
        for item in live_listed:
            sid = item.get("session_id")
            if not sid or sid in seen_sids:
                continue
            if q_norm and not (
                q_norm in str(item.get("title") or "").lower()
                or q_norm in str(sid).lower()
                or q_norm in str(item.get("cwd") or "").lower()
                or q_norm in str(item.get("agent_id") or "").lower()
            ):
                continue
            seen_sids.add(sid)
            discovered.append(item)
        discovered = discovered[:limit]

    available = [
        item for item in discovered if item.get("session_id") not in adopted_ids
    ][:limit]
    return JSONResponse({"sessions": available, "cwd": cwd})


_ADOPT_WINDOW_LIMIT = 60


def _resolve_adopt_title(
    requested_title: str,
    source_title: str,
    messages: list[dict[str, Any]],
) -> str:
    effective = requested_title.strip()
    cleaned_source = source_title.strip()
    if cleaned_source and (not effective or effective.startswith("Session ")):
        effective = cleaned_source
    if not effective and messages:
        first_user = next(
            (
                str(m.get("content") or "").strip()
                for m in messages
                if m.get("role") == "user"
            ),
            "",
        )
        if first_user:
            effective = first_user[:79] + "…" if len(first_user) > 80 else first_user
    return effective


def _resolve_adopt_cwd(
    db: Any,
    chat_id: str,
    project_id: str | None,
    explicit_cwd: str = "",
    transcript_cwd: str = "",
) -> str:
    if explicit_cwd:
        return explicit_cwd
    if transcript_cwd:
        return transcript_cwd
    if chat_id:
        row = db.get_chat_row_metadata(chat_id)
        if row is not None:
            resolved = db.resolve_chat_working_directory(row)
            if resolved:
                return resolved
        return default_acp_cwd(chat_id)
    if project_id:
        project = db.get_project(project_id)
        if project is not None:
            if project.working_directory:
                return project.working_directory
            if project.slug:
                from suzent.config import CONFIG

                project_dir = (
                    Path(CONFIG.sandbox_data_path).resolve() / "projects" / project.slug
                )
                project_dir.mkdir(parents=True, exist_ok=True)
                return str(project_dir)
    from suzent.config import CONFIG

    default_dir = Path(CONFIG.sandbox_data_path).resolve() / "projects" / "default"
    default_dir.mkdir(parents=True, exist_ok=True)
    return str(default_dir)


def _build_adopt_chat_summary(
    db: Any,
    row: Any,
    all_messages: list[dict[str, Any]],
    *,
    is_running: bool = False,
) -> dict[str, Any]:
    from suzent.database.chats import (
        SUMMARY_LAST_MESSAGE_KEY,
        SUMMARY_VISIBLE_COUNT_KEY,
        _summarize_messages,
    )
    from suzent.database.models import ChatSummaryModel

    cfg = dict(row.config or {})
    visible_count = cfg.get(SUMMARY_VISIBLE_COUNT_KEY)
    last_message = cfg.get(SUMMARY_LAST_MESSAGE_KEY)
    if visible_count is None or SUMMARY_LAST_MESSAGE_KEY not in cfg:
        visible_count, last_message = _summarize_messages(all_messages)

    project = db.get_project(row.project_id) if row.project_id else None
    summary = ChatSummaryModel(
        id=row.id,
        pinned=bool(row.pinned),
        archived=bool(row.archived),
        title=row.title,
        createdAt=row.created_at.isoformat(),
        updatedAt=row.updated_at.isoformat(),
        messageCount=int(visible_count or 0),
        lastMessage=last_message,
        platform=cfg.get("platform"),
        heartbeatEnabled=bool(cfg.get("heartbeat_enabled", False)),
        lastResultAt=row.last_result_at.isoformat() if row.last_result_at else None,
        unreadCount=int(cfg.get("unread_count", 0) or 0),
        projectId=row.project_id,
        projectSlug=project.slug if project else None,
        projectName=project.name if project else None,
        parentChatId=cfg.get("parent_chat_id"),
        forkedFromChatId=cfg.get("forked_from_chat_id"),
        forkedFromChatTitle=cfg.get("forked_from_chat_title"),
        forkedFromMessageIndex=cfg.get("forked_from_message_index"),
        acpAgentId=cfg.get("acp_agent_id") if cfg.get("runtime") == "acp" else None,
        acpAgentName=cfg.get("acp_agent_name") if cfg.get("runtime") == "acp" else None,
        acpSessionId=cfg.get("acp_session_id") if cfg.get("runtime") == "acp" else None,
    )
    return {
        **summary.model_dump(mode="json", by_alias=True),
        "isRunning": bool(is_running),
    }


def _build_adopt_window_fields(
    db: Any,
    row: Any,
    all_messages: list[dict[str, Any]],
    *,
    is_running: bool = False,
) -> dict[str, Any]:
    from suzent.mobile.compact import slice_messages_window

    window, offset, total, has_more = slice_messages_window(
        all_messages, limit=_ADOPT_WINDOW_LIMIT
    )
    return {
        "messages": window,
        "total_messages": total,
        "message_offset": offset,
        "has_more_messages": has_more,
        "config": dict(row.config or {}),
        "chat_summary": _build_adopt_chat_summary(
            db, row, all_messages, is_running=is_running
        ),
    }


async def adopt_acp_session(request: Request) -> JSONResponse:
    """Adopt an external ACP session into a Suzent chat.

    Prefers zero-wakeup local JSONL transcript import for Claude Code and Codex
    so viewing a historical session never spawns an adapter subprocess. Falls
    back to ACP ``session/load`` replay for other agents or when no local
    transcript file is present.
    """
    try:
        data = await request.json()
        agent_id = str(data.get("agent_id") or data.get("agentId") or "").strip()
        session_id = str(data.get("session_id") or data.get("sessionId") or "").strip()
        if not agent_id or not session_id:
            return JSONResponse(
                {"error": "agent_id and session_id are required"}, status_code=400
            )

        db = get_database()
        chat_id = str(data.get("chat_id") or data.get("chatId") or "").strip()
        project_id = (
            str(data.get("project_id") or data.get("projectId") or "").strip() or None
        )
        explicit_cwd = str(data.get("cwd") or "").strip()
        requested_title = str(data.get("title") or "").strip()
        raw_updated_at = str(
            data.get("updated_at") or data.get("updatedAt") or ""
        ).strip()
        raw_mtime = data.get("mtime")
        preserved_dt = _parse_preserved_datetime(raw_updated_at, raw_mtime)

        async with _get_adopt_lock(agent_id, session_id):

            def _inspect_existing() -> tuple[
                str,
                dict[str, Any] | None,
                dict[str, Any] | None,
                list[dict[str, Any]],
            ]:
                for row in db.list_chats_by_config("runtime", "acp"):
                    cfg = row.get("config") or {}
                    if row["id"] == chat_id or cfg.get("acp_session_id") != session_id:
                        continue
                    row_agent = cfg.get("acp_agent_id")
                    if row_agent and row_agent != agent_id:
                        continue
                    already = db.get_chat(row["id"], include_agent_state=False)
                    if already is None or already.archived:
                        continue
                    if chat_id:
                        # Two chats driving one external session would each spawn
                        # an agent writing the same transcript.
                        return (
                            "conflict",
                            {
                                "error": "This session is already open in another chat",
                                "code": "session_in_use",
                                "chat_id": already.id,
                                "title": already.title or "",
                            },
                            None,
                            [],
                        )
                    existing_opts = cfg.get("acp_config_options")
                    already_messages = list(already.messages or [])
                    resolved_cwd = str(
                        cfg.get("acp_cwd")
                        or explicit_cwd
                        or _resolve_adopt_cwd(db, already.id, already.project_id)
                    )
                    return (
                        "already_adopted",
                        {
                            "chat_id": already.id,
                            "agent_id": agent_id,
                            "session_id": session_id,
                            "cwd": resolved_cwd,
                            "title": already.title or requested_title or "ACP Session",
                            "imported_messages": 0,
                            "config_options": existing_opts
                            if isinstance(existing_opts, list)
                            else [],
                            "already_adopted": True,
                            **_build_adopt_window_fields(
                                db, already, already_messages, is_running=False
                            ),
                        },
                        None,
                        [],
                    )

                if chat_id:
                    existing = db.get_chat(chat_id, include_agent_state=False)
                    if existing is None:
                        return ("not_found", None, None, [])
                    return (
                        "proceed",
                        None,
                        dict(existing.config or {}),
                        list(existing.messages or []),
                    )
                return ("proceed", None, None, [])

            (
                status,
                early_payload,
                previous_config,
                existing_messages,
            ) = await asyncio.to_thread(_inspect_existing)
            if status == "conflict" and early_payload is not None:
                return JSONResponse(early_payload, status_code=409)
            if status == "already_adopted" and early_payload is not None:
                return JSONResponse(early_payload, status_code=200)
            if status == "not_found":
                return JSONResponse({"error": "Chat not found"}, status_code=404)

            created_chat = not bool(chat_id)

            # 1. Zero-wakeup fast path: read local JSONL transcript directly
            # without spawning an ACP adapter subprocess.
            local_transcript = await asyncio.to_thread(
                load_local_agent_transcript,
                agent_id,
                session_id,
                cwd=explicit_cwd or None,
            )
            if local_transcript is not None:
                effective_dt = preserved_dt
                if effective_dt is None and local_transcript.updated_at:
                    effective_dt = _parse_preserved_datetime(
                        local_transcript.updated_at
                    )
                effective_title = (
                    _resolve_adopt_title(
                        requested_title,
                        local_transcript.title,
                        local_transcript.messages,
                    )
                    or "ACP Session"
                )

                def _persist_local() -> dict[str, Any]:
                    resolved_cwd = _resolve_adopt_cwd(
                        db,
                        chat_id,
                        project_id,
                        explicit_cwd=explicit_cwd,
                        transcript_cwd=local_transcript.cwd,
                    )
                    full_config: dict[str, Any] = dict(previous_config or {})
                    full_config.update(
                        {
                            "runtime": "acp",
                            "acp_agent_id": agent_id,
                            "acp_session_id": session_id,
                            "acp_cwd": resolved_cwd,
                        }
                    )

                    if created_chat:
                        final_chat_id = db.create_chat(
                            effective_title,
                            full_config,
                            messages=local_transcript.messages,
                            project_id=project_id,
                        )
                        if effective_dt is not None:
                            db.update_chat(
                                final_chat_id,
                                updated_at=effective_dt,
                                reindex=False,
                            )
                        all_messages = local_transcript.messages
                        imported_count = len(local_transcript.messages)
                    else:
                        to_import = (
                            local_transcript.messages
                            if (not existing_messages and local_transcript.messages)
                            else None
                        )
                        imported_count = len(to_import) if to_import else 0
                        db.update_chat(
                            chat_id,
                            title=effective_title or None,
                            config=full_config,
                            messages=to_import,
                            updated_at=effective_dt,
                        )
                        final_chat_id = chat_id
                        all_messages = (
                            to_import if to_import is not None else existing_messages
                        )

                    row = db.get_chat_row_metadata(final_chat_id)
                    window_fields = (
                        _build_adopt_window_fields(
                            db, row, all_messages, is_running=False
                        )
                        if row is not None
                        else {
                            "messages": all_messages[-_ADOPT_WINDOW_LIMIT:],
                            "total_messages": len(all_messages),
                            "message_offset": max(
                                0, len(all_messages) - _ADOPT_WINDOW_LIMIT
                            ),
                            "has_more_messages": len(all_messages)
                            > _ADOPT_WINDOW_LIMIT,
                            "config": full_config,
                            "chat_summary": None,
                        }
                    )
                    return {
                        "chat_id": final_chat_id,
                        "agent_id": agent_id,
                        "session_id": session_id,
                        "cwd": resolved_cwd,
                        "title": effective_title,
                        "imported_messages": imported_count,
                        "config_options": [],
                        **window_fields,
                    }

                payload = await asyncio.to_thread(_persist_local)
                return JSONResponse(payload, status_code=201 if created_chat else 200)

            # 2. Fallback path: standard ACP resume + session/load replay.
            target_chat_id = chat_id or str(uuid.uuid4())
            cwd = await asyncio.to_thread(
                _resolve_adopt_cwd,
                db,
                chat_id,
                project_id,
                explicit_cwd=explicit_cwd,
            )
            managed = await get_acp_manager().resume(
                target_chat_id, agent_id, session_id, cwd
            )
            if not managed.resumed:
                await get_acp_manager().close(target_chat_id)
                detail = getattr(managed, "load_error", "") or (
                    f"{agent_id} could not load session {session_id}"
                )
                return JSONResponse({"error": detail}, status_code=422)

            from suzent.acp.runtime import drain_replayed_updates_to_messages

            replayed_messages = drain_replayed_updates_to_messages(managed)
            effective_dt = preserved_dt
            if effective_dt is None:
                raw_replayed_dt = getattr(managed, "replayed_updated_at", None)
                if isinstance(raw_replayed_dt, str) and raw_replayed_dt.strip():
                    effective_dt = _parse_preserved_datetime(raw_replayed_dt.strip())
            raw_replayed_title = getattr(managed, "replayed_title", None)
            replayed_title = (
                raw_replayed_title.strip()
                if isinstance(raw_replayed_title, str)
                else ""
            )
            effective_title = (
                _resolve_adopt_title(requested_title, replayed_title, replayed_messages)
                or "ACP Session"
            )
            adopt_opts = getattr(managed, "config_options", None)
            config_options = adopt_opts if isinstance(adopt_opts, list) else []

            def _persist_replayed() -> dict[str, Any]:
                full_config: dict[str, Any] = dict(previous_config or {})
                full_config.update(
                    {
                        "runtime": "acp",
                        "acp_agent_id": agent_id,
                        "acp_session_id": managed.session_id,
                        "acp_cwd": cwd,
                    }
                )
                if config_options:
                    full_config["acp_config_options"] = config_options

                if created_chat:
                    db.create_chat(
                        effective_title,
                        full_config,
                        messages=replayed_messages,
                        chat_id=target_chat_id,
                        project_id=project_id,
                    )
                    if effective_dt is not None:
                        db.update_chat(
                            target_chat_id,
                            updated_at=effective_dt,
                            reindex=False,
                        )
                    all_messages = replayed_messages
                    imported_count = len(replayed_messages)
                else:
                    to_import = (
                        replayed_messages
                        if (not existing_messages and replayed_messages)
                        else None
                    )
                    imported_count = len(to_import) if to_import else 0
                    db.update_chat(
                        target_chat_id,
                        title=effective_title or None,
                        config=full_config,
                        messages=to_import,
                        updated_at=effective_dt,
                    )
                    all_messages = (
                        to_import if to_import is not None else existing_messages
                    )

                row = db.get_chat_row_metadata(target_chat_id)
                window_fields = (
                    _build_adopt_window_fields(db, row, all_messages, is_running=False)
                    if row is not None
                    else {
                        "messages": all_messages[-_ADOPT_WINDOW_LIMIT:],
                        "total_messages": len(all_messages),
                        "message_offset": max(
                            0, len(all_messages) - _ADOPT_WINDOW_LIMIT
                        ),
                        "has_more_messages": len(all_messages) > _ADOPT_WINDOW_LIMIT,
                        "config": full_config,
                        "chat_summary": None,
                    }
                )
                return {
                    "chat_id": target_chat_id,
                    "agent_id": agent_id,
                    "session_id": managed.session_id,
                    "cwd": cwd,
                    "title": effective_title,
                    "imported_messages": imported_count,
                    "config_options": config_options,
                    **window_fields,
                }

            try:
                payload = await asyncio.to_thread(_persist_replayed)
            except Exception:
                if created_chat:
                    await get_acp_manager().close(target_chat_id)
                raise
            return JSONResponse(payload, status_code=201 if created_chat else 200)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def set_acp_session_config_option(request: Request) -> JSONResponse:
    """Update a standard ACP session config option via ``session/set_config_option``."""
    try:
        data = await request.json()
        chat_id = str(data.get("chat_id") or data.get("chatId") or "").strip()
        config_id = str(data.get("config_id") or data.get("configId") or "").strip()
        value = str(data.get("value") if data.get("value") is not None else "").strip()
        if not chat_id or not config_id or not value:
            return JSONResponse(
                {"error": "chat_id, config_id, and value are required"}, status_code=400
            )
        db = get_database()
        chat = db.get_chat(chat_id)
        if chat is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)
        chat_cfg = dict(chat.config or {})
        updated_options = await get_acp_manager().set_config_option(
            chat_id, config_id, value, chat_config=chat_cfg
        )
        if isinstance(updated_options, list) and updated_options:
            db.merge_chat_config(chat_id, {"acp_config_options": updated_options})
        return JSONResponse(
            {
                "chat_id": chat_id,
                "config_id": config_id,
                "value": value,
                "config_options": updated_options,
            }
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def list_acp_permissions(request: Request) -> JSONResponse:
    """Pending ACP permission requests, optionally scoped to one chat.

    Readable by the UI and by a Suzent agent deciding on the user's behalf.
    """
    chat_id = request.query_params.get("chat_id") or None
    return JSONResponse({"pending": get_permission_broker().list_pending(chat_id)})


async def resolve_acp_permission(request: Request) -> JSONResponse:
    """Answer one parked ACP permission request.

    Body: ``{"approved": bool, "option_id": "<optional explicit ACP optionId>"}``.
    """
    try:
        request_id = str(request.path_params.get("request_id") or "").strip()
        if not request_id:
            return JSONResponse({"error": "request_id is required"}, status_code=400)
        data = await request.json()
        if "approved" not in data and "outcome" not in data:
            return JSONResponse({"error": "approved is required"}, status_code=400)
        approved = bool(
            data.get("approved")
            if "approved" in data
            else str(data.get("outcome")).lower() in {"allow", "allowed", "selected"}
        )
        option_id = data.get("option_id") or data.get("optionId")
        resolved = get_permission_broker().resolve(
            request_id,
            approved=approved,
            option_id=str(option_id) if option_id else None,
        )
        if not resolved:
            return JSONResponse(
                {"error": "Unknown or already-resolved request"}, status_code=404
            )
        return JSONResponse({"status": "resolved", "approved": approved})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
