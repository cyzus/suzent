"""Choosing where the notebook lives, and bringing this computer's memory along.

The notebook is a plain folder; where it sits decides how it syncs. This module
looks at a folder the user picked, tells what it is (empty, a Suzent notebook,
an Obsidian vault, any other folder), and copies this computer's notebook into
it. Nothing is ever overwritten: a page that differs on both sides is written
next to the original as a conflict copy, which the next dream merges.
"""

from __future__ import annotations

import filecmp
import os
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from suzent.logger import get_logger
from suzent.memory.sync_conflicts import (
    APPEND_ONLY,
    DEVICES_DIR,
    device_folder,
    device_name,
    find_conflict_copies,
    is_cloud_placeholder,
)

logger = get_logger(__name__)

CORE_MAP = "sovereign-brain/MEMORY.md"
_LEGACY_CORE_MAP = "Suzent/MEMORY.md"
# Other tools' folders and our own leftovers, never carried to the new place.
_SKIP_DIRS = {".obsidian", ".trash", ".git", ".stfolder"}
_TEXT_SUFFIXES = {".md", ".jsonl", ".json", ".txt"}


_reindex_task = None


class FolderKind(StrEnum):
    CURRENT = "current"
    EMPTY = "empty"
    SUZENT = "suzent"
    OBSIDIAN = "obsidian"
    OTHER = "other"


class MergeMode(StrEnum):
    MERGE = "merge"
    """Copy this computer's notebook in; differing pages become conflict copies."""
    USE_THEIRS = "use_theirs"
    """Use the folder as it is; this computer's notebook only goes to the backup."""


