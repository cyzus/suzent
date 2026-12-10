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

Devices that know version 2 rosters (spec §11.7) swap an envelope instead,
at ``/identity/roster/v2`` and in a second relay box: the roster, its version
1 copy when it is version 2, and the ML-DSA keys devices announced that the
roster does not hold yet, so that an upgrade can sign every device in. Older
devices keep getting the version 1 copy where they always looked.
"""

from __future__ import annotations

import asyncio
import json
import os
import traceback
from collections.abc import Awaitable, Callable, Iterable
from typing import TYPE_CHECKING

import httpx

from suzent.identity import keys
from suzent.identity.pairing import PairingError, _hkdf, _open, _seal
from suzent.identity.roster import RosterError, SignedRoster, same_content
from suzent.identity.store import IdentityStore, Received

if TYPE_CHECKING:
    from suzent.identity.rejoin import Rejoin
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

# Announced ML-DSA keys taken from one envelope; more than any roster holds.
MAX_PQ_ANNOUNCEMENTS = 64
ENVELOPE_VERSION = 2

type Envelope = dict


def hello_message(nonce: str) -> bytes:
    return keys.framed(HELLO_DOMAIN, nonce.encode())


def roster_envelope(store: IdentityStore) -> Envelope | None:
    """What this device swaps with devices that know version 2 rosters."""
    signed = store.roster()
    if signed is None:
        return None
    copy = store.compat_roster() if signed.body.is_v2 else None
    announced = {}
    for device_key, announcement in store.pq_announcements().items():
        member = signed.body.device(device_key)
        if member is not None and member.pq_key is None:
            announced[device_key] = announcement
    return {
        "roster": signed.model_dump(mode="json"),
        "copy": copy.model_dump(mode="json") if copy else None,
        "pq_keys": announced,
    }


def take_envelope(store: IdentityStore, envelope: object) -> Received:
    """Take in another device's envelope; raises ``RosterError`` or ``ValueError``."""
    if not isinstance(envelope, dict):
        raise ValueError("Expected an object")
    signed = SignedRoster.model_validate(envelope.get("roster"))
    copy = envelope.get("copy")
    result = store.receive(
        signed, SignedRoster.model_validate(copy) if copy is not None else None
    )
    learn_pq_keys(store, envelope.get("pq_keys"))
    return result


def learn_pq_keys(store: IdentityStore, announced: object) -> None:
    """Keep the announced ML-DSA keys of devices in our roster."""
    signed = store.roster()
    if signed is None or not isinstance(announced, dict):
        return
    known = store.pq_keys()
    learned = False
    for device_key, announcement in list(announced.items())[:MAX_PQ_ANNOUNCEMENTS]:
        try:
            device_key = keys.decode_public_key_hex(str(device_key))
            if (
                device_key == store.device.public_hex
                or signed.body.device(device_key) is None
            ):
                continue
            learned |= store.learn_pq_key(device_key, announcement) != known.get(
                device_key
            )
        except (RosterError, ValueError, KeyError, TypeError) as exc:
            logger.debug("Ignored the ML-DSA key announced for {}: {}", device_key, exc)
    if learned:
        store.sign_in_pq_members()


