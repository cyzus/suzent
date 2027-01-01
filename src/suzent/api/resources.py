"""Shared resource operations, with scoped views for paired clients."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import mimetypes
import os
import socket
import threading
import traceback
from collections.abc import AsyncIterator
from pathlib import Path, PurePath

from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import (
    JSONResponse,
    Response,
    StreamingResponse,
)
from starlette.websockets import WebSocket

from suzent.auth_boundary import extract_token
from suzent.config import CONFIG
from suzent.core import artifact_index as _artifact_index_mod
from suzent.core.model_catalog_cache import get_model_catalog, invalidate_model_catalog
from suzent.api.access import Principal, authorize, forwarded, parse, is_host
from suzent.api.contracts import (
    ArtifactFileQuery,
    MailboxPageRequest,
    MailboxReadRequest,
    MailboxUnreadRequest,
    CreateRequest,
    ChatRequest,
    ChatDetailQuery,
    ToolDetailQuery,
    SendRequest,
    SteerRequest,
    ManageRequest,
    MessageActionRequest,
    SurfaceAnswerRequest,
    ObserveRequest,
    PhoneMessage,
    ChatPageRequest,
    ChatStatusRequest,
    StarModelRequest,
    RegentHeartbeatRequest,
    RegentWakeupCancelRequest,
    RegentStepRequest,
    RegentTodoRequest,
)
from suzent.core.artifact_index import (
    ARTIFACT_INDEX_TTL_S,
    ArtifactEntry,
    ArtifactIndex,
    artifact_entry_id,
    build_artifact_index,
    load_artifact_index,
    lookup_artifact_entry,
)
from suzent.core.focal_agent import (
    FOCAL_CHAT_ID,
    FOCAL_TITLE,
    cancel_focal_wakeup,
    focal_status,
    focal_wakeups,
    get_or_create_focal_chat,
)
from suzent.core.mailbox_payload import (
    inspect_mailbox_payload,
    parse_mailbox_payload,
    unwrap_webhook_payload,
)
from suzent.logger import get_logger
from suzent.database import get_database
from suzent.core.mailbox_threads import mailbox_presentation
from suzent.mobile.attachments import attachment_registry
from suzent.mobile.compact import (
    COMPACT_VERSION,
    compact_for_phone,
    find_tool_part,
    slice_messages_window,
)
from suzent.mobile.media import find_media_target, with_media
from suzent.mobile.pairing import PairingStore
from suzent.routes.mobile_routes import get_mobile_store, reply


MAX_ATTACHMENTS_PER_MESSAGE = 10
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


logger = get_logger(__name__)


async def voice(websocket: WebSocket) -> None:
    """Use paired-device grants, never the host-only voice endpoint.

    Without ``chat_id`` the call starts a new conversation (``create_chats``
    permission): the chat is created here, shared with the device and named in
    ``ready``, and dropped again when the call ends if nothing reached Suzent.
    """
    from suzent.auth_boundary import voice_origin_allowed
    from suzent.routes.voice_routes import discard_unused_voice_chat
    from suzent.voice.realtime import VoiceBridge

    chat_id = websocket.query_params.get("chat_id", "")
    created = False

    def check_access() -> None:
        authorize(websocket, chat_id, "send")
        # The realtime assistant can both delegate and cancel chat tasks.
        authorize(websocket, chat_id, "stop")

    try:
        if not voice_origin_allowed(
            websocket.headers.get("origin"), websocket.headers.get("host", "")
        ):
            raise HTTPException(403)
        if not chat_id:
            chat_id = await asyncio.to_thread(
                _create_voice_chat,
                websocket,
                websocket.query_params.get("project_id") or None,
            )
            created = True
        check_access()
        if (
            len(chat_id) > 200
            or "/" in chat_id
            or get_database().get_chat(chat_id) is None
        ):
            raise HTTPException(403)
    except HTTPException:
        if created:
            await asyncio.to_thread(get_database().delete_chat, chat_id)
        await websocket.close(code=1008)
        return

    await websocket.accept()
    factory = getattr(websocket.app.state, "voice_bridge_factory", VoiceBridge)
    call = factory(websocket, chat_id)
    bridge = asyncio.create_task(call.run())
    try:
        while not bridge.done():
            done, _ = await asyncio.wait({bridge}, timeout=0.5)
            if done:
                await bridge
                break
            try:
                check_access()
            except HTTPException:
                await websocket.close(code=1008)
                break
    finally:
        bridge.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await bridge
        if created:
            await discard_unused_voice_chat(call, chat_id)


def _create_voice_chat(websocket: WebSocket, project_id: str | None) -> str:
    """A new conversation for a call, shared with the calling device."""
    grant = authorize(websocket, action="create_chats")
    authorize(websocket, action="send")
    authorize(websocket, action="stop")
    if project_id is not None and project_id not in {
        project["id"] for project in allowed_projects(grant)
    }:
        raise HTTPException(403, "Project not shared with this device")
    from suzent.permissions.context import seed_default_permission_mode

    config: dict = {}
    seed_default_permission_mode(config)
    db = get_database()
    chat_id = db.create_chat(
        title="Voice conversation", config=config, project_id=project_id
    )
    store = get_mobile_store(websocket) if not is_host(websocket) else None
    if store is not None and not store.add_chat(grant.device_id, chat_id):
        db.delete_chat(chat_id)
        raise HTTPException(401, "Mobile credential revoked")
    return chat_id


def _session_mailbox_unread(identity: Principal) -> int | None:
    try:
        db = get_database()
        if not hasattr(db, "count_unread_mailbox_notifications"):
            return None
        return db.count_unread_mailbox_notifications(chat_ids=mailbox_scope(identity))
    except Exception:
        return None


async def session(request: Request) -> JSONResponse:
    identity = authorize(request)
    unread_count = await asyncio.to_thread(_session_mailbox_unread, identity)
    payload: dict[str, object] = {
        "device": identity.model_dump(),
        "desktop_name": socket.gethostname()[:100],
        "resource_api": 1,
        "client_protocol": 1,
        "stream_protocols": [1],
        "attachments": 1,
        "scheduled_tasks": 1,
        "mailbox": 1,
        "mailbox_unread": 1,
        "mailbox_item": 1,
        "chat_pagination": 1,
        "message_pagination": 1,
        "chat_overview": 1,
        "chat_states": 1,
        "surfaces": 1,
        "voice": 1,
        # /voice without chat_id creates the call's chat and drops it if unused.
        "voice_new_chat": 1,
        "steer": 1,
        # Sends may carry the phone's time zone.
        "time_zone": 1,
        # /ws/node accepts this phone's own credential, with no second approval.
        "phone_node": 1,
        "media": 1,
        "tool_detail": 1,
        "artifacts": 1,
        "artifact_thumbs": 1,
        **relay_field(request),
        **direct_field(request),
        **device_key_field(),
    }
    if unread_count is not None:
        payload["mailbox_unread_count"] = unread_count
    return reply(payload)


def device_key_field() -> dict[str, str]:
    """Lets a phone match this desktop to its entry in the identity's roster."""
    from suzent.routes.mobile_routes import identity_store

    store = identity_store()
    return {"device_key": store.device.public_hex} if store is not None else {}


def relay_field(request: Request) -> dict[str, object]:
    """Lets a phone paired before the relay was set up learn how to use it."""
    relay = getattr(request.app.state, "relay", None)
    descriptor = relay.phone_descriptor() if relay is not None else None
    return {"relay": descriptor} if descriptor else {}


def direct_field(request: Request) -> dict[str, object]:
    """Lets a paired phone follow this desktop when its network address changes."""
    service = getattr(request.app.state, "mobile_tls", None)
    descriptor = service.phone_descriptor() if service is not None else None
    return {"direct": descriptor} if descriptor else {}


def regent_summary() -> dict[str, object]:
    """Discover Regent without activating its heartbeat until the user opens it."""
    exists = get_database().get_chat(FOCAL_CHAT_ID) is not None
    status = focal_status() if exists else {}
    states = status.get("states") or {}
    return {
        "id": FOCAL_CHAT_ID,
        "title": FOCAL_TITLE,
        "platform": "focal",
        "isRunning": bool(status.get("running", False)),
        "regent": {
            "waiting": status.get("waiting", 0),
            "running": int(states.get("running", 0)),
            "unread": status.get("unread", 0),
            "lastMessage": status.get("lastMessage"),
            "lastMessageAt": status.get("lastMessageAt"),
            "hasBlockingWait": bool(status.get("hasBlockingWait", False)),
        },
    }


