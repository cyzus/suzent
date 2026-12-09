"""The one way out for desktop notifications.

Each notification goes out on its own, as before, except when the user is
already looking at what it is about: the chat it opens, or the Mailbox for a
Mailbox notification.
"""

from __future__ import annotations

from typing import Any, Optional

from suzent.core import presence
from suzent.database import get_database
from suzent.logger import get_logger

logger = get_logger(__name__)


def notify(
    *,
    source: str,
    title: str,
    result: str,
    chat_id: Optional[str] = None,
    mailbox_item_id: Optional[int] = None,
    job_id: Optional[int] = None,
    db: Any = None,
) -> Optional[int]:
    """Queue a desktop notification unless the user is looking at its subject.

    ``db`` is the caller's database handle, when it has one.
    """
    view = chat_id or (presence.MAILBOX_VIEW if source == "mailbox" else None)
    if view and presence.in_view(view):
        logger.debug("{} is on screen; no notification", view)
        return None
    extra: dict[str, Any] = {}
    if mailbox_item_id is not None:
        extra["mailbox_item_id"] = mailbox_item_id
    notification = (db or get_database()).create_background_notification(
        source=source,
        title=title,
        result=result,
        chat_id=chat_id,
        job_id=job_id,
        **extra,
    )
    if notification is not None:
        from suzent.core import phone_alerts

        phone_alerts.inbox_item(notification, chat_id)
    return notification
