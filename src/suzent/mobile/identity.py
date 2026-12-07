"""Phones as devices of the user's identity.

A phone pairs with the QR code as before, and also brings its own Ed25519
device key with a signature over the pairing. Once the user approves it with
one of the presets, this computer signs the phone into the roster, and the
phone's credential here follows its roster entry from then on: a new preset
changes what it may do, and removing it from the roster on any computer ends
its access here.

A phone that paired before it had a key asks to join with its credential, and
the user approves that on the computer.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from suzent.identity import keys
from suzent.identity.roster import Preset, RosterError, SignedRoster
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger
from suzent.mobile.pairing import (
    ClientGrant,
    ClientPermissions,
    PairingError,
    PairingStore,
)

logger = get_logger(__name__)

PHONE_KEY_DOMAIN = b"suzent-phone-key-v1"
REQUEST_TTL = 600
MAX_REQUESTS = 16

type Purpose = Literal["claim", "join"]

PRESET_PERMISSIONS: dict[Preset, ClientPermissions] = {
    "full": ClientPermissions(
        all_chats=True,
        create_chats=True,
        manage_chats=True,
        send=True,
        stop=True,
        approve_tools=True,
    ),
    "chat": ClientPermissions(all_chats=True, create_chats=True, send=True, stop=True),
    "read": ClientPermissions(all_chats=True),
}


def preset_for(permissions: ClientPermissions) -> Preset | None:
    """The preset these permissions match, or None for a custom set."""
    plain = permissions.model_copy(update={"chat_ids": []})
    return next(
        (name for name, preset in PRESET_PERMISSIONS.items() if preset == plain),
        None,
    )


def key_proof_message(purpose: Purpose, subject: str, device_key: str) -> bytes:
    """What a phone signs to show it holds ``device_key`` for this pairing.

    ``subject`` is the pairing id for a new pairing, or the phone's device id
    when an already paired phone asks to join.
    """
    canonical = keys.decode_public_key_hex(device_key)
    return keys.framed(PHONE_KEY_DOMAIN, f"{purpose}:{subject}:{canonical}".encode())


def check_key_proof(purpose: Purpose, subject: str, device_key: str, proof: str) -> str:
    """The canonical key if ``proof`` is the phone's signature; raises otherwise."""
    try:
        canonical = keys.decode_public_key_hex(device_key)
    except keys.IdentityKeyError:
        raise PairingError("Invalid device key") from None
    if not keys.verify(
        canonical, key_proof_message(purpose, subject, canonical), proof
    ):
        raise PairingError("Invalid device key proof")
    return canonical


def identity_payload(identity: IdentityStore, device_key: str) -> dict:
    """What a phone in the roster keeps: the roster and its own chain.

    Phones read only version 1 rosters, so they get the version 1 copy.
    """
    signed = identity.compat_roster() or identity.roster()
    member = signed.body.device(device_key)
    return {
        "user_key": signed.body.user_key,
        "device_key": member.device_key,
        "chain": [link.classical().model_dump(mode="json") for link in member.chain],
        "roster": signed.model_dump(mode="json"),
    }


def link_phone(
    identity: IdentityStore, phones: PairingStore, grant: ClientGrant, device_key: str
) -> SignedRoster | None:
    """Sign a phone into the roster; None when it cannot join here.

    A phone joins only with a preset, since the roster has no per-chat
    sharing, and only from a computer that may add devices.
    """
    preset = preset_for(grant.permissions)
    signed = identity.roster()
    if preset is None or signed is None:
        return None
    me = signed.body.device(identity.device.public_hex)
    if me is None or not me.can_link:
        return None
    name = (grant.custom_name or grant.display_name).strip()[:64] or grant.platform
    try:
        signed = identity.link(
            device_key, name, preset, can_link=False, platform=grant.platform
        )
    except RosterError as exc:
        logger.warning("Could not add the phone to the identity: {}", exc)
        return None
    phones.bind_key(
        grant.device_id,
        signed.body.device(device_key).device_key,
        provisional=grant.provisional_until is not None,
    )
    logger.info("Added phone {} to the identity", keys.fingerprint(device_key))
    return signed


