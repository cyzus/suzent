"""Multi-repository Git status inspection for a chat session."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

from suzent.core.repository_context import (
    RepositoryContextRoots,
    find_repository_root,
    resolve_repository_context,
)
from suzent.logger import get_logger

logger = get_logger(__name__)

_SHORTSTAT_INSERTIONS_RE = re.compile(r"(\d+)\s+insertion")
_SHORTSTAT_DELETIONS_RE = re.compile(r"(\d+)\s+deletion")
_MAX_FILES_PER_REPO = 25


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _is_internal_suzent_path(path: Path, project_dir: Path) -> bool:
    """Return True if *path* is inside Suzent's internal `.suzent` or sandbox project dir.

    Managed git worktrees under ``<SUZENT_DATA_DIR>/worktrees`` are explicitly
    exempt because they are user repository checkouts, not internal sandbox files.
    """
    resolved = path.resolve()
    try:
        from suzent.core.worktree_manager import is_worktree_managed_path

        if is_worktree_managed_path(resolved):
            return False
    except Exception:
        pass
    if _is_within(resolved, project_dir):
        return True
    try:
        from suzent.config import CONFIG, get_data_dir

        data_dir = get_data_dir().resolve()
        sandbox_root = Path(CONFIG.sandbox_data_path).expanduser().resolve()
        if _is_within(resolved, data_dir) or _is_within(resolved, sandbox_root):
            return True
    except Exception:
        pass
    return any(part.lower() == ".suzent" for part in resolved.parts)


def discover_chat_git_repositories(
    chat_id: str | None,
    *,
    cwd: str | None = None,
    custom_volumes: list[str] | None = None,
    linked_worktrees: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return unique Git repositories accessible to the chat, primary first.

    Only considers explicit session directories (``working_dir``, mounted
    ``asset_directories``, and still-existing ``linked_worktrees``) and ignores
    Suzent's internal ``.suzent`` / ``project_dir`` sandbox directories.
    """
    roots: RepositoryContextRoots = resolve_repository_context(
        chat_id,
        cwd=cwd,
        custom_volumes=custom_volumes,
    )
    project_dir = roots.project_dir.resolve()
    primary_working = roots.working_dir.resolve()

    candidates: list[tuple[Path, bool]] = []
    if not _is_internal_suzent_path(primary_working, project_dir):
        candidates.append((primary_working, True))
    for asset_dir in roots.asset_directories:
        resolved_asset = asset_dir.resolve()
        if not _is_internal_suzent_path(resolved_asset, project_dir):
            candidates.append((resolved_asset, resolved_asset == primary_working))
    for raw_wt in linked_worktrees or []:
        if not isinstance(raw_wt, str) or not raw_wt.strip():
            continue
        wt_path = Path(raw_wt).expanduser()
        if not wt_path.is_dir():
            continue
        resolved_wt = wt_path.resolve()
        if not _is_internal_suzent_path(resolved_wt, project_dir):
            candidates.append((resolved_wt, resolved_wt == primary_working))

    seen_roots: dict[Path, dict[str, Any]] = {}
    for directory, is_primary in candidates:
        repo_root = find_repository_root(directory)
        if repo_root is None:
            continue
        repo_root = repo_root.resolve()
        if _is_internal_suzent_path(repo_root, project_dir):
            continue
        existing = seen_roots.get(repo_root)
        if existing is None:
            seen_roots[repo_root] = {
                "root": repo_root,
                "name": repo_root.name or str(repo_root),
                "primary": is_primary,
            }
        elif is_primary:
            existing["primary"] = True

    repos = list(seen_roots.values())
    repos.sort(key=lambda item: (not item["primary"], item["name"].lower()))
    return repos


def _run_git(repo_root: Path, args: list[str], timeout: float = 3.0) -> str | None:
    """Run a read-only git command without taking index locks."""
    cmd = ["git", "--no-optional-locks", "-C", str(repo_root), *args]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=creationflags,
        )
    except Exception as exc:
        logger.debug(f"git command failed in {repo_root}: {exc}")
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def _parse_shortstat(output: str | None) -> tuple[int, int]:
    if not output:
        return 0, 0
    ins_match = _SHORTSTAT_INSERTIONS_RE.search(output)
    del_match = _SHORTSTAT_DELETIONS_RE.search(output)
    additions = int(ins_match.group(1)) if ins_match else 0
    deletions = int(del_match.group(1)) if del_match else 0
    return additions, deletions


