"""Non-blocking GitHub PR status lookup with TTL cache and live event-bus push."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from suzent.logger import get_logger

logger = get_logger(__name__)

_DEFAULT_SKIP_BRANCHES = frozenset({"main", "master", "HEAD", ""})
_OPEN_TTL_SECONDS = 30.0
_NONE_TTL_SECONDS = 30.0
_TERMINAL_TTL_SECONDS = 300.0
_GH_TIMEOUT_SECONDS = 6.0
_HTTP_TIMEOUT_SECONDS = 5.0

_GITHUB_REMOTE_RE = re.compile(
    r"^(?:https?://github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([^/]+)/([^/]+?)(?:\.git)?/?$"
)


@dataclass(frozen=True)
class CachedPRStatus:
    pr: dict[str, Any] | None
    head_sha: str
    fetched_at: float
    ttl: float

    def is_fresh(self, head_sha: str, now: float | None = None) -> bool:
        if head_sha and self.head_sha and head_sha != self.head_sha:
            return False
        current = time.monotonic() if now is None else now
        return (current - self.fetched_at) < self.ttl


_cache_lock = threading.Lock()
_pr_cache: dict[tuple[str, str], CachedPRStatus] = {}
_in_flight: set[tuple[str, str]] = set()
_pending_notify: dict[tuple[str, str], set[str]] = {}
_gh_path_checked = False
_gh_path_cached: str | None = None


def clear_pr_status_cache() -> None:
    """Clear in-memory PR cache (primarily for tests)."""
    global _gh_path_checked, _gh_path_cached
    with _cache_lock:
        _pr_cache.clear()
        _in_flight.clear()
        _pending_notify.clear()
    _gh_path_checked = False
    _gh_path_cached = None


def _get_gh_executable() -> str | None:
    global _gh_path_checked, _gh_path_cached
    if not _gh_path_checked:
        _gh_path_cached = shutil.which("gh")
        _gh_path_checked = True
    return _gh_path_cached


def _canonical_repo_key(repo_root: Path) -> str:
    """Normalize a repo or worktree root to its shared git repo identity."""
    try:
        resolved = repo_root.resolve()
    except OSError:
        resolved = repo_root
    return str(resolved).replace("\\", "/").lower()


def _should_skip_branch(branch: str, detached: bool = False) -> bool:
    if detached or not branch:
        return True
    if branch in _DEFAULT_SKIP_BRANCHES or branch.startswith("detached@"):
        return True
    return False


def _run_subprocess(
    cmd: list[str], *, cwd: Path, timeout: float
) -> subprocess.CompletedProcess[str] | None:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=creationflags,
        )
    except Exception as exc:
        logger.debug(f"PR probe command failed ({cmd[0]}): {exc}")
        return None


def _parse_github_owner_repo(remote_url: str | None) -> tuple[str, str] | None:
    if not remote_url:
        return None
    match = _GITHUB_REMOTE_RE.match(remote_url.strip())
    if not match:
        return None
    return match.group(1), match.group(2)


def _get_origin_remote_url(repo_root: Path) -> str | None:
    completed = _run_subprocess(
        ["git", "--no-optional-locks", "remote", "get-url", "origin"],
        cwd=repo_root,
        timeout=2.0,
    )
    if completed is None or completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _normalize_pr_entry(raw: dict[str, Any]) -> dict[str, Any] | None:
    number = raw.get("number")
    url = raw.get("url") or raw.get("html_url")
    state = str(raw.get("state") or "").upper()
    if not number or not url or not state:
        return None
    if state == "CLOSED" and raw.get("merged_at"):
        state = "MERGED"
    head_sha = (
        raw.get("headRefOid")
        or (raw.get("head") or {}).get("sha")
        or raw.get("head_sha")
        or ""
    )
    return {
        "number": int(number),
        "title": str(raw.get("title") or ""),
        "state": state,  # OPEN | MERGED | CLOSED
        "is_draft": bool(raw.get("isDraft") or raw.get("draft") or False),
        "url": str(url),
        "head_sha": str(head_sha),
    }


def _probe_via_gh(repo_root: Path, branch: str) -> tuple[bool, dict[str, Any] | None]:
    """Query PR via local `gh` CLI. Returns (attempted_ok, pr_or_none)."""
    gh = _get_gh_executable()
    if not gh:
        return False, None
    completed = _run_subprocess(
        [
            gh,
            "pr",
            "list",
            "--head",
            branch,
            "--state",
            "all",
            "--limit",
            "5",
            "--json",
            "number,title,state,isDraft,url,headRefOid",
        ],
        cwd=repo_root,
        timeout=_GH_TIMEOUT_SECONDS,
    )
    if completed is None or completed.returncode != 0:
        return False, None
    try:
        items = json.loads(completed.stdout or "[]")
    except json.JSONDecodeError:
        return False, None
    if not isinstance(items, list) or not items:
        return True, None
    # Prefer OPEN PR if multiple exist for the same branch name, otherwise most recent.
    normalized = [
        item for item in (_normalize_pr_entry(entry) for entry in items) if item
    ]
    if not normalized:
        return True, None
    for item in normalized:
        if item["state"] == "OPEN":
            return True, item
    for item in normalized:
        if item["state"] == "MERGED":
            return True, item
    return True, normalized[0]


def _probe_via_github_api(
    repo_root: Path, branch: str, owner: str, repo: str
) -> dict[str, Any] | None:
    """Fallback PR lookup using Suzent's stored GitHub token (if signed in)."""
    try:
        from suzent.sync.github_api import GITHUB_API, resolve_github_token

        token = resolve_github_token()
    except Exception:
        return None
    if not token:
        return None

    head_param = quote(f"{owner}:{branch}", safe=":")
    url = f"{GITHUB_API}/repos/{owner}/{repo}/pulls?head={head_param}&state=all&per_page=5"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(url, headers=headers)
        if resp.status_code != 200:
            return None
        items = resp.json()
    except Exception as exc:
        logger.debug(f"GitHub REST PR probe failed for {owner}/{repo}:{branch}: {exc}")
        return None

    if not isinstance(items, list) or not items:
        return None
    normalized = [
        item for item in (_normalize_pr_entry(entry) for entry in items) if item
    ]
    if not normalized:
        return None
    for item in normalized:
        if item["state"] == "OPEN":
            return item
    for item in normalized:
        if item["state"] == "MERGED":
            return item
    return normalized[0]


