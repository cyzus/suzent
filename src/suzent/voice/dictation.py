"""Dictation: turn one recorded clip into text for the composer.

Two ways in, picked by model name:

- speech-to-text endpoints (``/audio/transcriptions``) for Whisper and the
  OpenAI ``*-transcribe`` models;
- a chat request with the clip as ``input_audio`` for models that listen,
  such as Gemini Flash and Qwen3-ASR (DashScope serves ASR only that way);
- a Live API session for Gemini's live transcription models, which the
  composer normally streams to (see ``live_dictation``).
"""

from __future__ import annotations

import base64
import io
import wave

from suzent.core.role_router import ModelRole, get_role_router
from suzent.llm import _litellm, _litellm_model_and_kwargs
from suzent.logger import get_logger
from suzent.voice.live_dictation import is_live_transcription, transcribe_pcm

logger = get_logger(__name__)

# 3 minutes of 16 kHz mono PCM16 is ~5.8 MB; DashScope caps the base64 at 10 MB.
MAX_AUDIO_BYTES = 8 * 1024 * 1024

_PROMPT = (
    "Transcribe this recording exactly as spoken, in the language spoken. "
    "Add punctuation. Output only the transcript, with no quotes or notes. "
    "If nothing is said, output nothing."
)


class DictationError(Exception):
    """A failure the composer can explain; ``code`` picks the message."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code


# Speech models that this module can't drive: live sessions, speaker
# labelling, and speech output.
_NOT_DICTATION = (
    "realtime",
    "diarize",
    "tts",
    "live",
    "native-audio",
    "moderation",
)


# LiteLLM has no /audio/transcriptions adapter for these; their speech
# models (e.g. gemini-transcribe-1) take audio through generateContent.
_CHAT_SPEECH_ROUTES = ("gemini/", "vertex_ai/")


def uses_transcription_endpoint(model: str) -> bool:
    """A dedicated speech-to-text model, judged by name."""
    name = model.partition("/")[2].lower()
    return "whisper" in name or "transcribe" in name


def _hears_audio(model: str) -> bool:
    """A chat model that takes audio input, judged by provider and name."""
    provider, _, name = model.partition("/")
    name = name.lower()
    if any(word in name for word in _NOT_DICTATION) or "image" in name:
        return False
    return provider in ("gemini", "vertex_ai") or any(
        word in name for word in ("omni", "asr", "audio")
    )


def can_dictate(model: str) -> bool:
    if is_live_transcription(model):
        return True
    if any(word in model.lower() for word in _NOT_DICTATION):
        return False
    return uses_transcription_endpoint(model) or _hears_audio(model)


def suggestions(
    configured_providers: set[str], catalog_models: list[str], enabled_models: list[str]
) -> list[str]:
    """What the Transcription role offers to pick from, alphabetically."""
    return sorted(
        {
            m
            for m in [*catalog_models, *enabled_models]
            if m.partition("/")[0] in configured_providers and can_dictate(m)
        }
    )


def pick_default(
    configured_providers: set[str], role_models: list[str], starred_models: list[str]
) -> str | None:
    """A model the user already chose that can dictate, or None to ask them.

    Only the Cheap/Primary roles (if they hear audio) and starred models
    count: Suzent never guesses among a provider's catalog.
    """
    for model in [
        *(m for m in role_models if _hears_audio(m)),
        *(m for m in starred_models if can_dictate(m)),
    ]:
        if model.partition("/")[0] in configured_providers:
            return model
    return None


def resolve_model() -> str | None:
    """The Transcription role's model, else one the user already chose."""
    router = get_role_router()
    chosen = router.get_model_id(ModelRole.TRANSCRIPTION)
    if chosen:
        return chosen
    from suzent.core.providers.helpers import (
        get_configured_provider_ids,
        get_starred_models_from_db,
    )

    return pick_default(
        get_configured_provider_ids(),
        [
            *router.get_model_ids(ModelRole.CHEAP),
            *router.get_model_ids(ModelRole.PRIMARY),
        ],
        get_starred_models_from_db(),
    )


def _language_code(language: str) -> str:
    """ISO-639-1 from a BCP-47 tag ("zh-CN" → "zh"); empty means detect."""
    return language.strip().split("-")[0].lower()


async def transcribe(wav: bytes, language: str = "") -> str:
    """Transcribe a WAV clip with the dictation model."""
    model = resolve_model()
    if not model:
        raise DictationError("no_model")
    routed_model, auth = _litellm_model_and_kwargs(model)
    if not auth.get("api_key"):
        raise DictationError("no_api_key")
    lang = _language_code(language)
    try:
        if is_live_transcription(model):
            with wave.open(io.BytesIO(wav)) as clip:
                pcm = clip.readframes(clip.getnframes())
            text = await transcribe_pcm(model, auth["api_key"], pcm, language)
        elif uses_transcription_endpoint(model) and not routed_model.startswith(
            _CHAT_SPEECH_ROUTES
        ):
            clip = io.BytesIO(wav)
            clip.name = "dictation.wav"
            options = {"language": lang} if lang else {}
            response = await _litellm().atranscription(
                model=routed_model, file=clip, **options, **auth, timeout=120
            )
            text = getattr(response, "text", None) or ""
        else:
            text = await _transcribe_by_chat(model, routed_model, auth, wav, lang)
    except DictationError:
        raise
    except Exception as exc:
        logger.warning("Dictation with {} failed: {}", model, exc)
        raise DictationError("failed", str(exc)) from exc
    return text.strip()


async def _transcribe_by_chat(
    model: str, routed_model: str, auth: dict, wav: bytes, lang: str
) -> str:
    encoded = base64.b64encode(wav).decode("ascii")
    provider = model.partition("/")[0]
    extra: dict = {}
    if provider == "dashscope":
        # Qwen3-ASR takes a data URL, no prompt, and options outside messages.
        content: list[dict] = [
            {
                "type": "input_audio",
                "input_audio": {"data": f"data:audio/wav;base64,{encoded}"},
            }
        ]
        extra["extra_body"] = {
            "asr_options": {"enable_itn": True, **({"language": lang} if lang else {})}
        }
    elif uses_transcription_endpoint(model):
        # A dedicated speech model (e.g. Gemini's transcribe) takes only the
        # audio and transcribes it verbatim; a text prompt is not an input.
        content = [
            {"type": "input_audio", "input_audio": {"data": encoded, "format": "wav"}}
        ]
    else:
        prompt = _PROMPT + (
            f" The speaker uses language code '{lang}'." if lang else ""
        )
        content = [
            {"type": "text", "text": prompt},
            {"type": "input_audio", "input_audio": {"data": encoded, "format": "wav"}},
        ]
    response = await _litellm().acompletion(
        model=routed_model,
        messages=[{"role": "user", "content": content}],
        **auth,
        **extra,
        timeout=120,
    )
    return response.choices[0].message.content or ""
