"""Signing a link for enoxian on this computer, once the user allows it.

enoxian owns joining the user's identity: its daemon asks here, adopts the
link, and drops it when this device stops vouching. All Suzent does is answer.
It extends this device's chain by one link for a key the asker proves it holds,
and only for a key the user has allowed in Settings → Devices. Any program on
this computer can ask, which is why the user's answer is what counts.

Answers (``status``): ``attested`` with the chain, ``pending`` until the user
answers, ``denied``, ``not_allowed`` (this device may not vouch), or
``no_identity``. Every answer names this device's key as the signer, so
enoxian can tell a link from here apart from one made some other way.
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
from suzent.identity.chain import ChainError, extend_chain
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

STATE_FILE = USER_CONFIG_DIR / "local_attest.json"
# The asker signs framed(domain, its device key) to show it holds that key.
REQUEST_DOMAIN = b"suzent-local-attest-request-v1"
# Any program here can ask; a flood must not bury the real request.
MAX_PENDING = 8


class LocalAttestError(ValueError):
    """A request that cannot be answered."""


class Asker(BaseModel):
    device_key: str
    fingerprint: str
    label: str = Field(max_length=64)
    at: float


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

    def request(self, device_key: str, label: str, proof: str) -> dict:
        """Answer a program on this computer asking for a link to its key."""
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

        signed = self._store.roster()
        if signed is None:
            return {**answer, "status": "no_identity"}
        with self._lock:
            saved = self._load()
            if subject in saved.denied:
                return {**answer, "status": "denied"}
            if subject not in saved.approved:
                self._add_pending(subject, label)
                return {**answer, "status": "pending"}

        body = signed.body
        me = body.device(own)
        if me is None or not me.can_link:
            return {**answer, "status": "not_allowed"}
        try:
            # enoxian reads classical chains only, and the classical signature
            # in a hybrid link covers the same bytes.
            chain = extend_chain(
                [link.classical() for link in me.chain],
                own,
                self._store.device.sign,
                subject,
            )
        except ChainError:
            return {**answer, "status": "not_allowed"}
        return {
            **answer,
            "status": "attested",
            "handle": body.profile.name,
            "user_pubkey_hex": body.user_key,
            "attestation_chain": [link.model_dump() for link in chain],
        }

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
        """Allow or refuse a key. Refusing an allowed key withdraws its link."""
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
            asker = asker.model_copy(update={"at": time.time()})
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
