"""Core files move into the shareable vault; runtime state moves out of it."""

import json

import pytest

from suzent.memory.lifecycle import migrate_to_vault_layout
from suzent.memory.markdown_store import MarkdownMemoryStore


@pytest.fixture
def store(tmp_path):
    return MarkdownMemoryStore(
        base_dir=str(tmp_path / "memory"), notebook_dir=str(tmp_path / "vault")
    )


def test_core_files_move_to_the_vault_core_folder(store):
    (store.base_dir / "MEMORY.md").write_text("- [[tea]] — drinks\n", encoding="utf-8")
    (store.base_dir / "user.md").write_text("Suzy\n", encoding="utf-8")

    migrate_to_vault_layout(store)

    assert (
        store.memory_file_path == store.notebook_dir / "sovereign-brain" / "MEMORY.md"
    )
    assert store.memory_file_path.read_text(encoding="utf-8") == "- [[tea]] — drinks\n"
    assert (store.core_dir / "user.md").read_text(encoding="utf-8") == "Suzy\n"
    assert not (store.base_dir / "MEMORY.md").exists()


def test_the_old_suzent_folder_is_renamed(store):
    old = store.notebook_dir / "Suzent"
    old.mkdir()
    (old / "persona.md").write_text("me\n", encoding="utf-8")

    migrate_to_vault_layout(store)

    assert (store.core_dir / "persona.md").read_text(encoding="utf-8") == "me\n"
    assert not old.exists()


def test_an_existing_vault_file_is_never_overwritten(store):
    (store.core_dir / "user.md").write_text("from the vault\n", encoding="utf-8")
    (store.base_dir / "user.md").write_text("from this computer\n", encoding="utf-8")

    migrate_to_vault_layout(store)

    assert (store.core_dir / "user.md").read_text(
        encoding="utf-8"
    ) == "from the vault\n"
    assert (store.base_dir / "user.legacy.md").read_text(
        encoding="utf-8"
    ) == "from this computer\n"


def test_runtime_state_leaves_the_vault_without_losing_queued_lines(store):
    vault_state = store.notebook_state_dir
    (vault_state / "confirmations.jsonl").write_text(
        '{"content": "a"}\n', encoding="utf-8"
    )
    store.confirmations_path.write_text('{"content": "b"}\n', encoding="utf-8")
    (vault_state / "dream_state.json").write_text(
        json.dumps({"failures": {"2026-11-01": 1}}), encoding="utf-8"
    )
    (vault_state / "rejected.jsonl").write_text('{"content": "x"}\n', encoding="utf-8")

    migrate_to_vault_layout(store)

    assert [r["content"] for r in store.read_confirmations()] == ["b", "a"]
    assert not (vault_state / "confirmations.jsonl").exists()
    assert store.read_dream_failures() == {"2026-11-01": 1}
    # Shared knowledge stays in the vault.
    assert store.read_rejected() == ["x"]


def test_the_watermark_moves_from_log_md_to_local_state(store):
    (store.base_dir / "MEMORY.md").write_text("map\n", encoding="utf-8")
    store.notebook_log_path.write_text(
        "## [2026-11-30] ingest | daily logs  watermark=2026-11-29\n", encoding="utf-8"
    )

    migrate_to_vault_layout(store)
    # Another computer's later run must not move this computer's watermark.
    store.notebook_log_path.write_text(
        "## [2026-12-01] ingest | daily logs  watermark=2026-11-30\n", encoding="utf-8"
    )
    migrate_to_vault_layout(store)

    assert store.read_watermark() == "2026-11-29"


def test_advancing_the_watermark_keeps_the_retry_counters(store):
    store.write_dream_failures({"2026-11-01": 2})

    store.write_watermark("2026-11-30")

    assert store.read_watermark() == "2026-11-30"
    assert store.read_dream_failures() == {"2026-11-01": 2}


def test_a_leftover_op_log_is_kept_in_log_md_and_removed(store):
    (store.device_dir / "dream_ops.md").write_text("- create 2_Wiki/Rust.md\n")

    migrate_to_vault_layout(store)

    assert not (store.device_dir / "dream_ops.md").exists()
    assert "- create 2_Wiki/Rust.md" in store.read_notebook_log()


def test_running_twice_changes_nothing(store):
    (store.base_dir / "persona.md").write_text("me\n", encoding="utf-8")

    assert migrate_to_vault_layout(store)
    assert migrate_to_vault_layout(store) == []


def test_a_computer_joining_a_shared_vault_keeps_its_own_backlog(store):
    """No old-layout files here: log.md's watermark is another computer's."""
    store.notebook_log_path.write_text(
        "## [2026-11-30] ingest | daily logs  watermark=2026-11-29\n", encoding="utf-8"
    )
    (store.archive_dir / "2026-11-28.md").write_text("- [goal] x\n", encoding="utf-8")

    migrate_to_vault_layout(store)

    assert store.read_watermark() is None


def test_daily_logs_move_into_this_computers_vault_folder(store):
    legacy = store.base_dir / "archive"
    legacy.mkdir()
    (legacy / "2026-11-28.md").write_text("- [goal] x\n", encoding="utf-8")

    migrate_to_vault_layout(store)

    assert store.archive_dir.parent == store.device_dir
    assert store.device_dir.parent == store.notebook_dir / ".state" / "devices"
    assert (store.archive_dir / "2026-11-28.md").read_text(
        encoding="utf-8"
    ) == "- [goal] x\n"
    assert not legacy.exists()


def test_hand_off_files_and_progress_live_in_the_device_folder(store):
    for path in (
        store.confirmations_path,
        store.dream_state_path,
        store.superseded_path,
    ):
        assert path.parent == store.device_dir
    assert store.recall_log_path.parent == store.local_state_dir


def test_an_old_device_marker_file_becomes_its_folder(tmp_path, monkeypatch):
    from suzent.memory import sync_conflicts

    monkeypatch.setattr(sync_conflicts, "device_name", lambda: "LAPTOP-ONE")
    marker = tmp_path / "vault" / ".state" / "devices" / "LAPTOP-ONE"
    marker.parent.mkdir(parents=True)
    marker.touch()

    sync_conflicts.register_device(tmp_path / "vault")

    assert marker.is_dir()


def test_diagnostics_and_index_state_move_to_runtime(tmp_path):
    old = tmp_path / "shared" / "memory"
    (old / ".state").mkdir(parents=True)
    (old / ".state" / "recall_log.jsonl").write_text('{"q": 1}\n', encoding="utf-8")
    (old / ".index_state.json").write_text("{}", encoding="utf-8")
    store = MarkdownMemoryStore(
        base_dir=str(old),
        notebook_dir=str(tmp_path / "vault"),
        runtime_dir=str(tmp_path / "runtime"),
    )

    migrate_to_vault_layout(store)

    runtime = tmp_path / "runtime"
    assert (runtime / "recall_log.jsonl").read_text(encoding="utf-8") == '{"q": 1}\n'
    assert (runtime / ".index_state.json").is_file()
    assert not old.exists()
