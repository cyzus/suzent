"""Keeping the roster the same on all of the user's devices.

When the roster changes here, and every few minutes, this device looks for
its other devices on the LAN and Tailscale and swaps rosters with each one:
it sends its own and takes back theirs. ``IdentityStore.receive`` decides what
to keep, so a roster from anyone is safe to take in; what this side guards is
who it sends its roster to. Before sending, it asks the other side to sign a
fresh nonce with its device key, and sends only to devices in the roster.

Devices that never share a network meet in a box on the user's relay instead
(``RelayBox``): one per identity, at an id derived from the roster's
``sync_key`` and sealed with a key derived from it, so the relay sees neither
the roster nor whose it is. Each device reads the box, takes in what it finds,
and writes its own roster back when that says more.
"""

from __future__ import annotations

import asyncio
import os
import traceback
from collections.abc import Awaitable, Callable, Iterable

import httpx

from suzent.identity import keys
from suzent.identity.pairing import PairingError, _hkdf, _open, _seal
from suzent.identity.roster import RosterError, SignedRoster, same_content
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

HELLO_DOMAIN = b"suzent-roster-hello-v1"
SYNC_INTERVAL = 300
MAX_ROSTER = 256 * 1024

type Peers = Callable[[], Awaitable[Iterable[str]]]
# Called with a peer's address and device key after a swap with it.
type AfterSwap = Callable[[str, str], Awaitable[None]]
# The relay's roster boxes and its key, or None without a relay.
type RelayEndpoint = Callable[[], tuple[str, str | None] | None]
# Called with the relay's boxes and key after the roster box was synced.
type AfterRelay = Callable[[tuple[str, str | None]], Awaitable[None]]

BOX_ID_INFO = b"suzent-roster-box-v1/id"
BOX_SEAL_INFO = b"suzent-roster-box-v1/seal"


def hello_message(nonce: str) -> bytes:
    return keys.framed(HELLO_DOMAIN, nonce.encode())


class RelayBox:
    """The identity's roster box on the user's relay."""

    def __init__(
        self, base: str, key: str | None, sync_key: str, client: httpx.AsyncClient
    ) -> None:
        secret = bytes.fromhex(sync_key)
        self.id = _hkdf(None, secret, BOX_ID_INFO).hex()
        self._seal_key = _hkdf(None, secret, BOX_SEAL_INFO)
        self._url = f"{base}/{self.id}"
        self._headers = {"authorization": f"Bearer {key}"} if key else {}
        self._client = client

    async def read(self) -> SignedRoster | None:
        response = await self._client.get(self._url, headers=self._headers)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        if len(response.content) > MAX_ROSTER:
            raise RosterError("The roster box is too large")
        try:
            raw = _open(self._seal_key, self.id.encode(), response.content)
        except PairingError as exc:
            raise RosterError("The roster box did not open") from exc
        return SignedRoster.model_validate_json(raw)

    async def write(self, signed: SignedRoster) -> None:
        sealed = _seal(
            self._seal_key, self.id.encode(), signed.model_dump_json().encode()
        )
        response = await self._client.put(
            self._url, content=sealed, headers=self._headers
        )
        response.raise_for_status()


def _signer_rank(signed: SignedRoster) -> tuple[int, str]:
    """Lower for a signer more devices know: the user key, then short chains.

    Devices re-sign rosters they adopt, so the box may hold the same list
    signed by a device that some others have not heard of yet. Among equal
    lists the box settles on the best known signer, which every device
    accepts, and devices with a worse one leave it alone.
    """
    signer = keys.decode_public_key_hex(signed.signer_pubkey_hex)
    if signer == signed.body.user_key:
        return 0, signer
    device = signed.body.device(signer)
    return (len(device.chain) if device else 1_000), signer


