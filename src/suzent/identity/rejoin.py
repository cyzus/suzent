"""Bringing a restored computer back to the user's other devices.

Restoring from the recovery phrase or a security key starts a device list
with only this computer and a fresh sync key, so the devices that still hold
the old list never hear of it. The restored computer asks to rejoin where they
look without knowing anything secret:

- on the user's relay, in a box at an id derived from the user's *public* key;
- on the LAN, at ``GET /identity/rejoin`` for devices that find it there.

The request is the restored computer's public roster, whose only member the
user key vouched for (the phrase or the security key just signed it), plus
one-time X25519 and ML-KEM keys that its device key signs. A device of the
old list shows the request; when the user agrees there, it links the computer
and seals its own roster envelope to those keys. The restored computer shows
who answered and which devices the list holds, and takes the list only when
the user agrees there too: the answering device may be one the user lost.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)

from suzent.config import USER_CONFIG_DIR
from suzent.identity import hybrid, keys
from suzent.identity.pairing import PairingError, _hkdf, _open, _seal
from suzent.identity.roster import (
    RosterError,
    SignedRoster,
    verify_roster,
    vouched_newcomer,
)
from suzent.identity.store import IdentityStore, check_pq_announcement
from suzent.logger import get_logger

logger = get_logger(__name__)

REQUEST_DOMAIN = b"suzent-rejoin-request-v1"
ANSWER_INFO = b"suzent-rejoin-v1/answer"
MAX_REJOIN = 256 * 1024
# A request nobody answered stops being sent after this long.
REQUEST_LIFETIME = 90 * 24 * 3600
# An answer is delivered again at each sync for this long.
ANSWER_LIFETIME = 7 * 24 * 3600

type RelayEndpoint = tuple[str, str | None]


class RejoinError(ValueError):
    """A rejoin request or answer that does not hold up."""


def _box_id(user_key: str, what: bytes) -> tuple[str, bytes]:
    """A relay box id and its sealing key, from the user's public key.

    Anyone who knows the user key can find and open these boxes, which is the
    point: the restored computer knows nothing else. The seal only keeps the
    relay itself from reading them.
    """
    public = bytes.fromhex(keys.decode_public_key_hex(user_key))
    info = b"suzent-rejoin-box-v1/" + what
    return _hkdf(None, public, info + b"/id").hex(), _hkdf(
        None, public, info + b"/seal"
    )


def request_message(device_key: str, x25519: bytes, kem: bytes) -> bytes:
    return keys.framed(
        REQUEST_DOMAIN,
        bytes.fromhex(keys.decode_public_key_hex(device_key)) + x25519 + kem,
    )


@dataclass(frozen=True)
class RejoinRequest:
    """A restored computer asking to come back, checked against our roster."""

    device_key: str
    name: str
    x25519: bytes
    kem: bytes
    pq: dict | None
    roster: dict
    sig: str
    seen_at: float = field(default_factory=time.time)

    def summary(self) -> dict:
        return {
            "device_key": self.device_key,
            "fingerprint": keys.fingerprint(self.device_key),
            "name": self.name,
            "seen_at": self.seen_at,
        }


def check_request(store: IdentityStore, data: object) -> RejoinRequest:
    """``data`` as a request this device may answer, or ``RejoinError``."""
    current = store.roster()
    if current is None:
        raise RejoinError("This device has no identity")
    if not isinstance(data, dict):
        raise RejoinError("Malformed request")
    try:
        signed = SignedRoster.model_validate(data.get("roster"))
        theirs = verify_roster(signed, None)
        x25519 = bytes.fromhex(str(data.get("x25519", "")))
        kem = hybrid.decode(data.get("kem"), hybrid.KEM_PUBLIC_BYTES)
    except (RosterError, ValueError) as exc:
        raise RejoinError(f"Malformed request: {exc}") from exc
    ours = current.body
    if theirs.user_key != ours.user_key:
        raise RejoinError("The request is for another identity")
    signer = keys.decode_public_key_hex(signed.signer_pubkey_hex)
    if len(x25519) != 32:
        raise RejoinError("Malformed request")
    # Only a computer the user key itself just vouched for: one restored with
    # the phrase or the security key, unknown here and never removed.
    if not vouched_newcomer(ours, theirs, signer):
        raise RejoinError("The requesting computer was not restored by the user key")
    if not keys.verify(
        signer, request_message(signer, x25519, kem), str(data.get("sig", ""))
    ):
        raise RejoinError("The request is not signed by its computer")
    pq = data.get("pq")
    if pq is not None:
        try:
            check_pq_announcement(signer, pq)
        except (RosterError, ValueError):
            pq = None
    entry = theirs.device(signer)
    return RejoinRequest(
        device_key=signer,
        name=entry.name if entry else keys.fingerprint(signer),
        x25519=x25519,
        kem=kem,
        pq=pq if isinstance(pq, dict) else None,
        roster=signed.model_dump(mode="json"),
        sig=str(data.get("sig", "")),
    )


def seal_answer(request: RejoinRequest, envelope: dict) -> dict:
    """``envelope`` sealed to the request's one-time keys."""
    ephemeral = X25519PrivateKey.generate()
    classical = ephemeral.exchange(X25519PublicKey.from_public_bytes(request.x25519))
    kem_shared, ciphertext = hybrid.encapsulate(request.kem)
    key = _hkdf(None, hybrid.combine(classical, kem_shared), ANSWER_INFO)
    sealed = _seal(key, request.device_key.encode(), json.dumps(envelope).encode())
    return {
        "x25519": ephemeral.public_key().public_bytes_raw().hex(),
        "ct": hybrid.encode(ciphertext),
        "sealed": hybrid.encode(sealed),
    }


