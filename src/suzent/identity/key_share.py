"""Passing API keys between the user's own computers.

API keys never go into the memory vault or any Git history. Each computer
keeps a ledger of which version of every provider key it holds (see
``key_ledger``); computers compare ledgers and the most recent change wins,
deletions included. Only full devices in the roster send or receive keys.

Two ways to meet:

- Directly, on the LAN or Tailscale, right after a roster swap: the asking
  computer sends its ledger and fresh X25519 and ML-KEM-768 keys, signed
  with its device key; the other answers with the keys that are newer on its
  side, encrypted with a key from both exchanges and signed with its own.
- Through the user's relay, for computers that never share a network: a box
  per identity, next to the roster box, sealed with a key derived from the
  roster's ``sync_key``. Each computer posts its ledger and X25519 and
  ML-KEM-768 keys derived from its device key and signed with it, and
  leaves, for every computer that is behind, an offer encrypted to both.
  The relay sees neither keys nor names; phones in the roster can open the
  box but find only ledgers and offers they cannot decrypt.

Both ways fall back to X25519 alone with a computer on an older version
(see ``hybrid``).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
from collections.abc import Iterable
from typing import Any

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from suzent.core.secrets import SecretManager
from suzent.identity import hybrid, keys
from suzent.identity.hybrid import Ephemeral, HybridError
from suzent.identity.key_ledger import (
    Change,
    KeyLedger,
    Manifest,
    Records,
    parse_manifest,
    provider_label,
)
from suzent.identity.pairing import PairingError, _hkdf, _open, _seal
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

REQUEST_DOMAIN = b"suzent-key-share-request-v2"
REPLY_DOMAIN = b"suzent-key-share-reply-v2"
KDF_INFO = b"suzent-key-share-v2"
REQUEST_DOMAIN_V3 = b"suzent-key-share-request-v3"
REPLY_DOMAIN_V3 = b"suzent-key-share-reply-v3"
KDF_INFO_V3 = b"suzent-key-share-v3"
MAX_REQUEST = 64 * 1024
MAX_REPLY = 256 * 1024

BOX_ID_INFO = b"suzent-key-box-v1/id"
BOX_SEAL_INFO = b"suzent-key-box-v1/seal"
BOX_ENC_INFO = b"suzent-key-box-v1/enc"
BOX_KDF_INFO = b"suzent-key-box-v1/offer"
BOX_DEVICE_DOMAIN = b"suzent-key-box-device-v1"
BOX_OFFER_DOMAIN = b"suzent-key-box-offer-v1"
BOX_KEM_INFO = (b"suzent-key-box-v2/kem-1", b"suzent-key-box-v2/kem-2")
BOX_DEVICE_DOMAIN_V2 = b"suzent-key-box-device-v2"
BOX_OFFER_DOMAIN_V2 = b"suzent-key-box-offer-v2"
BOX_KDF_INFO_V2 = b"suzent-key-box-v2/offer"
# The relay box limit; older relays stop at 64 KiB.
MAX_BOX = 256 * 1024


class KeyShareError(ValueError):
    pass


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def raw_x25519(public: X25519PublicKey) -> bytes:
    return public.public_bytes(Encoding.Raw, PublicFormat.Raw)


def _aead(shared: bytes, info: bytes) -> ChaCha20Poly1305:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(
        shared
    )
    return ChaCha20Poly1305(key)


def exchange_cipher(
    private: X25519PrivateKey,
    peer: bytes,
    requester_eph: bytes,
    sender_eph: bytes,
    info: bytes,
) -> ChaCha20Poly1305:
    """The cipher for one exchange, bound to both sides' ephemeral keys."""
    shared = private.exchange(X25519PublicKey.from_public_bytes(peer))
    return _aead(shared, info + requester_eph + sender_eph)


def _full_member(store: IdentityStore, device_key: str) -> bool:
    signed = store.roster()
    if signed is None:
        return False
    member = signed.body.device(device_key)
    return member is not None and member.preset == "full"


def _records(plain: bytes) -> Records:
    values = json.loads(plain)
    if not isinstance(values, dict):
        raise KeyShareError("Malformed keys")
    return values


# --- Directly, after a roster swap -------------------------------------------


def _request_message(ephemeral: bytes, manifest: Manifest) -> bytes:
    return keys.framed(REQUEST_DOMAIN, ephemeral + _canonical(manifest))