class RosterSync:
    def __init__(
        self,
        store: IdentityStore,
        peers: Peers,
        client: httpx.AsyncClient | None = None,
        interval: float = SYNC_INTERVAL,
        relay: RelayEndpoint = lambda: None,
        after_swap: AfterSwap | None = None,
        after_relay: AfterRelay | None = None,
    ) -> None:
        self._store = store
        self._peers = peers
        self._relay = relay
        self._after_swap = after_swap
        self._after_relay = after_relay
        # No ambient credentials: peers are reached as strangers would be.
        self._client = client or httpx.AsyncClient(timeout=5, trust_env=False)
        self._interval = interval
        self._wake = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None

    def poke(self) -> None:
        """Sync soon; safe to call from any thread."""
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._wake.set)

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        while True:
            try:
                await self.sync_once()
            except Exception:
                logger.error("Roster sync failed: {}", traceback.format_exc())
            try:
                await asyncio.wait_for(self._wake.wait(), self._interval)
            except TimeoutError:
                pass
            self._wake.clear()

    async def sync_once(self) -> int:
        """Swap rosters with every device of ours that answers; returns how many."""
        if self._store.roster() is None:
            return 0
        bases = list(dict.fromkeys(await self._peers()))
        results = await asyncio.gather(*(self._swap(base) for base in bases))
        await self._through_relay()
        endpoint = self._relay()
        if endpoint is not None and self._after_relay is not None:
            try:
                await self._after_relay(endpoint)
            except Exception:
                logger.warning("After the relay sync: {}", traceback.format_exc())
        return sum(results)

    async def _through_relay(self) -> None:
        signed = self._store.roster()
        endpoint = self._relay()
        if signed is None or signed.body.sync_key is None or endpoint is None:
            return
        box = RelayBox(*endpoint, signed.body.sync_key, self._client)
        try:
            found = await box.read()
        except (httpx.HTTPError, RosterError, ValueError) as exc:
            logger.debug("Could not read the roster box on the relay: {}", exc)
            return
        if found is not None:
            try:
                result = await asyncio.to_thread(self._store.receive, found)
            except (RosterError, ValueError) as exc:
                logger.warning("Ignored the roster box on the relay: {}", exc)
            else:
                if result in ("adopted", "merged"):
                    logger.info("Roster {} from the relay", result)
        ours = self._store.roster()
        if ours is None:
            return
        if (
            found
            and same_content(ours.body, found.body)
            and _signer_rank(ours) >= _signer_rank(found)
        ):
            return
        try:
            await box.write(ours)
        except httpx.HTTPError as exc:
            logger.debug("Could not write the roster box on the relay: {}", exc)

    async def _member_at(self, base: str) -> str | None:
        nonce = os.urandom(16).hex()
        try:
            response = await self._client.get(
                f"{base}/identity/device", params={"nonce": nonce}
            )
            data = response.json() if response.status_code == 200 else {}
            key = keys.decode_public_key_hex(str(data.get("device_key", "")))
        except (httpx.HTTPError, ValueError):
            return None
        if not keys.verify(key, hello_message(nonce), str(data.get("sig", ""))):
            return None
        signed = self._store.roster()
        if signed is None or key == self._store.device.public_hex:
            return None
        return key if signed.body.device(key) is not None else None

    async def _swap(self, base: str) -> bool:
        if (peer := await self._member_at(base)) is None:
            return False
        signed = self._store.roster()
        if signed is None:
            return False
        try:
            response = await self._client.post(
                f"{base}/identity/roster", json=signed.model_dump(mode="json")
            )
        except httpx.HTTPError:
            return False
        if response.status_code != 200 or len(response.content) > MAX_ROSTER:
            return False
        await self._take_roster(peer, response.json().get("roster"))
        if self._after_swap is not None:
            try:
                await self._after_swap(base, peer)
            except Exception:
                logger.warning(
                    "After the roster swap with {}: {}",
                    keys.fingerprint(peer),
                    traceback.format_exc(),
                )
        return True

    async def _take_roster(self, peer: str, theirs: dict | None) -> None:
        if not theirs:
            return
        try:
            result = await asyncio.to_thread(
                self._store.receive, SignedRoster.model_validate(theirs)
            )
        except (RosterError, ValueError) as exc:
            logger.warning(
                "Ignored the roster from {}: {}", keys.fingerprint(peer), exc
            )
            return
        if result in ("adopted", "merged"):
            logger.info("Roster {} from {}", result, keys.fingerprint(peer))
