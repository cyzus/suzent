"""The user key: the root of one person's identity across all their devices.

It is derived from a 32-byte seed exactly as enoxian derives it (HKDF-SHA256,
salt ``enoxian-user-v1``, info ``user-root-key``), so the same recovery phrase
yields the same user key in both. Its only job is to vouch for devices; day to
day, devices vouch for each other through attestation chains.
"""

from __future__ import annotations

import os

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from suzent.identity import keys
from suzent.identity.chain import ChainLink
from suzent.identity.phrase import SEED_BYTES, phrase_to_seed, seed_to_phrase

USER_KEY_SALT = b"enoxian-user-v1"
USER_KEY_INFO = b"user-root-key"


class UserKey:
    def __init__(self, seed: bytes) -> None:
        if len(seed) != SEED_BYTES:
            raise ValueError("A user seed is exactly 32 bytes")
        self.seed = seed
        okm = HKDF(
            algorithm=SHA256(), length=32, salt=USER_KEY_SALT, info=USER_KEY_INFO
        ).derive(seed)
        self._key = Ed25519PrivateKey.from_private_bytes(okm)
        self.public_hex = keys.encode_public_key(self._key.public_key())
        self.fingerprint = keys.fingerprint(self.public_hex)

    @classmethod
    def generate(cls) -> UserKey:
        return cls(os.urandom(SEED_BYTES))

    @classmethod
    def from_phrase(cls, phrase: str) -> UserKey:
        return cls(phrase_to_seed(phrase))

    @property
    def phrase(self) -> str:
        return seed_to_phrase(self.seed)

    @property
    def private_key(self) -> Ed25519PrivateKey:
        """The key itself, to hand to a security key that will hold it."""
        return self._key

    def sign(self, message: bytes) -> str:
        return keys.sign(self._key, message)

    def attest(self, device_pubkey_hex: str) -> ChainLink:
        """The first link of a device's chain: the user key vouches for it."""
        subject = keys.decode_public_key_hex(device_pubkey_hex)
        return ChainLink(
            signer_pubkey_hex=self.public_hex,
            subject_pubkey_hex=subject,
            sig=self.sign(keys.attestation_message(subject)),
        )
