from __future__ import annotations

import json
from pathlib import Path

from suzent.core.sent_snapshots import (
    capture_snapshot,
    extract_snapshot_digests,
    register_chat_snapshots,
    release_chat_snapshots,
    resolve_snapshot,
)
from suzent.database import ChatDatabase


def _send_file_message(path: str, snapshot_id: str) -> dict:
    return {
        "role": "assistant",
        "parts": [
            {
                "type": "tool",
                "toolName": "send_file",
                "output": json.dumps(
                    {
                        "success": True,
                        "message": "ok",
                        "metadata": {
                            "saved_paths": [path],
                            "snapshots": {path: snapshot_id},
                            "file_versions": {path: snapshot_id[:16]},
                        },
                    }
                ),
            }
        ],
    }


def test_capture_deduplicates_and_survives_overwrite_and_deletion(
    tmp_path: Path,
) -> None:
    root = tmp_path / "snapshots"
    target = tmp_path / "fig1.png"
    target.write_bytes(b"v1-bytes")

    v1 = capture_snapshot(target, chat_id="chat-a", root=root)
    assert v1.snapshot_id is not None
    assert v1.version == v1.snapshot_id[:16]
    assert v1.size == len(b"v1-bytes")

    # Overwrite the workspace file with v2 and capture again.
    target.write_bytes(b"v2-updated-bytes")
    v2 = capture_snapshot(target, chat_id="chat-a", root=root)
    assert v2.snapshot_id is not None
    assert v2.snapshot_id != v1.snapshot_id

    # Delete the workspace file completely.
    target.unlink()

    # Both v1 and v2 remain readable for chat-a, and isolated from chat-b.
    v1_blob = resolve_snapshot("chat-a", v1.snapshot_id, root=root)
    v2_blob = resolve_snapshot("chat-a", v2.snapshot_id, root=root)
    assert v1_blob is not None and v1_blob.read_bytes() == b"v1-bytes"
    assert v2_blob is not None and v2_blob.read_bytes() == b"v2-updated-bytes"
    assert resolve_snapshot("chat-b", v1.snapshot_id, root=root) is None


def test_oversized_file_falls_back_to_mtime_version_without_blob(
    tmp_path: Path,
) -> None:
    root = tmp_path / "snapshots"
    big = tmp_path / "video.mp4"
    big.write_bytes(b"0123456789")

    record = capture_snapshot(big, chat_id="chat-a", root=root, max_bytes=5)
    assert record.snapshot_id is None
    assert record.size == 10
    assert record.version.endswith("-10")
    assert not (root / "blobs").exists()


def test_release_gc_keeps_shared_blobs_until_last_chat_deleted(tmp_path: Path) -> None:
    root = tmp_path / "snapshots"
    file_a = tmp_path / "a.txt"
    file_b = tmp_path / "b.txt"
    file_a.write_text("shared", encoding="utf-8")
    file_b.write_text("exclusive", encoding="utf-8")

    snap_shared = capture_snapshot(file_a, chat_id="chat-1", root=root)
    snap_only_1 = capture_snapshot(file_b, chat_id="chat-1", root=root)
    assert snap_shared.snapshot_id and snap_only_1.snapshot_id

    register_chat_snapshots("chat-2", [snap_shared.snapshot_id], root=root)

    # Deleting chat-1 removes only its exclusive blob; shared blob stays for chat-2.
    removed = release_chat_snapshots(["chat-1"], root=root)
    assert removed == 1
    assert resolve_snapshot("chat-1", snap_only_1.snapshot_id, root=root) is None
    assert not (root / "blobs" / snap_only_1.snapshot_id).exists()
    assert resolve_snapshot("chat-2", snap_shared.snapshot_id, root=root) is not None

    # Deleting chat-2 cleans up the now-unreferenced shared blob.
    removed = release_chat_snapshots(["chat-2"], root=root)
    assert removed == 1
    assert not (root / "blobs" / snap_shared.snapshot_id).exists()


def test_resolve_snapshot_backfills_from_messages(tmp_path: Path) -> None:
    root = tmp_path / "snapshots"
    sample = tmp_path / "note.md"
    sample.write_text("# v1", encoding="utf-8")
    record = capture_snapshot(sample, chat_id=None, root=root)
    assert record.snapshot_id is not None

    messages = [_send_file_message("/workspace/note.md", record.snapshot_id)]
    assert extract_snapshot_digests(messages) == {record.snapshot_id}

    resolved = resolve_snapshot(
        "chat-restored", record.snapshot_id, root=root, messages=messages
    )
    assert resolved is not None
    assert resolved.read_text(encoding="utf-8") == "# v1"
    # Backfilled ref file now authorizes subsequent calls without messages.
    assert resolve_snapshot("chat-restored", record.snapshot_id, root=root) is not None


def test_database_fork_retains_and_delete_releases_snapshots(tmp_path: Path) -> None:
    db = ChatDatabase(str(tmp_path / "chats.db"))
    snap_root = db.chat_log.root / ".sent_snapshots"

    sample = tmp_path / "chart.png"
    sample.write_bytes(b"v1-chart")
    chat_id = db.create_chat("orig", {})
    record = capture_snapshot(sample, chat_id=chat_id, root=snap_root)
    assert record.snapshot_id is not None

    db.update_chat(
        chat_id,
        messages=[_send_file_message("/workspace/chart.png", record.snapshot_id)],
    )
    fork_id = db.clone_chat_to_point(chat_id, new_title="fork")

    # Deleting original chat must NOT delete blob still used by fork.
    assert db.delete_chat(chat_id) is True
    assert resolve_snapshot(fork_id, record.snapshot_id, root=snap_root) is not None
    assert (snap_root / "blobs" / record.snapshot_id).is_file()

    # Deleting fork releases the last reference and removes the blob.
    assert db.delete_chat(fork_id) is True
    assert not (snap_root / "blobs" / record.snapshot_id).exists()


def test_capture_and_gc_concurrency_never_leaves_dangling_snapshot(
    tmp_path: Path,
) -> None:
    import threading

    root = tmp_path / "snapshots"
    sample = tmp_path / "shared.bin"
    sample.write_bytes(b"identical-content")

    errors: list[str] = []

    for i in range(30):
        chat_a = f"chat-a-{i}"
        chat_b = f"chat-b-{i}"
        rec_a = capture_snapshot(sample, chat_id=chat_a, root=root)
        assert rec_a.snapshot_id is not None

        barrier = threading.Barrier(2)
        captured_b: list[str | None] = []

        def run_release() -> None:
            barrier.wait()
            release_chat_snapshots([chat_a], root=root)

        def run_capture() -> None:
            barrier.wait()
            rec_b = capture_snapshot(sample, chat_id=chat_b, root=root)
            captured_b.append(rec_b.snapshot_id)

        t1 = threading.Thread(target=run_release)
        t2 = threading.Thread(target=run_capture)
        t1.start()
        t2.start()
        t1.join(5)
        t2.join(5)

        snap_b = captured_b[0]
        assert snap_b is not None
        if resolve_snapshot(chat_b, snap_b, root=root) is None:
            errors.append(f"iteration {i}: blob missing after concurrent GC")
        release_chat_snapshots([chat_b], root=root)

    assert errors == []
