"""Live dictation: stream the mic to a speech model and show words as they come.

Gemini's live transcription models (``gemini/*transcribe*live*``) take 16 kHz
PCM over a Live API session and send back two kinds of text: an interim guess
for the words being spoken now, and a final transcript for each finished
utterance.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field

from suzent.logger import get_logger

logger = get_logger(__name__)

SAMPLE_RATE = 16000
_MIME = f"audio/pcm;rate={SAMPLE_RATE}"
# After the mic stops, the model still finalizes the last utterance.
_FINAL_WAIT_S = 8.0
# Silence that counts as "nothing more is coming" once the last words are final.
_SETTLE_S = 0.4
# A clip sent faster than real time can take this long to get any answer.
_FIRST_ANSWER_S = 3.0
_TRAILING_SILENCE_S = 1.5
_CJK_CLASS = r"\u3000-\u9fff\uac00-\ud7af\uff00-\uffef"
_CJK = re.compile(f"[{_CJK_CLASS}]")
# Streaming text arrives in pieces joined by spaces, even inside Chinese.
_SPACE_BY_CJK = re.compile(f"(?<=[{_CJK_CLASS}])\\s+|\\s+(?=[{_CJK_CLASS}])")


def is_live_transcription(model: str) -> bool:
    """A Gemini speech-to-text model that streams, judged by name."""
    provider, _, name = model.partition("/")
    name = name.lower()
    return provider == "gemini" and "transcribe" in name and "live" in name


def tidy(text: str) -> str:
    return _SPACE_BY_CJK.sub("", text.strip())


def join_text(left: str, right: str) -> str:
    """Join utterances with a space, except between CJK characters."""
    left, right = left.rstrip(), right.strip()
    if not left or not right:
        return left or right
    if _CJK.match(left[-1]) or _CJK.match(right[0]):
        return left + right
    return f"{left} {right}"


@dataclass
class Transcript:
    """Finished utterances plus the guess for the one being spoken."""

    final: str = ""
    interim: str = ""
    finals: int = 0
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    def add_final(self, text: str) -> None:
        self.final = join_text(self.final, tidy(text))
        self.interim = ""
        self.finals += 1
        self.changed.set()

    def set_interim(self, text: str) -> None:
        self.interim = tidy(text)
        self.changed.set()

    @property
    def text(self) -> str:
        return join_text(self.final, self.interim)


def _language_codes(language: str) -> list[str] | None:
    return [language.strip()] if language.strip() else None


async def stream_transcript(
    model: str,
    api_key: str,
    audio: AsyncIterator[bytes],
    language: str = "",
    on_update: Callable[[Transcript], Awaitable[None]] | None = None,
) -> str:
    """Send PCM16 chunks from ``audio`` and return the whole transcript.

    ``audio`` ending means the speaker is done; ``on_update`` sees the text
    each time it changes.
    """
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.TEXT],
        input_audio_transcription=types.AudioTranscriptionConfig(
            language_codes=_language_codes(language)
        ),
    )
    transcript = Transcript()
    model_name = model.partition("/")[2]

    async with client.aio.live.connect(model=model_name, config=config) as session:

        async def send() -> None:
            async for chunk in audio:
                if chunk:
                    await session.send_realtime_input(
                        audio=types.Blob(data=chunk, mime_type=_MIME)
                    )
            await session.send_realtime_input(audio_stream_end=True)

        async def receive() -> None:
            while True:
                async for message in session.receive():
                    content = message.server_content
                    if content is None:
                        continue
                    final = content.input_transcription
                    interim = content.interim_input_transcription
                    if final and final.text:
                        transcript.add_final(final.text)
                    elif interim and interim.text is not None:
                        transcript.set_interim(interim.text)
                    else:
                        continue
                    if on_update:
                        await on_update(transcript)

        receiver = asyncio.create_task(receive())
        try:
            sender = asyncio.create_task(send())
            done, _ = await asyncio.wait(
                {sender, receiver}, return_when=asyncio.FIRST_COMPLETED
            )
            if receiver in done:
                sender.cancel()
                receiver.result()
                return transcript.text
            sender.result()
            await _settle(transcript, receiver)
        finally:
            receiver.cancel()
    return transcript.text


async def _settle(transcript: Transcript, receiver: asyncio.Task) -> None:
    """Wait for the last utterance to be finalized, or give up and keep the guess.

    Done once everything heard is final and the model has gone quiet, but
    only after a final arrived since the audio ended or, when none does, the
    model had time to answer a clip that was sent all at once.
    """
    loop = asyncio.get_running_loop()
    stopped_at = loop.time()
    deadline = stopped_at + _FINAL_WAIT_S
    finals_at_stop = transcript.finals
    while loop.time() < deadline and not receiver.done():
        transcript.changed.clear()
        try:
            await asyncio.wait_for(
                transcript.changed.wait(),
                timeout=min(_SETTLE_S, deadline - loop.time()),
            )
        except TimeoutError:
            answered = transcript.finals > finals_at_stop
            waited = loop.time() - stopped_at >= _FIRST_ANSWER_S
            if not transcript.interim and (answered or waited):
                return
    if receiver.done() and not receiver.cancelled():
        receiver.result()


async def transcribe_pcm(model: str, api_key: str, pcm: bytes, language: str) -> str:
    """Transcribe a whole recording through a live model."""

    # Trailing silence tells the model the speaker paused, so it finalizes
    # instead of leaving the last words as a guess.
    padded = pcm + b"\x00\x00" * int(SAMPLE_RATE * _TRAILING_SILENCE_S)

    async def chunks() -> AsyncIterator[bytes]:
        step = SAMPLE_RATE * 2 // 10
        for start in range(0, len(padded), step):
            yield padded[start : start + step]

    return await stream_transcript(model, api_key, chunks(), language)