async def chats(request: Request) -> JSONResponse:
    grant = authorize(request)
    db = get_database()
    records = db.list_chat_titles(
        chat_ids=None if grant.permissions.all_chats else grant.permissions.chat_ids,
        limit=1000,
    )
    records = [
        (chat_id, title) for chat_id, title in records if chat_id != FOCAL_CHAT_ID
    ]
    return reply(
        {
            "chats": ([regent_summary()] if grant.permissions.all_chats else [])
            + chat_summaries(records, grant)
        }
    )


def chat_summaries(
    records: list[tuple[str, str]], grant: Principal
) -> list[dict[str, object]]:
    db = get_database()
    projects_by_chat = db.get_chat_projects([chat_id for chat_id, _ in records])
    pinned = db.get_pinned_chat_ids([chat_id for chat_id, _ in records])
    navigation = db.get_chat_navigation([chat_id for chat_id, _ in records])
    from suzent.core.stream_registry import is_background_streaming

    return [
        {
            "id": chat_id,
            "title": title,
            "pinned": chat_id in pinned,
            "isRunning": is_background_streaming(chat_id),
            "projectId": projects_by_chat.get(chat_id, (None, None))[0],
            "projectName": projects_by_chat.get(chat_id, (None, None))[1],
            "platform": navigation.get(chat_id, {}).get("platform"),
            "unreadCount": navigation.get(chat_id, {}).get("unreadCount", 0),
            "updatedAt": navigation.get(chat_id, {}).get("updatedAt"),
            "parentChatId": parent
            if (parent := navigation.get(chat_id, {}).get("parentChatId"))
            and grant.permissions.permits_chat(parent)
            else None,
            **(
                {"lastMessage": last_message}
                if (last_message := navigation.get(chat_id, {}).get("lastMessage"))
                else {}
            ),
            **(
                {
                    "runtime": "acp",
                    **(
                        {"acpAgentName": acp_name}
                        if (acp_name := navigation.get(chat_id, {}).get("acpAgentName"))
                        else {}
                    ),
                }
                if navigation.get(chat_id, {}).get("runtime") == "acp"
                else {}
            ),
            **(
                {
                    "forkedFromChatId": source,
                    "forkedFromChatTitle": navigation.get(chat_id, {}).get(
                        "forkedFromChatTitle"
                    )
                    or "",
                }
                if (source := navigation.get(chat_id, {}).get("forkedFromChatId"))
                and grant.permissions.permits_chat(source)
                else {}
            ),
        }
        for chat_id, title in records
    ]


async def chat_states(request: Request) -> JSONResponse:
    """Regent's board, limited to the chats shared with this phone."""
    from suzent.core.chat_status import count_states, list_chat_states
    from suzent.core.regent_next_steps import open_next_steps
    from suzent.core.regent_todos import attach_todos

    grant = authorize(request)
    # Polled with every chat list refresh: keep its queries off the event loop.
    rows = await asyncio.to_thread(list_chat_states)
    rows = [row for row in rows if grant.permissions.permits_chat(row["chatId"])]
    rows = await asyncio.to_thread(attach_todos, rows)
    payload = {"chats": rows, "counts": count_states(rows), "todoActions": True}
    if grant.permissions.all_chats:
        payload["stepActions"] = True
        payload["nextSteps"] = await asyncio.to_thread(open_next_steps)
    return reply(payload)


async def chat_page(request: Request) -> JSONResponse:
    grant = authorize(request)
    query = await parse(request, ChatPageRequest)
    records, total = get_database().mobile_chat_page(
        None if grant.permissions.all_chats else grant.permissions.chat_ids,
        **query.model_dump(),
    )
    next_offset = query.offset + query.limit
    return reply(
        {
            "chats": chat_summaries(records, grant),
            "total": total,
            "nextOffset": next_offset if next_offset < total else None,
        }
    )


async def navigation(request: Request) -> JSONResponse:
    grant = authorize(request)
    db = get_database()
    counts = db.mobile_project_counts(
        None if grant.permissions.all_chats else grant.permissions.chat_ids
    )
    from suzent.core.stream_registry import running_chat_ids

    running = [
        chat_id
        for chat_id in running_chat_ids()
        if chat_id != FOCAL_CHAT_ID and grant.permissions.permits_chat(chat_id)
    ]
    running_projects = {
        project_id
        for project_id, _ in db.get_chat_projects(running).values()
        if project_id
    }
    unread_counts = await asyncio.to_thread(db.get_project_unread_counts)
    unread_projects = {
        project_id
        for project_id, unread in unread_counts.items()
        if any(grant.permissions.permits_chat(chat_id) for chat_id in unread)
    }
    return reply(
        {
            "regent": regent_summary() if grant.permissions.all_chats else None,
            "projects": [
                {
                    **project,
                    "chatCount": counts.get(project["id"], 0),
                    "running": project["id"] in running_projects,
                    "unread": project["id"] in unread_projects,
                }
                for project in allowed_projects(grant)
            ],
        }
    )


async def chat_status(request: Request) -> JSONResponse:
    grant = authorize(request)
    query = await parse(request, ChatStatusRequest)
    ids = [chat_id for chat_id in query.ids if grant.permissions.permits_chat(chat_id)]
    records, _ = get_database().mobile_chat_page(ids, kind="status", limit=100)
    result = chat_summaries(records, grant)
    if FOCAL_CHAT_ID in ids:
        result.insert(0, regent_summary())
    return reply({"chats": result})


async def mark_read(request: Request) -> JSONResponse:
    chat_id = request.path_params["chat_id"]
    authorize(request, chat_id)
    await asyncio.to_thread(get_database().mark_chat_read, chat_id)
    return reply({"ok": True})


def _etag_matches(header_value: str | None, etag: str) -> bool:
    if not header_value:
        return False
    target = etag.removeprefix("W/").strip()
    for candidate in header_value.split(","):
        token = candidate.strip()
        if token == "*" or token.removeprefix("W/").strip() == target:
            return True
    return False


