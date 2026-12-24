"""Share the vault history with the user's other computers through a Git remote.

Each computer keeps committing to its own ``notebook.git`` (see
``vault_history``); this adds a remote, ``origin``, and keeps it in step:
commit what is pending, fetch, merge, push. History is only ever added to:
merges, never a rebase or a force push.

The program does the mechanical part: fetching, pushing, retrying, merges git
can finish by itself, and ``.state`` files whose merge needs no judgement. When
two computers changed the same lines of a page, a short agent run settles it
with both sides' history in view (``DreamRunner.resolve_merge``). If that run
cannot happen or does not finish the merge, each conflicted page keeps this
computer's version and the other computer's is saved beside it as a conflict
copy, which the next tidy-up merges the way it merges a cloud drive's copies.
Sync never stops on a conflict.

The remote is a GitHub repository (the sign-in the old GitHub sync uses, sent
as a header, never written to a config file) or any Git address the computer
can reach with its own credentials, such as SSH.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from suzent.logger import get_logger
from suzent.memory.sync_conflicts import APPEND_ONLY, device_name
from suzent.memory.vault_history import VaultHistory

logger = get_logger(__name__)

REMOTE = "origin"
BRANCH = "main"
REMOTE_REF = f"{REMOTE}/{BRANCH}"
GIT_TIMEOUT_S = 300
PUSH_ATTEMPTS = 3
# Wait this long after the last commit, so a burst of commits goes up as one push.
SETTLE_S = 30
# How often to look for other computers' changes when nothing happens here.
FETCH_EVERY_S = 600
LOOP_TICK_S = 15
MERGE_MESSAGE = "Merge changes from other computers"
LINT_STATE = ".state/lint.json"

# Formats of keys that should never leave this computer inside a page. Each is
# specific enough that a match is almost surely a real key.
_SECRET_PATTERNS = [
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI API key", re.compile(r"sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}")),
    ("GitHub token", re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}")),
    ("GitHub token", re.compile(r"github_pat_[A-Za-z0-9_]{40,}")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}")),
    ("Private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

MergeAgent = Callable[[list[str]], Awaitable[bool]]


class RemoteError(RuntimeError):
    """Sync cannot go on; *code* says why, for the settings page."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SecretHit:
    path: str
    kind: str
    commit: str
    fingerprint: str


