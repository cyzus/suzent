import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.identity import keys
from suzent.identity import certs
from suzent.identity.device import DeviceIdentity
from suzent.identity.local_attest import (
    CERT_LIFETIME,
    MAX_PENDING,
    LocalAttest,
    LocalAttestError,
    request_message,
)
from suzent.identity.roster import SignedRoster, verify_roster
from suzent.identity.store import IdentityStore


def _store(tmp_path, name="state.json") -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


class Enoxian:
    """A program on this computer with a device key of its own."""

    def __init__(self) -> None:
        self.key = Ed25519PrivateKey.generate()
        self.public_hex = keys.encode_public_key(self.key.public_key())

    def proof(self) -> str:
        return self.key.sign(request_message(self.public_hex)).hex()

    def ask(self, attest: LocalAttest) -> dict:
        return attest.request(self.public_hex, "macbook-pro", self.proof())


def _cert_body(answer: dict) -> dict:
    roster = SignedRoster.model_validate(answer["roster"])
    body = verify_roster(roster, None)
    return certs.verify(answer["cert"], body)


def test_nothing_is_signed_until_the_user_allows_it(tmp_path) -> None:
    store = _store(tmp_path)
    user = store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()

    answer = enox.ask(attest)
    assert answer == {
        "status": "pending",
        "signer_pubkey_hex": store.device.public_hex,
    }
    [pending] = attest.requests()["pending"]
    assert pending["fingerprint"] == keys.fingerprint(enox.public_hex)
    assert pending["label"] == "macbook-pro"

    attest.decide(enox.public_hex, allow=True)
    answer = enox.ask(attest)

    assert answer["status"] == "attested"
    assert answer["handle"] == "Suzy"
    assert answer["user_pubkey_hex"] == user.public_hex
    body = _cert_body(answer)
    assert body["subject"] == enox.public_hex
    assert body["issuer"] == store.device.public_hex
    assert body["user_key"] == user.public_hex
    assert body["scopes"] == ["identity:read"]
    assert body["name"] == "enoxian @ macbook-pro"
    assert body["expires_at"] - body["not_before"] == CERT_LIFETIME
    # enoxian is never listed as a device.
    assert store.roster().body.device(enox.public_hex) is None
    # Remembered across restarts.
    again = LocalAttest(store, tmp_path / "local.json")
    assert enox.ask(again)["status"] == "attested"