class LocationError(ValueError):
    """The chosen folder cannot hold the notebook."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# Folder names sync clients put in the path, matched case-insensitively.
_PROVIDER_MARKERS: list[tuple[str, re.Pattern[str]]] = [
    ("onedrive", re.compile(r"(^|/)onedrive( - [^/]+)?(/|$)", re.IGNORECASE)),
    (
        "icloud",
        re.compile(
            r"(^|/)(mobile documents|icloud ?drive|com~apple~clouddocs)(/|$)",
            re.IGNORECASE,
        ),
    ),
    ("dropbox", re.compile(r"(^|/)dropbox( \([^/]+\))?(/|$)", re.IGNORECASE)),
    (
        "google_drive",
        re.compile(r"(^|/)(google ?drive|my drive|googledrive)(/|$)", re.IGNORECASE),
    ),
    ("nutstore", re.compile(r"(^|/)(nutstore|坚果云)[^/]*(/|$)", re.IGNORECASE)),
    ("nextcloud", re.compile(r"(^|/)(nextcloud|owncloud)(/|$)", re.IGNORECASE)),
]
_ONEDRIVE_ENV = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")


def detect_provider(path: Path) -> str | None:
    """Which file-sync service keeps *path* in step, if one can be told."""
    resolved = path.expanduser().resolve()
    for var in _ONEDRIVE_ENV:
        root = os.environ.get(var)
        if root and resolved.is_relative_to(Path(root).resolve()):
            return "onedrive"
    for ancestor in [resolved, *resolved.parents]:
        if (ancestor / ".stfolder").exists():
            return "syncthing"
    text = resolved.as_posix()
    for provider, pattern in _PROVIDER_MARKERS:
        if pattern.search(text):
            return provider
    return None


@dataclass
class FolderInspection:
    path: str
    kind: FolderKind
    pages: int = 0
    provider: str | None = None
    last_device: str | None = None


def count_pages(folder: Path) -> int:
    """Markdown files outside hidden folders: a rough size for the user."""
    count = 0
    for _ in _visible_markdown(folder):
        count += 1
    return count


def _visible_markdown(folder: Path):
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if name.endswith(".md") and not name.startswith("."):
                yield Path(root) / name


def inspect_folder(target: Path, current: Path) -> FolderInspection:
    """Tell what the folder the user picked already holds.

    Raises LocationError when it cannot hold the notebook at all.
    """
    target = target.expanduser()
    if not target.is_absolute():
        raise LocationError("not_absolute", "Choose a full folder path.")
    if target.exists() and not target.is_dir():
        raise LocationError("not_a_folder", "That is a file, not a folder.")
    target = target.resolve()
    current = current.resolve()
    provider = detect_provider(target)
    if target == current:
        return FolderInspection(
            str(target), FolderKind.CURRENT, count_pages(target), provider
        )
    if target.is_relative_to(current) or current.is_relative_to(target):
        raise LocationError(
            "nested",
            "The new folder cannot be inside the current notebook, or contain it.",
        )
    if not target.exists() or not any(target.iterdir()):
        return FolderInspection(str(target), FolderKind.EMPTY, 0, provider)
    if not os.access(target, os.W_OK):
        raise LocationError("read_only", "Suzent cannot write to that folder.")

    pages = count_pages(target)
    if (
        (target / CORE_MAP).is_file()
        or (target / _LEGACY_CORE_MAP).is_file()
        or (target / DEVICES_DIR).is_dir()
    ):
        return FolderInspection(
            str(target),
            FolderKind.SUZENT,
            pages,
            provider,
            last_device=_last_tidied_device(target),
        )
    if (target / ".obsidian").is_dir():
        return FolderInspection(str(target), FolderKind.OBSIDIAN, pages, provider)
    return FolderInspection(str(target), FolderKind.OTHER, pages, provider)


@dataclass
class DeviceStatus:
    name: str
    this_device: bool
    tidied_at: str | None
    last_log: str | None


def list_devices(vault: Path) -> list[DeviceStatus]:
    """The computers that share this notebook, most recently tidied first."""
    import json

    folder = vault / DEVICES_DIR
    mine = device_folder().casefold()
    devices: list[DeviceStatus] = []
    try:
        entries = sorted(p for p in folder.iterdir() if p.is_dir())
    except OSError:
        entries = []
    for entry in entries:
        tidied_at = None
        try:
            state = json.loads((entry / "dream_state.json").read_text("utf-8"))
            tidied_at = state.get("tidied_at") if isinstance(state, dict) else None
        except (OSError, ValueError):
            pass
        logs = sorted((entry / "logs").glob("????-??-??.md")) if entry.is_dir() else []
        devices.append(
            DeviceStatus(
                name=entry.name,
                this_device=entry.name.casefold() == mine,
                tidied_at=tidied_at,
                last_log=logs[-1].stem if logs else None,
            )
        )
    devices.sort(key=lambda d: (not d.this_device, -(_sort_key(d.tidied_at))))
    return devices


def _sort_key(stamp: str | None) -> float:
    if not stamp:
        return 0.0
    try:
        return datetime.fromisoformat(stamp).timestamp()
    except ValueError:
        return 0.0


def _last_tidied_device(vault: Path) -> str | None:
    others = [
        d
        for d in list_devices(vault)
        if not d.this_device and (d.tidied_at or d.last_log)
    ]
    others.sort(key=lambda d: (d.tidied_at or "", d.last_log or ""), reverse=True)
    return others[0].name if others else None


@dataclass
class NotebookHealth:
    conflicts: int
    online_only: int


def notebook_health(vault: Path) -> NotebookHealth:
    """Conflict copies waiting for the dream, and files only stored online."""
    online_only = 0
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            if is_cloud_placeholder(Path(root) / name):
                online_only += 1
    return NotebookHealth(len(find_conflict_copies(vault)), online_only)


@dataclass
class MergeReport:
    copied: int = 0
    unchanged: int = 0
    merged: int = 0
    conflict_copies: list[str] = field(default_factory=list)
    kept_in_backup: list[str] = field(default_factory=list)
    backup: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def merge_into(source: Path, target: Path, mode: MergeMode) -> MergeReport:
    """Copy this computer's notebook at *source* into *target*.

    Never overwrites a file in *target*, except in this computer's own device
    folder, which only this computer writes.
    """
    report = MergeReport()
    target.mkdir(parents=True, exist_ok=True)
    if mode is MergeMode.USE_THEIRS or not source.is_dir():
        return report

    own_device = f"{DEVICES_DIR}/{device_folder()}/".casefold()
    stamp = datetime.now().strftime("%Y-%m-%d")
    for root, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(files):
            src = Path(root) / name
            rel = src.relative_to(source).as_posix()
            if name.startswith(".") and name.endswith(".tmp"):
                continue
            dst = target / rel
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                report.copied += 1
            elif filecmp.cmp(src, dst, shallow=False):
                report.unchanged += 1
            elif rel.casefold().startswith(own_device):
                if rel.endswith(".md") and "/logs/" in rel:
                    _union_lines(src, dst)
                else:
                    shutil.copy2(src, dst)
                report.merged += 1
            elif rel in APPEND_ONLY:
                _union_lines(src, dst)
                report.merged += 1
            elif src.suffix in _TEXT_SUFFIXES:
                copy = _conflict_copy_path(dst, stamp)
                shutil.copy2(src, copy)
                report.conflict_copies.append(copy.relative_to(target).as_posix())
            else:
                report.kept_in_backup.append(rel)
    logger.info(
        f"Notebook merged into {target}: {report.copied} copied, "
        f"{report.merged} merged, {len(report.conflict_copies)} conflict copies"
    )
    return report


def _union_lines(src: Path, dst: Path) -> None:
    have = dst.read_text(encoding="utf-8", errors="replace")
    seen = set(have.splitlines())
    extra = [
        ln
        for ln in src.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip() and ln not in seen
    ]
    if extra:
        prefix = "" if not have or have.endswith("\n") else "\n"
        with open(dst, "a", encoding="utf-8") as f:
            f.write(prefix + "\n".join(extra) + "\n")


def _conflict_copy_path(original: Path, stamp: str) -> Path:
    """A name every conflict reader recognises, e.g. `tea (LAPTOP conflicted copy 2026-12-01).md`."""
    tag = re.sub(r"[()]", "", device_name())
    for n in range(1, 100):
        suffix = "" if n == 1 else f" {n}"
        candidate = original.with_name(
            f"{original.stem} ({tag} conflicted copy {stamp}{suffix}){original.suffix}"
        )
        if not candidate.exists():
            return candidate
    raise LocationError("too_many_copies", f"Too many conflict copies of {original}")


def back_up_default(source: Path, backups_root: Path) -> Path | None:
    """Move the old default notebook aside, so nothing is lost and nothing is shared.

    Only the default folder in the data directory is moved. A folder the user
    chose themselves may be shared with their other computers, so it stays put.
    """
    if not source.is_dir():
        return None
    backups_root.mkdir(parents=True, exist_ok=True)
    backup = backups_root / f"notebook-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    shutil.move(str(source), str(backup))
    logger.info(f"Old notebook kept at {backup}")
    return backup


def _persist_location(target: Path) -> None:
    """Point this computer at *target*: local.yaml, never synced, and the live config.

    A `/mnt/notebook` sandbox mapping would win over `notebook_dir`, so it is
    dropped; the vault is always mounted there from `notebook_dir`.
    """
    import yaml

    from suzent.config import CONFIG
    from suzent.core.user_config import get_local_config_path
    from suzent.tools.filesystem.path_resolver import PathResolver

    def _maps_notebook(volume: str) -> bool:
        parsed = PathResolver.parse_volume_string(volume)
        return bool(parsed and parsed[1] == "/mnt/notebook")

    path = get_local_config_path()
    data: dict = {}
    if path.exists():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if isinstance(loaded, dict):
            data = loaded
    data["notebook_dir"] = str(target)
    volumes = list(CONFIG.sandbox_volumes or [])
    if any(_maps_notebook(v) for v in volumes):
        volumes = [v for v in volumes if not _maps_notebook(v)]
        data["sandbox_volumes"] = volumes
        CONFIG.sandbox_volumes = volumes
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    os.replace(tmp, path)
    CONFIG.notebook_dir = str(target)


def default_notebook_dir() -> Path:
    from suzent.config import DATA_DIR

    return (DATA_DIR / "notebook").resolve()


async def switch_notebook(target: Path, mode: MergeMode) -> MergeReport:
    """Move the notebook to *target*, bringing this computer's memory along.

    Memory stops while files move, so no dream or extraction writes to either
    folder half way, then starts again on the new folder and rebuilds its index.
    """
    import asyncio

    from suzent.config import DATA_DIR
    from suzent.memory import lifecycle

    current = Path(lifecycle.resolve_notebook_dir()).resolve()
    inspection = inspect_folder(target, current)
    target = Path(inspection.path)
    if inspection.kind is FolderKind.CURRENT:
        return MergeReport()
    if inspection.kind is not FolderKind.SUZENT:
        mode = MergeMode.MERGE

    await lifecycle.shutdown_memory_system()
    try:
        report = await asyncio.to_thread(merge_into, current, target, mode)
        # Commit the new location before moving anything away, so a failed
        # write leaves memory on the old folder, untouched.
        await asyncio.to_thread(_persist_location, target)
        if current == default_notebook_dir():
            backup = await asyncio.to_thread(
                back_up_default, current, DATA_DIR / "notebook-backups"
            )
            report.backup = str(backup) if backup else None
    finally:
        await lifecycle.init_memory_system()
    global _reindex_task
    _reindex_task = asyncio.create_task(_rebuild_index())
    return report


async def _rebuild_index() -> None:
    from suzent.config import CONFIG
    from suzent.memory.lifecycle import get_memory_manager

    manager = get_memory_manager()
    if manager is None or manager.markdown_store is None:
        return
    try:
        await manager._core_indexer.clear_and_full_reindex(
            markdown_store=manager.markdown_store,
            lancedb_store=manager.store,
            embedding_gen=manager.embedding_gen,
            user_id=CONFIG.user_id,
        )
    except Exception as e:
        logger.warning(f"Rebuilding the memory index after a move failed: {e}")