@dataclass
class SyncReport:
    """*outcome*: synced, blocked (keys found), error or not_connected.

    *merged_by* says who combined the two sides when they had both changed:
    git, the agent, or conflict copies (the agent could not).
    """

    outcome: str
    received: bool = False
    sent: bool = False
    merged_by: str | None = None
    conflict_copies: list[str] = field(default_factory=list)
    secrets: list[SecretHit] = field(default_factory=list)
    error: str | None = None
    code: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def is_github_url(url: str) -> bool:
    return url.lower().startswith("https://github.com/")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class VaultRemote:
    """Keeps one computer's vault history in step with a shared Git remote."""

    def __init__(self, history: VaultHistory, state_file: Path) -> None:
        self.history = history
        self.state_file = state_file
        self._sync_lock = asyncio.Lock()
        self.last_report: SyncReport | None = None

    # ----- running git -----

    def _env(self) -> dict[str, str]:
        from suzent.memory.git_command import git_env

        if git_env() is None:
            raise RemoteError("no_git", "Git is not available on this computer")
        env = {**self.history.shell_env(), "GIT_MERGE_AUTOEDIT": "no"}
        url = self.url
        if url and is_github_url(url):
            from suzent.sync.github_api import resolve_github_token

            token = resolve_github_token()
            if token:
                env.update(_github_header_env(token))
        return env

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        from suzent.memory.git_command import run_git

        done = run_git(*args, extra_env=self._env(), timeout=GIT_TIMEOUT_S)
        if check and done.returncode != 0:
            raise RemoteError("git_failed", f"git {args[0]} failed: {_detail(done)}")
        return done

    def _blob(self, spec: str) -> bytes | None:
        """A file's bytes from git (`:2:page.md`, `HEAD:page.md`), or None."""
        from suzent.memory.git_command import git_binary, git_env

        done = subprocess.run(
            [git_binary(), "show", spec],
            env={**os.environ, **(git_env() or {}), **self._env()},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=GIT_TIMEOUT_S,
        )
        return done.stdout if done.returncode == 0 else None

    def _ref(self, ref: str) -> str | None:
        done = self._git("rev-parse", "--verify", "--quiet", ref, check=False)
        if done.returncode != 0:
            return None
        return done.stdout.strip() or None

    # ----- configuration -----

    @property
    def url(self) -> str | None:
        self.history._open()
        repo = self.history._repo
        try:
            return repo.remotes[REMOTE].url
        except (KeyError, ValueError):
            return None

    def _set_url(self, url: str | None) -> None:
        self.history._open()
        remotes = self.history._repo.remotes
        if REMOTE in [r.name for r in remotes]:
            remotes.delete(REMOTE)
        if url:
            remotes.create(REMOTE, url)

    def _read_state(self) -> dict:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_state(self, **changes) -> None:
        data = {**self._read_state(), **changes}
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.state_file)

    def _check_vault(self) -> None:
        from suzent.memory.notebook_location import detect_provider

        vault = self.history.vault
        if (vault / ".git").exists():
            raise RemoteError(
                "vault_has_git",
                "This vault folder already has its own Git repository "
                "(for example from the Obsidian Git plugin)",
            )
        provider = detect_provider(vault)
        if provider:
            raise RemoteError(
                "cloud_folder",
                f"The vault is in a folder {provider} syncs; move it to a local "
                "folder first",
            )

    async def connect(
        self, url: str, merge_agent: MergeAgent | None = None
    ) -> SyncReport:
        """Use *url* as the shared remote and sync for the first time.

        The first computer pushes its history as it is. A later one merges the
        remote's history with its own; pages both have with different text
        become conflict copies, and both histories are kept.
        """
        url = url.strip()
        if not url:
            raise RemoteError("bad_url", "A Git address is needed")
        await asyncio.to_thread(self._check_vault)
        async with self._sync_lock:
            await asyncio.to_thread(self._set_url, url)
            self.history.set_shared(True)
            await asyncio.to_thread(
                self._write_state, connected_at=_now(), last_error=None
            )
        report = await self.sync(reason="connect", merge_agent=run_merge_agent)
        if report.outcome == "error":
            async with self._sync_lock:
                await asyncio.to_thread(self._set_url, None)
                self.history.set_shared(False)
        return report

    async def disconnect(self) -> None:
        async with self._sync_lock:
            await asyncio.to_thread(self._set_url, None)
            self.history.set_shared(False)
            await asyncio.to_thread(
                self._write_state, connected_at=None, last_error=None
            )
        await self.history.commit("Stop sharing this computer's notes")

    # ----- sync -----

    def busy(self) -> bool:
        return self._sync_lock.locked()

    async def sync(
        self,
        *,
        reason: str = "manual",
        merge_agent: MergeAgent | None = None,
        push_secrets: bool = False,
    ) -> SyncReport:
        """Commit what is pending, fetch, merge, push. Never raises."""
        if not self.url:
            return SyncReport("not_connected")
        async with self._sync_lock:
            try:
                report = await self._sync(merge_agent, push_secrets)
            except RemoteError as e:
                report = SyncReport("error", error=str(e), code=e.code)
            except Exception as e:
                logger.warning(f"Vault sync failed: {e}")
                report = SyncReport("error", error=str(e), code="unexpected")
        self.last_report = report
        state: dict = {"last_attempt_at": _now(), "last_reason": reason}
        if report.outcome == "error":
            state["last_error"] = report.error
            logger.warning(f"Vault sync ({reason}): {report.error}")
        else:
            state["last_error"] = None
            if report.outcome != "blocked":
                state["last_sync_at"] = _now()
        await asyncio.to_thread(self._write_state, **state)
        if report.received or report.sent:
            logger.info(
                f"Vault sync ({reason}): received={report.received} "
                f"sent={report.sent} merged_by={report.merged_by}"
            )
        return report

    async def _sync(
        self, merge_agent: MergeAgent | None, push_secrets: bool
    ) -> SyncReport:
        history = self.history
        await history.record_outside_changes()
        await history.commit("Save this computer's notes")
        async with history.exclusive():
            await asyncio.to_thread(self._git, "fetch", "--quiet", REMOTE)
            remote_head = await asyncio.to_thread(self._ref, REMOTE_REF)
            conflicts: list[str] = []
            report = SyncReport("synced")
            if remote_head and not await asyncio.to_thread(
                self._contains, "HEAD", remote_head
            ):
                report.received = True
                diverged = await asyncio.to_thread(self._ahead_behind)
                if diverged[0]:
                    report.merged_by = "git"
                conflicts = await asyncio.to_thread(self._start_merge)
        if conflicts:
            await self._finish_merge(conflicts, merge_agent, report)
        async with history.exclusive():
            return await asyncio.to_thread(self._push, report, push_secrets)

    def _contains(self, ancestor_of: str, commit: str) -> bool:
        """Whether *commit* is already in *ancestor_of*'s history."""
        if self._ref(ancestor_of) is None:
            return False
        done = self._git(
            "merge-base", "--is-ancestor", commit, ancestor_of, check=False
        )
        return done.returncode == 0

    def _merge_message(self) -> list[str]:
        return ["-m", MERGE_MESSAGE, "-m", f"Device: {device_name()}"]

    def _start_merge(self) -> list[str]:
        """Merge the remote in; the paths still conflicted, after settling `.state`."""
        done = self._git(
            "merge",
            "--no-edit",
            "--allow-unrelated-histories",
            *self._merge_message(),
            REMOTE_REF,
            check=False,
        )
        if done.returncode == 0:
            return []
        conflicted = self._unmerged()
        if not conflicted:
            self._git("merge", "--abort", check=False)
            raise RemoteError("merge_failed", _detail(done) or "merge failed")
        pages = []
        for path in conflicted:
            if path.startswith(".state/"):
                self._settle_state(path)
            else:
                pages.append(path)
        if not pages:
            self._git("commit", "--no-edit", "--quiet")
        return pages

    def _unmerged(self) -> list[str]:
        done = self._git("diff", "--name-only", "--diff-filter=U", "-z", check=False)
        return sorted(p for p in done.stdout.split("\0") if p)

    def _write(self, path: str, data: bytes | None) -> None:
        target = self.history.vault / path
        if data is None:
            target.unlink(missing_ok=True)
            self._git("rm", "--quiet", "--cached", "--ignore-unmatch", "--", path)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self._git("add", "--", path)

    def _settle_state(self, path: str) -> None:
        """`.state` merges need no judgement: logs union, lint keeps the later run."""
        ours, theirs = self._blob(f":2:{path}"), self._blob(f":3:{path}")
        if ours is None or theirs is None:
            self._write(path, ours if ours is not None else theirs)
        elif path in APPEND_ONLY or path.endswith((".jsonl", ".md", ".txt")):
            self._write(path, _union_lines(ours, theirs))
        elif path == LINT_STATE:
            self._write(path, max(ours, theirs, key=_lint_date))
        else:
            self._write(path, ours)

    async def _finish_merge(
        self,
        conflicts: list[str],
        merge_agent: MergeAgent | None,
        report: SyncReport,
    ) -> None:
        """Let the agent settle the conflicted pages; conflict copies for the rest."""
        if merge_agent is not None:
            try:
                await merge_agent(conflicts)
            except Exception as e:
                logger.warning(f"Vault sync: the merge run failed: {e}")
        async with self.history.exclusive():
            report.merged_by, copies = await asyncio.to_thread(
                self._after_agent, conflicts
            )
            report.conflict_copies += copies

    def _after_agent(self, conflicts: list[str]) -> tuple[str, list[str]]:
        """Check the agent's merge; keep both versions of what it left unsettled."""
        remote_head = self._ref(REMOTE_REF) or ""
        if self._merging() or self._unmerged():
            return "copies", self._keep_both(conflicts)
        if not self._contains("HEAD", remote_head):
            # The merge was abandoned rather than finished: merge again, no agent.
            return "copies", self._keep_both(self._start_merge())
        if any(_has_markers(self.history.vault / p) for p in conflicts):
            return "copies", self._keep_both(conflicts)
        return "agent", []

    def _merging(self) -> bool:
        return (self.history.git_dir / "MERGE_HEAD").exists()

    def _keep_both(self, conflicts: list[str]) -> list[str]:
        """This computer's version stays; the other computer's becomes a copy."""
        copies: list[str] = []
        other = self._other_device()
        if self._merging():
            for path in self._unmerged():
                copies += self._split(
                    path, self._blob(f":2:{path}"), self._blob(f":3:{path}"), other
                )
            for path in conflicts:
                if _has_markers(self.history.vault / path):
                    copies += self._split(
                        path,
                        self._blob(f"HEAD:{path}"),
                        self._blob(f"MERGE_HEAD:{path}"),
                        other,
                    )
            self._git("commit", "--no-edit", "--quiet")
            return copies
        # The agent committed a page with conflict markers still in it.
        for path in conflicts:
            if _has_markers(self.history.vault / path):
                copies += self._split(
                    path,
                    self._blob(f"HEAD^1:{path}"),
                    self._blob(f"HEAD^2:{path}"),
                    other,
                )
        if copies:
            self._git(
                "commit",
                "--quiet",
                "-m",
                "Keep both versions of conflicting pages",
                "-m",
                f"Device: {device_name()}",
            )
        return copies

    def _split(
        self, path: str, ours: bytes | None, theirs: bytes | None, other: str
    ) -> list[str]:
        if ours is None or theirs is None or ours == theirs:
            # Deleted on one side and changed on the other: keep what exists.
            self._write(path, ours if ours is not None else theirs)
            return []
        self._write(path, ours)
        copy = _copy_path(self.history.vault / path, other)
        rel = copy.relative_to(self.history.vault).as_posix()
        self._write(rel, theirs)
        return [rel]

    def _other_device(self) -> str:
        rev = "MERGE_HEAD" if self._merging() else "HEAD^2"
        done = self._git("log", "-1", "--format=%B", rev, check=False)
        for line in reversed(done.stdout.splitlines()):
            if line.startswith("Device: "):
                return line[len("Device: ") :].strip() or "another computer"
        return "another computer"

    def _push(self, report: SyncReport, push_secrets: bool) -> SyncReport:
        for attempt in range(PUSH_ATTEMPTS):
            remote_head = self._ref(REMOTE_REF)
            head = self._ref("HEAD")
            if head is None or head == remote_head:
                return report
            if remote_head and self._contains(remote_head, head):
                return report
            hits = self._secrets(remote_head)
            if hits and not push_secrets:
                hits = [h for h in hits if h.fingerprint not in self._allowed()]
            if hits and not push_secrets:
                report.outcome = "blocked"
                report.secrets = hits
                return report
            if push_secrets and hits:
                self._allow([h.fingerprint for h in hits])
            done = self._git(
                "push", "--quiet", REMOTE, f"HEAD:refs/heads/{BRANCH}", check=False
            )
            if done.returncode == 0:
                report.sent = True
                return report
            if attempt == PUSH_ATTEMPTS - 1:
                raise RemoteError("push_failed", _detail(done))
            # Another computer pushed first: take its changes in and try again.
            self._git("fetch", "--quiet", REMOTE)
            if self._unmerged() or self._merging():
                raise RemoteError("merge_failed", "A merge is still unfinished")
            report.received = True
            report.merged_by = report.merged_by or "git"
            conflicts = self._start_merge()
            if conflicts:
                report.conflict_copies += self._keep_both(conflicts)
                report.merged_by = "copies"
        return report

    # ----- keys that should not leave this computer -----

    def _secrets(self, remote_head: str | None) -> list[SecretHit]:
        """Keys in the lines the commits to push add, merge resolutions included.

        A merge is read as a combined diff, so only lines that are in neither
        parent count: what the merge itself wrote, not what it brought in.
        """
        span = f"{remote_head}..HEAD" if remote_head else "HEAD"
        done = self._git(
            "log",
            "-p",
            "--no-color",
            "--format=commit %H %P",
            "--diff-filter=AM",
            "--diff-merges=dense-combined",
            "-U0",
            span,
            check=False,
        )
        hits: dict[str, SecretHit] = {}
        commit = path = ""
        added = "+"
        for line in done.stdout.splitlines():
            if line.startswith("commit "):
                ids = line.split()
                commit = ids[1][:7]
                # A combined diff has one marker column per parent.
                added = "+" * max(1, len(ids) - 2)
            elif line.startswith("+++ b/"):
                path = line[6:]
            elif line.startswith(added) and not line.startswith("+++"):
                for kind, pattern in _SECRET_PATTERNS:
                    for found in pattern.findall(line):
                        mark = hashlib.sha256(found.encode()).hexdigest()[:16]
                        hits.setdefault(mark, SecretHit(path, kind, commit, mark))
        return list(hits.values())

    def _allowed(self) -> set[str]:
        return set(self._read_state().get("allowed_secrets") or [])

    def _allow(self, fingerprints: list[str]) -> None:
        self._write_state(allowed_secrets=sorted(self._allowed() | set(fingerprints)))

    # ----- status -----

    def status(self) -> dict:
        state = self._read_state()
        url = self.url
        ahead = behind = 0
        if url:
            try:
                ahead, behind = self._ahead_behind()
            except Exception as e:
                logger.debug(f"Vault sync: could not count commits: {e}")
        report = self.last_report
        return {
            "connected": bool(url),
            "url": _display_url(url) if url else None,
            "github": bool(url and is_github_url(url)),
            "lastSyncAt": state.get("last_sync_at"),
            "lastError": state.get("last_error"),
            "ahead": ahead,
            "behind": behind,
            "syncing": self.busy(),
            "blocked": [asdict(h) for h in report.secrets]
            if report and report.outcome == "blocked"
            else [],
            "lastMerge": report.merged_by if report else None,
            "conflictCopies": report.conflict_copies if report else [],
            "tooLarge": list(self.history.too_large),
        }

    def _ahead_behind(self) -> tuple[int, int]:
        repo = self.history._repo
        if repo is None or repo.head_is_unborn:
            return 0, 0
        try:
            remote = repo.references[f"refs/remotes/{REMOTE_REF}"].target
        except KeyError:
            return len(list(repo.walk(repo.head.target))), 0
        return repo.ahead_behind(repo.head.target, remote)

    def due(self, now: float) -> str | None:
        """Why a sync should run now, or None: commits to send, or time to look."""
        state = self._read_state()
        last = state.get("last_attempt_at")
        since = now - _timestamp(last) if last else None
        if since is None or since >= FETCH_EVERY_S:
            return "idle"
        repo = self.history._repo
        if repo is None or repo.head_is_unborn:
            return None
        ahead, _ = self._ahead_behind()
        if not ahead:
            return None
        newest = repo[repo.head.target].commit_time
        if now - newest >= SETTLE_S and (
            state.get("last_error") is None or since >= 120
        ):
            return "commit"
        return None


