import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from suzent.identity.pairing import (
    Code,
    LinkPayload,
    Offer,
    PairingError,
    Session,
    VERSION,
    wordlist,
)

# Made by enoxian's own src/pairing.rs with fixed codes and ephemeral keys.
VECTORS = json.loads(
    (Path(__file__).parent / "fixtures" / "enoxian_pairing_vectors.json").read_text()
)


def _session(code: Code, secret_hex: str) -> Session:
    return Session(code, X25519PrivateKey.from_private_bytes(bytes.fromhex(secret_hex)))


@pytest.mark.parametrize("vector", VECTORS, ids=lambda v: v["words"])
def test_matches_enoxian(vector) -> None:
    code = Code(vector["code_value"])
    assert code.display() == vector["words"]
    assert Code.parse(vector["words"]).bytes == code.bytes
    assert code.mailbox_id == vector["mailbox_id"]
    assert code.session_id == vector["session_id"]

    source = _session(code, vector["source_secret"])
    target = _session(code, vector["target_secret"])
    assert source.public.hex() == vector["source_public"]
    assert target.public.hex() == vector["target_public"]
    agreed = source.agree(target.public, is_source=True)
    assert agreed.confirmation_number == vector["confirmation_number"]
    assert agreed.transcript_hash == vector["transcript_hash"]

    offer = code.open_offer(bytes.fromhex(vector["sealed_offer"]))
    assert offer.device_label == "enox-laptop"
    joined = target.agree(source.public, is_source=False)
    payload = joined.open_payload(bytes.fromhex(vector["sealed_payload"]))
    assert payload.user_handle == "suzy"
    assert payload.invites == ["enoxian://x"]


def test_full_exchange_and_mismatch() -> None:
    code = Code.generate()
    source, target = Session(code), Session(code)
    a = source.agree(target.public, is_source=True)
    b = target.agree(source.public, is_source=False)
    assert a.confirmation_number == b.confirmation_number

    offer = Offer(
        version=VERSION,
        session_id=code.session_id,
        ephemeral_pubkey=target.public.hex(),
        device_pubkey_hex="08011220" + "00" * 32,
        device_label="Desktop",
    )
    assert code.open_offer(code.seal_offer(offer)) == offer
    sealed = a.seal_payload(
        LinkPayload(version=VERSION, transcript_hash=a.transcript_hash, roster={"x": 1})
    )
    assert b.open_payload(sealed).roster == {"x": 1}

    # A man in the middle ends up with a different secret, so the reply is unreadable.
    mallory = Session(code).agree(source.public, is_source=False)
    assert mallory.transcript_hash != a.transcript_hash
    with pytest.raises(PairingError):
        mallory.open_payload(sealed)
    with pytest.raises(PairingError):
        Code.generate().open_offer(code.seal_offer(offer))


def test_code_parsing_is_forgiving_but_strict_about_words() -> None:
    code = Code.generate()
    shown = code.display()
    for variant in (shown.upper(), shown.replace(" ", "."), f"  {shown}\t"):
        assert Code.parse(variant).bytes == code.bytes
    assert "yo-yo" in wordlist()
    assert (
        Code.parse("yo-yo acid acid acid").bytes
        != Code.parse("yoyo acid acid acid").bytes
    )
    with pytest.raises(PairingError, match="zzzzz"):
        Code.parse("atom cargo salsa zzzzz")
    with pytest.raises(PairingError):
        Code.parse("atom cargo salsa")
    assert repr(code) == "Code(redacted)"


def test_small_order_key_is_refused() -> None:
    with pytest.raises(PairingError):
        Session(Code.generate()).agree(bytes(32), is_source=True)
