"""A phone reaches the user's other computers through the one it paired with."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from suzent.api.access import FOR_PHONE_HEADER
from suzent.api.router import resource_routes
from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.mobile import computers
from suzent.mobile.identity import PRESET_PERMISSIONS
from suzent.mobile.pairing import ClientGrant, ClientPermissions, PairingStore
from suzent.mobile.tls import MobileGateway
from suzent.nodes.peer_store import PeerGrantStore
from suzent.routes import node_routes

FULL = PRESET_PERMISSIONS["full"].model_dump()


def _app(tmp_path: Path) -> Starlette:
    app = Starlette(routes=resource_routes)
    app.state.mobile_store = PairingStore(tmp_path / "devices.json")
    app.state.peer_store = PeerGrantStore(path=tmp_path / "peers.json")
    app.add_middleware(AuthBoundaryMiddleware)
    return app


def _pair(app: Starlette, permissions: dict) -> str:
    store = app.state.mobile_store
    invite = store.invite()
    claim = store.claim(invite["pairing_id"], invite["invitation"], "Pixel", "android")
    store.decide(invite["pairing_id"], ClientPermissions(**permissions))
    return store.collect(invite["pairing_id"], claim["pickup_secret"])["token"]


def _phone_header(**permissions: object) -> str:
    grant = ClientGrant(
        device_id="phone-1",
        display_name="Pixel",
        platform="android",
        approved_at=1.0,
        permissions=ClientPermissions(**permissions),
    )
    return base64.urlsafe_b64encode(grant.model_dump_json().encode()).decode()


def _full_tokens(app: Starlette) -> None:
    app.state.node_manager = SimpleNamespace(
        device_store=SimpleNamespace(
            verify=lambda value: {"scope": "full"} if value == "desk-token" else None
        )
    )


def test_other_computer_answers_a_passed_on_phone_as_that_phone(tmp_path):
    app = _app(tmp_path)
    _full_tokens(app)
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        as_host = client.get(
            "/api/v1/capabilities", headers={"Authorization": "Bearer desk-token"}
        )
        as_phone = client.get(
            "/api/v1/capabilities",
            headers={
                "Authorization": "Bearer desk-token",
                FOR_PHONE_HEADER: _phone_header(all_chats=True),
            },
        )
    assert "updateChat" in as_host.json()["operations"]
    assert as_phone.status_code == 200
    assert "updateChat" not in as_phone.json()["operations"]
    assert "send" not in as_phone.json()["operations"]


def test_only_a_full_computer_token_may_pass_on_a_phone(tmp_path):
    app = _app(tmp_path)
    _full_tokens(app)
    header = {FOR_PHONE_HEADER: _phone_header(**FULL)}
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        assert (
            client.get(
                "/api/v1/capabilities",
                headers={"Authorization": "Bearer other", **header},
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/api/v1/capabilities",
                headers={"Authorization": "Bearer desk-token", FOR_PHONE_HEADER: "x"},
            ).status_code
            == 400
        )
    with TestClient(MobileGateway(app), client=("127.0.0.1", 1234)) as client:
        assert (
            client.get(
                "/api/v1/capabilities",
                headers={"Authorization": "Bearer desk-token", **header},
            ).status_code
            == 401
        )


def _identity(phone_key: str | None, here_preset: str = "full"):
    members = {"here": SimpleNamespace(preset=here_preset)}
    if phone_key:
        members[phone_key] = SimpleNamespace(preset="full")
    body = SimpleNamespace(device=members.get)
    return SimpleNamespace(
        roster=lambda: SimpleNamespace(body=body),
        device=SimpleNamespace(public_hex="here"),
    )


def _grant(device_key: str | None = "phone-key", **permissions: object) -> ClientGrant:
    return ClientGrant(
        device_id="phone-1",
        display_name="Pixel",
        platform="android",
        approved_at=1.0,
        permissions=ClientPermissions(**(permissions or FULL)),
        device_key=device_key,
    )


@pytest.mark.parametrize(
    ("grant", "identity", "allowed"),
    [
        (_grant(), _identity("phone-key"), True),
        (_grant(device_key=None), _identity("phone-key"), False),
        (_grant(), _identity(None), False),
        (_grant(), _identity("phone-key", here_preset="chat"), False),
        (_grant(all_chats=True, send=True), _identity("phone-key"), False),
        (None, _identity("phone-key"), False),
    ],
)
def test_who_may_switch(grant, identity, allowed):
    assert computers.may_switch(grant, identity) is allowed


def _desk(app: Starlette) -> str:
    return app.state.peer_store.add(
        "Desk", "http://desk.example", "desk-token", node_identity="identity:abc"
    )


def test_phone_requests_are_passed_on_with_this_computers_access(tmp_path, monkeypatch):
    app = _app(tmp_path)
    credential = _pair(app, FULL)
    peer_id = _desk(app)
    seen: list[httpx.Request] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"chats": []})

    monkeypatch.setattr(computers, "may_switch", lambda grant, identity: True)
    monkeypatch.setattr(
        node_routes,
        "peer_client",
        lambda peer, **kwargs: httpx.AsyncClient(
            transport=httpx.MockTransport(upstream), **kwargs
        ),
    )
    with TestClient(MobileGateway(app), client=("127.0.0.1", 1234)) as client:
        response = client.get(
            f"/api/v1/computers/{peer_id}/chats?limit=5",
            headers={"Authorization": f"Bearer {credential}"},
        )
        nested = client.get(
            f"/api/v1/computers/{peer_id}/computers/{peer_id}/chats",
            headers={"Authorization": f"Bearer {credential}"},
        )

    assert response.status_code == 200
    assert response.json() == {"chats": []}
    assert nested.status_code == 404
    (request,) = seen
    assert str(request.url) == "http://desk.example/api/v1/chats?limit=5"
    assert request.headers["authorization"] == "Bearer desk-token"
    phone = json.loads(base64.urlsafe_b64decode(request.headers[FOR_PHONE_HEADER]))
    assert phone["display_name"] == "Pixel"
    assert phone["permissions"] == {**FULL, "chat_ids": []}


def test_phones_that_may_not_switch_are_refused(tmp_path, monkeypatch):
    app = _app(tmp_path)
    credential = _pair(app, {"all_chats": True})
    peer_id = _desk(app)
    monkeypatch.setattr(computers, "identity_store", lambda: _identity("phone-key"))
    headers = {"Authorization": f"Bearer {credential}"}
    with TestClient(MobileGateway(app), client=("127.0.0.1", 1234)) as client:
        assert (
            client.get(
                f"/api/v1/computers/{peer_id}/chats", headers=headers
            ).status_code
            == 403
        )
        listed = client.get("/api/v1/computers", headers=headers).json()
    assert listed == {"computers": [], "can_switch": False}
