"""Calling another computer through its encrypted relay channel."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from suzent.relay.agent import PathGate
from suzent.relay.e2e import E2EEndpoint, RelayIdentity
from suzent.relay.peer_client import RelayContact, peer_base, peer_client
from suzent.relay.service import PEER_PATHS

CHANNEL = "peer-channel-aaaaaaaaaaaaaaaa"


async def echo(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "body": (await request.json()) if request.method == "POST" else None,
            "auth": request.headers.get("authorization"),
            "client": request.client.host if request.client else None,
        }
    )


async def stream(request: Request) -> StreamingResponse:
    async def lines():
        for n in range(3):
            yield f"data: {n}\n\n"
            await asyncio.sleep(0)

    return StreamingResponse(lines(), media_type="text/event-stream")


async def slow(request: Request) -> JSONResponse:
    await asyncio.sleep(5)
    return JSONResponse({})


computer = Starlette(
    routes=[
        Route("/channels/suzent/slow", slow),
        Route("/channels/suzent/whoami", echo, methods=["GET", "POST"]),
        Route("/channels/suzent/inbound", stream, methods=["POST"]),
        Route("/config", echo),
    ]
)


class ChannelRelay:
    """Forwards client sockets at /c/<channel>/... to one ASGI endpoint."""

    def __init__(self, endpoint: E2EEndpoint) -> None:
        self.endpoint = endpoint

    async def __aenter__(self) -> ChannelRelay:
        self.server = await serve(self.handler, "127.0.0.1", 0, max_size=None)
        self.url = f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *exc: object) -> None:
        self.server.close()
        await self.server.wait_closed()

    async def handler(self, ws: ServerConnection) -> None:
        prefix = f"/c/{CHANNEL}"
        path = ws.request.path
        if not path.startswith(prefix):
            await ws.close(1008)
            return
        inbox: asyncio.Queue[dict] = asyncio.Queue()
        inbox.put_nowait({"type": "websocket.connect"})

        async def pump() -> None:
            try:
                async for message in ws:
                    inbox.put_nowait({"type": "websocket.receive", "bytes": message})
            except ConnectionClosed:
                pass
            inbox.put_nowait({"type": "websocket.disconnect", "code": 1000})

        async def send(message: dict) -> None:
            if message["type"] == "websocket.send":
                await ws.send(message["bytes"])
            elif message["type"] == "websocket.close":
                await ws.close()

        task = asyncio.create_task(pump())
        scope = {"type": "websocket", "path": path.removeprefix(prefix)}
        await self.endpoint(scope, inbox.get, send)
        task.cancel()


@pytest.fixture
def identity(tmp_path: Path) -> RelayIdentity:
    return RelayIdentity(tmp_path / "relay_identity.pem")


def _endpoint(identity: RelayIdentity) -> E2EEndpoint:
    return E2EEndpoint(PathGate(computer, http_prefixes=PEER_PATHS), identity, CHANNEL)


async def test_a_request_crosses_the_tunnel(identity: RelayIdentity) -> None:
    async with ChannelRelay(_endpoint(identity)) as relay:
        contact = RelayContact(relay.url, CHANNEL, identity.public)
        peer = {"relay": contact.describe(), "base_url": "", "token": "t"}
        async with peer_client(peer, timeout=10) as client:
            response = await client.post(
                f"{peer_base(peer)}/channels/suzent/whoami",
                json={"hello": "there"},
                headers={"Authorization": "Bearer t"},
            )
            assert response.status_code == 200
            assert response.json() == {
                "body": {"hello": "there"},
                "auth": "Bearer t",
                "client": "suzent-relay",
            }

            async with client.stream(
                "POST", f"{peer_base(peer)}/channels/suzent/inbound", json={}
            ) as streamed:
                lines = [line async for line in streamed.aiter_lines() if line]
            assert lines == ["data: 0", "data: 1", "data: 2"]

            # The whole app is open on this channel; its token is checked inside.
            assert (await client.get(f"{peer_base(peer)}/config")).status_code == 200


async def test_a_hybrid_contact_crosses_the_tunnel(identity: RelayIdentity) -> None:
    async with ChannelRelay(_endpoint(identity)) as relay:
        contact = RelayContact(relay.url, CHANNEL, identity.public, e2e=2)
        assert contact.describe()["e2e"] == 2
        peer = {"relay": contact.describe(), "base_url": "", "token": "t"}
        async with peer_client(peer, timeout=10) as client:
            response = await client.post(
                f"{peer_base(peer)}/channels/suzent/whoami",
                json={"hello": "pq"},
                headers={"Authorization": "Bearer t"},
            )
            assert response.status_code == 200
            assert response.json()["body"] == {"hello": "pq"}


async def test_an_impostor_without_the_key_is_refused(
    identity: RelayIdentity, tmp_path: Path
) -> None:
    other = RelayIdentity(tmp_path / "other.pem")
    async with ChannelRelay(_endpoint(other)) as relay:
        contact = RelayContact(relay.url, CHANNEL, identity.public)
        async with peer_client({"relay": contact.describe()}, timeout=10) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get("http://peer.invalid/channels/suzent/whoami")


async def test_the_direct_address_falls_back_to_the_relay(
    identity: RelayIdentity,
) -> None:
    async with ChannelRelay(_endpoint(identity)) as relay:
        contact = RelayContact(relay.url, CHANNEL, identity.public)
        # Nothing listens on port 9 here, so the direct attempt fails to connect.
        peer = {"relay": contact.describe(), "base_url": "http://127.0.0.1:9"}
        async with peer_client(peer, timeout=10) as client:
            response = await client.get(f"{peer_base(peer)}/channels/suzent/whoami")
        assert response.status_code == 200


async def test_a_refused_upgrade_counts_as_unreachable(identity: RelayIdentity) -> None:
    async def refuse(connection: ServerConnection, request: object) -> object:
        return connection.respond(503, "relay down")

    async with serve(lambda ws: None, "127.0.0.1", 0, process_request=refuse) as server:
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        contact = RelayContact(url, CHANNEL, identity.public)
        async with peer_client({"relay": contact.describe()}, timeout=10) as client:
            with pytest.raises(httpx.ConnectError):
                await client.get("http://peer.invalid/channels/suzent/whoami")


async def test_a_silent_computer_times_out(identity: RelayIdentity) -> None:
    async with ChannelRelay(_endpoint(identity)) as relay:
        contact = RelayContact(relay.url, CHANNEL, identity.public)
        timeout = httpx.Timeout(10.0, read=0.2)
        async with peer_client(
            {"relay": contact.describe()}, timeout=timeout
        ) as client:
            with pytest.raises(httpx.ReadTimeout):
                await client.get("http://peer.invalid/channels/suzent/slow")