def _fast_chat_etag(
    chat_id: str,
    *,
    log_stat: tuple[int, int] | None,
    title: str | None,
    is_running: bool,
    meta: dict[str, object],
    query: ChatDetailQuery,
) -> str | None:
    """Deterministic weak ETag from log stat + metadata, avoiding transcript reads on 304."""
    if log_stat is None or title is None or query.include_models:
        return None
    fingerprint = json.dumps(
        [
            COMPACT_VERSION,
            chat_id,
            log_stat[0],
            log_stat[1],
            title,
            is_running,
            meta.get("projectId"),
            meta.get("projectName"),
            meta.get("pinned"),
            meta.get("platform"),
            meta.get("parentChatId"),
            meta.get("runtime"),
            meta.get("acpAgentName"),
            meta.get("forkedFromChatId"),
            meta.get("forkedFromChatTitle"),
            meta.get("model"),
            query.limit,
            query.before,
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:16]
    return f'W/"{digest}"'


async def chat(request: Request) -> Response:
    chat_id = request.path_params["chat_id"]
    grant = authorize(request, chat_id)
    from suzent.routes.chat_routes import get_chat, load_chat_payload

    if is_host(request):
        return await get_chat(request)

    query = ChatDetailQuery.model_validate(dict(request.query_params))
    paginated = query.limit is not None or query.before is not None
    if_none_match = request.headers.get("if-none-match")

    from suzent.core.live_turn import get_live_turns
    from suzent.core.providers import get_preferred_chat_model
    from suzent.core.stream_registry import is_background_streaming

    def _load_meta() -> tuple[
        dict[str, object] | None, tuple[int, int] | None, str | None
    ]:
        db = get_database()
        config = db.get_chat_config(chat_id)
        if config is None:
            return None, None, None
        regent = chat_id == FOCAL_CHAT_ID
        native = str(config.get("runtime", "native")).lower() != "acp"
        project = db.get_chat_projects([chat_id]).get(chat_id, (None, None))
        pinned = chat_id in db.get_pinned_chat_ids([chat_id])
        meta: dict[str, object] = {
            **({"regent": regent_summary()["regent"]} if regent else {}),
            "projectId": None if regent else project[0],
            "projectName": None if regent else project[1],
            "pinned": pinned,
            "platform": config.get("platform"),
            "parentChatId": (
                parent_id
                if (parent_id := config.get("parent_chat_id"))
                and grant.permissions.permits_chat(parent_id)
                else None
            ),
            # Which engine answers, so the phone can name the external agent the way desktop does.
            "runtime": "native" if native else "acp",
            **(
                {"acpAgentName": name}
                if not native
                and (name := config.get("acp_agent_name") or config.get("acp_agent_id"))
                else {}
            ),
            # A branch names its source only to a phone that may open that conversation.
            **(
                {
                    "forkedFromChatId": source,
                    "forkedFromChatTitle": config.get("forked_from_chat_title") or "",
                }
                if (source := config.get("forked_from_chat_id"))
                and grant.permissions.permits_chat(source)
                else {}
            ),
            "model": (
                config.get("model")
                or config.get("subagent_model")
                or get_preferred_chat_model()
            )
            if native
            else None,
        }
        chat_log = getattr(db, "chat_log", None)
        log_stat = (
            chat_log.stat(chat_id)
            if chat_log is not None and get_live_turns().overlay(chat_id) is None
            else None
        )
        title = None
        if log_stat is not None and hasattr(db, "get_chat_titles"):
            title = db.get_chat_titles([chat_id]).get(chat_id)
        return meta, log_stat, title

    meta, log_stat, fast_title = await asyncio.to_thread(_load_meta)
    fast_etag: str | None = None
    if meta is not None and log_stat is not None and fast_title is not None:
        fast_etag = _fast_chat_etag(
            chat_id,
            log_stat=log_stat,
            title=fast_title,
            is_running=is_background_streaming(chat_id),
            meta=meta,
            query=query,
        )
        if fast_etag and _etag_matches(if_none_match, fast_etag):
            latest = authorize(request, chat_id)
            if latest.permissions != grant.permissions:
                raise HTTPException(409, "Conversation permissions changed; retry")
            return Response(
                status_code=304,
                headers={"ETag": fast_etag, "Cache-Control": "no-store"},
            )

    try:
        data = await load_chat_payload(
            chat_id,
            include_runtime=False,
            message_limit=query.limit,
            message_before=query.before,
        )
    except TypeError:
        data = await load_chat_payload(chat_id, include_runtime=False)
    if data is None:
        raise HTTPException(404, "Conversation unavailable")
    if meta is None:
        # Regent may have been created on demand inside load_chat_payload.
        meta, log_stat, fast_title = await asyncio.to_thread(_load_meta)
    if meta is None:
        raise HTTPException(404, "Conversation unavailable")

    native = meta["runtime"] == "native"
    catalog = (
        await asyncio.to_thread(get_model_catalog, request.app.state)
        if native and query.include_models
        else None
    )

    def _prepare_messages() -> tuple[list, int, int, bool]:
        all_messages = data.get("messages") or []
        if paginated and "totalMessages" in data and "messageOffset" in data:
            return (
                compact_for_phone(with_media(all_messages)),
                int(data["messageOffset"]),
                int(data["totalMessages"]),
                bool(data.get("hasMoreMessages", False)),
            )
        window, offset, total, has_more = slice_messages_window(
            all_messages, limit=query.limit, before=query.before
        )
        return compact_for_phone(with_media(window)), offset, total, has_more

    messages, offset, total, has_more = await asyncio.to_thread(_prepare_messages)
    mid = authorize(request, chat_id)
    if mid.permissions != grant.permissions:
        raise HTTPException(409, "Conversation permissions changed; retry")
    payload: dict[str, object] = {
        **{key: data[key] for key in ("id", "title", "isRunning") if key in data},
        "messages": messages,
        **(
            {
                "totalMessages": total,
                "messageOffset": offset,
                "hasMoreMessages": has_more,
            }
            if paginated
            else {}
        ),
        **meta,
        **(
            {"models": list(catalog.models)}
            if catalog
            else {"models": []}
            if not native
            else {}
        ),
    }
    response = await asyncio.to_thread(reply, payload)

    latest = authorize(request, chat_id)
    if latest.permissions != grant.permissions:
        raise HTTPException(409, "Conversation permissions changed; retry")

    etag = fast_etag
    if etag is None:
        body_bytes = bytes(getattr(response, "body", b"") or b"")
        etag = f'W/"{hashlib.sha256(body_bytes).hexdigest()[:16]}"'
    if _etag_matches(if_none_match, etag):
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": "no-store"},
        )
    response.headers["ETag"] = etag
    return response


# Large enough for any log someone reads on a phone, small enough to hold in memory there.
MAX_TOOL_DETAIL = 200_000


async def tool_detail(request: Request) -> JSONResponse:
    chat_id = request.path_params["chat_id"]
    authorize(request, chat_id)
    from suzent.routes.chat_routes import load_chat_payload

    data = await load_chat_payload(chat_id, include_runtime=False)
    if data is None:
        raise HTTPException(404, "Conversation unavailable")
    part = find_tool_part(
        data.get("messages") or [], request.path_params["tool_call_id"]
    )
    if part is None:
        raise HTTPException(404, "Tool call unavailable")
    cap = (
        None
        if ToolDetailQuery.model_validate(dict(request.query_params)).full
        else MAX_TOOL_DETAIL
    )
    values = {
        key: value
        if isinstance(value := part.get(key) or "", str)
        else json.dumps(value, ensure_ascii=False)
        for key in ("args", "output")
    }
    authorize(request, chat_id)
    return reply(
        {
            "toolCallId": part["toolCallId"],
            **{key: value[:cap] for key, value in values.items()},
            "truncated": cap is not None
            and any(len(value) > cap for value in values.values()),
        }
    )


async def media(request: Request) -> Response:
    chat_id = request.path_params["chat_id"]
    authorize(request, chat_id)
    stored_chat = get_database().get_chat(chat_id)
    if stored_chat is None:
        raise HTTPException(404, "Conversation unavailable")
    messages = list(getattr(stored_chat, "messages", None) or [])
    from suzent.core.live_turn import get_live_turns

    if live := get_live_turns().overlay(chat_id):
        messages.append(live)
    target = find_media_target(messages, request.path_params["media_id"])
    if target is None:
        raise HTTPException(404, "Media unavailable")
    from suzent.routes.sandbox_routes import (
        _file_response_with_cache,
        _get_resolver_for_request,
    )

    if target.snapshot_id:
        from suzent.core.sent_snapshots import resolve_snapshot

        blob_path = resolve_snapshot(chat_id, target.snapshot_id, messages=messages)
        if blob_path is None:
            raise HTTPException(404, "Media unavailable")
        return _file_response_with_cache(
            request,
            blob_path,
            media_type=target.content_type,
            immutable=True,
            etag_override=f'"{target.snapshot_id}"',
        )

    try:
        host_path = _get_resolver_for_request(chat_id).resolve(target.path)
    except ValueError:
        raise HTTPException(404, "Media unavailable") from None
    if not host_path.is_file():
        raise HTTPException(404, "Media unavailable")
    return _file_response_with_cache(
        request,
        host_path,
        media_type=target.content_type,
        immutable=False,
    )


PLAN_STATUSES = {"pending", "in_progress", "completed", "cancelled", "blocked"}


def plan_status(task: object) -> str:
    status = getattr(task, "status", "pending")
    if getattr(task, "blocked_by", None) and status == "pending":
        return "blocked"
    return status if status in PLAN_STATUSES else "pending"