class RelayBox:
    """One of the identity's roster boxes on the user's relay.

    Version 1 holds the roster that every device reads; version 2 holds the
    envelope that devices knowing version 2 rosters swap.
    """

    def __init__(
        self,
        base: str,
        key: str | None,
        sync_key: str,
        client: httpx.AsyncClient,
        version: int = 1,
    ) -> None:
        secret = bytes.fromhex(sync_key)
        info = f"suzent-roster-box-v{version}".encode()
        self.version = version
        self.id = _hkdf(None, secret, info + b"/id").hex()
        self._seal_key = _hkdf(None, secret, info + b"/seal")
        self._url = f"{base}/{self.id}"
        self._headers = {"authorization": f"Bearer {key}"} if key else {}
        self._client = client

    async def read(self) -> Envelope | None:
        """The box as an envelope, a version 1 roster wrapped as one."""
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
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("The roster box holds no object")
        return data if self.version == ENVELOPE_VERSION else {"roster": data}

    async def write(self, envelope: Envelope) -> None:
        data = envelope if self.version == ENVELOPE_VERSION else envelope["roster"]
        sealed = _seal(self._seal_key, self.id.encode(), json.dumps(data).encode())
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
        after_sync: Callable[[], Awaitable[None]] | None = None,
        rejoin: Rejoin | None = None,
    ) -> None:
        self._store = store
        self._peers = peers
        self._relay = relay
        self._after_swap = after_swap
        self._after_sync = after_sync
        self._rejoin = rejoin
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
        if self._rejoin is not None:
            try:
                await self._rejoin.tick(self._client, self._relay(), bases)
            except Exception:
                logger.warning("Rejoining failed: {}", traceback.format_exc())
        if self._after_sync is not None:
            try:
                await self._after_sync()
            except Exception:
                logger.warning("After the roster sync: {}", traceback.format_exc())
        return sum(results)

    async def _through_relay(self) -> None:
        signed = self._store.roster()
        endpoint = self._relay()
        if signed is None or signed.body.sync_key is None or endpoint is None:
            return
        for version in (ENVELOPE_VERSION, 1):
            box = RelayBox(*endpoint, signed.body.sync_key, self._client, version)
            await self._through_box(box)

    async def _through_box(self, box: RelayBox) -> None:
        try:
            found = await box.read()
        except (httpx.HTTPError, RosterError, ValueError) as exc:
            logger.debug("Could not read the roster box on the relay: {}", exc)
            return
        if found is not None:
            try:
                result = await asyncio.to_thread(take_envelope, self._store, found)
            except (RosterError, ValueError) as exc:
                logger.warning("Ignored the roster box on the relay: {}", exc)
            else:
                if result in ("adopted", "merged"):
                    logger.info("Roster {} from the relay", result)
        if box.version == ENVELOPE_VERSION:
            ours = roster_envelope(self._store)
        else:
            compat = self._store.compat_roster()
            ours = {"roster": compat.model_dump(mode="json")} if compat else None
        if ours is None or (found is not None and not _box_is_behind(found, ours)):
            return
        try:
            await box.write(ours)
        except httpx.HTTPError as exc:
            logger.debug("Could not write the roster box on the relay: {}", exc)

    async def _member_at(self, base: str) -> tuple[str, int] | None:
        """The device key at ``base`` if it is ours, and the roster swap it knows."""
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
        if signed.body.device(key) is None:
            return None
        swap = data.get("roster_swap")
        return key, swap if isinstance(swap, int) else 1

    async def _swap(self, base: str) -> bool:
        if (member := await self._member_at(base)) is None:
            return False
        peer, swap = member
        if swap >= ENVELOPE_VERSION:
            ours = roster_envelope(self._store)
            path = "/identity/roster/v2"
        else:
            compat = self._store.compat_roster()
            ours = compat.model_dump(mode="json") if compat else None
            path = "/identity/roster"
        if ours is None:
            return False
        try:
            response = await self._client.post(f"{base}{path}", json=ours)
        except httpx.HTTPError:
            return False
        if response.status_code != 200 or len(response.content) > MAX_ROSTER:
            return False
        await self._take_roster(peer, response.json())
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

    async def _take_roster(self, peer: str, envelope: object) -> None:
        if not isinstance(envelope, dict) or not envelope.get("roster"):
            return
        try:
            result = await asyncio.to_thread(take_envelope, self._store, envelope)
        except (RosterError, ValueError) as exc:
            logger.warning(
                "Ignored the roster from {}: {}", keys.fingerprint(peer), exc
            )
            return
        if result in ("adopted", "merged"):
            logger.info("Roster {} from {}", result, keys.fingerprint(peer))


def _box_is_behind(found: Envelope, ours: Envelope) -> bool:
    """Whether the relay box says less than what this device would write."""
    try:
        theirs = SignedRoster.model_validate(found.get("roster"))
    except ValueError:
        return True
    mine = SignedRoster.model_validate(ours["roster"])
    if theirs.body.is_v2 != mine.body.is_v2 or not same_content(mine.body, theirs.body):
        return True
    if _signer_rank(mine) < _signer_rank(theirs):
        return True
    if mine.body.is_v2 and found.get("copy") is None and ours.get("copy"):
        return True
    announced = found.get("pq_keys")
    return not set(ours.get("pq_keys") or {}) <= set(
        announced if isinstance(announced, dict) else {}
    )
