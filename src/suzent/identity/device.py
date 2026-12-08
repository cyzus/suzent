"""This install's Ed25519 device key.

The private seed lives in the OS keyring through the secret manager, never in
a file under ``~/.suzent``. It is what later joins the user's identity: the
user key, or another of the user's devices, signs its public key.
"""

from __future__ import annotations

import functools
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)

from suzent.config import USER_CONFIG_DIR
from suzent.core.secrets import SecretManager, get_secret_manager
from suzent.identity import keys
from suzent.logger import get_logger

logger = get_logger(__name__)

DEVICE_KEY_SECRET = "SUZENT_IDENTITY::device_key"
# The secret backends report a failed read as a missing value, so this public
# record is what tells "never created" apart from "could not be read".
PUBLIC_RECORD = USER_CONFIG_DIR / "device_key.pub"
# The device's ML-DSA-65 key is derived from its Ed25519 seed, so it needs no
# storage of its own. Breaking Ed25519 yields the signing scalar, not the
# seed, so the derived key stays out of a quantum attacker's reach.
PQ_KEY_INFO = b"suzent-device-ml-dsa-65-v1"


class DeviceIdentity:
    def __init__(self, key: Ed25519PrivateKey) -> None:
        self._key = key
        self.public_hex = keys.encode_public_key(key.public_key())
        self.fingerprint = keys.fingerprint(self.public_hex)
        self._pq = MLDSA65PrivateKey.from_seed_bytes(self.derive_secret(PQ_KEY_INFO))
        self.pq_public = keys.encode_pq_key(self._pq.public_key())

    @classmethod
    def load_or_create(
        cls, secrets: SecretManager, public_record: Path = PUBLIC_RECORD
    ) -> DeviceIdentity:
        recorded = (
            public_record.read_text(encoding="utf-8").strip()
            if public_record.exists()
            else None
        )
        stored = secrets.get_backend_only(DEVICE_KEY_SECRET)
        if stored:
            try:
                identity = cls(
                    Ed25519PrivateKey.from_private_bytes(bytes.fromhex(stored))
                )
            except ValueError:
                # Replacing it would silently change who this device is.
                raise ValueError("The stored device key is unreadable") from None
            if recorded is None:
                _write_record(public_record, identity.public_hex)
            elif recorded != identity.public_hex:
                raise ValueError("The stored device key does not match its record")
            return identity
        if recorded is not None:
            raise ValueError(
                "The device key could not be read from the secret store; "
                "refusing to create a new one"
            )
        return cls._create(secrets, public_record)

    @classmethod
    def _create(cls, secrets: SecretManager, public_record: Path) -> DeviceIdentity:
        key = Ed25519PrivateKey.generate()
        seed = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        secrets.set_backend_only(DEVICE_KEY_SECRET, seed.hex())
        identity = cls(key)
        _write_record(public_record, identity.public_hex)
        logger.info("Created device key {}", identity.fingerprint)
        return identity

    def sign(self, message: bytes) -> str:
        return keys.sign(self._key, message)

    def pq_sign(self, message: bytes) -> str:
        return keys.pq_sign(self._pq, message)

    def derive_secret(self, info: bytes) -> bytes:
        """A 32-byte secret tied to this device key, one per ``info``."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        seed = self._key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(
            seed
        )

    def bind_comms_key(self, comms_public_point: bytes) -> str:
        """Sign the P-256 key this device uses for relay encryption."""
        return self.sign(keys.comms_binding_message(comms_public_point))


def _write_record(path: Path, public_hex: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(public_hex + "\n", encoding="utf-8")
    os.replace(tmp, path)


_lock = threading.Lock()
_cached: DeviceIdentity | None = None


def get_device_identity() -> DeviceIdentity:
    global _cached
    with _lock:
        if _cached is None:
            _cached = DeviceIdentity.load_or_create(get_secret_manager())
        return _cached


def renew_device_identity() -> DeviceIdentity:
    """Give this device a new key, for a device outside any identity.

    The old key may have been removed from the user's roster, and removals
    are permanent, so a device joining again comes with a key nobody has
    seen.
    """
    global _cached
    with _lock:
        _cached = DeviceIdentity._create(get_secret_manager(), PUBLIC_RECORD)
        return _cached


@functools.cache
def default_device_name() -> str:
    """The name the user gave this computer, to suggest for its roster entry.

    On macOS that is the Sharing name ("Suzy's MacBook Pro"), which the
    hostname only approximates; elsewhere the hostname is that name.
    """
    if sys.platform == "darwin":
        try:
            name = subprocess.run(
                ["scutil", "--get", "ComputerName"],
                capture_output=True,
                text=True,
                timeout=2,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            name = ""
        if name:
            return name[:100]
    name = socket.gethostname().removesuffix(".local").removesuffix(".lan")
    return (name or "Computer")[:100]
