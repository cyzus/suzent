import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import ModelRequest, UserPromptPart

from suzent.core.agent_serializer import deserialize_state, serialize_state
from suzent.core.commands import CommandContext, dispatch
from suzent.core.retry import apply_retry_checkpoint, save_retry_checkpoint
from suzent.database import ChatDatabase
from suzent.routes.commands_routes import get_commands


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ChatDatabase]:
    database = ChatDatabase(str(tmp_path / "chats.db"))
    monkeypatch.setattr("suzent.database.get_database", lambda: database)
    monkeypatch.setattr("suzent.streaming.get_database", lambda: database)
    yield database


def _chat_with_history(db: ChatDatabase) -> str:
    state = serialize_state([ModelRequest(parts=[UserPromptPart(content="secret")])])
    chat_id = db.create_chat(
        title="Chat",
        config={"_pending_approvals": [{"toolCallId": "call-1"}]},
        messages=[{"role": "user", "content": "secret"}],
        agent_state=state,
        context_usage={"context_tokens": 500, "total_tokens": 500},
    )
    save_retry_checkpoint(
        chat_id, state, [{"role": "user", "content": "secret"}], "again", [], {}
    )
    return chat_id


async def _clear(chat_id: str) -> str | None:
    return await dispatch(
        CommandContext(chat_id=chat_id, user_id="user", surface="frontend"), "/clear"
    )


async def test_clear_empties_the_history_sent_to_the_model(db: ChatDatabase) -> None:
    chat_id = _chat_with_history(db)
    revision = db.get_chat(chat_id).state_revision

    assert "cleared" in (await _clear(chat_id) or "")

    chat = db.get_chat(chat_id)
    assert chat.messages == []
    # A stored empty state, so the next turn does not rebuild one from the
    # display rows this command is about to be added to.
    assert chat.agent_state
    assert deserialize_state(chat.agent_state)["message_history"] == []
    assert chat.state_revision > revision
    assert chat.context_usage["context_tokens"] == 0
    assert not chat.config.get("_pending_approvals")


async def test_retry_cannot_bring_cleared_history_back(db: ChatDatabase) -> None:
    chat_id = _chat_with_history(db)
    await _clear(chat_id)

    assert apply_retry_checkpoint(chat_id) is None
    assert db.get_chat(chat_id).messages == []

    save_retry_checkpoint(chat_id, None, [], "fresh", [], {})
    assert apply_retry_checkpoint(chat_id)["user_message"] == "fresh"


async def test_clear_reports_a_missing_chat(db: ChatDatabase) -> None:
    assert await _clear("missing") == "No active session to clear."


async def _menu(surface: str) -> set[str]:
    response = await get_commands(SimpleNamespace(query_params={"surface": surface}))
    return {command["name"] for command in json.loads(response.body)}


async def test_desktop_menu_leaves_out_commands_the_app_covers() -> None:
    covered = {"help", "status", "model", "fork", "node"}

    desktop = await _menu("frontend")
    assert not covered & desktop
    assert {"clear", "compact", "goal", "subgoal", "skill"} <= desktop
    assert covered <= await _menu("cli")
    assert covered - {"node"} <= await _menu("social")


async def test_commands_left_out_of_the_menu_still_run_and_show_in_help() -> None:
    context = CommandContext(chat_id="chat", user_id="user", surface="frontend")
    listing = await dispatch(context, "/help")
    assert listing is not None
    for command in ("/status", "/model", "/fork", "/node"):
        assert command in listing
