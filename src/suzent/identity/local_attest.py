"""enoxian on this computer joining the identity, once the user allows it.

enoxian owns joining: its daemon asks here, adopts what it gets, and drops it
when the answer changes. Allowing it in Settings → Devices lists it in the
roster as an app device (spec §4.4): read-only, unable to link, given no
access of its own, so that others can check it belongs to the user and so
that removing it like any other device revokes it everywhere. Any program on
this computer can ask, which is why the user's answer is what counts.

Answers (``status``): ``attested`` with its chain and the public roster,
``pending`` until the user answers, ``denied``, ``revoked``, or
``no_identity``. Every answer names this device's key as the signer, so
enoxian can tell a chain from here apart from one made some other way.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from pydantic import BaseModel, Field

from suzent.config import USER_CONFIG_DIR
from suzent.identity import keys
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

STATE_FILE = USER_CONFIG_DIR / "local_attest.json"
# The asker signs framed(domain, its device key) to show it holds that key.
REQUEST_DOMAIN = b"suzent-local-attest-request-v1"
# Any program here can ask; a flood must not bury the real request.
MAX_PENDING = 8
APP_PATTERN = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


class LocalAttestError(ValueError):
    """A request that cannot be answered."""


class Asker(BaseModel):
    device_key: str
    fingerprint: str
    label: str = Field(max_length=64)
    app: str = "enoxian"
    at: float


class _Saved(BaseModel):
    denied: dict[str, Asker] = Field(default_factory=dict)


def request_message(device_key: str) -> bytes:
    return keys.framed(REQUEST_DOMAIN, bytes.fromhex(device_key))


def member_name(label: str, app: str) -> str:
    return f"{label} · {app}"[:64]


class LocalAttest:
    def __init__(self, store: IdentityStore, path: Path = STATE_FILE) -> None:
        self._store = store
        self._path = path
        self._lock = threading.Lock()
        self._pending: dict[str, Asker] = {}

    def _load(self) -> _Saved:
        if not self._path.exists():
            return _Saved()
        return _Saved.model_validate_json(self._path.read_text("utf-8"))

    def _save(self, saved: _Saved) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(saved.model_dump(mode="json"), indent=2), "utf-8")
        os.replace(tmp, self._path)

    def request(
        self, device_key: str, label: str, proof: str, app: str = "enoxian"
    ) -> dict:
        """Answer a program on this computer asking to join the identity."""
        try:
            subject = keys.decode_public_key_hex(device_key)
            keys.decode_public_key(subject).verify(
                bytes.fromhex(proof), request_message(subject)
            )
        except (ValueError, InvalidSignature):
            raise LocalAttestError("The request is not signed by that key") from None
        if not APP_PATTERN.match(app):
            raise LocalAttestError("app must be a short lower-case identifier")
        own = self._store.device.public_hex
        if subject == own:
            raise LocalAttestError("This device cannot vouch for itself")
        answer: dict = {"signer_pubkey_hex": own}

        signed = self._store.roster()
        if signed is None:
            return {**answer, "status": "no_identity"}
        body = signed.body
        member = body.device(subject)
        if member is not None and member.app is not None:
            public = self._store.public_roster()
            return {
                **answer,
                "status": "attested",
                "handle": body.profile.name,
                "user_pubkey_hex": body.user_key,
                # enoxian reads classical chains; the classical signature in a
                # hybrid link covers the same bytes.
                "attestation_chain": [
                    link.classical().model_dump() for link in member.chain
                ],
                "roster": public.model_dump(mode="json") if public else None,
            }
        if subject in {keys.decode_public_key_hex(k) for k in body.revoked}:
            return {**answer, "status": "revoked"}
        with self._lock:
            if subject in self._load().denied:
                return {**answer, "status": "denied"}
            self._add_pending(subject, label, app)
        return {**answer, "status": "pending"}

    def _add_pending(self, subject: str, label: str, app: str) -> None:
        if subject not in self._pending:
            logger.info("A program on this computer asked to join the identity")
        self._pending[subject] = Asker(
            device_key=subject,
            fingerprint=keys.fingerprint(subject),
            label=label.strip()[:64] or app,
            app=app,
            at=time.time(),
        )
        while len(self._pending) > MAX_PENDING:
            oldest = min(self._pending.values(), key=lambda a: a.at)
            del self._pending[oldest.device_key]

    def requests(self) -> dict:
        with self._lock:
            return {
                "pending": [a.model_dump() for a in self._pending.values()],
                "denied": [a.model_dump() for a in self._load().denied.values()],
            }

    def decide(self, device_key: str, allow: bool) -> dict:
        """Allow a waiting or refused program into the roster, or refuse it.

        Allowing signs it into the roster; once there, it is removed like
        any other device, which revokes it.
        """
        subject = keys.decode_public_key_hex(device_key)
        with self._lock:
            saved = self._load()
            asker = self._pending.get(subject) or saved.denied.get(subject)
            if asker is None:
                raise LocalAttestError("Nothing on this computer asked for that key")
        if allow:
            # Raises when this device may not link, or other devices must
            # update first; nothing is forgotten then.
            self._store.link_app(
                subject, member_name(asker.label, asker.app), asker.app
            )
        with self._lock:
            saved = self._load()
            self._pending.pop(subject, None)
            saved.denied.pop(subject, None)
            if not allow:
                saved.denied[subject] = asker.model_copy(update={"at": time.time()})
            self._save(saved)
        logger.info(
            "{} {} on this computer",
            "Allowed" if allow else "Refused",
            asker.fingerprint,
        )
        return self.requests()


_local_attest: LocalAttest | None = None


def get_local_attest() -> LocalAttest:
    global _local_attest
    if _local_attest is None:
        from suzent.identity.store import get_identity_store

        _local_attest = LocalAttest(get_identity_store())
    return _local_attest
