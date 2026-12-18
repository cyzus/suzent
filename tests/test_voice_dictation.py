import io
import wave
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.routes import voice_routes
from suzent.voice import dictation


def _wav(seconds: float = 0.5) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(16000)
        clip.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buffer.getvalue()


class FakeLitellm:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def atranscription(self, **kwargs):
        self.calls.append(("transcription", kwargs))
        return SimpleNamespace(text=" hello there ")

    async def acompletion(self, **kwargs):
        self.calls.append(("completion", kwargs))
        message = SimpleNamespace(content="你好，世界\n")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def fake(monkeypatch):
    llm = FakeLitellm()
    monkeypatch.setattr(dictation, "_litellm", lambda: llm)
    monkeypatch.setattr(
        dictation,
        "_litellm_model_and_kwargs",
        lambda model: (model, {"api_key": "k"}),
    )
    return llm


def _use_model(monkeypatch, model: str | None) -> None:
    monkeypatch.setattr(dictation, "resolve_model", lambda: model)


CATALOG = [
    "openai/whisper-1",
    "openai/stt-x-transcribe",
    "openai/stt-x-transcribe-2031-01-02",
    "openai/stt-x-transcribe-2030-05-06",
    "openai/stt-x-transcribe-diarize",
    "openai/realtime-whisper",
    "groq/whisper-x",
]


def test_auto_models_prefer_own_listening_models_then_newest_catalog_stt():
    picked = dictation.auto_models(
        {"openai", "gemini", "dashscope"},
        CATALOG,
        ["openai/chat-x", "gemini/flash-x"],
        [
            "gemini/flash-x",
            "gemini/pro-x",
            "gemini/flash-x-native-audio-latest",
            "gemini/flash-x-image",
            "dashscope/qwen-x-asr-flash",
            "dashscope/qwen-x-tts-flash",
            "dashscope/qwen-x-omni-flash-realtime",
            "openai/omni-moderation-latest",
        ],
    )
    assert picked == [
        "gemini/flash-x",
        "openai/stt-x-transcribe-2031-01-02",
        "openai/stt-x-transcribe-2030-05-06",
        "openai/stt-x-transcribe",
        "openai/whisper-1",
        "dashscope/qwen-x-asr-flash",
        "gemini/pro-x",
    ]


def test_auto_models_need_a_configured_provider():
    assert dictation.auto_models({"anthropic"}, CATALOG, ["anthropic/x"], []) == []


def test_role_wins_over_auto_pick(monkeypatch):
    router = SimpleNamespace(get_model_id=lambda role: "openai/whisper-1")
    monkeypatch.setattr(dictation, "get_role_router", lambda: router)
    assert dictation.resolve_model() == "openai/whisper-1"


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("openai/gpt-4o-mini-transcribe", True),
        ("openai/whisper-1", True),
        ("vllm/whisper-large-v3", True),
        ("gemini/gemini-flash-lite-latest", False),
        ("dashscope/qwen3-asr-flash", False),
    ],
)
def test_endpoint_choice(model, expected):
    assert dictation.uses_transcription_endpoint(model) is expected


async def test_transcribe_endpoint_models_send_file_and_language(monkeypatch, fake):
    _use_model(monkeypatch, "openai/gpt-4o-mini-transcribe")
    text = await dictation.transcribe(_wav(), "zh-CN")
    assert text == "hello there"
    kind, kwargs = fake.calls[0]
    assert kind == "transcription"
    assert kwargs["language"] == "zh"
    assert kwargs["file"].name == "dictation.wav"


async def test_gemini_gets_prompt_and_wav_audio(monkeypatch, fake):
    _use_model(monkeypatch, "gemini/gemini-flash-lite-latest")
    assert await dictation.transcribe(_wav()) == "你好，世界"
    kind, kwargs = fake.calls[0]
    assert kind == "completion"
    parts = kwargs["messages"][0]["content"]
    assert parts[0]["type"] == "text"
    assert parts[1]["input_audio"]["format"] == "wav"
    assert "extra_body" not in kwargs


async def test_qwen_asr_gets_data_url_and_asr_options(monkeypatch, fake):
    _use_model(monkeypatch, "dashscope/qwen3-asr-flash")
    await dictation.transcribe(_wav(), "en-US")
    _, kwargs = fake.calls[0]
    (part,) = kwargs["messages"][0]["content"]
    assert part["input_audio"]["data"].startswith("data:audio/wav;base64,")
    assert kwargs["extra_body"]["asr_options"]["language"] == "en"


async def test_no_model_and_no_key_are_explained(monkeypatch, fake):
    _use_model(monkeypatch, None)
    with pytest.raises(dictation.DictationError) as missing:
        await dictation.transcribe(_wav())
    assert missing.value.code == "no_model"

    _use_model(monkeypatch, "openai/whisper-1")
    monkeypatch.setattr(
        dictation, "_litellm_model_and_kwargs", lambda model: (model, {})
    )
    with pytest.raises(dictation.DictationError) as keyless:
        await dictation.transcribe(_wav())
    assert keyless.value.code == "no_api_key"


def _client() -> TestClient:
    app = Starlette(
        routes=[
            Route(
                "/voice/transcribe", voice_routes.dictation_endpoint, methods=["POST"]
            )
        ]
    )
    return TestClient(app)


def test_route_returns_text(monkeypatch, fake):
    _use_model(monkeypatch, "openai/whisper-1")
    response = _client().post(
        "/voice/transcribe", content=_wav(), headers={"content-type": "audio/wav"}
    )
    assert response.status_code == 200
    assert response.json() == {"text": "hello there"}


def test_route_rejects_non_wav_and_oversize(monkeypatch, fake):
    _use_model(monkeypatch, "openai/whisper-1")
    client = _client()
    assert client.post("/voice/transcribe", content=b"not audio").json() == {
        "code": "bad_audio"
    }
    monkeypatch.setattr(dictation, "MAX_AUDIO_BYTES", 100)
    response = client.post("/voice/transcribe", content=_wav())
    assert response.status_code == 413
    assert fake.calls == []


def test_route_reports_missing_model(monkeypatch, fake):
    _use_model(monkeypatch, None)
    response = _client().post("/voice/transcribe", content=_wav())
    assert response.status_code == 409
    assert response.json()["code"] == "no_model"
