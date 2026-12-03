"""GitHub sign-in (device flow), used to create and sync the vault's GitHub repository."""

from __future__ import annotations

import secrets
import time

from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.sync.github_api import (
    GitHubApiError,
    clear_github_token,
    get_authenticated_user,
    github_token_expired_without_refresh,
    resolve_github_token,
    store_github_token,
)
from suzent.sync.github_device_flow import (
    DeviceFlowDenied,
    DeviceFlowExpired,
    DeviceFlowState,
    poll,
    start,
)

_SESSION_TTL = 900

_device_sessions: dict[str, DeviceFlowState] = {}


def _prune_sessions() -> None:
    now = time.monotonic()
    stale = [
        k for k, s in _device_sessions.items() if now - s.started_at > _SESSION_TTL
    ]
    for k in stale:
        del _device_sessions[k]


async def start_github_auth(request: Request) -> JSONResponse:
    _prune_sessions()
    try:
        state = start()
    except Exception as exc:
        return _error_response(str(exc), 502)
    session_id = secrets.token_urlsafe(16)
    _device_sessions[session_id] = state
    return JSONResponse(
        {
            "session_id": session_id,
            "user_code": state.user_code,
            "verification_uri": state.verification_uri,
            "expires_in": state.expires_in,
            "interval": state.interval,
        }
    )


async def poll_github_auth(request: Request) -> JSONResponse:
    payload = await _json_payload(request)
    session_id = payload.get("session_id", "")
    state = _device_sessions.get(session_id)
    if state is None:
        return _error_response("Unknown or expired auth session", 404)
    try:
        token = poll(state)
    except DeviceFlowExpired:
        _device_sessions.pop(session_id, None)
        return JSONResponse({"status": "expired"})
    except DeviceFlowDenied:
        _device_sessions.pop(session_id, None)
        return JSONResponse({"status": "denied"})
    except Exception as exc:
        return _error_response(str(exc), 502)

    if token:
        store_github_token(
            token.access_token,
            expires_in=token.expires_in,
            refresh_token=token.refresh_token,
            refresh_token_expires_in=token.refresh_token_expires_in,
            token_type=token.token_type,
            scope=token.scope,
        )
        _device_sessions.pop(session_id, None)
        username = None
        try:
            username = get_authenticated_user(token.access_token)
        except Exception:
            pass
        return JSONResponse(
            {"status": "complete", "username": username, "interval": state.interval}
        )
    return JSONResponse({"status": "pending", "interval": state.interval})


async def get_github_auth_status(request: Request) -> JSONResponse:
    token = resolve_github_token()
    if not token:
        if github_token_expired_without_refresh():
            return JSONResponse(
                {"authenticated": False, "username": None, "token_expired": True}
            )
        return JSONResponse({"authenticated": False, "username": None})
    try:
        username = get_authenticated_user(token)
        return JSONResponse({"authenticated": True, "username": username})
    except GitHubApiError as exc:
        # Only treat 401 as an actual expiry; other API errors leave auth state unknown
        if "401" in str(exc):
            return JSONResponse(
                {"authenticated": False, "username": None, "token_expired": True}
            )
        return JSONResponse({"authenticated": True, "username": None})
    except Exception:
        # Network/timeout — token likely still valid, don't force re-login
        return JSONResponse({"authenticated": True, "username": None})


async def logout_github_auth(request: Request) -> JSONResponse:
    clear_github_token()
    return JSONResponse({"success": True})


async def _json_payload(request: Request) -> dict:
    try:
        payload = await request.json()
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _error_response(message: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code)
