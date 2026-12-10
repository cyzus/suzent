"""A YubiKey that holds the user key.

The user key is imported into the OpenPGP signature slot of a YubiKey 5
(firmware 5.2.3 or later, which signs with Ed25519). Imported rather than
generated on the key, so it is the very key the recovery phrase gives: a
signature from the YubiKey is a signature from the phrase, enoxian accepts it,
and the same phrase can fill a second YubiKey as a spare.

The key only ever signs one thing here: the attestation that makes a computer
the first member of a restored identity. Each signature needs the PIN and a
touch. Talking to the YubiKey needs the optional ``security-key`` extra
(yubikey-manager); without it the feature reports itself unavailable.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal, Protocol

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from suzent.identity import keys
from suzent.identity.chain import ChainLink
from suzent.identity.user import UserKey
from suzent.logger import get_logger

logger = get_logger(__name__)

type ErrorCode = Literal[
    "unavailable",
    "no_key",
    "several_keys",
    "unsupported",
    "wrong_pin",
    "pin_blocked",
    "slot_in_use",
    "not_this_identity",
    "empty",
    "mismatch",
    "card_error",
]

# What a YubiKey's signature slot holds, seen from this identity.
type Holds = Literal["this", "other", "empty"]


class SecurityKeyError(Exception):
    def __init__(
        self, code: ErrorCode, message: str, attempts: int | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.attempts = attempts


@dataclass(frozen=True)
class CardStatus:
    serial: int | None
    version: str
    # Whether this YubiKey can hold an Ed25519 key in its OpenPGP app.
    supported: bool
    # The encoded Ed25519 key in the signature slot, if it holds one.
    user_key: str | None
    # Whether the signature slot holds any key at all, Ed25519 or not.
    occupied: bool
    # The display name Suzent kept on the key, to restore without typing it.
    name: str | None = None

    def holds(self, user_key: str | None) -> Holds:
        if not self.occupied:
            return "empty"
        return "this" if user_key and self.user_key == user_key else "other"


class Card(Protocol):
    serial: int | None

    def status(self) -> CardStatus: ...

    def write_user_key(
        self, private: Ed25519PrivateKey, admin_pin: str, name: str | None = None
    ) -> None: ...

    def sign(self, message: bytes, pin: str) -> bytes: ...


def write_user_key(
    card: Card,
    user: UserKey,
    admin_pin: str,
    identity_key: str | None,
    overwrite: bool = False,
    name: str | None = None,
) -> CardStatus:
    """Put the user key into ``card`` and check it came back the same.

    Refuses a phrase for another identity than this computer's, and a
    signature slot that already holds some other key unless ``overwrite``:
    that key may be what signs the user's git commits or mail.
    """
    if identity_key is None or user.public_hex != identity_key:
        raise SecurityKeyError(
            "not_this_identity", "These words are not this computer's identity"
        )
    before = card.status()
    if not before.supported:
        raise SecurityKeyError(
            "unsupported", "This security key cannot hold an Ed25519 key"
        )
    if before.holds(user.public_hex) == "this" and before.name == name:
        return before
    if before.occupied and before.holds(user.public_hex) != "this" and not overwrite:
        raise SecurityKeyError(
            "slot_in_use", "The security key's signing slot already holds a key"
        )
    card.write_user_key(user.private_key, admin_pin, name)
    after = card.status()
    if after.user_key != user.public_hex:
        raise SecurityKeyError(
            "mismatch", "The security key does not hold the key that was written"
        )
    logger.info("Security key {} now holds the user key", card.serial)
    return after


def attest(card: Card, device_pubkey_hex: str, pin: str) -> tuple[str, ChainLink]:
    """Have the user key on ``card`` vouch for a device.

    Returns the user key and the first link of the device's chain.
    """
    user_key = card.status().user_key
    if user_key is None:
        raise SecurityKeyError("empty", "The security key holds no identity")
    subject = keys.decode_public_key_hex(device_pubkey_hex)
    message = keys.attestation_message(subject)
    link = ChainLink(
        signer_pubkey_hex=user_key,
        subject_pubkey_hex=subject,
        sig=card.sign(message, pin).hex(),
    )
    if not link.is_valid():
        raise SecurityKeyError(
            "mismatch", "The security key's signature does not verify"
        )
    return user_key, link


class YubiKeyCard:
    """A plugged-in YubiKey, opened afresh for every operation."""

    def __init__(self, device: object, serial: int | None, version: str) -> None:
        self._device = device
        self.serial = serial
        self.version = version

    @contextmanager
    def _session(self) -> Iterator[object]:
        from yubikit.core import InvalidPinError, NotSupportedError
        from yubikit.core.smartcard import ApduError, SmartCardConnection
        from yubikit.openpgp import OpenPgpSession

        try:
            with self._device.open_connection(SmartCardConnection) as connection:
                yield OpenPgpSession(connection)
        except InvalidPinError as exc:
            attempts = exc.attempts_remaining
            if attempts == 0:
                raise SecurityKeyError("pin_blocked", "The PIN is blocked", 0) from exc
            raise SecurityKeyError("wrong_pin", "Wrong PIN", attempts) from exc
        except NotSupportedError as exc:
            raise SecurityKeyError("unsupported", str(exc)) from exc
        except ApduError as exc:
            raise SecurityKeyError(
                "card_error", f"The security key refused (status {exc.sw:04X})"
            ) from exc

    def status(self) -> CardStatus:
        from yubikit.core import NotSupportedError
        from yubikit.core.smartcard import ApduError
        from yubikit.openpgp import KEY_REF, KEY_STATUS, OID, EcAttributes

        with self._session() as session:
            supported = session.version >= (5, 2, 3)
            try:
                status = session.get_key_information().get(KEY_REF.SIG)
                occupied = status not in (None, KEY_STATUS.NONE)
            except (NotSupportedError, AttributeError):
                occupied = True
            user_key = None
            attributes = session.get_algorithm_attributes(KEY_REF.SIG)
            is_ed25519 = (
                isinstance(attributes, EcAttributes) and attributes.oid == OID.Ed25519
            )
            if occupied and is_ed25519:
                try:
                    public = session.get_public_key(KEY_REF.SIG)
                except ApduError:
                    occupied = False
                else:
                    if isinstance(public, Ed25519PublicKey):
                        user_key = keys.encode_public_key(public)
            name = read_name(session)
        return CardStatus(
            serial=self.serial,
            version=self.version,
            supported=supported,
            user_key=user_key,
            occupied=occupied,
            name=name,
        )

    def write_user_key(
        self, private: Ed25519PrivateKey, admin_pin: str, name: str | None = None
    ) -> None:
        from yubikit.openpgp import DO, KEY_REF, UIF

        with self._session() as session:
            session.verify_admin(admin_pin)
            session.put_key(KEY_REF.SIG, private)
            if not session.get_uif(KEY_REF.SIG).is_fixed:
                session.set_uif(KEY_REF.SIG, UIF.ON)
            if name and _login_data_free(session):
                session.put_data(DO.LOGIN_DATA, encode_name(name))

    def sign(self, message: bytes, pin: str) -> bytes:
        from cryptography.hazmat.primitives.hashes import SHA256

        with self._session() as session:
            session.verify_pin(pin)
            # Ed25519 signs the message itself; the hash is not used.
            return session.sign(message, SHA256())


# The display name goes in the OpenPGP login data object, which anyone can read
# without the PIN. It is left alone when something else already uses it.
NAME_PREFIX = b"suzent-name\x00"
MAX_LOGIN_DATA = 254


def encode_name(name: str) -> bytes:
    data = NAME_PREFIX + name.strip().encode()
    while len(data) > MAX_LOGIN_DATA:
        name = name[:-1]
        data = NAME_PREFIX + name.strip().encode()
    return data


def decode_name(data: bytes) -> str | None:
    if not data.startswith(NAME_PREFIX):
        return None
    try:
        name = data[len(NAME_PREFIX) :].decode().strip()
    except UnicodeDecodeError:
        return None
    return name[:64] or None


def read_name(session: object) -> str | None:
    from yubikit.core.smartcard import ApduError
    from yubikit.openpgp import DO

    try:
        return decode_name(bytes(session.get_data(DO.LOGIN_DATA)))
    except (ApduError, ValueError):
        return None


def _login_data_free(session: object) -> bool:
    from yubikit.core.smartcard import ApduError
    from yubikit.openpgp import DO

    try:
        data = bytes(session.get_data(DO.LOGIN_DATA))
    except ApduError:
        return True
    return not data or data.startswith(NAME_PREFIX)


def available() -> bool:
    try:
        import ykman.device  # noqa: F401
        import yubikit.openpgp  # noqa: F401
    except ImportError:
        return False
    return True


def list_cards() -> list[Card]:
    if not available():
        raise SecurityKeyError(
            "unavailable", "Turn on the Security key plugin to use a YubiKey"
        )
    from ykman.device import list_all_devices
    from yubikit.core.smartcard import SmartCardConnection

    try:
        found = list_all_devices([SmartCardConnection])
    except Exception as exc:
        # No smart card service (pcscd on Linux) reads as no key at all.
        logger.warning("Could not list security keys: {}", exc)
        return []
    return [
        YubiKeyCard(device, info.serial, str(info.version)) for device, info in found
    ]


def pick(cards: list[Card], serial: int | None) -> Card:
    if serial is not None:
        for card in cards:
            if card.serial == serial:
                return card
        raise SecurityKeyError("no_key", "That security key is not plugged in")
    if not cards:
        raise SecurityKeyError("no_key", "Plug in your security key")
    if len(cards) > 1:
        raise SecurityKeyError("several_keys", "Plug in only one security key")
    return cards[0]
