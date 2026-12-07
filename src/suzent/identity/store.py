"""This device's copy of the user's identity: the roster it trusts.

The roster is public and lives in ``config/identity.json``. The user seed is
never stored: the recovery phrase is shown once when the identity is created,
and the user's written copy is the only one.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import suzent_identity
from suzent_identity.pq import PQ_PUBLIC_KEY_BYTES as PQ_KEY_BYTES
from suzent_identity.pq import b64url_decode

from suzent.config import USER_CONFIG_DIR
from suzent.identity import keys
from suzent.identity.chain import ChainLink, extend_chain, verify_chain
from suzent.identity.device import (
    DeviceIdentity,
    default_device_name,
    get_device_identity,
)
from suzent.identity.roster import (
    Avatar,
    Preset,
    Profile,
    RosterBody,
    RosterDevice,
    RosterError,
    SignedRoster,
    may_sign,
    merge_bodies,
    new_sync_key,
    same_content,
    verify_roster,
)
from suzent.identity.user import UserKey
from suzent.logger import get_logger

logger = get_logger(__name__)

STATE_FILE = USER_CONFIG_DIR / "identity.json"

# What ``receive`` did with a roster from another device.
type Received = Literal["adopted", "merged", "same", "kept"]

# Roster features this version reads, announced to the user's other devices.
# A roster that uses one is signed only once every device has announced it.
ROSTER_FEATURES = ("app",)

# A device's announcement of its ML-DSA key: the device key and its ML-DSA
# key both sign framed(domain, device key || ML-DSA key). A device that will
# upgrade the identity to a version 2 roster needs every device's key.
PQ_KEY_DOMAIN = b"suzent-device-pq-key-v1"


def pq_key_message(device_key: str, pq_key: str) -> bytes:
    payload = bytes.fromhex(keys.decode_public_key_hex(device_key))
    return keys.framed(PQ_KEY_DOMAIN, payload + b64url_decode(pq_key, PQ_KEY_BYTES))


def check_pq_announcement(device_key: str, announcement: dict) -> str:
    """The ML-DSA key a device announced, if both of its signatures hold."""
    try:
        pq_key = str(announcement["pq_key"])
        message = pq_key_message(device_key, pq_key)
    except (KeyError, TypeError, ValueError):
        raise RosterError("Malformed post-quantum key announcement") from None
    if not suzent_identity.verify_hybrid(
        keys.decode_public_key_hex(device_key),
        pq_key,
        message,
        str(announcement.get("sig", "")),
        str(announcement.get("pq_sig", "")),
    ):
        raise RosterError("The post-quantum key announcement is not signed")
    return pq_key


class IdentityStore:
    def __init__(
        self,
        device: DeviceIdentity,
        path: Path = STATE_FILE,
    ) -> None:
        self.device = device
        self._path = path
        self._lock = threading.Lock()
        self._listeners: list[Callable[[], None]] = []

    @property
    def _removed_path(self) -> Path:
        return self._path.with_name(self._path.stem + ".removed.json")

    @property
    def _copy_path(self) -> Path:
        """The version 1 copy of a version 2 roster, for older devices."""
        return self._path.with_name(self._path.stem + ".v1.json")

    @property
    def _pq_keys_path(self) -> Path:
        return self._path.with_name(self._path.stem + ".pq-keys.json")

    @property
    def _features_path(self) -> Path:
        return self._path.with_name(self._path.stem + ".features.json")

    def on_change(self, listener: Callable[[], None]) -> None:
        """Call ``listener`` after this device's roster changes."""
        self._listeners.append(listener)

    def _changed(self) -> None:
        for listener in self._listeners:
            try:
                listener()
            except Exception as exc:
                logger.warning("Roster change listener failed: {}", exc)

    def removed(self) -> SignedRoster | None:
        """The roster that removed this device, until the user dismisses it."""
        if not self._removed_path.exists():
            return None
        return SignedRoster.model_validate_json(self._removed_path.read_text("utf-8"))

    def dismiss_removed(self) -> None:
        self._removed_path.unlink(missing_ok=True)

    def leave(self) -> None:
        """Take this device out of the identity, here only.

        The other devices still list it until they remove it; joining again
        later replaces that entry. The recovery phrase is what brings the
        identity back if no other device keeps it.
        """
        with self._lock:
            if self._path.exists():
                self._path.unlink()
                logger.info("This device left the identity")
            self.dismiss_removed()
        self._changed()

    def renew_device_key(self, renew: Callable[[], DeviceIdentity]) -> None:
        """Take a new device key before joining, while outside any identity."""
        with self._lock:
            if self._path.exists():
                raise RosterError("This device already belongs to an identity")
            self.device = renew()

    def roster(self) -> SignedRoster | None:
        if not self._path.exists():
            return None
        signed = SignedRoster.model_validate_json(self._path.read_text("utf-8"))
        verify_roster(signed, None)
        return signed

    def compat_roster(self) -> SignedRoster | None:
        """The roster as devices that read only version 1 get it.

        For a version 2 roster that is its version 1 copy of the same version
        (spec §11.7), or None when this device has no current copy.
        """
        signed = self.roster()
        if signed is None or not signed.body.is_v2:
            return signed
        if not self._copy_path.exists():
            return None
        copy = SignedRoster.model_validate_json(self._copy_path.read_text("utf-8"))
        if copy.body.version != signed.body.version or copy.body.is_v2:
            return None
        try:
            verify_roster(copy, None)
        except RosterError:
            return None
        return copy

    def pq_announcement(self) -> dict[str, str]:
        """This device's ML-DSA key, signed by both of its keys."""
        message = pq_key_message(self.device.public_hex, self.device.pq_public)
        return {
            "pq_key": self.device.pq_public,
            "sig": self.device.sign(message),
            "pq_sig": self.device.pq_sign(message),
        }

    def learn_pq_key(self, device_key: str, announcement: dict) -> str:
        """Keep another device's announced ML-DSA key; returns the key."""
        device_key = keys.decode_public_key_hex(device_key)
        pq_key = check_pq_announcement(device_key, announcement)
        with self._lock:
            known = self._read_pq_keys()
            if known.get(device_key, {}).get("pq_key") != pq_key:
                known[device_key] = {
                    "pq_key": pq_key,
                    "sig": str(announcement["sig"]),
                    "pq_sig": str(announcement["pq_sig"]),
                }
                self._write_json(self._pq_keys_path, known)
        return pq_key

    def pq_keys(self) -> dict[str, str]:
        """The ML-DSA key of each device this one has heard from, and its own."""
        known = {
            device: entry["pq_key"]
            for device, entry in self._read_pq_keys().items()
            if isinstance(entry, dict) and isinstance(entry.get("pq_key"), str)
        }
        known[self.device.public_hex] = self.device.pq_public
        return known

    def pq_announcements(self) -> dict[str, dict]:
        """Every announcement this device holds, its own included, to pass on."""
        known = self._read_pq_keys()
        known[self.device.public_hex] = self.pq_announcement()
        return known

    def sign_in_pq_members(self) -> int:
        """Link classical-only members again with the ML-DSA keys they announced.

        Only in a version 2 roster and on a device that may link; returns how
        many were signed in with both keys.
        """
        signed = self.roster()
        if signed is None or not signed.body.is_v2:
            return 0
        me = signed.body.device(self.device.public_hex)
        if me is None or not me.can_link:
            return 0
        known = self.pq_keys()
        done = 0
        for member in signed.body.devices:
            if member.pq_key is not None or member.device_key not in known:
                continue
            try:
                self.link(
                    member.device_key,
                    member.name,
                    member.preset,
                    can_link=member.can_link,
                    platform=member.platform,
                )
            except RosterError as exc:
                logger.warning(
                    "Could not sign {} in with its ML-DSA key: {}",
                    keys.fingerprint(member.device_key),
                    exc,
                )
                continue
            done += 1
        if done:
            logger.info("Signed {} device(s) in with their ML-DSA keys", done)
        return done

    def learn_features(self, device_key: str, features: list) -> None:
        """Keep the roster features another of the user's devices reads."""
        device_key = keys.decode_public_key_hex(device_key)
        reads = sorted(
            {f for f in features if isinstance(f, str)} & set(ROSTER_FEATURES)
        )
        with self._lock:
            known = self._read_json(self._features_path)
            if known.get(device_key) != reads:
                known[device_key] = reads
                self._write_json(self._features_path, known)

    def missing_feature(self, body: RosterBody, feature: str) -> list[str]:
        """Names of devices not known to read ``feature``, which must wait."""
        known = self._read_json(self._features_path)
        return [
            d.name
            for d in body.devices
            if d.app is None
            and d.device_key != self.device.public_hex
            and feature not in known.get(d.device_key, [])
        ]

    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text("utf-8"))
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _read_pq_keys(self) -> dict[str, dict]:
        if not self._pq_keys_path.exists():
            return {}
        try:
            data = json.loads(self._pq_keys_path.read_text("utf-8"))
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def create(
        self,
        name: str,
        device_name: str | None = None,
        phrase: str | None = None,
        post_quantum: bool = False,
    ) -> UserKey:
        """Start an identity with this device as its first member.

        With ``phrase`` it is the identity those words already hold, for
        example one created in enoxian; the device list starts fresh. The
        returned key holds the phrase for the caller to show once; nothing
        here keeps it.
        """
        with self._lock:
            if self._path.exists():
                raise RosterError("This device already belongs to an identity")
            user = UserKey.from_phrase(phrase) if phrase else UserKey.generate()
            pq_key = self.device.pq_public if post_quantum else None
            body = self._first_body(
                user.public_hex,
                user.attest(self.device.public_hex, pq_key),
                name,
                device_name,
            )
            if post_quantum:
                body = body.model_copy(update={"user_pq_key": user.pq_public})
            signed, copy = _user_signed(user, body)
            verify_roster(signed, None)
            self._save(signed, copy)
            logger.info(
                "{} identity {}", "Restored" if phrase else "Created", user.fingerprint
            )
            return user

    def restore_from_link(
        self,
        user_key: str,
        link: ChainLink,
        name: str,
        device_name: str | None = None,
    ) -> SignedRoster:
        """Restore an identity whose user key vouched for this device elsewhere.

        A security key holding the user key signs ``link``; the roster
        itself is signed here by this device, which the link makes a member.
        """
        with self._lock:
            if self._path.exists():
                raise RosterError("This device already belongs to an identity")
            body = self._first_body(user_key, link, name, device_name)
            signed, copy = self._signed(body)
            verify_roster(signed, None)
            self._save(signed, copy)
            logger.info(
                "Restored identity {} with a security key", keys.fingerprint(user_key)
            )
            return signed

    def _first_body(
        self, user_key: str, link: ChainLink, name: str, device_name: str | None
    ) -> RosterBody:
        member = RosterDevice(
            device_key=self.device.public_hex,
            name=device_name or default_device_name(),
            chain=[link],
            added_at=time.time(),
        )
        return RosterBody(
            user_key=keys.decode_public_key_hex(user_key),
            version=1,
            issued_at=time.time(),
            profile=Profile(name=name),
            devices=[member],
            sync_key=new_sync_key(),
        )

    def accept(
        self, signed: SignedRoster, copy: SignedRoster | None = None
    ) -> RosterBody:
        """Adopt a newer roster from another of the user's devices.

        ``copy`` is the version 1 copy that came with a version 2 roster.
        """
        with self._lock:
            current = self.roster()
            body = verify_roster(signed, current.body if current else None)
            self._save(signed, _matching_copy(signed, copy))
            self.dismiss_removed()
        self._changed()
        return body

    def receive(
        self, signed: SignedRoster, copy: SignedRoster | None = None
    ) -> Received:
        """Take in a roster another of the user's devices sent while syncing.

        A newer roster is adopted. One that forked from ours (both sides
        changed) is merged and signed here, when this device may link;
        otherwise ours is kept until a linking device merges them. Raises
        ``RosterError`` for a roster that is not validly signed for this user.
        """
        with self._lock:
            current = self.roster()
            if current is None:
                raise RosterError("This device has no identity")
            ours = current.body
            theirs = verify_roster(signed, None)
            if theirs.user_key != ours.user_key:
                raise RosterError("The roster belongs to a different user")
            signer = keys.decode_public_key_hex(signed.signer_pubkey_hex)
            if same_content(theirs, ours):
                # A copy that comes later still counts: a version 2 roster
                # taken without one (from the old swap route) gains it here.
                if (
                    ours.is_v2
                    and self.compat_roster() is None
                    and (found := _matching_copy(current, copy)) is not None
                ):
                    self._write_json(self._copy_path, found.model_dump(mode="json"))
                return "same"
            # Only a signer this device already trusts to change the roster
            # counts: a restricted member could otherwise raise its own
            # preset and have it merged and re-signed here. A removed device
            # is answered with our roster, so it still learns of its removal.
            if not may_sign(ours, signer):
                return "kept"
            if ours.is_v2 and not theirs.is_v2:
                # A version 1 copy, or a device that has not upgraded: once
                # the identity is version 2, only version 2 counts.
                return "kept"
            copy = _matching_copy(signed, copy)
            me = self.device.public_hex
            if me in {keys.decode_public_key_hex(k) for k in theirs.revoked}:
                # A removal holds whatever else either side changed.
                self._adopt(signed, copy)
                result: Received = "adopted"
            elif theirs.is_v2 and not ours.is_v2:
                # The identity moved to version 2; changes made here meanwhile
                # in version 1 cannot be merged into it.
                if theirs.version < ours.version:
                    logger.warning(
                        "Took the version 2 roster over newer version 1 changes"
                    )
                self._adopt(signed, copy)
                result = "adopted"
            else:
                result = self._take(signed, copy, ours, theirs)
            if result in ("same", "kept"):
                return result
        self._changed()
        return result

    def _take(
        self,
        signed: SignedRoster,
        copy: SignedRoster | None,
        ours: RosterBody,
        theirs: RosterBody,
    ) -> Received:
        merged = merge_bodies(ours, theirs)
        if same_content(merged, theirs):
            # Theirs already holds everything ours does: take it as it is.
            try:
                verify_roster(signed, ours)
            except RosterError:
                pass
            else:
                self._adopt(*self._vouch(signed, copy, theirs))
                return "adopted"
        me = ours.device(self.device.public_hex)
        if same_content(merged, ours) or me is None or not me.can_link:
            return "kept"
        body = RosterBody.model_validate(merged.model_dump())
        resigned, resigned_copy = self._signed(body)
        verify_roster(resigned, ours)
        self._adopt(resigned, resigned_copy)
        return "merged"

    def _vouch(
        self, signed: SignedRoster, copy: SignedRoster | None, body: RosterBody
    ) -> tuple[SignedRoster, SignedRoster | None]:
        """The same roster signed by this device, when it may link.

        A device that has not yet heard of the roster's signer would refuse
        it; re-signed by a device it already trusts, the roster still spreads.
        """
        me = body.device(self.device.public_hex)
        if me is None or not me.can_link or signed.signer_pubkey_hex == me.device_key:
            return signed, copy
        if body.is_v2 and me.pq_key != self.device.pq_public:
            return signed, copy
        return self._signed(body)

    def _signed(self, body: RosterBody) -> tuple[SignedRoster, SignedRoster | None]:
        """``body`` signed by this device, and for version 2 its version 1 copy."""
        message = body.signing_message()
        if not body.is_v2:
            signed = SignedRoster(
                body=body,
                signer_pubkey_hex=self.device.public_hex,
                sig=self.device.sign(message),
            )
            return signed, None
        me = body.device(self.device.public_hex)
        if me is None or me.pq_key != self.device.pq_public:
            raise RosterError("This device has no post-quantum key in the roster")
        signed = SignedRoster(
            body=body,
            signer_pubkey_hex=self.device.public_hex,
            sig=self.device.sign(message),
            pq_sig=self.device.pq_sign(message),
        )
        classical = body.classical()
        copy = SignedRoster(
            body=classical,
            signer_pubkey_hex=self.device.public_hex,
            sig=self.device.sign(classical.signing_message()),
        )
        return signed, copy

    def _adopt(self, signed: SignedRoster, copy: SignedRoster | None = None) -> None:
        if signed.body.device(self.device.public_hex) is None:
            # This device was removed: keep the roster that says so for the
            # UI, and stop speaking for the identity.
            self._removed_path.write_text(signed.model_dump_json(), encoding="utf-8")
            self._path.unlink(missing_ok=True)
            logger.warning("This device was removed from the identity")
            return
        self._save(signed, copy)

    def set_profile(
        self, name: str | None = None, avatar: Avatar | None = None
    ) -> SignedRoster:
        def change(body: RosterBody) -> RosterBody:
            profile = Profile(
                name=body.profile.name if name is None else name,
                avatar=avatar or body.profile.avatar,
            )
            return body.next(profile=profile)

        return self._update(change)

    def link(
        self,
        device_key: str,
        name: str,
        preset: Preset = "full",
        can_link: bool = True,
        platform: Literal["ios", "android"] | None = None,
        pq_announcement: dict | None = None,
    ) -> SignedRoster:
        """Vouch for another device and add it to the roster.

        A device still listed (one that left the identity on its own) is
        linked afresh, replacing its old entry. ``pq_announcement`` carries
        the device's ML-DSA key, or the one it announced before is used; in a
        version 2 roster a device without one joins as a classical-only
        member, which may not link others.
        """
        subject = keys.decode_public_key_hex(device_key)
        if pq_announcement:
            pq_key = self.learn_pq_key(subject, pq_announcement)
        else:
            pq_key = (
                self.pq_keys().get(subject)
                if subject != self.device.public_hex
                else None
            )

        def change(body: RosterBody) -> RosterBody:
            nonlocal can_link
            me = body.device(self.device.public_hex)
            if subject == self.device.public_hex:
                raise RosterError("A device cannot link itself")
            if body.is_v2:
                can_link = can_link and pq_key is not None
                chain = extend_chain(
                    me.chain,
                    self.device.public_hex,
                    self.device.sign,
                    subject,
                    self.device.pq_sign,
                    pq_key,
                )
            else:
                chain = extend_chain(
                    me.chain, self.device.public_hex, self.device.sign, subject
                )
            member = RosterDevice(
                device_key=subject,
                name=name,
                preset=preset,
                can_link=can_link,
                chain=chain,
                added_at=time.time(),
                platform=platform,
            )
            others = [d for d in body.devices if d.device_key != subject]
            return body.next(devices=[*others, member])

        return self._update(change)

    def link_app(self, device_key: str, name: str, app: str) -> SignedRoster:
        """Vouch for an outside program's key and list it as an app device.

        It joins read-only and cannot link (spec §4.4). Older devices reject
        a roster that lists one, so this waits until every device has said
        it reads app devices.
        """
        subject = keys.decode_public_key_hex(device_key)

        def change(body: RosterBody) -> RosterBody:
            if subject == self.device.public_hex:
                raise RosterError("A device cannot link itself")
            if waiting := self.missing_feature(body, "app"):
                raise UpdateNeeded(waiting)
            me = body.device(self.device.public_hex)
            # A classical link: the program holds no ML-DSA key it has shown.
            chain = extend_chain(
                [link.classical() for link in me.chain] if not body.is_v2 else me.chain,
                self.device.public_hex,
                self.device.sign,
                subject,
            )
            member = RosterDevice(
                device_key=subject,
                name=name[:64],
                preset="read",
                can_link=False,
                chain=chain,
                added_at=time.time(),
                app=app,
            )
            others = [d for d in body.devices if d.device_key != subject]
            return body.next(devices=[*others, member])

        return self._update(change)

    def public_roster(self) -> SignedRoster | None:
        """The roster without ``sync_key``, signed by this device (spec §4.3).

        For others to check, so it must never carry the owner's relay
        secret. Only a device that may sign rosters can make one; the
        signature is deterministic, so asking again gives the same bytes.
        For a version 2 roster this is its version 1 copy, the form enoxian
        reads until it verifies hybrid rosters.
        """
        signed = self.roster()
        if signed is None:
            return None
        body = signed.body.model_copy(update={"sync_key": None})
        me = body.device(self.device.public_hex)
        if me is None or not me.can_link:
            return None
        public, copy = self._signed(body)
        public = copy or public
        verify_roster(public, None)
        return public

    def set_preset(self, device_key: str, preset: Preset) -> SignedRoster:
        def change(body: RosterBody) -> RosterBody:
            target = keys.decode_public_key_hex(device_key)
            if body.device(target) is None:
                raise RosterError("That device is not linked")
            devices = [
                d.model_copy(
                    update={
                        "preset": preset,
                        "can_link": d.can_link and preset == "full",
                    }
                )
                if d.device_key == target
                else d
                for d in body.devices
            ]
            return body.next(devices=devices)

        return self._update(change)

    def revoke(self, device_key: str) -> SignedRoster:
        """Remove a device for good, with every device only it vouched for."""

        def change(body: RosterBody) -> RosterBody:
            target = keys.decode_public_key_hex(device_key)
            if target == self.device.public_hex:
                raise RosterError("A device cannot revoke itself")
            revoked = sorted({*body.revoked, target})
            devices = [
                d
                for d in body.devices
                if verify_chain(body.user_key, d.device_key, d.chain, revoked)
            ]
            return body.next(devices=devices, revoked=revoked)

        return self._update(change)

    def _update(self, change: Callable[[RosterBody], RosterBody]) -> SignedRoster:
        with self._lock:
            current = self.roster()
            if current is None:
                raise RosterError("This device has no identity yet")
            me = current.body.device(self.device.public_hex)
            if me is None or not me.can_link:
                raise RosterError("This device may not change the roster")
            # model_copy skips validation; a bad preset must not get signed.
            changed = change(current.body)
            if changed.sync_key is None:
                changed = changed.model_copy(update={"sync_key": new_sync_key()})
            body = RosterBody.model_validate(changed.model_dump())
            signed, copy = self._signed(body)
            verify_roster(signed, current.body)
            self._save(signed, copy)
        self._changed()
        return signed

    def _save(self, signed: SignedRoster, copy: SignedRoster | None = None) -> None:
        if copy is not None:
            self._write_json(self._copy_path, copy.model_dump(mode="json"))
        elif not signed.body.is_v2:
            self._copy_path.unlink(missing_ok=True)
        self._write_json(self._path, signed.model_dump(mode="json"))

    def upgrade(self, phrase: str) -> SignedRoster:
        """Move the identity to a version 2 roster (spec §11.7).

        The recovery phrase gives both user keys; every device is relinked
        straight from them, with its announced ML-DSA key. A device that has
        not announced one stays as a classical-only member, which is allowed
        only for devices that do not link others.
        """
        user = UserKey.from_phrase(phrase)
        with self._lock:
            current = self.roster()
            if current is None:
                raise RosterError("This device has no identity yet")
            body = current.body
            if body.is_v2:
                raise RosterError("This identity is already post-quantum")
            if user.public_hex != body.user_key:
                raise RosterError("These words belong to a different identity")
            known = self.pq_keys()
            waiting = [
                d for d in body.devices if d.can_link and d.device_key not in known
            ]
            if waiting:
                raise UpgradeBlocked([d.name for d in waiting])
            devices = [
                d.model_copy(
                    update={
                        "chain": [user.attest(d.device_key, known.get(d.device_key))]
                    }
                )
                for d in body.devices
            ]
            upgraded = body.next(devices=devices, user_pq_key=user.pq_public)
            upgraded = RosterBody.model_validate(upgraded.model_dump())
            signed, copy = _user_signed(user, upgraded)
            verify_roster(signed, body)
            self._save(signed, copy)
            logger.info(
                "Upgraded identity {} to a post-quantum roster", user.fingerprint
            )
        self._changed()
        return signed

    def _write_json(self, path: Path, data: object) -> None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, path)


