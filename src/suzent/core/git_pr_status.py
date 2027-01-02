"""Non-blocking GitHub PR status lookup with TTL cache and live event-bus push."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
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
_ON_DEMAND_OPEN_TTL_SECONDS = 180.0
_ON_DEMAND_TERMINAL_TTL_SECONDS = 3600.0
_ON_DEMAND_NEGATIVE_TTL_SECONDS = 300.0
_MAX_ON_DEMAND_BATCH = 20
_MAX_ON_DEMAND_CONCURRENCY = 4
_GH_TIMEOUT_SECONDS = 6.0
_HTTP_TIMEOUT_SECONDS = 5.0
_MAX_ETAG_ENTRIES = 256

_GITHUB_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")

_GH_PR_JSON_FIELDS = (
    "number,title,state,isDraft,url,headRefName,headRefOid,"
    "mergeStateStatus,reviewDecision,statusCheckRollup"
)

_GITHUB_REMOTE_RE = re.compile(
    r"^(?:https?://github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([^/]+)/([^/]+?)(?:\.git)?/?$"
)
_GITHUB_PR_URL_RE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/pull/(\d+)")

_PASSING_CONCLUSIONS = frozenset({"SUCCESS", "NEUTRAL", "SKIPPED"})
_FAILING_CONCLUSIONS = frozenset(
    {
        "FAILURE",
        "TIMED_OUT",
        "ACTION_REQUIRED",
        "CANCELLED",
        "STALE",
        "STARTUP_FAILURE",
        "ERROR",
    }
)
_PENDING_STATES = frozenset(
    {"IN_PROGRESS", "QUEUED", "PENDING", "WAITING", "EXPECTED", "REQUESTED"}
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
_sync_in_flight: dict[tuple[str, str], threading.Event] = {}
_pending_notify: dict[tuple[str, str], set[str]] = {}
_etag_cache: dict[str, tuple[str, Any]] = {}
_repo_identity_cache: dict[str, tuple[float, tuple[str, str] | None]] = {}
_REPO_IDENTITY_TTL_SECONDS = 300.0
_gh_path_checked = False
_gh_path_cached: str | None = None


def clear_pr_status_cache() -> None:
    """Clear in-memory PR cache (primarily for tests)."""
    global _gh_path_checked, _gh_path_cached
    with _cache_lock:
        _pr_cache.clear()
        _in_flight.clear()
        for event in _sync_in_flight.values():
            event.set()
        _sync_in_flight.clear()
        _pending_notify.clear()
        _etag_cache.clear()
        _repo_identity_cache.clear()
    _gh_path_checked = False
    _gh_path_cached = None


def public_pr_dict(pr_info: dict[str, Any]) -> dict[str, Any]:
    """Serialize an internal PR record to the public API shape."""
    return {
        "number": int(pr_info["number"]),
        "title": str(pr_info.get("title") or ""),
        "state": str(pr_info.get("state") or ""),
        "is_draft": bool(pr_info.get("is_draft", False)),
        "url": str(pr_info["url"]),
        "head_branch": str(pr_info.get("head_branch") or ""),
        "owner": str(pr_info.get("owner") or ""),
        "repo": str(pr_info.get("repo") or ""),
        "review_status": str(pr_info.get("review_status") or "NONE"),
        "merge_state": str(pr_info.get("merge_state") or ""),
        "ci_status": str(pr_info.get("ci_status") or "NONE"),
        "ci_passed": int(pr_info.get("ci_passed") or 0),
        "ci_failed": int(pr_info.get("ci_failed") or 0),
        "ci_pending": int(pr_info.get("ci_pending") or 0),
        "ci_total": int(pr_info.get("ci_total") or 0),
    }


def is_valid_github_slug(value: str) -> bool:
    return bool(value and _GITHUB_SLUG_RE.match(value))


def _number_cache_key(owner: str, repo: str, number: int) -> tuple[str, str]:
    return (f"github:{owner.strip().lower()}/{repo.strip().lower()}", f"#{int(number)}")


def invalidate_pr_cache(
    *,
    owner: str | None = None,
    repo: str | None = None,
    number: int | None = None,
) -> None:
    """Mark matching cached PR entries stale without erasing their last known state."""
    target_repo = (
        f"github:{owner.strip().lower()}/{repo.strip().lower()}"
        if owner and repo
        else None
    )
    target_num = f"#{int(number)}" if isinstance(number, int) and number > 0 else None
    with _cache_lock:
        for key, entry in list(_pr_cache.items()):
            if target_repo and target_num:
                if key == (target_repo, target_num) or (
                    entry.pr
                    and str(entry.pr.get("owner") or "").lower()
                    == (owner or "").lower()
                    and str(entry.pr.get("repo") or "").lower() == (repo or "").lower()
                    and entry.pr.get("number") == number
                ):
                    _pr_cache[key] = replace(entry, ttl=0.0)
            elif target_repo:
                if key[0] == target_repo or (
                    entry.pr
                    and str(entry.pr.get("owner") or "").lower()
                    == (owner or "").lower()
                    and str(entry.pr.get("repo") or "").lower() == (repo or "").lower()
                ):
                    _pr_cache[key] = replace(entry, ttl=0.0)
            else:
                # Broad mutation (e.g. `git push` without explicit PR number):
                # expire open/empty entries so the next read re-fetches immediately.
                if entry.pr is None or entry.pr.get("state") == "OPEN":
                    _pr_cache[key] = replace(entry, ttl=0.0)


def peek_pr_status_cache(
    owner: str,
    repo: str,
    number: int,
) -> dict[str, Any] | None:
    """Return cached PR status by number without triggering any network or subprocess I/O."""
    if not owner or not repo or number <= 0:
        return None
    key = _number_cache_key(owner, repo, number)
    with _cache_lock:
        cached = _pr_cache.get(key)
        if cached and cached.pr:
            return cached.pr
        owner_l = owner.strip().lower()
        repo_l = repo.strip().lower()
        for entry in _pr_cache.values():
            pr = entry.pr
            if (
                pr
                and pr.get("number") == number
                and str(pr.get("owner") or "").lower() == owner_l
                and str(pr.get("repo") or "").lower() == repo_l
            ):
                return pr
    return None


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
    cmd: list[str], *, cwd: Path | None, timeout: float
) -> subprocess.CompletedProcess[str] | None:
    from suzent.core.subprocess_utils import run_non_interactive

    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        return run_non_interactive(
            cmd,
            cwd=cwd,
            env=env,
            timeout=timeout,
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


def _parse_pr_url_owner_repo(url: str | None) -> tuple[str, str] | None:
    if not url:
        return None
    match = _GITHUB_PR_URL_RE.match(url.strip())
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


def get_repo_github_identity(repo_root: Path) -> tuple[str, str] | None:
    """Resolve and cache a checkout's normalized GitHub `(owner, repo)` identity."""
    key = _canonical_repo_key(repo_root)
    now = time.monotonic()
    with _cache_lock:
        cached = _repo_identity_cache.get(key)
        if cached is not None and (now - cached[0]) < _REPO_IDENTITY_TTL_SECONDS:
            return cached[1]
    parsed = _parse_github_owner_repo(_get_origin_remote_url(repo_root))
    normalized = (parsed[0].lower(), parsed[1].lower()) if parsed else None
    with _cache_lock:
        _repo_identity_cache[key] = (now, normalized)
    return normalized


