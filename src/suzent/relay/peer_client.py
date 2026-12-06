"""Reaching another of the user's computers through the relay.

Each computer opens a ``peers`` channel on the relay, served only through the
end-to-end tunnel (``E2EEndpoint``), and publishes how to reach it (relay URL,
channel token, static key) to its other computers. This module is the calling
side: an httpx transport that sends each request through a fresh tunnel to
that channel, playing the part a phone plays. The relay only forwards
encrypted frames; the called computer's auth boundary still checks the access
token inside.

``PeerTransport`` tries the computer's direct address first and falls back to
the relay when that cannot connect, so the same peer record works at home and
away.
"""

from __future__ import annotations

import asyncio
import base64
import json
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, ConnectionClosedOK, InvalidHandshake

from suzent.logger import get_logger
from suzent.relay.agent import (
    HBODY,
    HCHUNK,
    MAX_CHUNK,
    decode_binary,
    encode_binary,
    normalize_relay_url,
)
from suzent.relay.e2e import (
    E2E_PATH,
    FRAME_BINARY,
    FRAME_TEXT,
    E2EError,
    Session,
    finish,
    initiate,
)

logger = get_logger(__name__)

CONNECT_TIMEOUT_S = 10.0
DIRECT_CONNECT_TIMEOUT_S = 3.0


@dataclass(frozen=True)
class RelayContact:
    """How to reach a computer's ``peers`` channel."""

    url: str
    channel: str
    key: bytes
    # Highest suzent-e2e version the computer answers; older ones leave it out.
    e2e: int = 1

    @classmethod
    def parse(cls, data: dict[str, Any]) -> RelayContact:
        key = base64.urlsafe_b64decode(str(data["key"]) + "==")
        try:
            e2e = int(data.get("e2e", 1))
        except (TypeError, ValueError):
            e2e = 1
        url = normalize_relay_url(str(data["url"]))
        return cls(url, str(data["channel"]), key, e2e)

    def describe(self) -> dict[str, Any]:
        return {
            "version": 1,
            "url": self.url,
            "channel": self.channel,
            "key": base64.urlsafe_b64encode(self.key).rstrip(b"=").decode(),
            "e2e": self.e2e,
        }

    @property
    def socket_url(self) -> str:
        return "ws" + self.url.removeprefix("http") + f"/c/{self.channel}{E2E_PATH}"


class _Tunnel:
    """One end-to-end session carrying one HTTP exchange."""

    def __init__(self, ws: ClientConnection, session: Session) -> None:
        self.ws = ws
        self.session = session

    async def send_text(self, frame: dict[str, Any]) -> None:
        plain = bytes((FRAME_TEXT,)) + json.dumps(frame).encode()
        await self.ws.send(self.session.encrypt(plain))

    async def send_binary(self, data: bytes) -> None:
        await self.ws.send(self.session.encrypt(bytes((FRAME_BINARY,)) + data))

    async def frames(
        self, read_timeout: float | None
    ) -> AsyncIterator[dict[str, Any] | bytes]:
        while True:
            try:
                message = await asyncio.wait_for(self.ws.recv(), read_timeout)
            except ConnectionClosedOK:
                return
            except TimeoutError as exc:
                raise httpx.ReadTimeout("The other computer stopped answering") from exc
            if not isinstance(message, bytes):
                raise E2EError("Plaintext message on an encrypted channel")
            plain = self.session.decrypt(message)
            if not plain:
                raise E2EError("Empty frame")
            if plain[0] == FRAME_TEXT:
                frame = json.loads(plain[1:])
                if isinstance(frame, dict):
                    yield frame
            elif plain[0] == FRAME_BINARY:
                yield plain[1:]


class _RelayStream(httpx.AsyncByteStream):
    def __init__(
        self, ws: ClientConnection, frames: AsyncIterator, frame_id: str
    ) -> None:
        self._ws = ws
        self._frames = frames
        self._id = frame_id

    async def __aiter__(self) -> AsyncIterator[bytes]:
        try:
            async for frame in self._frames:
                if isinstance(frame, bytes):
                    decoded = decode_binary(frame)
                    if decoded and decoded[0] == HCHUNK and decoded[1] == self._id:
                        yield decoded[2]
                elif frame.get("id") == self._id and frame.get("t") == "hend":
                    return
                elif frame.get("id") == self._id and frame.get("t") == "herr":
                    raise httpx.RemoteProtocolError(str(frame.get("message")))
        except (ConnectionClosed, E2EError) as exc:
            raise httpx.RemoteProtocolError(f"The relay tunnel closed: {exc}") from exc

    async def aclose(self) -> None:
        await self._ws.close()


