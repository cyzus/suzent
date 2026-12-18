from __future__ import annotations

import threading
import time
from pathlib import Path

_CACHE_TTL_SECONDS = 5.0
_CACHE_MAX_ENTRIES = 64

# Maps resolved common_dir -> (expires_at, worktrees_dir_mtime_ns, worktree_roots)
_WORKTREE_CACHE: dict[Path, tuple[float, int, frozenset[Path]]] = {}
_WORKTREE_CACHE_LOCK = threading.Lock()


def clear_worktree_cache() -> None:
    """Clear the cached same-repository worktree listings (used by tests)."""
    with _WORKTREE_CACHE_LOCK:
        _WORKTREE_CACHE.clear()


def _parse_gitdir_pointer(git_file: Path) -> Path | None:
    """Parse a `.git` file containing `gitdir: <path>` into a resolved Path."""
    try:
        text = git_file.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if ":" not in text:
        return None
    prefix, value = text.split(":", 1)
    if prefix.strip().lower() != "gitdir":
        return None
    raw = value.strip()
    if not raw:
        return None
    target = Path(raw)
    try:
        return (
            target.resolve()
            if target.is_absolute()
            else (git_file.parent / target).resolve()
        )
    except OSError:
        return None


def _resolve_commondir(worktree_admin_dir: Path) -> Path | None:
    """Resolve `<worktree_admin_dir>/commondir` into a canonical Path."""
    try:
        raw = (worktree_admin_dir / "commondir").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw:
        return None
    target = Path(raw)
    try:
        return (
            target.resolve()
            if target.is_absolute()
            else (worktree_admin_dir / target).resolve()
        )
    except OSError:
        return None


def _scan_verified_worktrees(common_dir: Path) -> frozenset[Path]:
    """Return active linked worktree roots bidirectionally registered under common_dir."""
    worktrees_dir = common_dir / "worktrees"
    if not worktrees_dir.is_dir():
        return frozenset()

    resolved_common = common_dir.resolve()
    roots: set[Path] = set()
    try:
        entries = list(worktrees_dir.iterdir())
    except OSError:
        return frozenset()

    for admin_dir in entries:
        if not admin_dir.is_dir():
            continue
        gitdir_record = admin_dir / "gitdir"
        if not gitdir_record.is_file():
            continue
        try:
            recorded = gitdir_record.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not recorded:
            continue

        wt_git_file = Path(recorded)
        try:
            wt_git_file = (
                wt_git_file.resolve()
                if wt_git_file.is_absolute()
                else (admin_dir / wt_git_file).resolve()
            )
        except OSError:
            continue

        if wt_git_file.name != ".git" or not wt_git_file.is_file():
            continue

        # Bidirectional verification: the linked worktree's `.git` pointer must
        # resolve back to this exact admin directory, and `commondir` must point
        # to the workspace's git common dir. This prevents an untrusted external
        # directory from forging a `.git` file to join the workspace.
        back_pointer = _parse_gitdir_pointer(wt_git_file)
        if back_pointer != admin_dir.resolve():
            continue
        if _resolve_commondir(admin_dir) != resolved_common:
            continue

        roots.add(wt_git_file.parent.resolve())

    return frozenset(roots)


def list_same_repo_worktrees(workspace: Path) -> frozenset[Path]:
    """Return verified active linked worktrees for a main-checkout workspace.

    Only applies when ``workspace`` itself is the main repository checkout
    (i.e. ``<workspace>/.git`` is a directory). A chat scoped to a linked
    worktree (such as an isolated sub-agent) or a subdirectory is intentionally
    not broadened to other worktrees or the main checkout.
    """
    try:
        resolved_workspace = workspace.resolve()
    except OSError:
        return frozenset()

    common_dir = resolved_workspace / ".git"
    if not common_dir.is_dir():
        return frozenset()
    common_dir = common_dir.resolve()

    worktrees_dir = common_dir / "worktrees"
    try:
        mtime_ns = worktrees_dir.stat().st_mtime_ns
    except OSError:
        return frozenset()

    now = time.monotonic()
    with _WORKTREE_CACHE_LOCK:
        cached = _WORKTREE_CACHE.get(common_dir)
        if cached is not None:
            expires_at, cached_mtime_ns, cached_roots = cached
            if now < expires_at and cached_mtime_ns == mtime_ns:
                return cached_roots

    roots = _scan_verified_worktrees(common_dir)
    with _WORKTREE_CACHE_LOCK:
        if len(_WORKTREE_CACHE) >= _CACHE_MAX_ENTRIES:
            _WORKTREE_CACHE.clear()
        _WORKTREE_CACHE[common_dir] = (now + _CACHE_TTL_SECONDS, mtime_ns, roots)
    return roots


def is_same_repo_worktree_path(target_path: Path, workspace: Path) -> bool:
    """Return True if ``target_path`` lives inside an active same-repo worktree."""
    try:
        resolved_target = target_path.resolve()
    except OSError:
        return False

    for worktree_root in list_same_repo_worktrees(workspace):
        try:
            rel = resolved_target.relative_to(worktree_root)
        except ValueError:
            continue
        # Never auto-allow modifying the `.git` pointer file or `.git` metadata.
        if ".git" in rel.parts:
            return False
        return True
    return False
