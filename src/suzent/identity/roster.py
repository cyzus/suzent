"""The signed device roster: which devices belong to a user, and what they may do.

Every device keeps the newest roster it has verified. A new version is
accepted only when it is signed by the user key or by a device that the
current roster lets link others, its version is higher, and every listed
device has a valid chain back to the user key. Revocations are permanent.

The roster also carries the user's profile (display name and avatar), so one
signature covers who the user is and which devices speak for them.
"""

from __future__ import annotations

import secrets
import time
from typing import Literal

import suzent_identity
from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

from suzent.identity import keys
from suzent.identity.chain import ChainLink, drop_absent, verify_chain

# What a device may do on the user's other devices. "full" is the default
# because these are the user's own devices; the others are for shared or
# less trusted machines.
type Preset = Literal["full", "chat", "read"]


class RosterError(ValueError):
    """A roster is not signed correctly or may not replace the current one."""


class Avatar(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["generated", "image"] = "generated"
    # Generated avatars are drawn from the user key. The version pins the
    # drawing rules, so adding new designs never changes an existing avatar.
    style: Literal["celestial"] = "celestial"
    version: int = Field(default=1, ge=1)
    # An uploaded image travels separately; the roster signs its hash.
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    media_type: Literal["image/png", "image/jpeg", "image/webp"] | None = None

    @model_validator(mode="after")
    def _image_fields(self) -> Avatar:
        has_image = self.sha256 is not None and self.media_type is not None
        if (self.kind == "image") != has_image:
            raise ValueError("Only an image avatar has a hash and a media type")
        return self


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=64)
    avatar: Avatar = Avatar()


class RosterDevice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    device_key: str
    name: str = Field(min_length=1, max_length=64)
    preset: Preset = "full"
    can_link: bool = True
    chain: list[ChainLink]
    added_at: float
    # Set for phones; computers leave it out.
    platform: Literal["ios", "android"] | None = None

    @property
    def pq_key(self) -> str | None:
        """The device's ML-DSA key, from the last link of its chain."""
        return self.chain[-1].subject_pq_key if self.chain else None


class RosterBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_key: str
    # Version 2 rosters (spec §11.7) carry the ML-DSA-65 user key, and their
    # chains are hybrid. Version 1 rosters leave it out.
    user_pq_key: str | None = None
    version: int = Field(ge=1)
    issued_at: float
    profile: Profile
    devices: list[RosterDevice]
    revoked: list[str] = Field(default_factory=list)
    # The identity's own secret for its roster box on the relay. Only rosters
    # carry it, and only the user's devices receive rosters.
    sync_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_serializer(mode="wrap")
    def _serialize(self, handler) -> dict:
        return drop_absent(handler(self), "user_pq_key")

    @property
    def is_v2(self) -> bool:
        return self.user_pq_key is not None

    @property
    def hybrid_id(self) -> str | None:
        if self.user_pq_key is None:
            return None
        return suzent_identity.hybrid_id(self.user_key, self.user_pq_key)

    def classical(self) -> RosterBody:
        """The version 1 body with the same content (spec §11.7 transition)."""
        return RosterBody.model_validate(
            suzent_identity.strip_v2(self.model_dump(mode="json"))
        )

    def device(self, pubkey_hex: str) -> RosterDevice | None:
        canonical = keys.decode_public_key_hex(pubkey_hex)
        return next((d for d in self.devices if d.device_key == canonical), None)

    def signing_message(self) -> bytes:
        data = self.model_dump(mode="json")
        if self.is_v2:
            return suzent_identity.signing_message_v2(data)
        return suzent_identity.signing_message(data)

    def next(self, **changes) -> RosterBody:
        """A copy one version on, for the caller to sign."""
        return self.model_copy(
            update={"version": self.version + 1, "issued_at": time.time(), **changes}
        )


class SignedRoster(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    body: RosterBody
    signer_pubkey_hex: str
    sig: str
    # The signer's ML-DSA signature, for a version 2 roster.
    pq_sig: str | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler) -> dict:
        return drop_absent(handler(self), "pq_sig")


def may_sign(authority: RosterBody, signer: str) -> bool:
    if signer == authority.user_key:
        return True
    device = authority.device(signer)
    return device is not None and device.can_link


