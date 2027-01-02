import pytest
from pydantic import ValidationError

from suzent.voice.realtime import (
    MissingApiKey,
    NoRealtimeModel,
    UnsupportedProvider,
    build_startup_context,
    list_realtime_options,
    normalize_transcript,
    resolve_realtime_model,
)
from suzent.voice.settings import VoiceSettings


def test_voice_settings_validate_realtime_fields():
    settings = VoiceSettings(
        realtime_model="openai/gpt-realtime",
        realtime_voice="  alloy  ",
        realtime_instructions="Speak calmly",
        realtime_speed=1.2,
    )
    assert settings.realtime_model == "openai/gpt-realtime"
    assert settings.realtime_voice == "alloy"
    assert settings.realtime_instructions == "Speak calmly"
    assert settings.realtime_speed == 1.2
    assert VoiceSettings(realtime_voice="   ").realtime_voice == ""
    with pytest.raises(ValidationError):
        VoiceSettings(realtime_model="x" * 201)
    with pytest.raises(ValidationError):
        VoiceSettings(realtime_language="x" * 41)
    with pytest.raises(ValidationError):
        VoiceSettings(realtime_instructions="x" * 2001)
    with pytest.raises(ValidationError):
        VoiceSettings(realtime_speed=2.0)


def test_realtime_voice_passthrough_custom_voice_id_and_speed(monkeypatch):
    from openai.types.realtime.realtime_audio_config_output import VoiceID

    monkeypatch.setattr("suzent.voice.realtime.resolve_api_key", lambda _p: "key")

    _mid, openai_prebuilt = resolve_realtime_model(
        VoiceSettings(
            realtime_model="openai/gpt-realtime",
            realtime_voice="  marin  ",
            realtime_speed=1.25,
        )
    )
    assert openai_prebuilt.settings["openai_voice"] == "marin"
    assert openai_prebuilt.settings["openai_output_speed"] == 1.25

    _mid, openai_custom = resolve_realtime_model(
        VoiceSettings(
            realtime_model="openai/gpt-realtime",
            realtime_voice="voice_custom_123",
        )
    )
    assert isinstance(openai_custom.settings["openai_voice"], VoiceID)
    assert openai_custom.settings["openai_voice"].id == "voice_custom_123"
    assert "openai_output_speed" not in openai_custom.settings
    cfg = openai_custom._session_config("hi", None, model_settings=None)
    assert cfg["audio"]["output"]["voice"] == {"id": "voice_custom_123"}

    _mid, gemini_model = resolve_realtime_model(
        VoiceSettings(
            realtime_model="gemini/gemini-3.8-live",
            realtime_voice="  Aoede  ",
            realtime_speed=1.25,
        )
    )
    assert gemini_model.settings["google_voice"] == "Aoede"
    assert "openai_output_speed" not in gemini_model.settings

    _mid, blank_voice = resolve_realtime_model(
        VoiceSettings(realtime_model="gemini/gemini-3.8-live", realtime_voice="   ")
    )
    assert "google_voice" not in blank_voice.settings


def test_front_desk_agent_appends_voice_style_instructions():
    from types import SimpleNamespace

    from suzent.voice.realtime import build_front_desk_agent

    router = SimpleNamespace(
        chat_id="c1", delegate=lambda req: req, cancel_task=lambda: "cancelled"
    )
    plain = build_front_desk_agent(router, desktop_enabled=lambda: False)
    styled = build_front_desk_agent(
        router,
        desktop_enabled=lambda: False,
        voice_instructions="  温柔自然、语速略慢  ",
    )
    plain_text = "\n".join(getattr(i, "content", str(i)) for i in plain._instructions)
    styled_text = "\n".join(getattr(i, "content", str(i)) for i in styled._instructions)
    assert "User voice style preference" not in plain_text
    assert "User voice style preference" in styled_text
    assert "温柔自然、语速略慢" in styled_text


