"""Index what the agent delivered, across every project.

Two sources: each project library's ``artifacts/`` folder, and files the agent
handed over with ``send_file`` or made with a media tool, read from chat
transcripts. Transcripts also tell which chat produced a library file.
"""

import asyncio
import json
import time
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from threading import Lock
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel

from suzent.config import CONFIG
from suzent.core.library_index import ARTIFACTS_DIRNAME
from suzent.logger import get_logger
from suzent.mobile.media import media_id

logger = get_logger(__name__)

type ArtifactKind = Literal["image", "video", "audio", "file"]

OUTPUT_TOOLS = {"generate_image", "edit_image", "check_video", "speak", "send_file"}
FILE_WRITE_TOOLS = {"write_file", "edit_file"}
MAX_FILES_PER_PROJECT = 2000
ARTIFACT_INDEX_TTL_S = 8.0

_KINDS: dict[str, ArtifactKind] = {
    **dict.fromkeys(("png", "jpg", "jpeg", "gif", "webp", "svg"), "image"),
    **dict.fromkeys(("mp4", "mov", "webm", "m4v"), "video"),
    **dict.fromkeys(("mp3", "wav", "ogg", "m4a", "aac", "flac", "opus"), "audio"),
}


class ArtifactProject(BaseModel):
    id: str
    name: str
    count: int


class ArtifactEntry(BaseModel):
    path: str
    """Where the file lives on this computer."""
    name: str
    kind: ArtifactKind
    project_id: str
    chat_id: str | None
    """The chat that produced it, when a transcript says so."""
    chat_title: str | None
    serve_chat_id: str | None
    """A chat whose file access reaches the file, for previews."""
    modified: float
    size: int


class ArtifactIndex(BaseModel):
    projects: list[ArtifactProject]
    items: list[ArtifactEntry]


def artifact_kind(path: str) -> ArtifactKind:
    return _KINDS.get(Path(path).suffix.lower().lstrip("."), "file")


def _tool_paths(part: dict[str, Any]) -> list[str]:
    tool_name = part.get("toolName")
    if part.get("type") != "tool" or (
        tool_name not in OUTPUT_TOOLS and tool_name not in FILE_WRITE_TOOLS
    ):
        return []
    if part.get("state") == "error" or part.get("outcome"):
        return []
    try:
        result = json.loads(part.get("output") or "")
    except (TypeError, ValueError):
        return []
    if not isinstance(result, dict):
        return []
    # A send_file a chat app refused still names files that exist here.
    if result.get("success") is False and tool_name != "send_file":
        return []
    meta = result.get("metadata") or {}
    if tool_name in FILE_WRITE_TOOLS:
        path = meta.get("abs_path") or meta.get("file_path")
        if isinstance(path, str) and f"/{ARTIFACTS_DIRNAME}/" in path.replace(
            "\\", "/"
        ):
            return [path]
        return []
    paths = meta.get("saved_paths")
    return (
        [p for p in paths if isinstance(p, str) and p]
        if isinstance(paths, list)
        else []
    )


def transcript_outputs(messages: list[Any]) -> list[str]:
    """Paths of files a chat's tools delivered, oldest first."""
    found: list[str] = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        for part in message.get("parts") or []:
            if isinstance(part, dict):
                found.extend(_tool_paths(part))
    return found


def _is_virtual_or_relative(path: str) -> bool:
    normalized = path.replace("\\", "/")
    if normalized.startswith(
        ("/workspace/", "/shared/", "/mnt/", "/persistence/", "/uploads/")
    ):
        return True
    if len(path) >= 2 and path[1] == ":":
        return False
    return not Path(path).is_absolute()


def _to_host(
    path: str, project_dir: Path, resolve: Callable[[str], Path]
) -> Path | None:
    normalized = path.replace("\\", "/")
    if normalized.startswith("/workspace/"):
        candidate = project_dir / normalized.removeprefix("/workspace/")
    else:
        candidate = Path(path)
        if not candidate.exists():
            if not _is_virtual_or_relative(path):
                return None
            try:
                candidate = resolve(path)
            except Exception:
                return None
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    return resolved if resolved.is_file() else None


