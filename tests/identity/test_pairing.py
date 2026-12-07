import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from suzent.identity import hybrid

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


def test_swapped_device_key_is_caught_though_numbers_match() -> None:
    code = Code.generate()
    source, target = Session(code), Session(code)
    joined = target.agree(source.public, is_source=False)
    mine = "08011220" + "11" * 32
    offer = Offer(
        version=VERSION,
        session_id=code.session_id,
        ephemeral_pubkey=target.public.hex(),
        device_pubkey_hex=mine,
        device_label="Desktop",
        device_proof=joined.device_proof(mine),
    )
    # Someone who knows the code reseals the offer with their own device key
    # and leaves the ephemeral key alone, so both screens show the same number.
    swapped = code.open_offer(code.seal_offer(offer)).model_copy(
        update={"device_pubkey_hex": "08011220" + "22" * 32}
    )
    adding = source.agree(bytes.fromhex(swapped.ephemeral_pubkey), is_source=True)
    assert adding.confirmation_number == joined.confirmation_number
    adding.check_device_proof(offer)
    with pytest.raises(PairingError):
        adding.check_device_proof(swapped)
    with pytest.raises(PairingError):
        adding.check_device_proof(offer.model_copy(update={"device_proof": None}))


def _hybrid_offer(code: Code, target: Session, joined) -> Offer:
    kem = hybrid.encode(target.kem_public)
    return Offer(
        version=VERSION,
        session_id=code.session_id,
        ephemeral_pubkey=target.public.hex(),
        device_pubkey_hex="08011220" + "11" * 32,
        device_label="Desktop",
        kem=kem,
        kem_proof=joined.kem_proof(kem),
    )


def test_hybrid_reply_mixes_in_ml_kem() -> None:
    code = Code.generate()
    source = Session(code)
    target = Session(code, kem=MLKEM768PrivateKey.generate())
    joined = target.agree(source.public, is_source=False)
    offer = code.open_offer(code.seal_offer(_hybrid_offer(code, target, joined)))
    adding = source.agree(target.public, is_source=True).accept_kem(offer)
    assert adding.hybrid
    assert adding.confirmation_number == joined.confirmation_number
    sealed = adding.seal_payload(
        LinkPayload(
            version=VERSION, transcript_hash=adding.transcript_hash, roster={"x": 1}
        )
    )
    assert len(sealed) > hybrid.KEM_CIPHERTEXT_BYTES
    assert joined.open_payload(sealed).roster == {"x": 1}

    # The X25519 secret alone no longer opens the reply.
    classical = source.agree(target.public, is_source=True)
    with pytest.raises(PairingError):
        classical.open_payload(sealed[hybrid.KEM_CIPHERTEXT_BYTES :])


def test_a_classical_reply_still_opens_for_enoxian() -> None:
    code = Code.generate()
    source = Session(code)
    target = Session(code, kem=MLKEM768PrivateKey.generate())
    joined = target.agree(source.public, is_source=False)
    # enoxian and older Suzent ignore the ML-KEM fields.
    adding = source.agree(target.public, is_source=True)
    sealed = adding.seal_payload(
        LinkPayload(version=VERSION, transcript_hash=adding.transcript_hash)
    )
    assert joined.open_payload(sealed).version == VERSION


def test_swapped_kem_key_is_caught() -> None:
    code = Code.generate()
    source = Session(code)
    target = Session(code, kem=MLKEM768PrivateKey.generate())
    joined = target.agree(source.public, is_source=False)
    offer = _hybrid_offer(code, target, joined)
    other = hybrid.encode(MLKEM768PrivateKey.generate().public_key().public_bytes_raw())
    adding = source.agree(target.public, is_source=True)
    with pytest.raises(PairingError):
        adding.accept_kem(offer.model_copy(update={"kem": other}))
    with pytest.raises(PairingError):
        adding.accept_kem(offer.model_copy(update={"kem_proof": None}))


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
