from __future__ import annotations

import subprocess
from pathlib import Path

from suzent.core.git_status import (
    discover_chat_git_repositories,
    get_chat_git_status,
    inspect_git_repository,
)


def _init_git_repo(path: Path, branch: str = "main") -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-b", branch], cwd=path, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=path,
        check=True,
        capture_output=True,
    )


def test_inspect_git_repository_tracks_clean_and_dirty_states(tmp_path: Path) -> None:
    repo = tmp_path / "alpha"
    _init_git_repo(repo, branch="feat/status")
    tracked = repo / "hello.txt"
    tracked.write_text("line1\nline2\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "hello.txt"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True
    )

    clean = inspect_git_repository(repo, primary=True)
    assert clean is not None
    assert clean["name"] == "alpha"
    assert clean["branch"] == "feat/status"
    assert clean["primary"] is True
    assert clean["clean"] is True
    assert clean["total_changed"] == 0

    tracked.write_text("line1\nline2-modified\nline3\n", encoding="utf-8")
    (repo / "new_file.py").write_text("print(1)\n", encoding="utf-8")

    dirty = inspect_git_repository(repo, primary=True)
    assert dirty is not None
    assert dirty["clean"] is False
    assert dirty["modified"] == 1
    assert dirty["untracked"] == 1
    assert dirty["additions"] == 2
    assert dirty["deletions"] == 1
    assert dirty["total_changed"] == 2
    paths = {item["path"]: item["status"] for item in dirty["files"]}
    assert paths == {"hello.txt": "M", "new_file.py": "?"}

    # Stage hello.txt and modify it again so it has both staged and unstaged changes (MM).
    # total_changed must still count hello.txt only once.
    subprocess.run(
        ["git", "add", "hello.txt"], cwd=repo, check=True, capture_output=True
    )
    tracked.write_text(
        "line1\nline2-modified\nline3\nline4-unstaged\n", encoding="utf-8"
    )
    both_staged_and_modified = inspect_git_repository(repo, primary=True)
    assert both_staged_and_modified is not None
    assert both_staged_and_modified["staged"] == 1
    assert both_staged_and_modified["modified"] == 1
    assert both_staged_and_modified["untracked"] == 1
    assert both_staged_and_modified["total_changed"] == 2
    assert len(both_staged_and_modified["files"]) == 2


def test_multi_repo_discovery_deduplicates_and_orders_primary_first(
    tmp_path: Path, monkeypatch
) -> None:
    repo_primary = tmp_path / "repo-primary"
    repo_extra = tmp_path / "repo-extra"
    _init_git_repo(repo_primary, branch="main")
    _init_git_repo(repo_extra, branch="dev")

    (repo_primary / "a.txt").write_text("a\n", encoding="utf-8")
    (repo_extra / "b.txt").write_text("b\n", encoding="utf-8")

    project_dir = tmp_path / "sandbox_project"
    project_dir.mkdir(parents=True, exist_ok=True)
    subdir = repo_primary / "packages" / "core"
    subdir.mkdir(parents=True, exist_ok=True)

    from suzent.core.repository_context import RepositoryContextRoots

    fake_roots = RepositoryContextRoots(
        project_dir=project_dir,
        working_dir=subdir,
        repository_root=repo_primary,
        home_dir=tmp_path,
        asset_directories=(repo_extra, subdir, repo_primary),
    )
    monkeypatch.setattr(
        "suzent.core.git_status.resolve_repository_context",
        lambda chat_id, cwd=None, custom_volumes=None: fake_roots,
    )

    discovered = discover_chat_git_repositories("chat-1")
    assert len(discovered) == 2
    assert discovered[0]["name"] == "repo-primary"
    assert discovered[0]["primary"] is True
    assert discovered[1]["name"] == "repo-extra"
    assert discovered[1]["primary"] is False

    status = get_chat_git_status("chat-1")
    assert len(status["repositories"]) == 2
    assert status["repositories"][0]["name"] == "repo-primary"
    assert status["repositories"][0]["branch"] == "main"
    assert status["repositories"][0]["untracked"] == 1
    assert status["repositories"][1]["name"] == "repo-extra"
    assert status["repositories"][1]["branch"] == "dev"
    assert status["repositories"][1]["untracked"] == 1