def _github_header_env(token: str) -> dict[str, str]:
    from suzent.sync.git_transport import github_auth_env

    full = github_auth_env(token)
    return {
        k: v
        for k, v in full.items()
        if k.startswith("GIT_CONFIG_") or k in ("GIT_ASKPASS", "SSH_ASKPASS")
    }


def _detail(done: subprocess.CompletedProcess) -> str:
    from suzent.sync.git_transport import redact_git_credentials

    return redact_git_credentials((done.stderr or done.stdout or "").strip())


def _display_url(url: str) -> str:
    return re.sub(r"(https?://)[^/@\s]+@", r"\1", url)


def _timestamp(stamp: str) -> float:
    try:
        return datetime.fromisoformat(stamp).timestamp()
    except ValueError:
        return 0.0


def _union_lines(ours: bytes, theirs: bytes) -> bytes:
    lines = ours.decode("utf-8", "replace").splitlines()
    have = set(lines)
    extra = [
        line
        for line in theirs.decode("utf-8", "replace").splitlines()
        if line.strip() and line not in have
    ]
    text = "\n".join(lines + extra)
    return (text + "\n").encode("utf-8") if text else b""


def _lint_date(data: bytes) -> str:
    try:
        return str(json.loads(data).get("last") or "")
    except (ValueError, AttributeError):
        return ""


