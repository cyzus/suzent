import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from suzent.routes.voice_routes import voice_websocket_endpoint
from suzent.voice.realtime import VoiceBridge


class FakeSession:
    audio_input_sample_rate = 16000
    audio_output_sample_rate = 24000

    def __init__(self):
        self.audio = []
        self.interrupts = []

    async def send_audio(self, data):
        self.audio.append(data)

    async def stream_audio(self):
        yield b"speaker"
        while True:
            await __import__("asyncio").sleep(1)

    async def stream_transcripts(self, delta=True):
        assert delta
        yield SimpleNamespace(
            index=1, speaker="user", transcript="hello", delta="hello"
        )
        while True:
            await __import__("asyncio").sleep(1)

    def __aiter__(self):
        return self

    async def __anext__(self):
        await __import__("asyncio").sleep(1)
        return None

    async def interrupt(self, played_ms=0):
        self.interrupts.append(played_ms)

    async def close(self):
        return None

    async def send(self, content, respond=None):
        self.sent = getattr(self, "sent", [])
        self.sent.append((content, respond))

    def enqueue(self, *content, priority="asap"):
        self.queued = getattr(self, "queued", [])
        self.queued.append((content, priority))
        return "q"


class FakeDatabase:
    def __init__(self):
        self.chats = {}
        self.created = []
        self.projects = {"work"}

    def get_chat_config(self, chat_id):
        chat = self.get_chat(chat_id)
        return getattr(chat, "config", {}) if chat is not None else None

    def get_chat(self, chat_id):
        return self.chats.get(chat_id)

    def get_project(self, project_id):
        return project_id if project_id in self.projects else None

    def create_chat(self, *, chat_id, **kwargs):
        self.chats[chat_id] = SimpleNamespace(messages=[], **kwargs)
        self.created.append(kwargs)

    def delete_chat(self, chat_id):
        return self.chats.pop(chat_id, None) is not None


def _app(monkeypatch, session):
    db = FakeDatabase()
    monkeypatch.setattr("suzent.routes.voice_routes.get_database", lambda: db)

    @asynccontextmanager
    async def factory():
        yield session

    def bridge_factory(websocket, chat_id):
        app.state.bridge = VoiceBridge(
            websocket,
            chat_id,
            session_factory=factory,
            model_id="test/model",
            startup_messages=[],
            persist=lambda _entries: None,
        )
        return app.state.bridge

    app = Starlette(routes=[WebSocketRoute("/ws/voice", voice_websocket_endpoint)])
    app.state.voice_bridge_factory = bridge_factory
    app.state.fake_db = db
    return app


def _drain(websocket, until):
    """Collect frames (dicts for JSON, bytes for audio) until *until* matches."""
    frames = []
    while True:
        message = websocket.receive()
        if message.get("bytes") is not None:
            frames.append(message["bytes"])
        else:
            frames.append(json.loads(message["text"]))
        if until(frames[-1]):
            return frames


def test_voice_websocket_happy_path(monkeypatch):
    session = FakeSession()
    with TestClient(_app(monkeypatch, session)) as client:
        with client.websocket_connect(
            "/ws/voice", headers={"origin": "tauri://localhost"}
        ) as websocket:
            ready = websocket.receive_json()
            assert ready["type"] == "ready"
            assert ready["input_sample_rate"] == 16000
            assert ready["working"] is False
            assert websocket.receive_json() == {"type": "state", "state": "listening"}
            seen = set()

            def got_both(frame):
                if frame == b"speaker":
                    seen.add("audio")
                if isinstance(frame, dict) and frame.get("type") == "transcript":
                    seen.add("transcript")
                return seen == {"audio", "transcript"}

            frames = _drain(websocket, got_both)
            transcript = next(
                f
                for f in frames
                if isinstance(f, dict) and f.get("type") == "transcript"
            )
            assert transcript["text"] == "hello"
            assert transcript["final"] is False
            assert transcript["id"].endswith(":1")
            assert {"type": "state", "state": "user_speaking"} in frames
            websocket.send_bytes(b"mic")
            websocket.send_json({"type": "interrupt", "played_ms": 20})
            websocket.send_json({"type": "stop"})
            _drain(
                websocket, lambda f: isinstance(f, dict) and f.get("type") == "closed"
            )
    assert session.audio == [b"mic"]
    assert session.interrupts == [20]


def test_voice_websocket_rejects_bad_origin(monkeypatch):
    with TestClient(_app(monkeypatch, FakeSession())) as client:
        with pytest.raises(WebSocketDisconnect) as excinfo:
            with client.websocket_connect(
                "/ws/voice", headers={"origin": "https://evil.example"}
            ):
                pass
        assert excinfo.value.code == 1008


@pytest.mark.parametrize(
    ("query", "expected"),
    [("?project_id=work", "work"), ("?project_id=gone", None), ("", None)],
)
def test_voice_websocket_new_chat_project(monkeypatch, query, expected):
    app = _app(monkeypatch, FakeSession())
    with (
        TestClient(app) as client,
        client.websocket_connect(
            f"/ws/voice{query}", headers={"origin": "tauri://localhost"}
        ) as websocket,
    ):
        assert websocket.receive_json()["type"] == "ready"
        websocket.send_json({"type": "stop"})
        _drain(websocket, lambda f: isinstance(f, dict) and f.get("type") == "closed")
    [created] = app.state.fake_db.created
    assert created["project_id"] == expected


