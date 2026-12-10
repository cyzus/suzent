from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.responses import FileResponse

from suzent.core.sent_snapshots import capture_snapshot
from suzent.database.models import ChatModel
from suzent.routes import sandbox_routes


def _setup_sandbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    chat_id: str = "chat-snap",
    messages: list | None = None,
) -> tuple[Path, Path]:
    working_dir = tmp_path / "workspace"
    working_dir.mkdir()
    snap_root = tmp_path / "chats" / ".sent_snapshots"
    chat = ChatModel(
        id=chat_id,
        working_directory=str(working_dir),
        config={"sandbox_enabled": True, "cwd": str(working_dir)},
        messages=messages or [],
    )
    fake_db = SimpleNamespace(
        get_chat=lambda cid: chat if cid == chat_id else None,
        chat_log=SimpleNamespace(root=tmp_path / "chats"),
    )
    monkeypatch.setattr(sandbox_routes, "get_database", lambda: fake_db)
    monkeypatch.setattr("suzent.database.get_database", lambda: fake_db)
    monkeypatch.setattr(sandbox_routes.CONFIG, "sandbox_enabled", False)
    monkeypatch.setattr(
        sandbox_routes.CONFIG, "sandbox_data_path", str(tmp_path / "sandbox")
    )
    monkeypatch.setattr(
        sandbox_routes, "get_effective_volumes", lambda volumes: volumes
    )
    monkeypatch.setattr(
        sandbox_routes,
        "_with_discovered_skill_volumes",
        lambda _chat_id, volumes, **_: volumes,
    )
    return working_dir, snap_root


async def test_live_serve_sets_no_cache_and_revalidates_etag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    working_dir, _ = _setup_sandbox(tmp_path, monkeypatch)
    chart = working_dir / "fig1.png"
    chart.write_bytes(b"v1-png")

    resp1 = await sandbox_routes.serve_sandbox_file(
        SimpleNamespace(
            query_params={"chat_id": "chat-snap", "path": str(chart)},
            headers={},
        )
    )
    assert isinstance(resp1, FileResponse)
    assert resp1.headers["cache-control"] == "no-cache"
    etag1 = resp1.headers["etag"]

    resp304 = await sandbox_routes.serve_sandbox_file(
        SimpleNamespace(
            query_params={"chat_id": "chat-snap", "path": str(chart)},
            headers={"if-none-match": etag1},
        )
    )
    assert resp304.status_code == 304
    assert resp304.headers["cache-control"] == "no-cache"

    # Overwrite file with different size so ETag changes immediately.
    chart.write_bytes(b"v2-png-updated")
    resp2 = await sandbox_routes.serve_sandbox_file(
        SimpleNamespace(
            query_params={"chat_id": "chat-snap", "path": str(chart)},
            headers={"if-none-match": etag1},
        )
    )
    assert isinstance(resp2, FileResponse)
    assert resp2.headers["etag"] != etag1


async def test_serve_and_download_snapshot_after_workspace_overwrite_and_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    working_dir, snap_root = _setup_sandbox(tmp_path, monkeypatch)
    chart = working_dir / "fig1.png"
    chart.write_bytes(b"v1-png-original")

    snap = capture_snapshot(chart, chat_id="chat-snap", root=snap_root)
    assert snap.snapshot_id is not None

    # Overwrite and then delete workspace file.
    chart.write_bytes(b"v2-png-new")
    chart.unlink()

    # Inline snapshot preview still serves v1 with immutable caching.
    resp = await sandbox_routes.serve_sandbox_file(
        SimpleNamespace(
            query_params={
                "chat_id": "chat-snap",
                "path": "/workspace/fig1.png",
                "snapshot": snap.snapshot_id,
            },
            headers={},
        )
    )
    assert isinstance(resp, FileResponse)
    assert Path(resp.path).read_bytes() == b"v1-png-original"
    assert resp.media_type == "image/png"
    assert "immutable" in resp.headers["cache-control"]

    # Download flag serves attachment with original filename.
    dl = await sandbox_routes.serve_sandbox_file(
        SimpleNamespace(
            query_params={
                "chat_id": "chat-snap",
                "path": "/workspace/fig1.png",
                "snapshot": snap.snapshot_id,
                "download": "1",
            },
            headers={},
        )
    )
    assert isinstance(dl, FileResponse)
    assert 'attachment; filename="fig1.png"' in dl.headers["content-disposition"]

    # Another chat cannot read chat-snap's snapshot.
    denied = await sandbox_routes.serve_sandbox_file(
        SimpleNamespace(
            query_params={
                "chat_id": "other-chat",
                "path": "/workspace/fig1.png",
                "snapshot": snap.snapshot_id,
            },
            headers={},
        )
    )
    assert denied.status_code == 404


async def test_read_sandbox_file_reads_text_snapshot_after_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    working_dir, snap_root = _setup_sandbox(tmp_path, monkeypatch)
    report = working_dir / "report.md"
    report.write_bytes(b"# Version 1\n")

    snap = capture_snapshot(report, chat_id="chat-snap", root=snap_root)
    assert snap.snapshot_id is not None

    report.write_bytes(b"# Version 2\n")
    report.unlink()

    resp = await sandbox_routes.read_sandbox_file(
        SimpleNamespace(
            query_params={
                "chat_id": "chat-snap",
                "path": "/workspace/report.md",
                "snapshot": snap.snapshot_id,
                "editor": "1",
            },
            headers={},
        )
    )
    assert resp.status_code == 200
    import json

    body = json.loads(resp.body)
    assert body["content"] == "# Version 1\n"
    assert body["revision"] == snap.snapshot_id
    assert body["is_snapshot"] is True


async def test_wildcard_serve_supports_html_snapshot_preserving_directory_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    working_dir, snap_root = _setup_sandbox(tmp_path, monkeypatch)
    report_dir = working_dir / "reports"
    report_dir.mkdir()
    html = report_dir / "index.html"
    html.write_bytes(b'<html><body><img src="assets/chart.png"></body></html>')

    snap = capture_snapshot(html, chat_id="chat-snap", root=snap_root)
    assert snap.snapshot_id is not None

    html.write_bytes(b"<html><body>v2</body></html>")
    html.unlink()

    resp = await sandbox_routes.serve_sandbox_file_wildcard(
        SimpleNamespace(
            path_params={
                "chat_id": "chat-snap",
                "file_path": "workspace/reports/index.html",
            },
            query_params={"snapshot": snap.snapshot_id},
            headers={},
        )
    )
    assert isinstance(resp, FileResponse)
    assert resp.media_type == "text/html"
    assert "immutable" in resp.headers["cache-control"]
    assert Path(resp.path).read_bytes() == (
        b'<html><body><img src="assets/chart.png"></body></html>'
    )

    denied = await sandbox_routes.serve_sandbox_file_wildcard(
        SimpleNamespace(
            path_params={
                "chat_id": "other-chat",
                "file_path": "workspace/reports/index.html",
            },
            query_params={"snapshot": snap.snapshot_id},
            headers={},
        )
    )
    assert denied.status_code == 404