def test_excludes_suzent_project_dir_and_subdirectories(
    tmp_path: Path, monkeypatch
) -> None:
    suzent_home = tmp_path / ".suzent"
    project_dir = suzent_home / "sandbox" / "projects" / "default"
    scratch_repo = project_dir / "scratch" / "cloned-repo"
    _init_git_repo(project_dir, branch="main")
    _init_git_repo(scratch_repo, branch="main")

    user_repo = tmp_path / "workspace" / "my-app"
    _init_git_repo(user_repo, branch="feat/ui")

    from suzent.core.repository_context import RepositoryContextRoots

    fake_roots = RepositoryContextRoots(
        project_dir=project_dir,
        working_dir=project_dir / "scratch",
        repository_root=project_dir,
        home_dir=tmp_path,
        asset_directories=(project_dir / "scratch", scratch_repo, user_repo),
    )
    monkeypatch.setattr(
        "suzent.core.git_status.resolve_repository_context",
        lambda chat_id, cwd=None, custom_volumes=None: fake_roots,
    )

    discovered = discover_chat_git_repositories("chat-1")
    assert [item["name"] for item in discovered] == ["my-app"]


def test_discovers_managed_worktree_under_suzent_data_dir(
    tmp_path: Path, monkeypatch
) -> None:
    suzent_home = tmp_path / ".suzent"
    monkeypatch.setenv("SUZENT_DATA_DIR", str(suzent_home))

    main_repo = tmp_path / "workspace" / "suzent"
    _init_git_repo(main_repo, branch="main")
    (main_repo / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=main_repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=main_repo, check=True, capture_output=True
    )

    from suzent.core.worktree_manager import create_worktree_sync, remove_worktree_sync

    wt_info, err = create_worktree_sync(main_repo, slug="wt-test123")
    assert err is None and wt_info is not None
    wt_root = Path(wt_info.worktree_path)

    project_dir = suzent_home / "sandbox" / "projects" / "suzent"
    project_dir.mkdir(parents=True, exist_ok=True)

    from suzent.core.repository_context import RepositoryContextRoots

    fake_roots = RepositoryContextRoots(
        project_dir=project_dir,
        working_dir=wt_root,
        repository_root=wt_root,
        home_dir=tmp_path,
        asset_directories=(wt_root,),
    )
    monkeypatch.setattr(
        "suzent.core.git_status.resolve_repository_context",
        lambda chat_id, cwd=None, custom_volumes=None: fake_roots,
    )
    monkeypatch.setattr(
        "suzent.core.git_pr_status.get_pr_status_nonblocking",
        lambda *args, **kwargs: None,
    )

    status = get_chat_git_status("chat-wt")
    assert len(status["repositories"]) == 1
    repo_status = status["repositories"][0]
    assert repo_status["is_worktree"] is True
    assert repo_status["name"] == "suzent"
    assert repo_status["worktree_slug"] == "wt-test123"
    assert repo_status["branch"] == "suzent/wt-test123"

    remove_worktree_sync(wt_root, repo_root=wt_info.repo_root, branch=wt_info.branch)


def test_ignores_untracked_nested_git_repo_like_vscode(tmp_path: Path) -> None:
    repo = tmp_path / "outer"
    _init_git_repo(repo, branch="main")
    (repo / "README.md").write_text("outer\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "README.md"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True
    )

    # An unregistered nested Git repo under `.tmp/` (e.g. pre-commit cache or scratch clone)
    # should not mark the outer repository dirty, matching VS Code's `-uall` parsing.
    nested = repo / ".tmp" / "scratch-clone"
    _init_git_repo(nested, branch="main")
    (nested / "inside.txt").write_text("nested\n", encoding="utf-8")

    # Also test a nested repo whose directory name contains spaces (quoted by git).
    spaced_nested = repo / ".tmp" / "spaced repo"
    _init_git_repo(spaced_nested, branch="main")
    (spaced_nested / "a.txt").write_text("a\n", encoding="utf-8")

    clean = inspect_git_repository(repo, primary=True)
    assert clean is not None
    assert clean["clean"] is True
    assert clean["untracked"] == 0
    assert clean["total_changed"] == 0
    assert clean["files"] == []

    # Real untracked files inside ordinary subdirectories must still be reported individually.
    notes_dir = repo / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    (notes_dir / "draft.md").write_text("hello\n", encoding="utf-8")

    dirty = inspect_git_repository(repo, primary=True)
    assert dirty is not None
    assert dirty["clean"] is False
    assert dirty["untracked"] == 1
    assert dirty["total_changed"] == 1
    assert dirty["files"] == [{"path": "notes/draft.md", "status": "?"}]


