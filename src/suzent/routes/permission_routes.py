"""Permission policy management endpoints."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import hashlib
import json
import threading
from typing import Any

from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.config import CONFIG, PROJECT_DIR, USER_CONFIG_DIR
from suzent.core.agent_serializer import deserialize_state
from suzent.core.chat_status import notify_chat_status_changed
from suzent.database import get_database
from suzent.logger import get_logger
from suzent.permissions.loader import (
    delete_global_permission_rule,
    upsert_permission_rule,
)
from suzent.permissions.actions import build_approval_decision
from suzent.permissions.models import PermissionRule
from suzent.permissions.rules import parse_rules

logger = get_logger(__name__)


def _unanswered_tool_call_ids(agent_state: bytes | None) -> set[str] | None:
    """Return unanswered call IDs, or None when persisted state is unavailable."""
    if not agent_state:
        return None
    state = deserialize_state(agent_state)
    if not state:
        return None

    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        ToolCallPart,
        ToolReturnPart,
    )

    history = state.get("message_history") or []
    answered = {
        part.tool_call_id
        for message in history
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_call_id
    }
    return {
        part.tool_call_id
        for message in history
        if isinstance(message, ModelResponse)
        for part in message.parts
        if (
            isinstance(part, ToolCallPart)
            and part.tool_call_id
            and part.tool_call_id not in answered
        )
    }


_DEFAULT_UNANSWERED_TOOL_CALL_IDS = _unanswered_tool_call_ids
_MAX_UNANSWERED_CACHE_ENTRIES = 64
_CACHE_NONE = object()
_unanswered_ids_cache: OrderedDict[tuple[str, int, bytes], Any] = OrderedDict()
_unanswered_ids_cache_lock = threading.Lock()


def _resolve_unanswered_tool_call_ids(
    chat_id: str, agent_state: bytes | None
) -> set[str] | None:
    """Return unanswered call IDs, caching decodes per unchanged agent_state blob."""
    if not agent_state:
        return None
    if _unanswered_tool_call_ids is not _DEFAULT_UNANSWERED_TOOL_CALL_IDS:
        return _unanswered_tool_call_ids(agent_state)
    key = (
        chat_id,
        len(agent_state),
        hashlib.blake2b(agent_state, digest_size=16).digest(),
    )
    with _unanswered_ids_cache_lock:
        cached = _unanswered_ids_cache.get(key)
        if cached is not None:
            _unanswered_ids_cache.move_to_end(key)
            return None if cached is _CACHE_NONE else set(cached)
    result = _unanswered_tool_call_ids(agent_state)
    entry: Any = _CACHE_NONE if result is None else frozenset(result)
    with _unanswered_ids_cache_lock:
        _unanswered_ids_cache[key] = entry
        _unanswered_ids_cache.move_to_end(key)
        while len(_unanswered_ids_cache) > _MAX_UNANSWERED_CACHE_ENTRIES:
            _unanswered_ids_cache.popitem(last=False)
    return result


def _serialized_rules(raw_rules: Any) -> list[dict[str, Any]]:
    return [
        rule.model_dump(mode="json", by_alias=True) for rule in parse_rules(raw_rules)
    ]


def _session_rules(chat_id: str | None) -> tuple[list[dict[str, Any]], bool]:
    if not chat_id:
        return [], True
    chat = get_database().get_chat(chat_id)
    if chat is None:
        return [], False
    return _serialized_rules((chat.config or {}).get("permission_rules")), True


async def get_permissions(request: Request) -> JSONResponse:
    """Return global and optional per-chat permission rules."""

    chat_id = request.query_params.get("chat_id")
    session_rules, chat_exists = _session_rules(chat_id)
    if not chat_exists:
        return JSONResponse({"error": "Chat not found"}, status_code=404)
    global_rules = _serialized_rules(CONFIG.permission_rules)
    return JSONResponse(
        {
            "globalRules": global_rules,
            "sessionRules": session_rules,
            "effectiveRules": [*global_rules, *session_rules],
            "legacyPolicies": CONFIG.permission_policies,
        }
    )


async def get_chat_permission_explanations(request: Request) -> JSONResponse:
    """Return the finished explanations saved on this chat's pending approvals.

    Read-only, unlike the permission state: a card can ask while its run is
    still saving, when pruning against the saved history would drop it.
    """

    chat_id = str(request.path_params["chat_id"])
    chat = await asyncio.to_thread(get_database().get_chat_row_metadata, chat_id)
    if chat is None:
        return JSONResponse({"error": "Chat not found"}, status_code=404)
    pending = (chat.config or {}).get("_pending_approvals") or []
    explanations: dict[str, str] = {}
    for item in pending if isinstance(pending, list) else []:
        decision = item.get("decision") if isinstance(item, dict) else None
        if (
            isinstance(decision, dict)
            and (decision.get("metadata") or {}).get("explained") is True
            and isinstance(decision.get("reason"), str)
            and item.get("toolCallId")
        ):
            explanations[str(item["toolCallId"])] = decision["reason"]
    return JSONResponse({"chatId": chat_id, "explanations": explanations})


async def get_chat_permission_state(request: Request) -> JSONResponse:
    """Return the mode and exact pending approval contracts for one chat."""

    chat_id = str(request.path_params["chat_id"])
    chat = await asyncio.to_thread(get_database().get_chat, chat_id)
    if chat is None:
        return JSONResponse({"error": "Chat not found"}, status_code=404)
    config = dict(chat.config or {})
    stored_pending = config.get("_pending_approvals") or []
    agent_state = getattr(chat, "agent_state", None)
    unanswered_ids = (
        await asyncio.to_thread(_resolve_unanswered_tool_call_ids, chat_id, agent_state)
        if stored_pending
        else None
    )
    if unanswered_ids is not None and any(
        not isinstance(item, dict)
        or str(item.get("toolCallId") or item.get("approvalId") or "")
        not in unanswered_ids
        for item in stored_pending
    ):
        # Prune answered approvals under the per-chat approval lock so this
        # read-modify-write cannot race a concurrent stream writer (which
        # appends a newly-suspended approval via the same lock) and drop it.
        from suzent.streaming import _get_approval_lock

        def _prune() -> list[dict[str, Any]]:
            db = get_database()
            current_chat = db.get_chat(chat_id)
            current = (
                (current_chat.config or {}).get("_pending_approvals") or []
                if current_chat is not None
                else []
            )
            if (
                current_chat is not None
                and getattr(current_chat, "agent_state", None) != agent_state
            ):
                return current
            filtered = [
                item
                for item in current
                if isinstance(item, dict)
                and str(item.get("toolCallId") or item.get("approvalId") or "")
                in unanswered_ids
            ]
            if filtered != current:
                db.merge_chat_config(chat_id, {"_pending_approvals": filtered})
            return filtered

        async with _get_approval_lock(chat_id):
            refreshed = await asyncio.to_thread(_prune)
            if refreshed != stored_pending:
                notify_chat_status_changed(chat_id)
            stored_pending = refreshed

    pending: list[dict[str, Any]] = []
    for item in stored_pending:
        if not isinstance(item, dict):
            continue
        decision = item.get("decision")
        if not isinstance(decision, dict) or not decision.get("actions"):
            generated = build_approval_decision(
                str(item.get("toolName") or "unknown"),
                item.get("args") if isinstance(item.get("args"), dict) else {},
                reason="This restored tool call requires approval",
                reason_code="restored_legacy_approval",
            ).model_dump(mode="json", by_alias=True)
            generated["actions"] = [
                action
                for action in generated["actions"]
                if action.get("scope") == "once"
            ]
            decision = generated
        pending.append({**item, "decision": decision})

    from suzent.permissions.loader import normalize_default_permission_mode

    mode = (
        normalize_default_permission_mode(
            str(config.get("permission_mode") or "default")
        )
        or "default"
    )
    raw_pre_plan_mode = config.get("pre_plan_permission_mode")
    pre_plan_mode = (
        normalize_default_permission_mode(str(raw_pre_plan_mode))
        if raw_pre_plan_mode
        else None
    )
    return JSONResponse(
        {
            "chatId": chat_id,
            "mode": mode,
            "prePlanMode": pre_plan_mode,
            "pendingApprovals": pending,
        }
    )


async def create_permission_rule(request: Request) -> JSONResponse:
    """Create a normalized global or per-chat permission rule."""

    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    destination = str(data.get("destination") or "").strip().lower()
    if destination not in {"global", "session"}:
        return JSONResponse(
            {"error": "destination must be global or session"},
            status_code=400,
        )
    raw_rule = data.get("rule")
    if not isinstance(raw_rule, dict):
        raw_rule = {
            key: value
            for key, value in data.items()
            if key not in {"destination", "chat_id", "chatId"}
        }
    try:
        rule = PermissionRule.model_validate(
            {
                **raw_rule,
                "source": destination,
            }
        )
    except ValidationError as exc:
        return JSONResponse(
            {"error": "Invalid permission rule", "details": exc.errors()},
            status_code=422,
        )

    chat_id: str | None = None
    db = None
    if destination == "session":
        chat_id = str(data.get("chat_id") or data.get("chatId") or "").strip()
        if not chat_id:
            return JSONResponse(
                {"error": "chat_id is required for session rules"},
                status_code=400,
            )
        db = get_database()
        if db.get_chat(chat_id) is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)

    upsert_permission_rule(
        rule,
        destination=destination,
        project_dir=PROJECT_DIR,
        logger=logger,
        config=CONFIG,
        database=db,
        chat_id=chat_id,
        user_config_dir=USER_CONFIG_DIR,
    )

    return JSONResponse(
        {"rule": rule.model_dump(mode="json", by_alias=True)},
        status_code=201,
    )


async def delete_permission_rule(request: Request) -> JSONResponse:
    """Delete a normalized permission rule from its declared scope."""

    rule_id = str(request.path_params["rule_id"])
    destination = str(request.query_params.get("destination") or "").lower()
    chat_id = request.query_params.get("chat_id")
    if destination not in {"global", "session"}:
        return JSONResponse(
            {"error": "destination must be global or session"},
            status_code=400,
        )

    deleted = False
    if destination == "global":
        deleted = delete_global_permission_rule(
            PROJECT_DIR,
            logger,
            rule_id,
            user_config_dir=USER_CONFIG_DIR,
        )
        if deleted:
            CONFIG.permission_rules = [
                rule
                for rule in CONFIG.permission_rules
                if not isinstance(rule, dict) or rule.get("id") != rule_id
            ]
    else:
        if not chat_id:
            return JSONResponse(
                {"error": "chat_id is required for session rules"},
                status_code=400,
            )
        db = get_database()
        chat = db.get_chat(chat_id)
        if chat is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)
        rules = list((chat.config or {}).get("permission_rules") or [])
        filtered = [
            rule
            for rule in rules
            if not isinstance(rule, dict) or rule.get("id") != rule_id
        ]
        deleted = len(filtered) != len(rules)
        if deleted:
            db.merge_chat_config(chat_id, {"permission_rules": filtered})

    if not deleted:
        return JSONResponse({"error": "Permission rule not found"}, status_code=404)
    return JSONResponse({"deleted": True, "id": rule_id})


def _select_once_action_id(decision: Any, *, approved: bool) -> str | None:
    """Pick the server-offered once-scoped allow/deny action without rule mutations."""
    if not isinstance(decision, dict):
        return None
    target_behavior = "allow" if approved else "deny"
    for action in decision.get("actions") or []:
        if (
            isinstance(action, dict)
            and action.get("id")
            and action.get("behavior") == target_behavior
            and action.get("scope", "once") == "once"
            and not action.get("permissionUpdates")
        ):
            return str(action["id"])
    return None


def _forward_json_request(request: Request, payload: dict[str, Any]) -> Request:
    body = json.dumps(payload).encode("utf-8")
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    headers = [
        (key, value)
        for key, value in request.scope.get("headers", ())
        if key.lower() not in {b"content-length", b"content-type"}
    ]
    headers.extend(
        [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
    )
    scope = dict(request.scope)
    scope["method"] = "POST"
    scope["headers"] = headers
    return Request(scope, receive)


async def resolve_chat_approvals(request: Request) -> JSONResponse:
    """Idempotently resolve a suspended chat's pending tool approvals (once-scoped).

    Designed for out-of-window triggers such as native desktop notification
    action buttons: validates the requested approvals against the authoritative
    pending set before resuming, never mutates persistent permission rules, and
    returns a 200 no-op status if the approval was already handled elsewhere.
    """
    from suzent.core.stream_registry import is_background_streaming
    from suzent.routes.chat_routes import chat_send

    chat_id = str(request.path_params["chat_id"])
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    if not isinstance(data, dict) or not isinstance(data.get("approved"), bool):
        return JSONResponse(
            {"error": "approved (boolean) is required"}, status_code=400
        )
    approved = data["approved"]

    raw_approvals = data.get("approvals")
    if not isinstance(raw_approvals, list) or len(raw_approvals) == 0:
        return JSONResponse(
            {"error": "approvals must be a non-empty list"}, status_code=400
        )

    requested: list[tuple[str, str]] = []
    for entry in raw_approvals:
        if not isinstance(entry, dict):
            return JSONResponse({"error": "Invalid approval entry"}, status_code=400)
        aid = str(entry.get("approval_id") or entry.get("approvalId") or "").strip()
        tcid = str(entry.get("tool_call_id") or entry.get("toolCallId") or "").strip()
        if not aid and not tcid:
            return JSONResponse(
                {"error": "Each approval needs approval_id or tool_call_id"},
                status_code=400,
            )
        requested.append((aid, tcid))

    if is_background_streaming(chat_id):
        return JSONResponse({"status": "already_resolved", "reason": "chat_running"})

    state_scope = dict(request.scope)
    state_scope["path_params"] = {"chat_id": chat_id}
    state_response = await get_chat_permission_state(
        Request(state_scope, request.receive)
    )
    if state_response.status_code == 404:
        return JSONResponse({"status": "already_resolved", "reason": "chat_not_found"})
    if state_response.status_code != 200:
        return state_response

    pending = json.loads(state_response.body).get("pendingApprovals") or []
    if not pending:
        return JSONResponse(
            {"status": "already_resolved", "reason": "no_pending_approvals"}
        )

    matched_indices: set[int] = set()
    matched_items: list[dict[str, Any]] = []
    for req_aid, req_tcid in requested:
        found_idx: int | None = None
        for idx, item in enumerate(pending):
            if idx in matched_indices:
                continue
            item_aid = str(item.get("approvalId") or "")
            item_tcid = str(item.get("toolCallId") or "")
            aid_ok = not req_aid or req_aid == item_aid
            tcid_ok = not req_tcid or req_tcid == item_tcid
            if aid_ok and tcid_ok and (req_aid == item_aid or req_tcid == item_tcid):
                found_idx = idx
                break
        if found_idx is not None:
            matched_indices.add(found_idx)
            matched_items.append(pending[found_idx])

    if not matched_items:
        return JSONResponse({"status": "already_resolved", "reason": "already_handled"})
    if len(matched_items) != len(pending) or len(matched_items) != len(requested):
        return JSONResponse({"status": "stale", "reason": "approvals_changed"})

    resume_approvals: list[dict[str, Any]] = []
    for item in matched_items:
        approval_id = str(item.get("approvalId") or "")
        tool_call_id = str(item.get("toolCallId") or approval_id)
        decision = item.get("decision")
        action_id = _select_once_action_id(decision, approved=approved)
        if isinstance(decision, dict) and decision.get("actions") and not action_id:
            return JSONResponse({"status": "stale", "reason": "action_unavailable"})
        resume_approvals.append(
            {
                "request_id": approval_id,
                "tool_call_id": tool_call_id,
                "approved": approved,
                "remember": "",
                "tool_name": str(item.get("toolName") or ""),
                **({"action_id": action_id} if action_id else {}),
            }
        )

    chat = await asyncio.to_thread(get_database().get_chat, chat_id)
    if chat is None:
        return JSONResponse({"status": "already_resolved", "reason": "chat_not_found"})

    chat_config = {
        key: value
        for key, value in (chat.config or {}).items()
        if not key.startswith("_")
    }
    raw_policy = chat_config.get("tool_approval_policy")
    if isinstance(raw_policy, dict):
        filtered_policy = {
            tool: policy
            for tool, policy in raw_policy.items()
            if policy != "always_deny"
        }
        if filtered_policy:
            chat_config["tool_approval_policy"] = filtered_policy
        else:
            chat_config.pop("tool_approval_policy", None)

    send_response = await chat_send(
        _forward_json_request(
            request,
            {
                "chat_id": chat_id,
                "message": "",
                "config": chat_config,
                "resume_approvals": resume_approvals,
            },
        )
    )
    if send_response.status_code == 409:
        return JSONResponse({"status": "already_resolved", "reason": "chat_running"})
    if send_response.status_code >= 400:
        return send_response
    return JSONResponse(
        {"status": "resolved", "approved": approved, "chatId": chat_id},
        status_code=202,
    )
