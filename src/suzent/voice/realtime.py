"""Realtime voice model selection, front-desk agent, and WebSocket bridge."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
import weakref
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone
from typing import Any

import anyio
from pydantic_ai import Agent
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    BinaryContent,
    BinaryImage,
    PartEndEvent,
    SpeechPart,
    ToolReturn,
)
from pydantic_ai.realtime import (
    RealtimeInputSpeechEndEvent,
    RealtimeInputSpeechStartEvent,
    RealtimeOutputSpeechEndEvent,
    RealtimeResponseInterruptedEvent,
    RealtimeSessionErrorEvent,
    RealtimeSessionReconnectEvent,
    RealtimeTurnCompleteEvent,
)
from pydantic_ai.realtime.model import RealtimeModel
from starlette.websockets import WebSocket, WebSocketDisconnect

from suzent.core.model_registry import get_model_registry
from suzent.core.providers.helpers import get_configured_provider_ids, resolve_api_key
from suzent.desktop import (
    DesktopFrame,
    DesktopSession,
    DesktopUnavailableError,
    evict_desktop_session,
    frame_has_visual_change,
    get_or_create_desktop_session,
)
from suzent.logger import get_logger
from suzent.tools.desktop_overlay import (
    downsample_luma_grid,
    emit_desktop_overlay,
    fire_desktop_overlay,
)
from suzent.voice.handoff import HandoffRouter
from suzent.voice.settings import VoiceSettings, get_voice_settings

logger = get_logger(__name__)

# Providers pydantic-ai has a realtime adapter for, in auto-selection order.
_REALTIME_PROVIDERS = ("openai", "gemini", "xai", "dashscope")
_REALTIME_ENDPOINT = "/v1/realtime"

_DEFAULT_MODELS = {
    "openai": "openai/gpt-realtime",
    # Measured 2026-10-23 with Chinese speech: simplified text with punctuation,
    # one tool call per request, TurnComplete events, ~1.4s to the transcript.
    "gemini": "gemini/gemini-3.8-live",
    "xai": "xai/grok-voice-latest",
    "dashscope": "dashscope/qwen3.5-omni-flash-realtime",
}

# Qwen-Omni realtime speaks the OpenAI GA protocol, checked live 2026-10-26:
# session.update, text items, tools, and function_call_output all work as-is.
# It hears only 16 kHz PCM, ignores OpenAI's transcription models, and accepts
# conversation.item.truncate without ever applying it.
_DASHSCOPE_TRANSCRIPTION_MODEL = "qwen3-asr-flash-realtime"
_DASHSCOPE_PROFILE = {
    "audio_input_sample_rate": 16000,
    "supports_output_truncation": False,
}
# Recover from transient WebSocket drops (proxy flaps, keepalive timeouts,
# server duration caps) by re-dialing and replaying finalized turns.
_DEFAULT_RECONNECT_POLICY: dict[str, Any] = {
    "max_attempts": 3,
    "base_delay": 0.5,
    "max_delay": 5.0,
}


def _resolve_provider_base_url(provider_id: str) -> str:
    """Resolve a provider's configured base URL, honoring user overrides."""
    from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID

    spec = PROVIDER_REGISTRY_BY_ID.get(provider_id)
    if spec is not None:
        for field in spec.fields:
            env_key = field.get("key", "")
            if not env_key.endswith("BASE_URL"):
                continue
            try:
                from suzent.core.secrets import get_secret_manager

                val = get_secret_manager().get(env_key)
                if val:
                    return str(val).strip()
            except Exception:
                pass
            val = os.environ.get(env_key)
            if val:
                return val.strip()
        return (spec.base_url or "").strip()
    return ""


# Whether a model streams the user's words while they speak ("live captions").
# Measured with real audio: Gemini 2.5 native audio emits one update per word;
# the Gemini 3.x live models emit the whole sentence once, after speech ends.
# Models absent here have not been measured, so the UI claims nothing about them.
_LIVE_CAPTIONS: dict[str, bool] = {
    "gemini/gemini-2.5-flash-native-audio-latest": True,
    "gemini/gemini-3.1-flash-live-preview": False,
    "gemini/gemini-3.8-live": False,
    "gemini/gemini-4-live": False,
}

# pydantic-ai 2.68 matches Gemini 3.8 Live by literal `gemini-3.8-live*` prefix;
# newer `gemini-4*-live*` models share the 3.8+ Live wire contract (`NON_BLOCKING`
# default tool declarations, `FunctionResponse.parts` image support, speech cut-off
# lifecycle, and `INTERRUPT` async scheduling) and fall silent after tool calls if
# left on the generic fallback profile.
_GEMINI_4_PLUS_LIVE_RE = re.compile(
    r"^gemini-(?:[4-9]|\d{2,})(?:[.-]|$).*\blive\b", re.IGNORECASE
)


def _resolve_google_realtime_profile(model_name: str) -> Any | None:
    """Return an explicit ``GoogleRealtimeModelProfile`` for Gemini 4+ Live models."""
    bare = model_name.rsplit("/", 1)[-1].strip().lower()
    if bare.startswith(
        (
            "gemini-2.5",
            "gemini-live-2.5",
            "gemini-3.1-flash-live",
            "gemini-3.8-live",
            "gemini-robotics-er",
        )
    ):
        return None
    if not _GEMINI_4_PLUS_LIVE_RE.match(bare):
        return None
    from pydantic_ai.providers.google import google_realtime_model_profile

    template = (
        "gemini-3.8-live-extended-thinking"
        if "extended-thinking" in bare
        else "gemini-3.8-live"
    )
    return google_realtime_model_profile(template)


class RealtimeVoiceError(RuntimeError):
    code = "session_error"


class NoRealtimeModel(RealtimeVoiceError):
    code = "no_model"


class MissingApiKey(RealtimeVoiceError):
    code = "no_api_key"


class UnsupportedProvider(RealtimeVoiceError):
    code = "unsupported_provider"


def _supports_realtime(model_id: str) -> bool:
    caps = get_model_registry().get_capabilities(model_id)
    return caps is not None and _REALTIME_ENDPOINT in caps.supported_endpoints


def list_realtime_options() -> list[dict[str, Any]]:
    """Realtime-capable models on configured providers, like the vision role."""
    configured = get_configured_provider_ids()
    providers = [p for p in _REALTIME_PROVIDERS if p in configured]
    models = [
        model_id
        for model_id in get_model_registry()._capabilities
        if model_id.partition("/")[0] in providers and _supports_realtime(model_id)
    ]
    # Grouped by provider, each provider's default first.
    models.sort(
        key=lambda m: (
            providers.index(m.partition("/")[0]),
            m not in _DEFAULT_MODELS.values(),
            m,
        )
    )
    return [
        {
            "id": model_id,
            "label": model_id,
            "configured": True,
            "live_captions": _LIVE_CAPTIONS.get(model_id),
        }
        for model_id in models
    ]


def resolve_default_realtime_model() -> str:
    """Return the provider/model ID chosen when ``realtime_model`` is empty ('Auto')."""
    for provider in _REALTIME_PROVIDERS:
        if resolve_api_key(provider):
            return _DEFAULT_MODELS[provider]
    return ""


