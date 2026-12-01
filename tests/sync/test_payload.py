from pathlib import Path

from suzent.sync.payload import PAYLOAD_DIR_NAME, SyncPayloadBuilder


def test_sync_payload_excludes_plaintext_secrets_runtime_chats_and_indexes(
    tmp_path: Path,
):
    data_dir = tmp_path / ".suzent"
    config_dir = data_dir / "config"
    skills_dir = data_dir / "skills"
    memory_dir = data_dir / "sandbox" / "shared" / "memory"
    repo = tmp_path / "repo"
    repo.mkdir()

    config_dir.mkdir(parents=True)
    (config_dir / "default.yaml").write_text("model: ok\n", encoding="utf-8")
    (config_dir / ".env").write_text("OPENAI_API_KEY=plain", encoding="utf-8")
    (config_dir / "sync_profiles.json").write_text(
        '{"profiles": [{"repo_path": "device-local"}]}',
        encoding="utf-8",
    )
    # Node-mesh device/auth state is machine-local and must not sync.
    (config_dir / "node_devices.json").write_text('{"devices": []}', encoding="utf-8")
    (config_dir / "node_host_devices.json").write_text(
        '{"tokens": ["secret-token"]}', encoding="utf-8"
    )
    (config_dir / "node_peers.json").write_text('{"peers": []}', encoding="utf-8")
    (config_dir / "permission-audit.jsonl").write_text("{}\n", encoding="utf-8")
    (config_dir / "permissions.yaml").write_text("allow: local\n", encoding="utf-8")
    (config_dir / "node_identity.json").write_text(
        '{"node_identity":"device-local"}', encoding="utf-8"
    )
    (config_dir / "mcp_servers.json").write_text(
        '{"server":{"headers":{"Authorization":"secret"}}}', encoding="utf-8"
    )
    (config_dir / "chatgpt").mkdir()
    (config_dir / "chatgpt" / "auth.json").write_text(
        '{"access_token":"secret"}', encoding="utf-8"
    )
    skills_dir.mkdir()
    (skills_dir / "writer.md").write_text("enabled", encoding="utf-8")
    memory_dir.mkdir(parents=True)
    (memory_dir / "archive").mkdir()
    (memory_dir / "archive" / "2026-07-09.md").write_text("log", encoding="utf-8")
    vault = data_dir / "notebook"
    (vault / ".state").mkdir(parents=True)
    (vault / "MEMORY.md").write_text("remember", encoding="utf-8")
    (vault / ".state" / "rejected.jsonl").write_text("{}\n", encoding="utf-8")
    (vault / ".obsidian").mkdir()
    (vault / ".obsidian" / "workspace.md").write_text("ui", encoding="utf-8")
    (vault / ".MEMORY.md.123.tmp").write_text("half", encoding="utf-8")
    (memory_dir / "attachment.json").write_text('{"local":true}', encoding="utf-8")
    (memory_dir / "sessions" / "abc").mkdir(parents=True)
    (memory_dir / "sessions" / "abc" / "context.md").write_text(
        "local", encoding="utf-8"
    )
    (data_dir / "runtime").mkdir()
    (data_dir / "cache").mkdir()
    (data_dir / "exports").mkdir()
    (data_dir / "backups").mkdir()
    (data_dir / "chats.db").write_text("chat", encoding="utf-8")
    (data_dir / "secrets.db").write_text("encrypted-local-db", encoding="utf-8")
    (data_dir / ".secret_key").write_text("local-key", encoding="utf-8")

    builder = SyncPayloadBuilder(
        data_dir=data_dir,
        user_config_dir=config_dir,
        user_skills_dir=skills_dir,
        sandbox_data_path=data_dir / "sandbox",
        notebook_dir=vault,
    )
    builder.build(repo)

    payload_dir = repo / PAYLOAD_DIR_NAME
    included = set(builder.content_hashes(payload_dir))
    assert "config/default.yaml" in included
    assert "skills/writer.md" in included
    assert "notebook/MEMORY.md" in included
    assert "notebook/.state/rejected.jsonl" in included
    # Each computer folds its own daily logs into the vault; logs stay local.
    assert not (payload_dir / "memory").exists()
    assert not (payload_dir / "notebook" / ".obsidian").exists()
    assert not (payload_dir / "notebook" / ".MEMORY.md.123.tmp").exists()
    assert not builder.validate_no_forbidden_paths(payload_dir)
    assert not (payload_dir / "config" / ".env").exists()
    assert not (payload_dir / "config" / "sync_profiles.json").exists()
    assert not (payload_dir / "memory" / "sessions").exists()
    assert not (payload_dir / "chats.db").exists()
    assert not (payload_dir / "secrets.db").exists()
    assert not (payload_dir / "config" / "node_devices.json").exists()
    assert not (payload_dir / "config" / "node_host_devices.json").exists()
    assert not (payload_dir / "config" / "node_peers.json").exists()
    assert not (payload_dir / "config" / "permission-audit.jsonl").exists()
    assert not (payload_dir / "config" / "permissions.yaml").exists()
    assert not (payload_dir / "config" / "node_identity.json").exists()
    assert not (payload_dir / "config" / "mcp_servers.json").exists()
    assert not (payload_dir / "config" / "chatgpt").exists()
    assert not (payload_dir / "memory" / "attachment.json").exists()


