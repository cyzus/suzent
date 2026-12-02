"""Local history of the memory vault, kept with git outside the vault.

The git directory lives in this computer's data folder (``notebook.git``), never
inside the vault: a ``.git`` folder in OneDrive or iCloud gets corrupted by the
sync app. The vault is git's work tree.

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
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from suzent.logger import get_logger

logger = get_logger(__name__)

GIT_TIMEOUT_S = 120
_SUBJECT_MAX = 72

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
        self.vault = Path(vault)
        self.git_dir = Path(git_dir)
        self.device = device
        self._lock = asyncio.Lock()
        self._ready = False

    @staticmethod
    def git_available() -> bool:
        return shutil.which("git") is not None

    def _git(self, *args: str, author: tuple[str, str] = SUZENT_AUTHOR) -> str:
        name, email = author
        env = {
            **os.environ,
            "GIT_DIR": str(self.git_dir),
            "GIT_WORK_TREE": str(self.vault),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
        }
        completed = subprocess.run(
            ["git", "-c", "core.quotepath=off", "-c", "core.autocrlf=false", *args],
            cwd=self.vault,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise RuntimeError(f"git {args[0]} failed: {detail}")
        return completed.stdout

    def _ensure(self) -> str:
        """Set the git directory up; say what it found: new, moved or same."""
        if self._ready:
            return "same"
        self.vault.mkdir(parents=True, exist_ok=True)
        found = "same"
        if not (self.git_dir / "HEAD").is_file():
            self.git_dir.mkdir(parents=True, exist_ok=True)
            self._git("init", "--quiet", "--initial-branch=main")
            found = "new"
        else:
            try:
                previous = self._git("config", "core.worktree").strip()
            except RuntimeError:
                previous = ""
            if previous and Path(previous) != self.vault:
                found = "moved"
        self._git("config", "core.worktree", str(self.vault))
        info = self.git_dir / "info"
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text("\n".join(_EXCLUDES) + "\n", encoding="utf-8")
        self._ready = True
        return found

    def _commit(
        self, message: str, author: tuple[str, str], trailers: dict[str, str]
    ) -> str | None:
        self._ensure()
        self._git("add", "--all")
        if not self._git("status", "--porcelain").strip():
            return None
        lines = [message.strip()]
        trailer_lines = [f"{k}: {v}" for k, v in trailers.items() if v]
        if self.device:
            trailer_lines.append(f"Device: {self.device}")
        if trailer_lines:
            lines += ["", *trailer_lines]
        self._git(
            "commit", "--quiet", "--no-verify", "-m", "\n".join(lines), author=author
        )
        return self._git("rev-parse", "--short", "HEAD").strip()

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

    async def start(self) -> str | None:
        """Open the history when memory starts, committing what changed meanwhile."""
        async with self._lock:
            try:
                found = await asyncio.to_thread(self._ensure)
            except Exception as e:
                logger.warning(f"Vault history: could not open: {e}")
                return None
        if found == "new":
            return await self.commit("Start vault history")
        if found == "moved":
            return await self.commit(f"Move the vault to {self.vault}")
        return await self.record_outside_changes()

    async def record_outside_changes(self) -> str | None:
        """Commit what changed since Suzent last wrote, as made outside Suzent."""
        return await self.commit("Changed outside Suzent", outside=True)

    def _log(self, limit: int) -> list[Commit]:
        self._ensure()
        try:
            out = self._git("log", f"-{limit}", "--format=%h%x1f%s%x1f%an%x1f%aI%x1e")
        except RuntimeError:
            return []
        commits = []
        for record in out.split("\x1e"):
            parts = record.strip().split("\x1f")
            if len(parts) == 4:
                commits.append(Commit(*parts))
        return commits

    async def log(self, limit: int = 50) -> list[Commit]:
        async with self._lock:
            return await asyncio.to_thread(self._log, limit)


_history: VaultHistory | None = None


def history_git_dir() -> Path:
    from suzent.config import DATA_DIR

    return DATA_DIR / "notebook.git"


def open_history(vault: str | Path) -> VaultHistory | None:
    """Start (or re-point) this computer's vault history; None without git."""
    global _history
    if not VaultHistory.git_available():
        logger.info("Vault history off: git is not installed")
        _history = None
        return None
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
