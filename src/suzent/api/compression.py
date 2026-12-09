"""Selective gzip compression for single-shot text/JSON HTTP responses.

Streaming responses (SSE), Range requests, and already-compressed binary media
pass through untouched without buffering.
"""

from __future__ import annotations

import asyncio
import gzip

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

COMPRESSIBLE_PREFIXES = (
    "application/json",
    "text/plain",
    "text/html",
    "text/css",
    "application/javascript",
    "text/javascript",
    "image/svg+xml",
)
# Offload larger bodies to a worker thread so gzip never stalls the event loop.
ASYNC_COMPRESS_THRESHOLD = 32 * 1024


_LOOPBACK_HOSTS = frozenset(("127.0.0.1", "::1", "::ffff:127.0.0.1"))


def _is_direct_loopback(scope: Scope, headers: Headers) -> bool:
    """True when the request comes straight from loopback with no proxy forwarding."""
    if "x-forwarded-for" in headers or "forwarded" in headers:
        return False
    client = scope.get("client")
    if not client:
        return False
    return client[0] in _LOOPBACK_HOSTS


class SelectiveGZipMiddleware:
    """Compress eligible single-body HTTP responses when the caller accepts gzip."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        minimum_size: int = 512,
        compresslevel: int = 5,
        skip_loopback: bool = True,
    ) -> None:
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel
        self.skip_loopback = skip_loopback

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_headers = Headers(scope=scope)
        accept_encoding = request_headers.get("accept-encoding", "").lower()
        if (
            "gzip" not in accept_encoding
            or "range" in request_headers
            or (self.skip_loopback and _is_direct_loopback(scope, request_headers))
        ):
            await self.app(scope, receive, send)
            return

        initial_message: Message | None = None
        started = False
        eligible = False

        async def send_wrapper(message: Message) -> None:
            nonlocal initial_message, started, eligible
            msg_type = message["type"]
            if msg_type == "http.response.start":
                initial_message = message
                status = int(message.get("status", 200))
                headers = Headers(raw=message.get("headers") or [])
                content_type = headers.get("content-type", "").lower()
                eligible = (
                    status not in (204, 304)
                    and "content-encoding" not in headers
                    and content_type.startswith(COMPRESSIBLE_PREFIXES)
                )
                if not eligible:
                    started = True
                    await send(message)
                return

            if msg_type == "http.response.body":
                if not started:
                    started = True
                    assert initial_message is not None
                    body = bytes(message.get("body") or b"")
                    more_body = bool(message.get("more_body", False))
                    if eligible and not more_body and len(body) >= self.minimum_size:
                        if len(body) >= ASYNC_COMPRESS_THRESHOLD:
                            compressed = await asyncio.to_thread(
                                gzip.compress, body, self.compresslevel
                            )
                        else:
                            compressed = gzip.compress(body, self.compresslevel)
                        if len(compressed) < len(body):
                            headers = MutableHeaders(
                                raw=list(initial_message.get("headers") or [])
                            )
                            headers.add_vary_header("Accept-Encoding")
                            headers["Content-Encoding"] = "gzip"
                            headers["Content-Length"] = str(len(compressed))
                            initial_message = {
                                **initial_message,
                                "headers": headers.raw,
                            }
                            message = {**message, "body": compressed}
                    await send(initial_message)
                await send(message)
                return

            if not started and initial_message is not None:
                started = True
                await send(initial_message)
            await send(message)

        await self.app(scope, receive, send_wrapper)