def _public_pr_dict(pr_info: dict[str, Any]) -> dict[str, Any]:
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


def _pr_identity_key(pr: dict[str, Any]) -> tuple[str, int]:
    owner = str(pr.get("owner") or "").strip().lower()
    repo = str(pr.get("repo") or "").strip().lower()
    number = int(pr.get("number") or 0)
    if owner and repo:
        return (f"{owner}/{repo}", number)
    return (str(pr.get("url") or "").strip().lower(), number)


def inspect_git_repository(
    repo_root: Path,
    *,
    primary: bool = False,
    name: str | None = None,
    chat_id: str | None = None,
    force_pr_refresh: bool = False,
    worktree_base_commit: str | None = None,
    _include_pr_meta: bool = False,
) -> dict[str, Any] | None:
    """Inspect a single Git repository's branch, worktree, PR, and working tree."""
    # Match VS Code's Git status behavior: expand ordinary untracked directories
    # (`-uall`) and skip trailing-slash entries, which only represent nested
    # Git repositories under `-uall`.
    status_out = _run_git(
        repo_root,
        ["status", "--porcelain=v2", "--branch", "-uall"],
    )
    if status_out is None:
        return None

    branch = "HEAD"
    commit = ""
    full_oid = ""
    detached = False
    ahead = 0
    behind = 0
    staged = 0
    modified = 0
    untracked = 0
    conflicted = 0
    total_changed = 0
    files: list[dict[str, str]] = []

    for raw_line in status_out.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# branch.oid "):
            oid = line[len("# branch.oid ") :].strip()
            if oid and oid != "(initial)":
                full_oid = oid
                commit = oid[:7]
        elif line.startswith("# branch.head "):
            head = line[len("# branch.head ") :].strip()
            if head == "(detached)":
                detached = True
                branch = commit or "detached"
            else:
                branch = head
        elif line.startswith("# branch.ab "):
            parts = line[len("# branch.ab ") :].split()
            for part in parts:
                if part.startswith("+"):
                    try:
                        ahead = int(part[1:])
                    except ValueError:
                        pass
                elif part.startswith("-"):
                    try:
                        behind = abs(int(part))
                    except ValueError:
                        pass
        elif line.startswith(("1 ", "2 ")):
            # 1 <XY> <sub> <mH> <mI> <mW> <hH> <hI> <path>
            # 2 <XY> <sub> <mH> <mI> <mW> <hH> <hI> <X><score> <path>\t<origPath>
            fields = line.split(" ", 8 if line.startswith("1 ") else 9)
            xy = fields[1] if len(fields) > 1 else ".."
            raw_path = fields[-1]
            path = raw_path.split("\t", 1)[0]
            index_status = xy[0] if len(xy) > 0 else "."
            worktree_status = xy[1] if len(xy) > 1 else "."
            if index_status != ".":
                staged += 1
            if worktree_status != ".":
                modified += 1
            total_changed += 1
            if len(files) < _MAX_FILES_PER_REPO:
                status_code = index_status if index_status != "." else worktree_status
                files.append({"path": path, "status": status_code})
        elif line.startswith("u "):
            conflicted += 1
            total_changed += 1
            fields = line.split(" ", 10)
            path = fields[-1]
            if len(files) < _MAX_FILES_PER_REPO:
                files.append({"path": path, "status": "U"})
        elif line.startswith("? "):
            path = line[2:]
            # Under `-uall`, only unregistered nested Git repos end with `/`.
            if path.endswith("/") or (
                len(path) >= 2 and path[0] == '"' and path.endswith('/"')
            ):
                continue
            untracked += 1
            total_changed += 1
            if len(files) < _MAX_FILES_PER_REPO:
                files.append({"path": path, "status": "?"})

    if detached and commit:
        branch = f"detached@{commit}"

    additions = 0
    deletions = 0
    if staged or modified:
        shortstat = _run_git(repo_root, ["diff", "--shortstat", "HEAD"])
        if shortstat is None:
            # Initial commit (no HEAD yet): sum cached + unstaged diff stats.
            a1, d1 = _parse_shortstat(
                _run_git(repo_root, ["diff", "--shortstat", "--cached"])
            )
            a2, d2 = _parse_shortstat(_run_git(repo_root, ["diff", "--shortstat"]))
            additions, deletions = a1 + a2, d1 + d2
        else:
            additions, deletions = _parse_shortstat(shortstat)

    clean = total_changed == 0

    from suzent.core.git_pr_status import get_pr_status_nonblocking
    from suzent.core.worktree_manager import (
        is_branch_merged_locally,
        resolve_main_repo_root,
    )

    main_repo = resolve_main_repo_root(repo_root)
    is_worktree = main_repo is not None
    display_name = (
        main_repo.name
        if is_worktree and main_repo and main_repo.name
        else (name or repo_root.name or str(repo_root))
    )
    worktree_slug = repo_root.name if is_worktree else None

    pr_info = get_pr_status_nonblocking(
        repo_root,
        branch,
        detached=detached,
        head_sha=full_oid,
        chat_id=chat_id,
        force_refresh=force_pr_refresh,
    )

    merged = False
    if not detached and full_oid:
        if (
            pr_info
            and pr_info.get("state") == "MERGED"
            and pr_info.get("head_sha") == full_oid
        ):
            merged = True
        elif is_worktree:
            merged = is_branch_merged_locally(
                repo_root,
                head_sha=full_oid,
                branch=branch,
                base_commit=worktree_base_commit,
            )

    public_pr = _public_pr_dict(pr_info) if pr_info else None
    pr_fetched_at = float(pr_info.get("_fetched_at") or 0.0) if pr_info else 0.0

    result: dict[str, Any] = {
        "name": display_name,
        "path": str(repo_root),
        "primary": primary,
        "branch": branch,
        "commit": commit,
        "detached": detached,
        "ahead": ahead,
        "behind": behind,
        "staged": staged,
        "modified": modified,
        "untracked": untracked,
        "conflicted": conflicted,
        "additions": additions,
        "deletions": deletions,
        "clean": clean,
        "total_changed": total_changed,
        "files": files,
        "is_worktree": is_worktree,
        "worktree_slug": worktree_slug,
        "main_repo_path": str(main_repo) if main_repo else None,
        "merged": merged,
        "pr": public_pr,
    }
    if _include_pr_meta:
        result["_pr_fetched_at"] = pr_fetched_at
    return result


