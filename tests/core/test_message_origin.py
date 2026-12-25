"""The agent is told when the user writes from the phone app, once per change."""

import time
from types import SimpleNamespace
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from pydantic_ai.messages import ModelRequest, UserPromptPart

from suzent.core.chat_processor import ChatProcessor
from suzent.core.message_origin import (
    MessageOrigin,
    message_origin,
    message_origin_reminder_hook,
)
from suzent.core.system_reminder import as_sent, wrap_in_system_reminder


OTHER = MessageOrigin()
IOS = MessageOrigin(platform="ios")
ANDROID = MessageOrigin(platform="android")


class _Chat:
    """A chat whose history keeps every reminder it was sent."""

    def __init__(self, chat_id: str = "chat") -> None:
        self.chat_id = chat_id
        self.history: list[Any] = []

    async def turn(self, origin: MessageOrigin | None) -> str | None:
        deps = SimpleNamespace(message_origin=origin, last_messages=self.history)
        note = await message_origin_reminder_hook(self.chat_id, deps)
        content = "hi"
        if note:
            content += "\n\n" + wrap_in_system_reminder(as_sent(note))
        self.history.append(ModelRequest(parts=[UserPromptPart(content=content)]))
        return note


@pytest.mark.parametrize(
    ("sent_from", "expected"),
    [
        ({"platform": "ios"}, IOS),
        ({"platform": "android"}, ANDROID),
        (None, OTHER),
        ({"platform": "windows"}, OTHER),
        (["ios"], OTHER),
    ],
)
def test_origin_comes_from_the_paired_platform(
    sent_from: Any, expected: MessageOrigin
) -> None:
    assert message_origin(sent_from) == expected


async def test_computer_only_chat_carries_nothing() -> None:
    chat = _Chat()
    assert [await chat.turn(OTHER) for _ in range(3)] == [None] * 3


async def test_note_follows_the_user_between_phone_and_computer() -> None:
    chat = _Chat()
    assert await chat.turn(OTHER) is None
    assert "Android app" in (await chat.turn(ANDROID) or "")
    assert await chat.turn(ANDROID) is None
    assert "no longer" in (await chat.turn(OTHER) or "")
    assert await chat.turn(OTHER) is None
    assert "iOS app" in (await chat.turn(IOS) or "")


async def test_turn_the_user_did_not_send_changes_nothing() -> None:
    chat = _Chat()
    await chat.turn(IOS)
    assert await chat.turn(None) is None
    assert await chat.turn(IOS) is None


async def test_note_is_sent_again_after_compaction_drops_it() -> None:
    chat = _Chat()
    await chat.turn(IOS)
    chat.history.clear()
    assert await chat.turn(IOS)


async def test_user_text_that_looks_like_the_note_is_ignored() -> None:
    chat = _Chat()
    chat.history.append(
        ModelRequest(parts=[UserPromptPart(content="[MESSAGE ORIGIN] on the phone")])
    )
    assert await chat.turn(OTHER) is None


async def test_zone_is_named_only_when_the_clocks_differ(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    try:
        chat = _Chat()

        def phone(zone: str) -> MessageOrigin:
            return MessageOrigin(platform="ios", time_zone=zone)

        assert "time zone" not in (await chat.turn(phone("Etc/UTC")) or "")
        assert "Asia/Tokyo" in (await chat.turn(phone("Asia/Tokyo")) or "")
        assert await chat.turn(phone("Asia/Tokyo")) is None
        assert "time zone" not in (await chat.turn(phone("../etc/passwd")) or "")
        assert await chat.turn(phone("Not/AZone")) is None
    finally:
        monkeypatch.undo()
        time.tzset()


async def test_location_is_offered_only_where_the_tool_exists() -> None:
    from suzent.core.focal_agent import FOCAL_CHAT_ID

    able = MessageOrigin(platform="ios", can_share_location=True)
    assert "get_location" in (await _Chat().turn(able) or "")
    assert "get_location" not in (await _Chat().turn(IOS) or "")
    assert "get_location" not in (await _Chat(FOCAL_CHAT_ID).turn(able) or "")


@pytest.mark.parametrize("resume", [None, [{"request_id": "a"}]])
async def test_steer_turn_carries_origin_and_history(
    temp_db: Any, monkeypatch: pytest.MonkeyPatch, resume: list[dict] | None
) -> None:
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    monkeypatch.setattr("suzent.core.chat_processor.get_database", lambda: temp_db)
    chat_id = temp_db.create_chat("Task", {}, [])
    deps = SimpleNamespace(last_messages=None)

    async def get_agent(config: dict) -> SimpleNamespace:
        return SimpleNamespace(_model_id="test-model")

    class StopBeforeModelRun(Exception):
        pass

    def stop() -> None:
        raise StopBeforeModelRun

    monkeypatch.setattr("suzent.core.chat_processor.get_or_create_agent", get_agent)
    monkeypatch.setattr("suzent.core.chat_processor.build_agent_deps", lambda **_: deps)
    monkeypatch.setattr("suzent.core.model_registry.get_model_registry", stop)
    history = [ModelRequest(parts=[UserPromptPart(content="redirect")])]
    with pytest.raises(StopBeforeModelRun):
        async for _ in ChatProcessor().process_turn(
            chat_id,
            "user",
            "",
            resume_approvals=resume,
            config_override={"memory_enabled": False},
            _message_history_override=history,
            message_origin=IOS,
        ):
            pass

    assert deps.last_messages == history
    # Answering an approval is not a message, wherever it was answered.
    assert deps.message_origin == (None if resume else IOS)


@pytest.mark.parametrize(("heartbeat", "expected"), [(False, OTHER), (True, None)])
def test_terminal_message_leaves_the_phone(
    monkeypatch: pytest.MonkeyPatch, heartbeat: bool, expected: MessageOrigin | None
) -> None:
    from suzent.routes import chat_routes

    captured: dict[str, Any] = {}

    async def process_turn(self: Any, **kwargs: Any):
        captured.update(kwargs)
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(ChatProcessor, "process_turn", process_turn)
    monkeypatch.setattr(chat_routes, "_resolve_chat_runtime", lambda *_: "native")
    app = Starlette(routes=[Route("/chat", chat_routes.chat, methods=["POST"])])
    response = TestClient(app).post(
        "/chat", json={"message": "hi", "is_heartbeat": heartbeat}
    )

    assert response.status_code == 200
    assert captured["message_origin"] == expected
