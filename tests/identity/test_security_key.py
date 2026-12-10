import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from suzent.identity import keys
from suzent.identity.device import DeviceIdentity
from suzent.identity.roster import RosterError
from suzent.identity.security_key import (
    CardStatus,
    SecurityKeyError,
    attest,
    pick,
    write_user_key,
)
from suzent.identity.store import IdentityStore
from suzent.identity.user import UserKey


class FakeCard:
    """An OpenPGP signature slot with a PIN, as a YubiKey 5 has."""

    def __init__(
        self,
        serial: int = 1,
        supported: bool = True,
        pin: str = "123456",
        admin_pin: str = "12345678",
    ) -> None:
        self.serial = serial
        self.supported = supported
        self.pin = pin
        self.admin_pin = admin_pin
        self.key: Ed25519PrivateKey | None = None
        self.other_key = False
        self.name: str | None = None
        self.signed: list[bytes] = []

    def status(self) -> CardStatus:
        user_key = None
        if self.key is not None:
            public: Ed25519PublicKey = self.key.public_key()
            user_key = keys.encode_public_key(public)
        return CardStatus(
            serial=self.serial,
            version="5.4.3" if self.supported else "5.1.2",
            supported=self.supported,
            user_key=user_key,
            occupied=self.key is not None or self.other_key,
            name=self.name,
        )

    def write_user_key(
        self, private: Ed25519PrivateKey, admin_pin: str, name: str | None = None
    ) -> None:
        if admin_pin != self.admin_pin:
            raise SecurityKeyError("wrong_pin", "Wrong PIN", 2)
        self.key = private
        self.other_key = False
        if name:
            self.name = name

    def sign(self, message: bytes, pin: str) -> bytes:
        if pin != self.pin:
            raise SecurityKeyError("wrong_pin", "Wrong PIN", 2)
        assert self.key is not None
        self.signed.append(message)
        return self.key.sign(message)


def _store(tmp_path, name: str = "state.json") -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


def _identity(tmp_path) -> tuple[IdentityStore, UserKey]:
    store = _store(tmp_path)
    user = store.create("Suzy")
    return store, user


def test_written_key_restores_the_same_identity(tmp_path):
    _, user = _identity(tmp_path)
    card = FakeCard()
    status = write_user_key(card, user, "12345678", user.public_hex)
    assert status.holds(user.public_hex) == "this"

    fresh = _store(tmp_path, "other.json")
    user_key, link = attest(card, fresh.device.public_hex, "123456")
    signed = fresh.restore_from_link(user_key, link, "Suzy", "Laptop")

    assert signed.body.user_key == user.public_hex
    assert signed.signer_pubkey_hex == fresh.device.public_hex
    assert signed.body.devices[0].chain == [link]
    # The YubiKey signs exactly what the phrase would have signed.
    assert link == user.attest(fresh.device.public_hex)
    assert len(card.signed) == 1 and len(card.signed[0]) < 100
    assert fresh.roster() is not None


def test_restored_device_can_link_and_sign_rosters(tmp_path):
    _, user = _identity(tmp_path)
    card = FakeCard()
    write_user_key(card, user, "12345678", user.public_hex)
    fresh = _store(tmp_path, "other.json")
    fresh.restore_from_link(*attest(card, fresh.device.public_hex, "123456"), "Suzy")

    other = DeviceIdentity(Ed25519PrivateKey.generate())
    signed = fresh.link(other.public_hex, "Desktop")
    assert signed.body.version == 2
    assert {d.device_key for d in signed.body.devices} == {
        fresh.device.public_hex,
        other.public_hex,
    }


def test_writing_is_refused_for_another_identity(tmp_path):
    store, _ = _identity(tmp_path)
    stranger = UserKey.generate()
    card = FakeCard()
    with pytest.raises(SecurityKeyError) as exc:
        write_user_key(card, stranger, "12345678", store.roster().body.user_key)
    assert exc.value.code == "not_this_identity"
    assert card.key is None