def get_chat_git_status(
    chat_id: str | None,
    *,
    cwd: str | None = None,
    custom_volumes: list[str] | None = None,
    force_pr_refresh: bool = False,
) -> dict[str, Any]:
    """Return multi-repository Git status and linked PRs for a chat session."""
    from suzent.core.git_pr_status import (
        _should_skip_branch,
        get_pr_by_number_nonblocking,
        get_repo_github_identity,
    )

    worktree_base_commit: str | None = None
    linked_prs_cfg: list[Any] = []
    linked_worktrees_cfg: list[str] = []
    if chat_id:
        try:
            from suzent.database import get_database

            chat = get_database().get_chat(
                chat_id, include_agent_state=False, copy_messages=False
            )
            if chat and isinstance(chat.config, dict):
                worktree_base_commit = chat.config.get("worktree_base_commit")
                if isinstance(chat.config.get("linked_prs"), list):
                    linked_prs_cfg = list(chat.config["linked_prs"])
                if isinstance(chat.config.get("linked_worktrees"), list):
                    linked_worktrees_cfg = [
                        p
                        for p in chat.config["linked_worktrees"]
                        if isinstance(p, str) and p.strip()
                    ]
        except Exception:
            pass

    discovered = discover_chat_git_repositories(
        chat_id,
        cwd=cwd,
        custom_volumes=custom_volumes,
        linked_worktrees=linked_worktrees_cfg,
    )
    repositories: list[dict[str, Any]] = []
    repo_pr_freshness: list[float] = []
    for item in discovered:
        inspected = inspect_git_repository(
            item["root"],
            primary=bool(item["primary"]),
            name=str(item["name"]),
            chat_id=chat_id,
            force_pr_refresh=force_pr_refresh,
            worktree_base_commit=worktree_base_commit if item["primary"] else None,
            _include_pr_meta=True,
        )
        if inspected is not None:
            repo_pr_freshness.append(float(inspected.pop("_pr_fetched_at", 0.0)))
            repositories.append(inspected)

    pull_requests_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    pr_freshness_by_key: dict[tuple[str, int], float] = {}
    pull_request_order: list[tuple[str, int]] = []

    def _register_pr(pr: dict[str, Any], fetched_at: float) -> None:
        key = _pr_identity_key(pr)
        existing = pull_requests_by_key.get(key)
        if existing is None:
            pull_requests_by_key[key] = pr
            pr_freshness_by_key[key] = fetched_at
            pull_request_order.append(key)
            return
        existing_has_state = bool(existing.get("state"))
        candidate_has_state = bool(pr.get("state"))
        existing_ts = pr_freshness_by_key.get(key, 0.0)
        if (not existing_has_state and candidate_has_state) or (
            candidate_has_state and fetched_at > existing_ts
        ):
            pull_requests_by_key[key] = pr
            pr_freshness_by_key[key] = fetched_at

    for repo_info, fetched_at in zip(repositories, repo_pr_freshness, strict=False):
        repo_pr = repo_info.get("pr")
        if isinstance(repo_pr, dict) and repo_pr.get("number"):
            _register_pr(repo_pr, fetched_at)

    for entry in linked_prs_cfg:
        if not isinstance(entry, dict):
            continue
        owner = str(entry.get("owner") or "").strip()
        repo_name = str(entry.get("repo") or "").strip()
        number = entry.get("number")
        if not owner or not repo_name or not isinstance(number, int) or number <= 0:
            continue
        url = str(
            entry.get("url") or f"https://github.com/{owner}/{repo_name}/pull/{number}"
        )
        hydrated = get_pr_by_number_nonblocking(
            owner,
            repo_name,
            number,
            chat_id=chat_id,
            force_refresh=force_pr_refresh,
        )
        if hydrated is not None:
            public_linked = _public_pr_dict(hydrated)
            linked_fetched_at = float(hydrated.get("_fetched_at") or 0.0)
        else:
            public_linked = _public_pr_dict(
                {
                    "number": number,
                    "title": "",
                    "state": "",
                    "is_draft": False,
                    "url": url,
                    "owner": owner,
                    "repo": repo_name,
                    "head_branch": str(entry.get("branch") or ""),
                }
            )
            linked_fetched_at = 0.0
        _register_pr(public_linked, linked_fetched_at)

    pull_requests = [pull_requests_by_key[key] for key in pull_request_order]

    # Propagate the freshest reconciled PR data back to repository cards, and
    # attach matching linked PRs only when both GitHub repo identity and branch match.
    for repo_info in repositories:
        repo_pr = repo_info.get("pr")
        if isinstance(repo_pr, dict) and repo_pr.get("number"):
            key = _pr_identity_key(repo_pr)
            if key in pull_requests_by_key:
                repo_info["pr"] = pull_requests_by_key[key]
            continue
        branch = str(repo_info.get("branch") or "")
        if _should_skip_branch(branch, detached=bool(repo_info.get("detached"))):
            continue
        repo_identity = get_repo_github_identity(Path(repo_info["path"]))
        if repo_identity is None:
            continue
        for pr in pull_requests:
            pr_owner = str(pr.get("owner") or "").lower()
            pr_repo = str(pr.get("repo") or "").lower()
            if (
                pr_owner == repo_identity[0]
                and pr_repo == repo_identity[1]
                and pr.get("head_branch")
                and pr["head_branch"] == branch
            ):
                repo_info["pr"] = pr
                break

    return {"repositories": repositories, "pull_requests": pull_requests}