class RejoinState:
    """The restored computer's side: its one-time keys and any answer."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def _read(self) -> dict | None:
        try:
            data = json.loads(self._path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _write(self, data: dict) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(self._path)

    def start(self) -> None:
        """Begin asking to rejoin, with fresh one-time keys."""
        with self._lock:
            self._write(
                {
                    "x25519": X25519PrivateKey.generate().private_bytes_raw().hex(),
                    "kem_seed": MLKEM768PrivateKey.generate().private_bytes_raw().hex(),
                    "started_at": time.time(),
                }
            )

    def stop(self) -> None:
        with self._lock:
            self._path.unlink(missing_ok=True)

    def active(self) -> bool:
        data = self._read()
        return (
            data is not None
            and time.time() - float(data.get("started_at", 0)) < REQUEST_LIFETIME
        )

    def request(self, store: IdentityStore) -> dict | None:
        """What this computer posts while it waits to rejoin."""
        data = self._read()
        public = store.public_roster()
        if data is None or not self.active() or public is None:
            return None
        x25519 = (
            X25519PrivateKey.from_private_bytes(bytes.fromhex(data["x25519"]))
            .public_key()
            .public_bytes_raw()
        )
        kem = (
            MLKEM768PrivateKey.from_seed_bytes(bytes.fromhex(data["kem_seed"]))
            .public_key()
            .public_bytes_raw()
        )
        device = store.device
        return {
            "roster": public.model_dump(mode="json"),
            "x25519": x25519.hex(),
            "kem": hybrid.encode(kem),
            "sig": device.sign(request_message(device.public_hex, x25519, kem)),
            "pq": store.pq_announcement(),
        }

    def open_answer(self, store: IdentityStore, answer: object) -> dict:
        """The answering device's roster envelope, checked; or ``RejoinError``."""
        data = self._read()
        current = store.roster()
        if data is None or current is None:
            raise RejoinError("This computer is not waiting to rejoin")
        if not isinstance(answer, dict):
            raise RejoinError("Malformed answer")
        try:
            ephemeral = X25519PublicKey.from_public_bytes(
                bytes.fromhex(str(answer.get("x25519", "")))
            )
            ciphertext = hybrid.decode(answer.get("ct"), hybrid.KEM_CIPHERTEXT_BYTES)
            sealed = base64.b64decode(str(answer.get("sealed", "")), validate=True)
            classical = X25519PrivateKey.from_private_bytes(
                bytes.fromhex(data["x25519"])
            ).exchange(ephemeral)
            kem_shared = hybrid.decapsulate(
                MLKEM768PrivateKey.from_seed_bytes(bytes.fromhex(data["kem_seed"])),
                ciphertext,
            )
            key = _hkdf(None, hybrid.combine(classical, kem_shared), ANSWER_INFO)
            envelope = json.loads(_open(key, store.device.public_hex.encode(), sealed))
            signed = SignedRoster.model_validate(envelope.get("roster"))
            body = verify_roster(signed, None)
        except (
            PairingError,
            RosterError,
            ValueError,
            KeyError,
            TypeError,
            binascii.Error,
        ) as exc:
            raise RejoinError(f"The answer did not open: {exc}") from exc
        if body.user_key != current.body.user_key:
            raise RejoinError("The answer is for another identity")
        if body.device(store.device.public_hex) is None:
            raise RejoinError("The answer does not list this computer")
        return envelope

    def offer(self) -> dict | None:
        """An opened answer the user has not decided on yet."""
        data = self._read()
        offer = data.get("offer") if data else None
        return offer if isinstance(offer, dict) else None

    def keep_offer(self, envelope: dict) -> None:
        with self._lock:
            data = self._read()
            if data is not None:
                self._write({**data, "offer": envelope})

    def decline(self) -> None:
        """Turn the offer down and keep waiting for another device.

        The answering device keeps delivering the same answer for days, so
        its key is remembered and its answers stay away.
        """
        with self._lock:
            data = self._read()
            if data is not None:
                offer = data.pop("offer", None)
                if isinstance(offer, dict):
                    signer = _answer_signer(offer)
                    data["declined"] = sorted({*data.get("declined", []), signer})
                self._write(data)

    def declined(self, envelope: dict) -> bool:
        data = self._read() or {}
        return _answer_signer(envelope) in data.get("declined", [])


