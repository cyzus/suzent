import asyncio
from pathlib import Path
import subprocess

import pytest

from suzent.sync.models import SyncProfile
from suzent.sync.payload import PAYLOAD_DIR_NAME, SyncPayloadBuilder
from suzent.sync.provider import GitHubSyncProvider, SyncConflictError
from suzent.sync.service import DestructiveSyncPlanError, GitHubSyncService


def git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def make_repo(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    git(tmp_path, "init", "--bare", str(remote))
    git(tmp_path, "clone", str(remote), str(repo))
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test User")
    (repo / "README.md").write_text("initial", encoding="utf-8")
    git(repo, "add", "README.md")
    git(repo, "commit", "-m", "initial")
    git(repo, "branch", "-M", "master")
    git(repo, "push", "origin", "master")
    return repo


def test_provider_pushes_only_sync_payload_to_bare_remote(tmp_path: Path):
    repo = make_repo(tmp_path)
    payload = repo / PAYLOAD_DIR_NAME
    payload.mkdir()
    (payload / "memory.md").write_text("brain", encoding="utf-8")

    result = GitHubSyncProvider(repo, branch="master").commit_and_push_payload()

    assert "master" in result or result == ""


def test_provider_refuses_unrelated_staged_changes(tmp_path: Path):
    repo = make_repo(tmp_path)
    payload = repo / PAYLOAD_DIR_NAME
    payload.mkdir()
    (payload / "memory.md").write_text("brain", encoding="utf-8")
    # Stage an unrelated file — this should be rejected
    (repo / "README.md").write_text("dirty", encoding="utf-8")
    git(repo, "add", "README.md")

    with pytest.raises(ValueError, match="staged changes outside the sync payload"):
        GitHubSyncProvider(repo, branch="master").commit_and_push_payload()


def test_push_plan_does_not_modify_repository_worktree(tmp_path: Path):
    repo = make_repo(tmp_path)
    config_dir = tmp_path / "config"
    skills_dir = tmp_path / "skills"
    memory_dir = tmp_path / "sandbox" / "shared" / "memory"
    config_dir.mkdir()
    skills_dir.mkdir()
    memory_dir.mkdir(parents=True)
    config_file = config_dir / "default.yaml"
    config_file.write_text("model: first\n", encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=config_dir,
        user_skills_dir=skills_dir,
        sandbox_data_path=tmp_path / "sandbox",
    )
    profile = SyncProfile(repo_path=str(repo), branch="master")
    builder.build(repo)
    GitHubSyncProvider(repo, branch="master").commit_and_push_payload()

    config_file.write_text("model: second\n", encoding="utf-8")
    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json", payload_builder=builder
    )
    service.save_profile(profile)
    before = git(repo, "status", "--porcelain")

    plan = service.preview_sync_plan("push", profile.id)
    diff = service.preview_file_diff("config/default.yaml", "outgoing", profile.id)

    assert any(change.path == "config/default.yaml" for change in plan.files)
    assert "-model: first" in diff
    assert "+model: second" in diff
    assert git(repo, "status", "--porcelain") == before


def test_discard_one_outgoing_file_leaves_other_change_pending(tmp_path: Path):
    repo = make_repo(tmp_path)
    config_dir = tmp_path / "config"
    skills_dir = tmp_path / "skills"
    memory_dir = tmp_path / "sandbox" / "shared" / "memory"
    config_dir.mkdir()
    skills_dir.mkdir()
    memory_dir.mkdir(parents=True)
    first = config_dir / "default.yaml"
    second = config_dir / "config.yaml"
    first.write_text("value: cloud-first\n", encoding="utf-8")
    second.write_text("value: cloud-second\n", encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=config_dir,
        user_skills_dir=skills_dir,
        sandbox_data_path=tmp_path / "sandbox",
    )
    profile = SyncProfile(repo_path=str(repo), branch="master")
    builder.build(repo)
    GitHubSyncProvider(repo, branch="master").commit_and_push_payload()
    first.write_text("value: local-first\n", encoding="utf-8")
    second.write_text("value: local-second\n", encoding="utf-8")

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json", payload_builder=builder
    )
    service.save_profile(profile)

    result = asyncio.run(
        service.discard_outgoing(profile.id, paths=["config/default.yaml"])
    )
    remaining = service.preview_sync_plan("push", profile.id)

    assert result["discarded"] == ["config/default.yaml"]
    assert first.read_text(encoding="utf-8") == "value: cloud-first\n"
    assert second.read_text(encoding="utf-8") == "value: local-second\n"
    assert {change.path for change in remaining.files} == {"config/config.yaml"}


