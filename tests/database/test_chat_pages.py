from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from suzent.core.display_log import merge_streamed_message
from suzent.database import ChatDatabase
from suzent.database import chat_pages
from suzent.database.chat_log import ChatEventLog
from suzent.database.chat_pages import MessagePage, read_page
from suzent.mobile.compact import slice_messages_window
from suzent.routes import chat_routes


def _event(kind: str, data: Any, seq: int = 1) -> bytes:
    return (
        json.dumps(
            {
                "v": 1,
                "seq": seq,
                "type": kind,
                "data": data,
                "ts": "2027-01-01T12:00:00Z",
            }
        )
        + "\n"
    ).encode()


@pytest.fixture
def log(tmp_path: Path) -> ChatEventLog:
    log = ChatEventLog(tmp_path)
    rows = [
        {"role": "user" if i % 3 == 0 else "assistant", "content": f"row {i}"}
        for i in range(90)
    ]
    rows[0].update(files=["a"], images=["img"], content="a" * 599 + " tail")
    rows[1]["parts"] = [
        {
            "type": "citation-sources",
            "citationSources": [{"id": "t0_src_1", "title": "test"}],
        }
    ]
    rows[2]["parts"] = [
        {"type": "tool", "toolCallId": "old", "output": "large" * 10000}
    ]
    rows[89]["_streaming_run_id"] = "end"
    rows[89]["_streaming_draft"] = True
    log.path("chat").write_bytes(_event("chat.imported", {"messages": rows}))
    return log


def _read(
    log: ChatEventLog, before: int | None = None, live: dict[str, Any] | None = None
) -> MessagePage:
    with log.lock("chat"):
        page = read_page(log, "chat", limit=8, before=before, live=live)
    assert page is not None
    return page


def _compare(
    log: ChatEventLog, before: int | None = None, live: dict[str, Any] | None = None
) -> None:
    page = _read(log, before, live)
    ref = ChatEventLog(log.root)
    messages, _ = ref.logged_messages("chat")
    assert messages is not None
    if live:
        messages = merge_streamed_message(messages, live)
    rows, start, total, _ = slice_messages_window(messages, limit=8, before=before)
    assert (page.messages, page.offset, page.total) == (rows, start, total)
    earlier = messages[:start] if before is None else []
    assert chat_routes._build_earlier_outline(
        page.earlier
    ) == chat_routes._build_earlier_outline(earlier)
    assert chat_routes._collect_earlier_citation_sources(
        page.earlier
    ) == chat_routes._collect_earlier_citation_sources(earlier)


