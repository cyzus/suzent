"""Circles API, served at /plugins/circles/api/<path>.

Each route forwards one call to the enoxian daemon on this computer. Only
the calls the Circles page needs are forwarded: the daemon's API also adds
agents, arms push mode and manages members, and none of that is reachable
through Suzent.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from suzent.logger import get_logger

from . import daemon

logger = get_logger(__name__)

_CIRCLE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
INVITE_TIMEOUT = httpx.Timeout(45.0, connect=3.0)


def _circle(request: Request) -> str | None:
    circle = request.query_params.get("circle", "")
    return circle if _CIRCLE_ID.match(circle) else None


def _bad_circle() -> JSONResponse:
    return JSONResponse({"error": "missing or invalid circle"}, status_code=400)


def _unreachable(exc: Exception) -> JSONResponse:
    logger.warning(f"The enoxian daemon did not answer: {exc}")
    return JSONResponse(
        {"error": "enoxian is not running", "code": "daemon_down"}, status_code=503
    )


async def _forward(
    method: str,
    path: str,
    *,
    params: dict[str, str] | None = None,
    json: dict | None = None,
    timeout: httpx.Timeout = daemon.TIMEOUT,
) -> Response:
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            upstream = await client.request(
                method,
                f"{daemon.api_base()}{path}",
                params=params,
                json=json,
                headers=daemon.headers(),
            )
    except httpx.HTTPError as exc:
        return _unreachable(exc)
    return Response(
        upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json"),
    )


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


async def get_status(request: Request) -> JSONResponse:
    return JSONResponse(await daemon.status())


async def start_daemon(request: Request) -> JSONResponse:
    try:
        await daemon.start()
    except (daemon.DaemonError, OSError) as exc:
        logger.warning(f"Starting the enoxian daemon failed: {exc}")
        return JSONResponse({"error": str(exc)}, status_code=502)
    return JSONResponse(await daemon.status())


async def list_circles(request: Request) -> Response:
    return await _forward("GET", "/circles")


def _circle_get(upstream: str, *, keep: tuple[str, ...] = ()):
    async def endpoint(request: Request) -> Response:
        circle = _circle(request)
        if circle is None:
            return _bad_circle()
        params = {k: v for k in keep if (v := request.query_params.get(k))}
        return await _forward("GET", upstream.format(circle=circle), params=params)

    return endpoint


get_info = _circle_get("/circles/{circle}/api/status")
get_chat = _circle_get("/circles/{circle}/api/chat", keep=("since", "channel", "limit"))
get_who = _circle_get("/circles/{circle}/api/who")
get_members = _circle_get("/circles/{circle}/members")
get_files = _circle_get("/circles/{circle}/api/files")
get_tasks = _circle_get("/circles/{circle}/api/tasks")
get_channels = _circle_get("/circles/{circle}/api/channels")
get_activity = _circle_get("/circles/{circle}/api/chat/activity")
get_agents = _circle_get("/circles/{circle}/api/agent-cards")


async def _self_name(circle: str) -> str | Response:
    """This device's person in the circle, as the daemon names them."""
    try:
        async with httpx.AsyncClient(timeout=daemon.TIMEOUT, trust_env=False) as client:
            info = await client.get(
                f"{daemon.api_base()}/circles/{circle}/api/status",
                headers=daemon.headers(),
            )
    except httpx.HTTPError as exc:
        return _unreachable(exc)
    if info.status_code != 200:
        return Response(
            info.content, status_code=info.status_code, media_type="application/json"
        )
    return str(info.json().get("agent_id") or "")


async def post_chat(request: Request) -> Response:
    """Post as the person on this device: the daemon's own name for them, never one the page sends."""
    circle = _circle(request)
    if circle is None:
        return _bad_circle()
    data = await _body(request)
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        return JSONResponse({"error": "text is required"}, status_code=400)
    name = await _self_name(circle)
    if isinstance(name, Response):
        return name
    body: dict = {"text": text, "agent_id": name}
    if isinstance(reply_to := data.get("reply_to"), str):
        body["reply_to"] = reply_to
    if isinstance(channel := data.get("channel"), str) and channel:
        body["channel"] = channel
    return await _forward("POST", f"/circles/{circle}/api/chat", json=body)


async def post_typing(request: Request) -> Response:
    """Tell the circle this person is typing, or has stopped. Only typing: agent states come from the daemon."""
    circle = _circle(request)
    if circle is None:
        return _bad_circle()
    data = await _body(request)
    name = await _self_name(circle)
    if isinstance(name, Response):
        return name
    return await _forward(
        "POST",
        f"/circles/{circle}/api/chat/activity",
        json={"actor_id": name, "typing": data.get("typing") is True},
    )


async def stream(request: Request) -> Response:
    """The Circle's chat events, passed through as server-sent events."""
    circle = _circle(request)
    if circle is None:
        return _bad_circle()
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(None, connect=3.0), trust_env=False
    )
    try:
        upstream = await client.send(
            client.build_request(
                "GET",
                f"{daemon.api_base()}/circles/{circle}/api/chat/stream",
                headers=daemon.headers(),
            ),
            stream=True,
        )
    except httpx.HTTPError as exc:
        await client.aclose()
        return _unreachable(exc)
    if upstream.status_code != 200:
        content = await upstream.aread()
        await upstream.aclose()
        await client.aclose()
        return Response(
            content, status_code=upstream.status_code, media_type="application/json"
        )

    async def relay() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_raw():
                if await request.is_disconnected():
                    break
                yield chunk
        except httpx.HTTPError as exc:
            logger.debug(f"Circle stream from enoxian ended: {exc}")
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        relay(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def create_circle(request: Request) -> Response:
    data = await _body(request)
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        return JSONResponse({"error": "name is required"}, status_code=400)
    return await _forward("POST", "/api/init", json={"name": name.strip()})


async def join_circle(request: Request) -> Response:
    data = await _body(request)
    target = data.get("target")
    if not isinstance(target, str) or not target.strip():
        return JSONResponse({"error": "invite is required"}, status_code=400)
    return await _forward(
        "POST", "/api/enter", json={"target": target.strip()}, timeout=INVITE_TIMEOUT
    )


async def invite(request: Request) -> Response:
    circle = _circle(request)
    if circle is None:
        return _bad_circle()
    return await _forward(
        "POST", f"/circles/{circle}/api/invite", json={}, timeout=INVITE_TIMEOUT
    )
