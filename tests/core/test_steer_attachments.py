"""Steering with an image used to drop it: steer-send never read files."""

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic_ai import BinaryContent
from pydantic_ai.messages import ModelRequest
from starlette.requests import Request

from suzent.core import chat_processor
from suzent.core.chat_processor import (
    ChatProcessor,
    _rebuild_display_messages,
    build_steering_text,
)
from suzent.core.system_reminder import make_user_prompt_part


async def _run_steer(
    monkeypatch: pytest.MonkeyPatch, files: list[dict] | None
) -> dict[str, Any]:
    import suzent.core.run_state as run_state
    import suzent.core.task_registry as task_registry

    monkeypatch.setattr(run_state, "cancel_and_wait", AsyncMock())
    monkeypatch.setattr(task_registry, "wait_for_background_task_prefix", AsyncMock())
    db = MagicMock()
    db.get_chat.return_value = None
    monkeypatch.setattr(chat_processor, "get_database", lambda: db)

    captured: dict[str, Any] = {}

    async def fake_process_turn(**kwargs: Any):
        captured.update(kwargs)
        yield "done"

    processor = ChatProcessor.__new__(ChatProcessor)
    monkeypatch.setattr(processor, "process_turn", fake_process_turn)

    chunks = [
        chunk
        async for chunk in processor.process_steer(
            chat_id="chat-1", user_id="u", steer_message="look here", files=files
        )
    ]
    assert chunks == ["done"]
    return captured


async def test_steer_forwards_files_with_the_steering_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = [{"path": "/uploads/shot.png", "filename": "shot.png"}]
    captured = await _run_steer(monkeypatch, files)

    assert captured["files"] == files
    assert captured["_runtime_prompt_prefix"] == build_steering_text("look here")
    # The steering text rides the attachments' request instead of its own.
    assert captured["_message_history_override"] == []


async def test_steer_without_files_keeps_its_own_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = await _run_steer(monkeypatch, None)

    assert captured["_runtime_prompt_prefix"] == ""
    history = captured["_message_history_override"]
    assert len(history) == 1
    assert "look here" in history[0].parts[0].content


def test_steer_with_image_shows_as_one_user_message() -> None:
    prompt = (
        build_steering_text("look here")
        + "\n\n\n[User attached an image: /uploads/shot.png]"
    )
    request = ModelRequest(
        parts=[
            make_user_prompt_part(
                [prompt, BinaryContent(data=b"x", media_type="image/png")],
                runtime_authored=True,
            )
        ]
    )

    rows = [
        row for row in _rebuild_display_messages([request]) if row["role"] == "user"
    ]

    assert len(rows) == 1
    assert rows[0]["content"] == "look here"
    assert [f["path"] for f in rows[0]["files"]] == ["/uploads/shot.png"]


def _json_request(payload: object, path: str = "/chat/steer-send") -> Request:
    async def receive():
        return {
            "type": "http.request",
            "body": json.dumps(payload).encode(),
            "more_body": False,
        }

    return Request(
        {"type": "http", "method": "POST", "path": path, "headers": []}, receive
    )


async def test_steer_route_rejects_non_list_files_and_mentions() -> None:
    from suzent.routes.chat_routes import steer_chat_send

    resp = await steer_chat_send(
        _json_request({"chat_id": "chat-1", "message": "hi", "files": "not-a-list"})
    )
    assert resp.status_code == 400

    resp2 = await steer_chat_send(
        _json_request(
            {"chat_id": "chat-1", "message": "hi", "file_mentions": {"path": "a"}}
        )
    )
    assert resp2.status_code == 400


async def test_steer_route_accepts_files_only_and_forwards_attachments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.core import stream_registry
    from suzent.routes import chat_routes

    stream_registry.background_queues.clear()
    files = [{"path": "/uploads/shot.png", "filename": "shot.png"}]
    mentions = [{"path": "/workspace/a.py", "name": "a.py", "kind": "file"}]

    prewrite_calls: list[tuple] = []
    steer_calls: list[dict[str, Any]] = []
    done = asyncio.Event()

    def fake_prewrite(chat_id: str, message: str, files_arg=None):
        prewrite_calls.append((chat_id, message, files_arg))
        return message, True

    async def fake_process_steer(self, **kwargs: Any):
        steer_calls.append(kwargs)
        done.set()
        yield "data: ok\n\n"

    monkeypatch.setattr(chat_routes, "prewrite_prompt", fake_prewrite)
    monkeypatch.setattr(chat_routes, "stop_stream", lambda *a, **k: None)
    monkeypatch.setattr(chat_routes, "_resolve_chat_runtime", lambda *a, **k: "native")
    monkeypatch.setattr("suzent.agent_manager.build_agent_config", lambda cfg, **k: cfg)
    monkeypatch.setattr(ChatProcessor, "process_steer", fake_process_steer)

    try:
        resp = await chat_routes.steer_chat_send(
            _json_request(
                {
                    "chat_id": "chat-1",
                    "message": "",
                    "files": files,
                    "file_mentions": mentions,
                }
            )
        )
        assert resp.status_code == 202
        await asyncio.wait_for(done.wait(), timeout=2.0)
        assert prewrite_calls == [("chat-1", "", files)]
        assert steer_calls[0]["files"] == files
        assert steer_calls[0]["file_mentions"] == mentions
    finally:
        stream_registry.background_queues.clear()


async def test_acp_steer_forwards_files_and_mentions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.acp import runtime as acp_runtime

    fake_mgr = MagicMock()
    fake_mgr.cancel = AsyncMock()
    monkeypatch.setattr(acp_runtime, "get_acp_manager", lambda: fake_mgr)

    captured: dict[str, Any] = {}

    async def fake_turn(chat_id, message, config_override=None, **kwargs):
        captured.update(
            {
                "chat_id": chat_id,
                "message": message,
                "config_override": config_override,
                **kwargs,
            }
        )
        yield "event"

    monkeypatch.setattr(acp_runtime, "stream_acp_turn", fake_turn)

    files = [{"path": "/uploads/shot.png", "filename": "shot.png"}]
    mentions = [{"path": "/workspace/a.py", "name": "a.py", "kind": "file"}]
    events = [
        e
        async for e in acp_runtime.stream_acp_steer(
            "chat-acp",
            "look here",
            files=files,
            file_mentions=mentions,
            prewritten=True,
        )
    ]
    assert events == ["event"]
    assert captured["files"] == files
    assert captured["file_mentions"] == mentions
    assert captured["prewritten"] is True
