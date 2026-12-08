"""Access between the user's own computers, from the roster.

Computers in the same identity trust each other without a separate pairing.
After two of them swap rosters, each asks the other for an access token: the
request carries fresh X25519 and ML-KEM-768 keys and is signed with the
asking computer's device key; the answer is the token, encrypted with a key
from both exchanges (X25519 alone with an older computer) and signed by the
answering computer. A token is only ever given to a computer the roster lists,
and its scope follows that computer's preset:

- full: talk to the agent and run this computer's capabilities
- chat: talk to the agent only
- read: see what this computer offers

The tokens live in the same stores as other control grants, marked with the
holder's device key, so the existing peer features work on them unchanged.
Whenever the roster changes, tokens of removed computers are revoked, scopes
follow new presets, and peers that left the roster are forgotten.

Computers that never share a network reach each other through the relay.
Each one writes how to reach its ``peers`` channel (``RelayContact``) into the
identity's contacts box on the relay, signed with its device key and sealed
with a key derived from the roster's ``sync_key``; the others read it, ask for
access through the encrypted channel, and keep the contact on the peer record
so calls fall back to the relay whenever the direct address fails.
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
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)

from suzent.identity import hybrid, keys
from suzent.identity.hybrid import Ephemeral, HybridError
from suzent.identity.key_share import _aead, exchange_cipher, raw_x25519
from suzent.identity.pairing import PairingError, _hkdf, _open, _seal
from suzent.identity.roster import Preset, RosterDevice
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger
from suzent.nodes.device_store import DeviceTokenStore
from suzent.nodes.peer_store import PeerGrantStore
from suzent.relay.peer_client import RelayContact, peer_client

logger = get_logger(__name__)

REQUEST_DOMAIN = b"suzent-peer-access-request-v1"
REPLY_DOMAIN = b"suzent-peer-access-reply-v1"
KDF_INFO = b"suzent-peer-access-v1"
REQUEST_DOMAIN_V2 = b"suzent-peer-access-request-v2"
REPLY_DOMAIN_V2 = b"suzent-peer-access-reply-v2"
KDF_INFO_V2 = b"suzent-peer-access-v2"
HOLDER_PREFIX = "identity:"
MAX_SKEW = 300
MAX_REPLY = 16 * 1024
CONTACT_DOMAIN = b"suzent-relay-contact-v1"
CONTACTS_ID_INFO = b"suzent-contacts-box-v1/id"
CONTACTS_SEAL_INFO = b"suzent-contacts-box-v1/seal"
MAX_CONTACTS = 256 * 1024

SCOPES: dict[Preset, str] = {"full": "full", "chat": "chat", "read": "read"}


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


def _request_message_v2(
    ephemeral: bytes, kem: bytes, target: str, issued_at: int
) -> bytes:
    payload = ephemeral + kem + bytes.fromhex(target) + str(issued_at).encode()
    return keys.framed(REQUEST_DOMAIN_V2, payload)


def _reply_message(theirs: bytes, ours: bytes, nonce: bytes, ct: bytes) -> bytes:
    digest = hashlib.sha256(nonce + ct).digest()
    return keys.framed(REPLY_DOMAIN, theirs + ours + digest)


def _reply_message_v2(
    theirs: bytes, ours: bytes, kem_ct: bytes, nonce: bytes, ct: bytes
) -> bytes:
    payload = theirs + ours + hybrid.digest(kem_ct) + hybrid.digest(nonce + ct)
    return keys.framed(REPLY_DOMAIN_V2, payload)


def _cipher_v2(
    private: X25519PrivateKey,
    peer: bytes,
    kem_shared: bytes,
    requester_eph: bytes,
    sender_eph: bytes,
    kem_ct: bytes,
):
    classical = private.exchange(X25519PublicKey.from_public_bytes(peer))
    info = KDF_INFO_V2 + requester_eph + sender_eph + hybrid.digest(kem_ct)
    return _aead(hybrid.combine(classical, kem_shared), info)


def build_request(store: IdentityStore, target: str) -> tuple[dict, Ephemeral]:
    ephemeral = Ephemeral()
    raw = raw_x25519(ephemeral.x25519.public_key())
    kem = ephemeral.kem_public()
    issued_at = int(time.time())
    return {
        "device_key": store.device.public_hex,
        "ephemeral": raw.hex(),
        "issued_at": issued_at,
        # Older computers check only ``sig`` and answer with X25519 alone.
        "sig": store.device.sign(_request_message(raw, target, issued_at)),
        "kem": hybrid.encode(kem),
        "kem_sig": store.device.sign(_request_message_v2(raw, kem, target, issued_at)),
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
    me = store.device.public_hex
    kem: bytes | None = None
    if "kem" in request:
        try:
            kem = hybrid.decode(request["kem"], hybrid.KEM_PUBLIC_BYTES)
        except HybridError as exc:
            raise PeerAccessError("Malformed request") from exc
        message = _request_message_v2(theirs, kem, me, issued_at)
        sig = str(request.get("kem_sig", ""))
    else:
        message = _request_message(theirs, me, issued_at)
        sig = str(request.get("sig", ""))
    if not keys.verify(device_key, message, sig):
        raise PeerAccessError("Bad signature")

    token, scope = _token_for(tokens, member)
    ephemeral = X25519PrivateKey.generate()
    ours = raw_x25519(ephemeral.public_key())
    nonce = os.urandom(12)
    aad = bytes.fromhex(device_key) + bytes.fromhex(me)
    plain = json.dumps({"token": token, "scope": scope}).encode()
    reply: dict[str, Any] = {
        "device_key": me,
        "ephemeral": ours.hex(),
        "nonce": nonce.hex(),
    }
    if kem is None:
        ct = exchange_cipher(ephemeral, theirs, theirs, ours, KDF_INFO).encrypt(
            nonce, plain, aad
        )
        reply["sig"] = store.device.sign(_reply_message(theirs, ours, nonce, ct))
    else:
        kem_shared, kem_ct = hybrid.encapsulate(kem)
        cipher = _cipher_v2(ephemeral, theirs, kem_shared, theirs, ours, kem_ct)
        ct = cipher.encrypt(nonce, plain, aad)
        reply["kem_ct"] = hybrid.encode(kem_ct)
        reply["sig"] = store.device.sign(
            _reply_message_v2(theirs, ours, kem_ct, nonce, ct)
        )
    reply["ciphertext"] = base64.b64encode(ct).decode()
    return reply


def open_reply(
    store: IdentityStore, ephemeral: Ephemeral, peer: str, reply: dict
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
    mine = raw_x25519(ephemeral.x25519.public_key())
    try:
        if "kem_ct" in reply:
            kem_ct = hybrid.decode(reply["kem_ct"], hybrid.KEM_CIPHERTEXT_BYTES)
            message = _reply_message_v2(mine, ours, kem_ct, nonce, ct)
            kem_shared = hybrid.decapsulate(ephemeral.kem, kem_ct)
            cipher = _cipher_v2(ephemeral.x25519, ours, kem_shared, mine, ours, kem_ct)
        else:
            # An older computer: the reply's signature covers that it used
            # X25519 alone, so this cannot be a stripped hybrid reply.
            message = _reply_message(mine, ours, nonce, ct)
            cipher = exchange_cipher(ephemeral.x25519, ours, mine, ours, KDF_INFO)
    except HybridError as exc:
        raise PeerAccessError("Malformed reply") from exc
    if not keys.verify(peer, message, str(reply.get("sig", ""))):
        raise PeerAccessError("Bad signature")
    aad = bytes.fromhex(store.device.public_hex) + bytes.fromhex(peer)
    try:
        plain = cipher.decrypt(nonce, ct, aad)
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


async def _request_access(
    client: httpx.AsyncClient, store: IdentityStore, base: str, peer: str
) -> str | None:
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
        return open_reply(store, ephemeral, peer, response.json())
    except (PeerAccessError, ValueError) as exc:
        logger.warning("Ignored access from {}: {}", keys.fingerprint(peer), exc)
        return None


async def fetch_access(
    client: httpx.AsyncClient,
    store: IdentityStore,
    peers: PeerGrantStore,
    tokens: DeviceTokenStore,
    base: str,
    peer: str,
) -> str | None:
    """Ask the computer at ``base`` (device ``peer``) for access; the peer id."""
    token = await _request_access(client, store, base, peer)
    if token is None:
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


def _contact_message(device_key: str, contact: dict[str, Any]) -> bytes:
    return keys.framed(
        CONTACT_DOMAIN,
        bytes.fromhex(device_key) + json.dumps(contact, sort_keys=True).encode(),
    )


class ContactsBox:
    """The identity's relay contacts, one signed entry per computer."""

    def __init__(
        self, base: str, key: str | None, sync_key: str, client: httpx.AsyncClient
    ) -> None:
        secret = bytes.fromhex(sync_key)
        self.id = _hkdf(None, secret, CONTACTS_ID_INFO).hex()
        self._seal_key = _hkdf(None, secret, CONTACTS_SEAL_INFO)
        self._url = f"{base}/{self.id}"
        self._headers = {"authorization": f"Bearer {key}"} if key else {}
        self._client = client

    async def read(self) -> dict[str, dict]:
        response = await self._client.get(self._url, headers=self._headers)
        if response.status_code == 404:
            return {}
        response.raise_for_status()
        if len(response.content) > MAX_CONTACTS:
            raise PeerAccessError("The contacts box is too large")
        try:
            raw = _open(self._seal_key, self.id.encode(), response.content)
        except PairingError as exc:
            raise PeerAccessError("The contacts box did not open") from exc
        entries = json.loads(raw)
        return entries if isinstance(entries, dict) else {}

    async def write(self, entries: dict[str, dict]) -> None:
        sealed = _seal(self._seal_key, self.id.encode(), json.dumps(entries).encode())
        response = await self._client.put(
            self._url, content=sealed, headers=self._headers
        )
        response.raise_for_status()