def sign_phone_pq_key(identity: IdentityStore, device_key: str) -> None:
    """Sign a phone into a version 2 roster with both keys once its ML-DSA key is known.

    A phone that joined without one is a classical-only member; a computer
    that may link adds it again, the same in every other way, with a hybrid
    link.
    """
    signed = identity.roster()
    if signed is None or not signed.body.is_v2:
        return
    member = signed.body.device(device_key)
    me = signed.body.device(identity.device.public_hex)
    if member is None or member.pq_key is not None or me is None or not me.can_link:
        return
    announcement = identity.pq_announcements().get(member.device_key)
    if announcement is None:
        return
    try:
        identity.link(
            member.device_key,
            member.name,
            member.preset,
            can_link=False,
            platform=member.platform,
            pq_announcement=announcement,
        )
    except RosterError as exc:
        logger.warning("Could not sign the phone in with its ML-DSA key: {}", exc)
        return
    logger.info("Signed phone {} in with its ML-DSA key", keys.fingerprint(device_key))


def retire_phone_keys(identity: IdentityStore | None, device_keys: list[str]) -> None:
    """Drop the roster entries of phone keys a re-paired phone left behind."""
    signed = identity.roster() if identity else None
    if identity is None or signed is None:
        return
    for device_key in device_keys:
        member = signed.body.device(device_key)
        if member is None or member.platform is None:
            continue
        try:
            signed = identity.revoke(device_key)
        except RosterError as exc:
            logger.warning("Could not drop a replaced phone key: {}", exc)
            return
        logger.info("Dropped replaced phone key {}", keys.fingerprint(device_key))


def follow_roster(identity: IdentityStore, phones: PairingStore) -> None:
    """Apply roster changes to the phones paired here."""
    signed = identity.roster()
    listed = (
        {
            d.device_key: PRESET_PERMISSIONS[d.preset]
            for d in signed.body.devices
            if d.platform is not None
        }
        if signed
        else {}
    )
    revoked = set(signed.body.revoked) if signed else set()
    for device_id in phones.follow_roster(listed, revoked):
        logger.info("Phone {} was removed from the identity", device_id)


@dataclass
class JoinRequest:
    device_id: str
    device_key: str
    name: str
    platform: str
    preset: Preset
    expires_at: float


class JoinRequests:
    """Phones that paired before they had a key, asking to join the identity."""

    def __init__(self) -> None:
        self._requests: dict[str, JoinRequest] = {}
        # Phones the user turned down, so they stop asking until a restart.
        self.declined: set[str] = set()

    def _prune(self) -> None:
        now = time.time()
        self._requests = {k: r for k, r in self._requests.items() if r.expires_at > now}

    def add(self, grant: ClientGrant, device_key: str) -> JoinRequest:
        if grant.device_id in self.declined:
            raise PairingError("The user turned this request down")
        preset = preset_for(grant.permissions)
        if preset is None:
            raise PairingError("A phone with access to some chats only cannot join")
        self._prune()
        if (
            grant.device_id not in self._requests
            and len(self._requests) >= MAX_REQUESTS
        ):
            raise PairingError("Too many requests")
        request = JoinRequest(
            device_id=grant.device_id,
            device_key=device_key,
            name=(grant.custom_name or grant.display_name)[:64],
            platform=grant.platform,
            preset=preset,
            expires_at=time.time() + REQUEST_TTL,
        )
        self._requests[grant.device_id] = request
        return request

    def get(self, device_id: str) -> JoinRequest | None:
        self._prune()
        return self._requests.get(device_id)

    def pop(self, device_id: str) -> JoinRequest | None:
        self._prune()
        return self._requests.pop(device_id, None)

    def listing(self) -> list[dict]:
        self._prune()
        return [
            {
                "device_id": r.device_id,
                "name": r.name,
                "platform": r.platform,
                "preset": r.preset,
                "fingerprint": keys.fingerprint(r.device_key),
                "expires_at": r.expires_at,
            }
            for r in self._requests.values()
        ]