def context_summary(stored_chat: object) -> dict[str, object]:
    """The desktop context headline, without re-estimating the saved agent state."""
    from suzent.core.context_compressor import resolve_context_limit
    from suzent.core.providers import get_preferred_chat_model

    usage = dict(getattr(stored_chat, "context_usage", None) or {})
    config = getattr(stored_chat, "config", None) or {}
    try:
        limit = resolve_context_limit(config.get("model") or get_preferred_chat_model())
    except Exception:
        limit = usage.get("context_limit")
    measured = usage.get("context_tokens")
    if measured is None:
        measured = usage.get("total_tokens")
    breakdown = usage.get("context_breakdown") or {}
    categories = sorted(
        (
            {"id": str(category["id"]), "tokens": int(category["tokens"])}
            for category in breakdown.get("categories", [])
            if isinstance(category, dict) and category.get("tokens", 0) > 0
        ),
        key=lambda category: -category["tokens"],
    )
    return {
        "usedTokens": measured,
        "limit": limit or None,
        "percent": min(100.0, measured * 100 / limit)
        if measured is not None and limit
        else None,
        "reserveTokens": breakdown.get("reserve_tokens"),
        "categories": categories,
    }


async def overview(request: Request) -> JSONResponse:
    chat_id = request.path_params["chat_id"]
    grant = authorize(request, chat_id)
    db = get_database()
    stored_chat = db.get_chat(chat_id)
    if stored_chat is None:
        raise HTTPException(404, "Conversation unavailable")
    if chat_id == FOCAL_CHAT_ID:
        from suzent.core.chat_status import list_chat_states
        from suzent.core.heartbeat import get_active_heartbeat

        def build_regent_overview() -> dict[str, object]:
            rows = list_chat_states()
            active = [row for row in rows if row["state"] in ("waiting", "running")]
            active.sort(
                key=lambda row: (
                    row["state"] != "waiting",
                    row.get("waitingKind") not in ("question", "approval"),
                )
            )
            runner = get_active_heartbeat()
            hb_status = runner.get_status(FOCAL_CHAT_ID) if runner is not None else None
            cfg = stored_chat.config or {}
            hb_enabled = (
                bool(hb_status.get("enabled", False))
                if isinstance(hb_status, dict)
                else bool(cfg.get("heartbeat_enabled", False))
            )
            hb_interval = (
                hb_status.get("interval_minutes")
                if isinstance(hb_status, dict)
                else None
            )
            hb_running = (
                bool(hb_status.get("running", False))
                if isinstance(hb_status, dict)
                else False
            )
            scope = mailbox_scope(grant)
            unread_items = (
                db.list_mailbox_items(limit=5, unread_only=True, chat_ids=scope)
                if hasattr(db, "list_mailbox_items")
                else []
            )
            mailbox_unread = (
                db.count_unread_mailbox_notifications(chat_ids=scope)
                if hasattr(db, "count_unread_mailbox_notifications")
                else 0
            )
            mailbox_preview = []
            for item in unread_items:
                pres = mailbox_presentation(item)
                mailbox_preview.append(
                    {
                        "id": item.id,
                        "title": pres.title or item.source_name or item.event_type,
                        "summary": item.summary,
                        "createdAt": item.created_at.astimezone().isoformat(),
                    }
                )
            try:
                wakeups = focal_wakeups()
            except Exception:
                wakeups = []
            return {
                "goal": None,
                "tasks": [],
                "workQueue": [
                    {
                        key: row.get(key)
                        for key in (
                            "chatId",
                            "title",
                            "projectId",
                            "projectName",
                            "state",
                            "waitingKind",
                            "waitingReason",
                            "summary",
                            "lastActiveAt",
                            "openTasks",
                            "doneTasks",
                        )
                    }
                    for row in active
                ],
                "regentPanel": {
                    "heartbeat": {
                        "enabled": hb_enabled,
                        "intervalMinutes": hb_interval,
                        "running": hb_running,
                    },
                    "wakeups": wakeups,
                    "mailboxUnread": mailbox_unread,
                    "mailboxPreview": mailbox_preview,
                },
                "context": context_summary(stored_chat),
            }

        return reply(await asyncio.to_thread(build_regent_overview))
    project_id = db.get_chat_projects([chat_id]).get(chat_id, (None, None))[0]
    goal = db.get_goal(project_id, chat_id=chat_id) if project_id else None
    tasks = (
        db.list_tasks(
            project_id=project_id,
            chat_id=chat_id,
            include_completed=True,
            include_cancelled=True,
            steps_for_chat=chat_id,
        )
        if project_id
        else []
    )
    # Descriptions, results and file paths stay on the desktop; the phone shows status.
    return reply(
        {
            "goal": {
                "objective": goal.objective,
                "status": goal.status,
                "turnsElapsed": goal.turns_elapsed,
                "maxTurns": goal.max_turns,
            }
            if goal
            else None,
            "tasks": [
                {
                    "id": str(task.id),
                    "title": task.title,
                    "activeForm": task.active_form,
                    "status": plan_status(task),
                }
                for task in tasks
            ],
            "context": context_summary(stored_chat),
        }
    )


def mailbox_scope(grant: Principal) -> list[str] | None:
    permissions = grant.permissions
    return (
        None
        if permissions.all_chats
        else [
            chat_id
            for chat_id in permissions.chat_ids
            if permissions.permits_chat(chat_id)
        ]
    )


MOBILE_LIST_PAYLOAD_MAX_CHARS = 512


def mobile_mailbox_card(
    item, *, pre_parsed: tuple[dict[str, str], str, object] | None = None
) -> dict:
    """The structured card and the unwrapped payload; headers inform the parse but stay host-only."""
    if pre_parsed is None:
        pre_parsed = parse_mailbox_payload(
            item.payload or "", item.headers_json or "{}"
        )
    merged_headers, raw_body, _parsed = pre_parsed
    try:
        card = inspect_mailbox_payload(
            source_name=item.source_name,
            source_kind=item.source_kind,
            event_type=item.event_type,
            summary=item.summary,
            payload=item.payload or "",
            headers=merged_headers,
            pre_parsed=pre_parsed,
        )
    except Exception:
        # One odd payload must not keep the whole inbox page from loading.
        logger.warning(f"Mailbox item {item.id} has no card: {traceback.format_exc()}")
        raw = raw_body
        card = None
    else:
        raw = card.pop("raw")
    stripped = raw.strip()
    has_payload = bool(stripped and stripped != "{}")
    truncated = len(raw) > MOBILE_LIST_PAYLOAD_MAX_CHARS
    return {
        "payload": raw[:MOBILE_LIST_PAYLOAD_MAX_CHARS] if truncated else raw,
        "hasPayload": has_payload,
        "payloadTruncated": truncated,
        "card": card,
    }


def _serialize_mailbox_item(item, deliveries: dict[str, str]) -> dict:
    pre_parsed = parse_mailbox_payload(item.payload or "", item.headers_json or "{}")
    merged_headers, _raw_body, parsed = pre_parsed
    parsed_body = parsed if isinstance(parsed, dict) else {}
    return {
        "id": item.id,
        "source": item.source_name,
        "sourceKind": item.source_kind,
        "eventType": item.event_type,
        "presentation": mailbox_presentation(
            item, parsed_body=parsed_body, parsed_headers=merged_headers
        ).model_dump(),
        "summary": item.summary,
        **mobile_mailbox_card(item, pre_parsed=pre_parsed),
        "status": "error"
        if deliveries.get(item.inbox_message_id or "") == "failed"
        else item.route_status,
        "chatId": item.target_chat_id,
        "createdAt": item.created_at.astimezone().isoformat(),
        "readAt": item.read_at.astimezone().isoformat() if item.read_at else None,
    }


def _build_mailbox_page(
    grant: Principal, body: MailboxPageRequest
) -> dict[str, object]:
    db = get_database()
    scope = mailbox_scope(grant)
    rows = db.list_mailbox_items(
        limit=body.limit + 1,
        offset=body.offset,
        chat_ids=scope,
        route_status="notified" if body.category == "notifications" else None,
        source_kind="agent_inbox" if body.category == "agent" else None,
        exclude_source_kind="agent_inbox" if body.category == "external" else None,
    )
    page = rows[: body.limit]
    # Delivery happens after the item is stored, so a failed hand-off reads as an error.
    deliveries = db.agent_message_statuses(
        [row.inbox_message_id for row in page if row.inbox_message_id]
    )
    chat_ids = list(
        dict.fromkeys(
            row.target_chat_id
            for row in page
            if row.target_chat_id and grant.permissions.permits_chat(row.target_chat_id)
        )
    )
    chats: list[dict[str, object]] = []
    if chat_ids and hasattr(db, "mobile_chat_page"):
        records, _ = db.mobile_chat_page(chat_ids, kind="status", limit=100)
        chats = chat_summaries(records, grant)
        if FOCAL_CHAT_ID in chat_ids:
            chats.insert(0, regent_summary())
    # Routing metadata and webhook headers are host-only; expose just the inbox content.
    return {
        "items": [_serialize_mailbox_item(item, deliveries) for item in page],
        "unread": db.count_unread_mailbox_notifications(chat_ids=scope),
        "hasMore": len(rows) > body.limit,
        "chats": chats,
    }


