"""Running a pairing: one device adds another to the identity.

``AddDevice`` runs on a device already in the roster. It opens a mailbox here
on this server, on the user's relay when there is one, and on enoxian's public
pairing server, shows the code, waits for the new device's offer, and once the
user has compared the confirmation number and picked a preset, signs the new
key into the roster and sends back the chain and the roster. The public
mailbox is what lets ``enox link`` with the four words find this computer.

``JoinIdentity`` runs on a device with no identity yet. It looks for the
mailbox on the addresses it was given or found on the network, sends its own
device key, and once the user confirms, adopts the roster it receives.

Each side keeps one session at a time; the UI polls ``state()``.
"""

from __future__ import annotations

import asyncio
import os
import time
import traceback
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey

from suzent.identity import hybrid, keys
from suzent.identity.chain import verify_chain
from suzent.identity.device import default_device_name, renew_device_identity
from suzent.identity.mailbox import MailboxStore, Slot, get_mailbox_store
from suzent.identity.nearby import JoinAnnouncer, Joiner, unique
from suzent.identity.pairing import (
    SESSION_TIMEOUT_SECS,
    VERSION,
    Agreed,
    Code,
    LinkPayload,
    Offer,
    PairingError,
    Session,
    check_commitment,
    check_kem_commitment,
    commitment,
    kem_commitment,
)
from suzent.identity.roster import Preset, SignedRoster
from suzent.identity.store import IdentityStore, get_identity_store
from suzent.logger import get_logger

logger = get_logger(__name__)

POLL_INTERVAL = 0.7
RELAY_TIMEOUT = 10
MAX_REPLY = 256 * 1024
# Waiting to be picked from the nearby list can take a while.
NEARBY_TIMEOUT_SECS = 600
MAX_NEARBY_EXCHANGES = 8
# enoxian's pairing server, where ``enox link`` meets by default. It only
# relays sealed bytes, but it is not the user's own, so it is used only when
# the user turns it on for one pairing. SUZENT_PUBLIC_MAILBOX names another
# address, or off to never use one.
PUBLIC_MAILBOX = "https://relay.enoxian.com/pair"
# The same mailboxes on the server's plain HTTP port, for a server not yet
# serving them over HTTPS.
PUBLIC_MAILBOX_HTTP = "http://relay.enoxian.com:36521/pair"


def public_mailboxes() -> list[str]:
    """The public pairing server's addresses, best first, for when the user
    turns it on."""
    configured = os.environ.get("SUZENT_PUBLIC_MAILBOX")
    if configured is None:
        return [PUBLIC_MAILBOX, PUBLIC_MAILBOX_HTTP]
    value = configured.strip()
    if value.lower() in ("", "0", "off"):
        return []
    return [value.rstrip("/")]