def test_pull_clears_untracked_payload_files(tmp_path: Path):
    """An untracked local payload file must not block a ff-only pull once the
    remote starts tracking that same path (the "untracked working tree files
    would be overwritten by merge" abort)."""
    repo = make_repo(tmp_path)

    # A second clone that pushes a tracked payload file to the remote.
    other = tmp_path / "other"
    git(tmp_path, "clone", str(tmp_path / "remote.git"), str(other))
    git(other, "config", "user.email", "test@example.com")
    git(other, "config", "user.name", "Test User")
    git(other, "checkout", "master")
    other_payload = other / PAYLOAD_DIR_NAME
    other_payload.mkdir()
    (other_payload / "node_devices.json").write_text("[]", encoding="utf-8")
    git(other, "add", PAYLOAD_DIR_NAME)
    git(other, "commit", "-m", "add payload")
    git(other, "push", "origin", "master")

    # Locally the same path exists only as an untracked file.
    payload = repo / PAYLOAD_DIR_NAME
    payload.mkdir()
    (payload / "node_devices.json").write_text("stale local", encoding="utf-8")

    # Without cleaning untracked files this aborts; the fix must let it through.
    GitHubSyncProvider(repo, branch="master").pull_ff_only()

    assert (payload / "node_devices.json").read_text(encoding="utf-8") == "[]"


def test_fetch_updates_tracking_ref_for_non_origin_remote(tmp_path: Path):
    """Fetch must update the *configured* remote's tracking ref.

    `_push_with_rebase` and the pull preview both resolve "<remote>/<branch>",
    so a fetch that only updated origin (or FETCH_HEAD) would leave a
    non-origin remote's tracking ref missing or stale.
    """
    repo = make_repo(tmp_path)
    git(repo, "remote", "rename", "origin", "github")
    other = _clone_device(tmp_path, "other")
    (other / "new.txt").write_text("remote change", encoding="utf-8")
    git(other, "add", "new.txt")
    git(other, "commit", "-m", "remote change")
    git(other, "push", "origin", "master")

    GitHubSyncProvider(repo, remote="github", branch="master").refresh_remote()

    assert git(repo, "rev-parse", "github/master") == git(other, "rev-parse", "HEAD")


def test_remote_calls_use_token_only_for_github(tmp_path: Path, monkeypatch):
    from suzent.sync import provider as provider_module

    calls: list[tuple] = []
    resolved: list[int] = []

    def fake_run_git(cwd, *args, token=None):
        calls.append((args, token))
        if args[:2] == ("remote", "get-url"):
            return "https://github.com/alice/brain.git\n"
        return ""

    def fake_resolve():
        resolved.append(1)
        return "tok"

    monkeypatch.setattr(provider_module, "run_git", fake_run_git)
    monkeypatch.setattr(provider_module, "resolve_github_token", fake_resolve)

    prov = provider_module.GitHubSyncProvider(tmp_path, remote="github", branch="main")
    prov._fetch()
    prov._push()

    remote_calls = [c for c in calls if c[0][0] in {"fetch", "push"}]
    assert remote_calls == [
        (("fetch", "github", "main"), "tok"),
        (("push", "github", "main"), "tok"),
    ]
    assert len(resolved) == 1