def _with_fetched_at(cached: CachedPRStatus | None) -> dict[str, Any] | None:
    if cached is None or cached.pr is None:
        return None
    return {**cached.pr, "_fetched_at": cached.fetched_at}


def _summarize_check_rollup(raw_rollup: Any) -> dict[str, Any]:
    """Aggregate GitHub GraphQL/CLI statusCheckRollup or REST check_runs into counts."""
    if not isinstance(raw_rollup, list) or not raw_rollup:
        return {
            "ci_status": "NONE",
            "ci_passed": 0,
            "ci_failed": 0,
            "ci_pending": 0,
            "ci_total": 0,
        }

    passed = 0
    failed = 0
    pending = 0
    for item in raw_rollup:
        if not isinstance(item, dict):
            continue
        # CheckRun has `status` + `conclusion`; StatusContext has `state`.
        conclusion = str(item.get("conclusion") or "").upper()
        status = str(item.get("status") or "").upper()
        state = str(item.get("state") or "").upper()

        if conclusion:
            if conclusion in _PASSING_CONCLUSIONS:
                passed += 1
            elif conclusion in _FAILING_CONCLUSIONS:
                failed += 1
            else:
                pending += 1
        elif status:
            if status == "COMPLETED":
                passed += 1
            elif status in _PENDING_STATES:
                pending += 1
            else:
                pending += 1
        elif state:
            if state in _PASSING_CONCLUSIONS:
                passed += 1
            elif state in _FAILING_CONCLUSIONS:
                failed += 1
            elif state in _PENDING_STATES:
                pending += 1
            else:
                pending += 1

    total = passed + failed + pending
    if total == 0:
        ci_status = "NONE"
    elif failed > 0:
        ci_status = "FAILING"
    elif pending > 0:
        ci_status = "PENDING"
    else:
        ci_status = "PASSING"

    return {
        "ci_status": ci_status,
        "ci_passed": passed,
        "ci_failed": failed,
        "ci_pending": pending,
        "ci_total": total,
    }