async def mailbox_page(request: Request) -> JSONResponse:
    body = await parse(request, MailboxPageRequest)
    grant = authorize(request)
    payload = await asyncio.to_thread(_build_mailbox_page, grant, body)
    return reply(payload)


def _load_mailbox_item_payload(grant: Principal, item_id: int) -> dict[str, object]:
    db = get_database()
    scope = mailbox_scope(grant)
    item = db.get_mailbox_item(item_id)
    if item is None:
        raise HTTPException(404, "Mailbox item unavailable")
    if scope is not None and item.target_chat_id not in scope:
        raise HTTPException(404, "Mailbox item unavailable")
    _, body_text = unwrap_webhook_payload(item.payload or "")
    return {"id": item.id, "payload": body_text}


async def mailbox_item(request: Request) -> JSONResponse:
    grant = authorize(request)
    raw_id = request.path_params.get("item_id", "")
    try:
        item_id = int(raw_id)
    except ValueError:
        raise HTTPException(400, "Invalid mailbox item id") from None
    if item_id <= 0:
        raise HTTPException(400, "Invalid mailbox item id")
    payload = await asyncio.to_thread(_load_mailbox_item_payload, grant, item_id)
    return reply(payload)


async def mailbox_read(request: Request) -> JSONResponse:
    body = await parse(request, MailboxReadRequest)
    grant = authorize(request)
    db = get_database()
    scope = mailbox_scope(grant)
    marked = db.mark_mailbox_notifications_read(
        None if body.all else body.ids, chat_ids=scope
    )
    return reply(
        {
            "marked": marked,
            "unread": db.count_unread_mailbox_notifications(chat_ids=scope),
        }
    )


async def mailbox_unread(request: Request) -> JSONResponse:
    body = await parse(request, MailboxUnreadRequest)
    grant = authorize(request)
    db = get_database()
    scope = mailbox_scope(grant)
    marked = db.mark_mailbox_notifications_unread(body.ids, chat_ids=scope)
    return reply(
        {
            "marked": marked,
            "unread": db.count_unread_mailbox_notifications(chat_ids=scope),
        }
    )


async def answer_regent_todo(request: Request) -> JSONResponse:
    from suzent.routes.chat_routes import send_todo_answer

    authorize(request, action="send")
    body = await parse(request, RegentTodoRequest)
    return await send_todo_answer(request, body.todo_id, body.option, mobile=True)


async def start_regent_step(request: Request) -> JSONResponse:
    from suzent.routes.chat_routes import start_step

    authorize(request, FOCAL_CHAT_ID, "send")
    body = await parse(request, RegentStepRequest)
    return await start_step(request, body.step_id, mobile=True)


async def dismiss_regent_step(request: Request) -> JSONResponse:
    from suzent.routes.chat_routes import dismiss_step

    authorize(request, FOCAL_CHAT_ID, "manage_chats")
    body = await parse(request, RegentStepRequest)
    return await dismiss_step(body.step_id)


async def set_regent_heartbeat(request: Request) -> JSONResponse:
    body = await parse(request, RegentHeartbeatRequest)
    authorize(request, FOCAL_CHAT_ID, "manage_chats")
    from suzent.routes.heartbeat_routes import disable_heartbeat, enable_heartbeat

    route = enable_heartbeat if body.enabled else disable_heartbeat
    response = await route(forwarded(request, {"chat_id": FOCAL_CHAT_ID}))
    if response.status_code >= 400:
        return response
    return reply({"ok": True, "enabled": body.enabled})


async def cancel_regent_wakeup(request: Request) -> JSONResponse:
    body = await parse(request, RegentWakeupCancelRequest)
    authorize(request, FOCAL_CHAT_ID, "manage_chats")
    cancelled = await asyncio.to_thread(cancel_focal_wakeup, body.job_id)
    if not cancelled:
        raise HTTPException(404, "Wake-up not found")
    return reply({"ok": True})


async def scheduled_tasks(request: Request) -> JSONResponse:
    grant = authorize(request)
    return reply({"tasks": await asyncio.to_thread(_scheduled_task_rows, grant)})


def _scheduled_task_rows(grant: Principal) -> list[dict[str, object]]:
    db = get_database()
    from suzent.core.stream_registry import is_background_streaming
    from suzent.routes.cron_routes import _task_chat_id

    tasks: list[dict[str, object]] = []
    for job in db.list_cron_jobs():
        # Heartbeats are the desktop's local background checks, not scheduled tasks.
        # Tasks bound to Regent's own chat stay listed here: the desktop hides them
        # because its Regent card surfaces them, and a paired device has no card.
        if job.source == "heartbeat":
            continue
        chat_id = _task_chat_id(job)
        if not grant.permissions.permits_chat(chat_id):
            continue
        stored_chat = db.get_chat_row_metadata(chat_id)
        # Same source as the desktop automation list: the newest run's finish time lets a
        # client tell an unresolved failure from one already answered in the chat.
        latest_runs = db.list_cron_runs(job.id, limit=1)
        latest_run = latest_runs[0] if latest_runs else None
        tasks.append(
            {
                "id": str(job.id),
                "name": job.name,
                "chatId": chat_id if stored_chat else None,
                "active": job.active,
                "isRunning": is_background_streaming(chat_id),
                "nextRunAt": job.next_run_at.astimezone().isoformat()
                if job.next_run_at
                else None,
                "lastRunAt": job.last_run_at.astimezone().isoformat()
                if job.last_run_at
                else None,
                "chatUpdatedAt": stored_chat.updated_at.astimezone().isoformat()
                if stored_chat
                else None,
                "lastRunFinishedAt": latest_run.finished_at.astimezone().isoformat()
                if latest_run and latest_run.finished_at
                else None,
                "hasError": bool(job.last_error),
            }
        )
    return tasks


def allowed_projects(grant: Principal) -> list[dict[str, str]]:
    db = get_database()
    allowed = (
        None
        if grant.permissions.all_chats
        else {
            value[0]
            for value in db.get_chat_projects(grant.permissions.chat_ids).values()
        }
    )
    return [
        {"id": project.id, "name": project.name}
        for project in db.list_projects()
        if allowed is None or project.id in allowed
    ]


async def composer(request: Request) -> JSONResponse:
    authorize(request)
    from suzent.core.providers import get_preferred_chat_model

    catalog = await asyncio.to_thread(get_model_catalog, request.app.state)
    authorize(request)
    return reply(
        {
            "id": "",
            "title": "",
            "messages": [],
            "model": get_preferred_chat_model(),
            "models": list(catalog.models),
        }
    )


async def model_catalog_payload(
    request: Request, grant: Principal
) -> dict[str, object]:
    catalog = await asyncio.to_thread(get_model_catalog, request.app.state)
    grant = authorize(request)
    return {
        "models": list(catalog.models),
        "starredModels": list(catalog.starred),
        "canManage": grant.permissions.send,
    }


async def model_catalog(request: Request) -> JSONResponse:
    return reply(await model_catalog_payload(request, authorize(request)))


async def star_model(request: Request) -> JSONResponse:
    grant = authorize(request, action="send")
    body = await parse(request, StarModelRequest)
    from suzent.core.providers import get_enabled_models_from_db
    from suzent.routes.config_routes import toggle_starred_model

    if body.model not in get_enabled_models_from_db():
        raise HTTPException(400, "Model unavailable")
    response = await toggle_starred_model(forwarded(request, body.model_dump()))
    if response.status_code != 200:
        return reply({"error": "Could not update model favorite"}, response.status_code)
    authorize(request, action="send")
    invalidate_model_catalog()
    payload = await model_catalog_payload(request, grant)
    if is_host(request):
        payload = {**json.loads(response.body), **payload}
    return reply(payload)