def resolve_realtime_model(settings: VoiceSettings) -> tuple[str, RealtimeModel]:
    model_id = settings.realtime_model.strip() or resolve_default_realtime_model()
    if not model_id:
        raise NoRealtimeModel(
            "Configure an OpenAI, Gemini, xAI, or DashScope API key first."
        )

    try:
        provider_id, model_name = model_id.split("/", 1)
    except ValueError as exc:
        raise UnsupportedProvider(
            "Realtime model IDs must use provider/model format."
        ) from exc
    if provider_id not in _REALTIME_PROVIDERS:
        raise UnsupportedProvider(
            f"Realtime voice does not support provider '{provider_id}'."
        )
    if not _supports_realtime(model_id):
        raise UnsupportedProvider(f"Unsupported realtime model '{model_id}'.")

    api_key = resolve_api_key(provider_id)
    if not api_key:
        raise MissingApiKey(f"No API key is configured for {provider_id}.")

    model_settings: Any = {
        "input_transcription_model": "auto",
        "reconnect": dict(_DEFAULT_RECONNECT_POLICY),
    }
    voice = settings.realtime_voice.strip()
    if voice:
        voice_key = {
            "openai": "openai_voice",
            "gemini": "google_voice",
            "xai": "xai_voice",
            "dashscope": "openai_voice",
        }[provider_id]
        if provider_id == "openai" and voice.startswith("voice_"):
            from openai.types.realtime.realtime_audio_config_output import VoiceID

            model_settings[voice_key] = VoiceID(id=voice)
        else:
            model_settings[voice_key] = voice
    if provider_id == "openai" and settings.realtime_speed != 1.0:
        model_settings["openai_output_speed"] = settings.realtime_speed
    language = settings.realtime_language.strip()
    if language and provider_id == "gemini":
        model_settings["google_transcription_language_codes"] = [language]
    sensitivity = settings.realtime_start_sensitivity
    if provider_id == "gemini":
        if sensitivity != "auto":
            model_settings["google_vad"] = {"start_sensitivity": sensitivity}
        # Retain live screen frames sent between speech bursts and enable sliding-window
        # context compression so audio+video sessions stay open past Gemini's 2-min cap.
        model_settings["google_turn_coverage"] = "all_video"
        model_settings["google_context_compression"] = {}

    # Provider SDKs are optional extras; import only the one in use.
    if provider_id == "openai":
        from pydantic_ai.providers.openai import OpenAIProvider
        from pydantic_ai.realtime.openai import OpenAIRealtimeModel

        model = OpenAIRealtimeModel(
            model_name,
            provider=OpenAIProvider(api_key=api_key),
            settings=model_settings,
        )
    elif provider_id == "gemini":
        from pydantic_ai.providers.google import GoogleProvider
        from pydantic_ai.realtime.google import GoogleRealtimeModel

        model = GoogleRealtimeModel(
            model_name,
            provider=GoogleProvider(api_key=api_key),
            settings=model_settings,
            profile=_resolve_google_realtime_profile(model_name),
        )
    elif provider_id == "dashscope":
        from pydantic_ai.providers.openai import OpenAIProvider

        from suzent.voice.dashscope import DashScopeRealtimeModel

        chat_base = _resolve_provider_base_url("dashscope").rstrip("/")
        model_settings["input_transcription_model"] = _DASHSCOPE_TRANSCRIPTION_MODEL
        model = DashScopeRealtimeModel(
            model_name,
            provider=OpenAIProvider(
                base_url=chat_base.replace("/compatible-mode/v1", "/api-ws/v1"),
                api_key=api_key,
            ),
            settings=model_settings,
            profile=_DASHSCOPE_PROFILE,
        )
    else:
        from pydantic_ai.providers.xai import XaiProvider
        from pydantic_ai.realtime.xai import XaiRealtimeModel

        model = XaiRealtimeModel(
            model_name,
            provider=XaiProvider(api_key=api_key),
            settings=model_settings,
        )
    return model_id, model


_FRONT_DESK_HEADER = """You are the live spoken and visual interface of Suzent (unified with the Suzent \
agent in the chat window).

- Speak in the user's language (Simplified Chinese when they speak Chinese), briefly and naturally.
- TOOL-FIRST: Emit tool calls (`desktop_act`, `desktop_look`, `delegate`, `task_status`, `set_commentary`, `end_call`) \
BEFORE speaking so VAD never cuts off the tool call; give a brief spoken acknowledgement right after.
"""

_FRONT_DESK_DESKTOP_SECTION = """- Live vision: Screen frames stream automatically only while screen watch is on; \
otherwise call `desktop_look` before describing the screen (never guess).
- Desktop control: Batch 1–12 predictable UI steps in `desktop_act` (pass `app="App Name"` when targeting an app); \
use `desktop_find`, `desktop_check`, or `desktop_windows` as needed. For multi-turn loops or gameplay \
(e.g. playing a game), call `delegate` immediately so main Suzent runs the fast planner loop while you stay on voice.
- Verification: `"ok:"` only means input was sent. Check any available post-action frame, `[Updated window: ...]`, \
and `[NO_CHANGE]` / `[REPEAT_WARNING]` / `[WARN]`: on `[NO_CHANGE]` or unfinished state, try an alternative \
control/shortcut (or `desktop_check`); never repeat an ineffective action more than twice.
- Confirmation gate: On `confirmation_required`, ask the user out loud first; pass `confirmed_by_user=True` \
only after an explicit spoken yes in a new turn.
"""

_FRONT_DESK_DELEGATE_FOOTER = """- Unified capabilities (`delegate`): Main Suzent has web search, live \
weather/news, memory & Obsidian notes, calendar/email, browser DOM, files, shell, and code execution. \
Never claim you lack access; call `delegate` immediately on turn 1 with the full request and acknowledge crisply.
- Reply promptly to spoken user turns (even over background media); stay silent only for `[BACKEND]` lines or noise.
- Background awareness & commentary: Answer status/strategy questions ("what did you do?", "why that move?") \
from `[BACKEND]` `Plan:`/`Action:`/`Result:` updates or `task_status` (never guess or repeat stale info). \
Call `set_commentary(True)` when asked for continuous play-by-play explanation, and `set_commentary(False)` to stop.
- Call `delegate` again for a revised goal, never for a status question (use `task_status`). \
Call `cancel_task` only when explicitly asked to stop the task.
- On `<system>` completion or live commentary prompts, speak 1–3 short natural sentences (no code, URLs, or long lists)."""

FRONT_DESK_BASE_INSTRUCTIONS = _FRONT_DESK_HEADER + _FRONT_DESK_DELEGATE_FOOTER
FRONT_DESK_INSTRUCTIONS = (
    _FRONT_DESK_HEADER + _FRONT_DESK_DESKTOP_SECTION + _FRONT_DESK_DELEGATE_FOOTER
)


def is_desktop_plugin_enabled() -> bool:
    """Return True only when the opt-in ``desktop`` plugin is enabled in ``PluginManager``."""
    try:
        from suzent.plugins.manager import get_plugin_manager

        record = get_plugin_manager().resolve("desktop")
        if record is not None:
            return bool(record.enabled)
    except Exception:
        pass
    return False


# Short enough that turning the plugin off stops screen watching within a second.
_DESKTOP_RECHECK_SECONDS = 1.0


def _rechecked_at_most_every(
    check: Callable[[], bool], seconds: float = _DESKTOP_RECHECK_SECONDS
) -> Callable[[], bool]:
    """*check*, answered from its last result for *seconds* after each call.

    A voice call asks whether the desktop plugin is on for every transcript
    delta and overlay beat. Each answer rediscovers every plugin on disk and in
    installed packages, about 30 ms on the event loop, which at a dozen deltas
    a second starved the loop for seconds at a time.
    """
    checked_at = -seconds
    answer = False

    def recently_checked() -> bool:
        nonlocal checked_at, answer
        now = time.monotonic()
        if now - checked_at >= seconds:
            answer = check()
            checked_at = now
        return answer

    return recently_checked


_END_CALL_ACK = (
    "ending_call: The voice call will hang up automatically right after your "
    "goodbye finishes playing. Say one brief, natural farewell now with no "
    "follow-up questions. Any delegated background task will keep running."
)


