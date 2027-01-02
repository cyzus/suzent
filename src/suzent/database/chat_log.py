"""Append-only JSONL event log for each chat: the source of truth for chats.

Each chat gets ``<root>/<chat_id>.jsonl``. Every line is one event:

    {"v": 1, "seq": 7, "ts": "...", "type": "message.append", "data": {...}}

Folding a chat's events with :func:`apply_event` yields its *projection*: the
durable parts of the ``chats`` row in a JSON-only form (see :func:`project_chat`),
plus the chat's retry checkpoint, which has no row of its own. The log records
only differences between successive projections, so its size grows with the
conversation rather than with the number of writes.

Writes go to the log first. The database layer applies a write to SQLite
without committing, projects the uncommitted row, and :meth:`ChatEventLog.prepare`
appends and fsyncs whatever changed. Only then does SQLite commit; if the commit
fails the append is truncated away. A crash between the two leaves the log
ahead of SQLite, and the next start replays it into the row. ``chats.db`` is
therefore an index that can be rebuilt from the logs at any time.

Strings of 64 KiB or more (pasted images, large tool output) are stored once
under ``<root>/.media/<sha256>`` and referenced as ``{"$media": "<sha256>"}``,
which keeps the logs small enough to read and grep.

A long chat's log grows with every rewrite of its agent history, so it ends up
many times larger than the conversation it holds. Once enough has been written
since the last one, a ``base`` event is appended: the whole projection at that
point. Readers start from the latest readable base and fold only what follows
it, so opening a chat costs about what its current state costs. Earlier lines
are never rewritten; a base changes nothing in the projection, and a reader
that ignores bases folds the same result from the start.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import shutil
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import cached_property
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote
from typing import Any, Iterator, Optional

from pydantic_core import from_json

from suzent.logger import get_logger

logger = get_logger(__name__)

LOG_FORMAT_VERSION = 1

type Projection = dict[str, Any]
type Event = dict[str, Any]

# Row fields recorded through ``meta.set``. Concurrency bookkeeping
# (state_revision, finalized_revision, state_stage, state_updated_at) and
# background markers (last_result_at) are deliberately left out: they describe
# the running process, not the conversation.
META_FIELDS = (
    "title",
    "pinned",
    "archived",
    "project_id",
    "working_directory",
    "created_at",
    "updated_at",
    "last_active_at",
    "turn_count",
    "context_usage",
)

# Projection keys that come from events rather than from the row.
LOG_ONLY_FIELDS = ("checkpoint",)

# The events that set the fields of project_meta.
_META_EVENTS = frozenset(
    ("chat.created", "chat.imported", "chat.deleted", "meta.set", "config.merge")
)
_META_EVENT_TYPE = re.compile(
    rb'"type"\s*:\s*"(?:chat\.created|chat\.imported|chat\.deleted|meta\.set'
    rb'|config\.merge)"'
)
# Event types that never affect display messages or legacy run-end timestamps.
# Checked against the leading bytes of a JSONL line so transcript reads can skip
# multi-hundred-megabyte history.* (agent state) lines without JSON-parsing them.
_NON_MESSAGE_TYPE_MARKERS = (
    b'"type":"history.splice"',
    b'"type": "history.splice"',
    b'"type":"history.append"',
    b'"type": "history.append"',
    b'"type":"state.set"',
    b'"type": "state.set"',
    b'"type":"meta.set"',
    b'"type": "meta.set"',
    b'"type":"config.merge"',
    b'"type": "config.merge"',
    b'"type":"checkpoint.set"',
    b'"type": "checkpoint.set"',
    b'"type":"checkpoint.update"',
    b'"type": "checkpoint.update"',
)
# The opening of a base line, as :meth:`ChatEventLog._event` writes it. The
# event type comes before ``data``, so no content can produce a false match.
_BASE_HEAD = re.compile(rb'\{"v": 1, "seq": (\d+), "ts": "[^"\n]*", "type": "base", ')
_BASE_LINE_START = re.compile(rb"\n" + _BASE_HEAD.pattern)
# Base data keys, small ones first so readers of meta or messages can stop
# before the agent history.
_BASE_KEYS = ("meta", "run_ends", "messages", "checkpoint", "state")
_BASE_SCAN_BLOCK = 4 * 1024 * 1024
_JSON_DECODER = json.JSONDecoder()
_MESSAGE_CACHE_HEAD_BYTES = 64
_MESSAGE_DISK_CACHE_VERSION = 1

MEDIA_THRESHOLD = 64 * 1024
MEDIA_KEY = "$media"
TRASH_RETENTION_DAYS = 30

# Leaves room for ".jsonl" and the ".trash" timestamp within a 255-byte name.
_MAX_FILE_STEM = 200


class ChatLogError(Exception):
    """A chat log cannot be read or folded."""


@dataclass(eq=False)
class DumpedState:
    """Agent state as JSON values: what ``serialize_state`` writes, not yet encoded.

    Writers pass it in place of state bytes so a save skips encoding the whole
    history only for the log projection to decode it again. ``history`` items
    may be the log's own cached items, so they are never mutated. ``sources``
    holds the message objects the items were dumped from, one per item, which
    lets the next dump of the same conversation reuse every unchanged item.
    """

    meta: dict[str, Any]
    history: list[Any]
    sources: tuple[Any, ...] = ()


def normalize_json(value: Any) -> Any:
    """Return *value* exactly as it reads back from the log."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _meta_event_lines(data: bytes) -> Iterator[bytes]:
    """The complete lines of *data* that may be meta events, in order.

    A line matches when it names a meta event type anywhere, so a message
    quoting one is a false hit the caller drops after parsing it.
    """
    previous = -1
    for match in _META_EVENT_TYPE.finditer(data):
        start = data.rfind(b"\n", 0, match.start()) + 1
        if start == previous:
            continue
        end = data.find(b"\n", match.end())
        if end < 0:
            return
        previous = start
        yield data[start:end]


def _skip_space(text: str, index: int) -> int:
    while text[index] in " \t\r\n":
        index += 1
    return index


def _base_fields(line: bytes, wanted: frozenset[str]) -> dict[str, Any]:
    """Decode the *wanted* keys of a base line's data, stopping once all are read.

    Keys are written in :data:`_BASE_KEYS` order, so reading meta or messages
    never decodes the agent history that follows them.
    """
    head = _BASE_HEAD.match(line)
    if head is None:
        raise ChatLogError("not a base line")
    text = line.decode("utf-8")
    index = _skip_space(text, head.end())
    if not text.startswith('"data"', index):
        raise ChatLogError("base line has no data")
    index = _skip_space(text, index + len('"data"'))
    if text[index] != ":":
        raise ChatLogError("base line has no data")
    index = _skip_space(text, index + 1)
    if text[index] != "{":
        raise ChatLogError("base data is not an object")
    index += 1
    found: dict[str, Any] = {}
    while not wanted <= found.keys():
        index = _skip_space(text, index)
        if text[index] == "}":
            break
        key, index = _JSON_DECODER.raw_decode(text, index)
        index = _skip_space(text, index)
        if text[index] != ":":
            raise ChatLogError("base data is malformed")
        value, index = _JSON_DECODER.raw_decode(text, _skip_space(text, index + 1))
        if key in wanted:
            found[key] = value
        index = _skip_space(text, index)
        if text[index] == ",":
            index += 1
    missing = wanted - found.keys()
    if missing:
        raise ChatLogError(f"base data lacks {sorted(missing)}")
    return found


