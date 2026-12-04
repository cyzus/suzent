"""Operator-approved pairing, separate from Node and peer-agent grants."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClientPermissions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chat_ids: list[str] = Field(default_factory=list)
    all_chats: bool = False
    create_chats: bool = False
    manage_chats: bool = False
    send: bool = False
    stop: bool = False
    approve_tools: bool = False

    def permits_chat(self, chat_id: str) -> bool:
        # Regent can read and dispatch across all projects, even from one chat.
        if chat_id == "focal-suzent":
            return self.all_chats
        return self.all_chats or chat_id in self.chat_ids


class ClientGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str
    display_name: str
    platform: Literal["ios", "android"]
    approved_at: float
    permissions: ClientPermissions
    provisional_until: float | None = None
    installation: str | None = None
    # Set on the desktop; outlives re-pairing, unlike the name the phone reports.
    custom_name: str | None = None
    # The phone's own key once it is one of the user's devices in the roster.
    device_key: str | None = None


class PairingError(ValueError):
    pass


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class PairingStore:
    """Persist only credential hashes; invitations never survive a restart.

    All transitions hold one lock so concurrent scans and approvals cannot mint
    multiple grants. Disk writes finish before a new credential is returned.
    """

    TTL = 300
    MAX_PENDING = 32

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._pending: dict[str, dict] = {}
        self._grants: dict[str, ClientGrant] = {}
        if path.exists():
            # Roster keys live beside the grants, where builds without them
            # never look, so a downgrade still reads the grants.
            bound = (
                json.loads(self._keys_path.read_text(encoding="utf-8"))
                if self._keys_path.exists()
                else {}
            )
            self._grants = {
                digest: ClientGrant.model_validate(
                    {**record, "device_key": bound.get(digest)}
                )
                for digest, record in json.loads(
                    path.read_text(encoding="utf-8")
                ).items()
            }

    @property
    def _keys_path(self) -> Path:
        return self.path.with_name(f"{self.path.stem}.keys.json")

    def _write(self, path: Path, data: dict) -> None:
        temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as output:
                json.dump(data, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _save(self, grants: dict[str, ClientGrant]) -> None:
        grants = {
            key: grant
            for key, grant in grants.items()
            if grant.provisional_until is None or grant.provisional_until > time.time()
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write(
            self._keys_path,
            {key: g.device_key for key, g in grants.items() if g.device_key},
        )
        # Fields older builds reject are left out of the grants file.
        self._write(
            self.path,
            {
                key: grant.model_dump(
                    exclude={"device_key"}
                    | ({"custom_name"} if grant.custom_name is None else set())
                )
                for key, grant in grants.items()
            },
        )
        self._grants = grants

    def _prune(self) -> None:
        now = time.time()
        self._pending = {
            key: value
            for key, value in self._pending.items()
            if value["expires_at"] > now
        }

    def invite(
        self, permissions: ClientPermissions | None = None, desktop_name: str = "Suzent"
    ) -> dict:
        with self._lock:
            self._prune()
            if len(self._pending) >= self.MAX_PENDING:
                raise PairingError("Too many pending invitations")
            invitation = secrets.token_urlsafe(32)
            pairing_id = secrets.token_hex(16)
            expires_at = time.time() + self.TTL
            self._pending[pairing_id] = {
                "invitation_hash": _digest(invitation),
                "expires_at": expires_at,
                "status": "invited",
            }
            if permissions is not None:
                self._pending[pairing_id].update(
                    permissions=permissions.model_copy(deep=True),
                    desktop_name=desktop_name,
                    preauthorized=True,
                )
            return {
                "pairing_id": pairing_id,
                "invitation": invitation,
                "expires_at": expires_at,
                **({"approval": "phone"} if permissions is not None else {}),
            }

    def preview(self, pairing_id: str) -> dict:
        """Reveal the immutable scope to a holder of the random invitation ID."""
        with self._lock:
            self._prune()
            pending = self._pending.get(pairing_id)
            if (
                not pending
                or pending["status"] != "invited"
                or not pending.get("preauthorized")
            ):
                raise PairingError("Invitation unavailable")
            return {
                "pairing_id": pairing_id,
                "approval": "phone",
                "desktop_name": pending["desktop_name"],
                "permissions": pending["permissions"].model_dump(),
                "expires_at": pending["expires_at"],
            }

    def cancel(self, pairing_id: str) -> bool:
        with self._lock:
            self._prune()
            return self._pending.pop(pairing_id, None) is not None

    @staticmethod
    def repair_proof(digest: str, pairing_id: str, invitation: str, side: str) -> str:
        message = f"suzent-mobile-repair-v1:{side}:{pairing_id}:{invitation}"
        return hmac.new(
            bytes.fromhex(digest), message.encode(), hashlib.sha256
        ).hexdigest()

    def claim(
        self,
        pairing_id: str,
        invitation: str,
        display_name: str,
        platform: Literal["ios", "android"],
        confirm_permissions: bool = False,
        repair_proof: str | None = None,
        rotate: bool = False,
        installation_id: str | None = None,
        device_key: str | None = None,
    ) -> dict:
        if not display_name.strip() or len(display_name) > 100:
            raise PairingError("Invalid device name")
        if platform not in ("ios", "android"):
            raise PairingError("Invalid platform")
        with self._lock:
            self._prune()
            pending = self._pending.get(pairing_id)
            if (
                not pending
                or pending["status"] != "invited"
                or not secrets.compare_digest(
                    pending["invitation_hash"], _digest(invitation)
                )
            ):
                raise PairingError("Invitation unavailable")
            if pending.get("preauthorized") and not confirm_permissions:
                raise PairingError("Confirm the desktop permissions on the phone")
            previous = next(
                (
                    digest
                    for digest, grant in self._grants.items()
                    if grant.platform == platform
                    and grant.provisional_until is None
                    and repair_proof
                    and secrets.compare_digest(
                        repair_proof,
                        self.repair_proof(digest, pairing_id, invitation, "phone"),
                    )
                ),
                None,
            )
            server_proof = None
            if previous:
                pending["previous"] = previous
                pending["rotate"] = rotate
                server_proof = self.repair_proof(
                    previous, pairing_id, invitation, "desktop"
                )
            pickup = secrets.token_urlsafe(32)
            pending.update(
                status="approved" if pending.get("preauthorized") else "pending",
                display_name=display_name.strip(),
                platform=platform,
                pickup_hash=_digest(pickup),
                installation=_digest(installation_id) if installation_id else None,
                device_key=device_key,
            )
            del pending["invitation_hash"]
            return {
                "pickup_secret": pickup,
                "expires_at": pending["expires_at"],
                **({"server_proof": server_proof} if server_proof else {}),
            }

    def pending(self) -> list[dict]:
        with self._lock:
            self._prune()
            return [
                {
                    "pairing_id": key,
                    **{
                        field: value[field]
                        for field in ("display_name", "platform", "expires_at")
                    },
                }
                for key, value in self._pending.items()
                if value["status"] == "pending"
            ]

    def decide(self, pairing_id: str, permissions: ClientPermissions | None) -> None:
        with self._lock:
            self._prune()
            pending = self._pending.get(pairing_id)
            if not pending or pending["status"] != "pending":
                raise PairingError("Pairing unavailable")
            pending["status"] = "approved" if permissions is not None else "denied"
            if permissions is not None:
                pending["permissions"] = permissions.model_copy(deep=True)

    def collect(self, pairing_id: str, pickup_secret: str) -> dict:
        with self._lock:
            self._prune()
            pending = self._pending.get(pairing_id)
            if not pending or not secrets.compare_digest(
                pending.get("pickup_hash", ""), _digest(pickup_secret)
            ):
                raise PairingError("Pairing unavailable")
            if pending["status"] != "approved":
                return {"status": pending["status"]}
            previous = self._grants.get(pending.get("previous", ""))
            if pending.get("previous") and previous is None:
                raise PairingError("Previous authorization was revoked")
            if (
                previous
                and previous.permissions == pending["permissions"]
                and not pending.get("rotate")
            ):
                if previous.display_name != pending["display_name"]:
                    previous = previous.model_copy(
                        update={"display_name": pending["display_name"]}
                    )
                    self._save({**self._grants, pending["previous"]: previous})
                del self._pending[pairing_id]
                return {
                    "status": "approved",
                    "reused": True,
                    "device": previous.model_dump(),
                    "device_key": pending.get("device_key"),
                }
            # A phone that lost its token still reports the same installation, so
            # the new grant replaces the stale one once the phone confirms it.
            installation = pending.get("installation")
            predecessor = previous or next(
                (
                    grant
                    for grant in self._grants.values()
                    if installation
                    and grant.installation == installation
                    and grant.platform == pending["platform"]
                    and grant.provisional_until is None
                ),
                None,
            )
            token = secrets.token_urlsafe(32)
            grant = ClientGrant(
                device_id=predecessor.device_id
                if predecessor
                else secrets.token_hex(16),
                provisional_until=time.time() + self.TTL if predecessor else None,
                display_name=pending["display_name"],
                custom_name=predecessor.custom_name if predecessor else None,
                platform=pending["platform"],
                approved_at=time.time(),
                permissions=pending["permissions"],
                installation=installation,
            )
            self._save({**self._grants, _digest(token): grant})
            del self._pending[pairing_id]
            return {
                "status": "approved",
                "token": token,
                "device": grant.model_dump(),
                "device_key": pending.get("device_key"),
            }

    def verify(self, token: str) -> ClientGrant | None:
        with self._lock:
            grant = self._grants.get(_digest(token)) if token else None
            if (
                grant
                and grant.provisional_until is not None
                and grant.provisional_until <= time.time()
            ):
                return None
            return grant.model_copy(deep=True) if grant else None

    def confirm(self, token: str) -> bool:
        """Retire predecessors only after the phone has durably saved its token."""
        return self.confirm_retiring(token) is not None

    def confirm_retiring(self, token: str) -> list[str] | None:
        """Like ``confirm``, returning the roster keys of the grants it retired.

        None means the token is not valid. A reinstalled phone comes back with
        a new key, so its old key is left in the roster for the caller to drop.
        Only keys that differ from the new grant's bound key are returned.
        """
        with self._lock:
            grant = self.verify(token)
            if grant is None:
                return None
            if grant.provisional_until is None:
                return []
            digest = _digest(token)
            grants = {
                key: value
                for key, value in self._grants.items()
                if key == digest
                or (
                    value.device_id != grant.device_id
                    and (
                        grant.installation is None
                        or value.installation != grant.installation
                    )
                )
            }
            grants[digest] = grant.model_copy(update={"provisional_until": None})
            retired = {
                value.device_key
                for key, value in self._grants.items()
                if key not in grants
                # An unbound replacement (custom permissions) may still hold
                # the same key, so only a bound new key proves the old one stale.
                and grant.device_key
                and value.device_key
                and value.device_key != grant.device_key
            }
            self._save(grants)
            return sorted(retired)

    def devices(self) -> list[dict]:
        with self._lock:
            devices = {}
            for grant in self._grants.values():
                if grant.provisional_until is None:
                    devices[grant.device_id] = grant.model_dump()
            return list(devices.values())

    def add_chat(self, device_id: str, chat_id: str) -> bool:
        with self._lock:
            for digest, grant in self._grants.items():
                if grant.device_id != device_id:
                    continue
                if grant.permissions.all_chats or chat_id in grant.permissions.chat_ids:
                    return True
                permissions = grant.permissions.model_copy(
                    update={"chat_ids": [*grant.permissions.chat_ids, chat_id]}
                )
                self._save(
                    {
                        **self._grants,
                        digest: grant.model_copy(update={"permissions": permissions}),
                    }
                )
                return True
            return False

    def set_permissions(self, device_id: str, permissions: ClientPermissions) -> bool:
        with self._lock:
            if not any(g.device_id == device_id for g in self._grants.values()):
                return False
            self._save(
                {
                    key: grant.model_copy(
                        update={"permissions": permissions.model_copy(deep=True)}
                    )
                    if grant.device_id == device_id
                    else grant
                    for key, grant in self._grants.items()
                }
            )
            return True

    def set_management(self, device_id: str, enabled: bool) -> bool:
        with self._lock:
            if not any(g.device_id == device_id for g in self._grants.values()):
                return False
            self._save(
                {
                    key: grant.model_copy(
                        update={
                            "permissions": grant.permissions.model_copy(
                                update={"manage_chats": enabled}
                            )
                        }
                    )
                    if grant.device_id == device_id
                    else grant
                    for key, grant in self._grants.items()
                }
            )
            return True

    def rename(self, device_id: str, name: str | None) -> bool:
        """Set the desktop's name for a phone; an empty name restores the reported one."""
        custom_name = (name or "").strip() or None
        if custom_name is not None and len(custom_name) > 100:
            raise PairingError("Invalid device name")
        with self._lock:
            if not any(g.device_id == device_id for g in self._grants.values()):
                return False
            self._save(
                {
                    key: grant.model_copy(update={"custom_name": custom_name})
                    if grant.device_id == device_id
                    else grant
                    for key, grant in self._grants.items()
                }
            )
            return True

    def grant(self, device_id: str) -> ClientGrant | None:
        with self._lock:
            return next(
                (
                    g.model_copy(deep=True)
                    for g in self._grants.values()
                    if g.device_id == device_id and g.provisional_until is None
                ),
                None,
            )

    def _update_device(self, device_id: str, **changes) -> bool:
        with self._lock:
            if not any(g.device_id == device_id for g in self._grants.values()):
                return False
            self._save(
                {
                    key: grant.model_copy(update=changes)
                    if grant.device_id == device_id
                    else grant
                    for key, grant in self._grants.items()
                }
            )
            return True

    def bind_key(
        self, device_id: str, device_key: str | None, provisional: bool | None = None
    ) -> bool:
        """Tie a phone's grant to its roster entry, or untie it.

        ``provisional`` limits it to the replacing grant (True) or the one it
        replaces (False), so the old grant keeps its old key until retired.
        """
        if provisional is None:
            return self._update_device(device_id, device_key=device_key)
        with self._lock:
            matches = {
                key
                for key, grant in self._grants.items()
                if grant.device_id == device_id
                and (grant.provisional_until is not None) == provisional
            }
            if not matches:
                return False
            self._save(
                {
                    key: grant.model_copy(update={"device_key": device_key})
                    if key in matches
                    else grant
                    for key, grant in self._grants.items()
                }
            )
            return True

    def follow_roster(
        self, keys: dict[str, ClientPermissions], revoked: set[str]
    ) -> list[str]:
        """Bring phones in the roster in line with it; returns revoked device ids.

        ``keys`` maps each listed phone's key to what its preset allows. A
        revoked key loses its grant; a listed one takes its preset's
        permissions. A key the roster no longer mentions is untied, since
        this computer may have left the identity while the phone stays.
        """
        with self._lock:
            grants: dict[str, ClientGrant] = {}
            removed: set[str] = set()
            for digest, grant in self._grants.items():
                key = grant.device_key
                if key is None:
                    grants[digest] = grant
                elif key in revoked:
                    removed.add(grant.device_id)
                elif key in keys:
                    grants[digest] = grant.model_copy(
                        update={"permissions": keys[key].model_copy(deep=True)}
                    )
                else:
                    grants[digest] = grant.model_copy(update={"device_key": None})
            if grants != self._grants:
                self._save(grants)
            return sorted(removed)

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            remaining = {
                key: grant
                for key, grant in self._grants.items()
                if grant.device_id != device_id
            }
            if len(remaining) == len(self._grants):
                return False
            self._save(remaining)
            return True
