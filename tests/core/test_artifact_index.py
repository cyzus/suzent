import asyncio
import json
import os
from threading import Event

import pytest

from suzent.config import CONFIG
from suzent.core import artifact_index


async def test_concurrent_refresh_survives_cancelled_waiter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()
    release = Event()
    loop = asyncio.get_running_loop()
    calls = 0

    def scan() -> artifact_index.ArtifactIndex:
        nonlocal calls
        calls += 1
        loop.call_soon_threadsafe(started.set)
        assert release.wait(5)
        return artifact_index.ArtifactIndex(projects=[], items=[])

    monkeypatch.setattr(artifact_index, "build_artifact_index", scan)
    first = asyncio.create_task(artifact_index.load_artifact_index())
    await asyncio.wait_for(started.wait(), 5)
    second = asyncio.create_task(artifact_index.load_artifact_index())
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    release.set()
    await second
    assert calls == 1
    await artifact_index.load_artifact_index()
    assert calls == 2


def _tool(name: str, paths: list[str], success: bool = True) -> dict:
    return {
        "type": "tool",
        "toolName": name,
        "state": "completed",
        "output": json.dumps(
            {"success": success, "message": "ok", "metadata": {"saved_paths": paths}}
        ),
    }


def _assistant(*parts: dict, **extra) -> dict:
    return {"role": "assistant", "content": "", "parts": list(parts), **extra}


def _write_tool(name: str, abs_path: str, success: bool = True) -> dict:
    return {
        "type": "tool",
        "toolName": name,
        "state": "completed",
        "output": json.dumps(
            {
                "success": success,
                "message": "ok",
                "metadata": {"abs_path": abs_path, "file_path": abs_path},
            }
        ),
    }


def test_transcript_outputs_keeps_deliverables_only() -> None:
    messages = [
        {"role": "user", "content": "hi"},
        _assistant(
            _tool("generate_image", ["/workspace/artifacts/images/cat.png"]),
            _tool("analyze_visual", ["/workspace/photo.png"]),
            _tool("edit_image", ["/workspace/failed.png"], success=False),
            _tool("send_file", ["/repo/report.pdf"], success=False),
            _write_tool("write_file", "/p/artifacts/brief.md"),
            _write_tool("write_file", "/p/notes.md"),
            _write_tool("edit_file", "/p/artifacts/failed.md", success=False),
        ),
    ]

    assert artifact_index.transcript_outputs(messages) == [
        "/workspace/artifacts/images/cat.png",
        "/repo/report.pdf",
        "/p/artifacts/brief.md",
    ]


def test_externalized_edit_result_keeps_artifact_path(temp_db) -> None:
    from suzent.database.chat_log import MEDIA_THRESHOLD

    path = "/workspace/artifacts/report.md"
    tool = _write_tool("edit_file", path)
    result = json.loads(tool["output"])
    result["metadata"]["new_content"] = "x" * MEDIA_THRESHOLD
    tool["output"] = json.dumps(result)
    chat_id = temp_db.create_chat("Edit report", {}, messages=[_assistant(tool)])
    with temp_db.chat_log.lock(chat_id):
        raw, _ = temp_db.chat_log.logged_messages(chat_id)
        assert "$media" in raw[0]["parts"][0]["output"]

    messages = temp_db.chat_messages([chat_id])[chat_id]
    assert artifact_index.transcript_outputs(messages) == [path]


