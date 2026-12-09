"""Lock-screen alerts on the user's phone when a chat is parked on them.

When a tool approval or an ``ask_question`` holds a chat open, the desktop
alerts the Suzent app on phones that turned alerts on, through the official
push forwarder (``phone_devices``). The alert carries only an opaque id; chat
text, tool names and arguments never leave the desktop.

Protocol: ``packages/mobile-contract/push.md``.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
from collections.abc import Callable
from typing import Any, Literal

from suzent.core import phone_devices, presence
from suzent.logger import get_logger

logger = get_logger(__name__)

type AlertKind = Literal["approval", "question"]

# Long enough for a user at the desktop to answer before the phone buzzes.
GRACE_SECONDS = 20.0
# One alert per waiting item; a retry of the same approval stays quiet.
DEDUPE_SECONDS = 6 * 60 * 60


def notification_id(desktop_hint: str, kind: AlertKind, item_id: str) -> str:
    """Stable per waiting item, opaque to the push service."""
    digest = hashlib.sha256(f"{desktop_hint}\0{kind}\0{item_id}".encode()).hexdigest()
    return digest[:24]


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
    phones = await asyncio.to_thread(phone_devices.recipients, chat_id, "attention")
    if not phones:
        return
    salt = await asyncio.to_thread(phone_devices.salt)
    # Item ids are only unique within a chat (a question's surface id is a
    # slug of its text), so the chat is part of what makes an alert distinct.
    nid = notification_id(salt, kind, f"{chat_id}\0{item_id}")
    if not _claim(nid, time.monotonic()):
        return
    sent = await phone_devices.deliver_all(phones, nid, kind)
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
