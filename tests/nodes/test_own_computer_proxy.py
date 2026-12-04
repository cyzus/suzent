from __future__ import annotations

import httpx
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.nodes.peer_store import PeerGrantStore
from suzent.routes import node_routes
from suzent.routes.node_routes import proxy_own_computer

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


def _app(store: PeerGrantStore) -> TestClient:
    app = Starlette(
        routes=[
            Route(
                "/computers/{peer_id}/{path:path}", proxy_own_computer, methods=METHODS
            )
        ]
    )
    app.state.peer_store = store
    return TestClient(app)


def _mock_peer(monkeypatch, handler) -> None:
    monkeypatch.setattr(
        node_routes,
        "peer_client",
        lambda peer, **kwargs: httpx.AsyncClient(
            transport=httpx.MockTransport(handler), **kwargs
        ),
    )


def test_forwards_to_own_computer_with_its_token(tmp_path, monkeypatch):
    store = PeerGrantStore(path=tmp_path / "peers.json")
    peer_id = store.add(
        "Desk", "http://desk.example", "desk-token", node_identity="identity:abc"
    )
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"ok": True}, headers={"x-upstream": "1"})

    _mock_peer(monkeypatch, handler)
    response = _app(store).post(
        f"/computers/{peer_id}/chats?limit=5&token=local-secret",
        json={"title": "hi"},
        headers={"Authorization": "Bearer local-secret", "Cookie": "a=b"},
    )

    assert response.status_code == 201
    assert response.json() == {"ok": True}
    assert response.headers["x-upstream"] == "1"
    (request,) = seen
    assert request.method == "POST"
    assert str(request.url) == "http://desk.example/chats?limit=5"
    assert request.headers["authorization"] == "Bearer desk-token"
    assert "cookie" not in request.headers
    assert request.content == b'{"title":"hi"}'


def test_streams_the_answer(tmp_path, monkeypatch):
    store = PeerGrantStore(path=tmp_path / "peers.json")
    peer_id = store.add(
        "Desk", "http://desk.example", "desk-token", node_identity="identity:abc"
    )

    class Chunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"data: one\n\n"
            yield b"data: two\n\n"

    _mock_peer(
        monkeypatch,
        lambda request: httpx.Response(
            200, stream=Chunks(), headers={"content-type": "text/event-stream"}
        ),
    )
    response = _app(store).get(f"/computers/{peer_id}/events/stream")

    assert response.status_code == 200
    assert response.text == "data: one\n\ndata: two\n\n"


def test_refuses_peers_that_are_not_own_computers(tmp_path, monkeypatch):
    store = PeerGrantStore(path=tmp_path / "peers.json")
    friend = store.add("Friend", "http://friend.example", "friend-token")

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("must not forward")

    _mock_peer(monkeypatch, handler)
    client = _app(store)

    assert client.get(f"/computers/{friend}/chats").status_code == 404
    assert client.get("/computers/missing/chats").status_code == 404


def test_unreachable_computer_is_502(tmp_path, monkeypatch):
    store = PeerGrantStore(path=tmp_path / "peers.json")
    peer_id = store.add(
        "Desk", "http://desk.example", "desk-token", node_identity="identity:abc"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    _mock_peer(monkeypatch, handler)
    response = _app(store).get(f"/computers/{peer_id}/health")

    assert response.status_code == 502
    assert "Desk" in response.json()["error"]


def test_keeps_escapes_in_the_forwarded_path(tmp_path, monkeypatch):
    store = PeerGrantStore(path=tmp_path / "peers.json")
    peer_id = store.add(
        "Desk", "http://desk.example", "desk-token", node_identity="identity:abc"
    )
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(200)

    _mock_peer(monkeypatch, handler)
    _app(store).get(f"/computers/{peer_id}/sandbox/serve/report%23final%20v2.html")

    assert seen == ["/sandbox/serve/report%23final%20v2.html"]