def _request_message_v3(ephemeral: bytes, kem: bytes, manifest: Manifest) -> bytes:
    return keys.framed(REQUEST_DOMAIN_V3, ephemeral + kem + _canonical(manifest))


def _reply_message(theirs: bytes, ours: bytes, nonce: bytes, ct: bytes) -> bytes:
    digest = hashlib.sha256(nonce + ct).digest()
    return keys.framed(REPLY_DOMAIN, theirs + ours + digest)


def _reply_message_v3(
    theirs: bytes, ours: bytes, kem_ct: bytes, nonce: bytes, ct: bytes
) -> bytes:
    payload = theirs + ours + hybrid.digest(kem_ct) + hybrid.digest(nonce + ct)
    return keys.framed(REPLY_DOMAIN_V3, payload)


def build_request(
    store: IdentityStore, ledger: KeyLedger, secrets: SecretManager
) -> tuple[dict, Ephemeral]:
    ledger.refresh(secrets, store.device.public_hex)
    ephemeral = Ephemeral()
    raw = raw_x25519(ephemeral.x25519.public_key())
    kem = ephemeral.kem_public()
    manifest = ledger.manifest()
    request = {
        "device_key": store.device.public_hex,
        "ephemeral": raw.hex(),
        "manifest": manifest,
        # Older computers check only ``sig`` and answer with X25519 alone.
        "sig": store.device.sign(_request_message(raw, manifest)),
        "kem": hybrid.encode(kem),
        "kem_sig": store.device.sign(_request_message_v3(raw, kem, manifest)),
    }
    return request, ephemeral


def answer(
    store: IdentityStore,
    ledger: KeyLedger,
    secrets: SecretManager,
    request: dict[str, Any],
) -> dict:
    """Seal the keys that are newer here, if the asker is one of ours."""
    try:
        device_key = keys.decode_public_key_hex(str(request.get("device_key", "")))
        theirs = bytes.fromhex(str(request.get("ephemeral", "")))
        manifest = parse_manifest(request.get("manifest"))
    except ValueError as exc:
        raise KeyShareError("Malformed request") from exc
    if len(theirs) != 32:
        raise KeyShareError("Malformed request")
    me = store.device.public_hex
    if device_key == me or not _full_member(store, device_key):
        raise KeyShareError("Not one of this identity's computers")
    if not _full_member(store, me):
        raise KeyShareError("This computer does not share keys")
    raw_manifest = request.get("manifest") or {}
    kem: bytes | None = None
    if "kem" in request:
        try:
            kem = hybrid.decode(request["kem"], hybrid.KEM_PUBLIC_BYTES)
        except HybridError as exc:
            raise KeyShareError("Malformed request") from exc
        message = _request_message_v3(theirs, kem, raw_manifest)
        sig = str(request.get("kem_sig", ""))
    else:
        message = _request_message(theirs, raw_manifest)
        sig = str(request.get("sig", ""))
    if not keys.verify(device_key, message, sig):
        raise KeyShareError("Bad signature")

    ledger.refresh(secrets, me)
    ledger.note_manifest(device_key, manifest)
    records = ledger.newer_than(secrets, manifest)
    ledger.note_records(device_key, records)
    ephemeral = X25519PrivateKey.generate()
    ours = raw_x25519(ephemeral.public_key())
    nonce = os.urandom(12)
    aad = bytes.fromhex(device_key) + bytes.fromhex(me)
    shared = ephemeral.exchange(X25519PublicKey.from_public_bytes(theirs))
    if records:
        logger.info(
            "Sent {} API keys to {}", len(records), keys.fingerprint(device_key)
        )
    reply = {"device_key": me, "ephemeral": ours.hex(), "nonce": nonce.hex()}
    if kem is None:
        ct = _aead(shared, KDF_INFO + theirs + ours).encrypt(
            nonce, _canonical(records), aad
        )
        reply["sig"] = store.device.sign(_reply_message(theirs, ours, nonce, ct))
    else:
        kem_shared, kem_ct = hybrid.encapsulate(kem)
        info = KDF_INFO_V3 + theirs + ours + hybrid.digest(kem_ct)
        ct = _aead(hybrid.combine(shared, kem_shared), info).encrypt(
            nonce, _canonical(records), aad
        )
        reply["kem_ct"] = hybrid.encode(kem_ct)
        reply["sig"] = store.device.sign(
            _reply_message_v3(theirs, ours, kem_ct, nonce, ct)
        )
    reply["ciphertext"] = base64.b64encode(ct).decode()
    return reply


