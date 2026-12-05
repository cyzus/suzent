"""Hybrid key exchange: X25519 together with ML-KEM-768.

Secrets sent between the user's computers (API keys, access tokens) stay
valuable for years, so ciphertext recorded today must not open once a large
quantum computer exists. Every exchange here derives its key from both an
X25519 and an ML-KEM-768 shared secret, so it holds while either does
(identity spec §11.8). A peer on an older version that sends no ML-KEM key
gets the X25519-only exchange it understands.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.asymmetric.mlkem import (
    MLKEM768PrivateKey,
    MLKEM768PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

KEM_PUBLIC_BYTES = 1184
KEM_CIPHERTEXT_BYTES = 1088


class HybridError(ValueError):
    """An ML-KEM key or ciphertext is malformed."""


@dataclass(frozen=True)
class Ephemeral:
    """The asking side's one-time keys for a single exchange."""

    x25519: X25519PrivateKey = field(default_factory=X25519PrivateKey.generate)
    kem: MLKEM768PrivateKey = field(default_factory=MLKEM768PrivateKey.generate)

    def kem_public(self) -> bytes:
        return self.kem.public_key().public_bytes_raw()


def kem_from_secrets(first: bytes, second: bytes) -> MLKEM768PrivateKey:
    """A long-lived ML-KEM key from two 32-byte secrets (its 64-byte seed)."""
    return MLKEM768PrivateKey.from_seed_bytes(first + second)


def encode(data: bytes) -> str:
    return base64.b64encode(data).decode()


def decode(text: object, length: int) -> bytes:
    try:
        data = base64.b64decode(str(text), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HybridError("Malformed ML-KEM data") from exc
    if len(data) != length:
        raise HybridError("Malformed ML-KEM data")
    return data


def encapsulate(kem_public: bytes) -> tuple[bytes, bytes]:
    """A fresh shared secret for ``kem_public`` and the ciphertext that carries it."""
    try:
        public = MLKEM768PublicKey.from_public_bytes(kem_public)
    except ValueError as exc:
        raise HybridError("Malformed ML-KEM key") from exc
    return public.encapsulate()


def decapsulate(private: MLKEM768PrivateKey, ciphertext: bytes) -> bytes:
    try:
        return private.decapsulate(ciphertext)
    except ValueError as exc:
        raise HybridError("Malformed ML-KEM ciphertext") from exc


def combine(classical: bytes, post_quantum: bytes) -> bytes:
    """Key material from both shared secrets, for the caller's HKDF."""
    return post_quantum + classical


def digest(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()
