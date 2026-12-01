"""This install's Ed25519 device key.

The private seed lives in the OS keyring through the secret manager, never in
a file under ``~/.suzent``. It is what later joins the user's identity: the
user key, or another of the user's devices, signs its public key.
"""

from __future__ import annotations

import threading

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)

from suzent.core.secrets import SecretManager, get_secret_manager
from suzent.identity import keys
from suzent.logger import get_logger

logger = get_logger(__name__)

DEVICE_KEY_SECRET = "SUZENT_IDENTITY::device_key"


class DeviceIdentity:
    def __init__(self, key: Ed25519PrivateKey) -> None:
        self._key = key
        self.public_hex = keys.encode_public_key(key.public_key())
        self.fingerprint = keys.fingerprint(self.public_hex)

    @classmethod
    def load_or_create(cls, secrets: SecretManager) -> DeviceIdentity:
        stored = secrets.get_backend_only(DEVICE_KEY_SECRET)
        if stored:
            try:
                return cls(Ed25519PrivateKey.from_private_bytes(bytes.fromhex(stored)))
            except ValueError:
                # Replacing it would silently change who this device is.
                raise ValueError("The stored device key is unreadable") from None
        key = Ed25519PrivateKey.generate()
        seed = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        secrets.set_backend_only(DEVICE_KEY_SECRET, seed.hex())
        identity = cls(key)
        logger.info("Created device key {}", identity.fingerprint)
        return identity

    def sign(self, message: bytes) -> str:
        return keys.sign(self._key, message)

    def bind_comms_key(self, comms_public_point: bytes) -> str:
        """Sign the P-256 key this device uses for relay encryption."""
        return self.sign(keys.comms_binding_message(comms_public_point))


_lock = threading.Lock()
_cached: DeviceIdentity | None = None


def get_device_identity() -> DeviceIdentity:
    global _cached
    with _lock:
        if _cached is None:
            _cached = DeviceIdentity.load_or_create(get_secret_manager())
        return _cached