def _derive_review_status_from_rest(reviews: Any) -> str:
    if not isinstance(reviews, list) or not reviews:
        return "NONE"
    latest_by_user: dict[str, str] = {}
    for review in reviews:
        if not isinstance(review, dict):
            continue
        state = str(review.get("state") or "").upper()
        if state not in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            continue
        user = (review.get("user") or {}).get("login")
        if not user:
            continue
        latest_by_user[str(user).lower()] = state
    states = set(latest_by_user.values())
    if "CHANGES_REQUESTED" in states:
        return "CHANGES_REQUESTED"
    if "APPROVED" in states:
        return "APPROVED"
    return "NONE"


def _normalize_pr_entry(
    raw: dict[str, Any],
    *,
    owner: str | None = None,
    repo: str | None = None,
) -> dict[str, Any] | None:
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
    head_branch = (
        raw.get("headRefName")
        or (raw.get("head") or {}).get("ref")
        or raw.get("head_branch")
        or ""
    )
    parsed_url = _parse_pr_url_owner_repo(str(url))
    resolved_owner = owner or (parsed_url[0] if parsed_url else "")
    resolved_repo = repo or (parsed_url[1] if parsed_url else "")

    raw_review = str(
        raw.get("reviewDecision") or raw.get("review_status") or ""
    ).upper()
    review_status = (
        raw_review
        if raw_review in {"APPROVED", "CHANGES_REQUESTED", "REVIEW_REQUIRED"}
        else "NONE"
    )
    merge_state = str(
        raw.get("mergeStateStatus")
        or raw.get("mergeable_state")
        or raw.get("merge_state")
        or ""
    ).upper()
    checks = _summarize_check_rollup(raw.get("statusCheckRollup"))

    return {
        "number": int(number),
        "title": str(raw.get("title") or ""),
        "state": state,  # OPEN | MERGED | CLOSED
        "is_draft": bool(raw.get("isDraft") or raw.get("draft") or False),
        "url": str(url),
        "head_sha": str(head_sha),
        "head_branch": str(head_branch),
        "owner": str(resolved_owner),
        "repo": str(resolved_repo),
        "review_status": review_status,
        "merge_state": merge_state,
        **checks,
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
            _GH_PR_JSON_FIELDS,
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


def _probe_by_number_via_gh(
    owner: str,
    repo: str,
    number: int,
) -> tuple[bool, dict[str, Any] | None]:
    """Query a specific PR by number via local `gh` CLI."""
    gh = _get_gh_executable()
    if not gh:
        return False, None
    completed = _run_subprocess(
        [
            gh,
            "pr",
            "view",
            str(number),
            "--repo",
            f"{owner}/{repo}",
            "--json",
            _GH_PR_JSON_FIELDS,
        ],
        cwd=None,
        timeout=_GH_TIMEOUT_SECONDS,
    )
    if completed is None or completed.returncode != 0:
        return False, None
    try:
        raw = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError:
        return False, None
    if not isinstance(raw, dict):
        return False, None
    return True, _normalize_pr_entry(raw, owner=owner, repo=repo)


def _github_rest_get_json(
    client: httpx.Client,
    url: str,
    token: str,
) -> Any | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    with _cache_lock:
        cached = _etag_cache.get(url)
    if cached is not None:
        headers["If-None-Match"] = cached[0]

    resp = client.get(url, headers=headers)
    if resp.status_code == 304 and cached is not None:
        return cached[1]
    if resp.status_code != 200:
        return None
    data = resp.json()
    etag = resp.headers.get("etag")
    if etag:
        with _cache_lock:
            if len(_etag_cache) >= _MAX_ETAG_ENTRIES:
                _etag_cache.pop(next(iter(_etag_cache)))
            _etag_cache[url] = (etag, data)
    return data


def _enrich_rest_pr(
    client: httpx.Client,
    github_api: str,
    token: str,
    owner: str,
    repo: str,
    pr: dict[str, Any],
) -> dict[str, Any]:
    """Best-effort REST enrichment for check runs, commit statuses, and reviews when `gh` CLI is unavailable."""
    enriched = dict(pr)
    head_sha = enriched.get("head_sha") or ""
    if head_sha:
        combined_checks: list[dict[str, Any]] = []
        has_checks_data = False
        per_page = 100
        try:
            seen_check_runs = 0
            for page in range(1, 11):
                checks_payload = _github_rest_get_json(
                    client,
                    f"{github_api}/repos/{owner}/{repo}/commits/{head_sha}/check-runs?per_page={per_page}&page={page}",
                    token,
                )
                if not isinstance(checks_payload, dict) or not isinstance(
                    checks_payload.get("check_runs"), list
                ):
                    break
                page_runs = checks_payload["check_runs"]
                combined_checks.extend(page_runs)
                seen_check_runs += len(page_runs)
                has_checks_data = True
                total_count = checks_payload.get("total_count")
                if len(page_runs) < per_page or (
                    isinstance(total_count, int) and seen_check_runs >= total_count
                ):
                    break
        except Exception:
            pass
        try:
            seen_statuses = 0
            for page in range(1, 11):
                status_payload = _github_rest_get_json(
                    client,
                    f"{github_api}/repos/{owner}/{repo}/commits/{head_sha}/status?per_page={per_page}&page={page}",
                    token,
                )
                if not isinstance(status_payload, dict) or not isinstance(
                    status_payload.get("statuses"), list
                ):
                    break
                page_statuses = status_payload["statuses"]
                combined_checks.extend(page_statuses)
                seen_statuses += len(page_statuses)
                has_checks_data = True
                total_count = status_payload.get("total_count")
                if len(page_statuses) < per_page or (
                    isinstance(total_count, int) and seen_statuses >= total_count
                ):
                    break
        except Exception:
            pass
        if has_checks_data:
            enriched.update(_summarize_check_rollup(combined_checks))
    if enriched.get("state") == "OPEN":
        try:
            all_reviews: list[Any] = []
            got_reviews = False
            per_page = 100
            for page in range(1, 11):
                reviews_payload = _github_rest_get_json(
                    client,
                    f"{github_api}/repos/{owner}/{repo}/pulls/{enriched['number']}/reviews?per_page={per_page}&page={page}",
                    token,
                )
                if not isinstance(reviews_payload, list):
                    break
                got_reviews = True
                all_reviews.extend(reviews_payload)
                if len(reviews_payload) < per_page:
                    break
            if got_reviews:
                enriched["review_status"] = _derive_review_status_from_rest(all_reviews)
        except Exception:
            pass
    return enriched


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
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            items = _github_rest_get_json(client, url, token)
            if not isinstance(items, list) or not items:
                return None
            normalized = [
                item
                for item in (
                    _normalize_pr_entry(entry, owner=owner, repo=repo)
                    for entry in items
                )
                if item
            ]
            if not normalized:
                return None
            chosen = next(
                (i for i in normalized if i["state"] == "OPEN"),
                next(
                    (i for i in normalized if i["state"] == "MERGED"),
                    normalized[0],
                ),
            )
            return _enrich_rest_pr(client, GITHUB_API, token, owner, repo, chosen)
    except Exception as exc:
        logger.debug(f"GitHub REST PR probe failed for {owner}/{repo}:{branch}: {exc}")
        return None


def _probe_by_number_via_github_api(
    owner: str,
    repo: str,
    number: int,
) -> dict[str, Any] | None:
    """Fallback PR-by-number lookup using Suzent's stored GitHub token or GH_TOKEN."""
    try:
        from suzent.sync.github_api import GITHUB_API, resolve_github_token

        token = resolve_github_token() or os.environ.get("GH_TOKEN", "").strip() or None
    except Exception:
        return None
    if not token:
        return None

    url = f"{GITHUB_API}/repos/{owner}/{repo}/pulls/{number}"
    try:
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            raw = _github_rest_get_json(client, url, token)
            if not isinstance(raw, dict):
                return None
            normalized = _normalize_pr_entry(raw, owner=owner, repo=repo)
            if normalized is None:
                return None
            return _enrich_rest_pr(client, GITHUB_API, token, owner, repo, normalized)
    except Exception as exc:
        logger.debug(f"GitHub REST PR probe failed for {owner}/{repo}#{number}: {exc}")
        return None


def _ttl_for_pr(
    pr: dict[str, Any] | None,
    *,
    open_ttl: float = _OPEN_TTL_SECONDS,
    terminal_ttl: float = _TERMINAL_TTL_SECONDS,
    negative_ttl: float = _NONE_TTL_SECONDS,
) -> float:
    if pr and pr.get("state") in {"MERGED", "CLOSED"}:
        return terminal_ttl
    if pr:
        return open_ttl
    return negative_ttl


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

    ttl = _ttl_for_pr(pr)
    now = time.monotonic()
    key = (_canonical_repo_key(repo_root), branch)
    entry = CachedPRStatus(pr=pr, head_sha=head_sha, fetched_at=now, ttl=ttl)
    with _cache_lock:
        _pr_cache[key] = entry
        if pr and pr.get("owner") and pr.get("repo") and pr.get("number"):
            num_key = _number_cache_key(pr["owner"], pr["repo"], int(pr["number"]))
            existing_num = _pr_cache.get(num_key)
            if existing_num is None or now >= existing_num.fetched_at:
                _pr_cache[num_key] = entry
    return pr


def fetch_pr_by_number_sync(
    owner: str,
    repo: str,
    number: int,
    *,
    open_ttl: float = _OPEN_TTL_SECONDS,
    terminal_ttl: float = _TERMINAL_TTL_SECONDS,
    negative_ttl: float = _NONE_TTL_SECONDS,
    preserve_on_error: bool = False,
) -> dict[str, Any] | None:
    """Synchronously fetch and cache PR status by repository and PR number."""
    if not owner or not repo or number <= 0:
        return None
    gh_ok, pr = _probe_by_number_via_gh(owner, repo, number)
    if not gh_ok:
        pr = _probe_by_number_via_github_api(owner, repo, number)

    now = time.monotonic()
    key = _number_cache_key(owner, repo, number)
    owner_l = owner.strip().lower()
    repo_l = repo.strip().lower()
    with _cache_lock:
        existing_entry = _pr_cache.get(key)
        if (
            pr is None
            and preserve_on_error
            and not gh_ok
            and existing_entry is not None
            and existing_entry.pr is not None
        ):
            preserved = existing_entry.pr
            _pr_cache[key] = CachedPRStatus(
                pr=preserved,
                head_sha=existing_entry.head_sha,
                fetched_at=now,
                ttl=negative_ttl,
            )
            return preserved

        ttl = _ttl_for_pr(
            pr,
            open_ttl=open_ttl,
            terminal_ttl=terminal_ttl,
            negative_ttl=negative_ttl,
        )
        _pr_cache[key] = CachedPRStatus(
            pr=pr,
            head_sha=str(pr.get("head_sha") or "") if pr else "",
            fetched_at=now,
            ttl=ttl,
        )
        # Keep any matching branch-keyed cache entries synchronized so repository
        # cards don't keep returning stale CI/review/merge status after a by-number refresh.
        if pr is not None:
            for cache_key, existing in list(_pr_cache.items()):
                if cache_key == key:
                    continue
                existing_pr = existing.pr
                if (
                    existing_pr
                    and existing_pr.get("number") == number
                    and str(existing_pr.get("owner") or "").lower() == owner_l
                    and str(existing_pr.get("repo") or "").lower() == repo_l
                    and now >= existing.fetched_at
                ):
                    _pr_cache[cache_key] = CachedPRStatus(
                        pr=pr,
                        head_sha=existing.head_sha or str(pr.get("head_sha") or ""),
                        fetched_at=now,
                        ttl=ttl,
                    )
    return pr


def _lookup_fresh_cached_by_number(
    owner: str,
    repo: str,
    number: int,
    *,
    now: float | None = None,
) -> tuple[bool, dict[str, Any] | None]:
    """Return ``(hit, pr_or_none)`` if a fresh positive or negative cache entry exists."""
    key = _number_cache_key(owner, repo, number)
    current = time.monotonic() if now is None else now
    with _cache_lock:
        cached = _pr_cache.get(key)
        if cached is not None and cached.is_fresh("", current):
            return True, cached.pr
    return False, None


def resolve_pr_by_number_sync(
    owner: str,
    repo: str,
    number: int,
    *,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Resolve PR status by number with tiered caching and single-flight deduplication.

    Intended to run off the asyncio event loop via ``asyncio.to_thread``.
    """
    owner_clean = owner.strip()
    repo_clean = repo.strip()
    if (
        not is_valid_github_slug(owner_clean)
        or not is_valid_github_slug(repo_clean)
        or number <= 0
    ):
        return None

    key = _number_cache_key(owner_clean, repo_clean, number)
    wait_event: threading.Event | None = None
    own_event: threading.Event | None = None

    with _cache_lock:
        now = time.monotonic()
        cached = _pr_cache.get(key)
        if not force_refresh and cached is not None and cached.is_fresh("", now):
            return cached.pr
        existing_wait = _sync_in_flight.get(key)
        if existing_wait is not None and not force_refresh:
            wait_event = existing_wait
        else:
            own_event = threading.Event()
            _sync_in_flight[key] = own_event

    if wait_event is not None:
        wait_event.wait(timeout=_GH_TIMEOUT_SECONDS + _HTTP_TIMEOUT_SECONDS + 2.0)
        with _cache_lock:
            cached = _pr_cache.get(key)
            return cached.pr if cached is not None else None

    try:
        return fetch_pr_by_number_sync(
            owner_clean,
            repo_clean,
            number,
            open_ttl=_ON_DEMAND_OPEN_TTL_SECONDS,
            terminal_ttl=_ON_DEMAND_TERMINAL_TTL_SECONDS,
            negative_ttl=_ON_DEMAND_NEGATIVE_TTL_SECONDS,
            preserve_on_error=force_refresh,
        )
    finally:
        with _cache_lock:
            if _sync_in_flight.get(key) is own_event:
                _sync_in_flight.pop(key, None)
        if own_event is not None:
            own_event.set()


async def resolve_pr_statuses_async(
    refs: Sequence[tuple[str, str, int]],
    *,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Resolve a deduplicated batch of PR refs without blocking the event loop."""
    deduped: list[tuple[str, str, int, str]] = []
    seen: set[str] = set()
    for owner, repo, number in refs:
        owner_clean = str(owner or "").strip()
        repo_clean = str(repo or "").strip()
        if (
            not is_valid_github_slug(owner_clean)
            or not is_valid_github_slug(repo_clean)
            or not isinstance(number, int)
            or isinstance(number, bool)
            or number <= 0
        ):
            continue
        norm_key = f"{owner_clean.lower()}/{repo_clean.lower()}#{number}"
        if norm_key in seen:
            continue
        seen.add(norm_key)
        deduped.append((owner_clean, repo_clean, number, norm_key))
        if len(deduped) >= _MAX_ON_DEMAND_BATCH:
            break

    if not deduped:
        return {"pull_requests": [], "unavailable": []}

    semaphore = asyncio.Semaphore(_MAX_ON_DEMAND_CONCURRENCY)

    async def _resolve_one(
        owner_clean: str,
        repo_clean: str,
        number: int,
        norm_key: str,
    ) -> tuple[str, dict[str, Any] | None]:
        if not force_refresh:
            hit, cached_pr = _lookup_fresh_cached_by_number(
                owner_clean, repo_clean, number
            )
            if hit:
                return norm_key, cached_pr
        async with semaphore:
            pr = await asyncio.to_thread(
                resolve_pr_by_number_sync,
                owner_clean,
                repo_clean,
                number,
                force_refresh=force_refresh,
            )
            return norm_key, pr

    results = await asyncio.gather(
        *(
            _resolve_one(owner_clean, repo_clean, number, norm_key)
            for owner_clean, repo_clean, number, norm_key in deduped
        )
    )

    pull_requests: list[dict[str, Any]] = []
    unavailable: list[str] = []
    for norm_key, pr in results:
        if pr is not None and pr.get("state"):
            pull_requests.append(public_pr_dict(pr))
        else:
            unavailable.append(norm_key)

    return {"pull_requests": pull_requests, "unavailable": unavailable}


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
        cached_return = _with_fetched_at(cached)
        needs_refresh = (
            force_refresh or cached is None or not cached.is_fresh(head_sha, now)
        )
        if not needs_refresh:
            return cached_return
        if chat_id:
            _pending_notify.setdefault(key, set()).add(chat_id)
        if key in _in_flight:
            return cached_return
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
    return cached_return


def get_pr_by_number_nonblocking(
    owner: str,
    repo: str,
    number: int,
    *,
    chat_id: str | None = None,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Return cached PR status by number immediately and refresh stale entries in background."""
    if not owner or not repo or number <= 0:
        return None

    key = _number_cache_key(owner, repo, number)
    now = time.monotonic()

    with _cache_lock:
        cached = _pr_cache.get(key)
        cached_pr = cached.pr if cached is not None else None
        cached_return = _with_fetched_at(cached)
        needs_refresh = force_refresh or cached is None or not cached.is_fresh("", now)
        if not needs_refresh:
            return cached_return
        if chat_id:
            _pending_notify.setdefault(key, set()).add(chat_id)
        if key in _in_flight:
            return cached_return
        _in_flight.add(key)

    previous_pr = cached_pr
    repo_tag = f"{owner}/{repo}#{number}"

    def _worker() -> None:
        try:
            fresh_pr = fetch_pr_by_number_sync(owner, repo, number)
            with _cache_lock:
                waiting_chats = _pending_notify.pop(key, set())
            if fresh_pr != previous_pr and waiting_chats:
                _emit_git_status_updated(waiting_chats, repo_tag)
        except Exception as exc:
            logger.debug(f"Background PR refresh failed for {repo_tag}: {exc}")
        finally:
            with _cache_lock:
                _in_flight.discard(key)
                _pending_notify.pop(key, None)

    thread = threading.Thread(
        target=_worker,
        name=f"pr-probe-{number}",
        daemon=True,
    )
    thread.start()
    return cached_return
