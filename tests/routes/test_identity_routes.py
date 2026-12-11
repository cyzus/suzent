import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.identity.device import DeviceIdentity
from suzent.identity.rejoin import Rejoin, RejoinInbox, RejoinState
from suzent.identity.store import IdentityStore
from suzent.routes import identity_routes as routes


LOCAL = {"x-suzent-identity": "1"}


@pytest.fixture
def store(monkeypatch, tmp_path) -> IdentityStore:
    store = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()),
        tmp_path / "identity.json",
    )
    monkeypatch.setattr(routes, "get_identity_store", lambda: store)
    rejoin = Rejoin(
        store,
        RejoinState(tmp_path / "identity.rejoin.json"),
        RejoinInbox(tmp_path / "identity.rejoin-dismissed.json"),
    )
    monkeypatch.setattr(routes, "get_rejoin", lambda: rejoin)
    return store


def _client(monkeypatch, local: bool = True) -> TestClient:
    monkeypatch.setattr(routes, "local_setup_request", lambda _request: local)
    app = Starlette(
        routes=[
            Route("/identity", routes.identity_state, methods=["GET"]),
            Route("/identity", routes.identity_create, methods=["POST"]),
            Route("/identity/profile", routes.identity_rename, methods=["POST"]),
            Route("/identity/upgrade", routes.identity_upgrade, methods=["POST"]),
            Route("/identity/rejoin", routes.identity_rejoin_request, methods=["GET"]),
            Route(
                "/identity/rejoin/answer",
                routes.identity_rejoin_answer,
                methods=["POST"],
            ),
            Route(
                "/identity/rejoin/requests",
                routes.identity_rejoin_requests,
                methods=["GET"],
            ),
            Route(
                "/identity/rejoin/requests",
                routes.identity_rejoin_decide,
                methods=["POST"],
            ),
            Route(
                "/identity/rejoin/offer", routes.identity_rejoin_offer, methods=["POST"]
            ),
            Route("/identity/leave", routes.identity_leave, methods=["POST"]),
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
    assert [d["name"] for d in identity["devices"]] == ["Laptop"]
    assert identity["devices"][0]["this_device"] is True


def test_changes_need_the_local_app(monkeypatch, store) -> None:
    client = _client(monkeypatch, local=False)

    assert (
        client.post("/identity", json={"name": "Suzy"}, headers=LOCAL).status_code
        == 403
    )
    store.create("Suzy")
    assert (
        client.post("/identity/profile", json={"name": "X"}, headers=LOCAL).status_code
        == 403
    )
    assert client.get("/identity").status_code == 200
    local = _client(monkeypatch)
    assert local.post("/identity/profile", json={"name": "X"}).status_code == 403


def test_rename_preset_and_revoke(monkeypatch, store) -> None:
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


def _key_client(monkeypatch, tmp_path):
    import suzent.core.secrets as secrets_module
    import suzent.identity.key_ledger as ledger_module
    from suzent.core.secrets import SecretManager
    from suzent.identity.key_ledger import KeyLedger

    class Backend(dict):
        def set(self, key, value):
            self[key] = value

        def delete(self, key):
            self.pop(key, None)

        def list_keys(self):
            return list(self)

    names = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY"]
    for name in names:
        # Set first so the delete is recorded and undone: saving a key exports it.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setattr(ledger_module, "shareable_key_names", lambda: names)
    monkeypatch.setattr(ledger_module, "provider_label", lambda name: name[:6])
    monkeypatch.setattr(
        "suzent.core.providers.helpers.invalidate_default_model_cache", lambda: None
    )
    secrets = SecretManager(Backend())
    ledger = KeyLedger(tmp_path / "keys.json")
    monkeypatch.setattr(secrets_module, "get_secret_manager", lambda: secrets)
    monkeypatch.setattr(ledger_module, "get_key_ledger", lambda: ledger)
    monkeypatch.setattr(routes, "local_setup_request", lambda _request: True)
    app = Starlette(
        routes=[
            Route(
                "/identity/devices/{device_key}",
                routes.identity_revoke_device,
                methods=["DELETE"],
            ),
            Route("/identity/leave", routes.identity_leave, methods=["POST"]),
            Route("/identity/keys/status", routes.identity_keys_status),
            Route("/identity/keys/local", routes.identity_keys_local, methods=["POST"]),
        ]
    )
    return TestClient(app), secrets, ledger


def test_api_key_status_local_switch_and_revoke_warning(
    monkeypatch, store, tmp_path
) -> None:
    client, secrets, ledger = _key_client(monkeypatch, tmp_path)
    store.create("Suzy", "Laptop")
    other = DeviceIdentity(Ed25519PrivateKey.generate())
    store.link(other.public_hex, "Desktop")
    secrets.set_backend_only("OPENAI_API_KEY", "sk")
    secrets.set_backend_only("ANTHROPIC_API_KEY", "ant")
    sent = {"ANTHROPIC_API_KEY": {"v": 5, "by": other.public_hex, "value": "ant2"}}
    ledger.apply(secrets, sent)
    ledger.note_records(other.public_hex, sent)

    status = client.get("/identity/keys/status", headers=LOCAL).json()
    rows = {row["name"]: row for row in status["keys"]}
    assert rows["ANTHROPIC_API_KEY"]["from_device"] == "Desktop"
    assert rows["OPENAI_API_KEY"]["from_device"] is None
    assert status["received"] == 1

    assert (
        client.post(
            "/identity/keys/local",
            json={"name": "OPENAI_API_KEY", "local_only": True},
            headers=LOCAL,
        ).status_code
        == 200
    )
    assert ledger.entry("OPENAI_API_KEY").local_only
    assert (
        client.post(
            "/identity/keys/local",
            json={"name": "HOME", "local_only": True},
            headers=LOCAL,
        ).status_code
        == 400
    )

    revoked = client.delete(f"/identity/devices/{other.public_hex}", headers=LOCAL)
    # Only the key the desktop was seen holding counts.
    assert revoked.json()["api_keys_at_risk"] == 1


def test_revoking_a_device_that_never_got_keys_warns_of_none(
    monkeypatch, store, tmp_path
) -> None:
    client, secrets, ledger = _key_client(monkeypatch, tmp_path)
    store.create("Suzy", "Laptop")
    other = DeviceIdentity(Ed25519PrivateKey.generate())
    store.link(other.public_hex, "Phone")
    secrets.set_backend_only("OPENAI_API_KEY", "sk")
    ledger.refresh(secrets, store.device.public_hex)

    revoked = client.delete(f"/identity/devices/{other.public_hex}", headers=LOCAL)
    assert revoked.json()["api_keys_at_risk"] == 0


def test_leaving_can_forget_received_keys(monkeypatch, store, tmp_path) -> None:
    client, secrets, ledger = _key_client(monkeypatch, tmp_path)
    store.create("Suzy", "Laptop")
    secrets.set_backend_only("OPENAI_API_KEY", "sk-own")
    ledger.refresh(secrets, store.device.public_hex)
    ledger.apply(secrets, {"ANTHROPIC_API_KEY": {"v": 5, "by": "x", "value": "ant"}})

    left = client.post("/identity/leave", json={"forget_keys": True}, headers=LOCAL)

    assert left.json()["forgot_keys"] == 1
    assert secrets.get_backend_only("ANTHROPIC_API_KEY") is None
    assert secrets.get_backend_only("OPENAI_API_KEY") == "sk-own"


def test_a_new_identity_is_post_quantum_and_a_restored_one_is_not(
    monkeypatch, store, tmp_path
) -> None:
    client = _client(monkeypatch)
    created = client.post("/identity", json={"name": "Suzy"}, headers=LOCAL).json()
    identity = created["identity"]
    assert identity["post_quantum"] is True
    assert identity["fingerprint"] == store.roster().body.hybrid_id[:16]
    assert identity["legacy_fingerprint"] is None
    assert identity["upgrade"] is None

    other = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / "other.json"
    )
    monkeypatch.setattr(routes, "get_identity_store", lambda: other)
    restored = client.post(
        "/identity",
        json={"name": "Suzy", "phrase": created["phrase"]},
        headers=LOCAL,
    ).json()["identity"]
    assert restored["post_quantum"] is False
    assert restored["user_key"] == identity["user_key"]
    assert restored["fingerprint"] != identity["fingerprint"]
    assert restored["upgrade"] == {"blocked": [], "classical": []}


def test_upgrade_from_the_phrase(monkeypatch, store) -> None:
    from suzent.identity import keys

    client = _client(monkeypatch)
    phrase = store.create("Suzy", "Laptop").phrase
    waiting = DeviceIdentity(Ed25519PrivateKey.generate())
    phone = DeviceIdentity(Ed25519PrivateKey.generate())
    store.link(waiting.public_hex, "Work PC")
    store.link(phone.public_hex, "Old iPhone", "chat", can_link=False, platform="ios")

    state = client.get("/identity").json()["identity"]
    assert state["post_quantum"] is False
    assert state["upgrade"] == {"blocked": ["Work PC"], "classical": ["Old iPhone"]}
    blocked = client.post("/identity/upgrade", json={"phrase": phrase}, headers=LOCAL)
    assert blocked.status_code == 409
    assert blocked.json()["devices"] == ["Work PC"]

    peer = IdentityStore(waiting, store._path.parent / "peer.json")
    store.learn_pq_key(waiting.public_hex, peer.pq_announcement())
    wrong = client.post(
        "/identity/upgrade", json={"phrase": "abandon " * 23 + "art"}, headers=LOCAL
    )
    assert wrong.status_code == 400

    upgraded = client.post(
        "/identity/upgrade", json={"phrase": phrase}, headers=LOCAL
    ).json()["identity"]
    assert upgraded["post_quantum"] is True
    assert upgraded["upgrade"] is None
    assert upgraded["legacy_fingerprint"] == keys.fingerprint(upgraded["user_key"])
    flags = {d["name"]: d["classical_only"] for d in upgraded["devices"]}
    assert flags == {"Laptop": False, "Work PC": False, "Old iPhone": True}


def test_a_restored_computer_asks_and_takes_the_offer(monkeypatch, store, tmp_path):
    from suzent.identity.rejoin import check_request

    client = _client(monkeypatch)
    assert client.get("/identity/rejoin").status_code == 404

    laptop = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / "laptop.json"
    )
    phrase = laptop.create("Suzy", "Laptop").phrase
    client.post(
        "/identity",
        json={"name": "Suzy", "device_name": "New PC", "phrase": phrase},
        headers=LOCAL,
    )
    assert client.get("/identity").json()["rejoin"] == {"offer": None}

    request = client.get("/identity/rejoin").json()
    inbox = RejoinInbox(tmp_path / "laptop.dismissed.json")
    inbox.add(check_request(laptop, request))
    inbox.accept(laptop, store.device.public_hex)
    [(_, answer, _)] = inbox.pending_answers()

    assert client.post("/identity/rejoin/answer", json={"x": 1}).status_code == 400
    assert client.post("/identity/rejoin/answer", json=answer).status_code == 200
    offered = client.get("/identity").json()["rejoin"]["offer"]
    assert offered == {"by": "Laptop", "devices": ["Laptop"]}

    state = client.post(
        "/identity/rejoin/offer", json={"accept": True}, headers=LOCAL
    ).json()
    assert state["rejoin"] is None
    assert {d["name"] for d in state["identity"]["devices"]} == {"Laptop", "New PC"}
    assert client.get("/identity/rejoin").status_code == 404


def test_old_devices_list_and_answer_requests(monkeypatch, store, tmp_path):
    from suzent.identity.rejoin import check_request

    client = _client(monkeypatch)
    phrase = store.create("Suzy", "Laptop").phrase
    restored = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / "new.json"
    )
    restored.create("Suzy", "New PC", phrase)
    asking = RejoinState(tmp_path / "new.rejoin.json")
    asking.start()
    routes.get_rejoin().inbox.add(check_request(store, asking.request(restored)))

    assert client.get("/identity/rejoin/requests").status_code == 403
    listed = client.get("/identity/rejoin/requests", headers=LOCAL).json()
    assert [r["name"] for r in listed["requests"]] == ["New PC"]

    state = client.post(
        "/identity/rejoin/requests",
        json={"device_key": restored.device.public_hex, "accept": True},
        headers=LOCAL,
    ).json()
    assert state["requests"] == []
    assert "New PC" in {d["name"] for d in state["identity"]["devices"]}
