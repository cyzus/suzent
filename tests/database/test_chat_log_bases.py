"""Base events: snapshots appended to a chat log so reads skip its history."""

import re
import shutil
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from sqlmodel import select

from suzent.core.agent_serializer import serialize_state
from suzent.database import ChatDatabase
from suzent.database.chat_log import MEDIA_THRESHOLD, ChatEventLog, apply_event
from suzent.database.models import ChatLogPositionModel

_BASE_LINE = re.compile(rb'^\{"v": 1, "seq": \d+, "ts": "[^"]*", "type": "base", ')


def _state(turns: int) -> bytes:
    messages = []
    for index in range(turns):
        messages.append(ModelRequest(parts=[UserPromptPart(content=f"q{index}")]))
        messages.append(ModelResponse(parts=[TextPart(content=f"a{index}")]))
    return serialize_state(messages, model_id="test:model", tool_names=["bash"])


@pytest.fixture
def eager_bases(monkeypatch):
    """A base after every write, written before the write returns."""
    monkeypatch.setattr(ChatEventLog, "BASE_MIN_BYTES", 1)
    monkeypatch.setattr(ChatEventLog, "BASE_GROWTH_FACTOR", 0)
    monkeypatch.setattr(
        ChatDatabase,
        "_schedule_chat_base",
        lambda self, chat_id: self._write_chat_base(chat_id),
    )


def _replay(chat_log: ChatEventLog, chat_id: str, until_seq: int | None = None):
    """Fold every event but the bases, the way the log read before bases."""
    projection = None
    for event in chat_log.events(chat_id):
        if until_seq is not None and event["seq"] > until_seq:
            break
        projection = apply_event(projection, event)
    return projection


def _lines(chat_log: ChatEventLog, chat_id: str) -> list[bytes]:
    return chat_log.path(chat_id).read_bytes().split(b"\n")[:-1]


def _base_indexes(chat_log: ChatEventLog, chat_id: str) -> list[int]:
    return [
        index
        for index, line in enumerate(_lines(chat_log, chat_id))
        if _BASE_LINE.match(line)
    ]


def _without_bases(chat_log: ChatEventLog, chat_id: str, root: Path) -> ChatEventLog:
    """A copy of the log with every base removed, to read as the reference."""
    root.mkdir()
    if chat_log.media_root.exists():
        shutil.copytree(chat_log.media_root, root / ".media")
    plain = ChatEventLog(root)
    kept = [line for line in _lines(chat_log, chat_id) if not _BASE_LINE.match(line)]
    plain.path(chat_id).write_bytes(b"".join(line + b"\n" for line in kept))
    return plain


def _rewrite_line(chat_log: ChatEventLog, chat_id: str, index: int, new: bytes):
    lines = _lines(chat_log, chat_id)
    lines[index] = new
    chat_log.path(chat_id).write_bytes(b"".join(line + b"\n" for line in lines))


def _busy_chat(db: ChatDatabase) -> str:
    """A chat that went through every kind of write the log records."""
    image = "data:image/png;base64," + "A" * MEDIA_THRESHOLD
    chat_id = db.create_chat(
        title="Busy",
        config={"model": "a"},
        messages=[{"role": "user", "content": "q0"}],
        agent_state=_state(1),
    )
    db.append_chat_message(chat_id, {"role": "assistant", "content": "a0"})
    db.append_chat_message(chat_id, {"role": "user", "content": image})
    db.update_chat(chat_id, agent_state=_state(3), config={"model": "b"})
    db.update_chat(chat_id, pinned=True, title="Renamed")
    chat = db.get_chat(chat_id)
    db.update_chat(
        chat_id,
        messages=[{"role": "user", "content": "compacted"}, *chat.messages[2:]],
        agent_state=_state(2),
    )
    db.append_chat_message(
        chat_id,
        {"role": "assistant", "content": "legacy", "_streaming_run_id": "run-1"},
    )
    db.update_chat(chat_id, agent_state=_state(4))
    return chat_id


