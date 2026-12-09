import hmac

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from suzent.identity import keys
from suzent.identity.chain import (
    MAX_CHAIN_DEPTH,
    ChainError,
    extend_chain,
    verify_chain,
)
from suzent.identity.device import DeviceIdentity
from suzent.identity.phrase import PhraseError, phrase_to_seed, seed_to_phrase
from suzent.identity.roster import Avatar, RosterError, SignedRoster, verify_roster
from suzent.identity.store import IdentityStore
from suzent.identity.user import UserKey


def _device() -> DeviceIdentity:
    return DeviceIdentity(Ed25519PrivateKey.generate())


def _store(tmp_path, device: DeviceIdentity | None = None, name="state.json"):
    return IdentityStore(device or _device(), tmp_path / name)


@pytest.mark.parametrize(
    ("seed", "phrase"),
    [
        (bytes(32), "abandon " * 23 + "art"),
        (b"\xff" * 32, "zoo " * 23 + "vote"),
        (
            b"\x7f" * 32,
            "legal winner thank year wave sausage worth useful " * 2
            + "legal winner thank year wave sausage worth title",
        ),
    ],
)
def test_phrase_matches_bip39_vectors(seed, phrase) -> None:
    assert seed_to_phrase(seed) == phrase
    assert phrase_to_seed(phrase.upper()) == seed


def test_phrase_rejects_wrong_words() -> None:
    words = seed_to_phrase(bytes(range(32))).split()
    with pytest.raises(PhraseError):
        phrase_to_seed(" ".join(words[:23]))
    with pytest.raises(PhraseError):
        phrase_to_seed(" ".join([*words[:23], "notaword"]))
    swapped = [words[1], words[0], *words[2:]]
    with pytest.raises(PhraseError):
        phrase_to_seed(" ".join(swapped))


def test_user_key_matches_enoxian_derivation() -> None:
    user = UserKey(bytes(32))
    again = UserKey.from_phrase(user.phrase)

    assert again.public_hex == user.public_hex
    assert user.public_hex.startswith("08011220")
    # RFC 5869 by hand: extract with the salt, one expand block with the info.
    prk = hmac.digest(b"enoxian-user-v1", bytes(32), "sha256")
    okm = hmac.digest(prk, b"user-root-key\x01", "sha256")
    expected = Ed25519PrivateKey.from_private_bytes(okm).public_key()
    assert user.public_hex == keys.encode_public_key(expected)
    assert UserKey(b"\x01" * 32).public_hex != user.public_hex


def test_chain_up_to_four_hops() -> None:
    user = UserKey.generate()
    devices = [_device() for _ in range(MAX_CHAIN_DEPTH + 1)]
    chain = [user.attest(devices[0].public_hex)]
    for prev, nxt in zip(devices, devices[1:MAX_CHAIN_DEPTH]):
        chain = extend_chain(chain, prev.public_hex, prev.sign, nxt.public_hex)
        assert verify_chain(user.public_hex, nxt.public_hex, chain)

    last = devices[MAX_CHAIN_DEPTH - 1]
    with pytest.raises(ChainError):
        extend_chain(chain, last.public_hex, last.sign, devices[-1].public_hex)


def test_chain_rejects_forgery_and_revoked_links() -> None:
    user = UserKey.generate()
    first, second, stranger = _device(), _device(), _device()
    chain = extend_chain(
        [user.attest(first.public_hex)], first.public_hex, first.sign, second.public_hex
    )

    assert not verify_chain(user.public_hex, stranger.public_hex, chain)
    assert not verify_chain(user.public_hex, second.public_hex, chain[1:])
    assert not verify_chain(
        user.public_hex, second.public_hex, chain, revoked=[first.public_hex]
    )
    forged = extend_chain(
        [user.attest(first.public_hex)],
        first.public_hex,
        stranger.sign,
        second.public_hex,
    )
    assert not verify_chain(user.public_hex, second.public_hex, forged)
    assert not verify_chain(UserKey.generate().public_hex, second.public_hex, chain)


def test_create_signs_first_roster_and_keeps_no_seed(tmp_path) -> None:
    store = _store(tmp_path)

    user = store.create("Suzy", "Laptop")

    signed = store.roster()
    assert signed.body.user_key == user.public_hex
    assert signed.body.profile.name == "Suzy"
    assert signed.body.profile.avatar == Avatar()
    assert [d.name for d in signed.body.devices] == ["Laptop"]
    assert user.seed.hex() not in store._path.read_text("utf-8")
    with pytest.raises(RosterError):
        store.create("Suzy again")