def test_occupied_slot_needs_overwrite(tmp_path):
    _, user = _identity(tmp_path)
    card = FakeCard()
    card.other_key = True
    with pytest.raises(SecurityKeyError) as exc:
        write_user_key(card, user, "12345678", user.public_hex)
    assert exc.value.code == "slot_in_use"
    write_user_key(card, user, "12345678", user.public_hex, overwrite=True)
    assert card.status().holds(user.public_hex) == "this"


def test_writing_again_is_a_no_op(tmp_path):
    _, user = _identity(tmp_path)
    card = FakeCard()
    write_user_key(card, user, "12345678", user.public_hex)
    # Already there: no admin PIN needed, nothing rewritten.
    write_user_key(card, user, "wrong", user.public_hex)


def test_old_yubikey_is_refused(tmp_path):
    _, user = _identity(tmp_path)
    with pytest.raises(SecurityKeyError) as exc:
        write_user_key(FakeCard(supported=False), user, "12345678", user.public_hex)
    assert exc.value.code == "unsupported"


def test_wrong_pin_and_empty_key(tmp_path):
    _, user = _identity(tmp_path)
    device = DeviceIdentity(Ed25519PrivateKey.generate())
    with pytest.raises(SecurityKeyError) as exc:
        attest(FakeCard(), device.public_hex, "123456")
    assert exc.value.code == "empty"

    card = FakeCard()
    write_user_key(card, user, "12345678", user.public_hex)
    with pytest.raises(SecurityKeyError) as exc:
        attest(card, device.public_hex, "000000")
    assert exc.value.code == "wrong_pin" and exc.value.attempts == 2


def test_bad_signature_is_caught(tmp_path):
    _, user = _identity(tmp_path)
    card = FakeCard()
    write_user_key(card, user, "12345678", user.public_hex)
    card.sign = lambda message, pin: bytes(64)
    device = DeviceIdentity(Ed25519PrivateKey.generate())
    with pytest.raises(SecurityKeyError) as exc:
        attest(card, device.public_hex, "123456")
    assert exc.value.code == "mismatch"


def test_restore_refuses_a_device_with_an_identity(tmp_path):
    store, user = _identity(tmp_path)
    with pytest.raises(RosterError):
        store.restore_from_link(
            user.public_hex, user.attest(store.device.public_hex), "Suzy"
        )


def test_restore_refuses_a_link_for_another_device(tmp_path):
    user = UserKey.generate()
    fresh = _store(tmp_path)
    elsewhere = DeviceIdentity(Ed25519PrivateKey.generate())
    with pytest.raises(RosterError):
        fresh.restore_from_link(
            user.public_hex, user.attest(elsewhere.public_hex), "Suzy"
        )
    assert fresh.roster() is None


def test_pick():
    one, two = FakeCard(1), FakeCard(2)
    assert pick([one], None) is one
    assert pick([one, two], 2) is two
    for cards, serial, code in (
        ([], None, "no_key"),
        ([one, two], None, "several_keys"),
        ([one], 9, "no_key"),
    ):
        with pytest.raises(SecurityKeyError) as exc:
            pick(cards, serial)
        assert exc.value.code == code


def test_the_display_name_rides_along_on_the_key(tmp_path):
    store, user = _identity(tmp_path)
    card = FakeCard()
    status = write_user_key(
        card, user, "12345678", store.roster().body.user_key, name="Suzy"
    )
    assert status.name == "Suzy"
    # A new name is written again, even though the key is the same.
    assert (
        write_user_key(
            card, user, "12345678", store.roster().body.user_key, name="Suzy Chi"
        ).name
        == "Suzy Chi"
    )


def test_name_in_login_data():
    from suzent.identity.security_key import decode_name, encode_name

    assert decode_name(encode_name("小明")) == "小明"
    assert decode_name(b"alice@example.com") is None
    assert len(encode_name("x" * 400)) <= 254