def _call(app, query=""):
    """Open a call, let *app.state.during* act on the live bridge, then hang up."""
    with (
        TestClient(app) as client,
        client.websocket_connect(
            f"/ws/voice{query}", headers={"origin": "tauri://localhost"}
        ) as websocket,
    ):
        assert websocket.receive_json()["type"] == "ready"
        getattr(app.state, "during", lambda _bridge, _db: None)(
            app.state.bridge, app.state.fake_db
        )
        websocket.send_json({"type": "stop"})
        _drain(websocket, lambda f: isinstance(f, dict) and f.get("type") == "closed")


def test_voice_call_that_sent_nothing_leaves_no_chat(monkeypatch):
    app = _app(monkeypatch, FakeSession())
    _call(app)
    assert len(app.state.fake_db.created) == 1
    assert app.state.fake_db.chats == {}


def test_voice_call_abrupt_disconnect_leaves_no_chat(monkeypatch):
    app = _app(monkeypatch, FakeSession())
    with (
        TestClient(app) as client,
        client.websocket_connect(
            "/ws/voice", headers={"origin": "tauri://localhost"}
        ) as websocket,
    ):
        assert websocket.receive_json()["type"] == "ready"
    assert len(app.state.fake_db.created) == 1
    assert app.state.fake_db.chats == {}


def test_voice_call_that_delegated_keeps_its_chat(monkeypatch):
    app = _app(monkeypatch, FakeSession())

    def delegated(bridge, _db):
        bridge.router._last_request = "book a table"

    app.state.during = delegated
    _call(app)
    assert len(app.state.fake_db.chats) == 1


def test_voice_call_that_performed_desktop_actions_keeps_its_chat(monkeypatch):
    app = _app(monkeypatch, FakeSession())

    def acted_on_desktop(bridge, _db):
        bridge.desktop_acted = True

    app.state.during = acted_on_desktop
    _call(app)
    assert len(app.state.fake_db.chats) == 1


def test_voice_call_keeps_a_chat_that_got_messages(monkeypatch):
    app = _app(monkeypatch, FakeSession())

    def typed(bridge, db):
        db.chats[bridge.chat_id].messages.append({"role": "user", "content": "hi"})

    app.state.during = typed
    _call(app)
    assert len(app.state.fake_db.chats) == 1


def test_voice_call_never_deletes_an_existing_chat(monkeypatch):
    app = _app(monkeypatch, FakeSession())
    app.state.fake_db.chats["old"] = SimpleNamespace(messages=[])
    _call(app, "?chat_id=old")
    assert "old" in app.state.fake_db.chats
    assert app.state.fake_db.created == []


@pytest.mark.parametrize(
    "origin", ["suzent://app", "tauri://localhost", "http://tauri.localhost"]
)
def test_desktop_shell_origins_may_open_voice_sockets(origin):
    from suzent.auth_boundary import voice_origin_allowed

    assert voice_origin_allowed(origin, "127.0.0.1:25314")


def test_foreign_origin_may_not_open_voice_sockets():
    from suzent.auth_boundary import voice_origin_allowed

    assert not voice_origin_allowed("https://evil.example", "127.0.0.1:25314")


def test_voice_websocket_end_call_closes_cleanly_and_keeps_delegated_chat(monkeypatch):
    import asyncio
    from pydantic_ai.realtime import RealtimeTurnCompleteEvent

    class EndCallSession(FakeSession):
        def __init__(self):
            super().__init__()
            self._events = asyncio.Queue()
            self._audio = asyncio.Queue()

        async def stream_audio(self):
            while True:
                yield await self._audio.get()

        def __aiter__(self):
            return self._iter()

        async def _iter(self):
            while True:
                yield await self._events.get()

    session = EndCallSession()
    app = _app(monkeypatch, session)

    def fast_bridge_factory(websocket, chat_id):
        @asynccontextmanager
        async def factory():
            yield session

        app.state.bridge = VoiceBridge(
            websocket,
            chat_id,
            session_factory=factory,
            model_id="test/model",
            startup_messages=[],
            persist=lambda _entries: None,
            end_call_timeout=2.0,
            end_call_silent_timeout=0.1,
            end_call_tail_buffer=0.02,
        )
        return app.state.bridge

    app.state.voice_bridge_factory = fast_bridge_factory

    with TestClient(app) as client:
        with client.websocket_connect(
            "/ws/voice", headers={"origin": "tauri://localhost"}
        ) as websocket:
            assert websocket.receive_json()["type"] == "ready"
            # Simulate a delegated task existing when the user asks to hang up.
            app.state.bridge.router._last_request = "keep working in background"
            portal = client.portal
            assert portal is not None
            portal.call(app.state.bridge.request_end_call)
            portal.call(session._audio.put_nowait, b"bye!")
            portal.call(session._events.put_nowait, RealtimeTurnCompleteEvent())
            frames = _drain(
                websocket, lambda f: isinstance(f, dict) and f.get("type") == "closed"
            )
            assert b"bye!" in frames
            assert {"type": "voice_control", "action": "hangup"} in frames
            assert not any(
                isinstance(f, dict) and f.get("type") == "error" for f in frames
            )

    assert len(app.state.fake_db.chats) == 1
