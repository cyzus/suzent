"""Suzent's identity against vectors produced by enoxian's own code.

The fixture came from enoxian's `UserIdentity`, `DeviceIdentity::attest` and
`verify_chain` (see docs/08-developing/architecture/identity.md).
"""

import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from suzent.identity import keys
from suzent.identity.chain import ChainLink, verify_chain
from suzent.identity.user import UserKey

VECTORS = json.loads(
    (Path(__file__).parent / "fixtures" / "enoxian_vectors.json").read_text()
)


def _enoxian_device_key(seed_hex: str) -> Ed25519PrivateKey:
    okm = HKDF(
        algorithm=SHA256(),
        length=32,
        salt=b"enoxian-device-v1",
        info=b"circle/__device__",
    ).derive(bytes.fromhex(seed_hex))
    return Ed25519PrivateKey.from_private_bytes(okm)


def test_same_phrase_gives_the_same_user_key() -> None:
    for user in VECTORS["users"]:
        assert UserKey.from_phrase(user["phrase"]).public_hex == user["user_pubkey_hex"]


def test_attestations_are_byte_identical() -> None:
    laptop = VECTORS["devices"][0]
    user = UserKey.from_phrase(VECTORS["users"][1]["phrase"])
    device_key = _enoxian_device_key(laptop["seed_hex"])

    assert (
        keys.encode_public_key(device_key.public_key()) == laptop["device_pubkey_hex"]
    )
    link = user.attest(laptop["device_pubkey_hex"])
    assert link.sig == VECTORS["root_attestation_sig"]

    desktop = VECTORS["devices"][1]["device_pubkey_hex"]
    second = keys.sign(device_key, keys.attestation_message(desktop))
    assert second == VECTORS["chain_to_desktop"][1]["sig"]


def test_enoxian_chain_verifies_in_suzent() -> None:
    chain = [ChainLink(**link) for link in VECTORS["chain_to_desktop"]]
    desktop = VECTORS["devices"][1]["device_pubkey_hex"]

    assert verify_chain(VECTORS["user_pubkey_hex"], desktop, chain)
    assert not verify_chain(VECTORS["users"][0]["user_pubkey_hex"], desktop, chain)
    assert chain[0].model_dump() == VECTORS["chain_to_desktop"][0]