def open_reply(
    store: IdentityStore,
    ephemeral: Ephemeral,
    peer: str,
    reply: dict[str, Any],
) -> Records:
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
    mine = raw_x25519(ephemeral.x25519.public_key())
    aad = bytes.fromhex(store.device.public_hex) + bytes.fromhex(peer)
    shared = ephemeral.x25519.exchange(X25519PublicKey.from_public_bytes(ours))
    try:
        if "kem_ct" in reply:
            kem_ct = hybrid.decode(reply["kem_ct"], hybrid.KEM_CIPHERTEXT_BYTES)
            message = _reply_message_v3(mine, ours, kem_ct, nonce, ct)
            kem_shared = hybrid.decapsulate(ephemeral.kem, kem_ct)
            cipher = _aead(
                hybrid.combine(shared, kem_shared),
                KDF_INFO_V3 + mine + ours + hybrid.digest(kem_ct),
            )
        else:
            # An older computer: the reply's signature covers that it used
            # X25519 alone, so this cannot be a stripped hybrid reply.
            message = _reply_message(mine, ours, nonce, ct)
            cipher = _aead(shared, KDF_INFO + mine + ours)
    except HybridError as exc:
        raise KeyShareError("Malformed reply") from exc
    if not keys.verify(peer, message, str(reply.get("sig", ""))):
        raise KeyShareError("Bad signature")
    try:
        plain = cipher.decrypt(nonce, ct, aad)
    except InvalidTag as exc:
        raise KeyShareError("Could not decrypt") from exc
    return _records(plain)


async def exchange_keys(
    client: httpx.AsyncClient,
    store: IdentityStore,
    ledger: KeyLedger,
    secrets: SecretManager,
    base: str,
    peer: str,
) -> list[Change]:
    """Take the newer keys from the computer at ``base`` (device ``peer``)."""
    if not _full_member(store, store.device.public_hex):
        return []
    request, ephemeral = await asyncio.to_thread(build_request, store, ledger, secrets)
    try:
        response = await client.post(f"{base}/identity/keys", json=request)
    except httpx.HTTPError:
        return []
    if response.status_code != 200 or len(response.content) > MAX_REPLY:
        return []
    try:
        records = open_reply(store, ephemeral, peer, response.json())
    except (KeyShareError, ValueError) as exc:
        logger.warning("Ignored keys from {}: {}", keys.fingerprint(peer), exc)
        return []
    changes = await asyncio.to_thread(ledger.apply, secrets, records)
    await asyncio.to_thread(ledger.note_records, peer, records)
    _report(store, peer, changes)
    return changes


# --- Through the relay --------------------------------------------------------


def _enc_key(store: IdentityStore) -> X25519PrivateKey:
    return X25519PrivateKey.from_private_bytes(store.device.derive_secret(BOX_ENC_INFO))


def _kem_key(store: IdentityStore) -> MLKEM768PrivateKey:
    return hybrid.kem_from_secrets(
        *(store.device.derive_secret(info) for info in BOX_KEM_INFO)
    )


def _device_message(device_key: str, enc: bytes, manifest: Manifest) -> bytes:
    return keys.framed(
        BOX_DEVICE_DOMAIN, bytes.fromhex(device_key) + enc + _canonical(manifest)
    )


def _device_message_v2(
    device_key: str, enc: bytes, kem: bytes, manifest: Manifest
) -> bytes:
    payload = bytes.fromhex(device_key) + enc + kem + _canonical(manifest)
    return keys.framed(BOX_DEVICE_DOMAIN_V2, payload)


def _covers(records: Records) -> list[list[Any]]:
    return sorted(
        [name, r["v"], r["by"], r.get("value") is None] for name, r in records.items()
    )


def _offer_message(
    recipient: str, sender: str, eph: bytes, nonce: bytes, ct: bytes, covers: list
) -> bytes:
    payload = (
        bytes.fromhex(recipient)
        + bytes.fromhex(sender)
        + eph
        + nonce
        + hashlib.sha256(ct).digest()
        + _canonical(covers)
    )
    return keys.framed(BOX_OFFER_DOMAIN, payload)