def test_payload_hashes_change_when_portable_file_changes(tmp_path: Path):
    config_dir = tmp_path / "config"
    skills_dir = tmp_path / "skills"
    memory_dir = tmp_path / "sandbox" / "shared" / "memory"
    repo = tmp_path / "repo"
    config_dir.mkdir()
    skills_dir.mkdir()
    memory_dir.mkdir(parents=True)
    repo.mkdir()
    config_file = config_dir / "default.yaml"
    config_file.write_text("a: 1\n", encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=config_dir,
        user_skills_dir=skills_dir,
        sandbox_data_path=tmp_path / "sandbox",
    )
    builder.build(repo)
    first = builder.content_hashes(repo / PAYLOAD_DIR_NAME)
    config_file.write_text("a: 2\n", encoding="utf-8")
    builder.build(repo)
    second = builder.content_hashes(repo / PAYLOAD_DIR_NAME)

    assert first["config/default.yaml"] != second["config/default.yaml"]


def test_build_keeps_legacy_remote_memory_but_never_pushes_local_logs(
    tmp_path: Path,
):
    config_dir = tmp_path / "config"
    skills_dir = tmp_path / "skills"
    memory_dir = tmp_path / "sandbox" / "shared" / "memory"
    repo = tmp_path / "repo"
    payload_memory = repo / PAYLOAD_DIR_NAME / "memory"
    config_dir.mkdir()
    skills_dir.mkdir()
    payload_memory.mkdir(parents=True)
    (payload_memory / "MEMORY.md").write_text("remote summary\n", encoding="utf-8")
    (memory_dir / "archive").mkdir(parents=True)
    (memory_dir / "archive" / "2026-07-09.md").write_text(
        "new fact\n",
        encoding="utf-8",
    )

    builder = SyncPayloadBuilder(
        user_config_dir=config_dir,
        user_skills_dir=skills_dir,
        sandbox_data_path=tmp_path / "sandbox",
        notebook_dir=tmp_path / "vault",
    )

    builder.build(repo)

    included = set(builder.content_hashes(repo / PAYLOAD_DIR_NAME))
    assert "memory/MEMORY.md" in included
    assert "memory/archive/2026-07-09.md" not in included
    assert (payload_memory / "MEMORY.md").read_text(
        encoding="utf-8"
    ) == "remote summary\n"


def test_build_removes_legacy_secret_bundle_from_portable_payload(tmp_path: Path):
    config_dir = tmp_path / "config"
    skills_dir = tmp_path / "skills"
    memory_dir = tmp_path / "sandbox" / "shared" / "memory"
    repo = tmp_path / "repo"
    bundles_path = repo / PAYLOAD_DIR_NAME / "_sync" / "secrets" / "bundles.json"
    config_dir.mkdir()
    skills_dir.mkdir()
    memory_dir.mkdir(parents=True)
    bundles_path.parent.mkdir(parents=True)
    bundles_path.write_text('{"format_version":2,"bundles":[]}\n', encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=config_dir,
        user_skills_dir=skills_dir,
        sandbox_data_path=tmp_path / "sandbox",
    )

    builder.build(repo)

    assert not bundles_path.exists()


def test_apply_to_local_preserves_device_local_sync_profile(tmp_path: Path):
    payload_dir = tmp_path / "payload"
    source_config = payload_dir / "config"
    target_config = tmp_path / "local" / "config"
    source_config.mkdir(parents=True)
    target_config.mkdir(parents=True)
    (source_config / "config.yaml").write_text("remote: true\n", encoding="utf-8")
    (source_config / "sync_profiles.json").write_text(
        '{"profiles": [{"repo_path": "remote-device"}]}',
        encoding="utf-8",
    )
    (target_config / "config.yaml").write_text("local: true\n", encoding="utf-8")
    (target_config / "sync_profiles.json").write_text(
        '{"profiles": [{"repo_path": "local-device"}]}',
        encoding="utf-8",
    )
    (target_config / "mcp_servers.json").write_text(
        '{"headers":{"Authorization":"local-secret"}}', encoding="utf-8"
    )

    builder = SyncPayloadBuilder(
        user_config_dir=target_config,
        user_skills_dir=tmp_path / "local" / "skills",
        sandbox_data_path=tmp_path / "local" / "sandbox",
    )

    restored = builder.apply_to_local(payload_dir)

    assert restored == ["config"]
    assert (target_config / "config.yaml").read_text(
        encoding="utf-8"
    ) == "remote: true\n"
    assert "local-device" in (target_config / "sync_profiles.json").read_text(
        encoding="utf-8"
    )
    assert "local-secret" in (target_config / "mcp_servers.json").read_text(
        encoding="utf-8"
    )


