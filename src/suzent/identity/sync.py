"""Keeping the roster the same on all of the user's devices.

When the roster changes here, and every few minutes, this device looks for
its other devices on the LAN and Tailscale and swaps rosters with each one:
it sends its own and takes back theirs. ``IdentityStore.receive`` decides what
to keep, so a roster from anyone is safe to take in; what this side guards is
who it sends its roster to. Before sending, it asks the other side to sign a
fresh nonce with its device key, and sends only to devices in the roster.
"""

from __future__ import annotations

import asyncio
import os
import traceback
from collections.abc import Awaitable, Callable, Iterable

import httpx

from suzent.identity import keys
from suzent.identity.roster import RosterError, SignedRoster
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

HELLO_DOMAIN = b"suzent-roster-hello-v1"
SYNC_INTERVAL = 300
MAX_ROSTER = 256 * 1024

type Peers = Callable[[], Awaitable[Iterable[str]]]
# Called with a peer's address and device key after a swap with it.
type AfterSwap = Callable[[str, str], Awaitable[None]]


def hello_message(nonce: str) -> bytes:
    return keys.framed(HELLO_DOMAIN, nonce.encode())


class RosterSync:
    def __init__(
        self,
        store: IdentityStore,
        peers: Peers,
        client: httpx.AsyncClient | None = None,
        interval: float = SYNC_INTERVAL,
        after_swap: AfterSwap | None = None,
    ) -> None:
        self._store = store
        self._peers = peers
        self._after_swap = after_swap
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
        return sum(results)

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
