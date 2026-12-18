"""Dictation: turn one recorded clip into text for the composer.

Two ways in, picked by model name:

- speech-to-text endpoints (``/audio/transcriptions``) for Whisper and the
  OpenAI ``*-transcribe`` models;
- a chat request with the clip as ``input_audio`` for models that listen,
  such as Gemini Flash and Qwen3-ASR (DashScope serves ASR only that way).
"""

from __future__ import annotations

import base64
import io

from suzent.core.role_router import ModelRole, get_role_router
from suzent.llm import _litellm, _litellm_model_and_kwargs
from suzent.logger import get_logger

logger = get_logger(__name__)

# 3 minutes of 16 kHz mono PCM16 is ~5.8 MB; DashScope caps the base64 at 10 MB.
MAX_AUDIO_BYTES = 8 * 1024 * 1024

# Picked in this order when the Transcription role is empty.
_AUTO_MODELS: tuple[tuple[str, str], ...] = (
    ("openai", "openai/gpt-4o-mini-transcribe"),
    ("gemini", "gemini/gemini-flash-lite-latest"),
    ("dashscope", "dashscope/qwen3-asr-flash"),
)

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


def auto_models(configured_providers: set[str]) -> list[str]:
    return [
        model for provider, model in _AUTO_MODELS if provider in configured_providers
    ]


def resolve_model() -> str | None:
    """The Transcription role's model, else one picked from the configured providers."""
    chosen = get_role_router().get_model_id(ModelRole.TRANSCRIPTION)
    if chosen:
        return chosen
    from suzent.core.providers.helpers import get_configured_provider_ids

    picked = auto_models(get_configured_provider_ids())
    return picked[0] if picked else None


def uses_transcription_endpoint(model: str) -> bool:
    name = model.partition("/")[2].lower()
    return "whisper" in name or "transcribe" in name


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
        if uses_transcription_endpoint(model):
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