def _lazy_resolver(chat_id: str) -> Callable[[str], Path]:
    """Build the chat's file resolver only if a path needs it."""
    built: list[Any] = []

    def resolve(path: str) -> Path:
        if not built:
            from suzent.routes.sandbox_routes import _get_resolver_for_request

            built.append(_get_resolver_for_request(chat_id))
        return built[0].resolve(path)

    return resolve


def _library_files(project_dir: Path) -> list[Path]:
    root = project_dir / ARTIFACTS_DIRNAME
    if not root.is_dir():
        return []
    files: list[Path] = []
    for path in root.rglob("*"):
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        if path.is_file():
            files.append(path.resolve())
            if len(files) >= MAX_FILES_PER_PROJECT:
                logger.warning("Artifact index stopped at {} files", len(files))
                break
    return files


_outputs_cache: dict[str, tuple[int, list[str]]] = {}
_resolved_cache: dict[tuple[str, str], tuple[int, list[Path]]] = {}
_outputs_lock = Lock()


def _outputs_by_chat(
    db: Any, revisions: list[tuple[str, str, str, int | None]]
) -> dict[str, list[str]]:
    """Each chat's delivered paths, reading only transcripts changed since last time.

    Transcripts are the bulk of the database, so parsing all of them on every
    visit made the page slower the longer Suzent was used.
    """
    with _outputs_lock:
        cached = {
            chat_id: _outputs_cache[chat_id][1]
            for chat_id, _title, _project, seq in revisions
            if seq is not None
            and chat_id in _outputs_cache
            and _outputs_cache[chat_id][0] == seq
        }
    stale = [chat_id for chat_id, *_ in revisions if chat_id not in cached]
    seqs = {chat_id: seq for chat_id, _title, _project, seq in revisions}
    fresh = {
        chat_id: transcript_outputs(messages)
        for batch in batched(stale, 8)
        for chat_id, messages in db.chat_messages(list(batch)).items()
    }
    with _outputs_lock:
        _outputs_cache.clear()
        _outputs_cache.update(
            (chat_id, (seqs[chat_id], outputs))
            for chat_id, outputs in (cached | fresh).items()
            if seqs.get(chat_id) is not None
        )
    return cached | fresh


@dataclass(frozen=True)
class _CachedArtifactIndex:
    index: ArtifactIndex
    built_at: float
    by_id: dict[str, ArtifactEntry]


_builds: dict[asyncio.AbstractEventLoop, asyncio.Task[ArtifactIndex]] = {}
_index_cache_lock = Lock()
_cached_index: _CachedArtifactIndex | None = None


def artifact_entry_id(item: ArtifactEntry) -> str:
    """Stable opaque id tied to path, mtime and size so rewritten files never show stale."""
    return media_id(item.path, f"{item.modified}:{item.size}")


def invalidate_artifact_index() -> None:
    """Drop the cached index snapshot so the next read rescans immediately."""
    global _cached_index
    with _index_cache_lock:
        _cached_index = None


def _store_cached_index(index: ArtifactIndex) -> _CachedArtifactIndex:
    global _cached_index
    snapshot = _CachedArtifactIndex(
        index=index,
        built_at=time.monotonic(),
        by_id={artifact_entry_id(item): item for item in index.items},
    )
    with _index_cache_lock:
        _cached_index = snapshot
    return snapshot


def _fresh_cached_index(max_age: float) -> _CachedArtifactIndex | None:
    if max_age <= 0:
        return None
    with _index_cache_lock:
        snapshot = _cached_index
    if snapshot is None:
        return None
    if time.monotonic() - snapshot.built_at < max_age:
        return snapshot
    return None


def _build_and_cache_artifact_index() -> ArtifactIndex:
    index = build_artifact_index()
    _store_cached_index(index)
    return index


async def load_artifact_index(*, max_age: float = 0.0) -> ArtifactIndex:
    """Share a cold scan across startup, sidebar refreshes and retries.

    When ``max_age > 0``, returns the cached snapshot directly if it is younger
    than ``max_age`` seconds; otherwise coalesces concurrent rebuilds on the
    running event loop.
    """
    cached = _fresh_cached_index(max_age)
    if cached is not None:
        return cached.index
    loop = asyncio.get_running_loop()
    task = _builds.get(loop)
    if task is None:
        task = loop.create_task(asyncio.to_thread(_build_and_cache_artifact_index))
        _builds[loop] = task
        task.add_done_callback(lambda _: _builds.pop(loop, None))
    return await asyncio.shield(task)


