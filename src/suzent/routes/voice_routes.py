"""Realtime voice and dictation routes."""

from __future__ import annotations

import json
import uuid

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.websockets import WebSocket, WebSocketDisconnect

from suzent.auth_boundary import voice_origin_allowed
from suzent.database import get_database
from suzent.logger import get_logger
from suzent.voice.realtime import VoiceBridge

logger = get_logger(__name__)


async def voice_websocket_endpoint(websocket: WebSocket) -> None:
    if not voice_origin_allowed(
        websocket.headers.get("origin"), websocket.headers.get("host", "")
    ):
        await websocket.close(code=1008)
        return

    db = get_database()
    requested_chat_id = (websocket.query_params.get("chat_id") or "").strip()
    chat_id = (
        requested_chat_id
        if requested_chat_id and db.get_chat(requested_chat_id)
        else uuid.uuid4().hex
    )
    created = db.get_chat(chat_id) is None
    if created:
        from suzent.permissions.context import seed_default_permission_mode

        config: dict = {}
        seed_default_permission_mode(config)
        # An unknown project falls back to the default one, as plain chats do.
        project_id = (websocket.query_params.get("project_id") or "").strip()
        if project_id and db.get_project(project_id) is None:
            project_id = ""
        db.create_chat(
            title="Voice conversation",
            config=config,
            chat_id=chat_id,
            project_id=project_id or None,
        )

    await websocket.accept()
    bridge_factory = getattr(websocket.app.state, "voice_bridge_factory", VoiceBridge)
    bridge = bridge_factory(websocket, chat_id)
    try:
        await bridge.run()
    finally:
        if created:
            await discard_unused_voice_chat(bridge, chat_id)


async def discard_unused_voice_chat(bridge: VoiceBridge, chat_id: str) -> None:
    """After a call that created its chat, drop that chat if nothing reached Suzent."""
    if not bridge.router.delegated and not getattr(bridge, "desktop_acted", False):
        # Shield cleanup so a cancelled ASGI task (e.g. abrupt disconnect or
        # test client teardown) still removes the unused chat.
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(_discard_if_empty, chat_id)


def _discard_if_empty(chat_id: str) -> None:
    """Drop the chat a call created when nothing was ever sent to Suzent.

    A call that only chatted with the front desk leaves no messages, and an
    empty "Voice conversation" in the chat list is just clutter.
    """
    from suzent.core.stream_registry import is_background_streaming

    db = get_database()
    chat = db.get_chat(chat_id)
    if chat is None or chat.messages or is_background_streaming(chat_id):
        return
    db.delete_chat(chat_id)
    logger.debug("Voice call {} sent nothing to Suzent; empty chat removed", chat_id)


async def dictation_endpoint(request: Request) -> JSONResponse:
    """POST /voice/transcribe — a WAV clip in, its text out, for the composer."""
    from suzent.voice.dictation import MAX_AUDIO_BYTES, DictationError, transcribe
    from suzent.voice.settings import get_voice_settings

    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_AUDIO_BYTES:
        return JSONResponse({"code": "too_long"}, status_code=413)
    body = await request.body()
    if len(body) > MAX_AUDIO_BYTES:
        return JSONResponse({"code": "too_long"}, status_code=413)
    if body[:4] != b"RIFF" or body[8:12] != b"WAVE":
        return JSONResponse({"code": "bad_audio"}, status_code=400)
    try:
        text = await transcribe(body, get_voice_settings().realtime_language)
    except DictationError as exc:
        status = 409 if exc.code in ("no_model", "no_api_key") else 502
        return JSONResponse({"code": exc.code, "detail": str(exc)}, status_code=status)
    return JSONResponse({"text": text})


async def live_dictation_websocket(websocket: WebSocket) -> None:
    """/ws/dictate — PCM16 16 kHz in, the transcript so far out, as it's spoken.

    The client sends binary audio frames, then ``{"type": "stop"}``. The
    server answers with ``{"type": "text", "text"}`` updates and one
    ``{"type": "done", "text"}`` or ``{"type": "error", "code"}``.
    """
    from suzent.core.providers.helpers import resolve_api_key
    from suzent.voice.dictation import resolve_model
    from suzent.voice.live_dictation import (
        Transcript,
        is_live_transcription,
        stream_transcript,
    )
    from suzent.voice.settings import get_voice_settings

    if not voice_origin_allowed(
        websocket.headers.get("origin"), websocket.headers.get("host", "")
    ):
        await websocket.close(code=1008)
        return
    await websocket.accept()

    model = await anyio.to_thread.run_sync(resolve_model)
    if not model or not is_live_transcription(model):
        await websocket.send_json({"type": "error", "code": "no_model"})
        await websocket.close()
        return
    api_key = await anyio.to_thread.run_sync(resolve_api_key, "gemini")
    if not api_key:
        await websocket.send_json({"type": "error", "code": "no_api_key"})
        await websocket.close()
        return

    async def audio():
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            if message.get("bytes"):
                yield message["bytes"]
            elif message.get("text") and _is_stop(message["text"]):
                return

    async def send_update(transcript: Transcript) -> None:
        await websocket.send_json({"type": "text", "text": transcript.text})

    try:
        await websocket.send_json({"type": "ready"})
        text = await stream_transcript(
            model,
            api_key,
            audio(),
            get_voice_settings().realtime_language,
            on_update=send_update,
        )
        await websocket.send_json({"type": "done", "text": text})
    except WebSocketDisconnect:
        return
    except Exception as exc:
        logger.warning("Live dictation with {} failed: {}", model, exc)
        try:
            await websocket.send_json({"type": "error", "code": "failed"})
        except Exception:
            return
    try:
        await websocket.close()
    except Exception:
        return


def _is_stop(text: str) -> bool:
    try:
        return json.loads(text).get("type") == "stop"
    except (ValueError, AttributeError):
        return False