def test_index_groups_files_by_project_and_links_their_chat(
    temp_db, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(CONFIG, "sandbox_data_path", str(tmp_path / "sandbox"))
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)

    poster_id = temp_db.create_project("Poster", "poster")
    library = tmp_path / "sandbox" / "projects" / "poster" / "artifacts"
    (library / "images").mkdir(parents=True)
    cat = library / "images" / "cat.png"
    cat.write_bytes(b"png")
    notes = library / "notes.md"
    notes.write_text("by hand")
    (library / ".hidden").write_text("skip")
    os.utime(notes, (1, 1))

    elsewhere = tmp_path / "repo" / "report.pdf"
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(b"pdf")

    chat_id = temp_db.create_chat(
        "Make a poster",
        {},
        messages=[
            _assistant(
                _tool("generate_image", ["/workspace/artifacts/images/cat.png"]),
                _tool("send_file", [str(elsewhere)]),
                _tool("send_file", [str(tmp_path / "missing.pdf")]),
            )
        ],
        project_id=poster_id,
    )

    index = artifact_index.build_artifact_index()

    by_name = {item.name: item for item in index.items}
    assert set(by_name) == {"cat.png", "report.pdf", "notes.md"}
    assert index.items[-1].name == "notes.md"
    assert by_name["cat.png"].kind == "image"
    assert by_name["cat.png"].chat_id == chat_id
    assert by_name["cat.png"].chat_title == "Make a poster"
    assert by_name["report.pdf"].path == str(elsewhere.resolve())
    assert by_name["notes.md"].chat_id is None
    assert by_name["notes.md"].serve_chat_id == chat_id
    assert {p.id: p.count for p in index.projects}[poster_id] == 3


def test_library_of_a_project_with_only_archived_chats_stays_previewable(
    temp_db, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(CONFIG, "sandbox_data_path", str(tmp_path))
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    project_id = temp_db.create_project("Old", "old")
    library = tmp_path / "projects" / "old" / "artifacts"
    library.mkdir(parents=True)
    (library / "plan.md").write_text("plan")
    chat_id = temp_db.create_chat("Done", {}, project_id=project_id)
    temp_db.update_chat(chat_id, archived=True)

    (item,) = artifact_index.build_artifact_index().items

    assert item.chat_id is None
    assert item.serve_chat_id == chat_id


def test_index_rereads_only_changed_transcripts(temp_db, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(CONFIG, "sandbox_data_path", str(tmp_path))
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    project_id = temp_db.create_project("Poster", "poster")
    images = tmp_path / "projects" / "poster" / "artifacts" / "images"
    images.mkdir(parents=True)
    (images / "cat.png").write_bytes(b"png")
    (images / "dog.png").write_bytes(b"png")
    first = _assistant(_tool("generate_image", ["/workspace/artifacts/images/cat.png"]))
    chat_id = temp_db.create_chat(
        "Make a poster", {}, messages=[first], project_id=project_id
    )
    idle_id = temp_db.create_chat("Idle", {}, messages=[], project_id=project_id)

    before = artifact_index.build_artifact_index()
    assert {item.name: item.chat_id for item in before.items} == {
        "cat.png": chat_id,
        "dog.png": None,
    }

    read: list[list[str]] = []
    original = temp_db.chat_messages
    monkeypatch.setattr(
        temp_db, "chat_messages", lambda ids: read.append(sorted(ids)) or original(ids)
    )
    second = _assistant(
        _tool("generate_image", ["/workspace/artifacts/images/dog.png"])
    )
    temp_db.rewrite_chat_messages(chat_id, [first, second])

    index = artifact_index.build_artifact_index()

    assert read == [[chat_id]]
    assert idle_id not in read[0]
    assert {item.name: item.chat_id for item in index.items} == {
        "cat.png": chat_id,
        "dog.png": chat_id,
    }


def test_missing_absolute_host_path_does_not_build_resolver(
    temp_db, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(CONFIG, "sandbox_data_path", str(tmp_path / "sandbox"))
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    project_id = temp_db.create_project("Poster", "poster")
    missing_abs = str((tmp_path / "deleted-report.pdf").resolve())
    temp_db.create_chat(
        "Old deliverable",
        {},
        messages=[_assistant(_tool("send_file", [missing_abs]))],
        project_id=project_id,
    )

    def _unexpected_resolver(_chat_id: str):
        raise AssertionError(
            "Resolver should not be invoked for missing absolute paths"
        )

    monkeypatch.setattr(
        "suzent.routes.sandbox_routes._get_resolver_for_request",
        _unexpected_resolver,
    )

    index = artifact_index.build_artifact_index()
    assert index.items == []
