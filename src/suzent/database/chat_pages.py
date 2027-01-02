"""Disposable per-chat page indexes. JSONL is the only input to this projection."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from suzent.core.display_log import merge_streamed_message
from suzent.database.chat_log import ChatEventLog, ChatLogError
from suzent.logger import get_logger
from suzent.mobile.compact import MAX_TURN_ALIGN, slice_messages_window

logger = get_logger(__name__)
_VERSION = 1
_builder = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chat-pages")
_pending: set[Path] = set()
_pending_lock = threading.Lock()


@dataclass
class MessagePage:
    messages: list[dict[str, Any]]
    offset: int
    total: int
    earlier: list[dict[str, Any]]
    run_ends: dict[str, str]


_OUTLINE_TEXT_CHARS = 600


def outline_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = " ".join(
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        )
    else:
        text = ""
    if not text.strip() and isinstance(parts := message.get("parts"), list):
        text = " ".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        )
    return text.strip()[:_OUTLINE_TEXT_CHARS]


def _summary(row: dict[str, Any]) -> dict[str, Any]:
    """Keep minimap and live-resume metadata separate from the large bodies."""
    preview = {
        key: row[key]
        for key in ("role", "timestamp", "_streaming_run_id", "_streaming_draft")
        if key in row
    }
    text = outline_text(row)
    # The outline trims whitespace before clipping. Keep a non-space beyond
    # the cutoff so a second trim cannot remove spaces at the clip boundary.
    preview["content"] = text + "…" if text and text[-1].isspace() else text
    for key in ("files", "images"):
        if row.get(key):
            preview[key] = [None] * len(row[key])
    parts = []
    for part in row.get("parts") or []:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "citation-sources":
            parts.append(part)
        elif part.get("type") == "tool" and part.get("toolCallId"):
            parts.append({"type": "tool", "toolCallId": part["toolCallId"]})
    if parts:
        preview["parts"] = parts
    return preview


def _pack(row: dict[str, Any]) -> bytes:
    return zlib.compress(
        json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode(), 1
    )


def _unpack(data: bytes) -> dict[str, Any]:
    return json.loads(zlib.decompress(data))


def _insert(db: sqlite3.Connection, start: int, rows: list[dict[str, Any]]) -> None:
    db.executemany(
        "INSERT INTO bodies VALUES (?, ?)",
        ((i, _pack(row)) for i, row in enumerate(rows, start)),
    )
    db.executemany(
        "INSERT INTO previews VALUES (?, ?, ?)",
        (
            (i, row.get("role"), _pack(_summary(row)))
            for i, row in enumerate(rows, start)
        ),
    )


def _rebuild(
    db: sqlite3.Connection, log: ChatEventLog, handle: BinaryIO
) -> tuple[int, int, dict[str, str]]:
    db.execute("DROP TABLE IF EXISTS bodies")
    db.execute("DROP TABLE IF EXISTS previews")
    db.execute("DROP TABLE IF EXISTS stamp")
    db.execute("CREATE TABLE bodies(pos INTEGER PRIMARY KEY, body BLOB NOT NULL)")
    db.execute(
        "CREATE TABLE previews(pos INTEGER PRIMARY KEY, role TEXT, preview BLOB NOT NULL)"
    )
    db.execute("CREATE TABLE stamp(size, mtime, inode, head, tail, total)")
    db.execute("DROP TABLE IF EXISTS timings")
    db.execute("CREATE TABLE timings(run TEXT PRIMARY KEY, ended TEXT NOT NULL)")
    messages, ends, offset = log._base_messages(Path(handle.name)) or (None, {}, 0)
    handle.seek(offset)
    for line in handle:
        if not line.endswith(b"\n"):
            break
        messages = log._apply_message_line(line, messages, ends)
        offset += len(line)
    if messages is None:
        raise ChatLogError("No live transcript")
    _insert(db, 0, messages)
    db.execute(f"PRAGMA user_version={_VERSION}")
    return offset, len(messages), ends


def _extend(
    db: sqlite3.Connection,
    log: ChatEventLog,
    handle: BinaryIO,
    offset: int,
    total: int,
) -> tuple[int, int, dict[str, str]]:
    ends: dict[str, str] = {}
    handle.seek(offset)
    for line in handle:
        if not line.endswith(b"\n"):
            break
        offset += len(line)
        event = log._message_event(line)
        if not event:
            continue
        kind, data = event["type"], event["data"]
        if kind in ("chat.imported", "chat.created", "chat.deleted"):
            return _rebuild(db, log, handle)
        if kind == "message.append":
            start, delete, rows = total, 0, [data]
        elif kind == "messages.splice":
            start, delete, rows = (
                data["start"],
                data["delete"],
                data.get("insert") or [],
            )
            if start < 0 or delete < 0 or start + delete > total:
                return _rebuild(db, log, handle)
        else:
            continue
        log._record_run_ends(kind, data, event.get("ts"), ends)
        shift = len(rows) - delete
        for table in ("bodies", "previews"):
            if delete:
                db.execute(
                    f"DELETE FROM {table} WHERE pos>=? AND pos<?",
                    (start, start + delete),
                )
            if shift and start + delete < total:
                # Two passes avoid primary key collisions while the suffix moves.
                db.execute(
                    f"UPDATE {table} SET pos=-pos-1 WHERE pos>=?", (start + delete,)
                )
                db.execute(f"UPDATE {table} SET pos=-pos-1+? WHERE pos<0", (shift,))
        _insert(db, start, rows)
        total += shift
    return offset, total, ends


def _sync(db: sqlite3.Connection, log: ChatEventLog, chat_id: str) -> int:
    path = log.path(chat_id)
    stat = path.stat()
    version = db.execute("PRAGMA user_version").fetchone()[0]
    stamp = (
        db.execute("SELECT * FROM stamp").fetchone() if version == _VERSION else None
    )
    with path.open("rb") as handle:
        if stamp:
            size, mtime, inode, head, tail, total = stamp
            if (
                inode == str(stat.st_ino)
                and 0 < size <= stat.st_size
                and handle.read(len(head)) == head
                and log._read_tail_marker(handle, size) == tail
            ):
                if size == stat.st_size and mtime == stat.st_mtime_ns:
                    return total
                if size < stat.st_size:
                    db.execute("BEGIN IMMEDIATE")
                    offset, total, ends = _extend(db, log, handle, size, total)
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
            offset, total, ends = _rebuild(db, log, handle)
        if log.stat(chat_id) != (stat.st_size, stat.st_mtime_ns):
            raise ChatLogError("Transcript changed while indexing")
        handle.seek(0)
        db.executemany("INSERT OR IGNORE INTO timings VALUES (?,?)", ends.items())
        db.execute("DELETE FROM stamp")
        db.execute(
            "INSERT INTO stamp VALUES (?,?,?,?,?,?)",
            (
                offset,
                stat.st_mtime_ns,
                str(stat.st_ino),
                handle.read(min(64, offset)),
                log._read_tail_marker(handle, offset),
                total,
            ),
        )
        db.commit()
        return total


def _previews(db: sqlite3.Connection, end: int) -> list[dict[str, Any]]:
    rows = [
        _unpack(row[0])
        for row in db.execute(
            "SELECT preview FROM previews WHERE pos<? ORDER BY pos", (end,)
        )
    ]
    if len(rows) != end:
        raise ValueError("Incomplete transcript previews")
    return rows


def _bodies(db: sqlite3.Connection, start: int, end: int) -> list[dict[str, Any]]:
    rows = [
        _unpack(row[0])
        for row in db.execute(
            "SELECT body FROM bodies WHERE pos>=? AND pos<? ORDER BY pos", (start, end)
        )
    ]
    if len(rows) != end - start:
        raise ValueError("Incomplete transcript page")
    return rows


def _page(
    db: sqlite3.Connection,
    total: int,
    limit: int | None,
    before: int | None,
    live: dict[str, Any] | None,
) -> MessagePage:
    if live:
        # A resumed tool can belong to a much older row. Determine whether the
        # live turn appends a row using IDs alone, then merge into real page bodies.
        previews = _previews(db, total)
        merged = merge_streamed_message(previews, live)
        window, start, count, _ = slice_messages_window(
            merged, limit=limit, before=before
        )
        end = start + len(window)
        previews[start : min(end, total)] = _bodies(db, start, min(end, total))
        messages = merge_streamed_message(previews, live)[start:end]
        total = count
        earlier = merged[:start] if before is None else []
    else:
        end = total if before is None else min(total, before)
        floor = max(0, end - (limit if limit is not None else 40) - MAX_TURN_ALIGN)
        roles = [
            {"role": role}
            for (role,) in db.execute(
                "SELECT role FROM previews WHERE pos>=? AND pos<? ORDER BY pos",
                (floor, end),
            )
        ]
        if len(roles) != end - floor:
            raise ValueError("Incomplete transcript roles")
        _, relative, _, _ = slice_messages_window(roles, limit=limit, before=len(roles))
        start = floor + relative
        messages = _bodies(db, start, end)
        earlier = _previews(db, start) if before is None and start else []
    runs = {
        row["_streaming_run_id"]
        for row in messages
        if row.get("_streaming_run_id") and not row.get("run_finished_at")
    }
    ends = {}
    if runs:
        placeholders = ",".join("?" for _ in runs)
        ends = dict(
            db.execute(
                f"SELECT run,ended FROM timings WHERE run IN ({placeholders})",
                tuple(runs),
            )
        )
    return MessagePage(messages, start, total, earlier, ends)


def _build_in_background(log: ChatEventLog, chat_id: str, index: Path) -> None:
    try:
        with log.lock(chat_id):
            before = log.stat(chat_id)
        if not before or index.exists():
            return
        index.parent.mkdir(parents=True, exist_ok=True)
        # Never hold the chat lock while compressing a large legacy transcript.
        # A concurrent write or retirement makes this snapshot disposable.
        with tempfile.TemporaryDirectory(dir=index.parent) as tmp:
            draft = Path(tmp) / "pages.sqlite"
            with closing(sqlite3.connect(draft)) as db:
                _sync(db, log, chat_id)
            with log.lock(chat_id):
                if before == log.stat(chat_id) and not index.exists():
                    os.replace(draft, index)
    except (
        OSError,
        sqlite3.Error,
        ChatLogError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        logger.debug("Deferred transcript indexing until the next page request")
    finally:
        with _pending_lock:
            _pending.discard(index)


def read_page(
    log: ChatEventLog,
    chat_id: str,
    *,
    limit: int | None,
    before: int | None,
    live: dict[str, Any] | None = None,
    defer_build: bool = False,
) -> MessagePage | None:
    """Read under the log lock. An unavailable cache must never block log recovery."""
    stat = log.stat(chat_id)
    if stat is None:
        return None
    index = log.page_index_path(chat_id)
    if defer_build and stat[0] >= log.PERSIST_CACHE_MIN_BYTES and not index.exists():
        with _pending_lock:
            if index not in _pending:
                _pending.add(index)
                try:
                    _builder.submit(_build_in_background, log, chat_id, index)
                except RuntimeError:
                    _pending.discard(index)
        return None
    for attempt in range(2):
        try:
            index.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(index, timeout=0.1)) as db:
                total = _sync(db, log, chat_id)
                return _page(db, total, limit, before, live)
        except (OSError, sqlite3.OperationalError, ChatLogError):
            break
        except (
            sqlite3.DatabaseError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            zlib.error,
        ):
            if attempt:
                break
            try:
                index.unlink(missing_ok=True)
            except OSError:
                break
    logger.warning("Transcript page index unavailable; reading the chat log")
    return None
