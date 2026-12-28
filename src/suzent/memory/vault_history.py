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

The tidy-up agent reads this history and commits its own work, one commit per
change it makes: with ``git`` in its shell (``shell_env`` points git at this
repository) or, where there is no git or the shell is sandboxed, through
``tools/recall/vault_history_tool.py``. Its tidy-up commit then only holds what
it left uncommitted. History is only ever added to; a shell can rewrite it, so
``keep_history`` joins anything a run dropped back in.

Each computer keeps its own history. With a Git remote (``vault_remote``) the
computers share it, and ``.state`` (each computer's logs and the shared lint
record) is committed too, so it reaches the others; without one, ``.state``
stays out of the history.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from suzent.libgit2 import pygit2

from suzent.logger import get_logger

logger = get_logger(__name__)

_SUBJECT_MAX = 72
_WORKTREE_KEY = "suzent.worktree"

# Other tools' folders and per-computer state are not knowledge.
_STATE_EXCLUDE = ".state/"
_EXCLUDES = (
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
# What the user does through Suzent's own screens, such as restoring a page.
USER_AUTHOR = ("You", "you@localhost")


_PATCH_MAX = 20_000
# Larger files (videos, big PDFs) stay out of the history so it stays small
# enough to share; they are listed in the sync status instead.
MAX_FILE_BYTES = 20 * 1024 * 1024


class HistoryError(ValueError):
    """A request the history cannot answer: an unknown commit or a bad path."""


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    author: str
    date: str
    body: str = ""
    device: str = ""


@dataclass(frozen=True)
class PageChange:
    commit: Commit
    added: int
    deleted: int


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
        # Shared with other computers through a remote: `.state` is committed too.
        self.share_state = False
        self.too_large: list[str] = []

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
        self._repo = repo
        self._write_excludes()
        return found

    def _write_excludes(self) -> None:
        excludes = list(_EXCLUDES)
        if not self.share_state:
            excludes.insert(0, _STATE_EXCLUDE)
        info = self.git_dir / "info"
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text("\n".join(excludes) + "\n", encoding="utf-8")

    def set_shared(self, shared: bool) -> None:
        """Commit `.state` too (shared with other computers) or keep it out."""
        self.share_state = shared
        if self._repo is not None:
            self._write_excludes()

    def exclusive(self) -> asyncio.Lock:
        """The lock every history write takes; held while a sync merges."""
        return self._lock

    def _commit(
        self,
        message: str,
        author: tuple[str, str],
        trailers: dict[str, str],
        allow_empty: bool = False,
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
        head_tree = None if repo.head_is_unborn else repo[repo.head.target].tree
        self._leave_out_large(index, head_tree)
        if author == OUTSIDE_AUTHOR and self.share_state:
            # Suzent writes `.state` itself, often just after a commit; those
            # writes ride along with its next commit rather than being labelled
            # as outside edits.
            self._keep_as_committed(index, head_tree, _STATE_EXCLUDE)
        elif not self.share_state:
            # No longer shared: stop tracking it (the files stay on disk).
            for entry in list(index):
                if entry.path.startswith(_STATE_EXCLUDE):
                    index.remove(entry.path)
        index.write()
        tree = index.write_tree()
        parents = [] if repo.head_is_unborn else [repo.head.target]
        if parents and repo[parents[0]].tree_id == tree and not allow_empty:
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

    def _leave_out_large(self, index: pygit2.Index, head: pygit2.Tree | None) -> None:
        """Keep files over MAX_FILE_BYTES as last committed, or out if never were."""
        too_large = []
        for entry in list(index):
            try:
                size = (self.vault / entry.path).stat().st_size
            except OSError:
                continue
            if size <= MAX_FILE_BYTES:
                continue
            too_large.append(entry.path)
            self._reset_entry(index, head, entry.path)
        self.too_large = too_large

    @staticmethod
    def _reset_entry(index: pygit2.Index, head: pygit2.Tree | None, path: str) -> None:
        try:
            committed = head[path] if head is not None else None
        except KeyError:
            committed = None
        if committed is None:
            index.remove(path)
        else:
            index.add(pygit2.IndexEntry(path, committed.id, committed.filemode))

    def _keep_as_committed(
        self, index: pygit2.Index, head: pygit2.Tree | None, prefix: str
    ) -> None:
        """Put every path under *prefix* back as the last commit has it."""
        for entry in list(index):
            if entry.path.startswith(prefix):
                self._reset_entry(index, head, entry.path)
        if head is None:
            return
        try:
            folder = head[prefix.rstrip("/")]
        except KeyError:
            return
        stack = [(prefix, repo_tree) for repo_tree in [self._repo[folder.id]]]
        while stack:
            base, tree = stack.pop()
            for item in tree:
                path = base + item.name
                if item.type_str == "tree":
                    stack.append((path + "/", self._repo[item.id]))
                elif path not in index:
                    index.add(pygit2.IndexEntry(path, item.id, item.filemode))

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
        by_user: bool = False,
        allow_empty: bool = False,
    ) -> str | None:
        """Commit everything that changed in the vault; None when nothing did.

        *allow_empty* records a decision that changed no file, such as a tidy-up
        that judged every candidate and filed none of them.
        """
        author = (
            USER_AUTHOR if by_user else OUTSIDE_AUTHOR if outside else SUZENT_AUTHOR
        )
        async with self._lock:
            try:
                return await asyncio.to_thread(
                    self._commit, message, author, trailers or {}, allow_empty
                )
            except Exception as e:
                logger.warning(f"Vault history: could not commit: {e}")
                return None

    async def record_outside_changes(self) -> str | None:
        """Commit what changed since Suzent last wrote, as made outside Suzent."""
        return await self.commit("Changed outside Suzent", outside=True)

    def _resolve(self, rev: str) -> pygit2.Commit:
        try:
            obj = self._repo.revparse_single(rev.strip() or "HEAD")
            return obj.peel(pygit2.Commit)
        except (KeyError, ValueError, pygit2.GitError) as e:
            raise HistoryError(f"No commit {rev!r} in the vault history") from e

    def rel_path(self, path: str) -> str:
        """A vault-relative POSIX path, refusing anything outside the vault."""
        raw = Path(path.strip().replace("\\", "/"))
        full = (raw if raw.is_absolute() else self.vault / raw).resolve()
        try:
            rel = full.relative_to(self.vault).as_posix()
        except ValueError as e:
            raise HistoryError(f"{path} is not in the vault") from e
        if rel in ("", ".") or rel.split("/")[0] == ".state":
            raise HistoryError(f"{path} is not kept in the vault history")
        return rel

    @staticmethod
    def _as_commit(commit: pygit2.Commit) -> Commit:
        when = datetime.fromtimestamp(
            commit.author.time,
            timezone(timedelta(minutes=commit.author.offset)),
        )
        subject, _, body = commit.message.partition("\n")
        device = next(
            (
                line[len("Device: ") :].strip()
                for line in body.splitlines()
                if line.startswith("Device: ")
            ),
            "",
        )
        return Commit(
            sha=str(commit.id)[:7],
            subject=subject,
            author=commit.author.name,
            date=when.isoformat(),
            body=body.strip(),
            device=device,
        )

    @staticmethod
    def _touches(commit: pygit2.Commit, path: str) -> bool:
        def entry(tree: pygit2.Tree) -> str | None:
            try:
                return str(tree[path].id)
            except KeyError:
                return None

        mine = entry(commit.tree)
        if not commit.parents:
            return mine is not None
        return any(entry(parent.tree) != mine for parent in commit.parents)

    def _log(self, limit: int, path: str | None = None) -> list[Commit]:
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
            if path and not self._touches(commit, path):
                continue
            commits.append(self._as_commit(commit))
        return commits

    async def log(self, limit: int = 50, path: str | None = None) -> list[Commit]:
        """Newest first; with *path* (vault-relative), only commits that changed it."""
        async with self._lock:
            return await asyncio.to_thread(self._log, limit, path)

    def _page_history(self, path: str, limit: int) -> list[PageChange]:
        self._open()
        repo = self._repo
        if repo.head_is_unborn:
            return []
        changes = []
        for commit in repo.walk(
            repo.head.target,
            pygit2.enums.SortMode.TOPOLOGICAL | pygit2.enums.SortMode.TIME,
        ):
            if len(changes) >= limit:
                break
            if not self._touches(commit, path):
                continue
            if commit.parents:
                diff = repo.diff(commit.parents[0], commit)
            else:
                diff = commit.tree.diff_to_tree(swap=True)
            added = deleted = 0
            for patch in diff:
                if path in (patch.delta.new_file.path, patch.delta.old_file.path):
                    _, plus, minus = patch.line_stats
                    added += plus
                    deleted += minus
            changes.append(PageChange(self._as_commit(commit), added, deleted))
        return changes

    async def page_history(self, path: str, limit: int = 30) -> list[PageChange]:
        """The commits that changed one file, newest first, with lines added and removed."""
        async with self._lock:
            return await asyncio.to_thread(self._page_history, path, limit)

    @staticmethod
    def _patch_text(diff: pygit2.Diff, path: str | None) -> str:
        diff.find_similar()
        parts = [
            patch.text or ""
            for patch in diff
            if path is None
            or path in (patch.delta.new_file.path, patch.delta.old_file.path)
        ]
        text = "".join(parts)
        if len(text) > _PATCH_MAX:
            text = (
                text[:_PATCH_MAX]
                + "\n… diff cut here; ask for one path to see the rest\n"
            )
        return text

    def _show(self, rev: str, path: str | None) -> tuple[Commit, str]:
        self._open()
        commit = self._resolve(rev)
        if commit.parents:
            diff = self._repo.diff(commit.parents[0], commit)
        else:
            diff = commit.tree.diff_to_tree(swap=True)
        return self._as_commit(commit), self._patch_text(diff, path)

    async def show(self, rev: str, path: str | None = None) -> tuple[Commit, str]:
        """One commit and what it changed, as a unified diff."""
        async with self._lock:
            return await asyncio.to_thread(self._show, rev, path)

    def _diff(self, since: str, path: str | None) -> str:
        self._open()
        repo = self._repo
        if repo.head_is_unborn:
            return ""
        commit = self._resolve(since or "HEAD")
        flags = pygit2.enums.DiffOption.INCLUDE_UNTRACKED
        flags |= pygit2.enums.DiffOption.RECURSE_UNTRACKED_DIRS
        flags |= pygit2.enums.DiffOption.SHOW_UNTRACKED_CONTENT
        diff = commit.tree.diff_to_workdir(flags=flags)
        return self._patch_text(diff, path)

    async def diff(self, since: str = "HEAD", path: str | None = None) -> str:
        """What changed in the vault since a commit, including uncommitted changes."""
        async with self._lock:
            return await asyncio.to_thread(self._diff, since, path)

    def _markdown_changes(
        self, since: str | None, marker: str
    ) -> tuple[str | None, list[tuple[Commit, bool, list[tuple[str, str, str]]]]]:
        self._open()
        repo = self._repo
        if repo.head_is_unborn:
            return None, []
        order = pygit2.enums.SortMode.TOPOLOGICAL | pygit2.enums.SortMode.TIME
        walker = repo.walk(repo.head.target, order | pygit2.enums.SortMode.REVERSE)
        if since and since in repo:
            walker.hide(pygit2.Oid(hex=since))

        def text(side: pygit2.DiffFile) -> str:
            blob = repo.get(side.id)
            return (
                blob.data.decode("utf-8", errors="replace")
                if isinstance(blob, pygit2.Blob)
                else ""
            )

        changes = []
        for commit in walker:
            if commit.parents:
                diff = repo.diff(commit.parents[0], commit)
            else:
                diff = commit.tree.diff_to_tree(swap=True)
            pages = []
            for delta in diff.deltas:
                path = delta.new_file.path
                if not path.endswith(".md"):
                    continue
                before, after = text(delta.old_file), text(delta.new_file)
                if marker in before or marker in after:
                    pages.append((path, before, after))
            if pages:
                changes.append((self._as_commit(commit), not commit.parents, pages))
        return str(repo.head.target), changes

    async def markdown_changes(
        self, since: str | None, marker: str
    ) -> tuple[str | None, list[tuple[Commit, bool, list[tuple[str, str, str]]]]]:
        """The newest commit, and what each commit after *since* did, oldest first.

        Each entry is the commit, whether it is the first of the history, and the
        `(path, before, after)` of every page it changed that contains *marker*.
        """
        async with self._lock:
            return await asyncio.to_thread(self._markdown_changes, since, marker)

    def _blob_at(self, rev: str, path: str) -> bytes | None:
        self._open()
        commit = self._resolve(rev)
        try:
            blob = self._repo[commit.tree[path].id]
        except KeyError:
            return None
        if not isinstance(blob, pygit2.Blob):
            raise HistoryError(f"{path} is a folder")
        return blob.data

    def _file_at(self, rev: str, path: str) -> str | None:
        data = self._blob_at(rev, path)
        return None if data is None else data.decode("utf-8", errors="replace")

    async def file_at(self, rev: str, path: str) -> str | None:
        """A file as it was at a commit; None when it did not exist then."""
        async with self._lock:
            return await asyncio.to_thread(self._file_at, rev, path)

    def _restore(self, rev: str, path: str) -> str:
        data = self._blob_at(rev, path)
        target = self.vault / path
        if data is None:
            if target.exists():
                target.unlink()
                return "removed"
            return "absent"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return "restored"

    async def restore(self, rev: str, path: str) -> str:
        """Put a file back as it was at a commit (removed if it did not exist).

        Only the vault file changes; the restore is committed like any other edit.
        """
        async with self._lock:
            return await asyncio.to_thread(self._restore, rev, path)

    def _head(self) -> str | None:
        self._open()
        repo = self._repo
        return None if repo.head_is_unborn else str(repo.head.target)

    def _own_commits_since(self, before: str | None) -> int:
        self._open()
        repo = self._repo
        if repo.head_is_unborn:
            return 0
        stop = pygit2.Oid(hex=before) if before else None
        count = 0
        for commit in repo.walk(repo.head.target, pygit2.enums.SortMode.TOPOLOGICAL):
            if commit.id == stop:
                break
            if commit.author.name in (OUTSIDE_AUTHOR[0], USER_AUTHOR[0]):
                continue
            if any(line.startswith("Chat: ") for line in commit.message.splitlines()):
                continue
            count += 1
        return count

    async def own_commits_since(self, before: str | None) -> int:
        """How many commits since *before* are a tidy-up's own: not a chat's or the user's."""
        async with self._lock:
            try:
                return await asyncio.to_thread(self._own_commits_since, before)
            except Exception as e:
                logger.warning(f"Vault history: could not read commits: {e}")
                return 0

    def _set_aside(self, label: str, paths: set[str]) -> str | None:
        self._open()
        repo = self._repo
        if repo.head_is_unborn or not paths:
            return None
        head = repo[repo.head.target]
        changed = {
            path
            for path, flags in repo.status().items()
            if path in paths and not flags & pygit2.enums.FileStatus.IGNORED
        }
        if not changed:
            return None
        index = repo.index
        index.read()
        index.add_all()
        signature = pygit2.Signature(*SUZENT_AUTHOR)
        oid = repo.create_commit(
            None, signature, signature, label + "\n", index.write_tree(), [head.id]
        )
        index.read_tree(head.tree)
        index.write()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        ref = f"refs/suzent/set-aside/{stamp}"
        repo.create_reference(ref, oid, force=True)
        for path in changed:
            target = self.vault / path
            try:
                blob = repo[head.tree[path].id]
            except KeyError:
                target.unlink(missing_ok=True)
                continue
            target.write_bytes(blob.data)
        return ref

    async def set_aside(self, label: str, paths: set[str]) -> str | None:
        """Put *paths* back as they were at the last commit, keeping their edits on a ref.

        Undoes a stopped run's half-finished edits to the files it wrote, and
        only those: an edit made in Obsidian meanwhile stays. Everything changed
        is kept under ``refs/suzent/set-aside/``. None when nothing was undone.
        """
        async with self._lock:
            try:
                return await asyncio.to_thread(self._set_aside, label, paths)
            except Exception as e:
                logger.warning(f"Vault history: could not set changes aside: {e}")
                return None

    async def head(self) -> str | None:
        """The newest commit's full id, or None before the first."""
        async with self._lock:
            try:
                return await asyncio.to_thread(self._head)
            except Exception as e:
                logger.warning(f"Vault history: could not read the head: {e}")
                return None

    def shell_env(self) -> dict[str, str]:
        """Environment that points the ``git`` command at this history."""
        self._open()
        name, email = SUZENT_AUTHOR
        return {
            "GIT_DIR": str(self.git_dir),
            "GIT_WORK_TREE": str(self.vault),
            "GIT_AUTHOR_NAME": name,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": email,
        }

    def _keep_history(self, before: str) -> str | None:
        self._open()
        repo = self._repo
        before_id = pygit2.Oid(hex=before)
        if repo.head_is_unborn:
            repo.create_reference("refs/heads/main", before_id, force=True)
            repo.set_head("refs/heads/main")
            return str(before_id)[:7]
        head = repo.head.target
        if head == before_id or repo.descendant_of(head, before_id):
            return None
        index = repo.index
        index.read()
        index.add_all()
        index.write()
        signature = pygit2.Signature(*SUZENT_AUTHOR)
        message = "Keep the history a tidy-up rewrote\n"
        if self.device:
            message += f"\nDevice: {self.device}\n"
        oid = repo.create_commit(
            "HEAD",
            signature,
            signature,
            message,
            index.write_tree(),
            [head, before_id],
        )
        return str(oid)[:7]

    async def keep_history(self, before: str | None) -> str | None:
        """Join back commits a run dropped (reset, rebase, amend); None if none were.

        The history stays append-only even when the agent had a shell: the
        commits it rewrote become a parent of a merge, and the vault is left as
        the run left it.
        """
        if not before:
            return None
        async with self._lock:
            try:
                kept = await asyncio.to_thread(self._keep_history, before)
            except Exception as e:
                logger.warning(f"Vault history: could not check for rewrites: {e}")
                return None
        if kept:
            logger.warning(f"Vault history: a run rewrote history; kept as {kept}")
        return kept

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

    from suzent.memory.vault_remote import has_remote

    git_dir = history_git_dir()
    _history = VaultHistory(Path(vault), git_dir, device=device_name())
    _history.share_state = has_remote(git_dir)
    return _history


def get_history() -> VaultHistory | None:
    return _history


def tidy_up_message(result: dict) -> tuple[str, dict[str, str]]:
    """The commit for a tidy-up: its summary, and the watermark it reached."""
    phase = "Lint" if result.get("phase") == "lint" else "Tidy-up"
    summary = str(result.get("summary") or "").strip()
    finished = result.get("advanced", result.get("ok", True)) and not result.get(
        "error"
    )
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
