"""Unified Git worktree lifecycle management for chats, Regent dispatch, and sub-agents.

All Suzent-managed worktrees live under ``<SUZENT_DATA_DIR>/worktrees/<repo_key>/<slug>``
so they never pollute repository working trees (or `.git/`), stay short enough for
Windows MAX_PATH limits, and can be safely audited and auto-reclaimed without
touching user-created or external tool worktrees.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from suzent.config.paths import get_data_dir
from suzent.logger import get_logger

logger = get_logger(__name__)

_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_MERGED_IDLE_TTL = timedelta(hours=24)
_CLEAN_EMPTY_IDLE_TTL = timedelta(days=7)
_SWEEP_STARTUP_DELAY_SECONDS = 60.0
_SWEEP_INTERVAL_SECONDS = 24 * 60 * 60.0

WORKTREE_CONFIG_KEYS = (
    "isolation",
    "worktree_path",
    "worktree_branch",
    "worktree_repo_root",
    "worktree_base_commit",
    "worktree_created_at",
    "worktree_cleaned_at",
)


@dataclass(frozen=True)
class WorktreeInfo:
    repo_root: str
    worktree_path: str
    branch: str
    base_commit: str
    created_at: str


@dataclass(frozen=True)
class WorktreeSafety:
    exists: bool
    dirty: bool
    head_sha: str
    commits_ahead: int
    merged_local: bool
    merged_by_pr: bool
    pr: dict[str, Any] | None = None

    @property
    def merged(self) -> bool:
        return self.merged_local or self.merged_by_pr

    @property
    def can_safe_remove(self) -> bool:
        if not self.exists:
            return True
        if self.dirty:
            return False
        return self.commits_ahead == 0 or self.merged


def get_worktrees_root() -> Path:
    """Canonical root for all Suzent-managed git worktrees."""
    return (get_data_dir() / "worktrees").resolve()


def is_worktree_managed_path(path: Path | str | None) -> bool:
    """Return True if *path* lives inside Suzent's managed worktrees directory."""
    if not path:
        return False
    try:
        resolved = Path(path).expanduser().resolve()
        resolved.relative_to(get_worktrees_root())
        return True
    except (ValueError, OSError):
        return False


def _sanitize_component(raw: str, *, max_len: int, fallback: str) -> str:
    cleaned = _SAFE_SLUG_RE.sub("-", (raw or "").strip()).strip("-_")
    if not cleaned:
        cleaned = fallback
    return cleaned[:max_len].rstrip("-_") or fallback


def build_repo_key(git_root: Path) -> str:
    """Compact, collision-safe folder key for a git repository."""
    canonical = str(git_root.resolve()).replace("\\", "/").lower()
    digest = hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:6]
    name = _sanitize_component(git_root.name, max_len=20, fallback="repo")
    return f"{name}-{digest}"


def build_worktree_path(git_root: Path, slug: str) -> Path:
    """Compute a short, Windows-safe managed worktree path."""
    repo_key = build_repo_key(git_root)
    safe_slug = _sanitize_component(
        slug, max_len=24, fallback=f"wt-{uuid.uuid4().hex[:6]}"
    )
    return get_worktrees_root() / repo_key / safe_slug


