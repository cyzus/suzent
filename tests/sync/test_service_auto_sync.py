import asyncio
from datetime import datetime, timezone
from pathlib import Path

from suzent.sync import service as service_module
from suzent.sync.models import SyncProfile
from suzent.sync.payload import PAYLOAD_DIR_NAME
from suzent.sync.service import GitHubSyncService


SYNCED = datetime(2026, 1, 1, tzinfo=timezone.utc)


class FakePayloadBuilder:
    current_hashes: dict[str, str] = {}
    preview_hashes: dict[str, str] = {}

    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def build(self, repo_path: Path) -> None:
        self.calls.append("build")
        (repo_path / PAYLOAD_DIR_NAME).mkdir(parents=True, exist_ok=True)

    def validate_no_forbidden_paths(self, payload_dir: Path) -> list[str]:
        self.calls.append("validate")
        return []

    def content_hashes(self, payload_dir: Path) -> dict[str, str]:
        self.calls.append("hashes")
        return self.current_hashes

    def preview_content_hashes(self, payload_dir: Path) -> dict[str, str]:
        self.calls.append("preview-hashes")
        return self.preview_hashes

    def apply_to_local(
        self, payload_dir: Path, *, replace_memory: bool = False
    ) -> list[str]:
        self.calls.append("apply-replace" if replace_memory else "apply")
        return ["config"]

    def apply_paths_to_local(self, payload_dir: Path, paths: list[str]) -> list[str]:
        self.calls.append(f"apply-paths:{','.join(paths)}")
        return paths

    def resolve_local_path(self, payload_path: str) -> tuple[Path, Path] | None:
        rel = Path(payload_path)
        if rel.parts[0] not in {"config", "skills", "memory"}:
            return None
        return rel, Path("local") / rel

    def has_outgoing_change(self, payload_dir: Path, payload_path: str) -> bool:
        return self.resolve_local_path(payload_path) is not None


class FakeProvider:
    git_output = "pushed"
    payload_remote_status_output = ""
    calls: list[str] = []

    def __init__(self, repo_path: Path, *, remote: str, branch: str) -> None:
        self.repo_path = repo_path

    def commit_and_push_payload(self) -> str:
        self.calls.append("push")
        return self.git_output

    def head(self) -> str:
        return "base"

    def commits_ahead(self) -> int:
        return 0

    def commit_payload(self) -> bool:
        self.calls.append("commit")
        return True

    def push_payload(self) -> str:
        self.calls.append("push")
        return self.git_output

    def reset_hard(self, ref: str) -> None:
        self.calls.append(f"reset:{ref}")

    def refresh_remote(self) -> None:
        self.calls.append("fetch")

    def payload_diff_name_status(self, left_ref: str, right_ref: str) -> str:
        self.calls.append("remote-status")
        return self.payload_remote_status_output

    def pull_ff_only(self) -> str:
        self.calls.append("pull")
        return "pulled"

    def discard_payload_changes(self) -> None:
        self.calls.append("discard")

    def discard_payload_paths(self, paths: list[str]) -> None:
        self.calls.append(f"discard-paths:{','.join(paths)}")