@pytest.mark.asyncio
async def test_front_desk_agent_registers_end_call_by_default_with_strict_guardrails():
    from types import SimpleNamespace

    from suzent.voice.realtime import build_front_desk_agent

    called = []
    router = SimpleNamespace(
        chat_id="c1", delegate=lambda req: req, cancel_task=lambda: "cancelled"
    )
    agent = build_front_desk_agent(
        router,
        desktop_enabled=lambda: False,
        on_end_call=lambda: (called.append(True), "ending_call: custom")[1],
    )
    assert {"delegate", "cancel_task", "end_call"} <= set(agent._function_toolset.tools)
    tool = agent._function_toolset.tools["end_call"]
    assert not tool.function_schema.json_schema.get("required")
    result = await tool.function()
    assert called == [True]
    assert result == "ending_call: custom"

    instructions = "\n".join(getattr(i, "content", str(i)) for i in agent._instructions)
    assert "`end_call`" in instructions
    tool_desc = tool.description or ""
    assert "only when the user explicitly asks to hang up" in tool_desc
    assert "acknowledgements or pauses" in tool_desc
    assert "background tasks keep running" in tool_desc


@pytest.mark.asyncio
async def test_synthesize_realtime_preview_wraps_pcm_in_wav(monkeypatch):
    from contextlib import asynccontextmanager

    from pydantic_ai.realtime import RealtimeTurnCompleteEvent

    from suzent.voice.synthesis import synthesize_realtime_preview

    class _FakeSession:
        audio_output_sample_rate = 24000

        async def send(self, *_args, **_kwargs):
            return None

        async def stream_audio(self):
            yield b"\x00\x01" * 120

        def __aiter__(self):
            async def _events():
                yield RealtimeTurnCompleteEvent()

            return _events()

    class _FakeAgent:
        def __init__(self, *, instructions: str):
            self.instructions = instructions

        def realtime(self, _model):
            @asynccontextmanager
            async def _session():
                yield _FakeSession()

            return type("_Runner", (), {"session": staticmethod(_session)})()

    monkeypatch.setattr(
        "suzent.voice.realtime.resolve_realtime_model",
        lambda _settings: ("gemini/gemini-3.8-live", object()),
    )
    monkeypatch.setattr("pydantic_ai.Agent", _FakeAgent)

    wav_bytes, media_type = await synthesize_realtime_preview(
        VoiceSettings(realtime_voice="Aoede", realtime_instructions="Warm tone"),
        "你好，这是试听。",
    )
    assert media_type == "audio/wav"
    assert wav_bytes[:4] == b"RIFF"
    assert b"WAVE" in wav_bytes[:16]