def base_projection(data: dict[str, Any]) -> Projection:
    """The projection a base event's data records."""
    meta = data["meta"]
    projection = {key: meta[key] for key in (*META_FIELDS, "config")}
    state = data["state"]
    if not (
        isinstance(projection["config"], dict)
        and isinstance(data["messages"], list)
        and isinstance(state, dict)
        and isinstance(state.get("history"), list)
        and all(key in state for key in ("kind", "meta", "raw"))
    ):
        raise ChatLogError("base data is malformed")
    projection["messages"] = data["messages"]
    projection["state"] = state
    projection["checkpoint"] = data["checkpoint"]
    return projection


def _timestamp(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value is not None else None


def _is_streaming_draft(message: Any) -> bool:
    return isinstance(message, dict) and bool(message.get("_streaming_draft"))


def project_state(raw: Optional[bytes | DumpedState]) -> dict[str, Any]:
    """Split serialized agent state into its history list and everything else.

    ``None`` (never serialized) and ``b""`` (deliberately cleared) are kept apart
    because callers treat them differently. Anything that is not the JSON
    format written by ``serialize_state`` is stored opaquely as base64. A
    :class:`DumpedState` is already split, so its history is taken as it is.
    """
    if isinstance(raw, DumpedState):
        return {
            "kind": "json",
            "meta": normalize_json(raw.meta),
            "raw": None,
            "history": list(raw.history),
        }
    if raw is None:
        return {"kind": "none", "meta": {}, "raw": None, "history": []}
    if raw == b"":
        return {"kind": "empty", "meta": {}, "raw": None, "history": []}
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        decoded = None
    if isinstance(decoded, dict) and isinstance(decoded.get("message_history"), list):
        history = decoded.pop("message_history")
        return {
            "kind": "json",
            "meta": decoded,
            "raw": None,
            "history": history,
        }
    return {
        "kind": "raw",
        "meta": {},
        "raw": base64.b64encode(raw).decode("ascii"),
        "history": [],
    }


def state_bytes(state: dict[str, Any]) -> Optional[bytes]:
    """Rebuild agent state bytes from a projected state."""
    match state["kind"]:
        case "none":
            return None
        case "empty":
            return b""
        case "raw":
            return base64.b64decode(state["raw"])
        case _:
            payload = {**state["meta"], "message_history": state["history"]}
            return json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")


def dumped_state(state: dict[str, Any]) -> Optional[bytes | DumpedState]:
    """A projected state as a writer would pass it, without encoding its history.

    JSON state comes back as a :class:`DumpedState` sharing the projection's
    items; anything else as the bytes :func:`state_bytes` gives.
    """
    if state["kind"] != "json":
        return state_bytes(state)
    return DumpedState(
        meta=copy.deepcopy(state["meta"]), history=list(state["history"])
    )


def share_unchanged_items(previous: list[Any], items: list[Any]) -> None:
    """Point each item of *items* equal to the one at its index in *previous* at that one.

    The log's cached projection and the next write's base then hold one copy
    of the conversation, and comparing them is mostly identity checks.
    """
    for index in range(min(len(previous), len(items))):
        item, old = items[index], previous[index]
        if item is not old and item == old:
            items[index] = old


def visible_messages(messages: Optional[list[Any]]) -> list[Any]:
    """Display messages without the streaming draft, which the log leaves out."""
    return [m for m in (messages or []) if not _is_streaming_draft(m)]


def project_chat(chat: Any) -> Projection:
    """Project a ``chats`` row (ORM object or Core row) onto the logged fields.

    Streaming drafts are dropped: they are overwritten every fraction of a
    second and replaced by the turn's real write, so recording them would fill
    the log with throwaway rows.

    *chat* must be freshly loaded from the database. Its JSON columns are then
    already in the form they read back from the log, which saves re-encoding
    the whole conversation on every write.
    """
    return {
        **project_meta(chat),
        "messages": visible_messages(chat.messages),
        "state": project_state(chat.agent_state),
    }


def project_meta(chat: Any) -> dict[str, Any]:
    """The logged fields of a ``chats`` row other than messages and state."""
    meta = {
        "title": chat.title,
        "pinned": bool(chat.pinned),
        "archived": bool(chat.archived),
        "project_id": chat.project_id,
        "working_directory": chat.working_directory,
        "created_at": _timestamp(chat.created_at),
        "updated_at": _timestamp(chat.updated_at),
        "last_active_at": _timestamp(chat.last_active_at),
        "turn_count": chat.turn_count or 0,
        "context_usage": chat.context_usage or {},
    }
    return {**normalize_json(meta), "config": chat.config or {}}


def splice_diff(old: list[Any], new: list[Any]) -> Optional[dict[str, Any]]:
    """Return the single splice turning *old* into *new*, or None if equal.

    The common prefix and suffix are kept, so an appended turn becomes a splice
    at the end and a compaction or rollback becomes one replacement in place.
    """
    prefix = 0
    limit = min(len(old), len(new))
    while prefix < limit and old[prefix] == new[prefix]:
        prefix += 1
    if prefix == len(old) == len(new):
        return None
    suffix = 0
    while (
        suffix < limit - prefix
        and old[len(old) - 1 - suffix] == new[len(new) - 1 - suffix]
    ):
        suffix += 1
    return {
        "start": prefix,
        "delete": len(old) - prefix - suffix,
        "insert": new[prefix : len(new) - suffix],
    }


def apply_splice(items: list[Any], splice: dict[str, Any]) -> list[Any]:
    start, delete = splice["start"], splice["delete"]
    if start < 0 or delete < 0 or start + delete > len(items):
        raise ChatLogError(f"splice {start}+{delete} is outside a list of {len(items)}")
    return items[:start] + list(splice["insert"]) + items[start + delete :]


def _list_changes(
    old: list[Any], new: list[Any], append_kind: str, splice_kind: str
) -> list[tuple[str, Any]]:
    """One event per item appended at the end, otherwise a single splice.

    Nearly every write only appends, so most of a log reads as one message
    per line; rewrites (retry, compaction, rollback) stay one splice.
    """
    splice = splice_diff(old, new)
    if splice is None:
        return []
    if splice["delete"] == 0 and splice["start"] == len(old):
        return [(append_kind, item) for item in splice["insert"]]
    return [(splice_kind, splice)]


def diff_projections(old: Projection, new: Projection) -> list[tuple[str, Any]]:
    """Return the events that turn the row part of *old* into *new*."""
    events: list[tuple[str, Any]] = []

    meta = {key: new[key] for key in META_FIELDS if old.get(key) != new[key]}
    if meta:
        events.append(("meta.set", meta))

    old_config, new_config = old["config"], new["config"]
    changed = {
        key: value
        for key, value in new_config.items()
        if key not in old_config or old_config[key] != value
    }
    removed = [key for key in old_config if key not in new_config]
    if changed or removed:
        events.append(("config.merge", {"set": changed, "unset": removed}))

    events += _list_changes(
        old["messages"], new["messages"], "message.append", "messages.splice"
    )

    old_state, new_state = old["state"], new["state"]
    state_fields = {
        key: new_state[key]
        for key in ("kind", "meta", "raw")
        if old_state[key] != new_state[key]
    }
    if state_fields:
        events.append(("state.set", state_fields))
    events += _list_changes(
        old_state["history"], new_state["history"], "history.append", "history.splice"
    )

    return events


def apply_event(projection: Optional[Projection], event: Event) -> Optional[Projection]:
    """Fold one event into a projection. Returns None once the chat is deleted."""
    if event.get("v") != LOG_FORMAT_VERSION:
        raise ChatLogError(f"unsupported chat log version {event.get('v')!r}")
    kind, data = event["type"], event["data"]

    if kind in ("chat.created", "chat.imported"):
        created = copy.deepcopy(data)
        created.setdefault("checkpoint", None)
        # Logs written before archiving existed never recorded the field.
        created.setdefault("archived", False)
        return created
    if kind == "chat.deleted":
        return None
    if projection is None:
        raise ChatLogError(f"{kind} event before the chat was created")
    if kind == "base":
        return base_projection(copy.deepcopy(data))

    match kind:
        case "meta.set":
            projection.update(copy.deepcopy(data))
        case "config.merge":
            config = projection["config"]
            config.update(copy.deepcopy(data["set"]))
            for key in data["unset"]:
                config.pop(key, None)
        case "message.append":
            projection["messages"].append(copy.deepcopy(data))
        case "messages.splice":
            projection["messages"] = apply_splice(projection["messages"], data)
        case "state.set":
            projection["state"].update(copy.deepcopy(data))
        case "history.append":
            projection["state"]["history"].append(copy.deepcopy(data))
        case "history.splice":
            state = projection["state"]
            state["history"] = apply_splice(state["history"], data)
        case "checkpoint.set":
            projection["checkpoint"] = copy.deepcopy(data)
        case "checkpoint.update":
            checkpoint = projection.get("checkpoint")
            # An update names the checkpoint it belongs to, so one that lost a
            # race with the next turn's checkpoint changes nothing.
            if checkpoint is not None and checkpoint["id"] == data["id"]:
                checkpoint.update(copy.deepcopy(data["set"]))
        case _:
            raise ChatLogError(f"unknown chat log event type {kind!r}")
    return projection


def projection_differences(
    logged: Optional[Projection], stored: Optional[Projection]
) -> list[str]:
    """Name the row fields where a folded log disagrees with the row."""
    if logged is None or stored is None:
        if logged is stored:
            return []
        return ["<missing log>" if logged is None else "<missing row>"]
    fields = sorted((set(logged) | set(stored)) - set(LOG_ONLY_FIELDS))
    return [field for field in fields if logged.get(field) != stored.get(field)]


@dataclass
class PendingAppend:
    """Events appended to a chat's log whose SQLite commit has not happened yet."""

    chat_id: str
    size_before: int
    projection: Optional[Projection]
    seq: int
    size: int
    mtime_ns: int
    # Only meta and config: confirming it cannot refresh the cached fold.
    partial: bool = False


@dataclass
class RetryCheckpoint:
    """A chat's retry checkpoint, as its log records it.

    ``before`` is either ``{"seq": n}``, the log position whose state a retry
    restores, or a copy of that state for checkpoints that did not match the
    stored chat. The restored state is read only when a retry needs it.
    """

    chat_id: str
    id: str
    user_message: str
    user_files: list[Any]
    config_snapshot: dict[str, Any]
    has_file_snapshot: bool
    file_snapshot: list[Any]
    created_at: Optional[datetime]
    before: dict[str, Any]
    chat_log: ChatEventLog = field(repr=False, compare=False)

    @classmethod
    def from_logged(
        cls, chat_id: str, data: dict[str, Any], chat_log: ChatEventLog
    ) -> RetryCheckpoint:
        created_at = data.get("created_at")
        return cls(
            chat_id=chat_id,
            id=data["id"],
            user_message=data["user_message"],
            user_files=data["user_files"],
            config_snapshot=data["config_snapshot"],
            has_file_snapshot=data["has_file_snapshot"],
            file_snapshot=data["file_snapshot"],
            created_at=datetime.fromisoformat(created_at) if created_at else None,
            before=data["before"],
            chat_log=chat_log,
        )

    @cached_property
    def _restore_point(self) -> tuple[list[Any], Optional[bytes]]:
        if "seq" in self.before:
            projection, _ = self.chat_log.fold(
                self.chat_id, until_seq=self.before["seq"]
            )
            if projection is None:
                raise ChatLogError(
                    f"{self.chat_id} has no state at seq {self.before['seq']}"
                )
            return projection["messages"], state_bytes(projection["state"])
        return self.before["messages"], state_bytes(self.before["state"])

    @property
    def messages_before(self) -> list[Any]:
        return self._restore_point[0]

    @property
    def agent_state_before(self) -> Optional[bytes]:
        return self._restore_point[1]


class ChatEventLog:
    """Reads, folds and appends the per-chat JSONL logs under one directory."""

    CACHE_SIZE = 64
    PERSIST_CACHE_MIN_BYTES = 1024 * 1024
    PERSIST_CACHE_REFRESH_BYTES = 512 * 1024
    # A base is due once the bytes written since the last one reach this many
    # times the last base's size, and at least BASE_MIN_BYTES. Bases then add
    # about 1/BASE_GROWTH_FACTOR to the log's growth, and a cold read folds at
    # most that many projections' worth of events after the base.
    BASE_MIN_BYTES = 4 * 1024 * 1024
    BASE_GROWTH_FACTOR = 4

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.media_root = self.root / ".media"
        self.cache_root = self.root / ".cache"
        self._cache: OrderedDict[
            str, tuple[Optional[Projection], int, Optional[tuple[int, int]]]
        ] = OrderedDict()
        # Lightweight transcript-only cache: (raw_unresolved_messages_or_None, run_ends,
        # complete_byte_offset, file_stat, head_bytes). Skips history.* (agent state)
        # lines and supports incremental tail reads when new events are appended.
        self._messages_cache: OrderedDict[
            str,
            tuple[
                Optional[list[dict[str, Any]]],
                dict[str, str],
                int,
                Optional[tuple[int, int]],
                bytes,
            ],
        ] = OrderedDict()
        # Last byte offset persisted to .cache/<stem>.messages.json per chat_id,
        # so incremental refresh thresholds measure cumulative growth since the
        # disk snapshot was written rather than just the latest read.
        self._persisted_offsets: dict[str, int] = {}
        # Per chat: where its latest base ends in the file and how many bytes
        # that base took (an estimate of the next one when no base was written).
        self._bases: dict[str, tuple[int, int]] = {}
        self._cache_lock = threading.Lock()
        self._chat_locks: dict[str, threading.Lock] = {}

    def path(self, chat_id: str) -> Path:
        """Map a chat id to its log file.

        Ids are percent-encoded, so peer chats (``suzent:<peer>``) and channel
        ids with any character get a file name that is valid everywhere,
        contains no path separator, and decodes back to the id.
        """
        stem = quote(chat_id, safe="")
        if not stem or len(stem) > _MAX_FILE_STEM:
            raise ChatLogError(f"chat id {chat_id!r} cannot be used as a file name")
        return self.root / f"{stem}.jsonl"

    def chat_ids(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(
            unquote(path.stem) for path in self.root.glob("*.jsonl") if path.is_file()
        )

    def stat(self, chat_id: str) -> Optional[tuple[int, int]]:
        """Return the log's (size, mtime_ns), or None if it has no log."""
        try:
            result = self.path(chat_id).stat()
        except FileNotFoundError:
            return None
        return result.st_size, result.st_mtime_ns

    def lock(self, chat_id: str) -> threading.Lock:
        """The lock to hold from reading a chat's row until its write commits."""
        with self._cache_lock:
            return self._chat_locks.setdefault(chat_id, threading.Lock())

    # Media -----------------------------------------------------------------

    def _store_media(self, text: str) -> str:
        data = text.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        target = self.media_root / digest
        if not target.exists():
            self.media_root.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(
                f"{digest}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            try:
                with partial.open("wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(partial, target)
            except BaseException:
                try:
                    partial.unlink(missing_ok=True)
                except OSError:
                    pass
                if not target.exists():
                    raise
        return digest

    def pre_externalize(self, value: Any) -> None:
        """Persist any large strings in *value* to content-addressed media files.

        Safe to call before taking SQLite or chat-log locks: media files are
        immutable by SHA-256 digest, so the later locked ``_externalize`` pass
        hits ``target.exists()`` without blocking other writers on media fsyncs.
        """
        if isinstance(value, str):
            if len(value) >= MEDIA_THRESHOLD:
                self._store_media(value)
            return
        if isinstance(value, list):
            for item in value:
                self.pre_externalize(item)
            return
        if isinstance(value, dict):
            for item in value.values():
                self.pre_externalize(item)

    def _externalize(self, value: Any) -> Any:
        if isinstance(value, str):
            if len(value) >= MEDIA_THRESHOLD:
                return {MEDIA_KEY: self._store_media(value)}
            return value
        if isinstance(value, list):
            return [self._externalize(item) for item in value]
        if isinstance(value, dict):
            return {key: self._externalize(item) for key, item in value.items()}
        return value

    def _resolve(self, value: Any) -> Any:
        if isinstance(value, list):
            return [self._resolve(item) for item in value]
        if isinstance(value, dict):
            if len(value) == 1 and isinstance(value.get(MEDIA_KEY), str):
                try:
                    return (self.media_root / value[MEDIA_KEY]).read_text("utf-8")
                except OSError as exc:
                    raise ChatLogError(
                        f"media {value[MEDIA_KEY]} is missing: {exc}"
                    ) from exc
            return {key: self._resolve(item) for key, item in value.items()}
        return value

    # Reading ---------------------------------------------------------------

    def _parse_event(self, path: Path, where: int | str, line: bytes) -> Event:
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ChatLogError(f"{path}:{where}: {exc}") from exc
        if not (
            isinstance(event, dict)
            and isinstance(event.get("seq"), int)
            and isinstance(event.get("type"), str)
            and "data" in event
        ):
            raise ChatLogError(f"{path}:{where}: not a chat log event")
        return event

    def events(
        self,
        chat_id: str,
        *,
        resolve_media: bool = True,
        include_bases: bool = False,
    ) -> Iterator[Event]:
        """Yield the log's events, ignoring a torn final line from a crash.

        Base events repeat what the events before them add up to, so they are
        skipped without being parsed unless *include_bases* is set.
        """
        path = self.path(chat_id)
        if not path.exists():
            return
        lines = path.read_bytes().split(b"\n")
        # Everything after the last newline is an unfinished write.
        for number, line in enumerate(lines[:-1], start=1):
            if not line.strip():
                continue
            if not include_bases and _BASE_HEAD.match(line):
                continue
            event = self._parse_event(path, number, line)
            if resolve_media:
                event["data"] = self._resolve(event["data"])
            yield event

    def _base_starts(self, path: Path) -> Iterator[tuple[int, int]]:
        """Yield the (byte offset, seq) of each base line, latest first.

        Reads the file backwards, so finding the latest base costs about the
        bytes written after it, which a fold from it reads anyway.
        """
        try:
            handle = path.open("rb")
        except FileNotFoundError:
            return
        with handle:
            end = handle.seek(0, os.SEEK_END)
            later = b""
            while end > 0:
                start = max(0, end - _BASE_SCAN_BLOCK)
                handle.seek(start)
                block = handle.read(end - start)
                # A base head cut by the block boundary is completed by the
                # start of the block after it.
                window = block + later[:256]
                found = [
                    match
                    for match in _BASE_LINE_START.finditer(window)
                    if match.start() < len(block)
                ]
                for match in reversed(found):
                    yield start + match.start() + 1, int(match[1])
                later = block
                end = start

    def _read_base(self, path: Path, offset: int, seq: int) -> tuple[bytes, int]:
        """The complete base line at *offset* and the offset just after it."""
        with path.open("rb") as handle:
            handle.seek(offset)
            line = handle.readline()
        if not line.endswith(b"\n"):
            raise ChatLogError(f"{path}: base at byte {offset} is torn")
        head = _BASE_HEAD.match(line)
        if head is None or int(head[1]) != seq:
            raise ChatLogError(f"{path}: no base at byte {offset}")
        return line[:-1], offset + len(line)

    def _fold_lines(
        self,
        chat_id: str,
        path: Path,
        data: bytes,
        offset: int,
        projection: Optional[Projection],
        seq: int,
        until_seq: Optional[int],
    ) -> tuple[Optional[Projection], int]:
        """Fold the complete lines of *data*, which starts at byte *offset*."""
        lines = data.split(b"\n")
        for line in lines[:-1]:
            line_end = offset + len(line) + 1
            if not line.strip():
                offset = line_end
                continue
            head = _BASE_HEAD.match(line)
            if head is not None:
                # Folding from an earlier point already has what a base holds.
                if until_seq is not None and int(head[1]) > until_seq:
                    break
                seq = int(head[1])
                offset = line_end
                continue
            event = self._parse_event(path, f"byte {offset}", line)
            if until_seq is not None and event["seq"] > until_seq:
                break
            event["data"] = self._resolve(event["data"])
            try:
                projection = apply_event(projection, event)
            except (KeyError, TypeError, AttributeError) as exc:
                raise ChatLogError(
                    f"{chat_id} event {event['seq']} is malformed: {exc!r}"
                ) from exc
            seq = event["seq"]
            offset = line_end
        return projection, seq

    def fold(
        self, chat_id: str, until_seq: Optional[int] = None
    ) -> tuple[Optional[Projection], int]:
        """Replay a chat's log, optionally stopping after event *until_seq*.

        Starts from the latest readable base at or before *until_seq*, and from
        the first line when there is none. Returns the projection and the last
        sequence number applied.
        """
        path = self.path(chat_id)
        if not path.exists():
            return None, 0
        for offset, base_seq in self._base_starts(path):
            if until_seq is not None and base_seq > until_seq:
                continue
            try:
                line, end = self._read_base(path, offset, base_seq)
                event = self._parse_event(path, f"byte {offset}", line)
                projection = base_projection(self._resolve(event["data"]))
            except (
                ChatLogError,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ) as exc:
                logger.warning("Skipping unreadable base in {}: {}", path, exc)
                continue
            if until_seq is None:
                self._bases[chat_id] = (end, len(line) + 1)
            with path.open("rb") as handle:
                handle.seek(end)
                tail = handle.read()
            return self._fold_lines(
                chat_id, path, tail, end, projection, base_seq, until_seq
            )
        if until_seq is None:
            self._bases[chat_id] = (0, 0)
        return self._fold_lines(chat_id, path, path.read_bytes(), 0, None, 0, until_seq)

    def logged(self, chat_id: str) -> tuple[Optional[Projection], int]:
        """The chat's current projection and sequence number, from the cache.

        Hold :meth:`lock` while using the result: the cached projection is
        shared and is replaced by the next write.
        """
        file_stat = self.stat(chat_id)
        with self._cache_lock:
            cached = self._cache.get(chat_id)
            if cached is not None and cached[2] == file_stat:
                self._cache.move_to_end(chat_id)
                return cached[0], cached[1]
        path = self.path(chat_id)
        self._drop_torn_tail(path)
        try:
            projection, seq = self.fold(chat_id)
        except ChatLogError as exc:
            # The row is now the best remaining copy; the next write starts a
            # fresh log from it and the unreadable one is kept for inspection.
            kept = self._move_aside(path, ".corrupt")
            logger.warning("Chat log {} is unreadable, kept as {}: {}", path, kept, exc)
            projection, seq = None, 0
        self._remember(chat_id, projection, seq, self.stat(chat_id))
        return projection, seq

    def _remember(
        self,
        chat_id: str,
        projection: Optional[Projection],
        seq: int,
        file_stat: Optional[tuple[int, int]],
    ) -> None:
        with self._cache_lock:
            self._cache[chat_id] = (projection, seq, file_stat)
            self._cache.move_to_end(chat_id)
            while len(self._cache) > self.CACHE_SIZE:
                self._cache.popitem(last=False)

    def resolve_media(self, value: Any) -> Any:
        """Resolve any externalized ``$media`` references inside *value*."""
        return self._resolve(value)

    @staticmethod
    def _record_run_ends(
        event_type: str, data: Any, ts: Any, run_ends: dict[str, str]
    ) -> None:
        if not ts or not isinstance(data, dict):
            return
        if event_type == "message.append":
            rows = [data]
        elif event_type == "messages.splice":
            rows = data.get("insert") or []
        else:
            return
        for row in rows:
            if (
                isinstance(row, dict)
                and row.get("_streaming_run_id")
                and not row.get("_streaming_draft")
            ):
                run_ends.setdefault(row["_streaming_run_id"], ts)

    @staticmethod
    def _message_event(line: bytes) -> Event | None:
        if not line.strip() or _BASE_HEAD.match(line):
            return None
        head = line[:200]
        if any(marker in head for marker in _NON_MESSAGE_TYPE_MARKERS):
            return None
        event = json.loads(line)
        if not (
            isinstance(event, dict)
            and isinstance(event.get("seq"), int)
            and isinstance(event.get("type"), str)
            and "data" in event
        ):
            raise ChatLogError("not a chat log event")
        return event

    @classmethod
    def _apply_message_line(
        cls,
        line: bytes,
        messages: Optional[list[dict[str, Any]]],
        run_ends: dict[str, str],
    ) -> Optional[list[dict[str, Any]]]:
        event = cls._message_event(line)
        if event is None:
            return messages
        kind = event["type"]
        data = event["data"]
        if kind in ("chat.created", "chat.imported"):
            raw_msgs = data.get("messages") if isinstance(data, dict) else []
            run_ends.clear()
            return list(raw_msgs) if isinstance(raw_msgs, list) else []
        if kind == "chat.deleted":
            run_ends.clear()
            return None
        if kind == "message.append":
            if messages is None:
                raise ChatLogError("message.append before chat exists")
            messages.append(data)
            cls._record_run_ends(kind, data, event.get("ts"), run_ends)
            return messages
        if kind == "messages.splice":
            if messages is None:
                raise ChatLogError("messages.splice before chat exists")
            start = data["start"]
            delete = data["delete"]
            insert = data.get("insert") or []
            messages[start : start + delete] = insert
            cls._record_run_ends(kind, data, event.get("ts"), run_ends)
            return messages
        return messages

    def _remember_messages(
        self,
        chat_id: str,
        messages: Optional[list[dict[str, Any]]],
        run_ends: dict[str, str],
        complete_offset: int,
        file_stat: Optional[tuple[int, int]],
        head_bytes: bytes,
    ) -> None:
        with self._cache_lock:
            self._messages_cache[chat_id] = (
                messages,
                run_ends,
                complete_offset,
                file_stat,
                head_bytes,
            )
            self._messages_cache.move_to_end(chat_id)
            while len(self._messages_cache) > self.CACHE_SIZE:
                self._messages_cache.popitem(last=False)

    def _messages_cache_path(self, chat_id: str) -> Path:
        return self.cache_root / f"{self.path(chat_id).stem}.messages.json"

    def page_index_path(self, chat_id: str) -> Path:
        return self.cache_root / f"{self.path(chat_id).stem}.pages.sqlite"

    def _drop_messages_disk_cache(self, chat_id: str) -> None:
        with self._cache_lock:
            self._persisted_offsets.pop(chat_id, None)
        for path in (self._messages_cache_path(chat_id), self.page_index_path(chat_id)):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _read_tail_marker(handle: Any, offset: int) -> bytes:
        if offset <= 0:
            return b""
        start = max(0, offset - _MESSAGE_CACHE_HEAD_BYTES)
        handle.seek(start)
        return handle.read(offset - start)

    def _load_messages_disk_cache(
        self,
        chat_id: str,
        handle: Any,
        file_size: int,
        head_bytes: bytes,
    ) -> Optional[tuple[list[dict[str, Any]], dict[str, str], int]]:
        cache_path = self._messages_cache_path(chat_id)
        try:
            # Decode directly from bytes. A single non-BMP character can make
            # json.loads allocate a four-byte-per-character copy of the whole log.
            raw = from_json(cache_path.read_bytes(), cache_strings="keys")
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict) or raw.get("v") != _MESSAGE_DISK_CACHE_VERSION:
            return None
        complete_offset = raw.get("complete_offset")
        head_b64 = raw.get("head_b64")
        tail_b64 = raw.get("tail_b64")
        messages = raw.get("messages")
        run_ends = raw.get("run_ends")
        if not (
            isinstance(complete_offset, int)
            and 0 < complete_offset <= file_size
            and isinstance(head_b64, str)
            and isinstance(tail_b64, str)
            and isinstance(messages, list)
            and isinstance(run_ends, dict)
        ):
            return None
        try:
            if base64.b64decode(head_b64) != head_bytes:
                return None
            if base64.b64decode(tail_b64) != self._read_tail_marker(
                handle, complete_offset
            ):
                return None
        except Exception:
            return None
        return messages, run_ends, complete_offset

    def _save_messages_disk_cache(
        self,
        chat_id: str,
        messages: list[dict[str, Any]],
        run_ends: dict[str, str],
        complete_offset: int,
        head_bytes: bytes,
        tail_bytes: bytes,
    ) -> bool:
        try:
            self.cache_root.mkdir(parents=True, exist_ok=True)
            target = self._messages_cache_path(chat_id)
            partial = target.with_name(f"{target.name}.{os.getpid()}.tmp")
            payload = json.dumps(
                {
                    "v": _MESSAGE_DISK_CACHE_VERSION,
                    "complete_offset": complete_offset,
                    "head_b64": base64.b64encode(head_bytes).decode("ascii"),
                    "tail_b64": base64.b64encode(tail_bytes).decode("ascii"),
                    "run_ends": run_ends,
                    "messages": messages,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            partial.write_bytes(payload)
            os.replace(partial, target)
            with self._cache_lock:
                self._persisted_offsets[chat_id] = complete_offset
            return True
        except OSError:
            return False

    def _base_messages(
        self, path: Path
    ) -> Optional[tuple[list[dict[str, Any]], dict[str, str], int]]:
        """Unresolved messages and run ends of the latest readable base, and its end."""
        for offset, seq in self._base_starts(path):
            try:
                line, end = self._read_base(path, offset, seq)
                fields = _base_fields(line, frozenset(("messages", "run_ends")))
            except (ChatLogError, OSError, ValueError, IndexError) as exc:
                logger.warning("Skipping unreadable base in {}: {}", path, exc)
                continue
            messages, run_ends = fields["messages"], fields["run_ends"]
            if isinstance(messages, list) and isinstance(run_ends, dict):
                return messages, run_ends, end
        return None

    def logged_messages(
        self, chat_id: str
    ) -> tuple[Optional[list[dict[str, Any]]], dict[str, str]]:
        """Return unresolved display messages and legacy run-end timestamps.

        Skips ``history.*`` (model agent state), ``meta.set``, ``config.merge``,
        and ``checkpoint.*`` lines without JSON-parsing them, and performs an
        incremental tail seek when new events have been appended to a cached log.
        For large logs, persists a disposable message cache under ``.cache/`` so
        cold reads after a restart skip scanning historical ``history.*`` bytes.
        Hold :meth:`lock` while calling.
        """
        file_stat = self.stat(chat_id)
        with self._cache_lock:
            cached = self._messages_cache.get(chat_id)
            if cached is not None and cached[3] == file_stat:
                self._messages_cache.move_to_end(chat_id)
                return cached[0], cached[1]
            persisted_offset = self._persisted_offsets.get(chat_id)
        if file_stat is None:
            self._remember_messages(chat_id, None, {}, 0, None, b"")
            return None, {}
        path = self.path(chat_id)
        messages: Optional[list[dict[str, Any]]] = None
        run_ends: dict[str, str] = {}
        start_offset = 0
        head_bytes = b""
        tail_bytes = b""
        try:
            with path.open("rb") as handle:
                head_bytes = handle.read(_MESSAGE_CACHE_HEAD_BYTES)
                if (
                    cached is not None
                    and cached[0] is not None
                    and cached[2] > 0
                    and cached[2] <= file_stat[0]
                    and cached[4] == head_bytes
                ):
                    messages = list(cached[0])
                    run_ends = dict(cached[1])
                    start_offset = cached[2]
                    handle.seek(start_offset)
                else:
                    disk_hit = self._load_messages_disk_cache(
                        chat_id, handle, file_stat[0], head_bytes
                    )
                    if disk_hit is not None:
                        messages, run_ends, start_offset = disk_hit
                        persisted_offset = start_offset
                        with self._cache_lock:
                            self._persisted_offsets[chat_id] = start_offset
                        handle.seek(start_offset)
                    else:
                        persisted_offset = None
                        from_base = self._base_messages(path)
                        if from_base is not None:
                            messages, run_ends, start_offset = from_base
                        handle.seek(start_offset)
                complete_offset = start_offset
                for line in handle:
                    if not line.endswith(b"\n"):
                        break
                    messages = self._apply_message_line(line, messages, run_ends)
                    complete_offset += len(line)
                should_persist = (
                    messages is not None
                    and complete_offset >= self.PERSIST_CACHE_MIN_BYTES
                    and (
                        persisted_offset is None
                        or complete_offset - persisted_offset
                        >= self.PERSIST_CACHE_REFRESH_BYTES
                    )
                )
                if should_persist:
                    tail_bytes = self._read_tail_marker(handle, complete_offset)
        except (
            ChatLogError,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            # Fall back to the full fold path, which handles corrupt-file recovery.
            self._drop_messages_disk_cache(chat_id)
            projection, _ = self.logged(chat_id)
            if projection is None:
                return None, {}
            return list(projection["messages"]), {}
        if should_persist and messages is not None:
            self._save_messages_disk_cache(
                chat_id, messages, run_ends, complete_offset, head_bytes, tail_bytes
            )
        self._remember_messages(
            chat_id, messages, run_ends, complete_offset, self.stat(chat_id), head_bytes
        )
        return messages, run_ends

    def forget(self, chat_id: str) -> None:
        with self._cache_lock:
            self._bases.pop(chat_id, None)
            self._cache.pop(chat_id, None)
            self._messages_cache.pop(chat_id, None)
            self._persisted_offsets.pop(chat_id, None)

    def is_cached(self, chat_id: str) -> bool:
        """Whether :meth:`logged` would answer without folding the log."""
        file_stat = self.stat(chat_id)
        with self._cache_lock:
            cached = self._cache.get(chat_id)
        return cached is not None and cached[2] == file_stat

    def logged_meta(self, chat_id: str) -> Optional[tuple[dict[str, Any], int]]:
        """The logged meta and config, and the last seq, skipping the conversation.

        Only the lines naming a meta event are parsed, so this costs a scan of
        the file rather than a fold, and a broken message event goes unnoticed
        until the next fold. Returns None when the log is missing, deleted or
        unreadable; the caller then falls back to :meth:`logged`.
        """
        path = self.path(chat_id)
        seq = self._last_seq(path)
        if seq is None:
            return None
        projection: Optional[Projection] = None
        start = 0
        for offset, base_seq in self._base_starts(path):
            try:
                line, end = self._read_base(path, offset, base_seq)
                meta = self._resolve(_base_fields(line, frozenset(("meta",)))["meta"])
                projection = {
                    **{key: meta[key] for key in (*META_FIELDS, "config")},
                    "messages": [],
                    "state": project_state(None),
                    "checkpoint": None,
                }
            except (ChatLogError, OSError, ValueError, IndexError, KeyError, TypeError):
                continue
            start = end
            break
        try:
            with path.open("rb") as handle:
                handle.seek(start)
                data = handle.read()
            for line in _meta_event_lines(data):
                event = json.loads(line)
                if not (
                    isinstance(event.get("seq"), int)
                    and isinstance(event.get("type"), str)
                    and "data" in event
                ):
                    return None
                if event["type"] not in _META_EVENTS:
                    continue
                event["data"] = self._resolve(event["data"])
                projection = apply_event(projection, event)
        except (
            ChatLogError,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ):
            return None
        if projection is None:
            return None
        return {key: projection[key] for key in (*META_FIELDS, "config")}, seq

    # Writing ---------------------------------------------------------------

    def _drop_torn_tail(self, path: Path) -> None:
        if not path.exists():
            return
        with path.open("rb+") as handle:
            end = handle.seek(0, os.SEEK_END)
            # Only the bytes after the last newline matter, and a torn line is
            # rarely longer than one block, so most logs read one byte here.
            start = end
            while start > 0:
                start = max(0, start - (1 if start == end else 1 << 16))
                handle.seek(start)
                newline = handle.read(end - start).rfind(b"\n")
                if newline >= 0:
                    if start + newline + 1 < end:
                        handle.truncate(start + newline + 1)
                    return
            if end:
                handle.truncate(0)

    def _last_seq(self, path: Path, block: int = 1 << 16) -> Optional[int]:
        """The seq of a live log's last complete event, read from its tail.

        Drops a torn final line first. Returns None when there is no log, or
        when its tail is not a readable event or the chat is already deleted,
        so the caller falls back to folding the whole log.
        """
        try:
            handle = path.open("rb+")
        except FileNotFoundError:
            return None
        with handle:
            end = handle.seek(0, os.SEEK_END)
            blocks: list[bytes] = []
            newlines = 0
            while end > 0 and newlines < 2:
                start = max(0, end - block)
                handle.seek(start)
                blocks.append(handle.read(end - start))
                newlines += blocks[-1].count(b"\n")
                end = start
            tail = b"".join(reversed(blocks))
            complete = tail.rfind(b"\n") + 1
            if complete < len(tail):
                handle.truncate(end + complete)
            lines = tail[:complete].split(b"\n")
        if len(lines) >= 2 and (head := _BASE_HEAD.match(lines[-2])):
            return int(head[1])
        try:
            event = json.loads(lines[-2]) if len(lines) >= 2 else None
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        if not (
            isinstance(event, dict)
            and isinstance(event.get("seq"), int)
            and event.get("type") != "chat.deleted"
        ):
            return None
        return event["seq"]

    def _append(self, path: Path, events: list[Event]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = "".join(
            json.dumps(
                {**event, "data": self._externalize(event["data"])},
                ensure_ascii=False,
                default=str,
            )
            + "\n"
            for event in events
        )
        with path.open("a", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())

    def prepare(
        self,
        chat_id: str,
        current: Optional[Projection],
        *,
        created: bool = False,
        extra: tuple[tuple[str, Any], ...] = (),
    ) -> Optional[PendingAppend]:
        """Append and fsync the events that bring the log up to *current*.

        *current* is the projection of the chat's uncommitted row, or None if
        the write deletes it. *extra* holds log-only events (``checkpoint.*``)
        appended after the row's changes; a ``checkpoint.set`` whose ``before``
        is ``{"seq": None}`` is pinned to the event just ahead of it.

        The caller holds :meth:`lock` and then either commits SQLite and calls
        :meth:`confirm`, or calls :meth:`undo`. Returns None if nothing changed.
        """
        path = self.path(chat_id)
        if current is None:
            # Folding a long log only to learn its last seq took seconds.
            seq = self._last_seq(path)
            if seq is None:
                logged, seq = self.logged(chat_id)
                if logged is None:
                    return None
            pending: list[tuple[str, Any]] = [("chat.deleted", {})]
        else:
            logged, seq = self.logged(chat_id)
            if logged is None:
                # The opening event carries everything but the two lists, whose
                # items follow one per line like any later append.
                kind = "chat.created" if created else "chat.imported"
                empty = {
                    **current,
                    "messages": [],
                    "state": {**current["state"], "history": []},
                }
                pending = [(kind, empty), *diff_projections(empty, current)]
            else:
                pending = diff_projections(logged, current)
            current["checkpoint"] = (
                copy.deepcopy(logged.get("checkpoint")) if logged else None
            )
            pending += list(extra)
        if not pending:
            return None

        events = []
        for offset, (kind, data) in enumerate(pending, start=1):
            if kind == "checkpoint.set" and data.get("before") == {"seq": None}:
                data = {**data, "before": {"seq": seq + offset - 1}}
            events.append(self._event(seq + offset, kind, data))
        if current is not None:
            for event in events[len(events) - len(extra) :]:
                apply_event(current, event)
        return self._write(chat_id, events, current)

    def prepare_meta(
        self,
        chat_id: str,
        current: dict[str, Any],
        logged: dict[str, Any],
        seq: int,
    ) -> Optional[PendingAppend]:
        """:meth:`prepare` for a write that changed nothing but meta and config.

        *current* is :func:`project_meta` of the uncommitted row and *logged*,
        *seq* come from :meth:`logged_meta`. The append's projection is partial.
        """
        lists = {"messages": [], "state": project_state(None)}
        pending = diff_projections({**logged, **lists}, {**current, **lists})
        if not pending:
            return None
        events = [
            self._event(seq + offset, kind, data)
            for offset, (kind, data) in enumerate(pending, start=1)
        ]
        append = self._write(chat_id, events, current)
        append.partial = True
        return append

    def base_due(self, chat_id: str) -> bool:
        """Whether enough was written since the chat's last base to add one.

        Only compares sizes, so it is cheap enough to ask after every write.
        """
        file_stat = self.stat(chat_id)
        if file_stat is None:
            return False
        end, size = self._bases.get(chat_id, (0, 0))
        written = file_stat[0] - end
        return written >= max(self.BASE_MIN_BYTES, self.BASE_GROWTH_FACTOR * size)

    def _snapshot_for_base(
        self, chat_id: str
    ) -> Optional[tuple[Projection, int, dict[str, Any], tuple[int, int], int]]:
        """Collect everything needed to serialize a base. Caller holds :meth:`lock`."""
        if not self.base_due(chat_id):
            return None
        # Folding learns where the latest base is, which may make one not due.
        projection, seq = self.logged(chat_id)
        if projection is None or seq == 0 or not self.base_due(chat_id):
            return None
        before = self.stat(chat_id)
        if before is None:
            return None
        # Legacy replies without run timings get their end from the time their
        # first append was logged, which only the events before the base know.
        untimed = {
            message["_streaming_run_id"]
            for message in projection["messages"]
            if isinstance(message, dict)
            and message.get("_streaming_run_id")
            and not message.get("run_finished_at")
            and not message.get("run_timings")
        }
        run_ends: dict[str, str] = {}
        if untimed:
            _, logged_ends = self.logged_messages(chat_id)
            run_ends = {run: end for run, end in logged_ends.items() if run in untimed}
        data = {
            "meta": {key: projection[key] for key in (*META_FIELDS, "config")},
            "run_ends": run_ends,
            "messages": list(projection["messages"]),
            "checkpoint": copy.deepcopy(projection.get("checkpoint")),
            "state": {
                **projection["state"],
                "history": list(projection["state"].get("history", [])),
            },
        }
        end, _ = self._bases.get(chat_id, (0, 0))
        return projection, seq, data, before, end

    def _serialize_base(self, seq: int, data: dict[str, Any]) -> bytes:
        event = self._event(seq + 1, "base", self._externalize(data))
        return (json.dumps(event, ensure_ascii=False, default=str) + "\n").encode(
            "utf-8"
        )

    def _commit_base_payload(
        self,
        chat_id: str,
        projection: Projection,
        seq: int,
        before: tuple[int, int],
        end: int,
        payload: bytes,
    ) -> Optional[tuple[tuple[int, int], int, int, int]]:
        """Append a pre-serialized base if the log has not moved. Caller holds :meth:`lock`."""
        current_stat = self.stat(chat_id)
        if current_stat != before or not self.base_due(chat_id):
            return None
        if before[0] - end < self.BASE_GROWTH_FACTOR * len(payload):
            # Far larger than the events since the last base: wait until a
            # base saves more than it costs.
            self._bases[chat_id] = (end, len(payload))
            return None
        path = self.path(chat_id)
        try:
            with path.open("ab") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            self._truncate(path, before[0])
            raise
        after = self.stat(chat_id) or (0, 0)
        self._bases[chat_id] = (after[0], len(payload))
        self._remember(chat_id, projection, seq + 1, after)
        return before, seq + 1, after[0], after[1]

    def write_base(
        self, chat_id: str
    ) -> Optional[tuple[tuple[int, int], int, int, int]]:
        """Append a base when one is due. The caller holds :meth:`lock`.

        Returns the log's (size, mtime_ns) before the base, and the base's seq
        with the log's new size and mtime_ns, or None when nothing was written.
        """
        snapshot = self._snapshot_for_base(chat_id)
        if snapshot is None:
            return None
        projection, seq, data, before, end = snapshot
        payload = self._serialize_base(seq, data)
        return self._commit_base_payload(chat_id, projection, seq, before, end, payload)

    def write_base_unlocked(
        self, chat_id: str
    ) -> Optional[tuple[tuple[int, int], int, int, int]]:
        """Append a base while keeping media externalization and JSON encoding off the chat lock.

        Holding ``lock(chat_id)`` across a multi-megabyte JSON dump stalls any
        concurrent writer for the same chat inside ``commit_chat_changes`` —
        which already holds the process-wide SQLite write lock. Serializing
        between two short lock acquisitions lets writers commit uninterrupted;
        if the log advances in the meantime, this pass bails out cleanly.
        """
        with self.lock(chat_id):
            snapshot = self._snapshot_for_base(chat_id)
        if snapshot is None:
            return None
        projection, seq, data, before, end = snapshot
        payload = self._serialize_base(seq, data)
        with self.lock(chat_id):
            return self._commit_base_payload(
                chat_id, projection, seq, before, end, payload
            )

    def _write(
        self, chat_id: str, events: list[Event], current: Optional[Projection]
    ) -> PendingAppend:
        path = self.path(chat_id)
        size_before = path.stat().st_size if path.exists() else 0
        try:
            self._append(path, events)
        except BaseException:
            self._truncate(path, size_before)
            raise
        stat = path.stat()
        return PendingAppend(
            chat_id=chat_id,
            size_before=size_before,
            projection=current,
            seq=events[-1]["seq"],
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
        )

    def confirm(self, pending: PendingAppend) -> None:
        """SQLite committed: cache the new projection, retire a deleted log."""
        if pending.partial:
            with self._cache_lock:
                self._cache.pop(pending.chat_id, None)
            return
        if pending.projection is None:
            self.retire(pending.chat_id)
            return
        self._remember(
            pending.chat_id,
            pending.projection,
            pending.seq,
            (pending.size, pending.mtime_ns),
        )

    def undo(self, pending: PendingAppend) -> None:
        """SQLite did not commit: take the appended events back out."""
        self._truncate(self.path(pending.chat_id), pending.size_before)
        self._drop_messages_disk_cache(pending.chat_id)
        self.forget(pending.chat_id)

    def _truncate(self, path: Path, size: int) -> None:
        if not path.exists():
            return
        if size == 0:
            path.unlink()
        else:
            os.truncate(path, size)

    def retire(self, chat_id: str) -> None:
        """Move a deleted chat's log to ``.trash/``."""
        path = self.path(chat_id)
        if path.exists():
            self._move_aside(path, ".trash")
        self._drop_messages_disk_cache(chat_id)
        self._bases.pop(chat_id, None)
        self._remember(chat_id, None, 0, None)
        with self._cache_lock:
            self._messages_cache.pop(chat_id, None)

    def _move_aside(self, path: Path, folder: str) -> Path:
        target_dir = self.root / folder
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = target_dir / f"{path.stem}.{stamp}.jsonl"
        shutil.move(str(path), target)
        # Retention counts from when the log was set aside, not its last write.
        os.utime(target)
        return target

    def purge_trash(self, max_age_days: int = TRASH_RETENTION_DAYS) -> int:
        """Delete trashed logs older than *max_age_days*. Returns how many."""
        trash = self.root / ".trash"
        if not trash.is_dir():
            return 0
        cutoff = time.time() - max_age_days * 86400
        purged = 0
        for path in trash.glob("*.jsonl"):
            if path.stat().st_mtime < cutoff:
                path.unlink()
                purged += 1
        return purged

    @staticmethod
    def _event(seq: int, kind: str, data: Any) -> Event:
        return {
            "v": LOG_FORMAT_VERSION,
            "seq": seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "type": kind,
            "data": data,
        }


def default_log_root(db_path: Path) -> Path:
    """``<data>/chats.db`` keeps its logs in ``<data>/chats/``."""
    return db_path.parent / db_path.stem