async def refresh_models(request: Request) -> JSONResponse:
    grant = authorize(request, action="send")
    from suzent.routes.config_routes import refresh_all_provider_models

    response = await refresh_all_provider_models(forwarded(request, {}))
    if response.status_code != 200:
        return reply({"error": "Could not refresh models"}, response.status_code)
    authorize(request, action="send")
    invalidate_model_catalog()
    payload = await model_catalog_payload(request, grant)
    if is_host(request):
        payload = {**json.loads(response.body), **payload}
    return reply(payload)


MAX_PHONE_ARTIFACTS = 500
PHONE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
MAX_THUMB_CACHE_FILES = 1000
_THUMB_LOCKS_GUARD = threading.Lock()
_THUMB_LOCKS: dict[str, threading.Lock] = {}


def artifact_id(item: ArtifactEntry) -> str:
    # The size and time make a rewritten file a new id, so phones never show a stale copy.
    return artifact_entry_id(item)


def _filter_visible_artifacts(
    index: ArtifactIndex, identity: Principal
) -> ArtifactIndex:
    permissions = identity.permissions
    if permissions.all_chats:
        return index
    return index.model_copy(
        update={
            "items": [
                item
                for item in index.items
                if item.chat_id is not None and permissions.permits_chat(item.chat_id)
            ]
        }
    )


def _item_visible(item: ArtifactEntry, identity: Principal) -> bool:
    permissions = identity.permissions
    if permissions.all_chats:
        return True
    return item.chat_id is not None and permissions.permits_chat(item.chat_id)


def visible_artifacts(identity: Principal) -> ArtifactIndex:
    """The desktop's artifacts this client may see: a scoped phone only gets files its chats made."""
    return _filter_visible_artifacts(build_artifact_index(), identity)


async def _load_visible_artifacts(
    identity: Principal, *, max_age: float = ARTIFACT_INDEX_TTL_S
) -> ArtifactIndex:
    if build_artifact_index is _artifact_index_mod.build_artifact_index:
        index = await load_artifact_index(max_age=max_age)
    else:
        index = await asyncio.to_thread(build_artifact_index)
    return _filter_visible_artifacts(index, identity)


def _artifacts_etag(items: list[ArtifactEntry], total: int) -> str:
    digest = hashlib.sha256()
    digest.update(f"total:{total}\n".encode())
    for item in items:
        digest.update(
            f"{artifact_id(item)}|{item.project_id}|{item.chat_id or ''}|{item.chat_title or ''}\n".encode()
        )
    return f'"{digest.hexdigest()[:24]}"'


def _artifact_thumb_cache_dir() -> Path:
    return Path(CONFIG.sandbox_data_path) / "cache" / "artifact_thumbs"


def _thumb_lock(key: str) -> threading.Lock:
    with _THUMB_LOCKS_GUARD:
        lock = _THUMB_LOCKS.get(key)
        if lock is None:
            if len(_THUMB_LOCKS) > 512:
                _THUMB_LOCKS.clear()
            lock = threading.Lock()
            _THUMB_LOCKS[key] = lock
        return lock


def _prune_thumb_cache(cache_dir: Path) -> None:
    try:
        entries = [
            p
            for p in cache_dir.iterdir()
            if p.is_file() and not p.name.endswith(".tmp")
        ]
        if len(entries) <= MAX_THUMB_CACHE_FILES:
            return
        entries.sort(key=lambda p: p.stat().st_mtime)
        for victim in entries[: len(entries) - MAX_THUMB_CACHE_FILES]:
            with contextlib.suppress(OSError):
                victim.unlink()
    except OSError:
        pass


def _ensure_artifact_thumbnail(
    source_path: Path, wanted_id: str, max_side: int
) -> tuple[Path, str] | None:
    """Generate and disk-cache a resized thumbnail; returns None if Pillow is unavailable or fails."""
    try:
        from PIL import Image, ImageOps, features
    except ImportError:
        return None

    use_webp = bool(features.check("webp"))
    ext = "webp" if use_webp else "jpg"
    mime = "image/webp" if use_webp else "image/jpeg"
    cache_dir = _artifact_thumb_cache_dir()
    target = cache_dir / f"{wanted_id}_{max_side}.{ext}"
    if target.is_file():
        return target, mime

    lock = _thumb_lock(f"{wanted_id}_{max_side}")
    with lock:
        if target.is_file():
            return target, mime
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            with Image.open(source_path) as raw_img:
                img = ImageOps.exif_transpose(raw_img)
                if getattr(img, "is_animated", False):
                    img.seek(0)
                img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                if use_webp:
                    if img.mode not in ("RGB", "RGBA"):
                        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
                    save_kwargs: dict[str, object] = {
                        "format": "WEBP",
                        "quality": 80,
                        "method": 4,
                    }
                else:
                    if img.mode in ("RGBA", "LA") or (
                        img.mode == "P" and "transparency" in img.info
                    ):
                        rgba = img.convert("RGBA")
                        bg = Image.new("RGB", rgba.size, (255, 255, 255))
                        bg.paste(rgba, mask=rgba.getchannel("A"))
                        img = bg
                    elif img.mode != "RGB":
                        img = img.convert("RGB")
                    save_kwargs = {
                        "format": "JPEG",
                        "quality": 82,
                        "optimize": True,
                    }
                tmp = (
                    cache_dir
                    / f".{wanted_id}_{max_side}_{os.getpid()}_{threading.get_ident()}.tmp"
                )
                try:
                    img.save(tmp, **save_kwargs)
                    os.replace(tmp, target)
                except Exception:
                    with contextlib.suppress(OSError):
                        tmp.unlink()
                    raise
            _prune_thumb_cache(cache_dir)
            return target, mime
        except Exception as exc:
            logger.debug(
                "Artifact thumbnail generation failed for {}: {}", source_path.name, exc
            )
            return None


def phone_artifact(item: ArtifactEntry, project_names: dict[str, str]) -> dict:
    suffix = PurePath(item.name).suffix.lower()
    # Phones cannot draw SVG as a picture, so it travels as a document.
    kind = (
        "file"
        if item.kind == "image" and suffix not in PHONE_IMAGE_SUFFIXES
        else item.kind
    )
    return {
        "id": artifact_id(item),
        "name": item.name,
        "kind": kind,
        "contentType": mimetypes.guess_type(item.name)[0] or "application/octet-stream",
        "size": item.size,
        "modified": item.modified,
        "projectId": item.project_id,
        "projectName": project_names.get(item.project_id),
        "chatId": item.chat_id,
        "chatTitle": item.chat_title,
    }


async def artifacts(request: Request) -> Response:
    identity = authorize(request)
    index = await _load_visible_artifacts(identity)
    authorize(request)
    page_items = index.items[:MAX_PHONE_ARTIFACTS]
    etag = _artifacts_etag(page_items, len(index.items))
    if _etag_matches(request.headers.get("if-none-match"), etag):
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": "no-cache"},
        )
    names = {project.id: project.name for project in index.projects}
    return JSONResponse(
        {
            "items": [phone_artifact(item, names) for item in page_items],
            "total": len(index.items),
        },
        headers={"ETag": etag, "Cache-Control": "no-cache"},
    )