def _offer_message_v2(
    recipient: str,
    sender: str,
    eph: bytes,
    kem_ct: bytes,
    nonce: bytes,
    ct: bytes,
    covers: list,
) -> bytes:
    payload = (
        bytes.fromhex(recipient)
        + bytes.fromhex(sender)
        + eph
        + hybrid.digest(kem_ct)
        + nonce
        + hashlib.sha256(ct).digest()
        + _canonical(covers)
    )
    return keys.framed(BOX_OFFER_DOMAIN_V2, payload)


def _offer_info(recipient: str, sender: str, eph: bytes, enc: bytes) -> bytes:
    return BOX_KDF_INFO + bytes.fromhex(recipient) + bytes.fromhex(sender) + eph + enc


def _offer_info_v2(
    recipient: str, sender: str, eph: bytes, enc: bytes, kem_ct: bytes
) -> bytes:
    return (
        BOX_KDF_INFO_V2
        + bytes.fromhex(recipient)
        + bytes.fromhex(sender)
        + eph
        + enc
        + hybrid.digest(kem_ct)
    )


def seal_offer(
    store: IdentityStore,
    recipient: str,
    recipient_enc: bytes,
    records: Records,
    recipient_kem: bytes | None = None,
) -> dict:
    """An offer for ``recipient``; hybrid when it published an ML-KEM key."""
    sender = store.device.public_hex
    ephemeral = X25519PrivateKey.generate()
    eph = raw_x25519(ephemeral.public_key())
    shared = ephemeral.exchange(X25519PublicKey.from_public_bytes(recipient_enc))
    nonce = os.urandom(12)
    aad = bytes.fromhex(recipient) + bytes.fromhex(sender)
    covers = _covers(records)
    offer: dict[str, Any] = {"eph": eph.hex(), "nonce": nonce.hex(), "covers": covers}
    if recipient_kem is None:
        info = _offer_info(recipient, sender, eph, recipient_enc)
        ct = _aead(shared, info).encrypt(nonce, _canonical(records), aad)
        message = _offer_message(recipient, sender, eph, nonce, ct, covers)
    else:
        kem_shared, kem_ct = hybrid.encapsulate(recipient_kem)
        info = _offer_info_v2(recipient, sender, eph, recipient_enc, kem_ct)
        ct = _aead(hybrid.combine(shared, kem_shared), info).encrypt(
            nonce, _canonical(records), aad
        )
        message = _offer_message_v2(recipient, sender, eph, kem_ct, nonce, ct, covers)
        offer["kem_ct"] = hybrid.encode(kem_ct)
    offer["ct"] = base64.b64encode(ct).decode()
    offer["sig"] = store.device.sign(message)
    return offer


def open_offer(store: IdentityStore, sender: str, offer: dict[str, Any]) -> Records:
    me = store.device.public_hex
    try:
        eph = bytes.fromhex(str(offer["eph"]))
        nonce = bytes.fromhex(str(offer["nonce"]))
        ct = base64.b64decode(str(offer["ct"]), validate=True)
        covers = offer["covers"]
    except (KeyError, TypeError, ValueError) as exc:
        raise KeyShareError("Malformed offer") from exc
    if len(eph) != 32 or len(nonce) != 12:
        raise KeyShareError("Malformed offer")
    enc = _enc_key(store)
    enc_public = raw_x25519(enc.public_key())
    shared = enc.exchange(X25519PublicKey.from_public_bytes(eph))
    if "kem_ct" in offer:
        try:
            kem_ct = hybrid.decode(offer["kem_ct"], hybrid.KEM_CIPHERTEXT_BYTES)
            kem_shared = hybrid.decapsulate(_kem_key(store), kem_ct)
        except HybridError as exc:
            raise KeyShareError("Malformed offer") from exc
        message = _offer_message_v2(me, sender, eph, kem_ct, nonce, ct, covers)
        key_material = hybrid.combine(shared, kem_shared)
        info = _offer_info_v2(me, sender, eph, enc_public, kem_ct)
    else:
        message = _offer_message(me, sender, eph, nonce, ct, covers)
        key_material = shared
        info = _offer_info(me, sender, eph, enc_public)
    if not keys.verify(sender, message, str(offer.get("sig", ""))):
        raise KeyShareError("Bad signature")
    try:
        plain = _aead(key_material, info).decrypt(
            nonce, ct, bytes.fromhex(me) + bytes.fromhex(sender)
        )
    except InvalidTag as exc:
        raise KeyShareError("Could not decrypt") from exc
    records = _records(plain)
    if _covers(records) != covers:
        raise KeyShareError("The offer does not match what it says it holds")
    return records