def _run_git_sync(
    args: list[str], *, cwd: Path | str, timeout: float = 15.0
) -> subprocess.CompletedProcess[str] | None:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        return subprocess.run(
            ["git", *args],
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
        logger.debug(f"git {' '.join(args)} failed in {cwd}: {exc}")
        return None


def _git_output_sync(
    *args: str, cwd: Path | str, timeout: float = 5.0
) -> Optional[str]:
    completed = _run_git_sync(["--no-optional-locks", *args], cwd=cwd, timeout=timeout)
    if completed is None or completed.returncode != 0:
        return None
    return completed.stdout.strip()


def resolve_git_root_sync(
    target_path: str | Path,
) -> tuple[Optional[Path], Optional[str]]:
    """Validate *target_path* is inside a git repo with at least one commit."""
    path = Path(target_path).expanduser()
    if not path.exists():
        return None, f"Directory does not exist: {target_path}"

    top = _run_git_sync(["rev-parse", "--show-toplevel"], cwd=path)
    if top is None or top.returncode != 0:
        stderr = top.stderr.strip() if top else "git command failed"
        return None, f"Target path is not a git repository: {stderr}"

    git_root = Path(top.stdout.strip()).resolve()
    head = _run_git_sync(["rev-parse", "HEAD"], cwd=git_root)
    if head is None or head.returncode != 0:
        return None, "Repository has no commits — cannot create worktree"
    return git_root, None


def create_worktree_sync(
    target_path: str | Path,
    *,
    slug: Optional[str] = None,
    branch_prefix: str = "suzent",
) -> tuple[Optional[WorktreeInfo], Optional[str]]:
    """Create a fresh git worktree under ``~/.suzent/worktrees/<repo_key>/<slug>``."""
    git_root, err = resolve_git_root_sync(target_path)
    if err or git_root is None:
        return None, err or "Invalid git repository"

    base_commit = _git_output_sync("rev-parse", "HEAD", cwd=git_root)
    if not base_commit:
        return None, "Repository has no commits — cannot create worktree"

    raw_slug = slug or f"wt-{uuid.uuid4().hex[:8]}"
    safe_slug = _sanitize_component(
        raw_slug, max_len=24, fallback=f"wt-{uuid.uuid4().hex[:8]}"
    )
    prefix = _sanitize_component(branch_prefix, max_len=16, fallback="suzent")
    worktree_dir = build_worktree_path(git_root, safe_slug)
    branch_name = f"{prefix}/{safe_slug}"

    # Avoid collision if a worktree dir or branch with the exact slug already exists.
    if worktree_dir.exists() or _git_output_sync(
        "show-ref", "--verify", f"refs/heads/{branch_name}", cwd=git_root
    ):
        suffix = uuid.uuid4().hex[:4]
        safe_slug = f"{safe_slug[:19]}-{suffix}"
        worktree_dir = build_worktree_path(git_root, safe_slug)
        branch_name = f"{prefix}/{safe_slug}"

    worktree_dir.parent.mkdir(parents=True, exist_ok=True)
    completed = _run_git_sync(
        ["worktree", "add", "-b", branch_name, str(worktree_dir)],
        cwd=git_root,
        timeout=30.0,
    )
    if completed is None or completed.returncode != 0:
        stderr = completed.stderr.strip() if completed else "git worktree add failed"
        return None, f"git worktree add failed: {stderr}"

    created_at = datetime.now(timezone.utc).isoformat()
    info = WorktreeInfo(
        repo_root=str(git_root),
        worktree_path=str(worktree_dir),
        branch=branch_name,
        base_commit=base_commit,
        created_at=created_at,
    )
    logger.info(
        f"Created managed worktree {info.worktree_path} on branch {info.branch} "
        f"(base {info.base_commit[:7]})"
    )
    return info, None


async def create_worktree(
    target_path: str | Path,
    *,
    slug: Optional[str] = None,
    branch_prefix: str = "suzent",
) -> tuple[Optional[WorktreeInfo], Optional[str]]:
    """Async wrapper around :func:`create_worktree_sync`."""
    return await asyncio.to_thread(
        create_worktree_sync,
        target_path,
        slug=slug,
        branch_prefix=branch_prefix,
    )


def resolve_main_repo_root(worktree_path: Path | str) -> Optional[Path]:
    """Return the main checkout root for a linked worktree, or None if not a worktree."""
    path = Path(worktree_path)
    if not path.exists():
        return None
    git_dir = _git_output_sync("rev-parse", "--git-dir", cwd=path)
    common_dir = _git_output_sync("rev-parse", "--git-common-dir", cwd=path)
    if not git_dir or not common_dir:
        return None
    resolved_git = (
        (path / git_dir).resolve()
        if not Path(git_dir).is_absolute()
        else Path(git_dir).resolve()
    )
    resolved_common = (
        (path / common_dir).resolve()
        if not Path(common_dir).is_absolute()
        else Path(common_dir).resolve()
    )
    if resolved_git == resolved_common:
        return None
    if resolved_common.name == ".git":
        return resolved_common.parent
    return resolved_common.parent


def _resolve_default_target_ref(repo_path: Path) -> Optional[str]:
    """Pick the best local/remote default branch ref for merge comparison."""
    symbolic = _git_output_sync(
        "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=repo_path
    )
    if symbolic:
        return symbolic
    for candidate in ("origin/main", "origin/master", "main", "master"):
        if _git_output_sync(
            "rev-parse", "--verify", "--quiet", candidate, cwd=repo_path
        ):
            return candidate
    return None


def is_branch_merged_locally(
    worktree_path: Path,
    *,
    head_sha: str,
    branch: Optional[str] = None,
    base_commit: Optional[str] = None,
) -> bool:
    """Return True if the worktree's commits are already merged into the default branch."""
    if not head_sha:
        return False
    target_ref = _resolve_default_target_ref(worktree_path)
    if not target_ref:
        return False
    # Never report merged when target_ref IS the branch itself.
    if branch and target_ref in {branch, f"origin/{branch}"}:
        return False
    # If HEAD has not moved past base_commit, commits_ahead == 0 handles it;
    # don't falsely claim an empty brand-new branch is "merged".
    if base_commit and head_sha == base_commit:
        return False

    ancestor = _run_git_sync(
        ["--no-optional-locks", "merge-base", "--is-ancestor", head_sha, target_ref],
        cwd=worktree_path,
        timeout=3.0,
    )
    if ancestor is not None and ancestor.returncode == 0:
        return True

    # Detect patch-equivalent cherry-pick / rebase merges when every commit has '-'.
    cherry = _git_output_sync("cherry", target_ref, head_sha, cwd=worktree_path)
    if cherry:
        lines = [line.strip() for line in cherry.splitlines() if line.strip()]
        if lines and all(line.startswith("-") for line in lines):
            return True
    return False


def inspect_worktree_safety(
    worktree_path: str | Path,
    *,
    base_commit: Optional[str] = None,
    branch: Optional[str] = None,
    pr_info: Optional[dict[str, Any]] = None,
) -> WorktreeSafety:
    """Assess whether a worktree has unmerged work or can be safely removed.

    Errs on the side of keeping: if git cannot inspect a live directory, it is
    treated as dirty so user work is never silently discarded.
    """
    path = Path(worktree_path)
    if not path.exists():
        return WorktreeSafety(
            exists=False,
            dirty=False,
            head_sha="",
            commits_ahead=0,
            merged_local=False,
            merged_by_pr=False,
            pr=pr_info,
        )

    status = _git_output_sync("status", "--porcelain", cwd=path)
    dirty = status is None or bool(status)
    head_sha = _git_output_sync("rev-parse", "HEAD", cwd=path) or ""

    # Collect every revision whose unmerged commits would be lost if we delete
    # this worktree and its managed branch (`git branch -D`).
    revisions: list[tuple[str, Optional[str]]] = [("HEAD", head_sha or None)]
    if branch:
        branch_ref = f"refs/heads/{branch}"
        branch_sha = _git_output_sync(
            "rev-parse", "--verify", "--quiet", branch_ref, cwd=path
        )
        if branch_sha:
            revisions.append((branch_ref, branch_sha))

    commits_ahead = 0
    unverified_ahead = False
    ahead_shas: list[str] = []

    if base_commit:
        for rev_ref, rev_sha in revisions:
            ahead_raw = _git_output_sync(
                "rev-list", "--count", f"{base_commit}..{rev_ref}", cwd=path
            )
            if ahead_raw is None:
                commits_ahead = max(commits_ahead, 1)
                unverified_ahead = True
            else:
                try:
                    count = int(ahead_raw)
                except ValueError:
                    commits_ahead = max(commits_ahead, 1)
                    unverified_ahead = True
                    continue
                commits_ahead = max(commits_ahead, count)
                if count > 0:
                    if rev_sha:
                        if rev_sha not in ahead_shas:
                            ahead_shas.append(rev_sha)
                    else:
                        unverified_ahead = True
    else:
        target_ref = _resolve_default_target_ref(path)
        if target_ref:
            for rev_ref, rev_sha in revisions:
                ahead_raw = _git_output_sync(
                    "rev-list", "--count", f"{target_ref}..{rev_ref}", cwd=path
                )
                if ahead_raw is None:
                    commits_ahead = max(commits_ahead, 1)
                    unverified_ahead = True
                else:
                    try:
                        count = int(ahead_raw)
                    except ValueError:
                        commits_ahead = max(commits_ahead, 1)
                        unverified_ahead = True
                        continue
                    commits_ahead = max(commits_ahead, count)
                    if count > 0:
                        if rev_sha:
                            if rev_sha not in ahead_shas:
                                ahead_shas.append(rev_sha)
                        else:
                            unverified_ahead = True
        else:
            commits_ahead = 1
            unverified_ahead = True

    def _is_sha_merged_by_pr(sha: str) -> bool:
        return bool(
            pr_info
            and pr_info.get("state") == "MERGED"
            and sha
            and pr_info.get("head_sha") == sha
        )

    if unverified_ahead:
        merged_local = False
        merged_by_pr = False
    elif ahead_shas:
        local_results = [
            is_branch_merged_locally(
                path, head_sha=sha, branch=branch, base_commit=base_commit
            )
            for sha in ahead_shas
        ]
        pr_results = [_is_sha_merged_by_pr(sha) for sha in ahead_shas]
        all_merged_local = all(local_results)
        all_merged = all(loc or pr for loc, pr in zip(local_results, pr_results))
        merged_local = all_merged_local
        merged_by_pr = all_merged and any(pr_results)
    else:
        # No revision has commits ahead of base/default.
        merged_local = is_branch_merged_locally(
            path, head_sha=head_sha, branch=branch, base_commit=base_commit
        )
        merged_by_pr = _is_sha_merged_by_pr(head_sha)

    return WorktreeSafety(
        exists=True,
        dirty=dirty,
        head_sha=head_sha,
        commits_ahead=commits_ahead,
        merged_local=merged_local,
        merged_by_pr=merged_by_pr,
        pr=pr_info,
    )


def _derive_repo_root_for_removal(
    worktree_path: Path, repo_root: Optional[str]
) -> Optional[Path]:
    if repo_root:
        candidate = Path(repo_root)
        if candidate.exists():
            return candidate
    if worktree_path.exists():
        resolved = resolve_main_repo_root(worktree_path)
        if resolved and resolved.exists():
            return resolved
    # Legacy fallback for `<repo>/.git/worktrees-tmp/<slug>`
    try:
        if (
            worktree_path.parent.name == "worktrees-tmp"
            and worktree_path.parents[1].name == ".git"
        ):
            legacy_root = worktree_path.parents[2]
            if legacy_root.exists():
                return legacy_root
    except IndexError:
        pass
    return None


def _prune_empty_parent_dir(path: Path) -> None:
    """Remove empty `<repo_key>` directory inside managed worktrees root."""
    try:
        root = get_worktrees_root()
        parent = path.parent.resolve()
        if parent != root and parent.parent == root and parent.exists():
            if not any(parent.iterdir()):
                parent.rmdir()
    except OSError:
        pass


def remove_worktree_sync(
    worktree_path: str | Path,
    *,
    repo_root: Optional[str] = None,
    branch: Optional[str] = None,
    delete_branch: bool = True,
) -> bool:
    """Remove a worktree directory and optionally delete its local branch.

    Always runs git commands from ``repo_root`` (never the worktree itself) and
    retries briefly on Windows to tolerate transient file handle release delays.
    """
    path = Path(worktree_path)
    resolved_repo = _derive_repo_root_for_removal(path, repo_root)

    removed = not path.exists()
    if resolved_repo is not None:
        for attempt in range(3):
            completed = _run_git_sync(
                ["worktree", "remove", "--force", str(path)],
                cwd=resolved_repo,
                timeout=20.0,
            )
            if completed is not None and completed.returncode == 0:
                removed = True
                break
            if not path.exists():
                removed = True
                break
            if attempt < 2:
                time.sleep(0.2 * (attempt + 1))

        if not removed and path.exists() and is_worktree_managed_path(path):
            try:
                shutil.rmtree(path, ignore_errors=False)
                removed = True
            except OSError as exc:
                logger.warning(f"Fallback rmtree failed for worktree {path}: {exc}")

        _run_git_sync(["worktree", "prune"], cwd=resolved_repo, timeout=10.0)

        if delete_branch and branch:
            time.sleep(0.05)
            del_proc = _run_git_sync(
                ["branch", "-D", branch], cwd=resolved_repo, timeout=10.0
            )
            if del_proc is not None and del_proc.returncode == 0:
                logger.info(f"Deleted worktree branch {branch}")
    elif path.exists() and is_worktree_managed_path(path):
        try:
            shutil.rmtree(path, ignore_errors=False)
            removed = True
        except OSError as exc:
            logger.warning(f"Failed removing orphaned worktree directory {path}: {exc}")

    if removed:
        _prune_empty_parent_dir(path)
        logger.info(f"Removed worktree {path}")
    return removed


async def release_chat_handles(chat_id: str) -> None:
    """Close shell and ACP subprocesses for *chat_id* before deleting its worktree."""
    try:
        from suzent.tools.shell import cleanup_shell_session

        cleanup_shell_session(chat_id)
    except Exception as exc:
        logger.debug(f"Shell cleanup skipped for {chat_id}: {exc}")
    try:
        from suzent.acp import get_acp_manager

        await get_acp_manager().close(chat_id)
    except Exception as exc:
        logger.debug(f"ACP close skipped for {chat_id}: {exc}")


async def remove_worktree(
    worktree_path: str | Path,
    *,
    repo_root: Optional[str] = None,
    branch: Optional[str] = None,
    delete_branch: bool = True,
    chat_id: Optional[str] = None,
) -> bool:
    """Async worktree removal that releases chat handles first."""
    if chat_id:
        await release_chat_handles(chat_id)
    return await asyncio.to_thread(
        remove_worktree_sync,
        worktree_path,
        repo_root=repo_root,
        branch=branch,
        delete_branch=delete_branch,
    )


def _clear_chat_worktree_binding(chat_id: str) -> None:
    """Clear worktree working_directory so a kept chat falls back to its project dir."""
    try:
        from suzent.database import get_database

        db = get_database()
        chat = db.get_chat(chat_id, include_agent_state=False, copy_messages=False)
        if chat is None:
            return
        updated_config = dict(chat.config or {})
        worktree_targets = {
            p
            for p in (
                chat.working_directory,
                updated_config.get("worktree_path"),
            )
            if p
        }
        updated_config["worktree_cleaned_at"] = datetime.now(timezone.utc).isoformat()
        updated_config.pop("worktree_path", None)
        if updated_config.get("cwd") in worktree_targets or is_worktree_managed_path(
            updated_config.get("cwd")
        ):
            updated_config.pop("cwd", None)
        if updated_config.get(
            "acp_cwd"
        ) in worktree_targets or is_worktree_managed_path(
            updated_config.get("acp_cwd")
        ):
            updated_config.pop("acp_cwd", None)
        db.update_chat(chat_id, config=updated_config)
        # Reset working_directory column directly via SQLModel session.
        with db._session() as session:
            from suzent.database.models import ChatModel

            row = session.get(ChatModel, chat_id)
            if row is not None and is_worktree_managed_path(row.working_directory):
                row.working_directory = None
                session.add(row)
                session.commit()
    except Exception as exc:
        logger.warning(f"Could not clear worktree binding for chat {chat_id}: {exc}")


async def cleanup_chat_worktree_if_safe(
    chat_id: str,
    *,
    config: Optional[dict[str, Any]] = None,
    working_directory: Optional[str] = None,
    reason: str = "archive",
    chat_deleted: bool = False,
    check_pr: bool = True,
) -> dict[str, Any]:
    """Automatically reclaim a chat's managed worktree if it has no unmerged work."""
    cfg = dict(config or {})
    if not cfg and not working_directory and not chat_deleted:
        from suzent.database import get_database

        chat = await asyncio.to_thread(
            get_database().get_chat,
            chat_id,
            include_agent_state=False,
            copy_messages=False,
        )
        if chat is None:
            return {"cleaned": False, "reason": "not_found"}
        cfg = dict(chat.config or {})
        working_directory = chat.working_directory

    worktree_path = cfg.get("worktree_path") or (
        working_directory if is_worktree_managed_path(working_directory) else None
    )
    if not worktree_path or not is_worktree_managed_path(worktree_path):
        return {"cleaned": False, "reason": "not_managed_worktree"}

    branch = cfg.get("worktree_branch")
    repo_root = cfg.get("worktree_repo_root")
    base_commit = cfg.get("worktree_base_commit")

    def _inspect() -> WorktreeSafety:
        pr_info = None
        wt_path_obj = Path(worktree_path)
        if check_pr and branch and wt_path_obj.exists():
            from suzent.core.git_pr_status import fetch_pr_status_sync

            branch_sha = (
                _git_output_sync(
                    "rev-parse",
                    "--verify",
                    "--quiet",
                    f"refs/heads/{branch}",
                    cwd=wt_path_obj,
                )
                or _git_output_sync("rev-parse", "HEAD", cwd=wt_path_obj)
                or ""
            )
            pr_info = fetch_pr_status_sync(wt_path_obj, branch, head_sha=branch_sha)
        return inspect_worktree_safety(
            worktree_path,
            base_commit=base_commit,
            branch=branch,
            pr_info=pr_info,
        )

    safety = await asyncio.to_thread(_inspect)
    if not safety.can_safe_remove:
        logger.info(
            f"Preserving worktree {worktree_path} on {reason} for chat {chat_id}: "
            f"dirty={safety.dirty}, ahead={safety.commits_ahead}, merged={safety.merged}"
        )
        return {
            "cleaned": False,
            "reason": "has_unmerged_changes",
            "dirty": safety.dirty,
            "commits_ahead": safety.commits_ahead,
        }

    removed = await remove_worktree(
        worktree_path,
        repo_root=repo_root,
        branch=branch,
        delete_branch=True,
        chat_id=chat_id,
    )
    if removed and not chat_deleted:
        await asyncio.to_thread(_clear_chat_worktree_binding, chat_id)
    return {"cleaned": removed, "reason": "removed" if removed else "remove_failed"}


def _as_utc(value: Any) -> Optional[datetime]:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.astimezone().astimezone(timezone.utc)
    return value.astimezone(timezone.utc)


def _iter_managed_worktree_dirs() -> list[Path]:
    root = get_worktrees_root()
    if not root.exists():
        return []
    dirs: list[Path] = []
    for repo_dir in root.iterdir():
        if not repo_dir.is_dir():
            continue
        for wt_dir in repo_dir.iterdir():
            if wt_dir.is_dir():
                dirs.append(wt_dir)
    return dirs


def _normalize_path_key(path: str | Path | None) -> Optional[str]:
    if not path:
        return None
    try:
        return str(Path(path).expanduser().resolve()).replace("\\", "/").lower()
    except OSError:
        return str(path).replace("\\", "/").lower()


async def sweep_stale_worktrees(
    *,
    now: Optional[datetime] = None,
    check_pr: bool = True,
) -> dict[str, int]:
    """Reclaim orphan, archived, merged-idle (>=24h), and empty-idle (>=7d) worktrees.

    Strictly scoped to ``~/.suzent/worktrees/`` and never removes dirty or
    unmerged worktrees.
    """
    from suzent.core.stream_registry import is_background_streaming
    from suzent.database import get_database
    from suzent.database.models import ChatModel
    from sqlmodel import select

    current_time = now or datetime.now(timezone.utc)
    managed_dirs = await asyncio.to_thread(_iter_managed_worktree_dirs)
    if not managed_dirs:
        return {"scanned": 0, "removed": 0, "kept": 0}

    def _load_worktree_chats() -> dict[str, dict[str, Any]]:
        db = get_database()
        mapping: dict[str, dict[str, Any]] = {}
        with db._session() as session:
            rows = session.exec(
                select(
                    ChatModel.id,
                    ChatModel.archived,
                    ChatModel.updated_at,
                    ChatModel.working_directory,
                    ChatModel.config,
                )
            ).all()
            for chat_id, archived, updated_at, wd, cfg in rows:
                cfg_dict = cfg if isinstance(cfg, dict) else {}
                wt_raw = cfg_dict.get("worktree_path") or (
                    wd if is_worktree_managed_path(wd) else None
                )
                key = _normalize_path_key(wt_raw)
                if key:
                    mapping[key] = {
                        "chat_id": chat_id,
                        "archived": bool(archived),
                        "updated_at": _as_utc(updated_at),
                        "config": cfg_dict,
                        "working_directory": wd,
                    }
        return mapping

    chats_by_path = await asyncio.to_thread(_load_worktree_chats)
    removed_count = 0
    kept_count = 0

    for wt_dir in managed_dirs:
        key = _normalize_path_key(wt_dir)
        record = chats_by_path.get(key or "")

        if record is None:
            # Orphaned managed directory (chat was deleted or never recorded).
            def _inspect_orphan(p: Path) -> tuple[WorktreeSafety, Optional[str]]:
                branch = _git_output_sync("rev-parse", "--abbrev-ref", "HEAD", cwd=p)
                if branch == "HEAD":
                    branch = None
                pr_info = None
                if check_pr and branch:
                    from suzent.core.git_pr_status import fetch_pr_status_sync

                    head_sha = _git_output_sync("rev-parse", "HEAD", cwd=p) or ""
                    pr_info = fetch_pr_status_sync(p, branch, head_sha=head_sha)
                return inspect_worktree_safety(
                    p, branch=branch, pr_info=pr_info
                ), branch

            safety, branch = await asyncio.to_thread(_inspect_orphan, wt_dir)
            if safety.can_safe_remove:
                if await remove_worktree(wt_dir, branch=branch, delete_branch=True):
                    removed_count += 1
                else:
                    kept_count += 1
            else:
                kept_count += 1
            continue

        chat_id = record["chat_id"]
        if is_background_streaming(chat_id):
            kept_count += 1
            continue

        cfg = record["config"]
        updated_at = record["updated_at"]
        idle_for = (current_time - updated_at) if updated_at else timedelta(0)

        # Archived chats are eligible immediately; active chats wait for TTL.
        is_archived = record["archived"]
        eligible_for_merged = is_archived or idle_for >= _MERGED_IDLE_TTL
        eligible_for_empty = is_archived or idle_for >= _CLEAN_EMPTY_IDLE_TTL
        if not eligible_for_merged and not eligible_for_empty:
            kept_count += 1
            continue

        branch = cfg.get("worktree_branch")
        repo_root = cfg.get("worktree_repo_root")
        base_commit = cfg.get("worktree_base_commit")

        def _inspect_chat_wt() -> WorktreeSafety:
            pr_info = None
            if check_pr and branch and eligible_for_merged:
                from suzent.core.git_pr_status import fetch_pr_status_sync

                head_sha = _git_output_sync("rev-parse", "HEAD", cwd=wt_dir) or ""
                pr_info = fetch_pr_status_sync(wt_dir, branch, head_sha=head_sha)
            return inspect_worktree_safety(
                wt_dir,
                base_commit=base_commit,
                branch=branch,
                pr_info=pr_info,
            )

        safety = await asyncio.to_thread(_inspect_chat_wt)
        should_remove = not safety.dirty and (
            (safety.merged and eligible_for_merged)
            or (safety.commits_ahead == 0 and eligible_for_empty)
        )
        if should_remove:
            if await remove_worktree(
                wt_dir,
                repo_root=repo_root,
                branch=branch,
                delete_branch=True,
                chat_id=chat_id,
            ):
                await asyncio.to_thread(_clear_chat_worktree_binding, chat_id)
                removed_count += 1
            else:
                kept_count += 1
        else:
            kept_count += 1

    if removed_count:
        logger.info(
            f"Worktree sweep complete: scanned={len(managed_dirs)}, "
            f"removed={removed_count}, kept={kept_count}"
        )
    return {
        "scanned": len(managed_dirs),
        "removed": removed_count,
        "kept": kept_count,
    }


async def sweep_worktrees_periodically() -> None:
    """Background task: run an initial sweep after startup delay, then daily."""
    try:
        await asyncio.sleep(_SWEEP_STARTUP_DELAY_SECONDS)
        while True:
            try:
                await sweep_stale_worktrees()
            except Exception as exc:
                logger.warning(f"Periodic worktree sweep failed: {exc}")
            await asyncio.sleep(_SWEEP_INTERVAL_SECONDS)
    except asyncio.CancelledError:
        return
