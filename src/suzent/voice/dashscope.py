"""DashScope Omni's image buffer on the OpenAI realtime transport."""

import asyncio
import base64
import time
from collections.abc import Callable
from io import BytesIO
from typing import Any

from PIL import Image
from pydantic_ai.messages import BinaryAudio, BinaryImage
from pydantic_ai.realtime._openai_protocol import (
    ACTIVE_RESPONSE_ERROR_CODE,
    client_event_id,
)
from pydantic_ai.realtime.codec import InputRejected, RealtimeCodecEvent, RealtimeInput
from pydantic_ai.realtime.openai import OpenAIRealtimeConnection, OpenAIRealtimeModel

from suzent.logger import get_logger

logger = get_logger(__name__)


def _encode_frame(data: bytes) -> str | None:
    # Keep the base64 payload below 256 KB even with decimal units.
    limit = 190_000
    try:
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            image.load()
            if (
                max(image.size) <= 1920
                and min(image.size) <= 1080
                and len(data) <= limit
            ):
                return base64.b64encode(data).decode("ascii")
            for width, height in ((1280, 720), (960, 540), (640, 360)):
                image.thumbnail(
                    (width, height) if image.width >= image.height else (height, width)
                )
                output = BytesIO()
                image.save(output, "JPEG", quality=80)
                if output.tell() <= limit:
                    return base64.b64encode(output.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return None


class DashScopeRealtimeConnection(OpenAIRealtimeConnection):
    _provider_label = "DashScope Omni"
    _supports_tool_result_images = False
    share_frames: Callable[[], bool] | None = None
    _audio_socket: object | None = None
    _next_frame_at = 0.0

    def _normalize_error_frame(self, data: dict[str, Any]) -> dict[str, Any]:
        """Fill OpenAI error fields DashScope omits (code & echoed client event_id).

        Live-verified against DashScope `qwen3.5-omni-plus-realtime`: concurrent
        `response.create` frames return `{"type": "invalid_request_error",
        "message": "Conversation already has an active response"}` with neither
        `code` nor `event_id`. Without them, `OpenAIRealtimeConnection` cannot
        match the refused request to retry it after the active turn ends and
        surfaces a spurious session error instead.
        """
        raw_error = data.get("error")
        if not isinstance(raw_error, dict):
            return data
        error = dict(raw_error)
        error.setdefault("type", "server_error")
        message = str(error.get("message") or "")
        if (
            not error.get("code")
            and "already has an active response" in message.lower()
        ):
            error["code"] = ACTIVE_RESPONSE_ERROR_CODE
            if not error.get("event_id"):
                if self._request_in_flight is not None:
                    error["event_id"] = client_event_id(
                        "response", self._request_in_flight[0]
                    )
                elif (
                    self._response_active
                    and not self._response_started
                    and self._response_request_inputs
                ):
                    error["event_id"] = client_event_id(
                        "response", self._response_request_inputs
                    )
        normalized = dict(data)
        normalized.setdefault("event_id", "")
        normalized["error"] = error
        return normalized

    async def _handle_error(self, data: dict[str, Any]) -> list[InputRejected] | None:
        return await super()._handle_error(self._normalize_error_frame(data))

    def _map_event(self, data: dict[str, Any]) -> RealtimeCodecEvent | None:
        if data.get("type") == "error":
            data = self._normalize_error_frame(data)
        return super()._map_event(data)

    async def send(self, content: RealtimeInput) -> None:
        socket = self._ws
        if not isinstance(content, BinaryImage):
            await super().send(content)
            if isinstance(content, BinaryAudio) and content.data:
                self._audio_socket = socket
            return

        # Keep OpenAI's input indices aligned even when an image is dropped.
        self._inputs_received += 1
        # A reconnected socket needs its own audio append. Never queue stale frames.
        if (
            self._audio_socket is not socket
            or self.share_frames is None
            or not self.share_frames()
            or time.monotonic() < self._next_frame_at
        ):
            return
        image = await asyncio.to_thread(_encode_frame, content.data)
        if not image:
            logger.debug("Skipped invalid or oversized Omni screen frame")
            return
        now = time.monotonic()
        if (
            self._ws is not socket
            or not self.share_frames()
            or now < self._next_frame_at
        ):
            return
        self._next_frame_at = now + 1.0
        await self._send_event({"type": "input_image_buffer.append", "image": image})


class DashScopeRealtimeModel(OpenAIRealtimeModel):
    _connection_type = DashScopeRealtimeConnection
    share_frames: Callable[[], bool] | None = None

    def _build_connection(
        self, *args: Any, **kwargs: Any
    ) -> DashScopeRealtimeConnection:
        connection = super()._build_connection(*args, **kwargs)
        assert isinstance(connection, DashScopeRealtimeConnection)
        connection.share_frames = self.share_frames
        return connection
