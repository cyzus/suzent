import json
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.memory import vault_browser
from suzent.memory import vault_history
from suzent.routes import notebook_routes


def _write(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    _write(root, "index.md", "- [[Tea]]\n- [London](2_Wiki/London.md)\n")
    _write(root, "2_Wiki/Tea.md", "Oolong in the afternoon, near [[London|town]].\n")
    _write(root, "2_Wiki/London.md", "Lives in London. See [[Tea#Brewing]].\n")
    _write(root, "3_People/Kai.md", "Works on [[Missing page]].\n")
    _write(root, ".state/devices/PC/logs/2026-12-01.md", "secret log\n")
    _write(root, ".obsidian/app.json", "{}")
    return root


def test_lists_visible_files_only(vault: Path):
    files, truncated = vault_browser.list_files(vault)

    assert not truncated
    assert [f.path for f in files] == [
        "index.md",
        "2_Wiki/London.md",
        "2_Wiki/Tea.md",
        "3_People/Kai.md",
    ]


def test_links_resolve_like_obsidian(vault: Path):
    files, _ = vault_browser.list_files(vault)
    index = vault_browser.LinkIndex([f.path for f in files])

    text = (vault / "index.md").read_text()
    assert vault_browser.page_links(text, "index.md", index) == {
        "Tea": "2_Wiki/Tea.md",
        "2_Wiki/London.md": "2_Wiki/London.md",
    }
    assert index.wiki("Missing page") is None
    assert index.wiki("tea") == "2_Wiki/Tea.md"
    assert index.wiki("2_Wiki/London") == "2_Wiki/London.md"
    assert index.wiki("Wiki/London") is None


def test_backlinks_count_wiki_and_markdown_links(vault: Path):
    files, _ = vault_browser.list_files(vault)
    index = vault_browser.LinkIndex([f.path for f in files])

    assert vault_browser.backlinks(vault, "2_Wiki/Tea.md", index) == [
        "2_Wiki/London.md",
        "index.md",
    ]
    assert vault_browser.backlinks(vault, "2_Wiki/London.md", index) == [
        "2_Wiki/Tea.md",
        "index.md",
    ]


@pytest.mark.parametrize(
    "path", ["../outside.md", ".state/devices/PC/logs/2026-12-01.md", "a/../../x.md"]
)
def test_refuses_hidden_and_outside_paths(vault: Path, path: str):
    with pytest.raises(vault_browser.BrowserError):
        vault_browser.page_path(vault, path)


def test_absolute_paths_stay_inside_the_vault(vault: Path):
    assert vault_browser.page_path(vault, "/etc/passwd") == (
        vault.resolve() / "etc" / "passwd"
    )


def test_search_by_name_then_text(vault: Path):
    results = vault_browser.search(vault, "london")

    assert [r["path"] for r in results] == [
        "2_Wiki/London.md",
        "index.md",
        "2_Wiki/Tea.md",
    ]
    assert "London" in results[2]["snippet"]
    assert vault_browser.search(vault, "secret") == []


def test_icloud_placeholder_listed_as_online_only(vault: Path):
    _write(vault, "2_Wiki/.Coffee.md.icloud", "")

    files, _ = vault_browser.list_files(vault)

    coffee = next(f for f in files if f.path == "2_Wiki/Coffee.md")
    assert coffee.online_only


@pytest.fixture
def client(vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(notebook_routes, "resolve_notebook_dir", lambda: str(vault))
    history = vault_history.VaultHistory(vault, tmp_path / "notebook.git", "PC")
    monkeypatch.setattr(notebook_routes, "get_history", lambda: history)
    app = Starlette(
        routes=[
            Route("/files", notebook_routes.list_vault_files),
            Route("/page", notebook_routes.get_vault_page),
            Route("/page", notebook_routes.save_vault_page, methods=["PUT"]),
            Route("/search", notebook_routes.search_vault),
            Route("/history", notebook_routes.get_vault_page_history),
            Route("/change", notebook_routes.get_vault_page_change),
            Route("/restore", notebook_routes.restore_vault_page, methods=["POST"]),
        ]
    )
    with TestClient(app) as c:
        c.history = history
        yield c


def test_page_route_resolves_links_and_backlinks(client: TestClient):
    page = client.get("/page", params={"path": "2_Wiki/Tea.md"}).json()

    assert page["content"].startswith("Oolong")
    assert page["links"] == {"London": "2_Wiki/London.md"}
    assert page["backlinks"] == ["2_Wiki/London.md", "index.md"]
    assert client.get("/page", params={"path": ".obsidian/app.json"}).status_code == 400
    assert client.get("/page", params={"path": "nope.md"}).status_code == 404


def test_page_without_backlinks_reads_only_selected_note(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    read_text = vault_browser.read_text
    reads: list[str] = []

    def record_read(path: Path) -> str | None:
        reads.append(path.name)
        return read_text(path)

    monkeypatch.setattr(vault_browser, "read_text", record_read)
    page = client.get(
        "/page", params={"path": "2_Wiki/Tea.md", "backlinks": "0"}
    ).json()
    assert reads == ["Tea.md"]
    assert page["content"].startswith("Oolong")
    assert page["links"] == {"London": "2_Wiki/London.md"}
    assert page["backlinks"] is None


def test_edit_vault_note(client: TestClient, vault: Path) -> None:
    path = "2_Wiki/Tea.md"
    original = client.get("/page", params={"path": path}).json()["content"]
    edit = {"path": path, "original": original, "content": "# 茶\nSee [[London]].\n"}
    resp = client.put("/page", json=edit)
    assert resp.status_code == 200
    body = resp.json()
    assert body["saved"] is True
    assert body["links"] == {"London": "2_Wiki/London.md"}
    assert isinstance(body["modified"], (int, float))
    assert client.put("/page", json={**edit, "content": "stale"}).status_code == 409
    assert (vault / path).read_bytes() == "# 茶\nSee [[London]].\n".encode("utf-8")


def test_edit_vault_note_preserves_crlf_across_consecutive_saves(
    client: TestClient, vault: Path
) -> None:
    path = "2_Wiki/Tea.md"
    initial = "Line 1\r\nLine 2\r\n"
    (vault / path).write_bytes(initial.encode("utf-8"))

    first = "Line 1\r\nUpdated\r\n"
    r1 = client.put("/page", json={"path": path, "original": initial, "content": first})
    assert r1.status_code == 200
    assert (vault / path).read_bytes() == first.encode("utf-8")

    second = "Line 1\r\nUpdated\r\nSee [London](London.md)\r\n"
    r2 = client.put("/page", json={"path": path, "original": first, "content": second})
    assert r2.status_code == 200
    assert r2.json()["links"] == {"London.md": "2_Wiki/London.md"}
    assert (vault / path).read_bytes() == second.encode("utf-8")


@pytest.mark.parametrize(
    "path", ["../outside.md", ".state/private.md", "missing.md", "index.txt"]
)
def test_edit_rejects_invalid_target(client: TestClient, path: str) -> None:
    assert (
        client.put(
            "/page", json={"path": path, "original": "", "content": "x"}
        ).status_code
        == 400
    )


async def test_history_change_and_restore(client: TestClient, vault: Path):
    history = client.history
    await history.start()
    _write(vault, "2_Wiki/Tea.md", "Green tea now.\nNo more oolong.\n")
    await history.commit("Tidy-up: Tea changed")

    changes = client.get("/history", params={"path": "2_Wiki/Tea.md"}).json()
    assert changes["available"]
    newest, first = changes["changes"]
    assert newest["subject"] == "Tidy-up: Tea changed"
    assert (newest["added"], newest["deleted"]) == (2, 1)
    assert newest["device"] == "PC"

    change = client.get(
        "/change", params={"path": "2_Wiki/Tea.md", "rev": newest["sha"]}
    ).json()
    assert "+Green tea now." in change["patch"]

    # A hand edit not yet committed is kept as its own commit before the restore.
    _write(vault, "2_Wiki/Tea.md", "Hand edit.\n")
    done = client.post(
        "/restore", content=json.dumps({"path": "2_Wiki/Tea.md", "rev": first["sha"]})
    ).json()

    assert done["outcome"] == "restored"
    assert (vault / "2_Wiki/Tea.md").read_text().startswith("Oolong")
    log = await history.log(3)
    assert [c.author for c in log] == ["You", "Outside Suzent", "Suzent"]
    assert log[0].subject.startswith("Restore 2_Wiki/Tea.md")
    assert await history.own_commits_since(None) < len(await history.log(10))


def test_restore_refuses_hidden_paths(client: TestClient):
    response = client.post(
        "/restore", content=json.dumps({"path": ".obsidian/app.json", "rev": "HEAD"})
    )
    assert response.status_code == 400


def test_links_out_of_the_vault_or_into_hidden_folders_are_left_out(
    vault: Path, tmp_path: Path
):
    outside = tmp_path / "outside.md"
    outside.write_text("london secret outside\n")
    (vault / "alias.md").symlink_to(outside)
    (vault / "state-alias.md").symlink_to(
        vault / ".state/devices/PC/logs/2026-12-01.md"
    )
    (vault / "tea-alias.md").symlink_to(vault / "2_Wiki/Tea.md")

    paths = [f.path for f in vault_browser.list_files(vault)[0]]
    assert "alias.md" not in paths and "state-alias.md" not in paths
    assert "tea-alias.md" in paths
    assert all(
        "secret" not in r["snippet"] for r in vault_browser.search(vault, "secret")
    )
    assert vault_browser.search(vault, "london secret") == []
    for bad in ("alias.md", "state-alias.md"):
        with pytest.raises(vault_browser.BrowserError):
            vault_browser.page_path(vault, bad)
