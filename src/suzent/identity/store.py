"""This device's copy of the user's identity: the roster it trusts.

The roster is public and lives in ``config/identity.json``. The user seed is
never stored: the recovery phrase is shown once when the identity is created,
and the user's written copy is the only one.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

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

    def create(
        self,
        name: str,
        device_name: str | None = None,
        phrase: str | None = None,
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
            body = self._first_body(
                user.public_hex, user.attest(self.device.public_hex), name, device_name
            )
            signed = SignedRoster(
                body=body,
                signer_pubkey_hex=user.public_hex,
                sig=user.sign(body.signing_message()),
            )
            verify_roster(signed, None)
            self._save(signed)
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
            signed = SignedRoster(
                body=body,
                signer_pubkey_hex=self.device.public_hex,
                sig=self.device.sign(body.signing_message()),
            )
            verify_roster(signed, None)
            self._save(signed)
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

    def accept(self, signed: SignedRoster) -> RosterBody:
        """Adopt a newer roster from another of the user's devices."""
        with self._lock:
            current = self.roster()
            body = verify_roster(signed, current.body if current else None)
            self._save(signed)
            self.dismiss_removed()
        self._changed()
        return body

    def receive(self, signed: SignedRoster) -> Received:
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
                return "same"
            # Only a signer this device already trusts to change the roster
            # counts: a restricted member could otherwise raise its own
            # preset and have it merged and re-signed here. A removed device
            # is answered with our roster, so it still learns of its removal.
            if not may_sign(ours, signer):
                return "kept"
            me = self.device.public_hex
            if me in {keys.decode_public_key_hex(k) for k in theirs.revoked}:
                # A removal holds whatever else either side changed.
                self._adopt(signed)
                result: Received = "adopted"
            else:
                result = self._take(signed, ours, theirs)
            if result in ("same", "kept"):
                return result
        self._changed()
        return result

    def _take(
        self, signed: SignedRoster, ours: RosterBody, theirs: RosterBody
    ) -> Received:
        merged = merge_bodies(ours, theirs)
        if same_content(merged, theirs):
            # Theirs already holds everything ours does: take it as it is.
            try:
                verify_roster(signed, ours)
            except RosterError:
                pass
            else:
                self._adopt(self._vouch(signed, theirs))
                return "adopted"
        me = ours.device(self.device.public_hex)
        if same_content(merged, ours) or me is None or not me.can_link:
            return "kept"
        body = RosterBody.model_validate(merged.model_dump())
        resigned = SignedRoster(
            body=body,
            signer_pubkey_hex=self.device.public_hex,
            sig=self.device.sign(body.signing_message()),
        )
        verify_roster(resigned, ours)
        self._adopt(resigned)
        return "merged"

    def _vouch(self, signed: SignedRoster, body: RosterBody) -> SignedRoster:
        """The same roster signed by this device, when it may link.

        A device that has not yet heard of the roster's signer would refuse
        it; re-signed by a device it already trusts, the roster still spreads.
        """
        me = body.device(self.device.public_hex)
        if me is None or not me.can_link or signed.signer_pubkey_hex == me.device_key:
            return signed
        return SignedRoster(
            body=body,
            signer_pubkey_hex=self.device.public_hex,
            sig=self.device.sign(body.signing_message()),
        )

    def _adopt(self, signed: SignedRoster) -> None:
        if signed.body.device(self.device.public_hex) is None:
            # This device was removed: keep the roster that says so for the
            # UI, and stop speaking for the identity.
            self._removed_path.write_text(signed.model_dump_json(), encoding="utf-8")
            self._path.unlink(missing_ok=True)
            logger.warning("This device was removed from the identity")
            return
        self._save(signed)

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
    ) -> SignedRoster:
        """Vouch for another device and add it to the roster.

        A device still listed (one that left the identity on its own) is
        linked afresh, replacing its old entry.
        """

        def change(body: RosterBody) -> RosterBody:
            me = body.device(self.device.public_hex)
            subject = keys.decode_public_key_hex(device_key)
            if subject == self.device.public_hex:
                raise RosterError("A device cannot link itself")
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
            signed = SignedRoster(
                body=body,
                signer_pubkey_hex=self.device.public_hex,
                sig=self.device.sign(body.signing_message()),
            )
            verify_roster(signed, current.body)
            self._save(signed)
        self._changed()
        return signed

    def _save(self, signed: SignedRoster) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(signed.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self._path)


_store: IdentityStore | None = None
_store_lock = threading.Lock()


def get_identity_store() -> IdentityStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = IdentityStore(get_device_identity())
        return _store
