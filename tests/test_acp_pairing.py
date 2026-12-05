"""Inbound authorization lifecycle and local approval boundary."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from starlette.applications import Starlette

from suzent.acp import login, pairing
from suzent.routes.acp_pairing_routes import acp_pairing_routes

SECRET = "a" * 43


def test_pairing_persistence_revocation_and_token_proof(tmp_path):
    store = pairing.ACPPairingStore(tmp_path / "grants.json")
    pending = store.begin("Editor", SECRET)
    assert store.verify(SECRET) is None
    with pytest.raises(ValueError):
        store.collect(pending["request_id"], "wrong")
    store.decide(pending["request_id"], True)
    assert store.collect(pending["request_id"], SECRET) == {"status": "approved"}
    grant = store.verify(SECRET)
    assert grant.expires_at is None
    assert SECRET not in store.path.read_text()
    restored = pairing.ACPPairingStore(store.path)
    assert restored.verify(SECRET) == grant
    with pytest.raises(ValueError):
        restored.begin("Another editor", SECRET)
    store.revoke(grant.grant_id)
    assert store.verify(SECRET) is None
    with pytest.raises(ValueError):
        store.collect(pending["request_id"], SECRET)


def test_expired_uncollected_approval_and_cancel(tmp_path, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(pairing.time, "time", lambda: now)
    store = pairing.ACPPairingStore(tmp_path / "grants.json")
    request = store.begin("Editor", SECRET)
    store.decide(request["request_id"], True)
    now += 301
    assert store.verify(SECRET) is None
    assert store.pending() == []
    with pytest.raises(ValueError):
        store.collect(request["request_id"], SECRET)
    request = store.begin("Other", "b" * 43)
    store.decide(request["request_id"], True)
    store.cancel(request["request_id"], "b" * 43)
    assert store.verify("b" * 43) is None


@pytest.mark.asyncio
async def test_http_pairing_flow(tmp_path):
    app = Starlette(routes=acp_pairing_routes)
    app.state.acp_pairing = pairing.ACPPairingStore(tmp_path / "grants.json")
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1234))
    headers = {"Authorization": f"Bearer {SECRET}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as client:
        assert (
            await client.post("/acp/auth/verify", headers=headers)
        ).status_code == 401
        response = await client.post(
            "/acp/auth/pair", json={"client_name": "Editor"}, headers=headers
        )
        assert response.status_code == 201
        assert response.headers["cache-control"] == "no-store"
        request_id = response.json()["request_id"]
        path = f"/acp/auth/requests/{request_id}"
        assert (
            await client.post(path + "/decide", json={"approved": "false"})
        ).status_code == 400
        assert (
            await client.post(path + "/decide", json={"approved": True})
        ).status_code == 200
        assert (await client.post(path + "/collect", headers=headers)).json()[
            "status"
        ] == "approved"
        grant = (await client.post("/acp/auth/verify", headers=headers)).json()[
            "grant_id"
        ]
        assert SECRET not in (await client.get("/acp/auth/status")).text
        await client.delete(f"/acp/auth/grants/{grant}")
        assert (
            await client.post("/acp/auth/verify", headers=headers)
        ).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "remote,host,origin",
    [
        ("192.0.2.1", "localhost", None),
        ("127.0.0.1", "attacker.example", None),
        ("127.0.0.1", "localhost", "https://attacker.example"),
        ("127.0.0.1", "localhost", "null"),
    ],
)
async def test_approval_rejects_remote_or_untrusted_browser(
    tmp_path, remote, host, origin
):
    app = Starlette(routes=acp_pairing_routes)
    app.state.acp_pairing = pairing.ACPPairingStore(tmp_path / "grants.json")
    transport = httpx.ASGITransport(app=app, client=(remote, 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url=f"http://{host}"
    ) as client:
        result = await client.get(
            "/acp/auth/status", headers={"Origin": origin} if origin else {}
        )
        assert result.status_code == 403


def test_credential_roundtrip_and_corrupt_file(tmp_path, monkeypatch):
    path = tmp_path / "credential.json"
    monkeypatch.setattr(login, "credential_path", lambda *_: path)
    login.save_credential(path, SECRET)
    assert login.load_credential("http://localhost", "Editor") == SECRET
    for malformed in ["invalid", "[]", "null", json.dumps({"dpapi": "bad"})]:
        path.write_text(malformed)
        assert login.load_credential("http://localhost", "Editor") == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("decision,expected", [("approved", 0), ("denied", 1)])
async def test_terminal_login_exit_and_cleanup(
    tmp_path, monkeypatch, decision, expected
):
    client = AsyncMock()
    client.base_url = "http://localhost:25314"
    client.post.side_effect = [
        {"request_id": "request", "code": "ABC123"},
        {"status": decision},
        {},
    ]
    monkeypatch.setattr(login, "AsyncBaseClient", lambda *_: client)
    path = tmp_path / "credential.json"
    monkeypatch.setattr(login, "credential_path", lambda *_: path)
    output, opened = [], []
    assert (
        await login.terminal_login(
            None,
            "Editor",
            report=output.append,
            open_url=lambda url: opened.append(url) or True,
        )
        == expected
    )
    assert path.exists() == (expected == 0)
    assert opened == ["http://localhost:25314/acp/approve/request"]
    assert "ABC123" in output[0]
    assert "Opened the approval page" in output[0]
    assert client.post.call_count == (2 if expected == 0 else 3)
    client.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_terminal_login_prints_url_when_no_browser(tmp_path, monkeypatch):
    client = AsyncMock()
    client.base_url = "http://127.0.0.1:13307"
    client.post.side_effect = [
        {"request_id": "request", "code": "ABC123"},
        {"status": "denied"},
        {},
    ]
    monkeypatch.setattr(login, "AsyncBaseClient", lambda *_: client)

    def broken(_url: str) -> bool:
        raise OSError("no display")

    output = []
    assert (
        await login.terminal_login(
            None, "Editor", report=output.append, open_url=broken
        )
        == 1
    )
    assert "Open this page in a browser" in output[0]
    assert "http://127.0.0.1:13307/acp/approve/request" in output[0]


def test_local_credentials_survive_port_changes(tmp_path, monkeypatch):
    monkeypatch.setattr("suzent.config.USER_CONFIG_DIR", tmp_path)
    first = login.credential_path("http://localhost:13307", "Editor")
    assert first == login.credential_path("http://127.0.0.1:25314/", "Editor")
    assert first != login.credential_path("http://localhost:13307", "Other")
    assert first != login.credential_path("https://suzent.example", "Editor")
    legacy = login._legacy_credential_path("http://localhost:13307", "Editor")
    login.save_credential(legacy, SECRET)
    assert login.load_credential("http://localhost:13307", "Editor") == SECRET
    assert login.load_credential("http://localhost:25314", "Editor") == ""
    login.save_credential(first, "b" * 43)
    assert login.load_credential("http://localhost:25314", "Editor") == "b" * 43


def test_store_follows_grants_written_by_another_instance(tmp_path):
    path = tmp_path / "grants.json"
    first, second = pairing.ACPPairingStore(path), pairing.ACPPairingStore(path)
    request = first.begin("Editor", SECRET)
    first.decide(request["request_id"], True)
    first.collect(request["request_id"], SECRET)
    grant = second.verify(SECRET)
    assert grant is not None
    request = second.begin("Other", "b" * 43)
    second.decide(request["request_id"], True)
    second.collect(request["request_id"], "b" * 43)
    first.revoke(grant.grant_id)
    assert second.verify(SECRET) is None
    assert second.verify("b" * 43) is not None
    assert first.verify("b" * 43) is not None


def test_pending_listing_hides_page_token(tmp_path):
    store = pairing.ACPPairingStore(tmp_path / "grants.json")
    request = store.begin("Editor", SECRET)
    assert "csrf" not in request
    assert all("csrf" not in item for item in store.pending())
    csrf = store.approval(request["request_id"])["csrf"]
    with pytest.raises(ValueError):
        store.decide(request["request_id"], True, csrf="wrong")
    store.decide(request["request_id"], True, csrf=csrf)
    with pytest.raises(ValueError):
        store.approval(request["request_id"])


def _page_token(page: str) -> str:
    return page.split('name=csrf value="', 1)[1].split('"', 1)[0]


@pytest.mark.asyncio
async def test_browser_approval_page(tmp_path):
    app = Starlette(routes=acp_pairing_routes)
    app.state.acp_pairing = pairing.ACPPairingStore(tmp_path / "grants.json")
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1234))
    headers = {"Authorization": f"Bearer {SECRET}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost:25314"
    ) as client:
        pending = (
            await client.post(
                "/acp/auth/pair",
                json={"client_name": "<Editor>"},
                headers=headers,
            )
        ).json()
        path = f"/acp/approve/{pending['request_id']}"
        page = await client.get(path)
        assert page.status_code == 200
        assert pending["code"] in page.text
        assert "&lt;Editor&gt;" in page.text and "<Editor>" not in page.text
        assert SECRET not in page.text
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["cache-control"] == "no-store"
        csrf = _page_token(page.text)
        origin = {"Origin": "http://localhost:25314"}

        for form, status in [
            ({"decision": "approve", "confirm": "yes"}, 400),
            ({"decision": "approve", "csrf": "wrong", "confirm": "yes"}, 400),
            ({"decision": "approve", "csrf": csrf}, 400),
            ({"decision": "maybe", "csrf": csrf}, 400),
        ]:
            response = await client.post(path, data=form, headers=origin)
            assert response.status_code == status
        assert (
            await client.post(
                path,
                data={"decision": "approve", "csrf": csrf, "confirm": "yes"},
                headers={"Origin": "https://attacker.example"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/acp/auth/requests/{pending['request_id']}/collect", headers=headers
            )
        ).json()["status"] == "pending"

        approved = await client.post(
            path,
            data={"decision": "approve", "csrf": csrf, "confirm": "yes"},
            headers=origin,
        )
        assert approved.status_code == 200
        assert "Editor approved" in approved.text
        replay = await client.post(
            path,
            data={"decision": "approve", "csrf": csrf, "confirm": "yes"},
            headers=origin,
        )
        assert replay.status_code == 400
        assert (await client.get(path)).status_code == 404
        assert (
            await client.post(
                f"/acp/auth/requests/{pending['request_id']}/collect", headers=headers
            )
        ).json()["status"] == "approved"


@pytest.mark.asyncio
async def test_browser_denial_needs_no_confirmation(tmp_path):
    app = Starlette(routes=acp_pairing_routes)
    app.state.acp_pairing = pairing.ACPPairingStore(tmp_path / "grants.json")
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1:25314"
    ) as client:
        pending = (
            await client.post(
                "/acp/auth/pair",
                json={"client_name": "Editor"},
                headers={"Authorization": f"Bearer {SECRET}"},
            )
        ).json()
        path = f"/acp/approve/{pending['request_id']}"
        csrf = _page_token((await client.get(path)).text)
        denied = await client.post(path, data={"decision": "deny", "csrf": csrf})
        assert denied.status_code == 200
        assert app.state.acp_pairing.verify(SECRET) is None


@pytest.mark.asyncio
async def test_browser_approval_page_rejects_remote_callers(tmp_path):
    app = Starlette(routes=acp_pairing_routes)
    app.state.acp_pairing = pairing.ACPPairingStore(tmp_path / "grants.json")
    request = app.state.acp_pairing.begin("Editor", SECRET)
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 1234))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as client:
        response = await client.get(f"/acp/approve/{request['request_id']}")
        assert response.status_code == 403