def test_linked_device_accepts_roster_and_can_link_next(tmp_path) -> None:
    laptop = _store(tmp_path, name="laptop.json")
    laptop.create("Suzy", "Laptop")
    desktop = _store(tmp_path, name="desktop.json")

    signed = laptop.link(desktop.device.public_hex, "Desktop")
    desktop.accept(signed)
    phone = _device()
    third = desktop.link(phone.public_hex, "Phone", preset="chat", can_link=False)

    body = laptop.accept(third)
    assert [d.name for d in body.devices] == ["Laptop", "Desktop", "Phone"]
    assert len(body.device(phone.public_hex).chain) == 3
    with pytest.raises(RosterError):
        laptop.accept(third)  # not newer


def test_roster_rules_reject_escalation(tmp_path) -> None:
    laptop = _store(tmp_path, name="laptop.json")
    laptop.create("Suzy")
    reader = _device()
    current = laptop.link(reader.public_hex, "Reader", preset="read", can_link=False)

    body = current.body.next(profile=current.body.profile.model_copy())
    by_reader = SignedRoster(
        body=body,
        signer_pubkey_hex=reader.public_hex,
        sig=reader.sign(body.signing_message()),
    )
    with pytest.raises(RosterError):
        verify_roster(by_reader, current.body)

    with pytest.raises(RosterError):
        laptop.link(_device().public_hex, "Bad", preset="read", can_link=True)

    tampered = current.model_copy(
        update={"body": current.body.model_copy(update={"version": 99})}
    )
    with pytest.raises(RosterError):
        verify_roster(tampered, None)


def test_revocation_drops_dependents_and_is_permanent(tmp_path) -> None:
    laptop = _store(tmp_path, name="laptop.json")
    laptop.create("Suzy", "Laptop")
    desktop = _store(tmp_path, name="desktop.json")
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    phone = _device()
    laptop.accept(desktop.link(phone.public_hex, "Phone"))

    revoked = laptop.revoke(desktop.device.public_hex)

    assert [d.name for d in revoked.body.devices] == ["Laptop"]
    assert revoked.body.revoked == [desktop.device.public_hex]
    undo = revoked.body.next(revoked=[])
    signed = SignedRoster(
        body=undo,
        signer_pubkey_hex=laptop.device.public_hex,
        sig=laptop.device.sign(undo.signing_message()),
    )
    with pytest.raises(RosterError):
        verify_roster(signed, revoked.body)
    with pytest.raises(RosterError):
        laptop.revoke(laptop.device.public_hex)


def test_a_device_cannot_revoke_the_device_that_vouched_for_it(tmp_path) -> None:
    laptop = _store(tmp_path, name="laptop.json")
    laptop.create("Suzy", "Laptop")
    desktop = _store(tmp_path, name="desktop.json")
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    before = desktop.roster()

    with pytest.raises(RosterError, match="vouched for this one"):
        desktop.revoke(laptop.device.public_hex)

    assert desktop.roster() == before


def test_profile_and_avatar(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    image = Avatar(kind="image", sha256="ab" * 32, media_type="image/png")

    signed = store.set_profile(name="Suzy C", avatar=image)

    assert signed.body.profile.name == "Suzy C"
    assert signed.body.profile.avatar == image
    assert signed.body.version == 2
    with pytest.raises(ValidationError):
        Avatar(kind="image")
    with pytest.raises(ValidationError):
        Avatar(sha256="ab" * 32, media_type="image/png")


def test_signature_covers_profile(tmp_path) -> None:
    store = _store(tmp_path)
    store.create("Suzy")
    signed = store.roster()
    renamed = signed.body.model_copy(
        update={"profile": signed.body.profile.model_copy(update={"name": "Eve"})}
    )

    with pytest.raises(RosterError):
        verify_roster(signed.model_copy(update={"body": renamed}), None)
    assert keys.verify(
        signed.signer_pubkey_hex, signed.body.signing_message(), signed.sig
    )


def test_chain_rejects_cycles_and_self_vouching() -> None:
    user = UserKey.generate()
    first, second = _device(), _device()
    to_second = extend_chain(
        [user.attest(first.public_hex)], first.public_hex, first.sign, second.public_hex
    )
    back_to_first = extend_chain(
        to_second, second.public_hex, second.sign, first.public_hex
    )
    assert not verify_chain(user.public_hex, first.public_hex, back_to_first)
    self_link = extend_chain(
        [user.attest(first.public_hex)], first.public_hex, first.sign, first.public_hex
    )
    assert not verify_chain(user.public_hex, first.public_hex, self_link)


def test_restore_from_an_existing_phrase(tmp_path) -> None:
    original = UserKey.generate()
    store = _store(tmp_path)

    restored = store.create("Suzy", "Laptop", phrase=original.phrase)

    assert restored.public_hex == original.public_hex
    assert store.roster().body.user_key == original.public_hex
    with pytest.raises(PhraseError):
        _store(tmp_path, name="other.json").create("Suzy", phrase="zoo " * 24)