class UpdateNeeded(RosterError):
    """Devices that must update before the roster can use a new feature."""

    def __init__(self, names: list[str]) -> None:
        self.names = names
        super().__init__("Update Suzent on these devices first: " + ", ".join(names))


class UpgradeBlocked(RosterError):
    """Devices that link others have not announced an ML-DSA key yet."""

    def __init__(self, names: list[str]) -> None:
        super().__init__("Update these devices first: " + ", ".join(names))
        self.names = names


def _user_signed(
    user: UserKey, body: RosterBody
) -> tuple[SignedRoster, SignedRoster | None]:
    """``body`` signed by the user keys, and for version 2 its version 1 copy."""
    message = body.signing_message()
    if not body.is_v2:
        return SignedRoster(
            body=body, signer_pubkey_hex=user.public_hex, sig=user.sign(message)
        ), None
    signed = SignedRoster(
        body=body,
        signer_pubkey_hex=user.public_hex,
        sig=user.sign(message),
        pq_sig=user.pq_sign(message),
    )
    classical = body.classical()
    copy = SignedRoster(
        body=classical,
        signer_pubkey_hex=user.public_hex,
        sig=user.sign(classical.signing_message()),
    )
    return signed, copy


def _matching_copy(
    signed: SignedRoster, copy: SignedRoster | None
) -> SignedRoster | None:
    """``copy`` if it is the version 1 copy of ``signed`` (spec §11.7)."""
    if copy is None or not signed.body.is_v2 or copy.body.is_v2:
        return None
    if copy.body != signed.body.classical():
        return None
    try:
        verify_roster(copy, None)
    except RosterError:
        return None
    return copy


_store: IdentityStore | None = None
_store_lock = threading.Lock()


def get_identity_store() -> IdentityStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = IdentityStore(get_device_identity())
        return _store