_MARKER = re.compile(rb"^<{7} .*?^={7}$.*?^>{7} ", re.MULTILINE | re.DOTALL)


def _has_markers(path: Path) -> bool:
    try:
        return bool(_MARKER.search(path.read_bytes()))
    except OSError:
        return False


def _copy_path(original: Path, device: str) -> Path:
    """`茶 (LAPTOP conflicted copy 2026-12-03).md`, a name every reader recognises."""
    tag = re.sub(r"[()/\\]", "", device) or "another computer"
    stamp = datetime.now().strftime("%Y-%m-%d")
    for n in range(1, 100):
        suffix = "" if n == 1 else f" {n}"
        candidate = original.with_name(
            f"{original.stem} ({tag} conflicted copy {stamp}{suffix}){original.suffix}"
        )
        if not candidate.exists():
            return candidate
    raise RemoteError("too_many_copies", f"Too many conflict copies of {original}")


# ----- the running instance -----

_remote: VaultRemote | None = None
_loop_task: asyncio.Task | None = None


def state_file() -> Path:
    from suzent.config import DATA_DIR

    return DATA_DIR / "runtime" / "vault-sync.json"


def has_remote(git_dir: Path) -> bool:
    """Whether this computer's history has a shared remote (read without opening it)."""
    from suzent.libgit2 import pygit2

    if not (git_dir / "HEAD").is_file():
        return False
    try:
        return REMOTE in [r.name for r in pygit2.Repository(str(git_dir)).remotes]
    except Exception:
        return False


