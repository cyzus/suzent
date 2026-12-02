"""Local history of the memory vault, kept with git outside the vault.

The git directory lives in this computer's data folder (``notebook.git``), never
inside the vault: a ``.git`` folder in OneDrive or iCloud gets corrupted by the
sync app. It is a bare repository that is given the vault as its work tree each
time it is opened, so not even a ``.git`` pointer file is written to the vault.
pygit2 (libgit2) is used rather than the ``git`` command, which many computers
lack and which on a Mac without developer tools pops up an install dialog.

Commits are made per piece of work, not per write:

- each tidy-up is one commit, its summary the message;
- a chat turn that changed the vault is one commit, naming the chat;
- changes Suzent did not make (an edit in Obsidian, a file synced from another
  computer) are committed on their own before Suzent writes, so each commit says
  who made it.

Each computer keeps its own history. Nothing is pushed or pulled here.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pygit2

from suzent.logger import get_logger

logger = get_logger(__name__)

_SUBJECT_MAX = 72
_WORKTREE_KEY = "suzent.worktree"

# Per-computer state and other tools' folders are not knowledge.
_EXCLUDES = (
    ".state/",
    ".obsidian/workspace*.json",
    ".obsidian/cache",
    ".trash/",
    ".stfolder/",
    ".stversions/",
    "*.tmp",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
)

SUZENT_AUTHOR = ("Suzent", "suzent@localhost")
OUTSIDE_AUTHOR = ("Outside Suzent", "outside@localhost")


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    author: str
    date: str


def _subject(text: str) -> str:
    line = " ".join(text.strip().split())
    if len(line) <= _SUBJECT_MAX:
        return line
    return line[: _SUBJECT_MAX - 1].rstrip() + "…"


class VaultHistory:
    """Commits the vault's changes to a git directory kept outside it."""

    def __init__(self, vault: Path, git_dir: Path, device: str = "") -> None:
        self.vault = Path(vault).resolve()
        self.git_dir = Path(git_dir).resolve()
        self.device = device
        self._lock = asyncio.Lock()
        self._repo: pygit2.Repository | None = None

    def _open(self) -> str:
        """Open the repository on the vault; say what it found: new, moved or same."""
        if self._repo is not None:
            return "same"
        self.vault.mkdir(parents=True, exist_ok=True)
        found = "same"
        if not (self.git_dir / "HEAD").is_file():
            self.git_dir.mkdir(parents=True, exist_ok=True)
            pygit2.init_repository(str(self.git_dir), bare=True, initial_head="main")
            found = "new"
        repo = pygit2.Repository(str(self.git_dir))
        previous = repo.config[_WORKTREE_KEY] if _WORKTREE_KEY in repo.config else ""
        if previous and Path(previous) != self.vault and found != "new":
            found = "moved"
        repo.config[_WORKTREE_KEY] = str(self.vault)
        repo.workdir = str(self.vault)
        info = self.git_dir / "info"
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text("\n".join(_EXCLUDES) + "\n", encoding="utf-8")
        self._repo = repo
        return found

    def _commit(
        self, message: str, author: tuple[str, str], trailers: dict[str, str]
    ) -> str | None:
        self._open()
        repo = self._repo
        index = repo.index
        index.read()
        index_file = self.git_dir / "index"
        # A file written within a second of the index looks unchanged to the stat
        # cache when its size is the same; such files are hashed again.
        racy_after = index_file.stat().st_mtime - 2 if index_file.exists() else None
        for entry in list(index):
            path = self.vault / entry.path
            try:
                modified = path.stat().st_mtime
            except OSError:
                index.remove(entry.path)
                continue
            if racy_after is not None and modified >= racy_after:
                index.remove(entry.path)
        index.add_all()
        index.write()
        tree = index.write_tree()
        parents = [] if repo.head_is_unborn else [repo.head.target]
        if parents and repo[parents[0]].tree_id == tree:
            return None
        lines = [message.strip()]
        trailer_lines = [f"{k}: {v}" for k, v in trailers.items() if v]
        if self.device:
            trailer_lines.append(f"Device: {self.device}")
        if trailer_lines:
            lines += ["", *trailer_lines]
        signature = pygit2.Signature(*author)
        oid = repo.create_commit(
            "HEAD", signature, signature, "\n".join(lines) + "\n", tree, parents
        )
        return str(oid)[:7]

    async def start(self) -> str | None:
        """Open the history when memory starts, committing what changed meanwhile."""
        async with self._lock:
            try:
                found = await asyncio.to_thread(self._open)
            except Exception as e:
                logger.warning(f"Vault history: could not open: {e}")
                return None
        if found == "new":
            return await self.commit("Start vault history")
        if found == "moved":
            return await self.commit(f"Move the vault to {self.vault}")
        return await self.record_outside_changes()

    async def commit(
        self,
        message: str,
        *,
        trailers: dict[str, str] | None = None,
        outside: bool = False,
    ) -> str | None:
        """Commit everything that changed in the vault; None when nothing did."""
        author = OUTSIDE_AUTHOR if outside else SUZENT_AUTHOR
        async with self._lock:
            try:
                return await asyncio.to_thread(
                    self._commit, message, author, trailers or {}
                )
            except Exception as e:
                logger.warning(f"Vault history: could not commit: {e}")
                return None

    async def record_outside_changes(self) -> str | None:
        """Commit what changed since Suzent last wrote, as made outside Suzent."""
        return await self.commit("Changed outside Suzent", outside=True)

    def _log(self, limit: int) -> list[Commit]:
        self._open()
        repo = self._repo
        if repo.head_is_unborn:
            return []
        commits = []
        for commit in repo.walk(
            repo.head.target,
            pygit2.enums.SortMode.TOPOLOGICAL | pygit2.enums.SortMode.TIME,
        ):
            if len(commits) >= limit:
                break
            when = datetime.fromtimestamp(
                commit.author.time,
                timezone(timedelta(minutes=commit.author.offset)),
            )
            commits.append(
                Commit(
                    sha=str(commit.id)[:7],
                    subject=commit.message.split("\n", 1)[0],
                    author=commit.author.name,
                    date=when.isoformat(),
                )
            )
        return commits

    async def log(self, limit: int = 50) -> list[Commit]:
        async with self._lock:
            return await asyncio.to_thread(self._log, limit)

    def tracked_paths(self) -> list[str]:
        self._open()
        index = self._repo.index
        index.read()
        return sorted(entry.path for entry in index)


_history: VaultHistory | None = None


def history_git_dir() -> Path:
    from suzent.config import DATA_DIR

    return DATA_DIR / "notebook.git"


def open_history(vault: str | Path) -> VaultHistory:
    """Start (or re-point) this computer's vault history."""
    global _history
    from suzent.memory.sync_conflicts import device_name

    _history = VaultHistory(Path(vault), history_git_dir(), device=device_name())
    return _history


def get_history() -> VaultHistory | None:
    return _history


def tidy_up_message(result: dict) -> tuple[str, dict[str, str]]:
    """The commit for a tidy-up: its summary, and the watermark it reached."""
    phase = "Lint" if result.get("phase") == "lint" else "Tidy-up"
    summary = str(result.get("summary") or "").strip()
    finished = result.get("advanced", True) and not result.get("error")
    head = f"{phase}: {summary}" if summary else phase
    if not finished:
        head = f"{phase} stopped: {summary or 'no changes'}"
    message = _subject(head)
    if summary and _subject(summary) != summary:
        message += "\n\n" + summary
    trailers = {}
    if result.get("watermark") and result.get("phase") != "lint":
        trailers["Watermark"] = str(result["watermark"])
    return message, trailers
