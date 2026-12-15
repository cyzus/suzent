"""A phone in the roster pairs directly with the user's other computers."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from suzent.api.router import resource_routes
from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.mobile import computers
from suzent.mobile.identity import PRESET_PERMISSIONS
from suzent.mobile.pairing import ClientGrant, ClientPermissions, PairingStore
from suzent.mobile.tls import MobileGateway
from suzent.nodes.peer_store import PeerGrantStore
from suzent.relay import peer_client

FULL = PRESET_PERMISSIONS["full"].model_dump()
CHAT = PRESET_PERMISSIONS["chat"].model_dump()
FINGERPRINT = "ab" * 32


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
    token = store.collect(invite["pairing_id"], claim["pickup_secret"])["token"]
    store.bind_key(store.verify(token).device_id, "phone-key")
    return token


def _identity(
    phone_preset: str | None = "chat", here_preset: str = "full", revoked=()
) -> SimpleNamespace:
    members = {"here": SimpleNamespace(preset=here_preset)}
    if phone_preset:
        members["phone-key"] = SimpleNamespace(preset=phone_preset)
    body = SimpleNamespace(device=members.get, revoked=list(revoked))
    return SimpleNamespace(
        roster=lambda: SimpleNamespace(body=body),
        device=SimpleNamespace(public_hex="here"),
    )


def _grant(device_key: str | None = "phone-key") -> ClientGrant:
    return ClientGrant(
        device_id="phone-1",
        display_name="Pixel",
        platform="android",
        approved_at=1.0,
        permissions=ClientPermissions(**CHAT),
        device_key=device_key,
    )


@pytest.mark.parametrize(
    ("grant", "identity", "preset"),
    [
        (_grant(), _identity("chat"), "chat"),
        (_grant(), _identity("read"), "read"),
        (_grant(device_key=None), _identity(), None),
        (_grant(), _identity(None), None),
        (_grant(), _identity(revoked=["phone-key"]), None),
        (_grant(), _identity(here_preset="chat"), None),
        (None, _identity(), None),
    ],
)
def test_which_phones_may_reach_other_computers(grant, identity, preset):
    assert computers.roster_preset(grant, identity) == preset


def _invitation(**changes: object) -> dict:
    return {
        "pairing_id": "a" * 32,
        "invitation": "s" * 43,
        "expires_at": 1900000000.5,
        "approval": "phone",
        "origins": ["https://192.168.1.9:8443", "https://10.0.0.9:8443"],
        "tls": {"version": 1, "ca_certificate": "x", "fingerprint": FINGERPRINT},
        "relay": {"url": "https://relay.example", "channel": "c"},
        **changes,
    }


def test_the_invitation_reads_like_the_qr_code():
    payload = json.loads(computers.pairing_payload(_invitation()))
    assert payload == {
        "type": "suzent.mobile",
        "pairing_protocol": 3,
        "origin": "https://192.168.1.9:8443",
        "origins": ["https://10.0.0.9:8443"],
        "pairing_id": "a" * 32,
        "invitation": "s" * 43,
        "approval": "phone",
        "relay": {"url": "https://relay.example", "channel": "c"},
        "tls_fingerprint": FINGERPRINT,
        "expires_at": 1900000000,
    }
    with pytest.raises(ValueError):
        computers.pairing_payload(_invitation(tls=None))


def _desk(app: Starlette) -> str:
    return app.state.peer_store.add(
        "Desk", "http://desk.example", "desk-token", node_identity="identity:abc"
    )


def test_the_other_computer_invites_the_phone_with_its_roster_preset(
    tmp_path, monkeypatch
):
    app = _app(tmp_path)
    credential = _pair(app, CHAT)
    peer_id = _desk(app)
    seen: list[httpx.Request] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json=_invitation())

    monkeypatch.setattr(computers, "identity_store", lambda: _identity("chat"))
    monkeypatch.setattr(
        peer_client,
        "peer_client",
        lambda peer, **kwargs: httpx.AsyncClient(
            transport=httpx.MockTransport(upstream), **kwargs
        ),
    )
    with TestClient(MobileGateway(app), client=("127.0.0.1", 1234)) as client:
        response = client.post(
            f"/api/v1/computers/{peer_id}/invitation",
            headers={"Authorization": f"Bearer {credential}"},
        )
        missing = client.post(
            "/api/v1/computers/nope/invitation",
            headers={"Authorization": f"Bearer {credential}"},
        )

    assert response.status_code == 200
    assert json.loads(response.json()["payload"])["pairing_id"] == "a" * 32
    assert response.json()["name"] == "Desk"
    assert missing.status_code == 404
    (request,) = seen
    assert str(request.url) == "http://desk.example/mobile/pairing/invite"
    assert request.headers["authorization"] == "Bearer desk-token"
    assert json.loads(request.content) == {"permissions": CHAT, "local_tls": True}


def test_phones_outside_the_roster_are_refused(tmp_path, monkeypatch):
    app = _app(tmp_path)
    credential = _pair(app, CHAT)
    peer_id = _desk(app)
    monkeypatch.setattr(computers, "identity_store", lambda: _identity(None))
    headers = {"Authorization": f"Bearer {credential}"}
    with TestClient(MobileGateway(app), client=("127.0.0.1", 1234)) as client:
        refused = client.post(
            f"/api/v1/computers/{peer_id}/invitation", headers=headers
        )
        listed = client.get("/api/v1/computers", headers=headers).json()
    assert refused.status_code == 403
    assert listed == {"computers": [], "can_connect": False}