class RelayTransport(httpx.AsyncBaseTransport):
    """Sends each request through a new encrypted tunnel to one computer."""

    def __init__(self, contact: RelayContact) -> None:
        self.contact = contact

    async def _open(self) -> tuple[ClientConnection, _Tunnel]:
        try:
            ws = await asyncio.wait_for(
                connect(self.contact.socket_url, max_size=None), CONNECT_TIMEOUT_S
            )
        except (OSError, TimeoutError, ConnectionClosed, InvalidHandshake) as exc:
            raise httpx.ConnectError(f"Could not reach the relay: {exc}") from exc
        try:
            initiator, first = initiate(hybrid=self.contact.e2e >= 2)
            await ws.send(first)
            reply = await asyncio.wait_for(ws.recv(), CONNECT_TIMEOUT_S)
            if not isinstance(reply, bytes):
                raise E2EError("Malformed handshake reply")
            session = finish(initiator, self.contact.key, self.contact.channel, reply)
        except (E2EError, TimeoutError, ConnectionClosed) as exc:
            await ws.close()
            raise httpx.ConnectError(f"The other computer did not answer: {exc}")
        return ws, _Tunnel(ws, session)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        ws, tunnel = await self._open()
        frame_id = secrets.token_hex(8)
        path = request.url.raw_path.decode("ascii")
        headers: dict[str, str] = {}
        for name, value in request.headers.multi_items():
            if name.lower() not in ("host", "content-length", "transfer-encoding"):
                headers[name] = value
        try:
            await tunnel.send_text(
                {
                    "t": "hreq",
                    "id": frame_id,
                    "method": request.method,
                    "path": path,
                    "headers": headers,
                    "stream": True,
                }
            )
            async for chunk in request.stream:
                for start in range(0, len(chunk), MAX_CHUNK):
                    piece = chunk[start : start + MAX_CHUNK]
                    await tunnel.send_binary(encode_binary(HBODY, frame_id, piece))
            await tunnel.send_text({"t": "hreqend", "id": frame_id})
            frames = tunnel.frames(request.extensions.get("timeout", {}).get("read"))
            async for frame in frames:
                if isinstance(frame, bytes) or frame.get("id") != frame_id:
                    continue
                match frame.get("t"):
                    case "hres":
                        return httpx.Response(
                            int(frame.get("status", 502)),
                            headers=_header_items(frame.get("headers") or {}),
                            stream=_RelayStream(ws, frames, frame_id),
                            request=request,
                        )
                    case "herr":
                        raise httpx.RemoteProtocolError(str(frame.get("message")))
            raise httpx.RemoteProtocolError("The tunnel closed before an answer")
        except (ConnectionClosed, E2EError) as exc:
            await ws.close()
            raise httpx.ReadError(f"The relay tunnel closed: {exc}") from exc
        except BaseException:
            await ws.close()
            raise


def _header_items(headers: dict[str, Any]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for name, value in headers.items():
        for item in value if isinstance(value, list) else [value]:
            items.append((str(name), str(item)))
    return items


class PeerTransport(httpx.AsyncBaseTransport):
    """The direct address when it connects, otherwise the relay."""

    def __init__(self, relay: RelayContact | None) -> None:
        self._direct = httpx.AsyncHTTPTransport(trust_env=False)
        self._relay = RelayTransport(relay) if relay else None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "peer.invalid":
            try:
                return await self._direct.handle_async_request(request)
            except httpx.ConnectError:
                if self._relay is None:
                    raise
            except httpx.ConnectTimeout:
                if self._relay is None:
                    raise
        if self._relay is None:
            raise httpx.ConnectError("No address for this computer")
        logger.debug("Reaching {} through the relay", request.url.path)
        return await self._relay.handle_async_request(request)

    async def aclose(self) -> None:
        await self._direct.aclose()


def peer_client(peer: dict[str, Any], **kwargs: Any) -> httpx.AsyncClient:
    """An httpx client for a peer record: direct first, then its relay contact."""
    contact = None
    if relay := peer.get("relay"):
        try:
            contact = RelayContact.parse(relay)
        except (KeyError, ValueError):
            logger.warning("Ignoring a malformed relay contact")
    timeout = kwargs.pop("timeout", None)
    if contact is not None:
        base = timeout if isinstance(timeout, httpx.Timeout) else httpx.Timeout(timeout)
        timeout = httpx.Timeout(
            connect=DIRECT_CONNECT_TIMEOUT_S,
            read=base.read,
            write=base.write,
            pool=base.pool,
        )
    return httpx.AsyncClient(
        transport=PeerTransport(contact), timeout=timeout, **kwargs
    )


def peer_base(peer: dict[str, Any]) -> str:
    """Where requests to a peer go; a placeholder when only the relay knows it."""
    return peer.get("base_url") or "http://peer.invalid"