def _answer_signer(envelope: dict) -> str:
    return keys.decode_public_key_hex(
        SignedRoster.model_validate(envelope["roster"]).signer_pubkey_hex
    )


def offer_summary(store: IdentityStore, envelope: dict) -> dict:
    """Who answered and which devices joining would bring, for the user."""
    signed = SignedRoster.model_validate(envelope["roster"])
    body = signed.body
    signer = keys.decode_public_key_hex(signed.signer_pubkey_hex)
    by = body.device(signer)
    me = store.device.public_hex
    return {
        "by": by.name if by else keys.fingerprint(signer),
        "devices": [d.name for d in body.devices if d.device_key != me],
    }


class RejoinInbox:
    """The old devices' side: requests seen, and answers still to deliver."""

    def __init__(self, dismissed_path: Path) -> None:
        self._dismissed_path = dismissed_path
        # Answers outlive a restart: once linked, the computer's request no
        # longer passes ``check_request``, so the answer could not be rebuilt.
        self._answers_path = dismissed_path.with_name(
            dismissed_path.stem + ".answers.json"
        )
        self._requests: dict[str, RejoinRequest] = {}
        # Where each request was seen on the LAN, to answer it there too.
        self._bases: dict[str, str] = {}
        self._answers: dict[str, dict] = self._load_answers()
        self._lock = threading.Lock()

    def _load_answers(self) -> dict[str, dict]:
        try:
            data = json.loads(self._answers_path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        answers = {}
        for key, entry in data.items():
            try:
                answers[key] = {**entry, "request": _from_raw(entry["request"])}
            except (KeyError, TypeError, ValueError):
                continue
        return answers

    def _save_answers(self) -> None:
        data = {
            key: {**entry, "request": _raw(entry["request"])}
            for key, entry in self._answers.items()
        }
        self._answers_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._answers_path.write_text(json.dumps(data), "utf-8")

    def _dismissed(self) -> set[str]:
        try:
            data = json.loads(self._dismissed_path.read_text("utf-8"))
        except (OSError, ValueError):
            return set()
        return {str(k) for k in data} if isinstance(data, list) else set()

    def add(self, request: RejoinRequest, base: str | None = None) -> bool:
        """Note a request; True when it is new to the user."""
        if request.device_key in self._dismissed():
            return False
        with self._lock:
            new = request.device_key not in self._requests
            self._requests[request.device_key] = request
            if base:
                self._bases[request.device_key] = base
        if new:
            logger.info("A restored computer asks to rejoin: {}", request.name)
        return new

    def requests(self) -> list[dict]:
        with self._lock:
            return [r.summary() for r in self._requests.values()]

    def dismiss(self, device_key: str) -> None:
        with self._lock:
            self._requests.pop(device_key, None)
            self._bases.pop(device_key, None)
        dismissed = self._dismissed() | {device_key}
        self._dismissed_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._dismissed_path.write_text(json.dumps(sorted(dismissed)), "utf-8")

    def accept(self, store: IdentityStore, device_key: str) -> RejoinRequest:
        """Link the restored computer and seal our roster to it."""
        from suzent.identity.sync import roster_envelope

        with self._lock:
            request = self._requests.get(device_key)
        if request is None:
            raise RejoinError("That computer is no longer asking to rejoin")
        # The roster may have changed since the request was seen.
        request = check_request(store, _raw(request))
        store.link(request.device_key, request.name, "full", True, None, request.pq)
        envelope = roster_envelope(store)
        if envelope is None:
            raise RejoinError("This device has no roster to share")
        with self._lock:
            self._requests.pop(device_key, None)
            self._answers[device_key] = {
                "request": request,
                "answer": seal_answer(request, envelope),
                "at": time.time(),
            }
            self._save_answers()
        logger.info("Linked the restored computer {}", request.name)
        return request

    def pending_answers(self) -> list[tuple[RejoinRequest, dict, str | None]]:
        now = time.time()
        with self._lock:
            for key in [
                k for k, a in self._answers.items() if now - a["at"] > ANSWER_LIFETIME
            ]:
                self._answers.pop(key, None)
                self._save_answers()
            return [
                (a["request"], a["answer"], self._bases.get(k))
                for k, a in self._answers.items()
            ]


def _raw(request: RejoinRequest) -> dict:
    return {
        "roster": request.roster,
        "x25519": request.x25519.hex(),
        "kem": hybrid.encode(request.kem),
        "sig": request.sig,
        "pq": request.pq,
        "device_key": request.device_key,
        "name": request.name,
    }


def _from_raw(raw: dict) -> RejoinRequest:
    """A request checked before it was saved; not checked again."""
    return RejoinRequest(
        device_key=str(raw["device_key"]),
        name=str(raw["name"]),
        x25519=bytes.fromhex(raw["x25519"]),
        kem=hybrid.decode(raw["kem"], hybrid.KEM_PUBLIC_BYTES),
        pq=raw.get("pq"),
        roster=raw["roster"],
        sig=str(raw["sig"]),
    )


class Rejoin:
    """Runs both sides during each roster sync."""

    def __init__(
        self, store: IdentityStore, state: RejoinState, inbox: RejoinInbox
    ) -> None:
        self.store = store
        self.state = state
        self.inbox = inbox
        # Until the user agrees here, an ordinary roster swap must not pull
        # this computer into another device list either.
        store.hold_newcomers(state.active)

    async def tick(
        self,
        client: httpx.AsyncClient,
        relay: RelayEndpoint | None,
        bases: Iterable[str],
    ) -> None:
        bases = list(bases)
        if self.state.active():
            await self._ask(client, relay)
        else:
            await self._look(client, relay, bases)
            await self._answer(client, relay)

    async def _ask(
        self, client: httpx.AsyncClient, relay: RelayEndpoint | None
    ) -> None:
        if relay is None or self.state.offer() is not None:
            return
        signed = self.store.roster()
        request = await asyncio.to_thread(self.state.request, self.store)
        if signed is None or request is None:
            return
        user_key = signed.body.user_key
        try:
            await _put(client, relay, user_key, b"request", request)
            answer = await _get(
                client,
                relay,
                user_key,
                b"answer/" + self.store.device.public_hex.encode(),
            )
        except httpx.HTTPError as exc:
            logger.debug("Could not reach the relay to rejoin: {}", exc)
            return
        if answer is not None:
            self.take_answer(answer)

    def take_answer(self, answer: object) -> bool:
        """Keep an answer for the user to decide on; False if it does not hold."""
        try:
            envelope = self.state.open_answer(self.store, answer)
        except RejoinError as exc:
            logger.debug("Ignored an answer to rejoin: {}", exc)
            return False
        if self.state.declined(envelope):
            return False
        if self.state.offer() is None:
            self.state.keep_offer(envelope)
            logger.info("Another device offered to take this computer back")
        return True

    def accept_offer(self) -> None:
        """Take the offered list: this computer is back with the other devices."""
        from suzent.identity.sync import learn_pq_keys

        envelope = self.state.offer()
        if envelope is None:
            raise RejoinError("No other device has answered yet")
        signed = SignedRoster.model_validate(envelope["roster"])
        copy = envelope.get("copy")
        self.store.rejoin(
            signed, SignedRoster.model_validate(copy) if copy is not None else None
        )
        learn_pq_keys(self.store, envelope.get("pq_keys"))
        self.state.stop()

    def status(self) -> dict | None:
        """For the identity page: waiting, or an offer to decide on."""
        if not self.state.active():
            return None
        offer = self.state.offer()
        try:
            summary = offer_summary(self.store, offer) if offer else None
        except (ValueError, KeyError):
            summary = None
        return {"offer": summary}

    async def _look(
        self,
        client: httpx.AsyncClient,
        relay: RelayEndpoint | None,
        bases: list[str],
    ) -> None:
        signed = self.store.roster()
        if signed is None:
            return
        found: list[tuple[object, str | None]] = []
        if relay is not None:
            try:
                data = await _get(client, relay, signed.body.user_key, b"request")
            except httpx.HTTPError:
                data = None
            if data is not None:
                found.append((data, None))
        for base in bases:
            try:
                response = await client.get(f"{base}/identity/rejoin")
            except httpx.HTTPError:
                continue
            if response.status_code == 200 and len(response.content) <= MAX_REJOIN:
                try:
                    found.append((response.json(), base))
                except ValueError:
                    continue
        for data, base in found:
            try:
                request = await asyncio.to_thread(check_request, self.store, data)
            except RejoinError as exc:
                logger.debug("Ignored a rejoin request: {}", exc)
                continue
            self.inbox.add(request, base)

    async def _answer(
        self, client: httpx.AsyncClient, relay: RelayEndpoint | None
    ) -> None:
        signed = self.store.roster()
        if signed is None:
            return
        for request, answer, base in self.inbox.pending_answers():
            if base is not None:
                try:
                    response = await client.post(
                        f"{base}/identity/rejoin/answer", json=answer
                    )
                    if response.status_code == 200:
                        logger.info("Answered {} on the LAN", request.name)
                except httpx.HTTPError:
                    pass
            if relay is not None:
                try:
                    await _put(
                        client,
                        relay,
                        signed.body.user_key,
                        b"answer/" + request.device_key.encode(),
                        answer,
                    )
                except httpx.HTTPError as exc:
                    logger.debug("Could not leave the rejoin answer: {}", exc)


async def _get(
    client: httpx.AsyncClient, relay: RelayEndpoint, user_key: str, what: bytes
) -> dict | None:
    box, seal_key = _box_id(user_key, what)
    base, key = relay
    headers = {"authorization": f"Bearer {key}"} if key else {}
    response = await client.get(f"{base}/{box}", headers=headers)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    if len(response.content) > MAX_REJOIN:
        return None
    try:
        data = json.loads(_open(seal_key, box.encode(), response.content))
    except (PairingError, ValueError):
        return None
    return data if isinstance(data, dict) else None


async def _put(
    client: httpx.AsyncClient,
    relay: RelayEndpoint,
    user_key: str,
    what: bytes,
    data: dict,
) -> None:
    box, seal_key = _box_id(user_key, what)
    base, key = relay
    headers = {"authorization": f"Bearer {key}"} if key else {}
    sealed = _seal(seal_key, box.encode(), json.dumps(data).encode())
    response = await client.put(f"{base}/{box}", content=sealed, headers=headers)
    response.raise_for_status()


_rejoin: Rejoin | None = None


def get_rejoin() -> Rejoin:
    global _rejoin
    if _rejoin is None:
        from suzent.identity.store import get_identity_store

        _rejoin = Rejoin(
            get_identity_store(),
            RejoinState(USER_CONFIG_DIR / "identity.rejoin.json"),
            RejoinInbox(USER_CONFIG_DIR / "identity.rejoin-dismissed.json"),
        )
    return _rejoin