def _entry_matches_disk(entry: ArtifactEntry) -> bool:
    try:
        stat = Path(entry.path).stat()
    except OSError:
        return False
    return stat.st_mtime == entry.modified and stat.st_size == entry.size


async def lookup_artifact_entry(
    wanted_id: str, *, max_age: float = ARTIFACT_INDEX_TTL_S
) -> ArtifactEntry | None:
    """O(1) artifact lookup by opaque id, rebuilding at most once on cache miss."""
    with _index_cache_lock:
        snapshot = _cached_index
    if snapshot is not None:
        entry = snapshot.by_id.get(wanted_id)
        if entry is not None:
            if await asyncio.to_thread(_entry_matches_disk, entry):
                return entry
            invalidate_artifact_index()
            snapshot = None

    was_fresh = (
        snapshot is not None and (time.monotonic() - snapshot.built_at) < max_age
    )
    await load_artifact_index(max_age=0.0 if was_fresh else max_age)
    with _index_cache_lock:
        updated = _cached_index
    if updated is not None and (entry := updated.by_id.get(wanted_id)) is not None:
        return entry
    if not was_fresh and max_age > 0:
        # The first load may have served an existing TTL snapshot that predated a brand-new file.
        await load_artifact_index(max_age=0.0)
        with _index_cache_lock:
            refreshed = _cached_index
        if refreshed is not None:
            return refreshed.by_id.get(wanted_id)
    return None


def build_artifact_index() -> ArtifactIndex:
    """Every project's deliverables, newest first."""
    from suzent.database import get_database

    db = get_database()
    projects = db.list_projects()
    project_dirs = {
        project.id: Path(CONFIG.sandbox_data_path) / "projects" / project.slug
        for project in projects
    }
    revisions = db.list_chat_revisions(list(project_dirs))
    chat_outputs = _outputs_by_chat(db, revisions)

    origin: dict[Path, tuple[str, str]] = {}
    # Archived chats still exist, so they can serve a library whose chats are all archived.
    serve_chat: dict[str, str] = db.project_chat_ids(list(project_dirs))
    delivered: dict[Path, str] = {}
    for chat_id, title, project_id, seq in revisions:
        serve_chat[project_id] = chat_id
        outputs = chat_outputs.get(chat_id)
        if not outputs:
            continue
        project_dir = project_dirs[project_id]
        cache_key = (chat_id, str(project_dir))
        with _outputs_lock:
            cached_hosts = (
                _resolved_cache[cache_key][1]
                if seq is not None
                and cache_key in _resolved_cache
                and _resolved_cache[cache_key][0] == seq
                else None
            )
        if cached_hosts is None:
            resolver = _lazy_resolver(chat_id)
            hosts = [
                host
                for raw in outputs
                if (host := _to_host(raw, project_dir, resolver)) is not None
            ]
            if seq is not None:
                with _outputs_lock:
                    _resolved_cache[cache_key] = (seq, hosts)
        else:
            hosts = [host for host in cached_hosts if host.is_file()]
        for host in hosts:
            origin[host] = (chat_id, title)
            delivered.setdefault(host, project_id)

    entries: dict[Path, ArtifactEntry] = {}

    def add(path: Path, project_id: str) -> None:
        if path in entries:
            return
        stat = path.stat()
        chat_id, title = origin.get(path, (None, None))
        entries[path] = ArtifactEntry(
            path=str(path),
            name=path.name,
            kind=artifact_kind(path.name),
            project_id=project_id,
            chat_id=chat_id,
            chat_title=title,
            serve_chat_id=chat_id or serve_chat.get(project_id),
            modified=stat.st_mtime,
            size=stat.st_size,
        )

    for project_id, project_dir in project_dirs.items():
        for path in _library_files(project_dir):
            add(path, project_id)
    for path, project_id in delivered.items():
        add(path, project_id)

    items = sorted(entries.values(), key=lambda entry: entry.modified, reverse=True)
    counts: dict[str, int] = {}
    for item in items:
        counts[item.project_id] = counts.get(item.project_id, 0) + 1
    return ArtifactIndex(
        projects=[
            ArtifactProject(id=p.id, name=p.name, count=counts.get(p.id, 0))
            for p in projects
        ],
        items=items,
    )
