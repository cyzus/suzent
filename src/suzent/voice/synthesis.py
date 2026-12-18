"""Shared API speech synthesis and one-shot voice preview helpers."""

from __future__ import annotations

import asyncio
import base64
import io
import wave
from collections.abc import Callable
from typing import Any

from suzent.llm import _litellm, _litellm_model_and_kwargs
from suzent.voice.settings import VoiceSettings

AUDIO_MEDIA_TYPES: dict[str, str] = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "opus": "audio/opus",
    "aac": "audio/aac",
    "flac": "audio/flac",
}

_MAX_PREVIEW_PCM_BYTES = 4 * 1024 * 1024


def pcm16_to_wav(pcm: bytes, sample_rate: int = 24000) -> bytes:
    """Wrap mono 16-bit signed PCM audio in a WAV container."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return buffer.getvalue()


def default_preview_text(locale: str = "") -> str:
    """Return a short sample sentence matching the requested UI locale."""
    if locale.lower().startswith("zh"):
        return "你好，我是 Suzent，这是当前音色的试听效果。"
    return "Hi, I am Suzent. This is a quick preview of the current voice."


async def synthesize_api_tts(
    *,
    model: str,
    text: str,
    settings: VoiceSettings,
    litellm_fn: Callable[[], Any] | None = None,
    route_model_fn: Callable[[str], tuple[str, dict[str, Any]]] | None = None,
    timeout: int = 120,
) -> tuple[bytes, str]:
    """Synthesize speech via the configured API TTS model.

    Returns ``(audio_bytes, audio_format)`` where ``audio_format`` is one of
    ``wav``, ``mp3``, ``opus``, ``aac``, or ``flac``.
    """
    resolve_model = route_model_fn or _litellm_model_and_kwargs
    get_litellm = litellm_fn or _litellm
    routed_model, auth = resolve_model(model)
    is_gemini = (
        routed_model.startswith(("gemini/", "vertex_ai/")) and "gemini" in routed_model
    )
    audio_format = settings.response_format
    if audio_format == "auto":
        audio_format = "wav" if is_gemini else "mp3"

    options: dict[str, Any] = {}
    if is_gemini:
        if audio_format != "wav" or settings.speed != 1:
            raise ValueError(
                "Gemini TTS supports WAV output and no numeric speed control through this adapter. Use auto/WAV, speed 1, and prompt for pacing."
            )
        options["voice"] = settings.voice or "Kore"
        speech_input = (
            f"{settings.instructions}\nRead the following text aloud:\n{text}"
            if settings.instructions
            else text
        )
    else:
        options["response_format"] = audio_format
        speech_input = text
        if settings.voice:
            options["voice"] = settings.voice
        elif routed_model.startswith(("openai/", "azure/")):
            options["voice"] = "alloy"
        if settings.speed != 1:
            options["speed"] = settings.speed
        if settings.instructions:
            options["instructions"] = settings.instructions

    if is_gemini:
        # aspeech's bridge loses explicit credentials and leaks audio response_format into chat.
        response = await get_litellm().acompletion(
            model=routed_model,
            messages=[{"role": "user", "content": speech_input}],
            modalities=["audio"],
            audio={"voice": options["voice"]},
            **auth,
            drop_params=False,
            timeout=timeout,
        )
        audio = response.choices[0].message.audio
        if audio is None or not audio.data:
            raise ValueError("Gemini returned no speech audio.")
        pcm = base64.b64decode(audio.data, validate=True)
        if not pcm or len(pcm) % 2:
            raise ValueError("Gemini returned invalid PCM16 audio.")
        content = pcm16_to_wav(pcm, sample_rate=24000)
    else:
        response = await get_litellm().aspeech(
            model=routed_model,
            input=speech_input,
            **options,
            **auth,
            drop_params=False,
            timeout=timeout,
        )
        content = response if isinstance(response, bytes) else response.content

    if not isinstance(content, bytes) or not content:
        raise ValueError("TTS returned empty audio.")
    return content, audio_format


async def synthesize_realtime_preview(
    settings: VoiceSettings,
    text: str,
    *,
    timeout: float = 20.0,
) -> tuple[bytes, str]:
    """Open a one-shot Realtime voice session and return a WAV clip of ``text``."""
    from pydantic_ai import Agent
    from pydantic_ai.realtime import (
        RealtimeOutputSpeechEndEvent,
        RealtimeSessionErrorEvent,
        RealtimeTurnCompleteEvent,
    )

    from suzent.voice.realtime import RealtimeVoiceError, resolve_realtime_model

    _model_id, model = resolve_realtime_model(settings)
    base_instructions = (
        "You are a voice preview speaker for Suzent. "
        "Read the user's requested sentence aloud once, verbatim, naturally, and without adding any extra words."
    )
    style = settings.realtime_instructions.strip()
    if style:
        base_instructions += f"\nFollow this voice style preference: {style}"
    agent = Agent(instructions=base_instructions)

    pcm_buffer = bytearray()
    sample_rate = 24000

    async with agent.realtime(model).session() as session:
        sample_rate = int(getattr(session, "audio_output_sample_rate", 24000) or 24000)

        async def _collect_audio() -> None:
            async for chunk in session.stream_audio():
                if not chunk:
                    continue
                if len(pcm_buffer) + len(chunk) <= _MAX_PREVIEW_PCM_BYTES:
                    pcm_buffer.extend(chunk)
                else:
                    remaining = _MAX_PREVIEW_PCM_BYTES - len(pcm_buffer)
                    if remaining > 0:
                        pcm_buffer.extend(chunk[:remaining])
                    break

        async def _wait_turn() -> None:
            async for event in session:
                if isinstance(event, RealtimeSessionErrorEvent):
                    raise RealtimeVoiceError(
                        event.message or "Realtime voice preview failed."
                    )
                if isinstance(event, RealtimeOutputSpeechEndEvent):
                    if pcm_buffer:
                        return
                elif isinstance(event, RealtimeTurnCompleteEvent):
                    return

        audio_task = asyncio.create_task(_collect_audio())
        event_task = asyncio.create_task(_wait_turn())
        try:
            await session.send(
                f"Read this exact sentence aloud: {text}",
                respond=True,
            )
            await asyncio.wait_for(event_task, timeout=timeout)
            # Let any already-queued audio chunk flush before closing the session.
            await asyncio.sleep(0.05)
        except TimeoutError as exc:
            if not pcm_buffer:
                raise RealtimeVoiceError(
                    "Voice preview timed out before receiving audio."
                ) from exc
        finally:
            for task in (audio_task, event_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(audio_task, event_task, return_exceptions=True)

    # Ensure even byte count for 16-bit PCM frames.
    if len(pcm_buffer) % 2:
        pcm_buffer.pop()
    if not pcm_buffer:
        raise RealtimeVoiceError("Realtime voice returned no preview audio.")
    return pcm16_to_wav(bytes(pcm_buffer), sample_rate=sample_rate), "audio/wav"
