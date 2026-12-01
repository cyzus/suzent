"""Living with a notebook vault that a file-sync service also writes.

The vault can sit in a folder that OneDrive, iCloud Drive, Dropbox, Syncthing or
Nutstore keeps in step across the user's computers. Those services never merge:
when two computers change the same file between syncs they keep both, under a
renamed "conflict copy". They can also leave a file as an online-only
placeholder that has no content on this disk.

This module recognises both. Conflict copies of append-only files are merged here,
line by line. Copies of pages are left for the dream to merge, because only a
reader of the content can decide which claim wins.
"""

from __future__ import annotations

import difflib
import os
import platform
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from suzent.logger import get_logger

logger = get_logger(__name__)

# Files only ever appended to, so a union of both copies' lines is the right merge.
APPEND_ONLY = frozenset({"log.md", ".state/rejected.jsonl", ".state/tombstones.jsonl"})

# One folder per computer, holding what only that computer writes: its daily logs
# and its consolidation progress. The folder names also let a OneDrive copy named
# "<page>-<DEVICE>.md" be told apart from a page whose name happens to end in a
# capitalised word.
DEVICES_DIR = ".state/devices"

# Unambiguous suffixes: the service names the copy as a conflict.
_EXPLICIT = [
    # Dropbox, Nextcloud, ownCloud: "page (Suzy's conflicted copy 2026-12-01).md"
    re.compile(r"^(?P<base>.+?) \([^()]*conflicted copy[^()]*\)$", re.IGNORECASE),
    # Nutstore (坚果云) and other Chinese-language clients
    re.compile(r"^(?P<base>.+?)[ _]?[(（][^()（）]*冲突[^()（）]*[)）]$"),
    # Syncthing: "page.sync-conflict-20261201-153045-ABCDEFG.md"
    re.compile(r"^(?P<base>.+?)\.sync-conflict-\d{8}-\d{6}-[A-Z0-9]{7}$"),
]
# iCloud Drive and Finder: "page 2.md"; generic copies: "page (1).md". These also
# match ordinary names ("Chapter 2"), so they count only when the content agrees.
_NUMBERED = re.compile(r"^(?P<base>.+?)(?: \d| \(\d+\))$")
_NUMBERED_MIN_SIMILARITY = 0.6
# OneDrive appends the computer name: "page-DESKTOP-ABC1234.md", maybe with "-1".
_COUNTER = re.compile(r"-\d+$")

# Windows marks cloud placeholders with these attributes; reading one downloads it.
_RECALL_ATTRIBUTES = 0x00400000 | 0x00040000  # RECALL_ON_DATA_ACCESS | RECALL_ON_OPEN
_OFFLINE = 0x00001000


@dataclass(frozen=True)
class ConflictCopy:
    copy: Path
    original: Path


def device_name() -> str:
    """This computer's name as file-sync services spell it in conflict copies."""
    name = os.environ.get("COMPUTERNAME") or platform.node() or "device"
    return name.split(".")[0].strip() or "device"


def device_folder() -> str:
    """This computer's folder name under DEVICES_DIR."""
    return _safe_name(device_name())


def device_dir(vault: Path) -> Path:
    """The vault folder only this computer writes to."""
    return vault / DEVICES_DIR / device_folder()


def register_device(vault: Path) -> None:
    """Create this computer's folder in the vault (best-effort, never raises)."""
    folder = device_dir(vault)
    try:
        if folder.is_file():  # an empty marker from before devices had folders
            folder.unlink()
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.debug(f"Could not register device in vault: {e}")


def known_devices(vault: Path) -> set[str]:
    names = {device_name().casefold()}
    folder = vault / DEVICES_DIR
    try:
        names.update(p.name.casefold() for p in folder.iterdir())
    except OSError:
        pass
    return names


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.-]", "_", name) or "device"


def is_cloud_placeholder(path: Path) -> bool:
    """Whether *path* is an online-only file with no content on this disk."""
    if path.name.endswith(".icloud"):
        return True
    try:
        st = path.stat()
    except OSError:
        return False
    attributes = getattr(st, "st_file_attributes", 0)
    if attributes & (_RECALL_ATTRIBUTES | _OFFLINE):
        return True
    # macOS marks evicted iCloud files as dataless.
    return bool(getattr(st, "st_flags", 0) & getattr(stat, "SF_DATALESS", 0))


