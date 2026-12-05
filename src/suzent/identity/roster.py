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
from pydantic import BaseModel, ConfigDict, Field, model_validator

from suzent.identity import keys
from suzent.identity.chain import ChainLink, verify_chain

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


class RosterBody(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_key: str
    version: int = Field(ge=1)
    issued_at: float
    profile: Profile
    devices: list[RosterDevice]
    revoked: list[str] = Field(default_factory=list)
    # The identity's own secret for its roster box on the relay. Only rosters
    # carry it, and only the user's devices receive rosters.
    sync_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    def device(self, pubkey_hex: str) -> RosterDevice | None:
        canonical = keys.decode_public_key_hex(pubkey_hex)
        return next((d for d in self.devices if d.device_key == canonical), None)

    def signing_message(self) -> bytes:
        return suzent_identity.signing_message(self.model_dump(mode="json"))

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


def may_sign(authority: RosterBody, signer: str) -> bool:
    if signer == authority.user_key:
        return True
    device = authority.device(signer)
    return device is not None and device.can_link


def verify_roster(signed: SignedRoster, current: RosterBody | None) -> RosterBody:
    """The roster's body if it may replace ``current``; raises otherwise.

    For a first roster (``current`` is None) the signer's authority comes
    from the roster itself, which is sound because every member's chain
    must lead back to the user key.
    """
    try:
        suzent_identity.verify_roster(
            signed.model_dump(mode="json"),
            current.model_dump(mode="json") if current is not None else None,
        )
    except suzent_identity.RosterError as exc:
        raise RosterError(str(exc)) from None
    return signed.body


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
    return RosterBody(
        user_key=ours.user_key,
        version=max(ours.version, theirs.version) + 1,
        issued_at=time.time(),
        profile=newer.profile,
        devices=kept,
        revoked=revoked,
        sync_key=newer.sync_key or older.sync_key,
    )