def test_the_public_roster_leaves_out_the_sync_key(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    roster = SignedRoster.model_validate(enox.ask(attest)["roster"])

    assert roster.body.sync_key is None
    assert store.roster().body.sync_key is not None
    assert roster.body.version == store.roster().body.version
    assert roster == store.public_roster()


def test_disconnecting_stops_the_certificates(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    attest.decide(enox.public_hex, allow=False)

    assert enox.ask(attest)["status"] == "denied"
    assert attest.requests()["approved"] == []


def test_a_certificate_fails_once_its_issuer_is_removed(tmp_path) -> None:
    laptop = _store(tmp_path, "laptop.json")
    laptop.create("Suzy")
    desktop = _store(tmp_path, "desktop.json")
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    attest = LocalAttest(desktop, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)
    answer = enox.ask(attest)
    assert _cert_body(answer)

    laptop.revoke(desktop.device.public_hex)

    with pytest.raises(certs.CertError):
        certs.verify(answer["cert"], laptop.roster().body)


def test_a_certificate_holds_only_in_its_lifetime_and_untouched(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)
    answer = enox.ask(attest)
    body = store.roster().body
    cert = answer["cert"]
    start, end = cert["body"]["not_before"], cert["body"]["expires_at"]

    certs.verify(cert, body, now=start - certs.CLOCK_SKEW)
    certs.verify(cert, body, now=end + certs.CLOCK_SKEW)
    for late in (start - certs.CLOCK_SKEW - 1, end + certs.CLOCK_SKEW + 1):
        with pytest.raises(certs.CertError):
            certs.verify(cert, body, now=late)
    tampered = {**cert, "body": {**cert["body"], "scopes": ["memory:read"]}}
    with pytest.raises(certs.CertError):
        certs.verify(tampered, body)
    other = _store(tmp_path, "other.json")
    other.create("Mallory")
    with pytest.raises(certs.CertError):
        certs.verify(cert, other.roster().body)


def test_a_request_must_be_signed_by_the_key_it_names(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox, other = Enoxian(), Enoxian()

    with pytest.raises(LocalAttestError):
        attest.request(enox.public_hex, "x", other.proof())
    with pytest.raises(LocalAttestError):
        attest.request(store.device.public_hex, "x", "00" * 64)
    assert attest.requests()["pending"] == []


def test_without_an_identity_or_full_control_nothing_is_signed(tmp_path) -> None:
    first = _store(tmp_path, "first.json")
    enox = Enoxian()
    attest = LocalAttest(first, tmp_path / "local.json")
    assert enox.ask(attest)["status"] == "no_identity"

    first.create("Suzy")
    restricted = _store(tmp_path, "restricted.json")
    restricted.accept(
        first.link(restricted.device.public_hex, "Work laptop", "chat", can_link=False)
    )
    attest = LocalAttest(restricted, tmp_path / "restricted-local.json")
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)
    assert enox.ask(attest)["status"] == "not_allowed"


def test_an_approval_does_not_carry_into_another_identity(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    store.leave()
    assert enox.ask(attest)["status"] == "no_identity"
    store.create("Someone else")
    assert enox.ask(attest)["status"] == "pending"


def test_a_post_quantum_identity_gives_a_classical_roster(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy", post_quantum=True)
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    answer = enox.ask(attest)

    roster = SignedRoster.model_validate(answer["roster"])
    assert not roster.body.is_v2
    assert roster.pq_sig is None
    assert _cert_body(answer)["subject"] == enox.public_hex


def test_a_flood_of_requests_is_capped(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    for _ in range(MAX_PENDING + 5):
        Enoxian().ask(attest)
    assert len(attest.requests()["pending"]) == MAX_PENDING


def test_deciding_on_a_key_nobody_asked_for_fails(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    with pytest.raises(LocalAttestError):
        attest.decide(Enoxian().public_hex, allow=True)


@pytest.fixture
def route_client(tmp_path, monkeypatch):
    from suzent.identity import local_attest
    from suzent.routes.identity_routes import identity_local_attest

    store = _store(tmp_path)
    store.create("Suzy")
    monkeypatch.setattr(
        local_attest, "_local_attest", LocalAttest(store, tmp_path / "local.json")
    )
    app = Starlette(
        routes=[
            Route("/identity/local-attest", identity_local_attest, methods=["POST"])
        ]
    )
    return TestClient(app)


def test_the_route_refuses_web_pages(route_client) -> None:
    enox = Enoxian()
    body = {
        "device_pubkey_hex": enox.public_hex,
        "label": "mac",
        "proof": enox.proof(),
    }

    assert route_client.post("/identity/local-attest", json=body).json()["status"] == (
        "pending"
    )
    refused = route_client.post(
        "/identity/local-attest",
        json=body,
        headers={"Origin": "https://evil.example"},
    )
    assert refused.status_code == 403
    bad = route_client.post("/identity/local-attest", json={**body, "proof": "00" * 64})
    assert bad.status_code == 400


def test_a_roster_member_needs_no_approval(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    enox = Enoxian()
    # enoxian here is one of the user's devices, listed in the roster.
    store.link(enox.public_hex, "enoxian")
    attest = LocalAttest(store, tmp_path / "local.json")

    answer = enox.ask(attest)

    assert answer["status"] == "attested"
    assert _cert_body(answer)["name"] == "enoxian @ enoxian"
    assert attest.requests()["pending"] == []


def test_a_roster_enoxian_sends_is_taken_in(tmp_path) -> None:
    laptop = _store(tmp_path, "laptop.json")
    laptop.create("Suzy")
    desktop = _store(tmp_path, "desktop.json")
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    # A device added elsewhere, which only enoxian has heard of so far.
    laptop.link(_store(tmp_path, "tablet.json").device.public_hex, "Tablet")
    roster = laptop.public_roster().model_dump(mode="json")
    attest = LocalAttest(desktop, tmp_path / "local.json")
    enox = Enoxian()

    attest.request(enox.public_hex, "mac", enox.proof(), roster)

    assert {d.name for d in desktop.roster().body.devices} == {
        "Desktop",
        laptop.roster().body.devices[0].name,
        "Tablet",
    }


def test_a_post_quantum_identity_also_answers_its_version_2_roster(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy", post_quantum=True)
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    assert "roster_v2" not in enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    answer = enox.ask(attest)

    v2 = SignedRoster.model_validate(answer["roster_v2"])
    assert v2.body.is_v2
    assert v2.body.sync_key is None
    assert verify_roster(v2, None).version == v2.body.version
    assert not SignedRoster.model_validate(answer["roster"]).body.is_v2


def test_a_listed_enoxian_announcing_its_pq_key_unblocks_the_upgrade(
    tmp_path,
) -> None:
    store = _store(tmp_path)
    phrase = store.create("Suzy").phrase
    enox = Enoxian()
    store.link(enox.public_hex, "enoxian")
    attest = LocalAttest(store, tmp_path / "local.json")
    device = DeviceIdentity(enox.key)
    announcement = IdentityStore(device, tmp_path / "enox.json").pq_announcement()

    answer = attest.request(enox.public_hex, "mac", enox.proof(), pq=announcement)
    assert answer["roster_v2"] is None
    assert store.pq_keys()[enox.public_hex] == device.pq_public

    store.upgrade(phrase)
    answer = enox.ask(attest)

    v2 = SignedRoster.model_validate(answer["roster_v2"])
    member = v2.body.device(enox.public_hex)
    assert member.pq_key == device.pq_public
    assert member.can_link


def test_an_unlisted_program_cannot_store_a_pq_key(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    announcement = IdentityStore(
        DeviceIdentity(enox.key), tmp_path / "enox.json"
    ).pq_announcement()

    attest.request(enox.public_hex, "mac", enox.proof(), pq=announcement)

    assert enox.public_hex not in store.pq_keys()


def test_a_removed_device_is_told_with_the_roster(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    enox = Enoxian()
    store.link(enox.public_hex, "enoxian")
    store.revoke(enox.public_hex)
    attest = LocalAttest(store, tmp_path / "local.json")

    answer = enox.ask(attest)

    assert answer["status"] == "removed"
    body = verify_roster(SignedRoster.model_validate(answer["roster"]), None)
    assert enox.public_hex in body.revoked
    assert attest.requests()["pending"] == []