def test_a_base_and_the_events_after_it_fold_to_the_full_replay(
    temp_db, eager_bases, tmp_path
) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    assert len(_base_indexes(db.chat_log, chat_id)) > 3
    assert all(e["type"] != "base" for e in db.chat_log.events(chat_id))
    assert any(
        e["type"] == "base" for e in db.chat_log.events(chat_id, include_bases=True)
    )

    fresh = ChatEventLog(db.chat_log.root)
    projection, seq = fresh.fold(chat_id)
    assert projection == _replay(fresh, chat_id)
    assert seq == list(fresh.events(chat_id, include_bases=True))[-1]["seq"]
    assert projection["messages"][-2]["content"].startswith("data:image/png")
    assert projection["title"] == "Renamed" and projection["pinned"] is True

    plain = _without_bases(db.chat_log, chat_id, tmp_path / "plain")
    assert fresh.logged_messages(chat_id) == plain.logged_messages(chat_id)
    assert set(fresh.logged_messages(chat_id)[1]) == {"run-1"}
    assert fresh.logged_meta(chat_id)[0] == plain.logged_meta(chat_id)[0]
    assert db.chat_log_differences(db.chat_log) == {}


def test_a_base_only_appends(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = db.create_chat(title="Grow", config={}, agent_state=_state(1))
    before = db.chat_log.path(chat_id).read_bytes()
    db.update_chat(chat_id, agent_state=_state(2))
    after = db.chat_log.path(chat_id).read_bytes()

    assert after.startswith(before)
    assert _BASE_LINE.match(after.split(b"\n")[-2])


def test_reading_never_looks_before_the_latest_base(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    expected = _replay(db.chat_log, chat_id)
    messages = db.chat_log.logged_messages(chat_id)[0]
    # Damage every line ahead of the latest base: a read that starts at the
    # base still succeeds.
    latest = _base_indexes(db.chat_log, chat_id)[-1]
    for index in range(latest):
        _rewrite_line(db.chat_log, chat_id, index, b"{not json")

    fresh = ChatEventLog(db.chat_log.root)
    assert fresh.fold(chat_id)[0] == expected
    assert fresh.logged_messages(chat_id)[0] == messages
    assert fresh.logged_meta(chat_id)[0]["title"] == "Renamed"


@pytest.mark.parametrize("damage", ["cut", "garbled"])
def test_a_broken_base_falls_back_to_the_one_before(
    temp_db, eager_bases, tmp_path, damage
) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    db.append_chat_message(chat_id, {"role": "user", "content": "after"})
    expected = _replay(db.chat_log, chat_id)
    plain = _without_bases(db.chat_log, chat_id, tmp_path / "plain")
    bases = _base_indexes(db.chat_log, chat_id)
    for index in bases[-2:]:
        line = _lines(db.chat_log, chat_id)[index]
        broken = (
            line[: len(line) // 2]
            if damage == "cut"
            else line.replace(b'"messages": [', b'"messages": {', 1)
        )
        _rewrite_line(db.chat_log, chat_id, index, broken)

    fresh = ChatEventLog(db.chat_log.root)
    assert fresh.fold(chat_id)[0] == expected
    assert fresh.logged_messages(chat_id) == plain.logged_messages(chat_id)
    assert fresh.logged_meta(chat_id)[0] == plain.logged_meta(chat_id)[0]

    # With no readable base left, the whole log is folded.
    for index in bases:
        _rewrite_line(
            db.chat_log, chat_id, index, _lines(db.chat_log, chat_id)[index][:80]
        )
    fresh = ChatEventLog(db.chat_log.root)
    assert fresh.fold(chat_id)[0] == expected
    assert fresh.logged_messages(chat_id) == plain.logged_messages(chat_id)


def test_a_torn_final_base_is_ignored(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    expected, seq = db.chat_log.fold(chat_id)
    last = _lines(db.chat_log, chat_id)[-1]
    assert _BASE_LINE.match(last)
    with db.chat_log.path(chat_id).open("ab") as handle:
        handle.write(last.replace(str(seq).encode(), str(seq + 1).encode(), 1)[:500])

    fresh = ChatEventLog(db.chat_log.root)
    assert fresh.fold(chat_id) == (expected, seq)
    assert fresh.logged_messages(chat_id)[0] == db.chat_log.logged_messages(chat_id)[0]


def test_every_earlier_point_folds_across_bases(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    fresh = ChatEventLog(db.chat_log.root)
    seqs = [e["seq"] for e in fresh.events(chat_id, include_bases=True)]

    for seq in seqs:
        projection, folded = fresh.fold(chat_id, until_seq=seq)
        assert folded == seq
        assert projection == _replay(fresh, chat_id, until_seq=seq)


def test_retry_restores_a_checkpoint_from_before_a_base(
    temp_db, eager_bases, monkeypatch
) -> None:
    from suzent.core.retry import apply_retry_checkpoint, save_retry_checkpoint

    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    db = temp_db
    history = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}]
    chat_id = db.create_chat(
        title="Retry", config={}, messages=history, agent_state=_state(1)
    )
    chat = db.get_chat(chat_id)
    assert save_retry_checkpoint(
        chat_id, chat.agent_state, chat.messages, "next", [], {}
    )
    checkpoint_seq = db.get_retry_checkpoint(chat_id).before["seq"]
    db.append_chat_message(chat_id, {"role": "user", "content": "next"})
    db.update_chat(chat_id, agent_state=_state(2))

    bases = [
        e["seq"]
        for e in db.chat_log.events(chat_id, include_bases=True)
        if e["type"] == "base"
    ]
    assert any(seq <= checkpoint_seq for seq in bases)
    assert any(seq > checkpoint_seq for seq in bases)
    db.chat_log.forget(chat_id)
    restored = apply_retry_checkpoint(chat_id)

    assert restored["user_message"] == "next"
    assert db.get_chat(chat_id).messages == history
    assert db.get_chat(chat_id).agent_state == chat.agent_state
    assert db.chat_log_differences(db.chat_log) == {}


def test_the_index_follows_a_base_so_start_replays_nothing(
    temp_db, eager_bases
) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    with db._session() as session:
        entry = session.exec(
            select(ChatLogPositionModel).where(ChatLogPositionModel.chat_id == chat_id)
        ).one()
    assert (entry.size, entry.mtime_ns) == db.chat_log.stat(chat_id)
    assert entry.seq == db.chat_log.fold(chat_id)[1]
    assert db.reconcile_chat_logs() == 0


def test_a_base_the_index_missed_is_replayed_once(temp_db, monkeypatch) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    snapshot = db.chat_log.fold(chat_id)[0]
    monkeypatch.setattr(ChatEventLog, "BASE_MIN_BYTES", 1)
    monkeypatch.setattr(ChatEventLog, "BASE_GROWTH_FACTOR", 0)
    # The process died after appending the base, before updating the index.
    with db.chat_log.lock(chat_id):
        assert db.chat_log.write_base(chat_id) is not None

    db.engine.dispose()
    reopened = ChatDatabase(str(db.db_path))
    assert reopened.reconcile_chat_logs() == 0
    assert reopened.chat_log.fold(chat_id)[0] == snapshot
    assert reopened.chat_log_differences(reopened.chat_log) == {}
    reopened.engine.dispose()


def test_deleting_chats_db_rebuilds_chats_with_bases(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    messages = db.get_chat(chat_id).messages
    state = db.get_chat(chat_id).agent_state
    db.engine.dispose()
    db.db_path.unlink()

    rebuilt = ChatDatabase(str(db.db_path))
    assert rebuilt.get_chat(chat_id).messages == messages
    assert rebuilt.get_chat(chat_id).agent_state == state
    assert rebuilt.get_chat(chat_id).title == "Renamed"
    rebuilt.engine.dispose()


def test_a_deleted_chat_after_a_base_stays_deleted(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    db.delete_chat(chat_id)

    assert db.get_chat(chat_id) is None
    assert not db.chat_log.path(chat_id).exists()


def test_transcript_reads_continue_across_a_new_base(temp_db, eager_bases) -> None:
    db = temp_db
    chat_id = _busy_chat(db)
    reader = ChatEventLog(db.chat_log.root)
    reader.logged_messages(chat_id)
    db.append_chat_message(chat_id, {"role": "user", "content": "more"})

    messages, _ = reader.logged_messages(chat_id)
    assert reader.resolve_media(messages) == db.chat_log.fold(chat_id)[0]["messages"]


def test_a_base_waits_until_it_saves_more_than_it_costs(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ChatEventLog, "BASE_MIN_BYTES", 1)
    chat_log = ChatEventLog(tmp_path)
    db_like_projection = {
        "title": "t",
        "pinned": False,
        "archived": False,
        "project_id": None,
        "working_directory": None,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "last_active_at": None,
        "turn_count": 0,
        "context_usage": {},
        "config": {},
        "messages": [{"role": "user", "content": "x" * 1000}],
        "state": {"kind": "none", "meta": {}, "raw": None, "history": []},
    }
    with chat_log.lock("c"):
        chat_log.confirm(chat_log.prepare("c", db_like_projection, created=True))
        # The log is about one projection long: a base would double it.
        assert chat_log.base_due("c")
        assert chat_log.write_base("c") is None
        assert not chat_log.base_due("c")
        for index in range(6):
            current = {
                **db_like_projection,
                "messages": [{"role": "user", "content": str(index) * 1000}],
            }
            chat_log.confirm(chat_log.prepare("c", current))
        assert chat_log.base_due("c")
        assert chat_log.write_base("c") is not None
        assert not chat_log.base_due("c")


def test_write_base_unlocked_releases_lock_during_serialization(
    temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Writers must not stall on chat_log.lock while a background base serializes."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    db = temp_db
    monkeypatch.setattr(ChatEventLog, "BASE_MIN_BYTES", 1)
    monkeypatch.setattr(ChatEventLog, "BASE_GROWTH_FACTOR", 0)
    # Suppress automatic base scheduling during setup writes.
    monkeypatch.setattr(ChatDatabase, "_schedule_chat_base", lambda self, cid: None)

    chat_id = db.create_chat("Concurrent base", {})
    db.update_chat(chat_id, messages=[{"role": "user", "content": "a" * 500}])

    entered = threading.Event()
    release = threading.Event()
    original_serialize = db.chat_log._serialize_base

    def slow_serialize(seq, data):
        entered.set()
        assert release.wait(5), "base serializer was never released"
        return original_serialize(seq, data)

    monkeypatch.setattr(db.chat_log, "_serialize_base", slow_serialize)

    with ThreadPoolExecutor(max_workers=1) as executor:
        base_future = executor.submit(db.chat_log.write_base_unlocked, chat_id)
        try:
            assert entered.wait(3)
            # While the base is serializing, a write on the SAME chat must finish
            # immediately without waiting for `release`.
            assert db.update_chat(chat_id, title="Updated mid-base")
        finally:
            release.set()
        # Because the log moved while serializing, the stale base bails out cleanly.
        assert base_future.result(timeout=3) is None

    chat = db.get_chat(chat_id)
    assert chat is not None
    assert chat.title == "Updated mid-base"
    assert chat.messages[0]["content"] == "a" * 500


def test_pre_externalize_writes_media_files_before_lock(tmp_path: Path) -> None:
    chat_log = ChatEventLog(tmp_path / "logs")
    large = "z" * (MEDIA_THRESHOLD + 64)
    chat_log.pre_externalize([{"role": "assistant", "content": large}])
    media_files = list(chat_log.media_root.iterdir())
    assert len(media_files) == 1
    assert media_files[0].read_text("utf-8") == large