async def artifact_file(request: Request) -> Response:
    identity = authorize(request)
    wanted = request.path_params["artifact_id"]
    raw_w = request.query_params.get("w")
    thumb_w: int | None = None
    if raw_w is not None:
        try:
            thumb_w = ArtifactFileQuery.model_validate({"w": raw_w}).w
        except ValidationError:
            raise HTTPException(400, "Invalid query parameters") from None

    if build_artifact_index is _artifact_index_mod.build_artifact_index:
        candidate = await lookup_artifact_entry(wanted)
        target = (
            candidate
            if candidate is not None and _item_visible(candidate, identity)
            else None
        )
    else:
        index = await _load_visible_artifacts(identity)
        target = next(
            (item for item in index.items if artifact_id(item) == wanted), None
        )

    authorize(request)
    if target is None or not Path(target.path).is_file():
        raise HTTPException(404, "File unavailable")
    from suzent.routes.sandbox_routes import _file_response_with_cache

    source_path = Path(target.path)
    suffix = PurePath(target.name).suffix.lower()
    if (
        thumb_w is not None
        and target.kind == "image"
        and suffix in PHONE_IMAGE_SUFFIXES
    ):
        thumb = await asyncio.to_thread(
            _ensure_artifact_thumbnail, source_path, wanted, thumb_w
        )
        if thumb is not None:
            thumb_path, thumb_mime = thumb
            return _file_response_with_cache(
                request,
                thumb_path,
                media_type=thumb_mime,
                immutable=True,
                etag_override=f'"{wanted}-w{thumb_w}"',
            )

    return _file_response_with_cache(
        request,
        source_path,
        media_type=mimetypes.guess_type(target.name)[0] or "application/octet-stream",
        immutable=True,
    )


async def projects(request: Request) -> JSONResponse:
    identity = authorize(request)
    if identity.grant is None:
        from suzent.routes.project_routes import list_projects

        response = await list_projects(request)
        if response.status_code != 200:
            return response
        return reply({"projects": json.loads(response.body)})
    return reply({"projects": allowed_projects(identity)})


async def create(request: Request) -> JSONResponse:
    grant = authorize(request, action="create_chats")
    body = await parse(request, CreateRequest)
    if body.project_id is not None and body.project_id not in {
        project["id"] for project in allowed_projects(grant)
    }:
        raise HTTPException(403, "Project not shared with this device")
    from suzent.routes.chat_routes import create_chat

    response = await create_chat(forwarded(request, body.model_dump(exclude_none=True)))
    if response.status_code != 201:
        return response
    data = json.loads(response.body)
    store = get_mobile_store(request) if not is_host(request) else None
    if store is not None and not store.add_chat(grant.device_id, data["id"]):
        raise HTTPException(401, "Mobile credential revoked")
    return reply(
        {key: data[key] for key in ("id", "title", "messages") if key in data}, 201
    )


async def upload(request: Request) -> JSONResponse:
    chat_id = request.query_params.get("chat_id", "")
    if not chat_id or "/" in chat_id or len(chat_id) > 200:
        raise HTTPException(400, "Invalid mobile request")
    grant = authorize(request, chat_id, "send")
    try:
        declared = int(request.headers.get("content-length", ""))
    except ValueError:
        raise HTTPException(411, "Uploads must declare their length") from None
    if declared > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Attachments are too large")
    if get_database().get_chat(chat_id) is None:
        if chat_id == FOCAL_CHAT_ID:
            get_or_create_focal_chat()
        else:
            raise HTTPException(404, "Conversation unavailable")
    from starlette.datastructures import UploadFile

    from suzent.routes.sandbox_routes import save_uploads

    async with request.form(
        max_files=MAX_ATTACHMENTS_PER_MESSAGE, max_fields=1
    ) as form:
        files = [item for item in form.getlist("files") if isinstance(item, UploadFile)]
        if not files:
            raise HTTPException(400, "No attachments provided")
        saved = await save_uploads(chat_id, files)
    return reply(
        {
            "attachments": [
                {
                    "id": attachment_registry.issue(grant.device_id, chat_id, meta),
                    "filename": meta["filename"],
                    "mime_type": meta["mime_type"],
                    "size": meta["size"],
                }
                for meta in saved
            ]
        }
    )


def turn_config(chat_id: str, model: str | None) -> tuple[dict, bool]:
    """The stored chat config with the phone's model choice applied, and whether the chat runs natively."""
    from suzent.core.providers import (
        get_preferred_chat_model,
        get_enabled_models_from_db,
    )

    chat = get_database().get_chat(chat_id)
    if chat is None:
        raise HTTPException(404, "Conversation unavailable")
    config = dict(chat.config or {})
    native = str(config.get("runtime", "native")).lower() != "acp"
    if model is not None:
        if not native or model not in get_enabled_models_from_db():
            raise HTTPException(400, "Model unavailable for this conversation")
        config["model"] = model
    elif native and not config.get("model"):
        config["model"] = config.get("subagent_model") or get_preferred_chat_model()
    return config, native


def remember_model(chat_id: str, config: dict, native: bool) -> None:
    if native and config.get("model"):
        get_database().merge_chat_config(chat_id, {"model": config["model"]})


def _sent_from(sender: Principal, body: PhoneMessage) -> dict[str, object] | None:
    """Where the paired device sent this from, or None for the desktop itself."""
    if sender.grant is None:
        return None
    return {
        "platform": sender.grant.platform,
        "time_zone": body.time_zone,
    }


async def send(request: Request) -> JSONResponse:
    body = await parse(request, SendRequest)
    grant = authorize(request, body.chat_id, "send")
    if body.message.lstrip().startswith("/"):
        raise HTTPException(403, "Desktop commands are not available to mobile clients")
    from suzent.routes.chat_routes import chat_send

    db = get_database()
    config, native = turn_config(body.chat_id, body.model)
    payload = body.model_dump(
        exclude={"model", "attachments", "time_zone"},
        exclude_none=True,
    )
    if body.attachments:
        files = attachment_registry.resolve(
            grant.device_id, body.chat_id, body.attachments
        )
        if files is None:
            raise HTTPException(400, "Attachment expired; attach it again")
        payload["files"] = files
    payload["config"] = config
    payload["sent_from"] = _sent_from(grant, body)
    already_sent = body.client_message_id is not None and db.has_client_message(
        body.chat_id, body.client_message_id
    )
    response = await chat_send(forwarded(request, payload))
    if response.status_code == 202 and not already_sent:
        remember_model(body.chat_id, config, native)
    return response


async def steer(request: Request) -> JSONResponse:
    """Interrupt the running turn and continue it with a new message, like Enter mid-turn on desktop."""
    body = await parse(request, SteerRequest)
    device = authorize(request, body.chat_id, "send")
    authorize(request, body.chat_id, "stop")
    if body.message.lstrip().startswith("/"):
        raise HTTPException(403, "Desktop commands are not available to mobile clients")
    from suzent.core.stream_registry import is_background_streaming
    from suzent.routes.chat_routes import chat_send, steer_chat_send

    config, native = turn_config(body.chat_id, body.model)
    payload = {
        "chat_id": body.chat_id,
        "message": body.message,
        "config": config,
        "sent_from": _sent_from(device, body),
    }
    # The turn may have ended while the phone was deciding; then the message
    # simply starts the next one.
    route = steer_chat_send if is_background_streaming(body.chat_id) else chat_send
    response = await route(forwarded(request, payload))
    if response.status_code == 202:
        remember_model(body.chat_id, config, native)
    return response


async def stop(request: Request) -> JSONResponse:
    body = await parse(request, ChatRequest)
    authorize(request, body.chat_id, "stop")
    from suzent.routes.chat_routes import stop_chat

    return await stop_chat(forwarded(request, body.model_dump()))