def get_remote() -> VaultRemote | None:
    return _remote


def open_remote(history: VaultHistory) -> VaultRemote:
    global _remote
    _remote = VaultRemote(history, state_file())
    return _remote


async def run_merge_agent(paths: list[str]) -> bool:
    from suzent.core.dream_runner import get_active_dream_runner

    runner = get_active_dream_runner()
    if runner is None:
        return False
    return await runner.resolve_merge(paths)


def _tidy_up_running() -> bool:
    from suzent.core.dream_runner import get_active_dream_runner

    runner = get_active_dream_runner()
    return bool(runner and runner.is_busy())


async def _loop(remote: VaultRemote) -> None:
    while True:
        try:
            await asyncio.sleep(LOOP_TICK_S)
            if not remote.url or remote.busy() or _tidy_up_running():
                continue
            reason = await asyncio.to_thread(remote.due, time.time())
            if reason:
                await remote.sync(reason=reason, merge_agent=run_merge_agent)
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.warning(f"Vault sync loop: {e}")


def start_loop() -> None:
    """Keep the vault in step in the background while memory runs."""
    global _loop_task
    if _remote is None or (_loop_task and not _loop_task.done()):
        return
    _loop_task = asyncio.create_task(_loop(_remote), name="vault_sync")


async def stop_loop() -> None:
    global _loop_task
    if _loop_task is None:
        return
    _loop_task.cancel()
    try:
        await _loop_task
    except asyncio.CancelledError:
        pass
    _loop_task = None


async def sync_now(push_secrets: bool = False) -> SyncReport:
    if _remote is None:
        return SyncReport("not_connected")
    return await _remote.sync(
        reason="manual", merge_agent=run_merge_agent, push_secrets=push_secrets
    )
