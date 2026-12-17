"""A desktop turn reports STREAM_END once its snapshot lands, not after post-processing."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from suzent.core.chat_processor import ChatProcessor
from suzent.core.stream_registry import background_queues, register_background_stream

CHAT_ID = "chat-stream-end"


class _FakeDB:
    def get_chat(self, chat_id, **_):
        return None

    def get_chat_config(self, chat_id):
        return {}


def _install_turn(
    monkeypatch: pytest.MonkeyPatch,
    *,
    snapshot_revision: Optional[int],
    post_process_result: bool,
) -> asyncio.Event:
    """Patch a process_turn whose post-processing blocks until released."""
    release = asyncio.Event()
    deps = SimpleNamespace(
        last_messages=None,
        cancel_event=None,
        is_suspended=False,
        inline_a2ui_surfaces={},
        context_sources={},
        streamed_message=None,
    )

    class FakeAgent:
        _model_id = "model-test"
        _tool_names: list[str] = []
        _last_messages: list[Any] = []

    async def fake_get_or_create_agent(config):
        return FakeAgent()

    async def fake_stream(*args, **kwargs):
        yield 'data: {"type": "TEXT_MESSAGE_CONTENT", "delta": "ok"}\n\n'
        deps.streamed_message = {"_streaming_run_id": "run", "role": "assistant"}

    async def fake_snapshot(self, chat_id, messages, model_id, tool_names, **_):
        return snapshot_revision

    async def fake_post_process(self, **_):
        await release.wait()
        return post_process_result

    async def fake_register(coro, task_id=None, description="", allow_overflow=False):
        return asyncio.create_task(coro)

    async def no_wait(prefix, timeout=None):
        return None

    async def fake_settle_turn(*args, **kwargs):
        return None

    monkeypatch.setattr(
        "suzent.core.task_registry.wait_for_background_task_prefix", no_wait
    )
    monkeypatch.setattr(
        "suzent.core.task_registry.register_background_task", fake_register
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.get_or_create_agent", fake_get_or_create_agent
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.build_agent_deps", lambda *a, **k: deps
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.stream_agent_responses", fake_stream
    )
    monkeypatch.setattr(ChatProcessor, "_persist_agent_state_snapshot", fake_snapshot)
    monkeypatch.setattr(ChatProcessor, "_post_process_turn", fake_post_process)
    monkeypatch.setattr("suzent.core.live_turn.settle_turn", fake_settle_turn)
    monkeypatch.setattr("suzent.core.chat_processor.get_database", lambda: _FakeDB())
    return release


async def _run_turn(is_heartbeat: bool = False):
    queue = register_background_stream(CHAT_ID)
    async for chunk in ChatProcessor().process_turn(
        chat_id=CHAT_ID,
        user_id="user-1",
        message_content="hello",
        is_heartbeat=is_heartbeat,
    ):
        queue.put_nowait(chunk)
    queue.put_nowait(None)
    return queue.replay


async def _stream_end(replay, timeout: float) -> dict:
    subscription = replay.subscribe()
    try:
        while True:
            frame = await asyncio.wait_for(anext(subscription), timeout)
            if frame.startswith("data: "):
                event = json.loads(frame.removeprefix("data: "))
                if event["type"] == "STREAM_END":
                    return event
    finally:
        await subscription.aclose()


@pytest.fixture(autouse=True)
def _clean_registry():
    yield
    background_queues.pop(CHAT_ID, None)


async def test_stream_end_arrives_before_post_processing_completes(monkeypatch):
    release = _install_turn(monkeypatch, snapshot_revision=3, post_process_result=True)
    replay = await _run_turn()

    end = await _stream_end(replay, timeout=1.0)

    assert end["persisted"] is True
    assert not release.is_set()
    release.set()


async def test_failed_snapshot_waits_for_post_processing_and_reports_its_result(
    monkeypatch,
):
    release = _install_turn(
        monkeypatch, snapshot_revision=None, post_process_result=False
    )
    replay = await _run_turn()

    with pytest.raises(asyncio.TimeoutError):
        await _stream_end(replay, timeout=0.2)
    assert replay.persisted is False

    release.set()
    end = await _stream_end(replay, timeout=1.0)
    assert end["persisted"] is False


async def test_heartbeat_waits_for_post_processing(monkeypatch):
    release = _install_turn(monkeypatch, snapshot_revision=3, post_process_result=True)
    replay = await _run_turn(is_heartbeat=True)

    with pytest.raises(asyncio.TimeoutError):
        await _stream_end(replay, timeout=0.2)

    release.set()
    end = await _stream_end(replay, timeout=1.0)
    assert end["persisted"] is True
