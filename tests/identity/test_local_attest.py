import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.identity import keys
from suzent.identity.chain import ChainLink, verify_chain
from suzent.identity.device import DeviceIdentity
from suzent.identity.local_attest import (
    MAX_PENDING,
    LocalAttest,
    LocalAttestError,
    request_message,
)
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


def test_nothing_is_signed_until_the_user_allows_it(tmp_path) -> None:
    store = _store(tmp_path)
    user = store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()

    answer = enox.ask(attest)
    assert answer == {"status": "pending", "signer_pubkey_hex": store.device.public_hex}
    [pending] = attest.requests()["pending"]
    assert pending["fingerprint"] == keys.fingerprint(enox.public_hex)
    assert pending["label"] == "macbook-pro"

    attest.decide(enox.public_hex, allow=True)
    answer = enox.ask(attest)

    assert answer["status"] == "attested"
    assert answer["handle"] == "Suzy"
    assert answer["user_pubkey_hex"] == user.public_hex
    links = [ChainLink.model_validate(link) for link in answer["attestation_chain"]]
    assert verify_chain(user.public_hex, enox.public_hex, links)
    assert links[-1].signer_pubkey_hex == store.device.public_hex
    # Remembered across restarts.
    again = LocalAttest(store, tmp_path / "local.json")
    assert enox.ask(again)["status"] == "attested"


def test_refusing_withdraws_the_link(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    attest.decide(enox.public_hex, allow=False)

    assert enox.ask(attest)["status"] == "denied"
    assert attest.requests()["approved"] == []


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


def test_without_an_identity_or_the_right_to_link_nothing_is_signed(tmp_path) -> None:
    first = _store(tmp_path, "first.json")
    enox = Enoxian()
    attest = LocalAttest(first, tmp_path / "local.json")
    assert enox.ask(attest)["status"] == "no_identity"

    first.create("Suzy")
    restricted = _store(tmp_path, "restricted.json")
    restricted.accept(
        first.link(restricted.device.public_hex, "Work laptop", can_link=False)
    )
    attest = LocalAttest(restricted, tmp_path / "restricted-local.json")
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)
    assert enox.ask(attest)["status"] == "not_allowed"


def test_leaving_the_identity_stops_the_vouching(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    store.leave()

    answer = enox.ask(attest)
    assert answer["status"] == "no_identity"
    assert answer["signer_pubkey_hex"] == store.device.public_hex


def test_a_post_quantum_identity_signs_a_classical_chain(tmp_path) -> None:
    store = _store(tmp_path)
    user = store.create("Suzy", post_quantum=True)
    attest = LocalAttest(store, tmp_path / "local.json")
    enox = Enoxian()
    enox.ask(attest)
    attest.decide(enox.public_hex, allow=True)

    chain = enox.ask(attest)["attestation_chain"]

    assert all(
        set(link) == {"signer_pubkey_hex", "subject_pubkey_hex", "sig"}
        for link in chain
    )
    links = [ChainLink.model_validate(link) for link in chain]
    assert verify_chain(user.public_hex, enox.public_hex, links)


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
