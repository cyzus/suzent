"""Alerts to the Suzent app itself, through the official push forwarder.

A paired phone that turns alerts on hands this desktop a ``send_token`` for
its own forwarder subscription. Sending an alert posts only an opaque
notification id; the phone shows its own fixed text.

Protocol: ``packages/mobile-contract/push.md`` ("Suzent app alerts").
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

import httpx

from suzent.core.secrets import get_secret_manager
from suzent.logger import get_logger

if TYPE_CHECKING:
    from suzent.mobile.pairing import PairingStore

logger = get_logger(__name__)

FORWARDER_URL = os.environ.get(
    "SUZENT_PUSH_FORWARDER_URL", "https://push.suzent.com"
).rstrip("/")
DEVICES_KEY = "SUZENT_PUSH::devices"
REVOCATIONS_KEY = "SUZENT_PUSH::revocations"
SALT_KEY = "SUZENT_PUSH::salt"
SEND_TOKEN = re.compile(r"^szp_[A-Za-z0-9_-]{43}$")
SEND_TIMEOUT_SECONDS = 10.0
# Revocations that keep failing are dropped eventually; the forwarder also
# expires subscriptions the phone stops refreshing.
MAX_REVOCATIONS = 64
REVOCATION_RETRY_SECONDS = 600.0

type AlertCategory = Literal["attention", "reply", "inbox"]
type OptionalCategory = Literal["reply", "inbox"]
# What the forwarder is told, which picks the phone's text; approvals and
# questions both belong to the attention category.
type AlertKind = Literal["attention", "approval", "question", "reply", "inbox"]
OPTIONAL_CATEGORIES: tuple[OptionalCategory, ...] = ("reply", "inbox")

_lock = threading.Lock()
_pairing: Callable[[], PairingStore] | None = None
_transport: httpx.AsyncBaseTransport | None = None
_loop: asyncio.AbstractEventLoop | None = None
_flushing: asyncio.Task[None] | None = None
_flush_again = False
_retry: asyncio.TimerHandle | None = None


class SendTokenError(ValueError):
    pass


@dataclass(frozen=True)
class Recipient:
    device_id: str
    send_token: str


@dataclass(frozen=True)
class PhoneSubscription:
    send_token: str
    events: frozenset[OptionalCategory] = frozenset()

    def wants(self, category: AlertCategory) -> bool:
        return category == "attention" or category in self.events

    def dump(self) -> dict[str, Any]:
        return {"token": self.send_token, "events": sorted(self.events)}

    @classmethod
    def load(cls, raw: Any) -> PhoneSubscription | None:
        # Entries written before categories existed are bare tokens.
        if isinstance(raw, str):
            raw = {"token": raw}
        if not isinstance(raw, dict):
            return None
        token = raw.get("token")
        if not isinstance(token, str) or not SEND_TOKEN.match(token):
            return None
        events = raw.get("events")
        chosen = frozenset(
            e
            for e in (events if isinstance(events, list) else [])
            if e in OPTIONAL_CATEGORIES
        )
        return cls(token, chosen)


def bind(pairing: Callable[[], PairingStore], loop: asyncio.AbstractEventLoop) -> None:
    """Tell the module where paired phones' grants live, and start deleting
    subscriptions left over from earlier runs."""
    global _pairing, _loop
    _pairing = pairing
    _loop = loop
    _schedule_flush()


def server_loop() -> asyncio.AbstractEventLoop | None:
    loop = _loop
    return None if loop is None or loop.is_closed() else loop


def _schedule_flush() -> None:
    """Delete queued subscriptions soon; safe to call from any thread."""
    loop = _loop
    if loop is None or loop.is_closed():
        return
    loop.call_soon_threadsafe(_start_flush)


def _start_flush() -> None:
    global _flushing, _flush_again, _retry
    if _retry is not None:
        _retry.cancel()
        _retry = None
    if _flushing is not None and not _flushing.done():
        _flush_again = True
        return
    _flushing = asyncio.get_running_loop().create_task(_run_flush())


async def _run_flush() -> None:
    global _flush_again, _retry
    while True:
        _flush_again = False
        try:
            await flush_revocations()
        except Exception as exc:
            logger.warning("Could not delete push subscriptions: {}", exc)
        if not _flush_again:
            break
    if await asyncio.to_thread(_read, REVOCATIONS_KEY, []):
        _retry = asyncio.get_running_loop().call_later(
            REVOCATION_RETRY_SECONDS, _start_flush
        )


def _read(key: str, default: Any) -> Any:
    raw = get_secret_manager().get_backend_only(key)
    if not raw:
        return default
    try:
        value = json.loads(raw)
    except ValueError:
        logger.warning("Stored phone alert data under {} is unreadable", key)
        return default
    return value if isinstance(value, type(default)) else default


def _write(key: str, value: Any) -> None:
    manager = get_secret_manager()
    if value:
        manager.set_backend_only(key, json.dumps(value))
    else:
        manager.delete(key)


def _devices() -> dict[str, PhoneSubscription]:
    devices = {}
    for device, raw in _read(DEVICES_KEY, {}).items():
        if (subscription := PhoneSubscription.load(raw)) is not None:
            devices[device] = subscription
    return devices


def _write_devices(devices: dict[str, PhoneSubscription]) -> None:
    _write(DEVICES_KEY, {device: sub.dump() for device, sub in devices.items()})


def _queue_revocation(tokens: list[str]) -> None:
    if not tokens:
        return
    queued = [t for t in _read(REVOCATIONS_KEY, []) if isinstance(t, str)]
    queued.extend(t for t in tokens if t not in queued)
    _write(REVOCATIONS_KEY, queued[-MAX_REVOCATIONS:])
    _schedule_flush()


def salt() -> str:
    """A per-desktop secret that keeps notification ids opaque."""
    with _lock:
        value = get_secret_manager().get_backend_only(SALT_KEY)
        if not value:
            value = secrets.token_urlsafe(16)
            get_secret_manager().set_backend_only(SALT_KEY, value)
        return value


def subscribe(
    device_id: str,
    send_token: str,
    events: list[OptionalCategory] | tuple[OptionalCategory, ...] = (),
) -> None:
    if not SEND_TOKEN.match(send_token):
        raise SendTokenError("Not a Suzent push token")
    with _lock:
        devices = _devices()
        previous = devices.get(device_id)
        devices[device_id] = PhoneSubscription(send_token, frozenset(events))
        _write_devices(devices)
        if previous and previous.send_token != send_token:
            _queue_revocation([previous.send_token])
    logger.info("A paired phone set its alerts: {}", sorted(events) or "attention only")


def unsubscribe(device_id: str) -> bool:
    with _lock:
        devices = _devices()
        subscription = devices.pop(device_id, None)
        if subscription is None:
            return False
        _write_devices(devices)
        _queue_revocation([subscription.send_token])
    logger.info("A paired phone turned off alerts")
    return True


def _store() -> PairingStore | None:
    if _pairing is None:
        return None
    try:
        return _pairing()
    except Exception as exc:
        logger.warning("Paired phones are unavailable for alerts: {}", exc)
        return None


def _prune(store: PairingStore) -> dict[str, PhoneSubscription]:
    """Drop phones whose grant is gone, queueing their subscriptions for deletion."""
    with _lock:
        devices = _devices()
        gone = [device for device in devices if store.grant(device) is None]
        if gone:
            _queue_revocation([devices.pop(device).send_token for device in gone])
            _write_devices(devices)
        return devices


def recipients(
    chat_id: str | None,
    category: AlertCategory = "attention",
    *,
    any_phone: bool = False,
) -> list[Recipient]:
    """Subscribed phones that chose *category* and may read *chat_id*.

    Without a chat only phones that see every chat qualify, unless
    ``any_phone`` (the settings page's test) says otherwise.
    """
    if (store := _store()) is None:
        return []
    result = []
    for device, subscription in _prune(store).items():
        grant = store.grant(device)
        if grant is None or not (any_phone or subscription.wants(category)):
            continue
        if any_phone:
            allowed = True
        elif chat_id is None:
            allowed = grant.permissions.all_chats
        else:
            allowed = grant.permissions.permits_chat(chat_id)
        if allowed:
            result.append(Recipient(device, subscription.send_token))
    return result


def subscribed_phones() -> list[dict[str, Any]]:
    """Phones with alerts on and what they chose, for the settings page."""
    if (store := _store()) is None:
        return []
    phones = []
    for device, subscription in _prune(store).items():
        if grant := store.grant(device):
            phones.append(
                {
                    "device_id": device,
                    "name": grant.custom_name or grant.display_name,
                    "platform": grant.platform,
                    "events": sorted(subscription.events),
                }
            )
    return phones


def _forget_token(send_token: str) -> None:
    with _lock:
        devices = _devices()
        remaining = {d: s for d, s in devices.items() if s.send_token != send_token}
        if len(remaining) != len(devices):
            _write_devices(remaining)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS, transport=_transport)


async def deliver(
    client: httpx.AsyncClient,
    recipient: Recipient,
    nid: str,
    kind: AlertKind = "attention",
) -> bool:
    """Send one alert. False when the forwarder did not take it."""
    try:
        response = await client.post(
            f"{FORWARDER_URL}/v1/alerts",
            json={"notification_id": nid, "kind": kind},
            headers={"Authorization": f"Bearer {recipient.send_token}"},
        )
    except httpx.HTTPError as exc:
        logger.warning("Push forwarder unreachable: {}", exc)
        return False
    match response.status_code:
        case 202:
            return True
        case 404 | 410:
            logger.info("A phone's alert subscription is gone; forgetting it")
            await asyncio.to_thread(_forget_token, recipient.send_token)
        case 429:
            logger.debug("Push forwarder limited alerts for a phone")
        case status:
            logger.warning("Push forwarder refused an alert: HTTP {}", status)
    return False


async def deliver_all(
    recipients_: list[Recipient], nid: str, kind: AlertKind = "attention"
) -> int:
    """Alert every recipient; returns how many alerts went out."""
    if not recipients_:
        return 0
    async with _client() as client:
        results = await asyncio.gather(
            *(deliver(client, recipient, nid, kind) for recipient in recipients_)
        )
        await flush_revocations(client)
    return sum(results)


async def flush_revocations(client: httpx.AsyncClient | None = None) -> None:
    """Delete forwarder subscriptions of phones that left; keep failures queued."""
    queued = await asyncio.to_thread(_read, REVOCATIONS_KEY, [])
    if not queued:
        return
    owned = client is None
    client = client or _client()
    done: list[str] = []
    try:
        for token in queued:
            try:
                response = await client.delete(
                    f"{FORWARDER_URL}/v1/subscriptions/self",
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError as exc:
                logger.debug("Push subscription delete will be retried: {}", exc)
                continue
            if response.status_code in (204, 401, 404):
                done.append(token)
    finally:
        if owned:
            await client.aclose()
    if done:

        def drop() -> None:
            with _lock:
                left = [t for t in _read(REVOCATIONS_KEY, []) if t not in done]
                _write(REVOCATIONS_KEY, left)

        await asyncio.to_thread(drop)
