"""A certificate for enoxian on this computer, once the user allows it.

enoxian owns joining: its daemon asks here, keeps what it gets, and drops it
when the answer changes. Once the user allows its key in Settings → Devices,
this device signs it a short-lived agent certificate (suzent-identity spec
§6): enoxian is a program on this computer, not a device of its own, so it
never enters the roster. The certificate only lets it show circles that it
acts for the owner; it gives no access to Suzent. enoxian asks again every
few minutes, which renews it. Disconnecting it stops the renewals, and
removing this computer from the roster voids what it issued. Any program on
this computer can ask, which is why the user's answer is what counts.

Answers (``status``): ``attested`` with the certificate and the public
roster, ``pending`` until the user answers, ``denied``, ``not_allowed``
(this device may not issue certificates), or ``no_identity``. Every answer
names this device's key as the signer.

The request may carry the public roster enoxian keeps (``roster``, and
``roster_v2`` once the identity is post-quantum), which is taken in here like
a roster from sync: that is how a device enoxian added or removed reaches
Suzent. It may also carry enoxian's ML-DSA key announcement (``pq``): when
the roster lists enoxian, this device keeps the key and, in a version 2
roster, signs enoxian in with it so that it can sign rosters too. Answers
carry ``roster_v2`` alongside the version 1 ``roster`` once the identity is
post-quantum. A program whose key the roster lists (enoxian that this
computer's Suzent joined, rather than the other way round) is one of the
user's devices already and needs no approval.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from pydantic import BaseModel, Field

from suzent.config import USER_CONFIG_DIR
from suzent.identity import keys
from suzent.identity import certs
from suzent.identity.roster import RosterError, SignedRoster
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

STATE_FILE = USER_CONFIG_DIR / "local_attest.json"
# The asker signs framed(domain, its device key) to show it holds that key.
REQUEST_DOMAIN = b"suzent-local-attest-request-v1"
# Any program here can ask; a flood must not bury the real request.
MAX_PENDING = 8
# Short, so that a certificate copied elsewhere soon stops counting once the
# user disconnects enoxian; enoxian renews it long before it runs out.
CERT_LIFETIME = 24 * 3600
CERT_SCOPES = ["identity:read"]


class LocalAttestError(ValueError):
    """A request that cannot be answered."""


class Asker(BaseModel):
    device_key: str
    fingerprint: str
    label: str = Field(max_length=64)
    at: float
    # The identity the user allowed it for; another identity asks again.
    user_key: str | None = None


class _Saved(BaseModel):
    approved: dict[str, Asker] = Field(default_factory=dict)
    denied: dict[str, Asker] = Field(default_factory=dict)


def request_message(device_key: str) -> bytes:
    return keys.framed(REQUEST_DOMAIN, bytes.fromhex(device_key))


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
        self,
        device_key: str,
        label: str,
        proof: str,
        roster: dict | None = None,
        roster_v2: dict | None = None,
        pq: dict | None = None,
    ) -> dict:
        """Answer a program on this computer asking for a certificate."""
        try:
            subject = keys.decode_public_key_hex(device_key)
            keys.decode_public_key(subject).verify(
                bytes.fromhex(proof), request_message(subject)
            )
        except (ValueError, InvalidSignature):
            raise LocalAttestError("The request is not signed by that key") from None
        own = self._store.device.public_hex
        if subject == own:
            raise LocalAttestError("This device cannot vouch for itself")
        answer: dict = {"signer_pubkey_hex": own}
        if self._store.roster() is not None:
            if roster_v2 is not None:
                self._take(roster_v2, roster)
            elif roster is not None:
                self._take(roster)
        if pq is not None:
            self._learn_pq_key(subject, pq)

        signed = self._store.roster()
        if signed is None:
            return {**answer, "status": "no_identity"}
        body = signed.body
        if subject in body.revoked:
            # The roster shows enoxian it was removed, so it leaves.
            public = self._store.public_roster()
            return {
                **answer,
                "status": "removed",
                "roster": public.model_dump(mode="json") if public else None,
                "roster_v2": self._public_v2(),
            }
        member = body.device(subject)
        with self._lock:
            saved = self._load()
            if subject in saved.denied:
                return {**answer, "status": "denied"}
            allowed = saved.approved.get(subject)
            if member is not None:
                allowed = Asker(
                    device_key=subject,
                    fingerprint=keys.fingerprint(subject),
                    label=member.name,
                    at=time.time(),
                    user_key=body.user_key,
                )
            elif allowed is None or allowed.user_key not in (None, body.user_key):
                self._add_pending(subject, label)
                return {**answer, "status": "pending"}

        try:
            cert = certs.issue(
                body,
                own,
                self._store.device.sign,
                subject,
                f"enoxian @ {allowed.label}",
                CERT_SCOPES,
                CERT_LIFETIME,
            )
        except certs.CertError:
            return {**answer, "status": "not_allowed"}
        public = self._store.public_roster()
        if public is None:
            return {**answer, "status": "not_allowed"}
        return {
            **answer,
            "status": "attested",
            "handle": body.profile.name,
            "user_pubkey_hex": body.user_key,
            "cert": cert,
            "roster": public.model_dump(mode="json"),
            "roster_v2": self._public_v2(),
        }

    def _public_v2(self) -> dict | None:
        public = self._store.public_roster_v2()
        return public.model_dump(mode="json") if public else None

    def _learn_pq_key(self, subject: str, announcement: dict) -> None:
        # Only for a listed device: any program here can ask, and an
        # unlisted key has nothing to sign in.
        signed = self._store.roster()
        if signed is None or signed.body.device(subject) is None:
            return
        try:
            self._store.learn_pq_key(subject, announcement)
        except (RosterError, ValueError, KeyError, TypeError) as exc:
            logger.debug("Ignored enoxian's ML-DSA key: {}", exc)
            return
        self._store.sign_in_pq_members()

    def _take(self, roster: dict, copy: dict | None = None) -> None:
        try:
            result = self._store.receive(
                SignedRoster.model_validate(roster),
                SignedRoster.model_validate(copy) if copy is not None else None,
            )
        except (RosterError, ValueError) as exc:
            logger.debug("Ignored the roster enoxian sent: {}", exc)
            return
        if result != "same":
            logger.info("Took in the roster from enoxian on this computer: {}", result)

    def _add_pending(self, subject: str, label: str) -> None:
        if subject not in self._pending:
            logger.info("A program on this computer asked to join the identity")
        self._pending[subject] = Asker(
            device_key=subject,
            fingerprint=keys.fingerprint(subject),
            label=label.strip()[:64] or "enoxian",
            at=time.time(),
        )
        while len(self._pending) > MAX_PENDING:
            oldest = min(self._pending.values(), key=lambda a: a.at)
            del self._pending[oldest.device_key]

    def requests(self) -> dict:
        with self._lock:
            saved = self._load()
            return {
                "pending": [a.model_dump() for a in self._pending.values()],
                "approved": [a.model_dump() for a in saved.approved.values()],
                "denied": [a.model_dump() for a in saved.denied.values()],
            }

    def decide(self, device_key: str, allow: bool) -> dict:
        """Allow or refuse a key. Refusing an allowed key stops its renewals."""
        subject = keys.decode_public_key_hex(device_key)
        with self._lock:
            saved = self._load()
            asker = (
                self._pending.pop(subject, None)
                or saved.approved.pop(subject, None)
                or saved.denied.pop(subject, None)
            )
            if asker is None:
                raise LocalAttestError("Nothing on this computer asked for that key")
            signed = self._store.roster()
            asker = asker.model_copy(
                update={
                    "at": time.time(),
                    "user_key": signed.body.user_key if signed else None,
                }
            )
            (saved.approved if allow else saved.denied)[subject] = asker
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