def fetch_pr_status_sync(
    repo_root: Path,
    branch: str,
    *,
    detached: bool = False,
    head_sha: str = "",
) -> dict[str, Any] | None:
    """Synchronously fetch and cache PR status for a branch (use off the event loop)."""
    if _should_skip_branch(branch, detached=detached):
        return None
    remote_url = _get_origin_remote_url(repo_root)
    if not remote_url:
        return None

    gh_ok, pr = _probe_via_gh(repo_root, branch)
    if not gh_ok:
        parsed = _parse_github_owner_repo(remote_url)
        if parsed is not None:
            pr = _probe_via_github_api(repo_root, branch, parsed[0], parsed[1])
        else:
            pr = None

    ttl = (
        _TERMINAL_TTL_SECONDS
        if pr and pr.get("state") in {"MERGED", "CLOSED"}
        else _OPEN_TTL_SECONDS
        if pr
        else _NONE_TTL_SECONDS
    )
    key = (_canonical_repo_key(repo_root), branch)
    with _cache_lock:
        _pr_cache[key] = CachedPRStatus(
            pr=pr,
            head_sha=head_sha,
            fetched_at=time.monotonic(),
            ttl=ttl,
        )
    return pr


def _emit_git_status_updated(chat_ids: set[str], repo_path: str) -> None:
    try:
        from suzent.core.stream_registry import emit_bus_event

        for chat_id in chat_ids:
            emit_bus_event(
                {
                    "event": "git_status_updated",
                    "chat_id": chat_id,
                    "repo_path": repo_path,
                }
            )
    except Exception as exc:
        logger.debug(f"Failed to emit git_status_updated: {exc}")


def get_pr_status_nonblocking(
    repo_root: Path,
    branch: str,
    *,
    detached: bool = False,
    head_sha: str = "",
    chat_id: str | None = None,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Return cached PR status immediately and refresh stale entries in background.

    Never blocks the caller on network or `gh` subprocess calls. When a
    background probe finishes with a changed PR state, broadcasts a
    ``git_status_updated`` bus event for waiting chats so the UI updates right
    away without waiting for the next polling interval.
    """
    if _should_skip_branch(branch, detached=detached):
        return None

    key = (_canonical_repo_key(repo_root), branch)
    now = time.monotonic()

    with _cache_lock:
        cached = _pr_cache.get(key)
        cached_pr = cached.pr if cached is not None else None
        needs_refresh = (
            force_refresh or cached is None or not cached.is_fresh(head_sha, now)
        )
        if not needs_refresh:
            return cached_pr
        if chat_id:
            _pending_notify.setdefault(key, set()).add(chat_id)
        if key in _in_flight:
            return cached_pr
        _in_flight.add(key)

    previous_pr = cached_pr
    repo_path_str = str(repo_root)

    def _worker() -> None:
        try:
            fresh_pr = fetch_pr_status_sync(
                repo_root,
                branch,
                detached=detached,
                head_sha=head_sha,
            )
            with _cache_lock:
                waiting_chats = _pending_notify.pop(key, set())
            if fresh_pr != previous_pr and waiting_chats:
                _emit_git_status_updated(waiting_chats, repo_path_str)
        except Exception as exc:
            logger.debug(f"Background PR refresh failed for {branch}: {exc}")
        finally:
            with _cache_lock:
                _in_flight.discard(key)
                _pending_notify.pop(key, None)

    thread = threading.Thread(
        target=_worker,
        name=f"pr-probe-{branch[:24]}",
        daemon=True,
    )
    thread.start()
    return cached_pr
