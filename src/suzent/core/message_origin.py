"""Tell the agent when the user writes from the phone app.

The same chat moves between phone and computer, so the note follows each message
rather than the chat. It is sent when the origin changes, and a chat that never
sees the phone app carries nothing.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

type PhonePlatform = Literal["ios", "android"]
type MessageOrigin = PhonePlatform | Literal["other"]

_HEADER = "[MESSAGE ORIGIN]"
_PLATFORM_NAMES: dict[str, str] = {"ios": "iOS", "android": "Android"}


def message_origin(sent_from: Any) -> MessageOrigin:
    """The origin of a message the user sent, from the paired device's platform."""
    return sent_from if sent_from in get_args(PhonePlatform.__value__) else "other"


def _phone_note(platform: str) -> str:
    return (
        f"{_HEADER} The user is writing from the Suzent {_PLATFORM_NAMES[platform]} "
        "app and may be away from this computer. They cannot open its file paths or "
        "localhost links, so send files they need into the chat. Keep replies easy "
        "to read on a small screen."
    )


_LEFT_PHONE_NOTE = (
    f"{_HEADER} The user is no longer writing from the phone app; "
    "ignore the earlier note about it."
)


async def message_origin_reminder_hook(chat_id: str, deps: Any) -> str | None:
    """Say where the user is writing from, once per change."""
    del chat_id
    from suzent.core.system_reminder import sent_fragments

    origin: MessageOrigin | None = getattr(deps, "message_origin", None)
    if origin is None:
        return None
    last_sent = next(
        (f for f in reversed(sent_fragments(deps)) if f.startswith(_HEADER)), None
    )
    if origin != "other":
        note = _phone_note(origin)
    elif last_sent is None:
        return None
    else:
        note = _LEFT_PHONE_NOTE
    return None if last_sent == note else note
