"""Paired phones list and fetch only the desktop files their grant reaches."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from suzent.api import resources
from suzent.api.router import resource_routes
from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.core.artifact_index import ArtifactEntry, ArtifactIndex, ArtifactProject
from suzent.mobile.pairing import ClientPermissions, PairingStore


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    made = {
        "chart.png": b"\x89PNG\r\n\x1a\nchart",
        "report.pdf": b"%PDF-1.4 report",
        "notes.md": b"# library notes",
        "diagram.svg": b"<svg/>",
    }
    paths = {}
    for name, body in made.items():
        path = tmp_path / name
        path.write_bytes(body)
        paths[name] = path
    return paths


@pytest.fixture
def app(tmp_path: Path, files: dict[str, Path], monkeypatch) -> Starlette:
    def entry(name: str, chat_id: str | None, title: str | None) -> ArtifactEntry:
        path = files[name]
        stat = path.stat()
        return ArtifactEntry(
            path=str(path),
            name=name,
            kind="image" if name.endswith((".png", ".svg")) else "file",
            project_id="p1",
            chat_id=chat_id,
            chat_title=title,
            serve_chat_id=chat_id or "shared",
            modified=stat.st_mtime,
            size=stat.st_size,
        )

    index = ArtifactIndex(
        projects=[ArtifactProject(id="p1", name="Research", count=4)],
        items=[
            entry("chart.png", "shared", "Sales chart"),
            entry("report.pdf", "private", "Board report"),
            entry("notes.md", None, None),
            entry("diagram.svg", "shared", "Sales chart"),
        ],
    )
    monkeypatch.setattr(resources, "build_artifact_index", lambda: index)
    app = Starlette(routes=resource_routes)
    app.state.mobile_store = PairingStore(tmp_path / "devices.json")
    app.add_middleware(AuthBoundaryMiddleware)
    return app


def bearer(app: Starlette, **permissions: object) -> dict[str, str]:
    store = app.state.mobile_store
    invite = store.invite()
    claim = store.claim(invite["pairing_id"], invite["invitation"], "Phone", "ios")
    store.decide(invite["pairing_id"], ClientPermissions(**permissions))
    token = store.collect(invite["pairing_id"], claim["pickup_secret"])["token"]
    return {"Authorization": f"Bearer {token}"}


def listing(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.get("/api/v1/artifacts", headers=headers)
    assert response.status_code == 200
    return response.json()


def test_scoped_phone_lists_only_files_its_chats_made(app: Starlette) -> None:
    headers = bearer(app, chat_ids=["shared"])
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        body = listing(client, headers)
    assert [item["name"] for item in body["items"]] == ["chart.png", "diagram.svg"]
    assert body["total"] == 2
    chart = body["items"][0]
    assert chart["kind"] == "image"
    assert chart["contentType"] == "image/png"
    assert chart["chatId"] == "shared"
    assert chart["chatTitle"] == "Sales chart"
    assert chart["projectName"] == "Research"
    assert "path" not in chart
    assert body["items"][1]["kind"] == "file"


def test_phone_with_every_chat_sees_library_files_too(app: Starlette) -> None:
    headers = bearer(app, all_chats=True)
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        body = listing(client, headers)
    names = {item["name"]: item for item in body["items"]}
    assert set(names) == {"chart.png", "report.pdf", "notes.md", "diagram.svg"}
    assert names["notes.md"]["chatId"] is None


def test_phone_downloads_a_visible_file_by_its_opaque_id(app: Starlette) -> None:
    headers = bearer(app, chat_ids=["shared"])
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        chart = listing(client, headers)["items"][0]
        response = client.get(f"/api/v1/artifacts/{chart['id']}", headers=headers)
    assert response.status_code == 200
    assert response.content == b"\x89PNG\r\n\x1a\nchart"
    assert response.headers["content-type"] == "image/png"


def test_phone_cannot_fetch_a_file_outside_its_grant(app: Starlette) -> None:
    everything = bearer(app, all_chats=True)
    scoped = bearer(app, chat_ids=["shared"])
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        report = next(
            item
            for item in listing(client, everything)["items"]
            if item["name"] == "report.pdf"
        )
        hidden = client.get(f"/api/v1/artifacts/{report['id']}", headers=scoped)
        unknown = client.get("/api/v1/artifacts/" + "0" * 32, headers=scoped)
    assert hidden.status_code == 404
    assert unknown.status_code == 404


def test_artifacts_require_a_credential(app: Starlette) -> None:
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        assert client.get("/api/v1/artifacts").status_code == 401
        assert client.get("/api/v1/artifacts/" + "0" * 32).status_code == 401


def test_a_rewritten_file_gets_a_new_id(files: dict[str, Path]) -> None:
    entry = ArtifactEntry(
        path=str(files["chart.png"]),
        name="chart.png",
        kind="image",
        project_id="p1",
        chat_id="shared",
        chat_title=None,
        serve_chat_id="shared",
        modified=1.0,
        size=10,
    )
    changed = entry.model_copy(update={"modified": 2.0})
    assert resources.artifact_id(entry) != resources.artifact_id(changed)
