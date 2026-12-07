import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from suzent.identity import keys
from suzent.identity.chain import ChainLink, verify_chain
from suzent.identity.device import DeviceIdentity
from suzent.identity.enoxian_vouch import (
    EnoxianDaemon,
    EnoxianRefused,
    EnoxianUnavailable,
    EnoxianVouch,
)
from suzent.identity.store import IdentityStore


def _device() -> DeviceIdentity:
    return DeviceIdentity(Ed25519PrivateKey.generate())


def _store(tmp_path, name="state.json", device=None) -> IdentityStore:
    return IdentityStore(device or _device(), tmp_path / name)


class FakeEnoxian(EnoxianDaemon):
    """The daemon's identity endpoints, checking chains the way enoxian does."""

    def __init__(self) -> None:
        super().__init__("http://enoxian.test", None)
        self.device_key = keys.encode_public_key(
            Ed25519PrivateKey.generate().public_key()
        )
        self.user_key: str | None = None
        self.chain: list[dict] = []
        self.status = "unlinked"
        self.reachable = True
        self.outdated = False
        self.vouches: list[dict] = []
        self.unvouches: list[tuple[str, str]] = []

    async def identity(self) -> dict:
        if not self.reachable:
            raise EnoxianUnavailable("not running")
        if self.outdated:
            return {"device_label": "mac", "has_user_key": False}
        return {
            "device_pubkey_hex": self.device_key,
            "user_pubkey_hex": self.user_key,
            "attestation": {
                "status": self.status,
                "hops": len(self.chain) if self.status == "valid" else None,
                "signer_pubkey_hex": self.chain[-1]["signer_pubkey_hex"]
                if self.chain
                else None,
            },
        }

    async def vouch(self, handle, user_key, chain, replace) -> dict:
        self.vouches.append({"handle": handle, "chain": chain, "replace": replace})
        if self.status == "valid" and self.user_key != user_key and not replace:
            raise EnoxianRefused(409, {"code": "claimed_by_other_user"})
        links = [ChainLink.model_validate(link) for link in chain]
        if not verify_chain(user_key, self.device_key, links):
            raise EnoxianRefused(400, {"code": "bad_chain"})
        self.user_key, self.chain, self.status = user_key, chain, "valid"
        return {"status": "linked", "hops": len(chain), "circles_updated": ["c1"]}

    async def unvouch(self, user_key, signer) -> dict:
        self.unvouches.append((user_key, signer))
        if self.user_key == user_key and self.chain[-1]["signer_pubkey_hex"] == signer:
            self.user_key, self.chain, self.status = None, [], "unlinked"
            return {"status": "unlinked"}
        return {"status": "unchanged"}


@pytest.fixture
def enox() -> FakeEnoxian:
    return FakeEnoxian()


async def test_vouches_for_an_unlinked_daemon(tmp_path, enox) -> None:
    store = _store(tmp_path)
    user = store.create("Suzy")

    status = await EnoxianVouch(store, lambda: enox).check()

    assert status.state == "vouched"
    assert status.hops == 2
    assert status.circles_updated == ["c1"]
    assert enox.vouches[0]["handle"] == "Suzy"
    links = [ChainLink.model_validate(link) for link in enox.chain]
    assert verify_chain(user.public_hex, enox.device_key, links)
    assert links[-1].signer_pubkey_hex == store.device.public_hex


async def test_a_daemon_that_already_proves_the_user_is_left_alone(
    tmp_path, enox
) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    vouch = EnoxianVouch(store, lambda: enox)
    await vouch.check()

    status = await vouch.check()

    assert status.state == "proven"
    assert len(enox.vouches) == 1


async def test_a_daemon_proving_another_user_needs_replace(tmp_path, enox) -> None:
    other = _store(tmp_path, "other.json")
    other.create("Someone else")
    await EnoxianVouch(other, lambda: enox).check()

    store = _store(tmp_path)
    user = store.create("Suzy")
    vouch = EnoxianVouch(store, lambda: enox)

    status = await vouch.check()
    assert status.state == "other_user"
    assert len(enox.vouches) == 1

    status = await vouch.check(replace=True)
    assert status.state == "vouched"
    assert enox.user_key == user.public_hex


async def test_a_claim_that_cannot_prove_itself_is_replaced(tmp_path, enox) -> None:
    enox.user_key = keys.encode_public_key(Ed25519PrivateKey.generate().public_key())
    enox.status = "legacy"
    store = _store(tmp_path)
    user = store.create("Suzy")

    status = await EnoxianVouch(store, lambda: enox).check()

    assert status.state == "vouched"
    assert enox.vouches[0]["replace"] is False
    assert enox.user_key == user.public_hex


async def test_no_daemon_or_an_old_one_is_reported(tmp_path, enox) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    vouch = EnoxianVouch(store, lambda: enox)

    enox.reachable = False
    assert (await vouch.check()).state == "unavailable"
    enox.reachable, enox.outdated = True, True
    assert (await vouch.check()).state == "outdated"
    assert enox.vouches == []


