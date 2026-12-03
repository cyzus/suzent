"""Access between the user's own computers, from the roster.

Computers in the same identity trust each other without a separate pairing.
After two of them swap rosters, each asks the other for an access token: the
request carries a fresh X25519 key and is signed with the asking computer's
device key; the answer is the token, encrypted to that key and signed by the
answering computer. A token is only ever given to a computer the roster lists,
and its scope follows that computer's preset:

- full: talk to the agent and run this computer's capabilities
- chat: talk to the agent only
- read: see what this computer offers

The tokens live in the same stores as other control grants, marked with the
holder's device key, so the existing peer features work on them unchanged.
Whenever the roster changes, tokens of removed computers are revoked, scopes
follow new presets, and peers that left the roster are forgotten.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import time
from typing import Any

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from suzent.identity import keys
from suzent.identity.key_share import exchange_cipher, raw_x25519
from suzent.identity.roster import Preset, RosterDevice
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger
from suzent.nodes.device_store import DeviceTokenStore
from suzent.nodes.peer_store import PeerGrantStore

logger = get_logger(__name__)

REQUEST_DOMAIN = b"suzent-peer-access-request-v1"
REPLY_DOMAIN = b"suzent-peer-access-reply-v1"
KDF_INFO = b"suzent-peer-access-v1"
HOLDER_PREFIX = "identity:"
MAX_SKEW = 300
MAX_REPLY = 16 * 1024

SCOPES: dict[Preset, str] = {"full": "agent", "chat": "chat", "read": "read"}


class PeerAccessError(ValueError):
    pass


def holder(device_key: str) -> str:
    """How tokens and peers of an identity computer are marked."""
    return HOLDER_PREFIX + device_key


def holder_key(node_identity: str) -> str | None:
    if not node_identity.startswith(HOLDER_PREFIX):
        return None
    return node_identity.removeprefix(HOLDER_PREFIX)


def _computer(store: IdentityStore, device_key: str) -> RosterDevice | None:
    """Another computer (not a phone) in this device's roster."""
    signed = store.roster()
    if signed is None or device_key == store.device.public_hex:
        return None
    member = signed.body.device(device_key)
    return member if member is not None and member.platform is None else None


def _request_message(ephemeral: bytes, target: str, issued_at: int) -> bytes:
    return keys.framed(
        REQUEST_DOMAIN, ephemeral + bytes.fromhex(target) + str(issued_at).encode()
    )


def _reply_message(theirs: bytes, ours: bytes, nonce: bytes, ct: bytes) -> bytes:
    digest = hashlib.sha256(nonce + ct).digest()
    return keys.framed(REPLY_DOMAIN, theirs + ours + digest)


def build_request(store: IdentityStore, target: str) -> tuple[dict, X25519PrivateKey]:
    ephemeral = X25519PrivateKey.generate()
    raw = raw_x25519(ephemeral.public_key())
    issued_at = int(time.time())
    return {
        "device_key": store.device.public_hex,
        "ephemeral": raw.hex(),
        "issued_at": issued_at,
        "sig": store.device.sign(_request_message(raw, target, issued_at)),
    }, ephemeral


def _token_for(tokens: DeviceTokenStore, member: RosterDevice) -> tuple[str, str]:
    scope = SCOPES[member.preset]
    marked = holder(member.device_key)
    if found := tokens.for_identity(marked):
        token, record = found
        if record.get("status", "active") == "active":
            tokens.set_scope(record["device_id"], scope)
            return token, scope
        tokens.revoke(record["device_id"])
    _, token = tokens.mint(member.name, "suzent", scope=scope, node_identity=marked)
    logger.info(
        "Gave {} {} access to this computer",
        keys.fingerprint(member.device_key),
        scope,
    )
    return token, scope


def answer(
    store: IdentityStore, tokens: DeviceTokenStore, request: dict[str, Any]
) -> dict:
    """Seal an access token for the asking computer, if the roster lists it."""
    try:
        device_key = keys.decode_public_key_hex(str(request.get("device_key", "")))
        theirs = bytes.fromhex(str(request.get("ephemeral", "")))
        issued_at = int(request.get("issued_at", 0))
    except (ValueError, TypeError) as exc:
        raise PeerAccessError("Malformed request") from exc
    if len(theirs) != 32:
        raise PeerAccessError("Malformed request")
    if abs(time.time() - issued_at) > MAX_SKEW:
        raise PeerAccessError("The request is too old; check both clocks")
    member = _computer(store, device_key)
    if member is None:
        raise PeerAccessError("Not one of this identity's computers")
    message = _request_message(theirs, store.device.public_hex, issued_at)
    if not keys.verify(device_key, message, str(request.get("sig", ""))):
        raise PeerAccessError("Bad signature")

    token, scope = _token_for(tokens, member)
    ephemeral = X25519PrivateKey.generate()
    ours = raw_x25519(ephemeral.public_key())
    nonce = os.urandom(12)
    aad = bytes.fromhex(device_key) + bytes.fromhex(store.device.public_hex)
    plain = json.dumps({"token": token, "scope": scope}).encode()
    cipher = exchange_cipher(ephemeral, theirs, theirs, ours, KDF_INFO)
    ct = cipher.encrypt(nonce, plain, aad)
    return {
        "device_key": store.device.public_hex,
        "ephemeral": ours.hex(),
        "nonce": nonce.hex(),
        "ciphertext": base64.b64encode(ct).decode(),
        "sig": store.device.sign(_reply_message(theirs, ours, nonce, ct)),
    }