def build_front_desk_agent(
    router: HandoffRouter,
    desktop: DesktopSession | None = None,
    on_desktop_action: Callable[[str], Any] | None = None,
    on_desktop_frame: Callable[[bytes], Any] | None = None,
    *,
    desktop_enabled: Callable[[], bool] = is_desktop_plugin_enabled,
    tool_returns_jpeg: bool = False,
    share_frames: Callable[[], bool] = lambda: False,
    on_frame_recorded: Callable[[DesktopFrame], Any] | None = None,
    on_desktop_log: Callable[[str], Any] | None = None,
    voice_instructions: str = "",
    on_end_call: Callable[[], Any] | None = None,
) -> Agent:
    can_expose_desktop = desktop is not None and bool(desktop_enabled())
    instructions = (
        FRONT_DESK_INSTRUCTIONS if can_expose_desktop else FRONT_DESK_BASE_INSTRUCTIONS
    )
    style = voice_instructions.strip()
    if style:
        instructions = (
            f"{instructions}\n"
            "- User voice style preference (follow for tone, pacing, accent, and delivery "
            f"while keeping all tool and safety rules above): {style}"
        )
    agent = Agent(instructions=instructions)

    async def delegate(request: str) -> str:
        """Hand coding, file, web, memory, or multi-step work to Suzent in the chat window.

        Args:
            request: The user's request, restated clearly and completely.
        """
        owner = getattr(desktop, "reactive_owner", None)
        result = await router.delegate(request)
        # Only interrupt an accepted revision, never a duplicate or a replacement run.
        if (
            result.startswith("steered:")
            and desktop is not None
            and owner is not None
            and desktop.reactive_owner is owner
        ):
            desktop.request_abort("Goal revised by voice")
        return result

    async def cancel_task() -> str:
        """Stop the task Suzent is currently working on."""
        active = getattr(desktop, "reactive_owner", None) is not None
        if desktop is not None and hasattr(desktop, "request_abort"):
            desktop.request_abort("Stopped by voice request")
        result = await router.cancel_task()
        if active and result.startswith("nothing_running:"):
            return "cancelled: the desktop task was asked to stop."
        return result

    async def task_status() -> str:
        """Inspect Suzent's running background task state, recent reasoning plans, and executed tool steps."""
        fn = getattr(router, "describe_status", None)
        res = fn() if callable(fn) else "state: unknown"
        status = await res if hasattr(res, "__await__") else str(res)
        live = getattr(desktop, "reactive_status", "")
        return f"{status}\ndesktop: {live}" if live else status

    async def set_commentary(enabled: bool) -> str:
        """Enable or disable continuous spoken play-by-play commentary while Suzent works in the background."""
        fn = getattr(router, "set_commentary", None)
        if callable(fn):
            res = fn(enabled)
            return await res if hasattr(res, "__await__") else str(res)
        return f"commentary_{'on' if enabled else 'off'}"

    async def end_call() -> str:
        """End the live voice call only when the user explicitly asks to hang up, not on acknowledgements or pauses. Delegated background tasks keep running."""
        if on_end_call is not None:
            res = on_end_call()
            if hasattr(res, "__await__"):
                res = await res
            if isinstance(res, str) and res:
                return res
        return _END_CALL_ACK

    agent.tool_plain(delegate)
    agent.tool_plain(cancel_task)
    agent.tool_plain(task_status)
    agent.tool_plain(set_commentary)
    agent.tool_plain(end_call)

    if can_expose_desktop:
        assert desktop is not None
        from suzent.desktop.session import (
            redact_sensitive_text,
            resolve_chat_desktop_denial,
        )

        def _voice_desktop_denial(
            action: str, args: dict[str, Any] | None = None
        ) -> str | None:
            if not desktop_enabled():
                return "Desktop plugin is disabled."
            if hasattr(desktop, "denial_reason"):
                reason = desktop.denial_reason(action=action, args=args)
                if reason:
                    return str(reason)
            cid = getattr(desktop, "chat_id", None) or getattr(router, "chat_id", None)
            return resolve_chat_desktop_denial(cid, action=action, args=args)

        async def _deliver_tool_frame(
            text_out: str, frame: DesktopFrame | None
        ) -> str | ToolReturn:
            if frame is None or not frame.jpeg or not share_frames():
                return text_out
            if tool_returns_jpeg:
                if on_frame_recorded is not None:
                    cb_rec = on_frame_recorded(frame)
                    if hasattr(cb_rec, "__await__"):
                        await cb_rec
                return ToolReturn(
                    return_value=text_out,
                    content=[BinaryContent(data=frame.jpeg, media_type="image/jpeg")],
                )
            if on_desktop_frame is not None:
                cb_frame = on_desktop_frame(frame)
                if hasattr(cb_frame, "__await__"):
                    await cb_frame
            return text_out

        async def desktop_act(
            lines: list[str],
            app: str | None = None,
            confirmed_by_user: bool = False,
        ) -> str | ToolReturn:
            """Run 1-12 desktop UI commands via semantic @"target" names (or #N from desktop_find; never raw coords).

            Syntax:
            - open "App or URL" | focus "App"
            - click @"button" | right @"item" | hover @"item" | drag @"from" @"to"
            - double @"第二首歌" (use `double` to play tracks/files; keep exact titles or ordinals)
            - click @"底部播放进度条约 30% 处" (sliders/canvas controls work via visual description)
            - type @"input" "text" (auto-focuses & replaces; `type "text"` appends; never use ctrl+l on page inputs)
            - press enter|ctrl+a|space|escape | scroll [@"area"] down|up 4 | wait 300
            """
            denial = _voice_desktop_denial(
                "act", {"action": "act", "lines": lines, "app": app}
            )
            if denial:
                return f"denied: {denial}"
            if on_desktop_action is not None and lines:
                preview = " → ".join(
                    redact_sensitive_text(str(x).strip()) for x in lines[:2]
                )
                if len(lines) > 2:
                    preview += f" (+{len(lines) - 2})"
                res_cb = on_desktop_action(preview[:72])
                if hasattr(res_cb, "__await__"):
                    await res_cb
            out = await desktop.execute_lines(
                lines,
                app=app,
                allow_raw_coords=False,
                confirmed_by_user=confirmed_by_user,
            )
            if on_desktop_action is not None:
                short_status = redact_sensitive_text(out.splitlines()[0][:72])
                try:
                    res_cb2 = on_desktop_action(short_status, is_start=False)  # type: ignore[call-arg]
                except TypeError:
                    res_cb2 = on_desktop_action(short_status)
                if hasattr(res_cb2, "__await__"):
                    await res_cb2
            if on_desktop_log is not None and lines:
                cmd_sum = "; ".join(
                    redact_sensitive_text(str(x).strip()) for x in lines[:4]
                )
                if len(lines) > 4:
                    cmd_sum += f" (+{len(lines) - 4})"
                res_ln = redact_sensitive_text(
                    (out.splitlines()[0] if out else "")[:120]
                )
                on_desktop_log(f"desktop_act({cmd_sum}) -> {res_ln}")
            if not share_frames():
                return out
            post_frame: DesktopFrame | None = None
            first_ln = out.splitlines()[0] if out else ""
            if first_ln.startswith(("ok:", "completed [")) and hasattr(
                desktop, "capture_post_action_state"
            ):
                try:
                    (
                        post_frame,
                        _post_table,
                        post_summary,
                    ) = await desktop.capture_post_action_state()
                    if post_summary:
                        out = f"{out}\n{post_summary}"
                except Exception as exc:
                    logger.debug("Post-action frame refresh skipped: {}", exc)
            return await _deliver_tool_frame(out, post_frame)

        async def desktop_find(target: str, app: str | None = None) -> str:
            """Locate a UI element on screen by description and return its #N ref and @x,y grid position."""
            denial = _voice_desktop_denial(
                "find", {"action": "find", "target": target, "app": app}
            )
            if denial:
                return json.dumps(
                    {
                        "ok": False,
                        "found": False,
                        "denied": True,
                        "error": f"denied: {denial}",
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            res = await desktop.find_target(target, app=app)
            if on_desktop_log is not None:
                safe_t = redact_sensitive_text(str(target)[:60])
                on_desktop_log(
                    f"desktop_find({safe_t!r}) -> found={bool(res.get('found'))} ref={res.get('ref', '-')}"
                )
            return json.dumps(res, ensure_ascii=False, separators=(",", ":"))

        async def desktop_windows() -> str:
            """List currently open desktop application windows."""
            denial = _voice_desktop_denial("windows", {"action": "windows"})
            if denial:
                return f"denied: {denial}"
            try:
                return await desktop.list_windows_text()
            except DesktopUnavailableError as exc:
                return f"desktop_unavailable: {exc}"
            except Exception as exc:
                return f"error: {exc}"

        async def desktop_look(app: str | None = None) -> str | ToolReturn:
            """Read active window controls, with a screenshot only during screen sharing."""
            denial = _voice_desktop_denial("observe", {"action": "observe", "app": app})
            if denial:
                return f"denied: {denial}"
            try:
                frame, _table, text = await desktop.observe_for_planner(
                    app=app, include_screenshot=share_frames(), max_elements=50
                )
                if on_desktop_log is not None:
                    win_ln = next(
                        (
                            ln
                            for ln in text.splitlines()
                            if ln.startswith("Active window:")
                        ),
                        text.splitlines()[0] if text else "observed",
                    )
                    on_desktop_log(
                        f"desktop_look -> {redact_sensitive_text(win_ln[:120])}"
                    )
                return await _deliver_tool_frame(text, frame)
            except DesktopUnavailableError as exc:
                return f"desktop_unavailable: {exc}"
            except Exception as exc:
                return f"error: {exc}"

        async def desktop_check(question: str, app: str | None = None) -> str:
            """Verify a yes/no outcome question against the live screen (e.g. 'Is track 02 playing?')."""
            denial = _voice_desktop_denial(
                "observe", {"action": "check", "question": question, "app": app}
            )
            if denial:
                return json.dumps(
                    {"ok": False, "denied": True, "error": f"denied: {denial}"},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            try:
                res = await desktop.check_screen(question, app=app)
                if on_desktop_log is not None:
                    safe_q = redact_sensitive_text(str(question)[:60])
                    on_desktop_log(
                        f"desktop_check({safe_q!r}) -> result={res.get('result')}"
                    )
                return json.dumps(res, ensure_ascii=False, separators=(",", ":"))
            except DesktopUnavailableError as exc:
                return json.dumps(
                    {"ok": False, "error": f"desktop_unavailable: {exc}"},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            except Exception as exc:
                return json.dumps(
                    {"ok": False, "error": str(exc)},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )

        agent.tool_plain(desktop_act)
        agent.tool_plain(desktop_find)
        agent.tool_plain(desktop_windows)
        agent.tool_plain(desktop_look)
        agent.tool_plain(desktop_check)

    return agent


_NOISE = re.compile(r"<\s*(noise|unk|silence)\s*>", re.IGNORECASE)
_CJK = r"\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])")
_CJK_PUNCT = {",": "，", ".": "。", "?": "？", "!": "！", ":": "：", ";": "；"}
# Gemini 3.1 also spaces it off: "怎么样 ? 要不要".
# Only sentence punctuation: followed by space, CJK or the end, so "3.8",
# "你好:)" and "好的..." are left alone.
_ASCII_PUNCT_AFTER_CJK = re.compile(
    rf"(?<=[\u4e00-\u9fff])\s*([,.?!:;])(?=\s|[{_CJK}A-Za-z]|$)\s*"
)


def normalize_transcript(text: str) -> str:
    """Clean provider transcripts for display: noise tags, CJK spacing, punctuation."""
    text = _NOISE.sub("", text or "")
    text = _ASCII_PUNCT_AFTER_CJK.sub(lambda m: _CJK_PUNCT[m.group(1)], text)
    text = _CJK_GAP.sub("", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


_STARTUP_LIMIT = 12000


def build_startup_context(messages: list[Any] | None) -> str:
    """The recent conversation, so the front desk knows what the chat is about."""
    from suzent.core.system_reminder import strip_system_reminders

    lines: list[str] = []
    size = 0
    for row in reversed(messages or []):
        if not isinstance(row, dict) or row.get("role") not in {"user", "assistant"}:
            continue
        content = row.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        text = strip_system_reminders(content).strip()
        if not text:
            continue
        text = text[:1500] + ("…" if len(text) > 1500 else "")
        line = f"{row['role']}: {text}"
        if size + len(line) > _STARTUP_LIMIT:
            break
        lines.append(line)
        size += len(line)
    if not lines:
        return ""
    body = "\n".join(reversed(lines))
    return (
        "[BACKEND] The conversation so far in this chat, for context only. "
        f"Do not reply to it.\n{body}"
    )


_MAX_CONTROL_BYTES = 4096
# Graceful end_call drain and fallback timings (seconds).
_END_CALL_TIMEOUT = 12.0
_END_CALL_SILENT_TIMEOUT = 4.0
_END_CALL_TAIL_BUFFER = 0.5
_END_CALL_MAX_DRAIN = 8.0

SessionFactory = Callable[[], AbstractAsyncContextManager[Any]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _client_info(info: Any) -> dict[str, Any]:
    """Client diagnostics, reduced to a few short scalars before logging."""
    if not isinstance(info, dict):
        return {}
    clean: dict[str, Any] = {}
    for key, value in list(info.items())[:16]:
        if not isinstance(key, str) or len(key) > 40:
            continue
        if isinstance(value, str):
            clean[key] = value[:80]
        elif value is None or isinstance(value, (bool, int, float)):
            clean[key] = value
    return clean


def _cut_boundary(session: Any, bridge: "VoiceBridge") -> int:
    """Highest assistant part index that had started when the user cut in.

    The session knows which part is playing and which was last started even
    before any caption of it arrived (pydantic-ai private state; read
    defensively). The highest assistant index seen in captions backs it up.
    """

    def index(value: Any) -> int | None:
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    candidates = [bridge._max_assistant_index]
    candidates.append(index(getattr(session, "_audio_part_index", None)))
    # pydantic-ai 2.64 keeps each response under way, with the index of the
    # part it last started, in the session core.
    responses = getattr(getattr(session, "_core", None), "_open_responses", None)
    if isinstance(responses, dict):
        for response in list(responses.values()):
            candidates.append(index(getattr(response, "open_part_index", None)))
    return max(value for value in candidates if value is not None)


_ACTIVE_VOICE_BRIDGES: weakref.WeakSet[VoiceBridge] = weakref.WeakSet()


async def control_active_voice_overlays(action: str) -> int:
    """Apply an interactive overlay control ('stop' or 'close') across active live voice sessions."""
    count = 0
    for bridge in list(_ACTIVE_VOICE_BRIDGES):
        if bridge._stopping.is_set():
            continue
        await bridge.handle_overlay_control(action)
        count += 1
    return count


class VoiceBridge:
    """Bridge one browser WebSocket to one realtime session bound to one chat.

    Server -> client state is inferred from signals every provider produces
    (transcripts, audio, turn completion), not from speech start/end events
    some providers never send. Whether Suzent is working is a separate flag.
    """

    def __init__(
        self,
        websocket: WebSocket,
        chat_id: str,
        *,
        session_factory: SessionFactory | None = None,
        model_id: str | None = None,
        router_options: dict[str, Any] | None = None,
        persist: Callable[[list[dict[str, Any]]], Any] | None = None,
        startup_messages: list[Any] | None = None,
        desktop: DesktopSession | None = None,
        desktop_enabled: Callable[[], bool] | None = None,
        end_call_timeout: float = _END_CALL_TIMEOUT,
        end_call_silent_timeout: float = _END_CALL_SILENT_TIMEOUT,
        end_call_tail_buffer: float = _END_CALL_TAIL_BUFFER,
        end_call_max_drain: float = _END_CALL_MAX_DRAIN,
    ) -> None:
        self.websocket = websocket
        self.chat_id = chat_id
        self._send_lock = asyncio.Lock()
        self._stopping = asyncio.Event()
        self._session_factory = session_factory
        self._model_id = model_id
        self._session: Any = None
        self._key = uuid.uuid4().hex[:8]
        self._state: str | None = None
        self._texts: dict[str, str] = {}
        self._finals: set[str] = set()
        self._delta_lines: list[tuple[str, str]] = []
        # Set when the model cannot cancel a reply: its remaining audio is dropped
        # here instead, until the user speaks again or the turn ends.
        self._muted = False
        # Transcripts of a reply cut off by that mute are dropped for good, even
        # if they arrive after the mute lifted (Gemini finalizes them late).
        # Part indices are session-unique and increasing, so every assistant
        # part started before the cut is at or below this; replies started
        # after it are above. (A user part's index is not a usable boundary:
        # it is claimed lazily, after the reply to it may have started.)
        self._max_assistant_index = -1
        self._cut_upto = -1
        # Audio has arrived since the last turn end: a reply is in progress.
        self._replying = False
        self._persist = persist or self._persist_to_db
        self._startup_messages = startup_messages
        self._owns_explicit_desktop = desktop is not None
        self.desktop = desktop or get_or_create_desktop_session(chat_id)
        self._desktop_enabled: Callable[[], bool] = (
            desktop_enabled or _rechecked_at_most_every(is_desktop_plugin_enabled)
        )
        self._screen_watch_enabled = False
        self._screen_watch_app: str | None = None
        self._screen_watch_task: asyncio.Task[Any] | None = None
        self._last_sent_frame: DesktopFrame | None = None
        self._last_frame_sent_at: float = 0.0
        self._last_activity_at: float = time.monotonic()
        self._overlay_working: bool = False
        self._overlay_step: str | None = None
        self._overlay_shown: bool = False
        self._overlay_dismissed: bool = False
        self._mic_muted: bool = False
        self._latest_luma_grid: list[int] | None = None
        self._last_overlay_tr_at: float = 0.0
        self._overlay_heartbeat_interval: float = 20.0
        self.desktop_acted: bool = False
        self._last_desktop_act_at: float = 0.0
        self._ending_call: bool = False
        self._end_call_audio_seen: bool = False
        self._end_call_audio_event = asyncio.Event()
        self._end_call_turn_event = asyncio.Event()
        self._end_call_task: asyncio.Task[Any] | None = None
        self._playback_end_at: float = 0.0
        self._end_call_timeout = max(0.0, float(end_call_timeout))
        self._end_call_silent_timeout = max(0.0, float(end_call_silent_timeout))
        self._end_call_tail_buffer = max(0.0, float(end_call_tail_buffer))
        self._end_call_max_drain = max(0.0, float(end_call_max_drain))
        _ACTIVE_VOICE_BRIDGES.add(self)
        merged_router_opts: dict[str, Any] = {
            "desktop_context": self._build_delegation_desktop_context,
            "latest_screen_jpeg": self._take_delegation_screen_jpeg,
            "can_speak_commentary": lambda: (
                not self._replying
                and not self._muted
                and not self._ending_call
                and self._state != "user_speaking"
            ),
            **(router_options or {}),
        }
        self.router = HandoffRouter(
            chat_id,
            send_context=self._send_context,
            enqueue_spoken=self._enqueue_spoken,
            on_working=self._send_working,
            on_working_step=self._send_working_step,
            transcript_delta=self.take_transcript_delta,
            **merged_router_opts,
        )

    # -- outbound ------------------------------------------------------------------

    async def _send_json(self, message: dict[str, Any]) -> None:
        async with self._send_lock:
            await self.websocket.send_json(message)

    async def _send_bytes(self, chunk: bytes) -> None:
        async with self._send_lock:
            await self.websocket.send_bytes(chunk)

    def _update_luma_grid(self, frame: DesktopFrame | None) -> bool:
        """Update the coarse 12x8 screen luminance grid from a full-display or maximized screen frame."""
        if frame is None or not getattr(frame, "thumb_luma", None):
            return False
        reg = getattr(frame, "region", None)
        if reg is not None:
            rx = float(getattr(reg, "x", 0.0))
            ry = float(getattr(reg, "y", 0.0))
            rw = float(getattr(reg, "width", 0.0))
            rh = float(getattr(reg, "height", 0.0))
            if rx > 48.0 or ry > 48.0:
                return False
            drv = getattr(self.desktop, "driver", None)
            scr = getattr(drv, "_screen_size_cache", None)
            if (
                isinstance(scr, tuple)
                and len(scr) >= 2
                and float(scr[0]) > 0
                and float(scr[1]) > 0
            ):
                if rw < float(scr[0]) * 0.85 or rh < float(scr[1]) * 0.85:
                    return False
            elif getattr(frame, "window_id", None) is not None and (
                rw < 1200.0 or rh < 720.0
            ):
                return False
        grid = downsample_luma_grid(frame.thumb_luma)
        if grid is None or grid == self._latest_luma_grid:
            return False
        self._latest_luma_grid = grid
        return True

    def _emit_voice_overlay(
        self,
        *,
        phase: str | None = None,
        watch_tick: bool = False,
        include_luma: bool = False,
        speaker: str | None = None,
        transcript: str | None = None,
        transcript_final: bool | None = None,
        step: str | None = None,
    ) -> None:
        if (
            self._stopping.is_set()
            or self._overlay_dismissed
            or not self._desktop_enabled()
        ):
            return
        was_shown = self._overlay_shown
        self._overlay_shown = True
        effective_step = step if step is not None else self._overlay_step
        luma = (
            self._latest_luma_grid
            if (watch_tick or include_luma or not was_shown)
            else None
        )
        fire_desktop_overlay(
            "status",
            session_active=True,
            phase=phase or self._state or "listening",
            watching_screen=self._screen_watch_enabled,
            watch_tick=watch_tick,
            working=self._overlay_working,
            muted=self._mic_muted,
            luma_grid=luma,
            speaker=speaker,
            transcript=transcript,
            transcript_final=transcript_final,
            step=effective_step,
        )

    async def _set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        await self._send_json({"type": "state", "state": state})
        self._emit_voice_overlay(phase=state)

    async def _send_working(self, active: bool) -> None:
        self._overlay_working = bool(active)
        if not active:
            self._overlay_step = None
        await self._send_json({"type": "working", "active": active})
        self._emit_voice_overlay()

    async def _send_working_step(self, step: str | None) -> None:
        self._overlay_step = f"agent · {step}" if step else None
        await self._send_json({"type": "working_step", "step": step})
        self._emit_voice_overlay()

    async def _send_context(self, text: str) -> None:
        if self._session is not None and not self._ending_call:
            await self._session.send(text, respond=False)

    def _enqueue_spoken(self, text: str) -> None:
        if self._session is not None and not self._ending_call:
            self._session.enqueue(text, priority="when_idle")

    # -- transcripts -------------------------------------------------------------

    def take_transcript_delta(self) -> list[tuple[str, str]]:
        """(speaker, text) lines said since the last delegation, handed over once."""
        lines, self._delta_lines = self._delta_lines, []
        return lines

    def _record_desktop_delta(self, summary: str) -> None:
        cleaned = (summary or "").strip()
        if cleaned:
            self._delta_lines.append(("desktop", cleaned))

    def _build_delegation_desktop_context(self) -> str:
        """Summarize Live's active DesktopSession window & exposed #N controls for delegated turns."""
        if not self._desktop_enabled():
            return ""
        store = getattr(self.desktop, "store", None)
        if store is None:
            return ""
        parts: list[str] = []
        ring = getattr(store, "ring", None)
        frame = (
            ring.newest(max_age_s=15.0)
            if ring is not None
            else getattr(store, "latest_frame", None)
        ) or self._last_sent_frame
        if frame is not None and (time.monotonic() - frame.captured_at) <= 15.0:
            reg = frame.region
            parts.append(
                f"Live screen frame: {reg.image_width}x{reg.image_height} px "
                f"(region {round(reg.width)}x{round(reg.height)} px at {round(reg.x)},{round(reg.y)}; "
                "0-1000 grid)"
            )
        table = getattr(store, "exposed_table", None) or getattr(
            store, "latest_table", None
        )
        if table is not None and (time.monotonic() - table.captured_at) <= 30.0:
            parts.append(
                f"Active window: {table.app_name} — {table.window_title} "
                f"(window_id={table.window_id}, elements={len(table)})"
            )
            preview = table.format_lines(limit=30)
            if preview:
                parts.extend(preview)
        elif frame is not None and frame.app_name and frame.app_name != "desktop":
            parts.append(
                f"Active window: {frame.app_name} — {frame.window_title} "
                f"(window_id={frame.window_id})"
            )
        return "\n".join(parts)

    def _take_delegation_screen_jpeg(self) -> bytes | None:
        """Only attach screen images to delegations during active sharing."""
        if not self._share_frames():
            return None
        store = getattr(self.desktop, "store", None)
        ring = getattr(store, "ring", None) if store is not None else None
        cand = ring.newest(max_age_s=12.0) if ring is not None else None
        if cand is None and self._last_sent_frame is not None:
            if (time.monotonic() - self._last_sent_frame.captured_at) <= 12.0:
                cand = self._last_sent_frame
        if cand is not None and cand.jpeg:
            return cand.jpeg
        return None

    def _delta_snapshot(self) -> list[tuple[str, str]]:
        """The delta as it stands, without consuming it (for a turn-end signal)."""
        return list(self._delta_lines)

    async def _on_transcript(
        self, index: int, speaker: str, raw: str, final: bool
    ) -> None:
        line_id = f"{self._key}:{index}"
        if speaker == "assistant":
            self._max_assistant_index = max(self._max_assistant_index, index)
            if self._muted or 0 <= index <= self._cut_upto:
                # The user cut this reply off and its audio is being dropped:
                # its words must not keep appearing in captions or the log.
                return
        text = normalize_transcript(raw)
        if not text:
            return
        if line_id in self._finals:
            # A finalized line only ever grows (a model's transcript can extend
            # after its part ended); a stale delta must not revert it.
            if len(text) <= len(self._texts.get(line_id, "")):
                return
            final = True
        self._texts[line_id] = text
        if speaker == "user":
            self._muted = False
        if speaker == "user" and not final:
            await self._set_state("user_speaking")
        await self._send_json(
            {
                "type": "transcript",
                "id": line_id,
                "speaker": speaker,
                "text": text,
                "final": final,
            }
        )
        now_tr = time.monotonic()
        if final or (now_tr - self._last_overlay_tr_at) >= 0.08:
            self._last_overlay_tr_at = now_tr
            self._emit_voice_overlay(
                speaker=speaker,
                transcript=text,
                transcript_final=final,
            )
        if not final:
            return
        first = line_id not in self._finals
        self._finals.add(line_id)
        if first:
            self._delta_lines.append((speaker, text))
            logger.debug(
                "Voice {} turn: speaker={} chars={}",
                self._key,
                speaker,
                len(text),
            )
            if speaker == "user":
                self._last_activity_at = time.monotonic()
                self.desktop.note_user_utterance()
                self.router.note_user_utterance(line_id)
                await self._set_state("thinking")
        await self._save_line(line_id, speaker, text)

    async def _save_line(self, line_id: str, speaker: str, text: str) -> None:
        entry = {"id": line_id, "speaker": speaker, "text": text, "timestamp": _now()}
        try:
            result = self._persist([entry])
            if hasattr(result, "__await__"):
                await result
        except Exception as exc:
            logger.debug("Voice transcript could not be saved: {}", exc)

    async def _persist_to_db(self, entries: list[dict[str, Any]]) -> None:
        from suzent.database import get_database

        await asyncio.to_thread(get_database().append_voice_log, self.chat_id, entries)

    # -- session -----------------------------------------------------------------

    async def _send_desktop_action(
        self, summary: str, *, is_start: bool = True
    ) -> None:
        now = time.monotonic()
        self.desktop_acted = True
        self._last_desktop_act_at = now
        self._last_activity_at = now
        if is_start:
            self._overlay_dismissed = False
        self._emit_voice_overlay(phase="acting", step=summary)
        try:
            await self._send_json({"type": "desktop_action", "summary": summary})
        except Exception:
            pass

    async def handle_overlay_control(self, action: str) -> None:
        """Respond to user-clicked Mute, Stop, Hangup, or Close micro-controls on the screen overlay."""
        if action in {"mute", "unmute", "toggle_mute"}:
            next_muted = (
                (not self._mic_muted) if action == "toggle_mute" else (action == "mute")
            )
            self._mic_muted = next_muted
            try:
                await self._send_json(
                    {
                        "type": "voice_control",
                        "action": "set_muted",
                        "muted": next_muted,
                    }
                )
            except Exception:
                pass
            self._emit_voice_overlay()
            return

        if hasattr(self.desktop, "request_abort"):
            self.desktop.request_abort("Stopped by user from overlay")

        if action == "hangup":
            try:
                await self.router.cancel_task()
            except Exception:
                pass
            self._overlay_working = False
            self._overlay_step = None
            self._overlay_shown = False
            try:
                await self._send_json({"type": "voice_control", "action": "hangup"})
            except Exception:
                pass
            self._stopping.set()
            return

        if action == "stop":
            try:
                await self.router.cancel_task()
            except Exception:
                pass
            if self._session is not None:
                try:
                    await self._interrupt(self._session, 0)
                except Exception:
                    pass
            self._overlay_working = False
            self._overlay_step = None
            self._emit_voice_overlay(phase="listening", step="Stopped by user")
        elif action == "close":
            self._overlay_dismissed = True
            self._overlay_shown = False
            if self._screen_watch_enabled:
                self._screen_watch_enabled = False
                try:
                    await self._send_json({"type": "screen_watch", "enabled": False})
                except Exception:
                    pass

    async def _send_desktop_frame(self, frame_or_jpeg: DesktopFrame | bytes) -> None:
        if self._session is None or not frame_or_jpeg or not self._share_frames():
            return
        jpeg_bytes = (
            frame_or_jpeg.jpeg
            if isinstance(frame_or_jpeg, DesktopFrame)
            else frame_or_jpeg
        )
        if not jpeg_bytes:
            return
        try:
            await self._session.send(
                BinaryImage(data=jpeg_bytes, media_type="image/jpeg"),
                respond=False,
            )
            if isinstance(frame_or_jpeg, DesktopFrame):
                self._last_sent_frame = frame_or_jpeg
                if self._update_luma_grid(frame_or_jpeg):
                    self._emit_voice_overlay(include_luma=True)
            self._last_frame_sent_at = time.monotonic()
        except Exception as exc:
            logger.warning("Voice {} failed to push desktop frame: {}", self._key, exc)

    def _record_sent_frame(self, frame: DesktopFrame) -> None:
        self._last_sent_frame = frame
        self._last_frame_sent_at = time.monotonic()
        if self._update_luma_grid(frame):
            self._emit_voice_overlay(include_luma=True)

    def _share_frames(self) -> bool:
        return (
            self._screen_watch_enabled
            and self._desktop_enabled()
            and not self._stopping.is_set()
        )

    def _real_session_factory(self) -> SessionFactory:
        from suzent.voice.dashscope import DashScopeRealtimeModel

        settings = get_voice_settings()
        model_id, model = resolve_realtime_model(settings)
        if isinstance(model, DashScopeRealtimeModel):
            model.share_frames = self._share_frames
        self._model_id = model_id
        raw_profile = getattr(model, "profile", None)
        supported_tool_mimes = (
            raw_profile.get("google_supported_mime_types_in_tool_returns", ())
            if isinstance(raw_profile, dict)
            else ()
        )
        tool_returns_jpeg = isinstance(
            supported_tool_mimes, (tuple, list, set, frozenset)
        ) and ("image/jpeg" in supported_tool_mimes)
        logger.info(
            "Voice {} start: chat={} model={} voice={} language={} vad={} inline_tool_jpeg={}",
            self._key,
            self.chat_id,
            model_id,
            settings.realtime_voice.strip() or "default",
            settings.realtime_language or "auto",
            (getattr(model, "settings", None) or {}).get("google_vad", "default"),
            tool_returns_jpeg,
        )
        try:
            agent = build_front_desk_agent(
                self.router,
                self.desktop,
                self._send_desktop_action,
                self._send_desktop_frame,
                desktop_enabled=self._desktop_enabled,
                tool_returns_jpeg=tool_returns_jpeg,
                share_frames=self._share_frames,
                on_frame_recorded=self._record_sent_frame,
                on_desktop_log=self._record_desktop_delta,
                voice_instructions=settings.realtime_instructions,
                on_end_call=self.request_end_call,
            )
        except TypeError:
            agent = build_front_desk_agent(self.router)
        return lambda: agent.realtime(model).session()

    def _record_output_audio(self, chunk: bytes, session: Any) -> None:
        if not chunk:
            return
        sample_rate = getattr(session, "audio_output_sample_rate", 24000) or 24000
        if not isinstance(sample_rate, (int, float)) or sample_rate <= 0:
            sample_rate = 24000
        duration = len(chunk) / (float(sample_rate) * 2.0)
        now = time.monotonic()
        self._playback_end_at = max(self._playback_end_at, now) + duration
        if self._ending_call:
            self._end_call_audio_seen = True
            self._end_call_audio_event.set()

    def request_end_call(self) -> str:
        """Mark the call for graceful hangup once the model's goodbye finishes playing."""
        if self._stopping.is_set() or self._ending_call:
            return (
                "ending_call: Already ending the voice call. Keep your farewell brief."
            )
        logger.info("Voice {} end_call requested by front desk", self._key)
        self._ending_call = True
        self._end_call_audio_seen = False
        self._end_call_audio_event.clear()
        self._end_call_turn_event.clear()
        self._end_call_task = asyncio.create_task(self._end_call_watchdog())
        return _END_CALL_ACK

    async def _end_call_watchdog(self) -> None:
        started_at = time.monotonic()
        deadline = started_at + self._end_call_timeout
        silent_deadline = started_at + min(
            self._end_call_silent_timeout, self._end_call_timeout
        )

        # Phase 1: wait for the farewell turn to finish, with an earlier fallback
        # if the model stays silent (while still letting any pre-tool audio play).
        while not self._stopping.is_set() and not self._end_call_turn_event.is_set():
            now = time.monotonic()
            if now >= deadline:
                break
            if not self._end_call_audio_seen:
                effective_silent = max(silent_deadline, self._playback_end_at)
                wait_for = min(deadline, effective_silent) - now
                if wait_for <= 0:
                    break
                turn_wait = asyncio.create_task(self._end_call_turn_event.wait())
                audio_wait = asyncio.create_task(self._end_call_audio_event.wait())
                try:
                    await asyncio.wait(
                        {turn_wait, audio_wait},
                        timeout=wait_for,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                finally:
                    for waiter in (turn_wait, audio_wait):
                        if not waiter.done():
                            waiter.cancel()
                    await asyncio.gather(turn_wait, audio_wait, return_exceptions=True)
                if (
                    not self._end_call_turn_event.is_set()
                    and not self._end_call_audio_seen
                    and time.monotonic() >= max(silent_deadline, self._playback_end_at)
                ):
                    break
            else:
                wait_for = deadline - now
                if wait_for <= 0:
                    break
                try:
                    await asyncio.wait_for(
                        self._end_call_turn_event.wait(), timeout=wait_for
                    )
                except asyncio.TimeoutError:
                    break

        if self._stopping.is_set():
            return

        # Phase 2: let streamed farewell PCM finish playing on the client, plus
        # a short tail buffer for WebSocket / audio scheduling jitter.
        drain_cap = time.monotonic() + self._end_call_max_drain
        while not self._stopping.is_set():
            now = time.monotonic()
            remaining_audio = max(0.0, self._playback_end_at - now)
            has_audio = self._end_call_audio_seen or remaining_audio > 0.0
            tail = self._end_call_tail_buffer if has_audio else 0.0
            target_at = min(now + remaining_audio + tail, drain_cap)
            wait_for = target_at - now
            if wait_for <= 0.005:
                break
            prev_end_at = self._playback_end_at
            await asyncio.sleep(wait_for)
            if self._playback_end_at <= prev_end_at:
                break

        await self._finish_end_call()

    async def _finish_end_call(self) -> None:
        if self._stopping.is_set():
            return
        logger.info("Voice {} ending call gracefully", self._key)
        self._overlay_working = False
        self._overlay_step = None
        try:
            await self._send_json({"type": "voice_control", "action": "hangup"})
        except Exception:
            pass
        self._stopping.set()

    def _load_startup_messages(self) -> list[Any]:
        if self._startup_messages is not None:
            return self._startup_messages
        from suzent.database import get_database

        chat = get_database().get_chat(self.chat_id)
        return list(chat.messages or []) if chat else []

    async def run(self) -> None:
        tasks: list[asyncio.Task[Any]] = []
        try:
            factory = self._session_factory or self._real_session_factory()
            async with factory() as session:
                self._session = session
                context = build_startup_context(
                    await asyncio.to_thread(self._load_startup_messages)
                )
                if context:
                    await session.send(context, respond=False)
                await self._send_json(
                    {
                        "type": "ready",
                        "chat_id": self.chat_id,
                        "input_sample_rate": session.audio_input_sample_rate,
                        "output_sample_rate": session.audio_output_sample_rate,
                        "model": self._model_id or "test",
                        "live_captions": _LIVE_CAPTIONS.get(self._model_id or ""),
                        "working": self.router.working or self.router._is_busy(),
                    }
                )
                self.router.start_watching()
                self.router.attach_if_busy()
                await self._set_state("listening")
                tasks = [
                    asyncio.create_task(self._mic_loop(session)),
                    asyncio.create_task(self._audio_loop(session)),
                    asyncio.create_task(self._event_loop(session)),
                    asyncio.create_task(self._transcript_loop(session)),
                    asyncio.create_task(self._overlay_heartbeat_loop()),
                ]
                stop_task = asyncio.create_task(self._stopping.wait())
                tasks.append(stop_task)  # cancelled and awaited in `finally`
                done, _pending = await asyncio.wait(
                    tasks, return_when=asyncio.FIRST_COMPLETED
                )
                if stop_task not in done:
                    for task in done:
                        if not task.cancelled() and (exc := task.exception()):
                            raise exc
        except WebSocketDisconnect as exc:
            logger.info(
                "Voice {} client disconnected (code={})",
                self._key,
                getattr(exc, "code", None),
            )
        except RealtimeVoiceError as exc:
            logger.warning("Voice {} setup error ({}): {}", self._key, exc.code, exc)
            await self._safe_error(exc.code, str(exc))
        except Exception as exc:
            logger.warning("Voice {} session failed: {}", self._key, exc)
            await self._safe_error("session_error", str(exc))
        finally:
            logger.info("Voice {} closing", self._key)
            # The delegated turn is an ordinary chat turn and outlives the call.
            self.router.close()
            self._screen_watch_enabled = False
            if self._end_call_task is not None:
                self._end_call_task.cancel()
                with anyio.CancelScope(shield=True):
                    await asyncio.gather(self._end_call_task, return_exceptions=True)
                self._end_call_task = None
            if self._screen_watch_task is not None:
                self._screen_watch_task.cancel()
                with anyio.CancelScope(shield=True):
                    await asyncio.gather(
                        self._screen_watch_task, return_exceptions=True
                    )
                self._screen_watch_task = None
            for task in tasks:
                task.cancel()
            # Shielded: a cancel scope re-cancels a task still waiting on
            # gather, and that extra cancel outlives the scope that sent it.
            with anyio.CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
                if self._overlay_shown:
                    try:
                        await emit_desktop_overlay("clear")
                    except Exception:
                        pass
                try:
                    if self._owns_explicit_desktop:
                        await self.desktop.close()
                    elif not (self.router.working or self.router._is_busy()):
                        evict_desktop_session(self.chat_id, expected=self.desktop)
                        await self.desktop.close()
                except Exception:
                    pass
            self._session = None
            try:
                await self._send_json({"type": "closed"})
            except Exception:
                pass
            try:
                await self.websocket.close()
            except Exception:
                pass

    async def _safe_error(self, code: str, message: str) -> None:
        try:
            await self._send_json({"type": "error", "code": code, "message": message})
        except Exception:
            pass

    async def _mic_loop(self, session: Any) -> None:
        while not self._stopping.is_set():
            message = await self.websocket.receive()
            if message.get("type") == "websocket.disconnect":
                self._stopping.set()
                return
            if data := message.get("bytes"):
                await session.send_audio(
                    bytes(len(data)) if (self._mic_muted or self._ending_call) else data
                )
                continue
            text = message.get("text")
            if not text or len(text) > _MAX_CONTROL_BYTES:
                continue
            try:
                control = json.loads(text)
            except ValueError:
                continue
            if not isinstance(control, dict):
                continue
            kind = control.get("type")
            if kind == "stop":
                self._stopping.set()
                return
            if kind == "interrupt":
                try:
                    played_ms = max(0, int(control.get("played_ms", 0)))
                except (TypeError, ValueError, OverflowError):
                    played_ms = 0
                await self._interrupt(session, played_ms)
            elif kind == "mute":
                next_muted = bool(control.get("muted", False))
                if next_muted != self._mic_muted:
                    self._mic_muted = next_muted
                    self._emit_voice_overlay()
            elif kind == "client_info":
                logger.info(
                    "Voice {} client: {}", self._key, _client_info(control.get("info"))
                )
            elif kind == "text":
                # Typed while the call is live: same route as speech.
                typed = str(control.get("text") or "").strip()
                if typed:
                    await self._on_transcript(
                        -len(self._finals) - 1, "user", typed, True
                    )
                    await session.send(typed)
            elif kind in {"screen_watch", "screen_share"}:
                enabled = control.get("enabled", control.get("active")) is True
                app_hint = control.get("app")
                app_str = (
                    str(app_hint).strip()[:80]
                    if isinstance(app_hint, str) and app_hint.strip()
                    else None
                )
                await self._set_screen_watch(session, enabled=enabled, app=app_str)

    async def _set_screen_watch(
        self, session: Any, *, enabled: bool, app: str | None = None
    ) -> None:
        self._screen_watch_app = app
        if not enabled:
            self._screen_watch_enabled = False
            if self._screen_watch_task is not None:
                self._screen_watch_task.cancel()
                await asyncio.gather(self._screen_watch_task, return_exceptions=True)
                self._screen_watch_task = None
            self._last_sent_frame = None
            logger.info("Voice {} screen_watch disabled", self._key)
            await self._send_json({"type": "screen_watch", "enabled": False})
            self._emit_voice_overlay()
            return

        from suzent.desktop.session import resolve_chat_desktop_denial

        if not self._desktop_enabled():
            self._screen_watch_enabled = False
            await self._send_json(
                {
                    "type": "screen_watch",
                    "enabled": False,
                    "error": "denied: Desktop plugin is disabled.",
                }
            )
            return

        denial = (
            self.desktop.denial_reason(action="observe")
            if hasattr(self.desktop, "denial_reason")
            else None
        ) or resolve_chat_desktop_denial(self.chat_id, action="observe")
        if denial:
            self._screen_watch_enabled = False
            await self._send_json(
                {"type": "screen_watch", "enabled": False, "error": f"denied: {denial}"}
            )
            return

        # Probe host capture once immediately so unavailable errors report synchronously.
        try:
            frame, table = await self.desktop.capture_watch_frame(app=app)
        except DesktopUnavailableError as exc:
            self._screen_watch_enabled = False
            await self._send_json(
                {"type": "screen_watch", "enabled": False, "error": str(exc)}
            )
            return
        except Exception as exc:
            logger.warning("Voice {} screen_watch probe failed: {}", self._key, exc)
            self._screen_watch_enabled = False
            await self._send_json(
                {"type": "screen_watch", "enabled": False, "error": str(exc)}
            )
            return

        self._screen_watch_enabled = True
        self._overlay_dismissed = False
        self._last_activity_at = time.monotonic()
        if frame is not None:
            await self._push_watch_frame(session, frame, force=True)
        if self._screen_watch_task is None or self._screen_watch_task.done():
            self._screen_watch_task = asyncio.create_task(
                self._screen_watch_loop(session)
            )
        logger.info(
            "Voice {} screen_watch enabled (elements={})",
            self._key,
            len(table) if table is not None else 0,
        )
        await self._send_json({"type": "screen_watch", "enabled": True})
        self._emit_voice_overlay(watch_tick=True)

    async def _push_watch_frame(
        self, session: Any, frame: DesktopFrame, *, force: bool = False
    ) -> bool:
        if not self._share_frames():
            return False
        now = time.monotonic()
        changed = frame_has_visual_change(self._last_sent_frame, frame)
        keepalive_due = (now - self._last_frame_sent_at) >= 5.0
        if not force and not changed and not keepalive_due:
            return False
        await session.send(
            BinaryImage(data=frame.jpeg, media_type="image/jpeg"),
            respond=False,
        )
        self._last_sent_frame = frame
        self._last_frame_sent_at = now
        self._update_luma_grid(frame)
        self._emit_voice_overlay(watch_tick=True)
        return True

    async def _screen_watch_loop(self, session: Any) -> None:
        """Host-side activity-paced ~1fps screen frame & ElementStore pump."""
        from suzent.desktop.session import resolve_chat_desktop_denial

        warned_error = False
        while self._screen_watch_enabled and not self._stopping.is_set():
            now_watch = time.monotonic()
            since_act = now_watch - self._last_desktop_act_at
            idle_for = now_watch - self._last_activity_at
            # Post-action burst cadence (Freefall-style 2.5fps for 2.5s after an action)
            # so delayed UI transitions reach the live model promptly.
            if 0.0 <= since_act < 2.5:
                interval = 0.4
            elif idle_for < 30.0:
                interval = 1.0
            else:
                interval = 2.0
            await asyncio.sleep(interval)
            if not self._screen_watch_enabled or self._stopping.is_set():
                break
            live_denial: str | None = None
            if not self._desktop_enabled():
                live_denial = "Desktop plugin is disabled."
            else:
                live_denial = (
                    self.desktop.denial_reason(action="observe")
                    if hasattr(self.desktop, "denial_reason")
                    else None
                ) or resolve_chat_desktop_denial(self.chat_id, action="observe")
            if live_denial:
                self._screen_watch_enabled = False
                self._last_sent_frame = None
                logger.info(
                    "Voice {} screen_watch stopped ({})", self._key, live_denial
                )
                try:
                    await self._send_json(
                        {
                            "type": "screen_watch",
                            "enabled": False,
                            "error": f"denied: {live_denial}",
                        }
                    )
                except Exception:
                    pass
                break
            try:
                frame, _table = await self.desktop.capture_watch_frame(
                    app=self._screen_watch_app
                )
                if frame is not None:
                    await self._push_watch_frame(session, frame)
                warned_error = False
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not warned_error:
                    logger.warning(
                        "Voice {} screen_watch tick failed: {}", self._key, exc
                    )
                    warned_error = True
                else:
                    logger.debug(
                        "Voice {} screen_watch tick skipped: {}", self._key, exc
                    )

    async def _interrupt(self, session: Any, played_ms: int) -> None:
        """Barge-in that never ends the call, whatever the model supports."""
        self._playback_end_at = 0.0
        try:
            await session.interrupt(played_ms=played_ms)
            logger.info("Voice {} interrupt by client: truncated", self._key)
            return
        except UserError:
            pass  # No truncation (e.g. xAI): cancel without a playback position.
        try:
            await session.interrupt()
            logger.info("Voice {} interrupt by client: cancelled", self._key)
            return
        except UserError:
            pass  # No cancellation at all (e.g. Gemini Live): silence it locally.
        logger.info(
            "Voice {} interrupt by client: muted locally (replying={})",
            self._key,
            self._replying,
        )
        # Mute only a reply that is still arriving. A reply whose turn already
        # ended has nothing left to drop, and a mute set now would swallow the
        # next reply the model starts by itself (a spoken delegation result).
        self._muted = self._replying
        if self._muted:
            self._cut_upto = max(self._cut_upto, _cut_boundary(session, self))
        await self._send_json({"type": "interrupted"})
        await self._set_state("listening")

    async def _overlay_heartbeat_loop(self) -> None:
        """Keep the Electron overlay's 45s session lease alive during silent calls."""
        while not self._stopping.is_set():
            await asyncio.sleep(self._overlay_heartbeat_interval)
            if self._stopping.is_set() or not self._desktop_enabled():
                continue
            self._emit_voice_overlay()

    async def _audio_loop(self, session: Any) -> None:
        async for chunk in session.stream_audio():
            self._replying = True
            if self._muted:
                continue
            self._record_output_audio(chunk, session)
            await self._set_state("speaking")
            await self._send_bytes(chunk)

    async def _transcript_loop(self, session: Any) -> None:
        async for update in session.stream_transcripts(delta=True):
            await self._on_transcript(
                update.index, update.speaker, update.transcript, False
            )

    async def _event_loop(self, session: Any) -> None:
        async for event in session:
            if isinstance(event, PartEndEvent) and isinstance(event.part, SpeechPart):
                await self._on_transcript(
                    event.index,
                    event.part.speaker,
                    event.part.transcript or "",
                    True,
                )
            elif isinstance(event, RealtimeInputSpeechStartEvent):
                if self._replying:
                    # The provider heard "the user" over its own reply: a real
                    # barge-in, or its voice echoing back through the mic.
                    logger.info("Voice {} speech start during reply", self._key)
                self._muted = False
                await self._set_state("user_speaking")
            elif isinstance(event, RealtimeInputSpeechEndEvent):
                await self._set_state("thinking")
            elif isinstance(
                event, (RealtimeOutputSpeechEndEvent, RealtimeTurnCompleteEvent)
            ):
                self.router.note_front_desk_turn_end(self._delta_snapshot())
                self._muted = self._replying = False
                await self._set_state("listening")
                if self._ending_call and self._end_call_audio_seen:
                    self._end_call_turn_event.set()
            elif isinstance(event, RealtimeResponseInterruptedEvent):
                logger.info("Voice {} reply interrupted by provider VAD", self._key)
                self.router.note_front_desk_turn_end(self._delta_snapshot())
                self._muted = self._replying = False
                self._playback_end_at = 0.0
                await self._send_json({"type": "interrupted"})
                await self._set_state("listening")
            elif isinstance(event, RealtimeSessionReconnectEvent):
                logger.info(
                    "Voice {} reconnected (state_restored={})",
                    self._key,
                    getattr(event, "state_restored", False),
                )
            elif isinstance(event, RealtimeSessionErrorEvent):
                recoverable = bool(getattr(event, "recoverable", False))
                logger.warning(
                    "Voice {} session error (recoverable={}, type={}, code={}): {}",
                    self._key,
                    recoverable,
                    getattr(event, "type", None),
                    getattr(event, "code", None),
                    event.message,
                )
                if not recoverable:
                    await self._safe_error("session_error", event.message)
                    self._stopping.set()