async def test_without_an_identity_nothing_is_sent(tmp_path, enox) -> None:
    status = await EnoxianVouch(_store(tmp_path), lambda: enox).check()
    assert status.state == "no_identity"
    assert enox.vouches == enox.unvouches == []


async def test_a_device_that_may_not_link_does_not_vouch(tmp_path, enox) -> None:
    first = _store(tmp_path, "first.json")
    first.create("Suzy")
    restricted = _store(tmp_path, "restricted.json")
    signed = first.link(restricted.device.public_hex, "Work laptop", can_link=False)
    restricted.accept(signed)

    status = await EnoxianVouch(restricted, lambda: enox).check()

    assert status.state == "not_allowed"
    assert enox.vouches == []


async def test_a_post_quantum_identity_hands_enoxian_a_classical_chain(
    tmp_path, enox
) -> None:
    store = _store(tmp_path)
    user = store.create("Suzy", post_quantum=True)
    assert store.roster().body.device(store.device.public_hex).chain[0].pq_sig

    status = await EnoxianVouch(store, lambda: enox).check()

    assert status.state == "vouched"
    assert all(
        set(link) == {"signer_pubkey_hex", "subject_pubkey_hex", "sig"}
        for link in enox.chain
    )
    links = [ChainLink.model_validate(link) for link in enox.chain]
    assert verify_chain(user.public_hex, enox.device_key, links)


async def test_leaving_the_identity_withdraws_the_vouch(tmp_path, enox) -> None:
    store = _store(tmp_path)
    user = store.create("Suzy")
    vouch = EnoxianVouch(store, lambda: enox)
    await vouch.check()

    store.leave()
    status = await vouch.check()

    assert status.state == "no_identity"
    assert enox.unvouches == [(user.public_hex, store.device.public_hex)]
    assert enox.status == "unlinked"


async def test_being_removed_withdraws_the_vouch(tmp_path, enox) -> None:
    first = _store(tmp_path, "first.json")
    user = first.create("Suzy")
    second = _store(tmp_path, "second.json")
    second.accept(first.link(second.device.public_hex, "Mac mini"))
    await EnoxianVouch(second, lambda: enox).check()
    assert enox.chain[-1]["signer_pubkey_hex"] == second.device.public_hex

    second.receive(first.revoke(second.device.public_hex))
    assert second.roster() is None and second.removed() is not None
    # A fresh process: nothing remembered but the roster that removed it.
    status = await EnoxianVouch(second, lambda: enox).check()

    assert status.state == "no_identity"
    assert enox.unvouches == [(user.public_hex, second.device.public_hex)]
    assert enox.status == "unlinked"


async def test_a_vouch_through_a_removed_device_is_replaced(tmp_path, enox) -> None:
    first = _store(tmp_path, "first.json")
    user = first.create("Suzy")
    second = _store(tmp_path, "second.json")
    second.accept(first.link(second.device.public_hex, "Old Mac"))
    await EnoxianVouch(second, lambda: enox).check()

    first.revoke(second.device.public_hex)
    status = await EnoxianVouch(first, lambda: enox).check()

    assert status.state == "vouched"
    assert enox.unvouches == [(user.public_hex, second.device.public_hex)]
    assert enox.chain[-1]["signer_pubkey_hex"] == first.device.public_hex


async def test_creating_an_identity_tells_listeners(tmp_path) -> None:
    store = _store(tmp_path)
    calls = []
    store.on_change(lambda: calls.append(1))
    store.create("Suzy")
    assert calls == [1]


def _daemon(tmp_path, handler) -> EnoxianDaemon:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return EnoxianDaemon("http://127.0.0.1:36521", tmp_path, client)


async def test_the_client_sends_the_daemons_token(tmp_path) -> None:
    (tmp_path / "api.token").write_text("secret-token\n")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"status": "linked", "hops": 2})

    result = await _daemon(tmp_path, handler).vouch("Suzy", "08011220aa", [], False)

    assert result["status"] == "linked"
    assert seen[0].url.path == "/api/identity/vouch"
    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert json.loads(seen[0].content) == {
        "handle": "Suzy",
        "user_pubkey_hex": "08011220aa",
        "attestation_chain": [],
        "replace": False,
    }


async def test_the_client_reports_why_it_cannot_reach_the_daemon(tmp_path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized"})

    with pytest.raises(EnoxianUnavailable):
        await _daemon(tmp_path, refuse).identity()

    (tmp_path / "api.token").write_text("t")
    with pytest.raises(EnoxianUnavailable):
        await _daemon(tmp_path, refuse).identity()

    def conflict(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409, json={"error": "taken", "code": "claimed_by_other_user"}
        )

    with pytest.raises(EnoxianRefused) as refused:
        await _daemon(tmp_path, conflict).vouch("Suzy", "k", [], False)
    assert refused.value.code == "claimed_by_other_user"