def conflict_original(path: Path, devices: set[str]) -> Path | None:
    """The file *path* is a sync conflict copy of, or None."""
    stem, suffix = path.stem, path.suffix
    if not suffix:
        return None
    for pattern in _EXPLICIT:
        match = pattern.match(stem)
        if match:
            return _existing(path, match.group("base"))
    for base, tag in _device_splits(stem):
        if _safe_name(tag).casefold() in devices:
            original = _existing(path, base)
            if original is not None:
                return original
    match = _NUMBERED.match(stem)
    if match:
        original = _existing(path, match.group("base"))
        if original is not None and _similar(path, original):
            return original
    return None


def _device_splits(stem: str) -> list[tuple[str, str]]:
    """Each way to read *stem* as "<base>-<device name>", counter dropped."""
    splits = []
    for i, ch in enumerate(stem):
        if ch == "-" and 0 < i < len(stem) - 1:
            base, tag = stem[:i], stem[i + 1 :]
            splits.append((base, tag))
            if _COUNTER.search(tag):
                splits.append((base, _COUNTER.sub("", tag)))
    return splits


def _existing(path: Path, base: str) -> Path | None:
    original = path.with_name(base.rstrip() + path.suffix)
    return original if original != path and original.is_file() else None


def _similar(a: Path, b: Path) -> bool:
    try:
        left, right = _read(a), _read(b)
    except OSError:
        return False
    if not left.strip() or left == right:
        return True
    ratio = difflib.SequenceMatcher(None, left, right, autojunk=False).quick_ratio()
    return ratio >= _NUMBERED_MIN_SIMILARITY


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def find_conflict_copies(vault: Path) -> list[ConflictCopy]:
    """Every conflict copy in the vault, pages and `.state` files alike."""
    devices = known_devices(vault)
    found: list[ConflictCopy] = []
    for path in sorted(vault.rglob("*")):
        rel = path.relative_to(vault)
        if not path.is_file() or _skipped_dir(rel):
            continue
        original = conflict_original(path, devices)
        if original is not None:
            found.append(ConflictCopy(copy=path, original=original))
    return found


def _skipped_dir(rel: Path) -> bool:
    """Hidden folders other than `.state` belong to other tools (.obsidian, .git)."""
    return any(part.startswith(".") and part != ".state" for part in rel.parts[:-1])


def reconcile(vault: Path) -> list[ConflictCopy]:
    """Settle what can be settled without reading for meaning.

    A copy that is empty or matches its original is deleted; a copy of an
    append-only file has its new lines appended to the original, then is deleted.
    Returns the page copies left for the dream to merge.
    """
    remaining: list[ConflictCopy] = []
    for conflict in find_conflict_copies(vault):
        try:
            if _settle(vault, conflict):
                conflict.copy.unlink()
                logger.info(
                    f"Merged sync conflict copy {conflict.copy.name} into "
                    f"{conflict.original.name}"
                )
            else:
                remaining.append(conflict)
        except OSError as e:
            logger.warning(f"Could not settle conflict copy {conflict.copy}: {e}")
            remaining.append(conflict)
    return remaining


def _settle(vault: Path, conflict: ConflictCopy) -> bool:
    copy_text = _read(conflict.copy)
    original_text = _read(conflict.original)
    if not copy_text.strip() or copy_text == original_text:
        return True
    rel = conflict.original.relative_to(vault).as_posix()
    if rel not in APPEND_ONLY:
        return False
    have = set(original_text.splitlines())
    extra = [ln for ln in copy_text.splitlines() if ln.strip() and ln not in have]
    if extra:
        prefix = "" if original_text.endswith("\n") or not original_text else "\n"
        with open(conflict.original, "a", encoding="utf-8") as f:
            f.write(prefix + "\n".join(extra) + "\n")
    return True


def atomic_write_text(path: Path, text: str) -> None:
    """Replace *path* whole, so a sync service never uploads a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
