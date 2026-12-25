"""Tell the agent when the user writes from the phone app.

The same chat moves between phone and computer, so the note follows each message
rather than the chat. It is sent when the origin changes, and a chat that never
sees the phone app carries nothing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, ValidationError

_HEADER = "[MESSAGE ORIGIN]"
_PLATFORM_NAMES: dict[str, str] = {"ios": "iOS", "android": "Android"}


class MessageOrigin(BaseModel):
    """Where the user sent a message from; no platform means not the phone app."""

    model_config = ConfigDict(frozen=True)

    platform: Literal["ios", "android"] | None = None
    # The phone's IANA zone, from apps new enough to send it.
    time_zone: str | None = None
    # The app can answer a ``get_location`` request.
    can_share_location: bool = False


def message_origin(sent_from: Any) -> MessageOrigin:
    """The origin of a message the user sent, as the resource API forwards it."""
    try:
        return MessageOrigin.model_validate(sent_from or {})
    except ValidationError:
        return MessageOrigin()


def _zone_note(name: str | None) -> str:
    """The phone's zone, when its clock differs from this computer's."""
    if not name:
        return ""
    try:
        now = datetime.now(ZoneInfo(name))
    except (KeyError, ValueError, OSError):  # Unknown, or no zone data here.
        return ""
    if now.utcoffset() == now.astimezone().utcoffset():
        return ""
    return (
        f" Their phone is in the {name} time zone, unlike this computer: "
        "read and give times in that zone."
    )


def _phone_note(origin: MessageOrigin, chat_id: str) -> str:
    from suzent.core.focal_agent import is_focal_chat_id

    note = (
        f"{_HEADER} The user is writing from the Suzent "
        f"{_PLATFORM_NAMES[origin.platform or 'ios']} "
        "app and may be away from this computer. They cannot open its file paths or "
        "localhost links, so send files they need into the chat. Keep replies easy "
        "to read on a small screen."
    ) + _zone_note(origin.time_zone)
    # Regent's tool set is closed and has no location tool.
    if origin.can_share_location and not is_focal_chat_id(chat_id):
        note += (
            " When a request depends on where they are, get_location asks them to "
            "share it."
        )
    return note


_LEFT_PHONE_NOTE = (
    f"{_HEADER} The user is no longer writing from the phone app; "
    "ignore the earlier note about it."
)


async def message_origin_reminder_hook(chat_id: str, deps: Any) -> str | None:
    """Say where the user is writing from, once per change."""
    from suzent.core.system_reminder import sent_fragments

    origin: MessageOrigin | None = getattr(deps, "message_origin", None)
    if origin is None:
        return None
    last_sent = next(
        (f for f in reversed(sent_fragments(deps)) if f.startswith(_HEADER)), None
    )
    if origin.platform:
        note = _phone_note(origin, chat_id)
    elif last_sent is None:
        return None
    else:
        note = _LEFT_PHONE_NOTE
    return None if last_sent == note else note
