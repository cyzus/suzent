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
        realtime_model="openai/gpt-realtime", realtime_voice="alloy"
    )
    assert settings.realtime_model == "openai/gpt-realtime"
    with pytest.raises(ValidationError):
        VoiceSettings(realtime_model="x" * 201)
    with pytest.raises(ValidationError):
        VoiceSettings(realtime_language="x" * 41)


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

    agent_inline = build_front_desk_agent(
        router,
        _FakeDesktop(),
        on_desktop_frame=lambda f: pushed_frames.append(f),
        desktop_enabled=lambda: True,
        tool_returns_jpeg=True,
        on_frame_recorded=lambda f: recorded_frames.append(f),
    )
    act_fn = agent_inline._function_toolset.tools["desktop_act"].function
    look_fn = agent_inline._function_toolset.tools["desktop_look"].function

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
    assert model._realtime_url().startswith(
        "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3.5-omni-flash-realtime"
    )
    assert model.profile["audio_input_sample_rate"] == 16000
    assert model.profile["supports_output_truncation"] is False
    session = model._session_config("hi", None, model_settings=None)
    assert session["audio"]["input"]["format"]["rate"] == 16000
    assert session["audio"]["input"]["transcription"] == {
        "model": "qwen3-asr-flash-realtime"
    }
    assert session["audio"]["output"]["voice"] == "Ethan"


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
