from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from suzent.core import worktree_manager as wm


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def git_repo(tmp_path: Path, monkeypatch) -> Path:
    data_dir = tmp_path / "suzent-data"
    monkeypatch.setenv("SUZENT_DATA_DIR", str(data_dir))
    repo = tmp_path / "workspace" / "demo-repo"
    repo.mkdir(parents=True)
    _git("init", "-b", "main", cwd=repo)
    _git("config", "user.email", "test@example.com", cwd=repo)
    _git("config", "user.name", "Test User", cwd=repo)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "initial", cwd=repo)
    return repo


def test_create_and_remove_managed_worktree_under_data_dir(git_repo: Path) -> None:
    info, err = wm.create_worktree_sync(
        git_repo, slug="wt-abc12345", branch_prefix="suzent"
    )
    assert err is None and info is not None
    wt_path = Path(info.worktree_path)
    assert wt_path.exists()
    assert wm.is_worktree_managed_path(wt_path)
    assert info.branch == "suzent/wt-abc12345"
    assert wm.resolve_main_repo_root(wt_path) == git_repo.resolve()

    # Path stays compact for Windows MAX_PATH compatibility.
    rel = wt_path.relative_to(wm.get_worktrees_root())
    assert len(rel.parts) == 2
    assert len(str(rel)) < 60

    removed = wm.remove_worktree_sync(
        wt_path, repo_root=info.repo_root, branch=info.branch, delete_branch=True
    )
    assert removed is True
    assert not wt_path.exists()
    assert _git("branch", "--list", info.branch, cwd=git_repo) == ""


def test_safety_checks_clean_dirty_local_merge_and_squash_pr(git_repo: Path) -> None:
    info, err = wm.create_worktree_sync(
        git_repo, slug="wt-safety", branch_prefix="suzent"
    )
    assert err is None and info is not None
    wt_path = Path(info.worktree_path)

    # 1. Untouched -> safe
    s_clean = wm.inspect_worktree_safety(
        wt_path, base_commit=info.base_commit, branch=info.branch
    )
    assert s_clean.can_safe_remove is True
    assert s_clean.commits_ahead == 0

    # 2. Uncommitted change -> unsafe
    (wt_path / "draft.txt").write_text("wip\n", encoding="utf-8")
    s_dirty = wm.inspect_worktree_safety(
        wt_path, base_commit=info.base_commit, branch=info.branch
    )
    assert s_dirty.dirty is True
    assert s_dirty.can_safe_remove is False

    # 3. Unmerged commit -> unsafe
    _git("add", "draft.txt", cwd=wt_path)
    _git("commit", "-q", "-m", "feat: draft", cwd=wt_path)
    head_sha = _git("rev-parse", "HEAD", cwd=wt_path)
    s_committed = wm.inspect_worktree_safety(
        wt_path, base_commit=info.base_commit, branch=info.branch
    )
    assert s_committed.dirty is False
    assert s_committed.commits_ahead == 1
    assert s_committed.merged is False
    assert s_committed.can_safe_remove is False

    # 4. Squash-merged PR with matching head SHA -> safe!
    s_pr_merged = wm.inspect_worktree_safety(
        wt_path,
        base_commit=info.base_commit,
        branch=info.branch,
        pr_info={
            "number": 42,
            "state": "MERGED",
            "head_sha": head_sha,
            "url": "https://github.com/o/r/pull/42",
        },
    )
    assert s_pr_merged.merged_by_pr is True
    assert s_pr_merged.can_safe_remove is True

    # 5. Squash-merged PR with stale head SHA (new local commit after merge) -> unsafe!
    s_pr_stale = wm.inspect_worktree_safety(
        wt_path,
        base_commit=info.base_commit,
        branch=info.branch,
        pr_info={
            "number": 42,
            "state": "MERGED",
            "head_sha": "0" * 40,
            "url": "https://github.com/o/r/pull/42",
        },
    )
    assert s_pr_stale.merged_by_pr is False
    assert s_pr_stale.can_safe_remove is False

    # 6. Local merge into main -> merged_local=True, safe!
    _git("merge", "--no-ff", info.branch, "-m", "merge branch", cwd=git_repo)
    s_local_merged = wm.inspect_worktree_safety(
        wt_path, base_commit=info.base_commit, branch=info.branch
    )
    assert s_local_merged.merged_local is True
    assert s_local_merged.can_safe_remove is True

    wm.remove_worktree_sync(wt_path, repo_root=info.repo_root, branch=info.branch)


