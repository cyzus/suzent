"""Whether the user is around, from what they do on the desktop and phone.

The desktop reports activity while its window is in use, and every message the
user sends counts too. Away means nothing for ``AWAY_AFTER``: notifications
are then held and summed up once when the user is back (``notify_gate``).

Kept in memory: after a restart nobody has been seen yet, which counts as
present, so nothing is held until the user has been seen and then gone quiet.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from suzent.logger import get_logger

logger = get_logger(__name__)

AWAY_AFTER = timedelta(minutes=30)
# A chat counts as on screen only while the desktop keeps saying so.
IN_VIEW_FOR = timedelta(minutes=2)

_last_seen: Optional[datetime] = None
_chat_in_view: Optional[str] = None
_in_view_at: Optional[datetime] = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_away(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    return _last_seen is not None and now - _last_seen >= AWAY_AFTER


def chat_in_view(chat_id: str, now: Optional[datetime] = None) -> bool:
    """Whether the desktop showed this chat to the user within ``IN_VIEW_FOR``."""
    now = now or _now()
    return (
        _chat_in_view == chat_id
        and _in_view_at is not None
        and now - _in_view_at < IN_VIEW_FOR
    )


def last_seen() -> Optional[datetime]:
    return _last_seen


# Marks a report that says nothing about the screen, unlike an explicit None.
UNCHANGED: Any = object()


def record_activity(
    chat_in_view: Optional[str] = UNCHANGED, now: Optional[datetime] = None
) -> None:
    """The user did something. Coming back from away releases the catch-up.

    ``chat_in_view=None`` says no chat is on screen; leave it out when the
    report says nothing about the screen. The first activity after a start
    also releases anything held across a restart.
    """
    global _last_seen, _chat_in_view, _in_view_at
    now = now or _now()
    was_away = is_away(now) or _last_seen is None
    away_since = _last_seen
    _last_seen = now
    if chat_in_view is not UNCHANGED:
        _chat_in_view, _in_view_at = chat_in_view, now
    if was_away:
        logger.debug("User is back; away since {}", away_since)
        from suzent.core.notify_gate import send_catch_up

        try:
            send_catch_up(away_since)
        except Exception as exc:
            logger.warning("Could not send the catch-up: {}", exc)


def reset() -> None:
    """Forget everything, as after a restart."""
    global _last_seen, _chat_in_view, _in_view_at
    _last_seen = _chat_in_view = _in_view_at = None
