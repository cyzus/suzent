"""Key encodings and signed messages, byte-compatible with enoxian.

enoxian writes an Ed25519 public key as the hex of its libp2p protobuf
encoding (``08 01 12 20`` followed by the 32 key bytes), and a user or device
vouches for another device by signing ``attestation_message``. Suzent uses the
same bytes so one recovery phrase and one attestation chain work in both.
"""

from __future__ import annotations

import hashlib
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ED25519_PROTOBUF_PREFIX = bytes([0x08, 0x01, 0x12, 0x20])
ATTESTATION_DOMAIN = b"enoxian-device-attestation-v1"
COMMS_BINDING_DOMAIN = b"suzent-comms-key-binding-v1"


class IdentityKeyError(ValueError):
    """A key or signature is malformed."""


def raw_public(key: Ed25519PublicKey) -> bytes:
    return key.public_bytes(Encoding.Raw, PublicFormat.Raw)


def encode_public_key(key: Ed25519PublicKey) -> str:
    """hex(protobuf) of an Ed25519 public key, as enoxian writes it."""
    return (ED25519_PROTOBUF_PREFIX + raw_public(key)).hex()


def decode_public_key(pubkey_hex: str) -> Ed25519PublicKey:
    try:
        data = bytes.fromhex(pubkey_hex.strip())
    except ValueError:
        raise IdentityKeyError("Public key is not hex") from None
    if len(data) != 36 or not data.startswith(ED25519_PROTOBUF_PREFIX):
        raise IdentityKeyError("Public key is not an encoded Ed25519 key")
    return Ed25519PublicKey.from_public_bytes(data[4:])


def fingerprint(pubkey_hex: str) -> str:
    """A short, stable label for a public key, safe to show and log."""
    digest = hashlib.sha256(bytes.fromhex(decode_public_key_hex(pubkey_hex)))
    return digest.hexdigest()[:16]


def decode_public_key_hex(pubkey_hex: str) -> str:
    """The canonical lower-case hex of a valid encoded key."""
    return encode_public_key(decode_public_key(pubkey_hex))


def _framed(domain: bytes, payload: bytes) -> bytes:
    return domain + struct.pack(">I", len(payload)) + payload


def attestation_message(device_pubkey_hex: str) -> bytes:
    """What a signer signs to vouch for a device key (enoxian's format)."""
    canonical = decode_public_key_hex(device_pubkey_hex)
    return _framed(ATTESTATION_DOMAIN, bytes.fromhex(canonical))


def comms_binding_message(comms_public_point: bytes) -> bytes:
    """What a device key signs to adopt a P-256 key for relay encryption."""
    if len(comms_public_point) != 65 or comms_public_point[0] != 0x04:
        raise IdentityKeyError("Expected an uncompressed P-256 point")
    return _framed(COMMS_BINDING_DOMAIN, comms_public_point)


def sign(key: Ed25519PrivateKey, message: bytes) -> str:
    return key.sign(message).hex()


def verify(pubkey_hex: str, message: bytes, signature_hex: str) -> bool:
    try:
        decode_public_key(pubkey_hex).verify(bytes.fromhex(signature_hex), message)
    except (InvalidSignature, ValueError):
        return False
    return True