@pytest.mark.asyncio
async def test_sweep_reclaims_orphan_clean_and_preserves_dirty(
    git_repo: Path, tmp_path: Path, monkeypatch
) -> None:
    from suzent.database import ChatDatabase

    db = ChatDatabase(str(tmp_path / "test.db"))
    monkeypatch.setattr("suzent.database.get_database", lambda: db)
    monkeypatch.setattr(
        "suzent.core.stream_registry.is_background_streaming", lambda cid: False
    )

    clean_orphan, err1 = wm.create_worktree_sync(git_repo, slug="orphan-clean")
    dirty_orphan, err2 = wm.create_worktree_sync(git_repo, slug="orphan-dirty")
    archived_wt, err3 = wm.create_worktree_sync(git_repo, slug="chat-archived")
    active_wt, err4 = wm.create_worktree_sync(git_repo, slug="chat-active")
    assert not any((err1, err2, err3, err4))
    assert clean_orphan and dirty_orphan and archived_wt and active_wt

    # Dirty the orphan worktree so sweep must keep it.
    (Path(dirty_orphan.worktree_path) / "keep.txt").write_text(
        "keep\n", encoding="utf-8"
    )

    # Create DB records for archived and active chats.
    archived_id = db.create_chat(
        title="Archived",
        config={
            "isolation": "worktree",
            "worktree_path": archived_wt.worktree_path,
            "worktree_branch": archived_wt.branch,
            "worktree_repo_root": archived_wt.repo_root,
            "worktree_base_commit": archived_wt.base_commit,
        },
        working_directory=archived_wt.worktree_path,
    )
    db.update_chat(archived_id, archived=True)

    db.create_chat(
        title="Active",
        config={
            "isolation": "worktree",
            "worktree_path": active_wt.worktree_path,
            "worktree_branch": active_wt.branch,
            "worktree_repo_root": active_wt.repo_root,
            "worktree_base_commit": active_wt.base_commit,
        },
        working_directory=active_wt.worktree_path,
    )

    stats = await wm.sweep_stale_worktrees(
        now=datetime.now(timezone.utc), check_pr=False
    )
    assert stats["scanned"] == 4
    assert stats["removed"] == 2
    assert stats["kept"] == 2
    assert not Path(clean_orphan.worktree_path).exists()
    assert not Path(archived_wt.worktree_path).exists()
    assert Path(dirty_orphan.worktree_path).exists()
    assert Path(active_wt.worktree_path).exists()

    # Fast-forward 8 days: the clean untouched active chat worktree is reclaimed.
    stats_later = await wm.sweep_stale_worktrees(
        now=datetime.now(timezone.utc) + timedelta(days=8), check_pr=False
    )
    assert stats_later["removed"] == 1
    assert not Path(active_wt.worktree_path).exists()

    # Clean up remaining dirty orphan
    wm.remove_worktree_sync(
        dirty_orphan.worktree_path,
        repo_root=dirty_orphan.repo_root,
        branch=dirty_orphan.branch,
    )


def test_detached_head_on_main_does_not_mask_unmerged_managed_branch(git_repo):
    """Detaching HEAD onto a newer main commit must not let an unmerged managed branch be deleted."""
    info, err = wm.create_worktree_sync(git_repo, slug="wt-detached")
    assert err is None and info is not None
    wt_path = Path(info.worktree_path)

    # 1. Commit work on the managed branch.
    (wt_path / "feature.txt").write_text("important unmerged work\n", encoding="utf-8")
    _git("add", "feature.txt", cwd=wt_path)
    _git("commit", "-m", "feat: unmerged work", cwd=wt_path)
    branch_sha = _git("rev-parse", f"refs/heads/{info.branch}", cwd=wt_path)

    # 2. Advance main and detach HEAD in the worktree at the newer main commit.
    (git_repo / "main_advance.txt").write_text("main moved\n", encoding="utf-8")
    _git("add", "main_advance.txt", cwd=git_repo)
    _git("commit", "-m", "chore: advance main", cwd=git_repo)
    new_main_sha = _git("rev-parse", "main", cwd=git_repo)
    _git("checkout", "--detach", new_main_sha, cwd=wt_path)

    # Managed branch is still unmerged -> MUST NOT be safe to remove.
    safety = wm.inspect_worktree_safety(
        wt_path, base_commit=info.base_commit, branch=info.branch
    )
    assert safety.commits_ahead >= 1
    assert safety.merged_local is False
    assert safety.merged_by_pr is False
    assert safety.can_safe_remove is False

    # Once PR confirms the managed branch SHA itself was squash-merged, both HEAD
    # (on main) and the managed branch are accounted for -> safe to remove.
    safety_pr_merged = wm.inspect_worktree_safety(
        wt_path,
        base_commit=info.base_commit,
        branch=info.branch,
        pr_info={"state": "MERGED", "head_sha": branch_sha},
    )
    assert safety_pr_merged.merged_by_pr is True
    assert safety_pr_merged.can_safe_remove is True

    wm.remove_worktree_sync(
        info.worktree_path, repo_root=info.repo_root, branch=info.branch
    )
