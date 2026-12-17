"""Agent-state saves that cost what changed, not the whole history."""

from dataclasses import replace

import pytest
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_core import to_jsonable_python
from sqlmodel import Session

from suzent.core import agent_serializer
from suzent.core.agent_serializer import deserialize_state, dump_state, serialize_state
from suzent.database import ChatDatabase
from suzent.database.chat_log import DumpedState, state_bytes


class CrashBeforeCommit(BaseException):
    """Stands in for the process dying between the log append and the commit."""


def _build_turn(index: int) -> list:
    call_id = f"call-{index}"
    return [
        ModelRequest(parts=[UserPromptPart(content=f"question {index}")]),
        ModelResponse(
            parts=[ToolCallPart("read_file", {"path": f"f{index}.py"}, call_id)]
        ),
        ModelRequest(parts=[ToolReturnPart("read_file", f"body {index}", call_id)]),
        ModelResponse(parts=[TextPart(content=f"answer {index}")]),
    ]


# Built once: messages carry creation timestamps, so equal turns must be the same.
_TURNS = [_build_turn(index) for index in range(6)]


def _turn(index: int) -> list:
    return list(_TURNS[index])


def _history(turns: int) -> list:
    return [message for index in range(turns) for message in _TURNS[index]]


def _history_events(db: ChatDatabase, chat_id: str, after: int) -> list[dict]:
    return [
        event
        for event in db.chat_log.events(chat_id)
        if event["seq"] > after
        and (event["type"].startswith("history.") or event["type"] == "state.set")
    ]


def _last_seq(db: ChatDatabase, chat_id: str) -> int:
    return db.chat_log.logged(chat_id)[1]


def _restore(db: ChatDatabase, chat_id: str) -> list:
    chat = db.get_chat(chat_id, dumped_state=True)
    return deserialize_state(chat.agent_state, chat_id=chat_id)["message_history"]


def _stored_history(db: ChatDatabase, chat_id: str) -> list:
    return deserialize_state(db.get_chat(chat_id).agent_state)["message_history"]


def _converted(monkeypatch) -> list[int]:
    """Record how many messages each dump converts."""
    counts: list[int] = []

    def counting(value, *args, **kwargs):
        counts.append(len(value))
        return to_jsonable_python(value, *args, **kwargs)

    monkeypatch.setattr("pydantic_core.to_jsonable_python", counting)
    return counts


@pytest.fixture
def chat(temp_db):
    agent_serializer._dumps.clear()
    chat_id = temp_db.create_chat(
        title="Tail saves",
        config={},
        agent_state=serialize_state(_history(5), model_id="test:model"),
    )
    yield temp_db, chat_id
    agent_serializer._dumps.clear()


def test_a_restored_state_is_the_logs_own_items(chat) -> None:
    db, chat_id = chat
    value = db.get_chat(chat_id, dumped_state=True).agent_state
    logged, _ = db.chat_log.logged(chat_id)

    assert isinstance(value, DumpedState)
    assert all(a is b for a, b in zip(value.history, logged["state"]["history"]))
    assert state_bytes(logged["state"]) == db.get_chat(chat_id).agent_state


def test_changing_restored_messages_leaves_the_log_cache_alone(chat) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id)
    history[1].parts[0].args["path"] = "changed.py"

    logged, _ = db.chat_log.logged(chat_id)
    assert logged["state"]["history"][1]["parts"][0]["args"] == {"path": "f0.py"}


def test_a_save_converts_and_logs_only_the_new_tail(chat, monkeypatch) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id)
    before = _last_seq(db, chat_id)
    converted = _converted(monkeypatch)

    history = history + _turn(5)[:3]
    db.update_chat(
        chat_id, agent_state=dump_state(history, model_id="test:model", chat_id=chat_id)
    )
    history = history + _turn(5)[3:]
    db.update_chat(
        chat_id, agent_state=dump_state(history, model_id="test:model", chat_id=chat_id)
    )

    assert converted == [3, 1]
    events = _history_events(db, chat_id, before)
    assert [event["type"] for event in events] == ["history.append"] * 4
    assert _stored_history(db, chat_id) == _history(6)


def test_an_unchanged_save_writes_nothing(chat) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id)
    before = _last_seq(db, chat_id)

    db.update_chat(
        chat_id, agent_state=dump_state(history, model_id="test:model", chat_id=chat_id)
    )

    assert _history_events(db, chat_id, before) == []