def test_legacy_chat_reads_only_requested_bodies_after_restart(
    log: ChatEventLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = log.path("chat").read_bytes()
    _compare(log)
    assert original == log.path("chat").read_bytes()
    fresh = ChatEventLog(log.root)
    monkeypatch.setattr(
        chat_pages, "_rebuild", lambda *_: pytest.fail("replayed history")
    )
    monkeypatch.setattr(fresh, "logged_messages", lambda *_: pytest.fail("loaded all"))
    # A broken body outside the window must not even be decoded.
    with sqlite3.connect(log.page_index_path("chat")) as db:
        db.execute("UPDATE bodies SET body=x'00' WHERE pos=0")
    db.close()
    assert len(_read(fresh).messages) == 9
    assert _read(fresh, 50).offset == 42
    assert _read(fresh, 0).messages == []
    assert _read(fresh, 999).earlier == []


def test_tail_append_splice_timing_and_torn_write(
    log: ChatEventLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    _read(log)
    monkeypatch.setattr(
        chat_pages, "_rebuild", lambda *_: pytest.fail("replayed history")
    )
    path = log.path("chat")
    row = {"role": "assistant", "_streaming_run_id": "new", "content": "new"}
    for i, (start, delete, insert) in enumerate(
        [(2, 1, [row, row]), (3, 4, []), (6, 1, [row])]
    ):
        with path.open("ab") as f:
            f.write(
                _event(
                    "messages.splice",
                    {"start": start, "delete": delete, "insert": insert},
                    i + 2,
                )
            )
        _compare(log, 10)
        _compare(log)
    line = _event("message.append", row, 5)
    with path.open("ab") as f:
        f.write(line[:-1])
    assert _read(log).total == 87
    with path.open("ab") as f:
        f.write(b"\n")
    page = _read(log)
    assert page.total == 88
    assert page.run_ends["new"] == "2027-01-01T12:00:00Z"
    assert page.messages[-1] == row


def test_cache_recovery_replacement_undo_and_retire(log: ChatEventLog) -> None:
    _read(log)
    cache = log.page_index_path("chat")
    cache.write_bytes(b"broken")
    _compare(log)
    cache.unlink()
    _compare(log)
    path = log.path("chat")
    pending = log._write(
        "chat",
        [log._event(2, "message.append", {"role": "user", "content": "pending"})],
        None,
    )
    log.undo(pending)
    assert not cache.exists()
    _compare(log)
    path.write_bytes(
        _event(
            "chat.created", {"messages": [{"role": "user", "content": "replacement"}]}
        )
    )
    assert _read(log).total == 1
    assert _read(log).messages[0]["content"] == "replacement"
    log.retire("chat")
    assert not cache.exists()
    assert read_page(log, "chat", limit=8, before=None) is None


def test_live_overlay_and_tool_resume_do_not_persist(log: ChatEventLog) -> None:
    for live in [
        {"_streaming_run_id": "end", "role": "assistant", "content": "changed"},
        {"_streaming_run_id": "added", "role": "assistant", "content": "reply"},
        {
            "_streaming_run_id": "resume",
            "role": "assistant",
            "_resumed_tool_call_ids": ["old"],
            "parts": [{"type": "tool", "toolCallId": "old", "output": "done"}],
        },
    ]:
        for before in (None, 3, 89):
            _compare(log, before, live)
    _compare(log)


def test_paged_native_chat_without_tokens_skips_agent_state(
    temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = temp_db.create_chat("legacy", {}, [{"role": "user", "content": "question"}])
    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)
    monkeypatch.setattr(
        chat_routes, "_get_chat_compat", lambda *a, **kw: pytest.fail("full fold")
    )
    monkeypatch.setattr(
        temp_db.chat_log, "logged_messages", lambda *_: pytest.fail("full transcript")
    )
    for runtime in (True, False):
        result = chat_routes._chat_payload(cid, runtime, message_limit=8)
        assert result and result["messages"][0]["content"] == "question"


@pytest.mark.parametrize("changed", [True, False])
def test_background_migration_publishes_only_unchanged_logs(
    log: ChatEventLog, monkeypatch: pytest.MonkeyPatch, changed: bool
) -> None:
    monkeypatch.setattr(log, "PERSIST_CACHE_MIN_BYTES", 1)
    entered = threading.Event()
    resume = threading.Event()
    original = chat_pages._insert

    def pause(db: sqlite3.Connection, start: int, rows: list[dict[str, Any]]) -> None:
        entered.set()
        assert resume.wait(10)
        original(db, start, rows)

    monkeypatch.setattr(chat_pages, "_insert", pause)
    page = chat_routes._display_page(log, "chat", 8, None)
    assert page and page.total == 90
    assert entered.wait(10)
    try:
        assert log.lock("chat").acquire(timeout=2)
        try:
            assert not log.page_index_path("chat").exists()
            if changed:
                with log.path("chat").open("ab") as f:
                    f.write(
                        _event(
                            "message.append", {"role": "user", "content": "later"}, 2
                        )
                    )
        finally:
            log.lock("chat").release()
    finally:
        resume.set()
    chat_pages._builder.submit(lambda: None).result(timeout=10)
    assert log.page_index_path("chat").exists() is not changed
    assert _read(log).total == (91 if changed else 90)