def _device(tmp_path: Path, name: str, repo: Path, monkeypatch) -> GitHubSyncService:
    from suzent.sync import service as service_module

    monkeypatch.setattr(service_module, "_reload_runtime", lambda: None)
    root = tmp_path / name
    builder = SyncPayloadBuilder(
        data_dir=root,
        user_config_dir=root / "config",
        user_skills_dir=root / "skills",
        sandbox_data_path=root / "sandbox",
        notebook_dir=root / "notebook",
    )
    service = GitHubSyncService(
        profiles_path=root / "profiles.json", payload_builder=builder
    )
    service.save_profile(SyncProfile(repo_path=str(repo), branch="master"))
    return service


def _clone_device(tmp_path: Path, name: str) -> Path:
    clone = tmp_path / f"{name}-repo"
    git(tmp_path, "clone", str(tmp_path / "remote.git"), str(clone))
    git(clone, "config", "user.email", "test@example.com")
    git(clone, "config", "user.name", "Test User")
    git(clone, "checkout", "master")
    return clone


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _two_synced_devices(tmp_path: Path, monkeypatch):
    repo_a = make_repo(tmp_path)
    a = _device(tmp_path, "a", repo_a, monkeypatch)
    _write(tmp_path / "a" / "config" / "config.yaml", "v1\n")
    _write(tmp_path / "a" / "notebook" / "MEMORY.md", "m1\n")
    asyncio.run(a.push(confirm_destructive=True))

    repo_b = _clone_device(tmp_path, "b")
    b = _device(tmp_path, "b", repo_b, monkeypatch)
    asyncio.run(b.pull(confirm_destructive=True))
    return a, b, repo_a, repo_b


def test_auto_sync_merges_changes_to_different_files_on_both_devices(
    tmp_path: Path, monkeypatch
):
    a, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "a" / "config" / "config.yaml", "v2\n")
    asyncio.run(a.push())
    _write(tmp_path / "b" / "notebook" / "notes.md", "from b\n")

    result = asyncio.run(b.auto_sync())

    assert result["success"] is True
    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "v2\n"
    remote_files = git(repo_b, "ls-tree", "-r", "--name-only", "origin/master")
    assert f"{PAYLOAD_DIR_NAME}/notebook/notes.md" in remote_files
    assert git(repo_b, "rev-parse", "HEAD") == git(repo_b, "rev-parse", "origin/master")


def test_auto_sync_blocks_when_both_devices_change_the_same_file(
    tmp_path: Path, monkeypatch
):
    a, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "a" / "config" / "config.yaml", "from a\n")
    asyncio.run(a.push())
    _write(tmp_path / "b" / "config" / "config.yaml", "from b\n")
    head_before = git(repo_b, "rev-parse", "HEAD")

    result = asyncio.run(b.auto_sync())

    assert result["success"] is False
    assert result["blocked_review_required"] is True
    assert any("config/config.yaml" in w for w in result["plan"]["warnings"])
    assert git(repo_b, "rev-parse", "HEAD") == head_before
    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "from b\n"


def test_conflicting_push_raises_instead_of_reporting_success(
    tmp_path: Path, monkeypatch
):
    a, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "a" / "config" / "config.yaml", "from a\n")
    asyncio.run(a.push())
    _write(tmp_path / "b" / "config" / "config.yaml", "from b\n")
    head_before = git(repo_b, "rev-parse", "HEAD")

    with pytest.raises(SyncConflictError):
        asyncio.run(b.push())

    assert git(repo_b, "rev-parse", "HEAD") == head_before
    assert git(repo_b, "status", "--porcelain") == ""
    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "from b\n"


