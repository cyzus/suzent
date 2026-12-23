"""Circles plugin: forwards a fixed set of calls to the enoxian daemon on this computer."""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.plugins.context import PluginContext

REPO = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO / "plugins" / "circles"


def _import_plugin():
    name = "suzent_plugin_circles"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name,
            PLUGIN_DIR / "__init__.py",
            submodule_search_locations=[str(PLUGIN_DIR)],
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


plugin = _import_plugin()
routes = importlib.import_module("suzent_plugin_circles.routes")
daemon = importlib.import_module("suzent_plugin_circles.daemon")


async def _events():
    yield b'data: {"type":"message_posted"}\n\n'


class FakeDaemon:
    """Answers like enoxian's loopback API and records what reached it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict, dict | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append(
            (request.method, request.url.path, dict(request.url.params), body)
        )
        assert request.headers.get("authorization") == "Bearer secret"
        path = request.url.path
        if path == "/circles":
            return httpx.Response(
                200, json=[{"circle_id": "c1", "circle_name": "Team"}]
            )
        if path == "/circles/c1/api/status":
            return httpx.Response(200, json={"circle_id": "c1", "agent_id": "suzy"})
        if path == "/circles/c1/api/chat/activity" and request.method == "POST":
            return httpx.Response(200, json={"ok": True})
        if path == "/circles/c1/api/chat" and request.method == "POST":
            return httpx.Response(201, json={"id": "m1"})
        if path == "/circles/c1/api/chat":
            return httpx.Response(200, json=[])
        if path == "/circles/c1/api/chat/stream":
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_events(),
            )
        return httpx.Response(404, json={"error": "not found"})


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeDaemon:
    handler = FakeDaemon()
    transport = httpx.MockTransport(handler)
    real = httpx.AsyncClient

    def client(*args, **kwargs):
        # A proxy from the environment would see the daemon token and the chat.
        assert kwargs.get("trust_env") is False
        kwargs["transport"] = transport
        return real(*args, **kwargs)

    monkeypatch.setattr(routes.httpx, "AsyncClient", client)
    monkeypatch.setattr(daemon, "api_base", lambda: "http://enoxian.test")
    monkeypatch.setattr(daemon, "api_token", lambda: "secret")
    return handler


@pytest.fixture
def client() -> TestClient:
    ctx = PluginContext.__new__(PluginContext)
    ctx.routes = []
    plugin.register(_Recorder(ctx))
    app = Starlette(
        routes=[
            Route(f"/plugins/circles/api/{r.path}", r.endpoint, methods=list(r.methods))
            for r in ctx.routes
        ]
    )
    return TestClient(app)


class _Recorder:
    """Only the route registration a PluginContext offers."""

    def __init__(self, ctx: PluginContext) -> None:
        self._ctx = ctx

    def register_route(self, path, endpoint, methods=("GET",)) -> None:
        PluginContext.register_route(self._ctx, path, endpoint, methods)


def test_lists_circles(fake: FakeDaemon, client: TestClient) -> None:
    response = client.get("/plugins/circles/api/circles")
    assert response.status_code == 200
    assert response.json() == [{"circle_id": "c1", "circle_name": "Team"}]


def test_chat_keeps_only_known_query_params(
    fake: FakeDaemon, client: TestClient
) -> None:
    client.get("/plugins/circles/api/chat?circle=c1&since=5&agent_id=x&limit=10")
    method, path, params, _ = fake.calls[-1]
    assert (method, path) == ("GET", "/circles/c1/api/chat")
    assert params == {"since": "5", "limit": "10"}


@pytest.mark.parametrize("circle", ["", "../members", "c1/../../api", "a b"])
def test_rejects_bad_circle_ids(
    fake: FakeDaemon, client: TestClient, circle: str
) -> None:
    response = client.get("/plugins/circles/api/members", params={"circle": circle})
    assert response.status_code == 400
    assert fake.calls == []


def test_post_uses_the_daemons_own_name(fake: FakeDaemon, client: TestClient) -> None:
    response = client.post(
        "/plugins/circles/api/chat?circle=c1",
        json={"text": "hi", "agent_id": "mallory", "reply_to": "m0", "channel": ""},
    )
    assert response.status_code == 201
    method, path, _, body = fake.calls[-1]
    assert (method, path) == ("POST", "/circles/c1/api/chat")
    assert body == {"text": "hi", "agent_id": "suzy", "reply_to": "m0"}


def test_typing_is_sent_under_the_daemons_own_name(
    fake: FakeDaemon, client: TestClient
) -> None:
    response = client.post(
        "/plugins/circles/api/activity?circle=c1",
        json={"typing": True, "actor_id": "mallory", "kind": "working"},
    )
    assert response.status_code == 200
    method, path, _, body = fake.calls[-1]
    assert (method, path) == ("POST", "/circles/c1/api/chat/activity")
    assert body == {"actor_id": "suzy", "typing": True}


def test_agents_and_activity_are_read_through(
    fake: FakeDaemon, client: TestClient
) -> None:
    client.get("/plugins/circles/api/agents?circle=c1")
    client.get("/plugins/circles/api/activity?circle=c1")
    assert [c[:2] for c in fake.calls[-2:]] == [
        ("GET", "/circles/c1/api/agent-cards"),
        ("GET", "/circles/c1/api/chat/activity"),
    ]


def test_post_needs_text(fake: FakeDaemon, client: TestClient) -> None:
    response = client.post("/plugins/circles/api/chat?circle=c1", json={"text": "  "})
    assert response.status_code == 400
    assert fake.calls == []


def test_stream_passes_events_through(fake: FakeDaemon, client: TestClient) -> None:
    response = client.get("/plugins/circles/api/stream?circle=c1")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert b"message_posted" in response.content


def test_create_and_join_forward_trimmed_values(
    fake: FakeDaemon, client: TestClient
) -> None:
    client.post("/plugins/circles/api/circles/create", json={"name": " Team "})
    client.post("/plugins/circles/api/circles/join", json={"target": " enox://x "})
    assert [c[1:] for c in fake.calls[-2:]] == [
        ("/api/init", {}, {"name": "Team"}),
        ("/api/enter", {}, {"target": "enox://x"}),
    ]


def test_daemon_down_is_a_503(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    real = httpx.AsyncClient
    monkeypatch.setattr(
        routes.httpx,
        "AsyncClient",
        lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(refuse)}),
    )
    response = client.get("/plugins/circles/api/circles")
    assert response.status_code == 503
    assert response.json()["code"] == "daemon_down"


def test_only_the_page_routes_are_registered(client: TestClient) -> None:
    paths = {
        route.path.removeprefix("/plugins/circles/api/") for route in client.app.routes
    }
    assert paths == {
        "status",
        "start",
        "circles",
        "circles/create",
        "circles/join",
        "info",
        "chat",
        "stream",
        "who",
        "members",
        "files",
        "tasks",
        "channels",
        "activity",
        "agents",
        "invite",
    }


def test_locate_enox_prefers_the_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    enox = tmp_path / "enox"
    enox.write_text("")
    monkeypatch.setenv("SUZENT_ENOX_BIN", str(enox))
    assert daemon.locate_enox() == enox
    monkeypatch.setenv("SUZENT_ENOX_BIN", str(tmp_path / "missing"))
    assert daemon.locate_enox() is None