class Announcer(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...


type Status = Literal["waiting", "confirm", "sending", "done", "failed", "cancelled"]


@dataclass
class _Run:
    status: Status = "waiting"
    expires_at: float = field(
        default_factory=lambda: time.time() + SESSION_TIMEOUT_SECS
    )
    error: str | None = None
    task: asyncio.Task | None = None

    def fail(self, message: str) -> None:
        if self.status not in ("done", "cancelled"):
            self.status = "failed"
            self.error = message

    def cancel(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
        if self.status not in ("done", "failed"):
            self.status = "cancelled"


async def _guard(run: _Run, work: Awaitable[None]) -> None:
    try:
        await asyncio.wait_for(work, timeout=max(run.expires_at - time.time(), 1))
    except asyncio.CancelledError:
        raise
    except TimeoutError:
        run.fail("The code expired. Start again for a new one.")
    except PairingError as exc:
        run.fail(str(exc))
    except Exception:
        logger.error("Pairing failed: {}", traceback.format_exc())
        run.fail("Pairing failed")


class _RelayRefused(PairingError):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class _RelayDrop:
    """The same mailbox on the user's relay, for a device on another network."""

    def __init__(
        self, base: str, key: str | None, mailbox_id: str, client: httpx.AsyncClient
    ) -> None:
        self.base = base
        self._url = f"{base}/{mailbox_id}"
        self._headers = {"authorization": f"Bearer {key}"} if key else {}
        self._client = client

    async def put(self, slot: Slot, body: bytes) -> None:
        try:
            response = await self._client.post(
                f"{self._url}/{slot}", content=body, headers=self._headers
            )
        except httpx.HTTPError as exc:
            raise _RelayRefused("unreachable", "Could not reach your relay") from exc
        match response.status_code:
            case 201:
                return
            case 409 if slot == Slot.REPLY:
                # An earlier attempt got through but its answer was lost.
                return
            case 401:
                raise _RelayRefused("key", "Your relay refused the registration key")
            case 404 if slot == Slot.HELLO:
                raise _RelayRefused("old", "Your relay is too old for pairing")
            case status:
                raise _RelayRefused("refused", f"Your relay refused ({status})")

    async def get(self, slot: Slot) -> bytes | None:
        try:
            response = await self._client.get(f"{self._url}/{slot}")
        except httpx.HTTPError:
            return None
        if response.status_code != 200 or len(response.content) > MAX_REPLY:
            return None
        return response.content


class AddDevice(_Run):
    """The existing device's side."""

    def __init__(
        self,
        store: IdentityStore,
        mailbox: MailboxStore,
        relay: tuple[str, str | None] | None = None,
        client: httpx.AsyncClient | None = None,
        nearby: Joiner | None = None,
        public: bool = False,
    ) -> None:
        super().__init__()
        signed = store.roster()
        if signed is None:
            raise PairingError("Create your identity before adding devices")
        me = signed.body.device(store.device.public_hex)
        if me is None or not me.can_link:
            raise PairingError("This device may not add devices")
        self._store = store
        self._mailbox = mailbox
        # A nearby computer brought its own code and committed to its key.
        self.nearby = nearby
        self.code = Code.from_hex(nearby.code) if nearby else Code.generate()
        self._session = Session(self.code)
        self._agreed: Agreed | None = None
        self.offer: Offer | None = None
        self._decided = asyncio.Event()
        self._choice: tuple[str, Preset] | None = None
        mailbox.put(self.code.mailbox_id, Slot.HELLO, self._session.public)
        self._relay: _RelayDrop | None = None
        # "off", "opening", "ready" or "failed", for the UI.
        self.relay_status = "off"
        # A stable reason for the UI to translate: unreachable, key, old, refused.
        self.relay_error: str | None = None
        if relay is not None:
            self._relay = _RelayDrop(
                *relay,
                self.code.mailbox_id,
                client or httpx.AsyncClient(timeout=RELAY_TIMEOUT, trust_env=False),
            )
            self.relay_status = "opening"
        self._public: _RelayDrop | None = None
        self._public_fallbacks: list[_RelayDrop] = []
        if public and not nearby and (addresses := public_mailboxes()):
            drops = [
                _RelayDrop(
                    address,
                    None,
                    self.code.mailbox_id,
                    client or httpx.AsyncClient(timeout=RELAY_TIMEOUT, trust_env=False),
                )
                for address in addresses
            ]
            self._public, self._public_fallbacks = drops[0], drops[1:]
        self.task = asyncio.create_task(_guard(self, self._run()))

    async def _open_public(self) -> bool:
        for drop in [self._public, *self._public_fallbacks]:
            try:
                await drop.put(Slot.HELLO, self._session.public)
            except _RelayRefused as exc:
                logger.debug(
                    "Public pairing mailbox {} unavailable: {}", drop.base, exc
                )
                continue
            self._public = drop
            return True
        return False

    async def _open_relay(self) -> None:
        try:
            await self._relay.put(Slot.HELLO, self._session.public)
        except _RelayRefused as exc:
            logger.warning("Pairing over the relay is unavailable: {}", exc)
            self.relay_status, self.relay_error = "failed", exc.reason
            self._relay = None
        else:
            self.relay_status = "ready"

    async def _offer(self) -> tuple[bytes, _RelayDrop | None]:
        opening = asyncio.create_task(self._open_relay()) if self._relay else None
        public = asyncio.create_task(self._open_public()) if self._public else None
        try:
            while True:
                if sealed := self._mailbox.get(self.code.mailbox_id, Slot.OFFER):
                    return sealed, None
                relay = self._relay if self.relay_status == "ready" else None
                if relay and (sealed := await relay.get(Slot.OFFER)):
                    return sealed, relay
                if (
                    public
                    and public.done()
                    and public.result()
                    and (sealed := await self._public.get(Slot.OFFER))
                ):
                    return sealed, self._public
                await asyncio.sleep(POLL_INTERVAL)
        finally:
            for task in (opening, public):
                if task and not task.done():
                    task.cancel()

    async def _run(self) -> None:
        sealed, via = await self._offer()
        offer = self.code.open_offer(sealed)
        if self.nearby:
            check_commitment(offer, self.nearby.commit)
            if self.nearby.kem_commit:
                check_kem_commitment(offer, self.nearby.kem_commit)
        agreed = self._session.agree(
            bytes.fromhex(offer.ephemeral_pubkey), is_source=True
        )
        agreed.check_device_proof(offer)
        agreed = agreed.accept_kem(offer)
        device_key = keys.decode_public_key_hex(offer.device_pubkey_hex)
        if device_key == self._store.device.public_hex:
            raise PairingError("That is this device")
        if device_key in signed_revoked(self._store):
            raise PairingError(
                "That device was removed before. Update Suzent on it and start "
                "joining again."
            )
        self._agreed = agreed
        self.offer = offer.model_copy(update={"device_pubkey_hex": device_key})
        self.status = "confirm"
        await self._decided.wait()
        if self._choice is None:
            raise PairingError("Cancelled on this device")
        self.status = "sending"
        name, preset = self._choice
        signed = await asyncio.to_thread(
            self._store.link,
            device_key,
            name,
            preset,
            preset == "full",
            pq_announcement=self.offer.pq,
        )
        member = signed.body.device(device_key)
        compat = self._store.compat_roster() if signed.body.is_v2 else signed
        payload = LinkPayload(
            version=VERSION,
            transcript_hash=self._agreed.transcript_hash,
            user_handle=signed.body.profile.name,
            user_pubkey_hex=signed.body.user_key,
            attestation_chain=[link.classical() for link in member.chain],
            roster=compat.model_dump(mode="json") if compat else None,
            roster_v2=signed.model_dump(mode="json") if signed.body.is_v2 else None,
        )
        sealed = self._agreed.seal_payload(payload)
        if via is None:
            self._mailbox.put(self.code.mailbox_id, Slot.REPLY, sealed)
        else:
            await self._deliver(via, sealed)
        logger.info("Added device {} to the identity", keys.fingerprint(device_key))
        self.status = "done"

    async def _deliver(self, via: _RelayDrop, sealed: bytes) -> None:
        # The device is already in the roster, so keep trying until the code
        # expires rather than leave the new device without its identity.
        while True:
            try:
                await via.put(Slot.REPLY, sealed)
                return
            except _RelayRefused as exc:
                if exc.reason == "key":
                    raise
                logger.debug("Retrying the pairing reply over the relay: {}", exc)
                await asyncio.sleep(POLL_INTERVAL)

    def approve(self, name: str, preset: Preset) -> None:
        if self.status != "confirm":
            raise PairingError("Nothing is waiting for approval")
        self._choice = (name.strip()[:64] or self.offer.device_label[:64], preset)
        self._decided.set()

    def reject(self) -> None:
        self._decided.set()

    def state(self) -> dict[str, Any]:
        state: dict[str, Any] = {
            "status": self.status,
            "expires_at": self.expires_at,
            "error": self.error,
            "code": self.code.display()
            if self.status == "waiting" and not self.nearby
            else None,
            "nearby": self.nearby.name if self.nearby else None,
            "relay": self._relay.base.removesuffix("/pair")
            if self._relay and self.relay_status == "ready"
            else None,
            "relay_status": self.relay_status,
            "relay_error": self.relay_error,
            "public_mailbox": self._public.base if self._public else None,
        }
        if self.offer and self._agreed:
            state.update(
                confirmation=self._agreed.confirmation_number,
                device_label=self.offer.device_label,
                device_fingerprint=keys.fingerprint(self.offer.device_pubkey_hex),
            )
        return state


class JoinIdentity(_Run):
    """The new device's side."""

    def __init__(
        self,
        store: IdentityStore,
        code: Code | None,
        bases: Callable[[], Awaitable[Iterable[str]]],
        client: httpx.AsyncClient | None = None,
        label: str | None = None,
        announcer: Callable[[str, Code, str, str | None], Announcer] = JoinAnnouncer,
    ) -> None:
        """With ``code`` None, wait to be picked from the nearby list instead."""
        super().__init__()
        if store.roster() is not None:
            raise PairingError("This device already belongs to an identity")
        self._store = store
        self.nearby = code is None
        self.code = code or Code.generate()
        self._session = Session(self.code, kem=MLKEM768PrivateKey.generate())
        self._bases = bases
        # No ambient credentials: a pairing server never sees a token.
        self._client = client or httpx.AsyncClient(timeout=5, trust_env=False)
        self._label = (label or default_device_name())[:100]
        self.commit = commitment(self._session.public)
        self._announcer: Announcer | None = None
        if self.nearby:
            self.expires_at = time.time() + NEARBY_TIMEOUT_SECS
            self._announcer = announcer(
                self._label,
                self.code,
                self.commit,
                kem_commitment(self._session.kem_public or b""),
            )
        self._agreed: Agreed | None = None
        self._confirmed = asyncio.Event()
        self._accepted = False
        self.found: str | None = None
        # Names of the computers behind the addresses searched, to say who is
        # asking; the confirmation number is what proves it.
        self.base_names: dict[str, str] = {}
        self.task = asyncio.create_task(_guard(self, self._run()))

    async def _get(self, base: str, slot: Slot) -> bytes | None:
        try:
            response = await self._client.get(f"{base}/{self.code.mailbox_id}/{slot}")
        except httpx.HTTPError:
            return None
        if response.status_code != 200 or len(response.content) > MAX_REPLY:
            return None
        return response.content

    async def _put(self, base: str, slot: Slot, body: bytes) -> None:
        try:
            response = await self._client.post(
                f"{base}/{self.code.mailbox_id}/{slot}", content=body
            )
        except httpx.HTTPError:
            raise PairingError("Lost the other device") from None
        if response.status_code == 409:
            raise PairingError(
                "That code is already in use. Start again for a new one."
            )
        if response.status_code >= 300:
            raise PairingError(f"The other device refused ({response.status_code})")

    async def _find(self) -> tuple[str, bytes]:
        bases: list[str] = []
        refreshed = 0.0
        while True:
            if time.monotonic() - refreshed > 10:
                bases = list(dict.fromkeys(await self._bases()))
                refreshed = time.monotonic()
            if bases:
                hits = await asyncio.gather(*(self._get(b, Slot.HELLO) for b in bases))
                for base, hello in zip(bases, hits):
                    if hello is not None:
                        return base, hello
            await asyncio.sleep(POLL_INTERVAL)

    async def _run(self) -> None:
        if self._announcer is None:
            return await self._pair()
        try:
            await asyncio.to_thread(self._announcer.start)
            await self._pair()
        finally:
            await asyncio.to_thread(self._announcer.stop)

    async def _pair(self) -> None:
        base, hello = await self._find()
        self.found = base
        self._agreed = self._session.agree(hello, is_source=False)
        device_key = self._store.device.public_hex
        kem = hybrid.encode(self._session.kem_public or b"")
        offer = Offer(
            version=VERSION,
            session_id=self.code.session_id,
            ephemeral_pubkey=self._session.public.hex(),
            device_pubkey_hex=device_key,
            device_label=self._label,
            device_proof=self._agreed.device_proof(device_key),
            kem=kem,
            kem_proof=self._agreed.kem_proof(kem),
            pq=self._store.pq_announcement(),
        )
        await self._put(base, Slot.OFFER, self.code.seal_offer(offer))
        # The user approves on the other device, which decides who joins.
        # Here the number is only shown, with a way out if it differs.
        self.status = "confirm"
        while (sealed := await self._get(base, Slot.REPLY)) is None:
            if self._confirmed.is_set() and not self._accepted:
                raise PairingError("Cancelled on this device")
            await asyncio.sleep(POLL_INTERVAL)
        if self.nearby:
            # Anyone on the network could have picked this computer, so the
            # user confirms the number here too before it joins.
            await self._confirmed.wait()
        if self._confirmed.is_set() and not self._accepted:
            raise PairingError("Cancelled on this device")
        payload = self._agreed.open_payload(sealed)
        await asyncio.to_thread(self._adopt, payload)
        self.status = "done"

    def _adopt(self, payload: LinkPayload) -> None:
        if payload.roster_v2 is not None:
            signed = SignedRoster.model_validate(payload.roster_v2)
            copy = (
                SignedRoster.model_validate(payload.roster)
                if payload.roster is not None
                else None
            )
        elif payload.roster is not None:
            signed, copy = SignedRoster.model_validate(payload.roster), None
        else:
            raise PairingError("The other device sent no Suzent identity")
        if payload.user_pubkey_hex is None:
            raise PairingError("The other device sent no Suzent identity")
        me = self._store.device.public_hex
        if signed.body.user_key != keys.decode_public_key_hex(payload.user_pubkey_hex):
            raise PairingError("The other device sent a mismatched identity")
        member = signed.body.device(me)
        if member is None or not verify_chain(
            signed.body.user_key, me, payload.attestation_chain, signed.body.revoked
        ):
            raise PairingError("The other device did not vouch for this one")
        self._store.accept(signed, copy)
        logger.info("Joined identity {}", keys.fingerprint(signed.body.user_key))

    def confirm(self, accepted: bool) -> None:
        if self.status != "confirm":
            raise PairingError("Nothing is waiting for confirmation")
        self._accepted = accepted
        self._confirmed.set()

    def state(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "expires_at": self.expires_at,
            "error": self.error,
            "confirmation": self._agreed.confirmation_number
            if self._agreed and self.status in ("confirm", "sending")
            else None,
            "device_label": self._label,
            "adder": self.base_names.get(self.found) if self.found else None,
            "nearby": self.nearby,
            "confirmed": self._confirmed.is_set(),
        }


def signed_revoked(store: IdentityStore) -> set[str]:
    signed = store.roster()
    return set(signed.body.revoked) if signed else set()


class LinkManager:
    """At most one running add and one running join on this device."""

    def __init__(self) -> None:
        self.adding: AddDevice | None = None
        self.joining: JoinIdentity | None = None
        # A key exchange already running with each computer seen nearby, so
        # the list shows its number and picking it is the approval.
        self._exchanges: dict[str, AddDevice] = {}

    def seen_nearby(self, joiners: Iterable[Joiner]) -> list[tuple[Joiner, AddDevice]]:
        self._exchanges = {
            k: run
            for k, run in self._exchanges.items()
            if run is self.adding or run.status in ("waiting", "confirm")
        }
        shown = []
        for joiner in unique(joiners):
            run = self._exchanges.get(joiner.id)
            if run is None:
                if len(self._exchanges) >= MAX_NEARBY_EXCHANGES:
                    continue
                run = AddDevice(
                    get_identity_store(), get_mailbox_store(), nearby=joiner
                )
                self._exchanges[joiner.id] = run
            shown.append((joiner, run))
        return shown

    def stop_nearby(self) -> None:
        for run in self._exchanges.values():
            if run is not self.adding:
                run.cancel()
        self._exchanges = {}

    def start_add(
        self,
        relay: tuple[str, str | None] | None = None,
        nearby_id: str | None = None,
        public: bool = False,
    ) -> AddDevice:
        if nearby_id is not None:
            run = self._exchanges.get(nearby_id)
            if run is None or run.status not in ("waiting", "confirm"):
                raise PairingError("That computer is no longer waiting nearby")
            if self.adding and self.adding is not run:
                self.adding.cancel()
            self.adding = run
            return run
        if self.adding:
            self.adding.cancel()
        self.adding = AddDevice(
            get_identity_store(), get_mailbox_store(), relay, public=public
        )
        return self.adding

    def start_join(
        self,
        words: str,
        bases: Callable[[], Awaitable[Iterable[str]]],
        label: str | None = None,
    ) -> JoinIdentity:
        """Join with the four words, or with none wait to be picked nearby."""
        code = Code.parse(words) if words.strip() else None
        if self.joining:
            self.joining.cancel()
        store = get_identity_store()
        if store.roster() is None:
            # A key that was removed from the roster can never come back.
            store.renew_device_key(renew_device_identity)
        self.joining = JoinIdentity(store, code, bases, label=label)
        return self.joining


_manager = LinkManager()


def get_link_manager() -> LinkManager:
    return _manager
