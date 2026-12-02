"""This device's copy of the user's identity: the roster it trusts.

The roster is public and lives in ``config/identity.json``. The user seed is
kept in the secret store only on the device that created the identity, so the
recovery phrase can be shown again there; ``forget_phrase`` removes it.
"""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

from suzent.config import USER_CONFIG_DIR
from suzent.core.secrets import SecretManager, get_secret_manager
from suzent.identity import keys
from suzent.identity.chain import extend_chain, verify_chain
from suzent.identity.device import DeviceIdentity, get_device_identity
from suzent.identity.roster import (
    Avatar,
    Preset,
    Profile,
    RosterBody,
    RosterDevice,
    RosterError,
    SignedRoster,
    verify_roster,
)
from suzent.identity.user import UserKey
from suzent.logger import get_logger

logger = get_logger(__name__)

USER_SEED_SECRET = "SUZENT_IDENTITY::user_seed"
STATE_FILE = USER_CONFIG_DIR / "identity.json"


class IdentityStore:
    def __init__(
        self,
        device: DeviceIdentity,
        secrets: SecretManager,
        path: Path = STATE_FILE,
    ) -> None:
        self.device = device
        self._secrets = secrets
        self._path = path
        self._lock = threading.Lock()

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
        example one created in enoxian; the device list starts fresh. Those
        words are already written down, so they are not kept. A new phrase
        is kept only until the user has copied it and ``forget_phrase`` runs.
        """
        with self._lock:
            if self._path.exists():
                raise RosterError("This device already belongs to an identity")
            user = UserKey.from_phrase(phrase) if phrase else UserKey.generate()
            member = RosterDevice(
                device_key=self.device.public_hex,
                name=device_name or socket.gethostname() or "This computer",
                chain=[user.attest(self.device.public_hex)],
                added_at=time.time(),
            )
            body = RosterBody(
                user_key=user.public_hex,
                version=1,
                issued_at=time.time(),
                profile=Profile(name=name),
                devices=[member],
            )
            signed = SignedRoster(
                body=body,
                signer_pubkey_hex=user.public_hex,
                sig=user.sign(body.signing_message()),
            )
            verify_roster(signed, None)
            if phrase is None:
                self._secrets.set_backend_only(USER_SEED_SECRET, user.seed.hex())
            self._save(signed)
            logger.info(
                "{} identity {}", "Restored" if phrase else "Created", user.fingerprint
            )
            return user

    def accept(self, signed: SignedRoster) -> RosterBody:
        """Adopt a newer roster from another of the user's devices."""
        with self._lock:
            current = self.roster()
            body = verify_roster(signed, current.body if current else None)
            self._save(signed)
            return body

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
    ) -> SignedRoster:
        """Vouch for another device and add it to the roster."""

        def change(body: RosterBody) -> RosterBody:
            me = body.device(self.device.public_hex)
            subject = keys.decode_public_key_hex(device_key)
            if body.device(subject) is not None:
                raise RosterError("That device is already linked")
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
            )
            return body.next(devices=[*body.devices, member])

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

    def phrase(self) -> str | None:
        seed = self._secrets.get_backend_only(USER_SEED_SECRET)
        return UserKey(bytes.fromhex(seed)).phrase if seed else None

    def forget_phrase(self) -> None:
        self._secrets.delete(USER_SEED_SECRET)

    def _update(self, change: Callable[[RosterBody], RosterBody]) -> SignedRoster:
        with self._lock:
            current = self.roster()
            if current is None:
                raise RosterError("This device has no identity yet")
            me = current.body.device(self.device.public_hex)
            if me is None or not me.can_link:
                raise RosterError("This device may not change the roster")
            # model_copy skips validation; a bad preset must not get signed.
            body = RosterBody.model_validate(change(current.body).model_dump())
            signed = SignedRoster(
                body=body,
                signer_pubkey_hex=self.device.public_hex,
                sig=self.device.sign(body.signing_message()),
            )
            verify_roster(signed, current.body)
            self._save(signed)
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
            _store = IdentityStore(get_device_identity(), get_secret_manager())
        return _store
