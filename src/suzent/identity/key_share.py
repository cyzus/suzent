"""Passing API keys between the user's own computers.

API keys never go into the memory vault or any Git history. Instead, after
two computers of the same identity swap rosters, the one asking sends the
names of the provider keys it already has and a fresh X25519 key; the other
answers with the keys it lacks, encrypted to that key and signed with its
device key. Both sides check the other is a full device in the roster, so
only the user's own computers ever see the keys, and only in transit.

A computer only fills in keys it doesn't have: it never overwrites a key
the user set on it.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
from typing import Any

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from suzent.core.secrets import SecretManager
from suzent.identity import keys
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

REQUEST_DOMAIN = b"suzent-key-share-request-v1"
REPLY_DOMAIN = b"suzent-key-share-reply-v1"
KDF_INFO = b"suzent-key-share-v1"
MAX_REQUEST = 64 * 1024
MAX_REPLY = 256 * 1024


class KeyShareError(ValueError):
    pass


def shareable_key_names() -> list[str]:
    """The secret fields of every known model provider."""
    from suzent.core.providers.catalog import PROVIDER_REGISTRY

    names: set[str] = set()
    for spec in PROVIDER_REGISTRY:
        names.update(spec.env_keys)
        names.update(
            str(f["key"])
            for f in spec.fields
            if f.get("type") == "secret" and f.get("key")
        )
    return sorted(names)


def raw_x25519(public: X25519PublicKey) -> bytes:
    return public.public_bytes(Encoding.Raw, PublicFormat.Raw)


def _request_message(ephemeral: bytes, have: list[str]) -> bytes:
    return keys.framed(REQUEST_DOMAIN, ephemeral + json.dumps(sorted(have)).encode())


def _reply_message(theirs: bytes, ours: bytes, nonce: bytes, ct: bytes) -> bytes:
    digest = hashlib.sha256(nonce + ct).digest()
    return keys.framed(REPLY_DOMAIN, theirs + ours + digest)


def exchange_cipher(
    private: X25519PrivateKey,
    peer: bytes,
    requester_eph: bytes,
    sender_eph: bytes,
    info: bytes = KDF_INFO,
) -> ChaCha20Poly1305:
    shared = private.exchange(X25519PublicKey.from_public_bytes(peer))
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=info + requester_eph + sender_eph,
    ).derive(shared)
    return ChaCha20Poly1305(key)


def _full_member(store: IdentityStore, device_key: str) -> bool:
    signed = store.roster()
    if signed is None or device_key == store.device.public_hex:
        return False
    member = signed.body.device(device_key)
    return member is not None and member.preset == "full"


def build_request(
    store: IdentityStore, secrets: SecretManager
) -> tuple[dict, X25519PrivateKey]:
    ephemeral = X25519PrivateKey.generate()
    raw = raw_x25519(ephemeral.public_key())
    have = [name for name in shareable_key_names() if secrets.get(name)]
    request = {
        "device_key": store.device.public_hex,
        "ephemeral": raw.hex(),
        "have": have,
        "sig": store.device.sign(_request_message(raw, have)),
    }
    return request, ephemeral


def answer(
    store: IdentityStore, secrets: SecretManager, request: dict[str, Any]
) -> dict:
    """Seal the keys the asking computer lacks, if it is one of ours."""
    try:
        device_key = keys.decode_public_key_hex(str(request.get("device_key", "")))
        theirs = bytes.fromhex(str(request.get("ephemeral", "")))
        have = [str(name) for name in request.get("have") or []]
    except ValueError as exc:
        raise KeyShareError("Malformed request") from exc
    if len(theirs) != 32:
        raise KeyShareError("Malformed request")
    if not _full_member(store, device_key):
        raise KeyShareError("Not one of this identity's computers")
    if not keys.verify(
        device_key, _request_message(theirs, have), str(request.get("sig", ""))
    ):
        raise KeyShareError("Bad signature")

    values = {
        name: value
        for name in shareable_key_names()
        if name not in have and (value := secrets.get_backend_only(name))
    }
    ephemeral = X25519PrivateKey.generate()
    ours = raw_x25519(ephemeral.public_key())
    nonce = os.urandom(12)
    aad = bytes.fromhex(device_key) + bytes.fromhex(store.device.public_hex)
    ct = exchange_cipher(ephemeral, theirs, theirs, ours).encrypt(
        nonce, json.dumps(values).encode(), aad
    )
    if values:
        logger.info("Sent {} API keys to {}", len(values), keys.fingerprint(device_key))
    return {
        "device_key": store.device.public_hex,
        "ephemeral": ours.hex(),
        "nonce": nonce.hex(),
        "ciphertext": base64.b64encode(ct).decode(),
        "sig": store.device.sign(_reply_message(theirs, ours, nonce, ct)),
    }


def open_reply(
    store: IdentityStore,
    ephemeral: X25519PrivateKey,
    peer: str,
    reply: dict[str, Any],
) -> dict[str, str]:
    """The keys in a reply from ``peer``, after checking it came from there."""
    if not _full_member(store, peer):
        raise KeyShareError("Not one of this identity's computers")
    try:
        sender = keys.decode_public_key_hex(str(reply.get("device_key", "")))
        ours = bytes.fromhex(str(reply.get("ephemeral", "")))
        nonce = bytes.fromhex(str(reply.get("nonce", "")))
        ct = base64.b64decode(str(reply.get("ciphertext", "")), validate=True)
    except ValueError as exc:
        raise KeyShareError("Malformed reply") from exc
    if sender != peer or len(ours) != 32 or len(nonce) != 12:
        raise KeyShareError("Malformed reply")
    mine = raw_x25519(ephemeral.public_key())
    if not keys.verify(
        peer, _reply_message(mine, ours, nonce, ct), str(reply.get("sig", ""))
    ):
        raise KeyShareError("Bad signature")
    aad = bytes.fromhex(store.device.public_hex) + bytes.fromhex(peer)
    try:
        plain = exchange_cipher(ephemeral, ours, mine, ours).decrypt(nonce, ct, aad)
    except InvalidTag as exc:
        raise KeyShareError("Could not decrypt") from exc
    values = json.loads(plain)
    if not isinstance(values, dict):
        raise KeyShareError("Malformed reply")
    allowed = set(shareable_key_names())
    return {
        str(k): str(v)
        for k, v in values.items()
        if k in allowed and isinstance(v, str) and v
    }


def store_missing(secrets: SecretManager, values: dict[str, str]) -> list[str]:
    """Save the keys this computer lacks; never overwrite one it has."""
    added = [name for name, value in values.items() if not secrets.get(name)]
    for name in added:
        secrets.set(name, values[name])
    if added:
        from suzent.core.providers.helpers import invalidate_default_model_cache

        invalidate_default_model_cache()
    return added


async def fetch_missing_keys(
    client: httpx.AsyncClient,
    store: IdentityStore,
    secrets: SecretManager,
    base: str,
    peer: str,
) -> list[str]:
    """Ask the computer at ``base`` (device ``peer``) for the keys we lack."""
    request, ephemeral = await asyncio.to_thread(build_request, store, secrets)
    try:
        response = await client.post(f"{base}/identity/keys", json=request)
    except httpx.HTTPError:
        return []
    if response.status_code != 200 or len(response.content) > MAX_REPLY:
        return []
    try:
        values = open_reply(store, ephemeral, peer, response.json())
    except (KeyShareError, ValueError) as exc:
        logger.warning("Ignored keys from {}: {}", keys.fingerprint(peer), exc)
        return []
    added = await asyncio.to_thread(store_missing, secrets, values)
    if added:
        logger.info(
            "Received API keys from {}: {}", keys.fingerprint(peer), ", ".join(added)
        )
    return added