@pytest.mark.asyncio
async def test_speaker_speak_uses_api_voice_only_for_api_engine(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from suzent.nodes.node_host import handle_speaker_speak

    captured: list[tuple[str, str]] = []

    class _FakeSink:
        def __init__(self, **_kw):
            pass

        def close(self):
            pass

    class _FakeSpeech:
        def __init__(self, *, tts_model: str, tts_voice: str, **_kw):
            captured.append((tts_model, tts_voice))
            self.speak = AsyncMock()

    monkeypatch.setattr("suzent.voice.audio_io.SoundDeviceSink", _FakeSink)
    monkeypatch.setattr("suzent.voice.speech.SpeechOutput", _FakeSpeech)
    monkeypatch.setattr(
        "suzent.core.role_router.get_role_router",
        lambda: SimpleNamespace(get_model_id=lambda _role: "openai/gpt-4o-mini-tts"),
    )
    monkeypatch.setattr("suzent.config.CONFIG.tts_voice", "nova")

    # System engine stores a browser voiceURI; with a TTS role set, leave voice empty
    # so provider-specific defaults (e.g. Gemini's Kore or OpenAI's alloy) apply.
    monkeypatch.setattr(
        "suzent.voice.settings.get_voice_settings",
        lambda: VoiceSettings(engine="system", voice="Microsoft Xiaoxiao"),
    )
    await handle_speaker_speak({"text": "hi"})
    assert captured[-1] == ("openai/gpt-4o-mini-tts", "")

    # API engine voice should be used.
    monkeypatch.setattr(
        "suzent.voice.settings.get_voice_settings",
        lambda: VoiceSettings(engine="api", voice="shimmer"),
    )
    await handle_speaker_speak({"text": "hi"})
    assert captured[-1] == ("openai/gpt-4o-mini-tts", "shimmer")

    # Without a TTS role, fall back to legacy CONFIG.tts_model / CONFIG.tts_voice.
    monkeypatch.setattr(
        "suzent.core.role_router.get_role_router",
        lambda: SimpleNamespace(get_model_id=lambda _role: None),
    )
    monkeypatch.setattr("suzent.config.CONFIG.tts_model", "openai/tts-1")
    monkeypatch.setattr(
        "suzent.voice.settings.get_voice_settings",
        lambda: VoiceSettings(engine="system", voice="Microsoft Xiaoxiao"),
    )
    await handle_speaker_speak({"text": "hi"})
    assert captured[-1] == ("openai/tts-1", "nova")


@pytest.mark.asyncio
async def test_speech_output_routes_custom_provider_through_synthesis(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from suzent.voice.speech import SpeechOutput
    from suzent.voice.synthesis import pcm16_to_wav

    wav = pcm16_to_wav(b"\x00\x01" * 64, sample_rate=16000)
    aspeech = AsyncMock(return_value=wav)
    pushed: list[bytes] = []

    class _Sink:
        def push_sample(self, chunk: bytes) -> None:
            pushed.append(chunk)

    monkeypatch.setattr(
        "suzent.voice.synthesis._litellm_model_and_kwargs",
        lambda model: (
            "openai/tts-1",
            {"api_key": "relay-key", "api_base": "https://relay.example/v1"},
        ),
    )
    monkeypatch.setattr(
        "suzent.voice.synthesis._litellm",
        lambda: SimpleNamespace(aspeech=aspeech),
    )

    speech = SpeechOutput(
        audio_sink=_Sink(),
        tts_model="my_relay/tts-1",
        tts_voice="alloy",
        output_rate=16000,
    )
    await speech.speak("hello", prompt="Warm")
    assert aspeech.await_count == 1
    kwargs = aspeech.await_args.kwargs
    assert kwargs["model"] == "openai/tts-1"
    assert kwargs["api_key"] == "relay-key"
    assert kwargs["api_base"] == "https://relay.example/v1"
    assert kwargs["voice"] == "alloy"
    assert kwargs["instructions"] == "Warm"
    assert pushed


def test_realtime_model_mapping_and_errors(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.resolve_api_key",
        lambda provider: "key" if provider == "openai" else None,
    )
    model_id, model = resolve_realtime_model(VoiceSettings())
    assert model_id == "openai/gpt-realtime"
    assert model.model_name == "gpt-realtime"

    with pytest.raises(MissingApiKey):
        resolve_realtime_model(VoiceSettings(realtime_model="xai/grok-voice-latest"))
    with pytest.raises(UnsupportedProvider):
        resolve_realtime_model(VoiceSettings(realtime_model="anthropic/voice"))
    with pytest.raises(UnsupportedProvider):
        resolve_realtime_model(VoiceSettings(realtime_model="openai/not-a-model"))

    monkeypatch.setattr("suzent.voice.realtime.resolve_api_key", lambda _provider: None)
    with pytest.raises(NoRealtimeModel):
        resolve_realtime_model(VoiceSettings())


def test_gemini_default_is_3_8_live_and_pins_language(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.resolve_api_key",
        lambda provider: "key" if provider == "gemini" else None,
    )
    model_id, _model = resolve_realtime_model(VoiceSettings())
    assert model_id == "gemini/gemini-3.8-live"
    _id, model = resolve_realtime_model(VoiceSettings(realtime_language="zh-CN"))
    assert model.settings["google_transcription_language_codes"] == ["zh-CN"]


def test_gemini_start_sensitivity_defaults_auto_and_accepts_explicit_levels(
    monkeypatch,
):
    monkeypatch.setattr("suzent.voice.realtime.resolve_api_key", lambda _p: "key")
    _id, model = resolve_realtime_model(
        VoiceSettings(realtime_model="gemini/gemini-3.8-live")
    )
    assert "google_vad" not in model.settings
    _id, model = resolve_realtime_model(
        VoiceSettings(
            realtime_model="gemini/gemini-3.8-live", realtime_start_sensitivity="low"
        )
    )
    assert model.settings["google_vad"] == {"start_sensitivity": "low"}
    _id, model = resolve_realtime_model(
        VoiceSettings(
            realtime_model="gemini/gemini-3.8-live", realtime_start_sensitivity="high"
        )
    )
    assert model.settings["google_vad"] == {"start_sensitivity": "high"}
    _id, model = resolve_realtime_model(
        VoiceSettings(
            realtime_model="openai/gpt-realtime", realtime_start_sensitivity="low"
        )
    )
    assert "google_vad" not in model.settings
    with pytest.raises(ValueError):
        VoiceSettings(realtime_start_sensitivity="medium")


def test_gemini_4_live_inherits_3_8_live_blocking_tool_and_multimodal_return_profile(
    monkeypatch,
):
    from pydantic_ai.tools import ToolDefinition
    from suzent.core.model_registry import ModelCapabilities, get_model_registry

    reg = get_model_registry()
    monkeypatch.setitem(
        reg._capabilities,
        "gemini/gemini-4-live",
        ModelCapabilities(
            mode="chat",
            supported_endpoints=("/v1/realtime",),
            supports_function_calling=True,
        ),
    )
    monkeypatch.setitem(
        reg._capabilities,
        "gemini/gemini-4-live-extended-thinking",
        ModelCapabilities(
            mode="chat",
            supported_endpoints=("/v1/realtime",),
            supports_function_calling=True,
        ),
    )
    monkeypatch.setattr("suzent.voice.realtime.resolve_api_key", lambda _p: "key")

    mid, model = resolve_realtime_model(
        VoiceSettings(realtime_model="gemini/gemini-4-live")
    )
    assert mid == "gemini/gemini-4-live"
    assert model.profile["google_async_tool_calls_by_default"] is True
    assert model.profile["google_supports_async_tool_call_scheduling"] is True
    assert model.profile["google_input_cuts_off_reply"] is True
    assert model.profile["google_supports_affective_dialog"] is False
    assert "image/jpeg" in model.profile["google_supported_mime_types_in_tool_returns"]

    # Verify wire declaration explicitly sets BLOCKING so Gemini 4 Live does not
    # default tool calls to NON_BLOCKING and stay silent after desktop_act finishes.
    cfg = model._config(
        "hi",
        [
            ToolDefinition(
                name="desktop_act",
                description="act",
                parameters_json_schema={"type": "object", "properties": {}},
            )
        ],
        model_settings=None,
    )
    decl = cfg.tools[0].function_declarations[0]
    assert str(decl.behavior).endswith("BLOCKING") and "NON_BLOCKING" not in str(
        decl.behavior
    )

    _mid_ext, model_ext = resolve_realtime_model(
        VoiceSettings(realtime_model="gemini/gemini-4-live-extended-thinking")
    )
    assert model_ext.profile["google_thinking_always_enabled"] is True
    assert model_ext.profile["async_tool_call_mode"] == "always"


@pytest.mark.asyncio
async def test_front_desk_desktop_tools_return_inline_jpeg_when_profile_supports_it():
    from types import SimpleNamespace
    from pydantic_ai.messages import BinaryContent, ToolReturn
    from suzent.desktop.elements import CaptureRegion, DesktopFrame
    from suzent.voice.realtime import build_front_desk_agent

    frame = DesktopFrame(
        seq=1,
        jpeg=b"\xff\xd8\xff\xe0fakejpeg",
        region=CaptureRegion(0, 0, 800, 600, 800, 600),
        captured_at=1.0,
    )

    class _FakeDesktop:
        chat_id = "c1"

        def denial_reason(self, **_kw):
            return None

        async def execute_lines(self, lines, **_kw):
            return f"ok: ran {len(lines)}"

        async def capture_post_action_state(self):
            return frame, None, '[App] #1 button "Play" @400,300'

        async def observe_for_planner(self, **_kw):
            return frame, None, '[App] #1 button "Play" @400,300'

    router = SimpleNamespace(
        chat_id="c1",
        delegate=lambda req: req,
        cancel_task=lambda: "cancelled",
    )
    pushed_frames = []
    recorded_frames = []

    sharing = False
    agent_inline = build_front_desk_agent(
        router,
        _FakeDesktop(),
        on_desktop_frame=lambda f: pushed_frames.append(f),
        desktop_enabled=lambda: True,
        tool_returns_jpeg=True,
        share_frames=lambda: sharing,
        on_frame_recorded=lambda f: recorded_frames.append(f),
    )
    act_fn = agent_inline._function_toolset.tools["desktop_act"].function
    look_fn = agent_inline._function_toolset.tools["desktop_look"].function

    assert await act_fn(lines=['open "Firefox"']) == "ok: ran 1"
    assert isinstance(await look_fn(), str)
    assert not recorded_frames and not pushed_frames
    sharing = True
    act_res = await act_fn(lines=['click @"Play"'])
    assert isinstance(act_res, ToolReturn)
    assert "ok: ran 1" in act_res.return_value
    assert '#1 button "Play"' in act_res.return_value
    assert len(act_res.content) == 1
    assert isinstance(act_res.content[0], BinaryContent)
    assert act_res.content[0].media_type == "image/jpeg"
    assert act_res.content[0].data == frame.jpeg
    # Should NOT double-send over send_realtime_input when returned inline in FunctionResponse.parts
    assert pushed_frames == []
    assert recorded_frames == [frame]

    look_res = await look_fn()
    assert isinstance(look_res, ToolReturn)
    assert look_res.content[0].data == frame.jpeg
    assert len(recorded_frames) == 2


async def test_voice_screen_watch_requires_explicit_boolean() -> None:
    from unittest.mock import AsyncMock

    from suzent.voice.realtime import VoiceBridge

    ws = AsyncMock()
    ws.receive.side_effect = [
        {
            "type": "websocket.receive",
            "text": '{"type":"screen_watch","enabled":"false"}',
        },
        {"type": "websocket.disconnect"},
    ]
    desktop = AsyncMock()
    bridge = VoiceBridge(
        ws, "voice-test", desktop=desktop, desktop_enabled=lambda: True
    )
    await bridge._mic_loop(AsyncMock())
    desktop.capture_watch_frame.assert_not_called()
    ws.send_json.assert_awaited_once_with({"type": "screen_watch", "enabled": False})


async def test_dashscope_sends_only_shared_frames_after_audio() -> None:
    import base64
    import json
    from io import BytesIO
    from unittest.mock import AsyncMock, Mock

    from PIL import Image
    from pydantic_ai.messages import BinaryAudio, BinaryImage

    from suzent.voice.dashscope import DashScopeRealtimeConnection
    from suzent.voice.realtime import VoiceBridge

    ws = AsyncMock()
    connection = DashScopeRealtimeConnection(ws)
    bridge = VoiceBridge(
        AsyncMock(),
        "voice-test",
        model_id="dashscope/qwen3.5-omni-plus-realtime",
        desktop_enabled=lambda: True,
    )
    connection.share_frames = bridge._share_frames
    data = BytesIO()
    Image.effect_noise((2000, 1200), 100).save(data, "JPEG", quality=95)
    frame = BinaryImage(data=data.getvalue(), media_type="image/jpeg")
    audio = BinaryAudio(data=bytes(640), media_type="audio/pcm")
    bridge._screen_watch_enabled = True
    await connection.send(frame)
    ws.send.assert_not_called()
    await connection.send(audio)
    await bridge._set_screen_watch(AsyncMock(), enabled=False)
    await connection.send(frame)
    assert ws.send.await_count == 1
    bridge._screen_watch_enabled = True
    await connection.send(BinaryImage(data=b"invalid", media_type="image/jpeg"))
    await connection.send(frame)
    await connection.send(frame)
    first, second = [json.loads(call.args[0]) for call in ws.send.await_args_list]
    assert first["type"] == "input_audio_buffer.append"
    assert second["type"] == "input_image_buffer.append"
    assert len(second["image"]) <= 256_000
    with Image.open(BytesIO(base64.b64decode(second["image"], validate=True))) as image:
        assert image.format == "JPEG" and image.height <= 1080
    connection._next_frame_at = 0
    connection.share_frames = Mock(side_effect=[True, False])
    await connection.send(frame)
    assert ws.send.await_count == 2
    connection.share_frames = bridge._share_frames
    connection._ws = AsyncMock()
    await connection.send(frame)
    connection._ws.send.assert_not_called()


def test_realtime_options_say_which_models_stream_captions(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.get_configured_provider_ids",
        lambda: {"openai", "gemini", "xai"},
    )
    live = {o["id"]: o["live_captions"] for o in list_realtime_options()}
    assert live["gemini/gemini-2.5-flash-native-audio-latest"] is True
    assert live["gemini/gemini-3.1-flash-live-preview"] is False
    assert live["openai/gpt-realtime"] is None  # never measured: no claim


def test_realtime_options_come_from_configured_providers_capabilities(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.get_configured_provider_ids",
        lambda: {"gemini", "google", "anthropic"},
    )
    ids = [o["id"] for o in list_realtime_options()]
    assert ids[0] == "gemini/gemini-3.8-live"  # the provider default leads
    assert "gemini/gemini-3.1-flash-live-preview" in ids
    assert all(i.startswith("gemini/") for i in ids)
    # Live models without realtime endpoint data are not offered.
    assert "gemini/gemini-2.5-flash" not in ids


def test_realtime_options_include_models_found_only_in_capability_data(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.get_configured_provider_ids", lambda: {"xai"}
    )
    ids = {o["id"] for o in list_realtime_options()}
    assert {"xai/grok-voice-latest", "xai/grok-voice-3.0"} <= ids
    monkeypatch.setattr("suzent.voice.realtime.resolve_api_key", lambda _p: "key")
    _id, model = resolve_realtime_model(
        VoiceSettings(realtime_model="openai/gpt-realtime-mini")
    )
    assert model.model_name == "gpt-realtime-mini"


def test_dashscope_realtime_uses_qwen_omni_over_the_openai_protocol(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.get_configured_provider_ids", lambda: {"dashscope"}
    )
    ids = [o["id"] for o in list_realtime_options()]
    assert ids[0] == "dashscope/qwen3.5-omni-flash-realtime"
    assert "dashscope/qwen3.5-omni-plus-realtime" in ids
    # No function calling, so it could never hand work to Suzent.
    assert "dashscope/qwen3-omni-flash-realtime" not in ids

    monkeypatch.setattr(
        "suzent.voice.realtime.resolve_api_key",
        lambda provider: "key" if provider == "dashscope" else None,
    )
    model_id, model = resolve_realtime_model(VoiceSettings(realtime_voice="Ethan"))
    assert model_id == "dashscope/qwen3.5-omni-flash-realtime"
    from unittest.mock import AsyncMock

    from suzent.voice.dashscope import (
        DashScopeRealtimeConnection,
        DashScopeRealtimeModel,
    )

    assert isinstance(model, DashScopeRealtimeModel)
    assert model._realtime_url().startswith(
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3.5-omni-flash-realtime"
    )
    assert model.profile["audio_input_sample_rate"] == 16000
    assert model.profile["supports_output_truncation"] is False
    session = model._session_config("hi", None, model_settings=None)
    model.share_frames = lambda: True
    connection = model._build_connection(
        AsyncMock(),
        dial=AsyncMock(),
        settings={},
        session_config=session,
        server_model=None,
        model_name_getter=lambda: None,
    )
    assert isinstance(connection, DashScopeRealtimeConnection)
    assert connection.share_frames is model.share_frames
    assert session["audio"]["input"]["format"]["rate"] == 16000
    assert session["audio"]["input"]["transcription"] == {
        "model": "qwen3-asr-flash-realtime"
    }
    assert session["audio"]["output"]["voice"] == "Ethan"
    assert model.settings["reconnect"]["max_attempts"] == 3


def test_dashscope_realtime_honors_custom_base_url(monkeypatch):
    monkeypatch.setattr(
        "suzent.voice.realtime.resolve_api_key",
        lambda provider: "key" if provider == "dashscope" else None,
    )
    monkeypatch.setattr(
        "suzent.voice.realtime._resolve_provider_base_url",
        lambda provider: (
            "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/"
            if provider == "dashscope"
            else ""
        ),
    )
    _mid, model = resolve_realtime_model(
        VoiceSettings(realtime_model="dashscope/qwen3.5-omni-plus-realtime")
    )
    assert model._realtime_url() == (
        "wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen3.5-omni-plus-realtime"
    )


@pytest.mark.asyncio
async def test_dashscope_normalizes_active_response_error_without_code_or_event_id():
    import json
    from unittest.mock import AsyncMock

    from suzent.voice.dashscope import DashScopeRealtimeConnection

    ws = AsyncMock()
    connection = DashScopeRealtimeConnection(ws)
    # Simulate an unstarted response.create overtaken by server VAD before response.created.
    connection._response_active = True
    connection._response_started = False
    connection._response_request_inputs = (4,)
    connection._response_request_answers = (4,)
    raw = json.dumps(
        {
            "event_id": "event_server_1",
            "type": "error",
            "error": {
                "type": "invalid_request_error",
                "message": "Conversation already has an active response",
            },
        }
    )
    frame = await connection._decode_frame(raw)
    # Handled via retry deferral rather than surfacing a spurious session error.
    assert frame.frame() == []
    assert connection._pending_response is True
    assert connection._deferred_response_inputs == [4]


def test_realtime_options_empty_without_configured_providers(monkeypatch):
    monkeypatch.setattr("suzent.voice.realtime.get_configured_provider_ids", set)
    assert list_realtime_options() == []


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("<noise> 你好 世界 ", "你好世界"),
        ("今天天气怎么样?", "今天天气怎么样？"),
        ("我想,查一下", "我想，查一下"),
        # Gemini 3.1 output, measured 2026-10-23.
        ("明天伦敦天气怎么样 ? 要不要带伞 ?", "明天伦敦天气怎么样？要不要带伞？"),
        ("Python 3. 8", "Python 3. 8"),
        ("版本 3.8 发布", "版本 3.8 发布"),
        ("好的, OK", "好的，OK"),
        # Not sentence punctuation: emoticons, ellipses, times.
        ("你好 :)", "你好 :)"),
        ("好的...", "好的..."),
        ("时间 10:30", "时间 10:30"),
        ("hello  world", "hello world"),
        ("<unk>", ""),
    ],
)
def test_normalize_transcript(raw, clean):
    assert normalize_transcript(raw) == clean


def test_startup_context_keeps_recent_visible_turns_only():
    rows = [
        {"role": "user", "content": "first"},
        {"role": "tool", "content": "secret tool output"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": ""},
        "garbage",
    ]
    context = build_startup_context(rows)
    assert context.startswith("[BACKEND]")
    assert "user: first\nassistant: reply" in context
    assert "secret" not in context
    assert build_startup_context([]) == ""
    assert build_startup_context(None) == ""


def test_startup_context_is_bounded_and_keeps_newest():
    rows = [{"role": "user", "content": f"msg{i} " + "x" * 2000} for i in range(50)]
    context = build_startup_context(rows)
    assert len(context) < 13_000
    assert "msg49" in context and "msg0 " not in context