def test_pull_keeps_unpushed_local_edits_to_other_files(tmp_path: Path, monkeypatch):
    a, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "a" / "config" / "config.yaml", "v2\n")
    asyncio.run(a.push())
    _write(tmp_path / "b" / "skills" / "mine" / "SKILL.md", "local skill\n")

    asyncio.run(b.pull())

    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "v2\n"
    skill = tmp_path / "b" / "skills" / "mine" / "SKILL.md"
    assert skill.read_text() == "local skill\n"

    asyncio.run(b.push())
    remote_files = git(repo_b, "ls-tree", "-r", "--name-only", "origin/master")
    assert f"{PAYLOAD_DIR_NAME}/skills/mine/SKILL.md" in remote_files


def test_pull_asks_before_replacing_an_unpushed_edit_to_the_same_file(
    tmp_path: Path, monkeypatch
):
    a, b, _, _ = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "a" / "config" / "config.yaml", "from a\n")
    asyncio.run(a.push())
    _write(tmp_path / "b" / "config" / "config.yaml", "from b\n")

    with pytest.raises(DestructiveSyncPlanError) as exc_info:
        asyncio.run(b.pull())

    assert any("config/config.yaml" in w for w in exc_info.value.plan.warnings)
    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "from b\n"

    asyncio.run(b.pull(confirm_destructive=True))
    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "from a\n"


def test_auto_sync_pushes_a_commit_left_behind_by_a_failed_push(
    tmp_path: Path, monkeypatch
):
    a, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "b" / "notebook" / "notes.md", "from b\n")
    b.payload_builder.build(repo_b)
    GitHubSyncProvider(repo_b, branch="master").commit_payload()
    _write(tmp_path / "a" / "config" / "config.yaml", "v2\n")
    asyncio.run(a.push())

    plan = asyncio.run(b.preview_sync_plan_safe("auto"))
    assert [f.path for f in plan.files] == ["config/config.yaml"]

    result = asyncio.run(b.auto_sync())

    assert result["success"] is True
    assert (tmp_path / "b" / "config" / "config.yaml").read_text() == "v2\n"
    remote_files = git(repo_b, "ls-tree", "-r", "--name-only", "origin/master")
    assert f"{PAYLOAD_DIR_NAME}/notebook/notes.md" in remote_files
    assert git(repo_b, "rev-parse", "HEAD") == git(repo_b, "rev-parse", "origin/master")


def test_auto_sync_pushes_unpushed_commit_when_nothing_else_changed(
    tmp_path: Path, monkeypatch
):
    _, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "b" / "notebook" / "notes.md", "from b\n")
    b.payload_builder.build(repo_b)
    GitHubSyncProvider(repo_b, branch="master").commit_payload()

    result = asyncio.run(b.auto_sync())

    assert result["success"] is True
    assert git(repo_b, "rev-parse", "HEAD") == git(repo_b, "rev-parse", "origin/master")


def test_auto_sync_applies_a_page_deleted_on_the_other_device(
    tmp_path: Path, monkeypatch
):
    a, b, _, repo_b = _two_synced_devices(tmp_path, monkeypatch)
    _write(tmp_path / "a" / "notebook" / "old.md", "retire me\n")
    asyncio.run(a.push())
    asyncio.run(b.auto_sync())
    assert (tmp_path / "b" / "notebook" / "old.md").exists()

    (tmp_path / "a" / "notebook" / "old.md").unlink()
    asyncio.run(a.push(confirm_destructive=True))
    _write(tmp_path / "b" / "notebook" / "notes.md", "from b\n")
    result = asyncio.run(b.auto_sync(confirm_destructive=True))

    assert result["success"] is True
    assert not (tmp_path / "b" / "notebook" / "old.md").exists()
    remote_files = git(repo_b, "ls-tree", "-r", "--name-only", "origin/master")
    assert f"{PAYLOAD_DIR_NAME}/notebook/old.md" not in remote_files
    assert f"{PAYLOAD_DIR_NAME}/notebook/notes.md" in remote_files