def open_reply(
    store: IdentityStore, ephemeral: X25519PrivateKey, peer: str, reply: dict
) -> str:
    """The token in a reply from ``peer``, after checking it came from there."""
    if _computer(store, peer) is None:
        raise PeerAccessError("Not one of this identity's computers")
    try:
        sender = keys.decode_public_key_hex(str(reply.get("device_key", "")))
        ours = bytes.fromhex(str(reply.get("ephemeral", "")))
        nonce = bytes.fromhex(str(reply.get("nonce", "")))
        ct = base64.b64decode(str(reply.get("ciphertext", "")), validate=True)
    except ValueError as exc:
        raise PeerAccessError("Malformed reply") from exc
    if sender != peer or len(ours) != 32 or len(nonce) != 12:
        raise PeerAccessError("Malformed reply")
    mine = raw_x25519(ephemeral.public_key())
    if not keys.verify(
        peer, _reply_message(mine, ours, nonce, ct), str(reply.get("sig", ""))
    ):
        raise PeerAccessError("Bad signature")
    aad = bytes.fromhex(store.device.public_hex) + bytes.fromhex(peer)
    try:
        plain = exchange_cipher(ephemeral, ours, mine, ours, KDF_INFO).decrypt(
            nonce, ct, aad
        )
    except InvalidTag as exc:
        raise PeerAccessError("Could not decrypt") from exc
    token = json.loads(plain).get("token")
    if not isinstance(token, str) or not token:
        raise PeerAccessError("Malformed reply")
    return token


def _replace_old_link(
    peers: PeerGrantStore, tokens: DeviceTokenStore, base: str, peer: str
) -> None:
    """Drop the grant this computer gave under the old pairing at ``base``.

    The roster now decides that access; the peer record itself is taken over
    by the new token.
    """
    for record in peers.list_peers():
        if record["base_url"] != base.rstrip("/") or holder_key(
            record.get("node_identity", "")
        ):
            continue
        reverse = (peers.get(record["peer_id"]) or {}).get("reverse_device_id")
        if reverse:
            tokens.revoke(reverse)
            peers.set_reverse_device_id(record["peer_id"], None)
        logger.info("Moved the old link with {} to the roster", keys.fingerprint(peer))


async def fetch_access(
    client: httpx.AsyncClient,
    store: IdentityStore,
    peers: PeerGrantStore,
    tokens: DeviceTokenStore,
    base: str,
    peer: str,
) -> str | None:
    """Ask the computer at ``base`` (device ``peer``) for access; the peer id."""
    request, ephemeral = build_request(store, peer)
    try:
        response = await client.post(f"{base}/identity/access", json=request)
    except httpx.HTTPError:
        return None
    if response.status_code != 200 or len(response.content) > MAX_REPLY:
        logger.debug(
            "No access from {} ({})", keys.fingerprint(peer), response.status_code
        )
        return None
    try:
        token = open_reply(store, ephemeral, peer, response.json())
    except (PeerAccessError, ValueError) as exc:
        logger.warning("Ignored access from {}: {}", keys.fingerprint(peer), exc)
        return None
    member = _computer(store, peer)
    if member is None:
        return None
    await asyncio.to_thread(_replace_old_link, peers, tokens, base, peer)
    return await asyncio.to_thread(
        peers.add, member.name, base, token, "trigger", holder(peer)
    )


def follow_roster(
    store: IdentityStore, tokens: DeviceTokenStore, peers: PeerGrantStore
) -> None:
    """Apply roster changes to the access between computers."""
    signed = store.roster()
    me = store.device.public_hex
    listed = (
        {
            d.device_key: d
            for d in signed.body.devices
            if d.platform is None and d.device_key != me
        }
        if signed
        else {}
    )
    for record in tokens.list_devices():
        key = holder_key(record.get("node_identity", ""))
        if key is None:
            continue
        member = listed.get(key)
        if member is None:
            tokens.revoke(record["device_id"])
            logger.info("Ended access for {}, no longer listed", keys.fingerprint(key))
        else:
            tokens.set_scope(record["device_id"], SCOPES[member.preset])
    for peer in peers.list_peers():
        key = holder_key(peer.get("node_identity", ""))
        if key is not None and key not in listed:
            peers.remove(peer["peer_id"])
            logger.info("Forgot {}, no longer listed", keys.fingerprint(key))
