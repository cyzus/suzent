"""Lock-screen alerts on the user's phone when a chat is parked on them.

When a tool approval or an ``ask_question`` holds a chat open, the desktop can
ping a push service the user set up: ntfy, Bark, or any webhook. The alert
says only that something is waiting. Chat text, tool names and arguments never
leave the desktop; the user opens Suzent to see and answer the item itself.

Protocol: ``packages/mobile-contract/push.md``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import time
from collections.abc import Callable
from typing import Any, Literal, Optional
from urllib.parse import quote, urlparse

import httpx
from pydantic import BaseModel, Field, field_validator, model_validator

from suzent.core import phone_devices, presence
from suzent.core.secrets import get_secret_manager
from suzent.logger import get_logger

logger = get_logger(__name__)

SECRET_KEY = "SUZENT_PUSH::target"

type PushKind = Literal["ntfy", "bark", "webhook"]
type AlertKind = Literal["approval", "question"]
type AlertLanguage = Literal["en", "zh"]

# Long enough for a user at the desktop to answer before the phone buzzes.
GRACE_SECONDS = 20.0
# One alert per waiting item; a retry of the same approval stays quiet.
DEDUPE_SECONDS = 6 * 60 * 60
SEND_TIMEOUT_SECONDS = 10.0

ALERT_TEXT: dict[AlertLanguage, tuple[str, str]] = {
    "en": ("Suzent", "Something is waiting for you. Open Suzent to review it."),
    "zh": ("Suzent", "有待处理事项，请打开 Suzent 查看。"),
}


class PushTarget(BaseModel):
    """Where alerts go. Stored whole in the secret store: the topic or key is a credential."""

    kind: PushKind
    server: str
    # ntfy topic or Bark device key; unused for webhooks.
    topic: str = ""
    # ntfy access token or webhook bearer token.
    token: str = ""
    language: AlertLanguage = "en"
    # Opaque per-desktop id so a phone paired with several desktops knows which one called.
    desktop_hint: str = Field(default_factory=lambda: secrets.token_urlsafe(12))

    @field_validator("server")
    @classmethod
    def _http_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Server must be an http(s) URL.")
        return value

    @model_validator(mode="after")
    def _topic_when_needed(self) -> PushTarget:
        self.topic = self.topic.strip()
        self.token = self.token.strip()
        if self.kind in ("ntfy", "bark") and not self.topic:
            raise ValueError(
                "An ntfy topic is required."
                if self.kind == "ntfy"
                else "A Bark device key is required."
            )
        return self


class PushTargetUpdate(BaseModel):
    """What the settings page sends. A blank token keeps the stored one."""

    kind: PushKind
    server: str
    topic: str = ""
    token: str = ""
    language: AlertLanguage = "en"


def _mask(value: str) -> str:
    return "" if not value else value[:2] + "•" * max(len(value) - 4, 2) + value[-2:]


def load_target() -> Optional[PushTarget]:
    raw = get_secret_manager().get_backend_only(SECRET_KEY)
    if not raw:
        return None
    try:
        return PushTarget.model_validate_json(raw)
    except ValueError as exc:
        logger.warning("Stored phone alert target is unreadable: {}", exc)
        return None


def save_target(update: PushTargetUpdate) -> PushTarget:
    """Store the target, keeping this desktop's hint and, when left blank, the token."""
    current = load_target()
    fields = update.model_dump()
    if not fields["token"] and current is not None and current.kind == update.kind:
        fields["token"] = current.token
    if current is not None:
        fields["desktop_hint"] = current.desktop_hint
    target = PushTarget.model_validate(fields)
    get_secret_manager().set_backend_only(SECRET_KEY, target.model_dump_json())
    _sent.clear()
    logger.info("Phone alerts set up through {}", target.kind)
    return target


def clear_target() -> None:
    get_secret_manager().delete(SECRET_KEY)
    _sent.clear()
    logger.info("Phone alerts turned off")


def public_view(target: Optional[PushTarget]) -> dict[str, Any]:
    """The settings page's view: enough to recognise the target, never the credentials."""
    if target is None:
        return {"configured": False}
    return {
        "configured": True,
        "kind": target.kind,
        "server": target.server,
        "topic": _mask(target.topic),
        "hasToken": bool(target.token),
        "language": target.language,
    }


def notification_id(desktop_hint: str, kind: AlertKind, item_id: str) -> str:
    """Stable per waiting item, opaque to the push service."""
    digest = hashlib.sha256(f"{desktop_hint}\0{kind}\0{item_id}".encode()).hexdigest()
    return digest[:24]


def build_request(target: PushTarget, nid: str) -> httpx.Request:
    title, body = ALERT_TEXT[target.language]
    headers: dict[str, str] = {}
    if target.token:
        headers["Authorization"] = f"Bearer {target.token}"
    match target.kind:
        case "ntfy":
            headers |= {"Title": title, "Priority": "high", "Tags": "bell"}
            return httpx.Request(
                "POST",
                f"{target.server}/{quote(target.topic, safe='')}",
                content=body.encode(),
                headers=headers,
            )
        case "bark":
            return httpx.Request(
                "POST",
                f"{target.server}/push",
                json={
                    "device_key": target.topic,
                    "title": title,
                    "body": body,
                    "group": "Suzent",
                    "level": "timeSensitive",
                },
                headers=headers,
            )
        case "webhook":
            payload = {
                "type": "attention",
                "desktop_hint": target.desktop_hint,
                "notification_id": nid,
                "title": title,
                "body": body,
            }
            return httpx.Request(
                "POST",
                target.server,
                content=json.dumps(payload).encode(),
                headers=headers | {"Content-Type": "application/json"},
            )


