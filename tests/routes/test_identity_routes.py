import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.core.secrets import SecretManager
from suzent.identity.device import DeviceIdentity
from suzent.identity.store import IdentityStore
from suzent.routes import identity_routes as routes


LOCAL = {"x-suzent-identity": "1"}


class MemoryBackend:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)

    def list_keys(self) -> list[str]:
        return list(self.values)


@pytest.fixture
def store(monkeypatch, tmp_path) -> IdentityStore:
    store = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()),
        SecretManager(MemoryBackend()),
        tmp_path / "identity.json",
    )
    monkeypatch.setattr(routes, "get_identity_store", lambda: store)
    return store


def _client(monkeypatch, local: bool = True) -> TestClient:
    monkeypatch.setattr(routes, "local_setup_request", lambda _request: local)
    app = Starlette(
        routes=[
            Route("/identity", routes.identity_state, methods=["GET"]),
            Route("/identity", routes.identity_create, methods=["POST"]),
            Route("/identity/profile", routes.identity_rename, methods=["POST"]),
            Route("/identity/phrase", routes.identity_reveal_phrase, methods=["POST"]),
            Route(
                "/identity/phrase/forget",
                routes.identity_forget_phrase,
                methods=["POST"],
            ),
            Route(
                "/identity/devices/{device_key}/preset",
                routes.identity_set_preset,
                methods=["POST"],
            ),
            Route(
                "/identity/devices/{device_key}",
                routes.identity_revoke_device,
                methods=["DELETE"],
            ),
        ]
    )
    return TestClient(app)


def test_create_returns_phrase_once_and_lists_this_device(monkeypatch, store) -> None:
    client = _client(monkeypatch)
    assert client.get("/identity").json()["identity"] is None

    created = client.post(
        "/identity", json={"name": "Suzy", "device_name": "Laptop"}, headers=LOCAL
    ).json()

    assert len(created["phrase"].split()) == 24
    state = client.get("/identity").json()
    assert "phrase" not in state
    identity = state["identity"]
    assert identity["profile"]["name"] == "Suzy"
    assert identity["profile"]["avatar"]["style"] == "celestial"
    assert identity["has_phrase"] is True
    assert [d["name"] for d in identity["devices"]] == ["Laptop"]
    assert identity["devices"][0]["this_device"] is True
    revealed = client.post("/identity/phrase", headers=LOCAL).json()
    assert revealed["phrase"] == created["phrase"]


def test_changes_need_the_local_app(monkeypatch, store) -> None:
    client = _client(monkeypatch, local=False)

    assert (
        client.post("/identity", json={"name": "Suzy"}, headers=LOCAL).status_code
        == 403
    )
    store.create("Suzy")
    assert client.post("/identity/phrase", headers=LOCAL).status_code == 403
    assert client.get("/identity").status_code == 200
    local = _client(monkeypatch)
    assert local.post("/identity/phrase").status_code == 403  # header missing


def test_rename_preset_revoke_and_forget(monkeypatch, store) -> None:
    client = _client(monkeypatch)
    store.create("Suzy")
    other = DeviceIdentity(Ed25519PrivateKey.generate())
    store.link(other.public_hex, "Phone")

    renamed = client.post("/identity/profile", json={"name": "Suzy C"}, headers=LOCAL)
    assert renamed.json()["identity"]["profile"]["name"] == "Suzy C"
    preset = client.post(
        f"/identity/devices/{other.public_hex}/preset",
        json={"preset": "chat"},
        headers=LOCAL,
    ).json()["identity"]["devices"][1]
    assert (preset["preset"], preset["can_link"]) == ("chat", False)
    bad = client.post(
        f"/identity/devices/{other.public_hex}/preset",
        json={"preset": "admin"},
        headers=LOCAL,
    )
    assert bad.status_code == 400
    assert (
        client.post("/identity/profile", json={"name": ""}, headers=LOCAL).status_code
        == 400
    )

    revoked = client.delete(f"/identity/devices/{other.public_hex}", headers=LOCAL)
    assert len(revoked.json()["identity"]["devices"]) == 1
    forgot = client.post("/identity/phrase/forget", headers=LOCAL).json()
    assert forgot["identity"]["has_phrase"] is False


def test_restore_does_not_echo_the_phrase(monkeypatch, store) -> None:
    from suzent.identity.user import UserKey

    client = _client(monkeypatch)
    original = UserKey.generate()

    restored = client.post(
        "/identity", json={"name": "Suzy", "phrase": original.phrase}, headers=LOCAL
    ).json()

    assert restored["phrase"] is None
    assert restored["identity"]["user_key"] == original.public_hex
    bad = client.post(
        "/identity", json={"name": "Suzy", "phrase": "zoo " * 24}, headers=LOCAL
    )
    assert bad.status_code == 400
