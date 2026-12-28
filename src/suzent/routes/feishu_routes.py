"""Feishu / Lark app creation by QR code, for the settings UI."""

from __future__ import annotations

import time
import uuid
from typing import Any

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.channels.feishu_registration import (
    FeishuRegistration,
    FeishuRegistrationClient,
    FeishuRegistrationError,
)
from suzent.logger import get_logger

logger = get_logger(__name__)

# How long a finished scan can still be read after its QR code expired.
SESSION_GRACE_SECONDS = 60

_sessions: dict[str, FeishuRegistration] = {}


def _drop_old_sessions() -> None:
    now = time.time()
    for session_id, registration in list(_sessions.items()):
        if now > registration.expires_at + SESSION_GRACE_SECONDS:
            del _sessions[session_id]


def _payload(session_id: str, registration: FeishuRegistration) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "session_id": session_id,
        "status": registration.status.value,
        "qr_url": registration.qr_url,
        "expires_at": registration.expires_at,
    }
    if credentials := registration.credentials:
        payload |= {
            "app_id": credentials.app_id,
            "app_secret": credentials.app_secret,
            "domain": credentials.domain,
            "authorized_user_id": credentials.open_id,
        }
    return payload


async def start_feishu_login(request: Request) -> JSONResponse:
    """POST /social/feishu/login: get a QR code that creates a Feishu app."""
    _drop_old_sessions()
    try:
        registration = await FeishuRegistrationClient().start()
    except (httpx.HTTPError, FeishuRegistrationError) as exc:
        logger.warning("Failed to start Feishu app creation: {}", exc)
        return JSONResponse({"error": str(exc)}, status_code=502)
    session_id = uuid.uuid4().hex
    _sessions[session_id] = registration
    return JSONResponse(_payload(session_id, registration))


async def poll_feishu_login(request: Request) -> JSONResponse:
    """GET /social/feishu/login/{session_id}: whether the QR code was scanned."""
    _drop_old_sessions()
    session_id = request.path_params["session_id"]
    registration = _sessions.get(session_id)
    if registration is None:
        return JSONResponse({"error": "Unknown or expired session"}, status_code=404)
    try:
        await FeishuRegistrationClient().poll(registration)
    except httpx.HTTPError as exc:
        # The code stays valid, so the next poll can still succeed.
        logger.warning("Failed to poll Feishu app creation: {}", exc)
    except FeishuRegistrationError as exc:
        logger.warning("Feishu app creation failed: {}", exc)
        del _sessions[session_id]
        return JSONResponse({"error": str(exc)}, status_code=502)
    return JSONResponse(_payload(session_id, registration))
