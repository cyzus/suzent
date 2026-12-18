import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.identity import keys
from suzent.identity.device import DeviceIdentity
from suzent.identity.roster import SignedRoster
from suzent.identity.store import IdentityStore, pq_key_message
from suzent.mobile.identity import (
    PRESET_PERMISSIONS,
    follow_roster,
    identity_payload,
    key_proof_message,
    preset_for,
)
from suzent.mobile.pairing import ClientPermissions, PairingStore
from suzent.api import resources
from suzent.routes import mobile_routes as routes


class Phone:
    def __init__(self) -> None:
        self.device = DeviceIdentity(Ed25519PrivateKey.generate())

    @property
    def key(self) -> str:
        return self.device.public_hex

    def proof(self, purpose: str, subject: str) -> str:
        return self.device.sign(key_proof_message(purpose, subject, self.key))

    def pq(self) -> dict:
        message = pq_key_message(self.key, self.device.pq_public)
        return {
            "pq_key": self.device.pq_public,
            "sig": self.device.sign(message),
            "pq_sig": self.device.pq_sign(message),
        }


@pytest.fixture
def setup(tmp_path, monkeypatch, request):
    identity = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / "identity.json"
    )
    identity.create("Suzy", "Laptop", post_quantum=getattr(request, "param", False))
    phones = PairingStore(tmp_path / "clients.json")
    identity.on_change(lambda: follow_roster(identity, phones))
    monkeypatch.setattr(routes, "get_identity_store", lambda: identity)
    app = Starlette(
        routes=[
            *routes.mobile_routes,
            Route("/mobile/client/identity", routes.client_identity, methods=["GET"]),
            Route(
                "/mobile/client/identity/join",
                routes.client_identity_join,
                methods=["POST"],
            ),
            Route(
                "/mobile/client/identity/pq-key",
                routes.client_identity_pq_key,
                methods=["POST"],
            ),
            Route(
                "/mobile/client/pairing/confirm",
                resources.confirm_pairing,
                methods=["POST"],
            ),
        ]
    )
    app.state.mobile_store = phones
    with TestClient(app) as client:
        yield identity, phones, client


def _pair(
    client,
    phones,
    phone: Phone | None,
    permissions: ClientPermissions,
    installation: str | None = None,
):
    invitation = phones.invite(permissions, "Laptop")
    body = {
        "pairing_id": invitation["pairing_id"],
        "invitation": invitation["invitation"],
        "display_name": "Suzy's iPhone",
        "platform": "ios",
        "confirm_permissions": True,
    }
    if installation:
        body["installation_id"] = installation
    if phone:
        body["device_key"] = phone.key
        body["key_proof"] = phone.proof("claim", invitation["pairing_id"])
    claimed = client.post("/mobile/pairing/claim", json=body)
    assert claimed.status_code == 200, claimed.text
    return client.post(
        "/mobile/pairing/collect",
        json={
            "pairing_id": invitation["pairing_id"],
            "pickup_secret": claimed.json()["pickup_secret"],
        },
    ).json()


def _auth(token: str) -> dict:
    return {"authorization": f"Bearer {token}"}