def _listed_contacts(store: IdentityStore, entries: dict) -> dict[str, RelayContact]:
    """The contacts in ``entries`` signed by a computer the roster lists."""
    found: dict[str, RelayContact] = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict) or _computer(store, key) is None:
            continue
        contact = entry.get("contact")
        if not isinstance(contact, dict) or not keys.verify(
            key, _contact_message(key, contact), str(entry.get("sig", ""))
        ):
            continue
        try:
            found[key] = RelayContact.parse(contact)
        except (KeyError, ValueError):
            continue
    return found


async def sync_contacts(
    client: httpx.AsyncClient,
    store: IdentityStore,
    peers: PeerGrantStore,
    relay: tuple[str, str | None] | None,
    contact: dict[str, Any] | None,
) -> None:
    """Publish this computer's relay contact and reach the others through theirs."""
    signed = store.roster()
    if signed is None or signed.body.sync_key is None or relay is None:
        return
    base, key = relay
    box = ContactsBox(base, key, signed.body.sync_key, client)
    try:
        entries = await box.read()
    except (httpx.HTTPError, PeerAccessError, ValueError) as exc:
        logger.debug("Could not read the contacts box: {}", exc)
        return
    me = store.device.public_hex
    if contact is not None:
        # Entries of computers no longer listed are dropped on the way.
        kept = {k: v for k, v in entries.items() if _computer(store, k) is not None}
        kept[me] = {
            "contact": contact,
            "sig": store.device.sign(_contact_message(me, contact)),
        }
        if kept != entries:
            try:
                await box.write(kept)
            except httpx.HTTPError as exc:
                logger.debug("Could not write the contacts box: {}", exc)
    for peer, found in _listed_contacts(store, entries).items():
        await _reach_through_relay(store, peers, peer, found)


async def _reach_through_relay(
    store: IdentityStore, peers: PeerGrantStore, peer: str, contact: RelayContact
) -> None:
    marked = holder(peer)
    record = next(
        (p for p in peers.list_peers() if p.get("node_identity") == marked), None
    )
    described = contact.describe()
    if record is not None:
        await asyncio.to_thread(peers.set_relay, record["peer_id"], described)
        return
    member = _computer(store, peer)
    if member is None:
        return
    async with peer_client({"relay": described}, timeout=15) as client:
        token = await _request_access(client, store, "http://peer.invalid", peer)
    if token is None:
        return
    peer_id = await asyncio.to_thread(
        peers.add, member.name, "", token, "trigger", marked
    )
    await asyncio.to_thread(peers.set_relay, peer_id, described)
    logger.info("Reached {} through the relay", keys.fingerprint(peer))
