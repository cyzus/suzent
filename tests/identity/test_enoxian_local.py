import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from suzent.identity import keys
from suzent.identity.device import DeviceIdentity
from suzent.identity.enoxian_local import (
    EnoxianLocal,
    EnoxianLocalError,
    adopt,
    join_message,
)
from suzent.identity.store import IdentityStore


def _store(tmp_path, name: str) -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


def _fake_enoxian(enox: IdentityStore, seen: list[dict]) -> httpx.AsyncClient:
    """enoxian's API, played by a store that holds the identity."""

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer t0ken"
        if request.url.path == "/api/identity":
            body = enox.roster().body
            return httpx.Response(
                200,
                json={
                    "user_handle": "suzy",
                    "user_pubkey_hex": body.user_key,
                    "attestation": {"status": "valid"},
                    "roster": {
                        "version": body.version,
                        "devices": len(body.devices),
                        "profile_name": body.profile.name,
                        "refusal": None,
                    },
                },
            )
        data = __import__("json").loads(request.content)
        seen.append(data)
        key = data["device_pubkey_hex"]
        if not keys.verify(key, join_message(key), data["proof"]):
            return httpx.Response(
                400, json={"status": "not_allowed", "error": "bad proof"}
            )
        signed = enox.link(key, data["label"])
        member = signed.body.device(key)
        return httpx.Response(
            200,
            json={
                "status": "joined",
                "handle": "suzy",
                "user_pubkey_hex": signed.body.user_key,
                "attestation_chain": [link.model_dump() for link in member.chain],
                "roster": signed.model_dump(mode="json"),
            },
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


async def test_suzent_joins_the_identity_enoxian_has(tmp_path) -> None:
    enox = _store(tmp_path, "enox.json")
    enox.create("Suzy")
    suzent = _store(tmp_path, "suzent.json")
    seen: list[dict] = []
    local = EnoxianLocal("http://enox", "t0ken", _fake_enoxian(enox, seen))
    old_key = suzent.device.public_hex

    found = await local.identity()
    assert found["name"] == "Suzy"
    assert found["fingerprint"] == keys.fingerprint(enox.roster().body.user_key)

    import suzent.identity.enoxian_local as module

    module.renew_device_identity = lambda: DeviceIdentity(Ed25519PrivateKey.generate())
    body = await local.join(suzent, "Studio Mac")

    assert body.user_key == enox.roster().body.user_key
    assert body.device(suzent.device.public_hex).name == "Studio Mac"
    assert suzent.device.public_hex != old_key, "joins with a fresh key"
    assert seen[0]["device_pubkey_hex"] == suzent.device.public_hex


async def test_joining_needs_enoxian_to_be_set_up(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ENOXIAN_HOME", str(tmp_path / "none"))
    local = EnoxianLocal("http://127.0.0.1:9")
    assert await local.identity() is None
    with pytest.raises(EnoxianLocalError):
        await local.join(_store(tmp_path, "s.json"), "Mac")


def test_a_roster_that_does_not_list_this_device_is_refused(tmp_path) -> None:
    enox = _store(tmp_path, "enox.json")
    enox.create("Suzy")
    suzent = _store(tmp_path, "suzent.json")
    other = _store(tmp_path, "other.json")
    signed = enox.link(other.device.public_hex, "Other")
    answer = {
        "user_pubkey_hex": signed.body.user_key,
        "attestation_chain": [
            link.model_dump()
            for link in signed.body.device(other.device.public_hex).chain
        ],
        "roster": signed.model_dump(mode="json"),
    }
    with pytest.raises(EnoxianLocalError):
        adopt(suzent, answer)
    assert suzent.roster() is None