def test_a_phone_with_a_key_joins_the_identity(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    result = _pair(client, phones, phone, PRESET_PERMISSIONS["chat"])

    member = identity.roster().body.device(phone.key)
    assert member.platform == "ios"
    assert member.preset == "chat"
    assert not member.can_link
    assert result["identity"]["device_key"] == phone.key
    assert result["identity"]["roster"]["body"]["version"] == (
        identity.roster().body.version
    )
    assert phones.verify(result["token"]).device_key == phone.key

    status = client.get("/mobile/client/identity", headers=_auth(result["token"]))
    assert status.json()["status"] == "joined"


def test_a_wrong_key_proof_is_refused(setup) -> None:
    _, phones, client = setup
    invitation = phones.invite(PRESET_PERMISSIONS["full"], "Laptop")
    response = client.post(
        "/mobile/pairing/claim",
        json={
            "pairing_id": invitation["pairing_id"],
            "invitation": invitation["invitation"],
            "display_name": "Phone",
            "platform": "android",
            "confirm_permissions": True,
            "device_key": Phone().key,
            "key_proof": Phone().proof("claim", invitation["pairing_id"]),
        },
    )
    assert response.status_code == 400


def test_a_phone_shared_some_chats_stays_outside_the_identity(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    result = _pair(client, phones, phone, ClientPermissions(chat_ids=["a"], send=True))
    assert "identity" not in result
    assert identity.roster().body.device(phone.key) is None
    assert phones.verify(result["token"]).device_key is None


def test_removing_the_phone_from_the_roster_ends_its_access(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    token = _pair(client, phones, phone, PRESET_PERMISSIONS["full"])["token"]
    identity.revoke(phone.key)
    assert phones.verify(token) is None


def test_a_new_preset_in_the_roster_reaches_the_phone(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    token = _pair(client, phones, phone, PRESET_PERMISSIONS["full"])["token"]
    identity.set_preset(phone.key, "read")
    assert phones.verify(token).permissions == PRESET_PERMISSIONS["read"]


def test_leaving_the_identity_keeps_the_phone_paired(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    token = _pair(client, phones, phone, PRESET_PERMISSIONS["full"])["token"]
    identity.leave()
    follow_roster(identity, phones)
    grant = phones.verify(token)
    assert grant is not None and grant.device_key is None


def test_permissions_of_a_phone_in_the_identity_go_through_the_roster(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    result = _pair(client, phones, phone, PRESET_PERMISSIONS["full"])
    device_id = result["device"]["device_id"]

    custom = client.post(
        f"/mobile/devices/{device_id}/permissions",
        json={"permissions": ClientPermissions(chat_ids=["a"]).model_dump()},
    )
    assert custom.status_code == 409

    chat = client.post(
        f"/mobile/devices/{device_id}/permissions",
        json={"permissions": PRESET_PERMISSIONS["chat"].model_dump()},
    )
    assert chat.status_code == 200
    assert identity.roster().body.device(phone.key).preset == "chat"
    assert phones.verify(result["token"]).permissions == PRESET_PERMISSIONS["chat"]

    client.post(f"/mobile/devices/{device_id}/management", json={"enabled": True})
    assert identity.roster().body.device(phone.key).preset == "chat"
    assert client.post(f"/mobile/devices/{device_id}/revoke").status_code == 200
    assert phone.key in identity.roster().body.revoked


def test_a_paired_phone_asks_to_join_and_the_user_approves(setup) -> None:
    identity, phones, client = setup
    token = _pair(client, phones, None, PRESET_PERMISSIONS["full"])["token"]
    device_id = phones.verify(token).device_id
    phone = Phone()

    status = client.get("/mobile/client/identity", headers=_auth(token))
    assert status.json() == {"status": "none"}
    forged = client.post(
        "/mobile/client/identity/join",
        headers=_auth(token),
        json={"device_key": phone.key, "key_proof": phone.proof("join", "other")},
    )
    assert forged.status_code == 400

    asked = client.post(
        "/mobile/client/identity/join",
        headers=_auth(token),
        json={"device_key": phone.key, "key_proof": phone.proof("join", device_id)},
    )
    assert asked.status_code == 202
    assert client.get("/mobile/client/identity", headers=_auth(token)).json() == {
        "status": "pending"
    }
    (request,) = client.get("/mobile/identity/requests").json()["requests"]
    assert request["preset"] == "full"
    assert request["fingerprint"] == keys.fingerprint(phone.key)

    decided = client.post(
        f"/mobile/identity/requests/{device_id}/decide", json={"approve": True}
    )
    assert decided.status_code == 200
    assert identity.roster().body.device(phone.key).preset == "full"
    joined = client.get("/mobile/client/identity", headers=_auth(token)).json()
    assert joined["status"] == "joined"
    assert joined["device_key"] == phone.key


def _keyless_phone(client, phones) -> tuple[str, str]:
    token = _pair(client, phones, None, PRESET_PERMISSIONS["full"])["token"]
    return token, phones.verify(token).device_id


def _ask_to_join(client, token: str, device_id: str, phone: Phone):
    return client.post(
        "/mobile/client/identity/join",
        headers=_auth(token),
        json={"device_key": phone.key, "key_proof": phone.proof("join", device_id)},
    )


def test_a_phone_asking_with_a_removed_key_is_told_to_renew_it(setup) -> None:
    identity, phones, client = setup
    removed = Phone()
    _pair(client, phones, removed, PRESET_PERMISSIONS["full"])
    identity.revoke(removed.key)
    token, device_id = _keyless_phone(client, phones)

    asked = _ask_to_join(client, token, device_id, removed)
    assert asked.status_code == 200
    assert asked.json() == {"status": "revoked"}
    assert client.get("/mobile/identity/requests").json()["requests"] == []

    assert _ask_to_join(client, token, device_id, Phone()).status_code == 202


def test_approving_a_key_removed_meanwhile_says_why(setup) -> None:
    identity, phones, client = setup
    token, device_id = _keyless_phone(client, phones)
    phone = Phone()
    assert _ask_to_join(client, token, device_id, phone).status_code == 202
    _pair(client, phones, phone, PRESET_PERMISSIONS["full"])
    identity.revoke(phone.key)

    decided = client.post(
        f"/mobile/identity/requests/{device_id}/decide", json={"approve": True}
    )
    assert decided.status_code == 409
    assert decided.json()["reason"] == "revoked"
    assert client.get("/mobile/identity/requests").json()["requests"] == []


def test_a_join_this_computer_cannot_sign_stays_listed(setup, monkeypatch) -> None:
    _, phones, client = setup
    token, device_id = _keyless_phone(client, phones)
    assert _ask_to_join(client, token, device_id, Phone()).status_code == 202
    monkeypatch.setattr(routes, "link_phone", lambda *args: None)

    decided = client.post(
        f"/mobile/identity/requests/{device_id}/decide", json={"approve": True}
    )
    assert decided.status_code == 409
    assert decided.json()["reason"] == "cannot_link"
    (request,) = client.get("/mobile/identity/requests").json()["requests"]
    assert request["device_id"] == device_id


def test_the_phone_routes_refuse_without_a_credential(setup) -> None:
    _, _, client = setup
    assert client.get("/mobile/client/identity").status_code == 401


def test_presets_match_the_phone_permission_presets() -> None:
    assert preset_for(PRESET_PERMISSIONS["chat"]) == "chat"
    assert preset_for(ClientPermissions(all_chats=True, send=True)) is None
    assert preset_for(ClientPermissions(chat_ids=["a"])) is None


def test_pairing_again_with_other_permissions_changes_the_preset(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    _pair(client, phones, phone, PRESET_PERMISSIONS["full"], installation="a" * 32)
    again = _pair(
        client, phones, phone, PRESET_PERMISSIONS["read"], installation="a" * 32
    )
    assert identity.roster().body.device(phone.key).preset == "read"
    assert phones.confirm(again["token"])
    identity.set_profile(name="Suzy C")
    assert phones.verify(again["token"]).permissions == PRESET_PERMISSIONS["read"]


def test_a_declined_phone_stops_asking(setup) -> None:
    _, phones, client = setup
    token = _pair(client, phones, None, PRESET_PERMISSIONS["full"])["token"]
    device_id = phones.verify(token).device_id
    phone = Phone()
    body = {"device_key": phone.key, "key_proof": phone.proof("join", device_id)}
    client.post("/mobile/client/identity/join", headers=_auth(token), json=body)
    client.post(
        f"/mobile/identity/requests/{device_id}/decide", json={"approve": False}
    )
    status = client.get("/mobile/client/identity", headers=_auth(token)).json()
    assert status == {"status": "declined"}
    again = client.post("/mobile/client/identity/join", headers=_auth(token), json=body)
    assert again.status_code == 400


def test_roster_keys_stay_out_of_the_grants_file(setup, tmp_path) -> None:
    _, phones, client = setup
    phone = Phone()
    token = _pair(client, phones, phone, PRESET_PERMISSIONS["full"])["token"]
    # Builds without roster keys reject unknown fields in this file.
    assert phone.key not in (tmp_path / "clients.json").read_text()
    assert PairingStore(tmp_path / "clients.json").verify(token).device_key == phone.key


def test_a_reinstalled_phone_replaces_its_old_key_in_the_roster(setup) -> None:
    identity, phones, client = setup
    old, new = Phone(), Phone()
    _pair(client, phones, old, PRESET_PERMISSIONS["full"], installation="b" * 32)
    again = _pair(
        client, phones, new, PRESET_PERMISSIONS["full"], installation="b" * 32
    )
    assert identity.roster().body.device(old.key) is not None

    confirmed = client.post(
        "/mobile/client/pairing/confirm", headers=_auth(again["token"])
    )

    assert confirmed.status_code == 200, confirmed.text
    roster = identity.roster().body
    assert roster.device(old.key) is None
    assert roster.device(new.key).platform == "ios"
    assert phones.verify(again["token"]).device_key == new.key


def test_re_pairing_with_custom_permissions_keeps_the_key_listed(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    _pair(client, phones, phone, PRESET_PERMISSIONS["full"], installation="c" * 32)
    custom = _pair(
        client,
        phones,
        phone,
        ClientPermissions(chat_ids=["a"]),
        installation="c" * 32,
    )

    confirmed = client.post(
        "/mobile/client/pairing/confirm", headers=_auth(custom["token"])
    )

    assert confirmed.status_code == 200, confirmed.text
    assert phone.key not in identity.roster().body.revoked
    again = _pair(
        client, phones, phone, PRESET_PERMISSIONS["full"], installation="c" * 32
    )
    assert again["identity"]["device_key"] == phone.key


def test_a_phone_gets_the_version_1_copy_of_a_version_2_roster(tmp_path) -> None:
    identity = IdentityStore(
        DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / "identity.json"
    )
    identity.create("Suzy", "Laptop", post_quantum=True)
    phone = Phone()
    signed = identity.link(phone.key, "Phone", "chat", can_link=False)
    assert signed.body.is_v2
    payload = identity_payload(identity, phone.key)
    roster = SignedRoster.model_validate(payload["roster"])
    assert not roster.body.is_v2 and roster.body == signed.body.classical()
    assert all("pq_sig" not in link for link in payload["chain"])


@pytest.mark.parametrize("setup", [False, True], indirect=True)
def test_a_phone_announces_its_ml_dsa_key(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    token = _pair(client, phones, phone, PRESET_PERMISSIONS["chat"])["token"]
    before = identity.roster().body
    assert before.device(phone.key).pq_key is None

    stranger = Phone()
    refused = client.post(
        "/mobile/client/identity/pq-key",
        json={"pq": stranger.pq()},
        headers=_auth(token),
    )
    assert refused.status_code == 400

    answer = client.post(
        "/mobile/client/identity/pq-key", json={"pq": phone.pq()}, headers=_auth(token)
    )
    assert answer.status_code == 200, answer.text
    assert identity.pq_keys()[phone.key] == phone.device.pq_public
    after = identity.roster().body
    member = after.device(phone.key)
    if before.is_v2:
        # Signed in again with both keys, the same phone in every other way.
        assert member.pq_key == phone.device.pq_public
        assert (member.name, member.preset, member.can_link) == (
            before.device(phone.key).name,
            "chat",
            False,
        )
        assert phones.verify(token).device_key == phone.key
    else:
        assert after == before


def test_a_phone_outside_the_identity_cannot_announce(setup) -> None:
    _, phones, client = setup
    token = _pair(client, phones, None, PRESET_PERMISSIONS["chat"])["token"]
    answer = client.post(
        "/mobile/client/identity/pq-key",
        json={"pq": Phone().pq()},
        headers=_auth(token),
    )
    assert answer.status_code == 409


def test_the_phone_pq_key_vectors_match_this_code() -> None:
    import json
    from pathlib import Path

    from suzent.identity.device import PQ_KEY_INFO
    from suzent.identity.store import check_pq_announcement

    path = (
        Path(__file__).parents[2] / "packages/mobile-contract/phone-pq-key-vectors.json"
    )
    vectors = json.loads(path.read_text())
    device = DeviceIdentity(
        Ed25519PrivateKey.from_private_bytes(bytes.fromhex(vectors["ed25519_seed"]))
    )
    assert vectors["ml_dsa_info"] == PQ_KEY_INFO.decode()
    assert device.derive_secret(PQ_KEY_INFO).hex() == vectors["ml_dsa_seed"]
    assert device.public_hex == vectors["device_key"]
    assert device.pq_public == vectors["announcement"]["pq_key"]
    assert (
        pq_key_message(device.public_hex, device.pq_public).hex() == vectors["message"]
    )
    check_pq_announcement(device.public_hex, vectors["announcement"])


@pytest.mark.parametrize("setup", [True], indirect=True)
def test_pairing_again_keeps_the_hybrid_link(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    token = _pair(client, phones, phone, PRESET_PERMISSIONS["chat"])["token"]
    client.post(
        "/mobile/client/identity/pq-key", json={"pq": phone.pq()}, headers=_auth(token)
    )
    _pair(client, phones, phone, PRESET_PERMISSIONS["read"])
    member = identity.roster().body.device(phone.key)
    assert member.preset == "read"
    assert member.pq_key == phone.device.pq_public


def test_a_phone_already_listed_pairs_without_a_new_roster(setup) -> None:
    identity, phones, client = setup
    phone = Phone()
    first = _pair(client, phones, phone, PRESET_PERMISSIONS["chat"])
    version = identity.roster().body.version
    phones.revoke(phones.verify(first["token"]).device_id)

    again = _pair(client, phones, phone, PRESET_PERMISSIONS["chat"])

    assert identity.roster().body.version == version
    assert phones.verify(again["token"]).device_key == phone.key
    assert again["identity"]["device_key"] == phone.key
