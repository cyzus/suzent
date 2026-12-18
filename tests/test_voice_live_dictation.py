import asyncio
import io
import json
import wave
from types import SimpleNamespace

import pytest
from google import genai
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.testclient import TestClient

from suzent.routes import voice_routes
from suzent.voice import dictation, live_dictation
from suzent.voice.live_dictation import is_live_transcription, join_text


def _content(final: str | None = None, interim: str | None = None):
    return SimpleNamespace(
        server_content=SimpleNamespace(
            input_transcription=SimpleNamespace(text=final) if final else None,
            interim_input_transcription=(
                SimpleNamespace(text=interim) if interim is not None else None
            ),
        )
    )


class FakeSession:
    """Echoes a guess per audio chunk and finalizes on pause / stream end."""

    def __init__(self, script):
        self.script = script
        self.audio: list[bytes] = []
        self.ended = False
        self.queue: asyncio.Queue = asyncio.Queue()

    async def send_realtime_input(self, audio=None, audio_stream_end=None):
        if audio is not None:
            self.audio.append(audio.data)
            for message in self.script.get(len(self.audio), []):
                await self.queue.put(message)
        if audio_stream_end:
            self.ended = True
            asyncio.get_running_loop().call_later(
                self.script.get("end_delay", 0), self._finish
            )

    def _finish(self):
        for message in self.script.get("end", []):
            self.queue.put_nowait(message)

    async def receive(self):
        while True:
            yield await self.queue.get()


class FakeClient:
    sessions: list[FakeSession] = []
    script: dict = {}
    connected_model = ""

    def __init__(self, api_key):
        self.api_key = api_key
        self.aio = SimpleNamespace(live=SimpleNamespace(connect=self.connect))

    def connect(self, model, config):
        FakeClient.connected_model = model
        session = FakeSession(FakeClient.script)
        FakeClient.sessions.append(session)

        class Connection:
            async def __aenter__(self):
                return session

            async def __aexit__(self, *exc):
                return False

        return Connection()


@pytest.fixture
def fake_genai(monkeypatch):
    FakeClient.sessions = []
    FakeClient.script = {
        1: [_content(interim="今天")],
        2: [_content(final="今天天气不错。")],
        3: [_content(interim="we")],
        "end": [_content(final="We should go out.")],
    }
    monkeypatch.setattr(genai, "Client", FakeClient)
    monkeypatch.setattr(live_dictation, "_SETTLE_S", 0.05)
    monkeypatch.setattr(live_dictation, "_FIRST_ANSWER_S", 0.2)
    return FakeClient


def test_live_models_are_gemini_transcribe_live_by_name():
    assert is_live_transcription("gemini/gemini-transcribe-live-1")
    assert is_live_transcription("gemini/gemini-3.5-transcribe-live")
    assert not is_live_transcription("gemini/gemini-transcribe-1")
    assert not is_live_transcription("gemini/gemini-3.8-live")
    assert not is_live_transcription("openai/gpt-4o-transcribe")
    assert dictation.can_dictate("gemini/gemini-transcribe-live-1")
    assert not dictation.can_dictate("gemini/gemini-3.8-live")


def test_join_text_spaces_words_but_not_cjk():
    assert join_text("Hello.", "World") == "Hello. World"
    assert join_text("今天天气不错。", "We go") == "今天天气不错。We go"
    assert join_text("", " hi ") == "hi"


async def test_stream_sends_updates_and_finalizes_after_stop(fake_genai):
    async def audio():
        for _ in range(3):
            yield b"\x01\x00" * 1600

    seen: list[str] = []

    async def on_update(transcript):
        seen.append(transcript.text)

    text = await live_dictation.stream_transcript(
        "gemini/gemini-transcribe-live-1", "k", audio(), "", on_update
    )
    assert fake_genai.connected_model == "gemini-transcribe-live-1"
    assert fake_genai.sessions[0].ended
    assert seen[:3] == ["今天", "今天天气不错。", "今天天气不错。we"]
    assert text == "今天天气不错。We should go out."