def vouched_newcomer(ours: RosterBody, theirs: RosterBody, signer: str) -> bool:
    """Whether ``signer``, unknown to ``ours``, may still be heard from.

    A device added on another computer, or one linked by an older enoxian
    before rosters, signs rosters ``ours`` has never listed. Its chain shows
    the user vouched for it; it must pass through no device ``ours`` revoked
    or lists as unable to link, so a ``chat`` or ``read`` device cannot mint
    itself a key that may link. Only merging is allowed on its word: the
    result is signed here (spec §4.4).
    """
    if ours.device(signer) is not None or signer in ours.revoked:
        return False
    entry = theirs.device(signer)
    if entry is None or not entry.can_link:
        return False
    if not verify_chain(ours.user_key, signer, entry.chain, ours.revoked):
        return False
    for link in entry.chain[1:]:
        listed = ours.device(link.signer_pubkey_hex)
        if listed is not None and not listed.can_link:
            return False
    return True


def verify_roster(signed: SignedRoster, current: RosterBody | None) -> RosterBody:
    """The roster's body if it may replace ``current``; raises otherwise.

    For a first roster (``current`` is None) the signer's authority comes
    from the roster itself, which is sound because every member's chain
    must lead back to the user key.
    """
    try:
        suzent_identity.verify_any_roster(
            signed.model_dump(mode="json"),
            current.model_dump(mode="json") if current is not None else None,
        )
    except suzent_identity.RosterError as exc:
        raise RosterError(str(exc)) from None
    return signed.body


def verify_hybrid_member(
    user_key: str, user_pq_key: str, device: RosterDevice, revoked: list[str]
) -> bool:
    """Whether a version 2 roster may list ``device`` (spec §11.7)."""
    chain = [link.model_dump() for link in device.chain]
    if device.pq_key is not None:
        return suzent_identity.verify_hybrid_chain(
            user_key, user_pq_key, device.device_key, chain, revoked
        )
    parent = device.chain[-1].signer_pubkey_hex if device.chain else None
    return (
        not device.can_link
        and verify_chain(user_key, device.device_key, device.chain, revoked)
        and (
            len(chain) == 1
            or suzent_identity.verify_hybrid_chain(
                user_key, user_pq_key, parent, chain[:-1], revoked
            )
        )
    )


def new_sync_key() -> str:
    return secrets.token_hex(32)


def _content(body: RosterBody) -> tuple:
    devices = sorted(
        (d.model_dump_json() for d in body.devices),
    )
    return (
        body.profile.model_dump_json(),
        tuple(devices),
        tuple(sorted(body.revoked)),
        body.sync_key,
    )


def same_content(a: RosterBody, b: RosterBody) -> bool:
    """Whether two rosters say the same thing, whatever their versions."""
    return _content(a) == _content(b)


def merge_bodies(ours: RosterBody, theirs: RosterBody) -> RosterBody:
    """One roster that keeps both sides of a fork, for a linking device to sign.

    Devices are the union of both sides; a revocation on either side wins,
    along with every device only a revoked device vouched for. Where both
    list a device, and for the profile, the side issued later wins.
    """
    if ours.user_key != theirs.user_key:
        raise RosterError("The roster belongs to a different user")
    if ours.user_pq_key != theirs.user_pq_key:
        raise RosterError("Only rosters of the same version merge")
    newer, older = (
        (theirs, ours) if theirs.issued_at > ours.issued_at else (ours, theirs)
    )
    revoked = sorted(
        {keys.decode_public_key_hex(k) for k in [*ours.revoked, *theirs.revoked]}
    )
    devices = {d.device_key: d for d in older.devices}
    devices.update({d.device_key: d for d in newer.devices})
    kept = [
        d
        for d in sorted(devices.values(), key=lambda d: d.added_at)
        if d.device_key not in revoked
        and verify_chain(ours.user_key, d.device_key, d.chain, revoked)
    ]
    if ours.is_v2:
        kept = [
            d
            for d in kept
            if verify_hybrid_member(ours.user_key, ours.user_pq_key, d, revoked)
        ]
    return RosterBody(
        user_key=ours.user_key,
        user_pq_key=ours.user_pq_key,
        version=max(ours.version, theirs.version) + 1,
        issued_at=time.time(),
        profile=newer.profile,
        devices=kept,
        revoked=revoked,
        sync_key=newer.sync_key or older.sync_key,
    )
