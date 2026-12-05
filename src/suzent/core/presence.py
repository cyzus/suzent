"""What the user has on screen, as the desktop reports it.

The desktop says which chat (or the Mailbox) it shows while its window is in
use. A notification about what the user is already looking at is left out.
Kept in memory: after a restart nothing counts as on screen.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

# Shown as the view id while the desktop has the Mailbox open.
MAILBOX_VIEW = "mailbox"
# A view counts as on screen only while the desktop keeps saying so.
IN_VIEW_FOR = timedelta(minutes=2)

_in_view: Optional[str] = None
_in_view_at: Optional[datetime] = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def in_view(view_id: str, now: Optional[datetime] = None) -> bool:
    """Whether the desktop showed this chat or view within ``IN_VIEW_FOR``."""
    now = now or _now()
    return (
        _in_view == view_id
        and _in_view_at is not None
        and now - _in_view_at < IN_VIEW_FOR
    )


def record_view(view_id: Optional[str], now: Optional[datetime] = None) -> None:
    """The user is looking at *view_id*; None when nothing tracked is on screen."""
    global _in_view, _in_view_at
    _in_view, _in_view_at = view_id, now or _now()


def reset() -> None:
    """Forget the view, as after a restart."""
    global _in_view, _in_view_at
    _in_view = _in_view_at = None