def test_chat_git_status_surfaces_linked_prs_and_manual_worktree_on_main(
    tmp_path: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    from suzent.core.repository_context import RepositoryContextRoots

    repo = tmp_path / "suzent"
    _init_git_repo(repo, branch="main")
    (repo / "README.md").write_text("main\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "README.md"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "initial"], cwd=repo, check=True, capture_output=True
    )

    manual_wt = tmp_path / "suzent-slab-snap"
    subprocess.run(
        ["git", "worktree", "add", "-b", "feat/assembly-slab-snap", str(manual_wt)],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    project_dir = tmp_path / "sandbox_project"
    project_dir.mkdir()
    fake_roots = RepositoryContextRoots(
        project_dir=project_dir,
        working_dir=repo,
        repository_root=repo,
        home_dir=tmp_path,
        asset_directories=(repo,),
    )
    monkeypatch.setattr(
        "suzent.core.git_status.resolve_repository_context",
        lambda chat_id, cwd=None, custom_volumes=None: fake_roots,
    )

    chat_cfg = {
        "linked_worktrees": [str(manual_wt)],
        "linked_prs": [
            {
                "owner": "cyzus",
                "repo": "suzent",
                "number": 1100,
                "url": "https://github.com/cyzus/suzent/pull/1100",
            }
        ],
    }

    class FakeDB:
        def get_chat(self, chat_id: str, **_kwargs):
            return SimpleNamespace(id=chat_id, config=chat_cfg)

    monkeypatch.setattr("suzent.database.get_database", lambda: FakeDB())
    monkeypatch.setattr(
        "suzent.core.git_pr_status.get_pr_status_nonblocking",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "suzent.core.git_pr_status.get_pr_by_number_nonblocking",
        lambda owner, repo_name, number, **kwargs: {
            "number": number,
            "title": "Upgrade assembly animation",
            "state": "OPEN",
            "is_draft": False,
            "url": f"https://github.com/{owner}/{repo_name}/pull/{number}",
            "head_branch": "feat/assembly-slab-snap",
            "owner": owner,
            "repo": repo_name,
            "review_status": "APPROVED",
            "merge_state": "CLEAN",
            "ci_status": "PASSING",
            "ci_passed": 12,
            "ci_failed": 0,
            "ci_pending": 0,
            "ci_total": 12,
        },
    )

    status = get_chat_git_status("chat-main-with-manual-wt")
    assert len(status["repositories"]) == 2
    assert status["repositories"][0]["branch"] == "main"
    assert status["repositories"][0]["primary"] is True
    assert status["repositories"][1]["branch"] == "feat/assembly-slab-snap"
    assert status["repositories"][1]["is_worktree"] is True
    assert status["repositories"][1]["pr"]["number"] == 1100
    assert len(status["pull_requests"]) == 1
    assert status["pull_requests"][0]["ci_passed"] == 12
    assert status["pull_requests"][0]["review_status"] == "APPROVED"

    # Once manual worktree is removed, main repo remains clean and PR #1100 stays listed.
    subprocess.run(
        ["git", "worktree", "remove", "--force", str(manual_wt)],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    after = get_chat_git_status("chat-main-with-manual-wt")
    assert len(after["repositories"]) == 1
    assert after["repositories"][0]["branch"] == "main"
    assert len(after["pull_requests"]) == 1
    assert after["pull_requests"][0]["number"] == 1100