async def message_action(request: Request) -> JSONResponse:
    body = await parse(request, MessageActionRequest)
    if body.chat_id == FOCAL_CHAT_ID:
        raise HTTPException(403, "Regent conversation actions are unavailable")
    grant = authorize(request, body.chat_id)
    db = get_database()
    stored = db.get_chat(body.chat_id)
    if stored is None:
        raise HTTPException(404, "Conversation unavailable")
    from suzent.core.stream_registry import is_background_streaming

    if is_background_streaming(body.chat_id):
        raise HTTPException(409, "Conversation is running")
    messages = stored.messages or []
    if body.message_index >= len(messages):
        raise HTTPException(400, "Message unavailable")
    if body.action == "fork":
        authorize(request, body.chat_id, "create_chats")
        from suzent.core.fork import assistant_message_boundaries, fork_chat

        if messages[body.message_index].get("role") not in {"assistant", "tool"}:
            raise HTTPException(400, "Select an assistant reply to branch")
        boundary = next(
            (
                end
                for end in assistant_message_boundaries(messages)
                if end > body.message_index
            ),
            None,
        )
        if boundary is None:
            raise HTTPException(400, "Assistant reply unavailable")
        try:
            new_id, _ = fork_chat(body.chat_id, message_index=boundary)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        if not is_host(request) and not get_mobile_store(request).add_chat(
            grant.device_id, new_id
        ):
            raise HTTPException(401, "Mobile credential revoked")
        return reply({"chat_id": new_id})
    authorize(request, body.chat_id, "send")
    authorize(request, body.chat_id, "manage_chats")
    config = dict(stored.config or {})
    if str(config.get("runtime", "native")).lower() == "acp":
        raise HTTPException(400, "Retry is unavailable for this runtime")
    if body.action == "edit" and (body.text or "").lstrip().startswith("/"):
        raise HTTPException(403, "Desktop commands are not available to mobile clients")
    if body.model is not None:
        from suzent.core.providers import get_enabled_models_from_db

        if body.model not in get_enabled_models_from_db():
            raise HTTPException(400, "Model unavailable for this conversation")
        config["model"] = body.model
    elif not config.get("model") and config.get("subagent_model"):
        config["model"] = config["subagent_model"]
    last_user = next(
        (
            i
            for i in range(len(messages) - 1, -1, -1)
            if messages[i].get("role") == "user"
        ),
        -1,
    )
    if last_user < 0 or body.message_index < last_user:
        raise HTTPException(409, "Only the latest turn can be retried")
    if body.action == "edit" and (
        body.message_index != last_user or not (body.text or "").strip()
    ):
        raise HTTPException(400, "Only the latest user message can be edited")
    from suzent.core.retry import load_retry_checkpoint

    checkpoint = load_retry_checkpoint(body.chat_id)
    if checkpoint is None:
        raise HTTPException(409, "No retry checkpoint available")
    checkpoint_revision = checkpoint.config_snapshot.get("_retry_revision")
    if (
        not isinstance(checkpoint_revision, int)
        or checkpoint_revision != stored.state_revision
    ):
        raise HTTPException(
            409, "The conversation has changed since the retry checkpoint"
        )
    from suzent.core.fork import assistant_message_boundaries

    latest_content = messages[last_user].get("content")
    if (
        not isinstance(latest_content, str)
        or any(
            row.get("role") in {"system_triggered", "trigger"}
            for row in messages[last_user + 1 :]
        )
        or latest_content.strip() != checkpoint.user_message.strip()
        or len(assistant_message_boundaries(messages[last_user + 1 :])) > 1
    ):
        raise HTTPException(409, "The latest turn does not match the retry checkpoint")
    from suzent.routes.chat_routes import chat_send

    config["_retry_expected_revision"] = checkpoint_revision
    response = await chat_send(
        forwarded(
            request,
            {
                "chat_id": body.chat_id,
                "message": f"/retry-edit {body.text.strip()}"
                if body.action == "edit"
                else "/retry",
                "config": config,
                "sent_from": _sent_from(grant, body),
            },
        )
    )
    if response.status_code == 202 and config.get("model"):
        db.merge_chat_config(body.chat_id, {"model": config["model"]})
    return response


async def manage(request: Request) -> JSONResponse:
    body = await parse(request, ManageRequest)
    if body.chat_id == FOCAL_CHAT_ID:
        raise HTTPException(403, "Regent cannot be managed as an ordinary chat")
    grant = authorize(request, body.chat_id, "manage_chats")
    db = get_database()
    if db.get_chat(body.chat_id) is None:
        raise HTTPException(404, "Conversation unavailable")
    if body.action in {"rename", "move"} and not (body.value or "").strip():
        raise HTTPException(400, "A value is required")
    from suzent.core.stream_registry import is_background_streaming

    if body.action in {"move", "delete"} and is_background_streaming(body.chat_id):
        raise HTTPException(409, "Stop the response before moving or deleting")
    if body.action == "move":
        if body.value not in {project["id"] for project in allowed_projects(grant)}:
            raise HTTPException(403, "Project not shared with this device")
        # Shared project moves also move descendants. Never affect unshared chats.
        descendants = db.get_subagent_chat_ids_for_parent_chat(body.chat_id)
        if any(not grant.permissions.permits_chat(child) for child in descendants):
            raise HTTPException(
                403, "Conversation descendants not shared with this device"
            )
        if any(is_background_streaming(child) for child in descendants):
            raise HTTPException(409, "Stop descendant responses before moving")
        from suzent.routes.project_routes import move_chat_to_project

        target = forwarded(request, {"project_id": body.value})
        target.scope["path_params"] = {"chat_id": body.chat_id}
        return await move_chat_to_project(target)
    if body.action in {"resolve", "reopen"}:
        from suzent.core.chat_status import set_resolved

        if not set_resolved(body.chat_id, body.action == "resolve"):
            raise HTTPException(404, "Conversation unavailable")
        return reply({"ok": True})
    if body.action == "delete":
        from suzent.routes.chat_routes import delete_chat

        target = forwarded(request, {})
        target.scope["path_params"] = {"chat_id": body.chat_id}
        target.scope["query_string"] = b""
        return await delete_chat(target)
    updated = db.update_chat(
        body.chat_id,
        **(
            {"title": body.value.strip()}
            if body.action == "rename"
            else {"pinned": body.action == "pin"}
        ),
    )
    return reply({"ok": updated}, 200 if updated else 404)


async def revocable_stream(
    source: AsyncIterator, store: PairingStore, token: str, chat_id: str
) -> AsyncIterator:
    pending: asyncio.Task | None = None
    try:
        while True:
            grant = store.verify(token)
            if grant is None or not grant.permissions.permits_chat(chat_id):
                return
            if pending is None:
                pending = asyncio.create_task(anext(source))
            done, _ = await asyncio.wait({pending}, timeout=0.25)
            if not done:
                continue
            grant = store.verify(token)
            if grant is None or not grant.permissions.permits_chat(chat_id):
                return
            try:
                chunk = pending.result()
            except StopAsyncIteration:
                return
            pending = None
            yield chunk
    finally:
        if pending is not None:
            pending.cancel()
            with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                await pending
        if hasattr(source, "aclose"):
            await source.aclose()


async def observe(request: Request) -> Response:
    body = await parse(request, ObserveRequest)
    authorize(request, body.chat_id)
    from suzent.routes.chat_routes import live_stream

    response = await live_stream(forwarded(request, body.model_dump()))
    authorize(request, body.chat_id)
    if isinstance(response, StreamingResponse) and not is_host(request):
        response.body_iterator = revocable_stream(
            response.body_iterator,
            get_mobile_store(request),
            extract_token(request.scope.get("headers", [])),
            body.chat_id,
        )
    return response


async def list_approvals(request: Request) -> JSONResponse:
    from suzent.mobile.approvals import listing

    return await listing(request)


async def decide_approvals(request: Request) -> JSONResponse:
    from suzent.mobile.approvals import decide

    return await decide(request)


async def surface_answer(request: Request) -> JSONResponse:
    """Answers a question form the agent is blocked on; other surface actions are ordinary sends."""
    body = await parse(request, SurfaceAnswerRequest)
    authorize(request, body.chat_id, "send")
    from suzent.a2ui import pending as pending_questions
    from suzent.core.stream_registry import push_custom_event

    if not pending_questions.resolve(body.chat_id, body.surface_id, body.answer):
        raise HTTPException(404, "No pending question for this surface")
    await push_custom_event(
        body.chat_id, "a2ui.resolved", {"surfaceId": body.surface_id}
    )
    return reply({"ok": True})


async def confirm_pairing(request: Request) -> JSONResponse:
    from suzent.mobile.identity import retire_phone_keys
    from suzent.routes.mobile_routes import identity_store

    token = extract_token(request.scope.get("headers", []))
    retired = get_mobile_store(request).confirm_retiring(token)
    if retired is None:
        raise HTTPException(401, "Mobile credential revoked or invalid")
    if retired:
        retire_phone_keys(identity_store(), retired)
    return reply({"ok": True})


async def forget_pairing(request: Request) -> JSONResponse:
    """Let a phone retire its own grant so re-pairing does not leave orphans."""
    from suzent.core import phone_devices

    grant = authorize(request)
    get_mobile_store(request).revoke(grant.device_id)
    phone_devices.unsubscribe(grant.device_id)
    return reply({"ok": True})