def test_watched_plan_does_not_fetch_remote_or_generate_patches(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.payload_remote_status_output = ""
    FakePayloadBuilder.current_hashes = {"memory/MEMORY.md": "cloud"}
    FakePayloadBuilder.preview_hashes = {"memory/MEMORY.md": "cloud"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)
    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    service.preview_sync_plan("auto", profile.id, refresh_remote=False)

    assert calls == ["hashes", "preview-hashes", "remote-status"]


def test_auto_sync_pushes_local_payload_before_remote_apply(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.git_output = "pushed"
    FakeProvider.payload_remote_status_output = ""
    FakePayloadBuilder.current_hashes = {"config/default.yaml": "cloud"}
    FakePayloadBuilder.preview_hashes = {"config/default.yaml": "local"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)
    monkeypatch.setattr(
        service_module, "_reload_runtime", lambda: calls.append("reload")
    )

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    asyncio.run(service.auto_sync(profile.id))

    assert calls == [
        "fetch",
        "hashes",
        "preview-hashes",
        "remote-status",
        "pull",
        "build",
        "validate",
        "push",
    ]


def test_auto_sync_applies_remote_when_local_payload_has_no_changes(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.git_output = "No sync payload changes to push."
    FakeProvider.payload_remote_status_output = (
        "M\tsuzent-sync/skills/remote/SKILL.md\n"
    )
    FakePayloadBuilder.current_hashes = {"memory/MEMORY.md": "cloud"}
    FakePayloadBuilder.preview_hashes = {"memory/MEMORY.md": "cloud"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)
    monkeypatch.setattr(
        service_module, "_reload_runtime", lambda: calls.append("reload")
    )

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    asyncio.run(service.auto_sync(profile.id))

    assert calls == [
        "fetch",
        "hashes",
        "preview-hashes",
        "remote-status",
        "pull",
        "apply-paths:skills/remote/SKILL.md",
        "reload",
    ]


def test_auto_sync_blocks_destructive_memory_deletes(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.payload_remote_status_output = ""
    FakePayloadBuilder.current_hashes = {"memory/archive/2026-07-08.md": "cloud"}
    FakePayloadBuilder.preview_hashes = {}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    result = asyncio.run(service.auto_sync(profile.id))

    assert result["success"] is False
    assert result["blocked_review_required"] is True
    assert result["plan"]["requires_confirmation"] is True
    assert result["plan"]["files"][0]["direction"] == "outgoing"
    assert calls == [
        "fetch",
        "hashes",
        "preview-hashes",
        "remote-status",
    ]


def test_auto_sync_blocks_files_changed_on_both_sides(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.payload_remote_status_output = "M\tsuzent-sync/config/default.yaml\n"
    FakePayloadBuilder.current_hashes = {"config/default.yaml": "cloud"}
    FakePayloadBuilder.preview_hashes = {"config/default.yaml": "local"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    result = asyncio.run(service.auto_sync(profile.id, confirm_destructive=True))

    assert result["success"] is False
    assert result["blocked_review_required"] is True
    assert result["plan"]["requires_confirmation"] is True
    assert result["plan"]["warnings"] == [
        "Changed on both devices, resolve before auto-sync: config/default.yaml"
    ]
    assert "pull" not in calls
    assert "push" not in calls


def test_auto_sync_merges_disjoint_incoming_and_outgoing_changes(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.git_output = "pushed"
    FakeProvider.payload_remote_status_output = (
        "M\tsuzent-sync/skills/remote/SKILL.md\n"
    )
    FakePayloadBuilder.current_hashes = {"config/default.yaml": "cloud"}
    FakePayloadBuilder.preview_hashes = {"config/default.yaml": "local"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)
    monkeypatch.setattr(
        service_module, "_reload_runtime", lambda: calls.append("reload")
    )

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    result = asyncio.run(service.auto_sync(profile.id))

    assert result["success"] is True
    assert calls[4:] == [
        "build",
        "validate",
        "commit",
        "pull",
        "apply-paths:skills/remote/SKILL.md",
        "reload",
        "push",
    ]


def test_discard_outgoing_restores_local_from_cloud_payload(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.payload_remote_status_output = ""
    FakePayloadBuilder.current_hashes = {"memory/MEMORY.md": "cloud"}
    FakePayloadBuilder.preview_hashes = {"memory/MEMORY.md": "local"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)
    monkeypatch.setattr(
        service_module, "_reload_runtime", lambda: calls.append("reload")
    )

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    result = asyncio.run(service.discard_outgoing(profile.id))

    assert result["success"] is True
    assert result["discarded"] == ["memory/MEMORY.md"]
    assert calls == [
        "hashes",
        "preview-hashes",
        "discard",
        "apply-replace",
        "reload",
    ]


def test_discard_outgoing_can_restore_one_selected_path(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.payload_remote_status_output = ""
    FakePayloadBuilder.current_hashes = {"config/config.yaml": "cloud"}
    FakePayloadBuilder.preview_hashes = {"config/config.yaml": "local"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)
    monkeypatch.setattr(
        service_module,
        "_reload_runtime_for_paths",
        lambda paths: calls.append("reload"),
    )

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(
        SyncProfile(repo_path=str(tmp_path / "repo"), last_sync_at=SYNCED)
    )

    result = asyncio.run(
        service.discard_outgoing(profile.id, paths=["config/config.yaml"])
    )

    assert result["discarded"] == ["config/config.yaml"]
    assert calls == [
        "discard-paths:config/config.yaml",
        "apply-paths:config/config.yaml",
        "reload",
    ]


def test_auto_sync_waits_for_first_pull_on_a_freshly_cloned_device(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[str] = []
    FakeProvider.calls = calls
    FakeProvider.payload_remote_status_output = ""
    FakePayloadBuilder.current_hashes = {"config/default.yaml": "cloud"}
    FakePayloadBuilder.preview_hashes = {"config/default.yaml": "device default"}
    monkeypatch.setattr(service_module, "GitHubSyncProvider", FakeProvider)

    service = GitHubSyncService(
        profiles_path=tmp_path / "profiles.json",
        payload_builder=FakePayloadBuilder(calls),
    )
    profile = service.save_profile(SyncProfile(repo_path=str(tmp_path / "repo")))

    result = asyncio.run(service.auto_sync(profile.id))

    assert result["success"] is False
    assert result["blocked_review_required"] is True
    assert "push" not in calls