def failure_reason(exc: httpx.HTTPError) -> str:
    """What went wrong, without the request URL: ntfy topics, Bark keys and
    webhook URLs are credentials."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__


async def deliver(target: PushTarget, nid: str) -> None:
    """Send one alert. Raises ``httpx.HTTPError`` when the service refuses it."""
    async with httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS) as client:
        response = await client.send(build_request(target, nid))
        response.raise_for_status()


async def send_test(target: PushTarget) -> None:
    await deliver(target, notification_id(target.desktop_hint, "question", "test"))


async def send_test_to_phones() -> int:
    """Alert every phone with alerts on; returns how many took it."""
    phones = await asyncio.to_thread(phone_devices.recipients, None, any_phone=True)
    salt = await asyncio.to_thread(phone_devices.salt)
    nid = notification_id(salt, "question", secrets.token_hex(8))
    return await phone_devices.deliver_all(phones, nid)


# Sent alert id -> monotonic time, kept for ``DEDUPE_SECONDS``.
_sent: dict[str, float] = {}
_tasks: set[asyncio.Task[None]] = set()


def _claim(nid: str, now: float) -> bool:
    for old, at in list(_sent.items()):
        if now - at > DEDUPE_SECONDS:
            del _sent[old]
    if nid in _sent:
        return False
    _sent[nid] = now
    return True


async def _alert_later(
    kind: AlertKind,
    chat_id: str,
    item_id: str,
    still_waiting: Callable[[], bool],
) -> None:
    await asyncio.sleep(GRACE_SECONDS)
    if presence.in_view(chat_id):
        logger.debug("Chat {} is on screen; no phone alert", chat_id)
        return
    if not await asyncio.to_thread(still_waiting):
        return
    target = await asyncio.to_thread(load_target)
    phones = await asyncio.to_thread(phone_devices.recipients, chat_id, "attention")
    if target is None and not phones:
        return
    hint = (
        target.desktop_hint if target else await asyncio.to_thread(phone_devices.salt)
    )
    # Item ids are only unique within a chat (a question's surface id is a
    # slug of its text), so the chat is part of what makes an alert distinct.
    nid = notification_id(hint, kind, f"{chat_id}\0{item_id}")
    if not _claim(nid, time.monotonic()):
        return
    sent = await phone_devices.deliver_all(phones, nid, kind)
    if target is not None:
        try:
            await deliver(target, nid)
            sent += 1
            logger.info("Sent a phone alert through {}", target.kind)
        except httpx.HTTPError as exc:
            logger.warning(
                "Phone alert through {} failed: {}", target.kind, failure_reason(exc)
            )
    if sent:
        logger.info("Sent {} phone alert(s) for chat {}", sent, chat_id)
    else:
        _sent.pop(nid, None)


def alert(
    kind: AlertKind,
    chat_id: str,
    item_id: str,
    still_waiting: Callable[[], bool],
) -> None:
    """Ping the phone if *item_id* is still waiting after a short grace period.

    Returns at once; nothing happens when phone alerts are off. ``still_waiting``
    runs off the event loop and may read the database.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.debug("No event loop; phone alert for {} skipped", chat_id)
        return
    task = loop.create_task(_alert_later(kind, chat_id, item_id, still_waiting))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _notify_phones(
    category: phone_devices.OptionalCategory,
    view: str | None,
    chat_id: str | None,
    item_id: str,
    *,
    dedupe: bool,
) -> None:
    if view and presence.in_view(view):
        logger.debug("{} is on screen; no {} phone alert", view, category)
        return
    phones = await asyncio.to_thread(phone_devices.recipients, chat_id, category)
    if not phones:
        return
    salt = await asyncio.to_thread(phone_devices.salt)
    nid = notification_id(salt, category, item_id)
    if dedupe and not _claim(nid, time.monotonic()):
        return
    sent = await phone_devices.deliver_all(phones, nid, category)
    if sent:
        logger.info("Sent {} {} phone alert(s)", sent, category)
    elif dedupe:
        _sent.pop(nid, None)


def _spawn(coro: Any) -> None:
    """Run *coro* on the server loop, from that loop or any other thread."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None:
        task = loop.create_task(coro)
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
        return
    server_loop = phone_devices.server_loop()
    if server_loop is None:
        coro.close()
        logger.debug("No event loop; phone alert skipped")
        return
    asyncio.run_coroutine_threadsafe(coro, server_loop)


def reply_is_alertable(chat_id: str) -> bool:
    """A finished turn of an ordinary chat that isn't waiting on an approval.

    Chat app conversations already deliver the reply where the user is.
    """
    from suzent.core.chat_status import is_tracked_chat
    from suzent.database import get_database

    chat = get_database().get_chat(chat_id)
    if not is_tracked_chat(chat):
        return False
    return not (chat.config or {}).get("_pending_approvals")


def reply_ready(chat_id: str) -> None:
    """Tell phones that chose replies that a chat's turn finished.

    The id is per chat and not de-duplicated, so the phone replaces the
    previous reply alert for that chat instead of stacking another.
    """
    _spawn(_notify_phones("reply", chat_id, chat_id, chat_id, dedupe=False))


def inbox_item(notification_ref: int | str, chat_id: str | None) -> None:
    """Tell phones that chose the inbox about a new desktop notification."""
    view = chat_id or presence.MAILBOX_VIEW
    _spawn(_notify_phones("inbox", view, chat_id, str(notification_ref), dedupe=True))


def approval_still_pending(chat_id: str, tool_call_id: str) -> Callable[[], bool]:
    def check() -> bool:
        from suzent.database import get_database

        chat = get_database().get_chat(chat_id)
        pending = (chat.config or {}).get("_pending_approvals") if chat else None
        return isinstance(pending, list) and any(
            isinstance(item, dict) and item.get("toolCallId") == tool_call_id
            for item in pending
        )

    return check
