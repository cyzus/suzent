"""Running a pairing: one device adds another to the identity.

``AddDevice`` runs on a device already in the roster. It opens a mailbox here
on this server, shows the code, waits for the new device's offer, and once the
user has compared the confirmation number and picked a preset, signs the new
key into the roster and sends back the chain and the roster.

``JoinIdentity`` runs on a device with no identity yet. It looks for the
mailbox on the addresses it was given or found on the network, sends its own
device key, and once the user confirms, adopts the roster it receives.

Each side keeps one session at a time; the UI polls ``state()``.
"""

from __future__ import annotations

import asyncio
import socket
import time
import traceback
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from suzent.identity import keys
from suzent.identity.chain import verify_chain
from suzent.identity.mailbox import MailboxStore, Slot, get_mailbox_store
from suzent.identity.pairing import (
    SESSION_TIMEOUT_SECS,
    VERSION,
    Agreed,
    Code,
    LinkPayload,
    Offer,
    PairingError,
    Session,
)
from suzent.identity.roster import Preset, SignedRoster
from suzent.identity.store import IdentityStore, get_identity_store
from suzent.logger import get_logger

logger = get_logger(__name__)

POLL_INTERVAL = 0.7
MAX_REPLY = 256 * 1024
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


class AddDevice(_Run):
    """The existing device's side."""

    def __init__(self, store: IdentityStore, mailbox: MailboxStore) -> None:
        super().__init__()
        signed = store.roster()
        if signed is None:
            raise PairingError("Create your identity before adding devices")
        me = signed.body.device(store.device.public_hex)
        if me is None or not me.can_link:
            raise PairingError("This device may not add devices")
        self._store = store
        self._mailbox = mailbox
        self.code = Code.generate()
        self._session = Session(self.code)
        self._agreed: Agreed | None = None
        self.offer: Offer | None = None
        self._decided = asyncio.Event()
        self._choice: tuple[str, Preset] | None = None
        mailbox.put(self.code.mailbox_id, Slot.HELLO, self._session.public)
        self.task = asyncio.create_task(_guard(self, self._run()))

    async def _run(self) -> None:
        while (sealed := self._mailbox.get(self.code.mailbox_id, Slot.OFFER)) is None:
            await asyncio.sleep(POLL_INTERVAL)
        offer = self.code.open_offer(sealed)
        agreed = self._session.agree(
            bytes.fromhex(offer.ephemeral_pubkey), is_source=True
        )
        agreed.check_device_proof(offer)
        device_key = keys.decode_public_key_hex(offer.device_pubkey_hex)
        roster = self._store.roster()
        if roster and roster.body.device(device_key) is not None:
            raise PairingError("That device is already one of yours")
        self._agreed = agreed
        self.offer = offer.model_copy(update={"device_pubkey_hex": device_key})
        self.status = "confirm"
        await self._decided.wait()
        if self._choice is None:
            raise PairingError("Cancelled on this device")
        self.status = "sending"
        name, preset = self._choice
        signed = await asyncio.to_thread(
            self._store.link, device_key, name, preset, preset == "full"
        )
        member = signed.body.device(device_key)
        payload = LinkPayload(
            version=VERSION,
            transcript_hash=self._agreed.transcript_hash,
            user_handle=signed.body.profile.name,
            user_pubkey_hex=signed.body.user_key,
            attestation_chain=member.chain,
            roster=signed.model_dump(mode="json"),
        )
        self._mailbox.put(
            self.code.mailbox_id, Slot.REPLY, self._agreed.seal_payload(payload)
        )
        logger.info("Added device {} to the identity", keys.fingerprint(device_key))
        self.status = "done"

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
            "code": self.code.display() if self.status == "waiting" else None,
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
        code: Code,
        bases: Callable[[], Awaitable[Iterable[str]]],
        client: httpx.AsyncClient | None = None,
        label: str | None = None,
    ) -> None:
        super().__init__()
        if store.roster() is not None:
            raise PairingError("This device already belongs to an identity")
        self._store = store
        self.code = code
        self._session = Session(code)
        self._bases = bases
        # No ambient credentials: a pairing server never sees a token.
        self._client = client or httpx.AsyncClient(timeout=5, trust_env=False)
        self._label = (label or socket.gethostname() or "Computer")[:100]
        self._agreed: Agreed | None = None
        self._confirmed = asyncio.Event()
        self._accepted = False
        self.found: str | None = None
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
        base, hello = await self._find()
        self.found = base
        self._agreed = self._session.agree(hello, is_source=False)
        device_key = self._store.device.public_hex
        offer = Offer(
            version=VERSION,
            session_id=self.code.session_id,
            ephemeral_pubkey=self._session.public.hex(),
            device_pubkey_hex=device_key,
            device_label=self._label,
            device_proof=self._agreed.device_proof(device_key),
        )
        await self._put(base, Slot.OFFER, self.code.seal_offer(offer))
        self.status = "confirm"
        await self._confirmed.wait()
        if not self._accepted:
            raise PairingError("Cancelled on this device")
        self.status = "sending"
        while (sealed := await self._get(base, Slot.REPLY)) is None:
            await asyncio.sleep(POLL_INTERVAL)
        payload = self._agreed.open_payload(sealed)
        await asyncio.to_thread(self._adopt, payload)
        self.status = "done"

    def _adopt(self, payload: LinkPayload) -> None:
        if payload.roster is None or payload.user_pubkey_hex is None:
            raise PairingError("The other device sent no Suzent identity")
        signed = SignedRoster.model_validate(payload.roster)
        me = self._store.device.public_hex
        if signed.body.user_key != keys.decode_public_key_hex(payload.user_pubkey_hex):
            raise PairingError("The other device sent a mismatched identity")
        member = signed.body.device(me)
        if member is None or not verify_chain(
            signed.body.user_key, me, payload.attestation_chain, signed.body.revoked
        ):
            raise PairingError("The other device did not vouch for this one")
        self._store.accept(signed)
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
        }


class LinkManager:
    """At most one running add and one running join on this device."""

    def __init__(self) -> None:
        self.adding: AddDevice | None = None
        self.joining: JoinIdentity | None = None

    def start_add(self) -> AddDevice:
        if self.adding:
            self.adding.cancel()
        self.adding = AddDevice(get_identity_store(), get_mailbox_store())
        return self.adding

    def start_join(
        self,
        words: str,
        bases: Callable[[], Awaitable[Iterable[str]]],
        label: str | None = None,
    ) -> JoinIdentity:
        code = Code.parse(words)
        if self.joining:
            self.joining.cancel()
        self.joining = JoinIdentity(get_identity_store(), code, bases, label=label)
        return self.joining


_manager = LinkManager()


def get_link_manager() -> LinkManager:
    return _manager
