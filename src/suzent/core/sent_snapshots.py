"""Content-addressed snapshots for files delivered via ``send_file``.

Each delivered file up to ``MAX_SNAPSHOT_BYTES`` is stored once under
``<log_root>/.sent_snapshots/blobs/<sha256>`` and tracked per chat under
``<log_root>/.sent_snapshots/refs/<chat_key>.json``. Historical chat messages
keep serving their exact sent bytes even after the workspace file is overwritten
or removed, while deleting a chat garbage-collects any blobs no longer
referenced by any remaining chat.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard

from suzent.logger import get_logger

logger = get_logger(__name__)

MAX_SNAPSHOT_BYTES = 50 * 1024 * 1024
_CHUNK_SIZE = 1024 * 1024
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_SNAPSHOT_DIRNAME = ".sent_snapshots"

_REF_LOCK = threading.Lock()


@dataclass(frozen=True)
class SnapshotRecord:
    """Result of snapshotting a delivered file."""

    version: str
    snapshot_id: str | None
    size: int


def is_valid_digest(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(_DIGEST_RE.match(value))


def default_snapshot_root(log_root: Path | None = None) -> Path:
    if log_root is not None:
        return Path(log_root) / _SNAPSHOT_DIRNAME
    try:
        from suzent.database import get_database

        db = get_database()
        chat_log = getattr(db, "chat_log", None)
        if chat_log is not None and getattr(chat_log, "root", None) is not None:
            return Path(chat_log.root) / _SNAPSHOT_DIRNAME
    except Exception:
        pass
    from suzent.config import DATA_DIR

    return Path(DATA_DIR) / "chats" / _SNAPSHOT_DIRNAME


def _blobs_dir(root: Path) -> Path:
    return root / "blobs"


def _refs_dir(root: Path) -> Path:
    return root / "refs"


def _ref_path(root: Path, chat_id: str) -> Path:
    key = hashlib.sha256(chat_id.encode("utf-8")).hexdigest()[:32]
    return _refs_dir(root) / f"{key}.json"


def _read_ref_digests(path: Path) -> set[str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if isinstance(raw, dict):
        items = raw.get("digests")
    elif isinstance(raw, list):
        items = raw
    else:
        return set()
    if not isinstance(items, list):
        return set()
    return {item for item in items if is_valid_digest(item)}


def _write_ref_digests(path: Path, chat_id: str, digests: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"chat_id": chat_id, "digests": sorted(digests)},
        separators=(",", ":"),
    )
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _mtime_version(stat_result: os.stat_result) -> str:
    return f"{stat_result.st_mtime_ns}-{stat_result.st_size}"


def capture_snapshot(
    host_path: Path,
    chat_id: str | None = None,
    *,
    root: Path | None = None,
    max_bytes: int = MAX_SNAPSHOT_BYTES,
) -> SnapshotRecord:
    """Capture an immutable copy of *host_path* when within *max_bytes*.

    Always returns a version token (content hash prefix when snapshotted, or
    ``mtime_ns-size`` when oversized or snapshotting fails) so clients can still
    bust stale caches for large files.
    """
    stat_result = host_path.stat()
    fallback_version = _mtime_version(stat_result)
    if stat_result.st_size > max_bytes:
        return SnapshotRecord(
            version=fallback_version,
            snapshot_id=None,
            size=stat_result.st_size,
        )

    store_root = root if root is not None else default_snapshot_root()
    blobs = _blobs_dir(store_root)
    tmp_path: Path | None = None
    try:
        blobs.mkdir(parents=True, exist_ok=True)
        tmp_path = blobs / f".{os.getpid()}.{uuid.uuid4().hex}.tmp"
        hasher = hashlib.sha256()
        total = 0
        with host_path.open("rb") as src, tmp_path.open("wb") as dst:
            while chunk := src.read(_CHUNK_SIZE):
                total += len(chunk)
                if total > max_bytes:
                    dst.close()
                    tmp_path.unlink(missing_ok=True)
                    return SnapshotRecord(
                        version=fallback_version,
                        snapshot_id=None,
                        size=total,
                    )
                hasher.update(chunk)
                dst.write(chunk)

        digest = hasher.hexdigest()
        blob_path = blobs / digest
        with _REF_LOCK:
            if blob_path.exists():
                tmp_path.unlink(missing_ok=True)
            else:
                try:
                    os.replace(tmp_path, blob_path)
                except PermissionError:
                    # On Windows, concurrent writers racing on the identical digest
                    # can hit PermissionError if another process already placed and
                    # opened the blob.
                    if not blob_path.exists():
                        raise
                    tmp_path.unlink(missing_ok=True)
            tmp_path = None
            if chat_id:
                _register_chat_snapshots_locked(store_root, chat_id, {digest})

        return SnapshotRecord(
            version=digest[:16],
            snapshot_id=digest,
            size=total,
        )
    except OSError as exc:
        logger.warning("Failed to snapshot sent file {}: {}", host_path, exc)
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        return SnapshotRecord(
            version=fallback_version,
            snapshot_id=None,
            size=stat_result.st_size,
        )


def _register_chat_snapshots_locked(
    store_root: Path, chat_id: str, valid: set[str]
) -> None:
    ref_file = _ref_path(store_root, chat_id)
    existing = _read_ref_digests(ref_file)
    merged = existing | valid
    if merged != existing or not ref_file.exists():
        _write_ref_digests(ref_file, chat_id, merged)


def register_chat_snapshots(
    chat_id: str,
    digests: Iterable[str],
    *,
    root: Path | None = None,
) -> None:
    """Associate content-addressed snapshot digests with *chat_id*."""
    valid = {d for d in digests if is_valid_digest(d)}
    if not chat_id or not valid:
        return
    store_root = root if root is not None else default_snapshot_root()
    with _REF_LOCK:
        _register_chat_snapshots_locked(store_root, chat_id, valid)


def _parse_envelope(output: object) -> dict[str, Any] | None:
    current = output
    for _ in range(3):
        if isinstance(current, dict):
            return current
        if not isinstance(current, str):
            return None
        try:
            current = json.loads(current)
        except ValueError:
            return None
    return current if isinstance(current, dict) else None


def extract_snapshot_digests(messages: Iterable[Any]) -> set[str]:
    """Return every valid ``send_file`` snapshot digest referenced by *messages*."""
    digests: set[str] = set()
    for message in messages:
        if not isinstance(message, dict):
            continue
        parts = message.get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            if part.get("toolName") != "send_file":
                continue
            envelope = _parse_envelope(part.get("output"))
            if not envelope:
                continue
            metadata = envelope.get("metadata")
            if not isinstance(metadata, dict):
                continue
            snapshots = metadata.get("snapshots")
            if not isinstance(snapshots, dict):
                continue
            for value in snapshots.values():
                if is_valid_digest(value):
                    digests.add(value)
    return digests


def resolve_snapshot(
    chat_id: str,
    digest: str,
    *,
    root: Path | None = None,
    messages: Iterable[Any] | None = None,
) -> Path | None:
    """Return the blob path if *digest* belongs to *chat_id* and exists on disk."""
    if not chat_id or not is_valid_digest(digest):
        return None
    store_root = root if root is not None else default_snapshot_root()
    ref_file = _ref_path(store_root, chat_id)
    with _REF_LOCK:
        allowed = digest in _read_ref_digests(ref_file)
    if not allowed and messages is not None:
        if digest in extract_snapshot_digests(messages):
            register_chat_snapshots(chat_id, [digest], root=store_root)
            allowed = True
    if not allowed:
        return None
    blob_path = _blobs_dir(store_root) / digest
    return blob_path if blob_path.is_file() else None


def release_chat_snapshots(
    chat_ids: Iterable[str],
    *,
    root: Path | None = None,
) -> int:
    """Drop snapshot references for *chat_ids* and delete unreferenced blobs."""
    ids = [cid for cid in set(chat_ids) if cid]
    if not ids:
        return 0
    store_root = root if root is not None else default_snapshot_root()
    refs = _refs_dir(store_root)
    blobs = _blobs_dir(store_root)
    if not refs.is_dir():
        return 0

    with _REF_LOCK:
        candidates: set[str] = set()
        for chat_id in ids:
            ref_file = _ref_path(store_root, chat_id)
            if ref_file.exists():
                candidates.update(_read_ref_digests(ref_file))
                ref_file.unlink(missing_ok=True)
        if not candidates:
            return 0

        still_referenced: set[str] = set()
        for entry in refs.iterdir():
            if entry.suffix == ".json" and entry.is_file():
                still_referenced.update(_read_ref_digests(entry))

        removed = 0
        for digest in candidates - still_referenced:
            blob_path = blobs / digest
            try:
                if blob_path.is_file():
                    blob_path.unlink()
                    removed += 1
            except OSError as exc:
                logger.warning("Failed to remove orphan snapshot {}: {}", digest, exc)
        return removed