class KeyBox:
    """The identity's key box on the user's relay."""

    def __init__(
        self, base: str, key: str | None, sync_key: str, client: httpx.AsyncClient
    ) -> None:
        secret = bytes.fromhex(sync_key)
        self.id = _hkdf(None, secret, BOX_ID_INFO).hex()
        self._seal_key = _hkdf(None, secret, BOX_SEAL_INFO)
        self._url = f"{base}/{self.id}"
        self._headers = {"authorization": f"Bearer {key}"} if key else {}
        self._client = client

    async def read(self) -> dict[str, Any]:
        response = await self._client.get(self._url, headers=self._headers)
        if response.status_code == 404:
            return {}
        response.raise_for_status()
        if len(response.content) > MAX_BOX:
            raise KeyShareError("The key box is too large")
        try:
            raw = _open(self._seal_key, self.id.encode(), response.content)
        except PairingError as exc:
            raise KeyShareError("The key box did not open") from exc
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    async def write(self, box: dict[str, Any]) -> None:
        sealed = _seal(self._seal_key, self.id.encode(), _canonical(box))
        if len(sealed) > MAX_BOX:
            raise KeyShareError("The key box would be too large")
        response = await self._client.put(
            self._url, content=sealed, headers=self._headers
        )
        response.raise_for_status()


def _valid_devices(store: IdentityStore, box: dict[str, Any]) -> dict[str, dict]:
    """Box entries of full devices in our roster, with good signatures."""
    out: dict[str, dict] = {}
    devices = box.get("devices")
    if not isinstance(devices, dict):
        return out
    for device_key, entry in devices.items():
        try:
            canonical = keys.decode_public_key_hex(str(device_key))
            enc = bytes.fromhex(str(entry["enc"]))
            manifest = entry["manifest"]
            parse_manifest(manifest)
        except (KeyError, TypeError, ValueError):
            continue
        if canonical != device_key or len(enc) != 32:
            continue
        if not _full_member(store, device_key):
            continue
        if not keys.verify(
            device_key,
            _device_message(device_key, enc, manifest),
            str(entry.get("sig", "")),
        ):
            continue
        if "kem" in entry and _entry_kem(device_key, entry) is None:
            continue
        out[device_key] = entry
    return out


def _entry_kem(device_key: str, entry: dict[str, Any]) -> bytes | None:
    """The ML-KEM key a box entry publishes, if its signature holds."""
    if "kem" not in entry:
        return None
    try:
        kem = hybrid.decode(entry["kem"], hybrid.KEM_PUBLIC_BYTES)
        enc = bytes.fromhex(str(entry["enc"]))
    except (HybridError, ValueError):
        return None
    message = _device_message_v2(device_key, enc, kem, entry["manifest"])
    if not keys.verify(device_key, message, str(entry.get("kem_sig", ""))):
        return None
    return kem