def test_compaction_is_one_splice(chat, monkeypatch) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id)
    before = _last_seq(db, chat_id)
    converted = _converted(monkeypatch)

    summary = ModelRequest(parts=[UserPromptPart(content="summary of turns 0-2")])
    compacted = [summary, *history[12:]]
    db.update_chat(
        chat_id,
        agent_state=dump_state(compacted, model_id="test:model", chat_id=chat_id),
    )

    assert converted == [1]
    events = _history_events(db, chat_id, before)
    assert [event["type"] for event in events] == ["history.splice"]
    assert events[0]["data"]["start"] == 0
    assert events[0]["data"]["delete"] == 12
    assert len(events[0]["data"]["insert"]) == 1
    assert _stored_history(db, chat_id) == compacted


def test_the_fork_boundary_rewrites_only_the_last_message(chat) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id)
    before = _last_seq(db, chat_id)

    last = history[-1]
    stamped = [
        *history[:-1],
        replace(last, metadata={"suzent_display_run_id": "run-1"}),
    ]
    db.update_chat(
        chat_id, agent_state=dump_state(stamped, model_id="test:model", chat_id=chat_id)
    )

    events = _history_events(db, chat_id, before)
    assert [event["type"] for event in events] == ["history.splice"]
    assert events[0]["data"]["start"] == len(history) - 1
    assert events[0]["data"]["delete"] == 1
    restored = _stored_history(db, chat_id)
    assert restored[-1].metadata == {"suzent_display_run_id": "run-1"}


def test_a_full_dump_records_a_message_changed_in_place(chat) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id)
    # A history processor sanitizing a stored part changes it in place.
    history[3].parts[0].content = "sanitized"

    db.update_chat(
        chat_id, agent_state=dump_state(history, model_id="test:model", chat_id=chat_id)
    )
    assert _stored_history(db, chat_id)[3].parts[0].content == "answer 0"

    db.update_chat(
        chat_id,
        agent_state=dump_state(
            history, model_id="test:model", chat_id=chat_id, reuse=False
        ),
    )
    assert _stored_history(db, chat_id)[3].parts[0].content == "sanitized"


def test_revision_checks_still_hold_for_dumped_state(chat) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id) + _turn(5)
    state = dump_state(history, model_id="test:model", chat_id=chat_id)

    revision = db.commit_snapshot_state(chat_id, state)
    stale = db.commit_snapshot_state(
        chat_id, state, expected_revision=(revision or 0) - 1
    )
    assert stale is None
    assert db.finalize_state_if_revision_matches(chat_id, revision - 1, state) is False
    assert db.finalize_state_if_revision_matches(chat_id, revision, state) is True
    assert _stored_history(db, chat_id) == _history(6)


def test_a_retry_rewinds_to_the_restored_state(chat) -> None:
    from suzent.core.retry import apply_retry_checkpoint, save_retry_checkpoint

    db, chat_id = chat
    before = db.get_chat(chat_id, dumped_state=True)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("suzent.database.get_database", lambda: db)
        checkpoint_id = save_retry_checkpoint(
            chat_id=chat_id,
            agent_state_before=before.agent_state,
            messages_before=list(before.messages or []),
            user_message="question 5",
            user_files=[],
            config_snapshot={},
        )
        assert checkpoint_id is not None
        # The restored state is the stored one, so the checkpoint only points
        # at a log position instead of carrying a copy.
        assert "seq" in db.get_retry_checkpoint(chat_id).before

        history = deserialize_state(before.agent_state, chat_id=chat_id)
        grown = history["message_history"] + _turn(5)
        db.commit_snapshot_state(
            chat_id, dump_state(grown, model_id="test:model", chat_id=chat_id)
        )
        assert len(_stored_history(db, chat_id)) == 24

        assert apply_retry_checkpoint(chat_id) is not None
    assert _stored_history(db, chat_id) == _history(5)


def test_a_save_a_crash_kept_out_of_sqlite_is_replayed_on_start(
    chat, monkeypatch
) -> None:
    db, chat_id = chat
    history = _restore(db, chat_id) + _turn(5)

    def crash(self) -> None:
        raise CrashBeforeCommit

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", crash)
        patch.setattr(db.chat_log, "undo", lambda pending: None)
        with pytest.raises(CrashBeforeCommit):
            db.update_chat(
                chat_id,
                agent_state=dump_state(history, model_id="test:model", chat_id=chat_id),
            )

    db.engine.dispose()
    reopened = ChatDatabase(str(db.db_path))
    try:
        assert _stored_history(reopened, chat_id) == _history(6)
        assert reopened.chat_log_differences(reopened.chat_log) == {}
    finally:
        reopened.engine.dispose()


def test_bytes_still_work_for_imports_and_clears(chat) -> None:
    db, chat_id = chat
    db.update_chat(chat_id, agent_state=serialize_state(_history(2)))
    assert _stored_history(db, chat_id) == _history(2)

    db.update_chat(chat_id, agent_state=b"")
    assert db.get_chat(chat_id).agent_state == b""
    assert db.get_chat(chat_id, dumped_state=True).agent_state == b""
