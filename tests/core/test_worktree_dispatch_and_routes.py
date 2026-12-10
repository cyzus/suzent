from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from suzent.core import worktree_manager as wm
from suzent.core.focal_agent import FOCAL_CHAT_ID
from suzent.database import ChatDatabase
from suzent.routes.project_routes import _project_to_dict
from suzent.tools.focal.dispatch import FocalDispatchTool


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _make_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git("init", "-b", "main", cwd=path)
    _git("config", "user.email", "test@example.com", cwd=path)
    _git("config", "user.name", "Test User", cwd=path)
    (path / "README.md").write_text("hello\n", encoding="utf-8")
    _git("add", ".", cwd=path)
    _git("commit", "-q", "-m", "initial", cwd=path)
    return path


@pytest.mark.asyncio
async def test_agent_dispatch_new_session_with_worktree_isolation(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("SUZENT_DATA_DIR", str(tmp_path / "suzent-data"))
    repo = _make_git_repo(tmp_path / "my-repo")
    db = ChatDatabase(str(tmp_path / "test.db"))
    monkeypatch.setattr("suzent.database.get_database", lambda: db)
    monkeypatch.setattr("suzent.tools.focal.dispatch.get_database", lambda: db)
    monkeypatch.setattr(
        "suzent.core.agent_inbox.enqueue_agent_message",
        lambda **kwargs: ({"message_id": "msg-1", "status": "queued"}, True),
    )

    db.create_chat(title="Regent", config={"platform": "focal"}, chat_id=FOCAL_CHAT_ID)
    project_id = db.create_project(name="My Repo", slug="my-repo")
    db.update_project(project_id, working_directory=str(repo))

    # Project serialization flags isGitRepo=True for git repo and False otherwise.
    refreshed_project = db.get_project(project_id)
    assert _project_to_dict(refreshed_project, 0)["isGitRepo"] is True
    plain_dir = tmp_path / "plain-notes"
    plain_dir.mkdir()
    plain_project_id = db.create_project(name="Notes", slug="notes")
    db.update_project(plain_project_id, working_directory=str(plain_dir))
    assert _project_to_dict(db.get_project(plain_project_id), 0)["isGitRepo"] is False

    ctx = SimpleNamespace(
        deps=SimpleNamespace(chat_id=FOCAL_CHAT_ID, turn_start_index=None),
        messages=[],
    )
    tool = FocalDispatchTool()

    # Reject isolation='worktree' when targeting an existing session.
    bad = await tool.forward(
        ctx,
        agent_id="existing-chat",
        message="do work",
        isolation="worktree",
        include_user_message=False,
    )
    assert not bad.success

    # Create a new session with worktree isolation.
    res = await tool.forward(
        ctx,
        agent_id="new",
        project_id=refreshed_project.slug,
        title="Isolated Fix",
        message="Implement fix in worktree",
        isolation="worktree",
        include_user_message=False,
    )
    assert res.success, res.message
    meta = res.metadata
    assert meta["isolation"] == "worktree"
    wt_path = Path(meta["worktree_path"])
    assert wt_path.exists()
    assert wm.is_worktree_managed_path(wt_path)

    chat = db.get_chat(meta["agent_id"], include_agent_state=False, copy_messages=False)
    assert chat is not None
    assert chat.working_directory == str(wt_path)
    assert chat.config["worktree_branch"] == meta["worktree_branch"]
    assert chat.config["worktree_repo_root"] == str(repo.resolve())

    # Clean up created worktree.
    wm.remove_worktree_sync(
        wt_path, repo_root=str(repo), branch=meta["worktree_branch"]
    )


@pytest.mark.asyncio
async def test_dispatch_worktree_uses_async_create_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    """FocalDispatchTool must await create_worktree off the event loop (not call sync directly)."""
    monkeypatch.setenv("SUZENT_DATA_DIR", str(tmp_path / "suzent-data"))
    repo = _make_git_repo(tmp_path / "async-repo")
    db = ChatDatabase(str(tmp_path / "test.db"))
    monkeypatch.setattr("suzent.database.get_database", lambda: db)
    monkeypatch.setattr("suzent.tools.focal.dispatch.get_database", lambda: db)
    monkeypatch.setattr(
        "suzent.core.agent_inbox.enqueue_agent_message",
        lambda **kwargs: ({"message_id": "msg-2", "status": "queued"}, True),
    )

    db.create_chat(title="Regent", config={"platform": "focal"}, chat_id=FOCAL_CHAT_ID)
    project_id = db.create_project(name="Async Repo", slug="async-repo")
    db.update_project(project_id, working_directory=str(repo))

    called_async = False
    real_create_worktree = wm.create_worktree

    async def tracked_create_worktree(*args, **kwargs):
        nonlocal called_async
        called_async = True
        return await real_create_worktree(*args, **kwargs)

    monkeypatch.setattr(wm, "create_worktree", tracked_create_worktree)

    ctx = SimpleNamespace(
        deps=SimpleNamespace(chat_id=FOCAL_CHAT_ID, turn_start_index=None),
        messages=[],
    )
    res = await FocalDispatchTool().forward(
        ctx,
        agent_id="new",
        project_id="async-repo",
        title="Async Dispatch WT",
        message="Work in worktree",
        isolation="worktree",
        include_user_message=False,
    )
    assert res.success, res.message
    assert called_async is True

    wm.remove_worktree_sync(
        res.metadata["worktree_path"],
        repo_root=str(repo),
        branch=res.metadata["worktree_branch"],
    )


@pytest.mark.asyncio
async def test_cleanup_clears_acp_cwd_override(tmp_path: Path, monkeypatch) -> None:
    """Reclaiming an ACP worktree chat must also clear config['acp_cwd'] so reopening works."""
    monkeypatch.setenv("SUZENT_DATA_DIR", str(tmp_path / "suzent-data"))
    repo = _make_git_repo(tmp_path / "acp-repo")
    db = ChatDatabase(str(tmp_path / "test.db"))
    monkeypatch.setattr("suzent.database.get_database", lambda: db)

    wt_info, err = wm.create_worktree_sync(repo, slug="wt-acp-clean")
    assert err is None and wt_info is not None

    chat_id = db.create_chat(
        title="ACP Isolated",
        working_directory=wt_info.worktree_path,
        config={
            "runtime": "acp",
            "acp_agent_id": "codex",
            "acp_cwd": wt_info.worktree_path,
            "cwd": wt_info.worktree_path,
            "isolation": "worktree",
            "worktree_path": wt_info.worktree_path,
            "worktree_branch": wt_info.branch,
            "worktree_repo_root": wt_info.repo_root,
            "worktree_base_commit": wt_info.base_commit,
        },
    )

    result = await wm.cleanup_chat_worktree_if_safe(
        chat_id, reason="archive", check_pr=False
    )
    assert result["cleaned"] is True
    assert not Path(wt_info.worktree_path).exists()

    updated = db.get_chat(chat_id, include_agent_state=False, copy_messages=False)
    assert updated is not None
    assert updated.working_directory is None
    assert "worktree_path" not in updated.config
    assert "cwd" not in updated.config
    assert "acp_cwd" not in updated.config
    assert "worktree_cleaned_at" in updated.config