def update_box(
    store: IdentityStore,
    ledger: KeyLedger,
    secrets: SecretManager,
    box: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, list[Change]]]:
    """Take this computer's offers out of ``box`` and leave its own.

    Returns the box to write back and what changed here, by sender.
    """
    me = store.device.public_hex
    ledger.refresh(secrets, me)
    devices = _valid_devices(store, box)
    raw_offers = box.get("offers") if isinstance(box.get("offers"), dict) else {}
    received: dict[str, list[Change]] = {}

    for sender, offer in (raw_offers.get(me) or {}).items():
        if sender not in devices or not isinstance(offer, dict):
            continue
        try:
            records = open_offer(store, sender, offer)
        except (KeyShareError, ValueError) as exc:
            logger.warning(
                "Ignored keys from {} on the relay: {}", keys.fingerprint(sender), exc
            )
            continue
        changes = ledger.apply(secrets, records)
        ledger.note_records(sender, records)
        if changes:
            received[sender] = changes

    enc = raw_x25519(_enc_key(store).public_key())
    kem = _kem_key(store).public_key().public_bytes_raw()
    manifest = ledger.manifest()
    devices[me] = {
        "enc": enc.hex(),
        "manifest": manifest,
        "sig": store.device.sign(_device_message(me, enc, manifest)),
        "kem": hybrid.encode(kem),
        "kem_sig": store.device.sign(_device_message_v2(me, enc, kem, manifest)),
    }

    offers: dict[str, dict[str, Any]] = {}
    for recipient, by_sender in raw_offers.items():
        if recipient == me or recipient not in devices:
            continue
        if not isinstance(by_sender, dict):
            continue
        kept = {
            sender: offer
            for sender, offer in by_sender.items()
            if sender in devices and sender != me
        }
        if kept:
            offers[recipient] = kept
    for recipient, entry in devices.items():
        if recipient == me:
            continue
        manifest = parse_manifest(entry["manifest"])
        ledger.note_manifest(recipient, manifest)
        records = ledger.newer_than(secrets, manifest)
        ledger.note_records(recipient, records)
        if not records:
            continue
        recipient_kem = _entry_kem(recipient, entry)
        existing = (raw_offers.get(recipient) or {}).get(me)
        if (
            isinstance(existing, dict)
            and existing.get("covers") == _covers(records)
            and ("kem_ct" in existing or recipient_kem is None)
        ):
            offers.setdefault(recipient, {})[me] = existing
            continue
        offers.setdefault(recipient, {})[me] = seal_offer(
            store, recipient, bytes.fromhex(entry["enc"]), records, recipient_kem
        )
    return {"v": 1, "devices": devices, "offers": offers}, received


async def exchange_through_relay(
    client: httpx.AsyncClient,
    store: IdentityStore,
    ledger: KeyLedger,
    secrets: SecretManager,
    endpoint: tuple[str, str | None],
) -> list[Change]:
    signed = store.roster()
    if signed is None or signed.body.sync_key is None:
        return []
    if not _full_member(store, store.device.public_hex):
        return []
    box = KeyBox(*endpoint, signed.body.sync_key, client)
    try:
        found = await box.read()
    except (httpx.HTTPError, KeyShareError, ValueError) as exc:
        logger.debug("Could not read the key box on the relay: {}", exc)
        return []
    updated, received = await asyncio.to_thread(
        update_box, store, ledger, secrets, found
    )
    if _canonical(updated) != _canonical(found):
        try:
            await box.write(updated)
        except (httpx.HTTPError, KeyShareError) as exc:
            logger.debug("Could not write the key box on the relay: {}", exc)
    all_changes: list[Change] = []
    for sender, changes in received.items():
        _report(store, sender, changes)
        all_changes.extend(changes)
    return all_changes


# --- Telling the user ---------------------------------------------------------


def _device_name(store: IdentityStore, device_key: str) -> str:
    signed = store.roster()
    member = signed.body.device(device_key) if signed else None
    return member.name if member else keys.fingerprint(device_key)


def describe(changes: Iterable[Change], device: str) -> str:
    groups: dict[str, list[str]] = {}
    for change in changes:
        groups.setdefault(change.action, []).append(provider_label(change.name))
    parts = [
        f"{action}: {', '.join(sorted(names))}"
        for action, names in sorted(groups.items())
    ]
    return f"API keys from {device}. " + "; ".join(parts) + "."


def _report(store: IdentityStore, sender: str, changes: list[Change]) -> None:
    if not changes:
        return
    device = _device_name(store, sender)
    logger.info(
        "API keys from {}: {}",
        keys.fingerprint(sender),
        ", ".join(f"{c.name} {c.action}" for c in changes),
    )
    if not any(c.action != "added" for c in changes):
        # Filling in a missing key needs no attention.
        return
    try:
        from suzent.core.mailbox import InboundEnvelope, notify_user

        summary = describe(changes, device)
        notify_user(
            InboundEnvelope(
                source_kind="identity",
                source_name=device,
                event_type="API keys",
                signature="identity:api_keys",
                summary=summary,
                payload=summary,
            ),
            reason="Another of your computers changed or removed an API key.",
        )
    except Exception as exc:
        logger.warning("Could not tell the user about API key changes: {}", exc)