async def test_stream_keeps_the_guess_when_no_final_comes(fake_genai):
    fake_genai.script = {1: [_content(interim="half a")]}

    async def audio():
        yield b"\x00\x00" * 1600

    text = await live_dictation.stream_transcript(
        "gemini/gemini-transcribe-live-1", "k", audio()
    )
    assert text == "half a"


async def test_stream_waits_for_a_late_first_answer(fake_genai):
    # A whole clip sent at once: nothing comes back until after the stop.
    fake_genai.script = {
        "end": [_content(final="Late but complete.")],
        "end_delay": 0.15,
    }

    async def audio():
        yield b"\x00\x00" * 1600

    text = await live_dictation.stream_transcript(
        "gemini/gemini-transcribe-live-1", "k", audio()
    )
    assert text == "Late but complete."


def test_streamed_chinese_loses_the_spaces_between_pieces():
    transcript = live_dictation.Transcript()
    transcript.set_interim("今天下午 3 点我们在会议室 讨论")
    assert transcript.text == "今天下午3点我们在会议室讨论"
    transcript.add_final("Meet at 3 pm. ")
    assert transcript.text == "Meet at 3 pm."


async def test_recorded_clip_goes_through_live_model(monkeypatch, fake_genai):
    monkeypatch.setattr(dictation, "resolve_model", lambda: "gemini/x-transcribe-live")
    monkeypatch.setattr(
        dictation, "_litellm_model_and_kwargs", lambda m: (m, {"api_key": "k"})
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(16000)
        clip.writeframes(b"\x00\x00" * 8000)
    assert (await dictation.transcribe(buffer.getvalue())).startswith("今天天气不错。")
    # The clip plus trailing silence, so the model finalizes the last words.
    assert sum(len(c) for c in fake_genai.sessions[0].audio) == 16000 + 48000


def _client(monkeypatch, model: str | None, key: str | None = "k") -> TestClient:
    monkeypatch.setattr(dictation, "resolve_model", lambda: model)
    monkeypatch.setattr(
        "suzent.core.providers.helpers.resolve_api_key", lambda provider: key
    )
    monkeypatch.setattr(voice_routes, "voice_origin_allowed", lambda *a: True)
    app = Starlette(
        routes=[WebSocketRoute("/ws/dictate", voice_routes.live_dictation_websocket)]
    )
    return TestClient(app)


def test_socket_streams_text_and_returns_the_transcript(monkeypatch, fake_genai):
    client = _client(monkeypatch, "gemini/gemini-transcribe-live-1")
    with client.websocket_connect("/ws/dictate") as ws:
        assert ws.receive_json() == {"type": "ready"}
        for _ in range(3):
            ws.send_bytes(b"\x01\x00" * 1600)
        assert ws.receive_json() == {"type": "text", "text": "今天"}
        ws.send_text(json.dumps({"type": "stop"}))
        messages = []
        while not messages or messages[-1]["type"] != "done":
            messages.append(ws.receive_json())
    assert messages[-1] == {"type": "done", "text": "今天天气不错。We should go out."}


def test_socket_refuses_without_a_live_model_or_key(monkeypatch, fake_genai):
    client = _client(monkeypatch, "gemini/gemini-transcribe-1")
    with client.websocket_connect("/ws/dictate") as ws:
        assert ws.receive_json() == {"type": "error", "code": "no_model"}
    client = _client(monkeypatch, "gemini/gemini-transcribe-live-1", key=None)
    with client.websocket_connect("/ws/dictate") as ws:
        assert ws.receive_json() == {"type": "error", "code": "no_api_key"}


def test_dictation_socket_needs_full_access_and_takes_a_query_token():
    from suzent import auth_boundary

    assert auth_boundary.websocket_needs_full_access("/ws/dictate")
    assert "/ws/dictate" in auth_boundary.QUERY_TOKEN_PATHS
    assert not auth_boundary._own_computer_stream("/computers/abc/ws/dictate")