def test_apply_to_local_merges_the_vault_and_ignores_legacy_memory(
    tmp_path: Path,
):
    payload_dir = tmp_path / "payload"
    vault = tmp_path / "local" / "vault"
    target_memory = tmp_path / "local" / "sandbox" / "shared" / "memory"
    (payload_dir / "notebook").mkdir(parents=True)
    (payload_dir / "notebook" / "remote.md").write_text("remote\n", encoding="utf-8")
    (payload_dir / "memory" / "archive").mkdir(parents=True)
    (payload_dir / "memory" / "archive" / "2026-07-09.md").write_text(
        "someone else's log\n", encoding="utf-8"
    )
    vault.mkdir(parents=True)
    (vault / "local.md").write_text("local\n", encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=tmp_path / "local" / "config",
        user_skills_dir=tmp_path / "local" / "skills",
        sandbox_data_path=tmp_path / "local" / "sandbox",
        notebook_dir=vault,
    )

    restored = builder.apply_to_local(payload_dir)

    assert restored == ["notebook"]
    assert (vault / "remote.md").read_text(encoding="utf-8") == "remote\n"
    assert (vault / "local.md").read_text(encoding="utf-8") == "local\n"
    assert not (target_memory / "archive" / "2026-07-09.md").exists()


def test_apply_to_local_can_replace_the_vault_when_cloud_is_authority(
    tmp_path: Path,
):
    payload_dir = tmp_path / "payload"
    vault = tmp_path / "local" / "vault"
    (payload_dir / "notebook").mkdir(parents=True)
    (payload_dir / "notebook" / "MEMORY.md").write_text(
        "cloud summary\n", encoding="utf-8"
    )
    (vault / ".obsidian").mkdir(parents=True)
    (vault / "MEMORY.md").write_text("local summary\n", encoding="utf-8")
    (vault / "local-only.md").write_text("local only\n", encoding="utf-8")
    (vault / ".obsidian" / "notes.md").write_text("ui\n", encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=tmp_path / "local" / "config",
        user_skills_dir=tmp_path / "local" / "skills",
        sandbox_data_path=tmp_path / "local" / "sandbox",
        notebook_dir=vault,
    )

    restored = builder.apply_to_local(payload_dir, replace_memory=True)

    assert restored == ["notebook"]
    assert (vault / "MEMORY.md").read_text(encoding="utf-8") == "cloud summary\n"
    assert not (vault / "local-only.md").exists()
    assert (vault / ".obsidian" / "notes.md").exists()


def test_apply_paths_to_local_restores_only_selected_files(tmp_path: Path):
    payload_dir = tmp_path / "payload"
    source_config = payload_dir / "config"
    target_config = tmp_path / "local" / "config"
    source_config.mkdir(parents=True)
    target_config.mkdir(parents=True)
    (source_config / "config.yaml").write_text("cloud: true\n", encoding="utf-8")
    (target_config / "config.yaml").write_text("local: true\n", encoding="utf-8")
    (target_config / "other.json").write_text(
        '{"local": "unchanged"}\n', encoding="utf-8"
    )

    builder = SyncPayloadBuilder(
        user_config_dir=target_config,
        user_skills_dir=tmp_path / "local" / "skills",
        sandbox_data_path=tmp_path / "local" / "sandbox",
    )

    restored = builder.apply_paths_to_local(payload_dir, ["config/config.yaml"])

    assert restored == ["config/config.yaml"]
    assert (target_config / "config.yaml").read_text(
        encoding="utf-8"
    ) == "cloud: true\n"
    assert (target_config / "other.json").read_text(
        encoding="utf-8"
    ) == '{"local": "unchanged"}\n'


def test_preview_hashes_preserve_committed_memory_without_copying_payload(
    tmp_path: Path,
):
    payload_dir = tmp_path / "repo" / PAYLOAD_DIR_NAME
    payload_memory = payload_dir / "memory"
    local_config = tmp_path / "local" / "config"
    payload_memory.mkdir(parents=True)
    local_config.mkdir(parents=True)
    (payload_memory / "committed.md").write_text("keep\n", encoding="utf-8")
    (local_config / "default.yaml").write_text("model: local\n", encoding="utf-8")

    builder = SyncPayloadBuilder(
        user_config_dir=local_config,
        user_skills_dir=tmp_path / "local" / "skills",
        sandbox_data_path=tmp_path / "local" / "sandbox",
        notebook_dir=tmp_path / "local" / "vault",
    )

    hashes = builder.preview_content_hashes(payload_dir)

    assert set(hashes) == {"config/default.yaml", "memory/committed.md"}
    assert (payload_memory / "committed.md").read_text(encoding="utf-8") == "keep\n"


def test_notebook_path_follows_a_moved_notebook(tmp_path, monkeypatch):
    from suzent.memory import lifecycle

    builder = SyncPayloadBuilder()
    monkeypatch.setattr(lifecycle, "resolve_notebook_dir", lambda: str(tmp_path / "a"))
    assert builder.notebook_dir == tmp_path / "a"
    monkeypatch.setattr(lifecycle, "resolve_notebook_dir", lambda: str(tmp_path / "b"))
    assert builder.notebook_dir == tmp_path / "b"
