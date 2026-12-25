"""Who started a chat that the user did not open themselves.

Chats started from outside (a chat app, a program speaking ACP, an enoxian
circle, someone else's Suzent, an A2A caller) live in the system ``social``
project, shown as "Inbound", and the sidebar groups them by this source.
Chats the user's own computers start are the user's own and carry none.
"""

from __future__ import annotations

from pathlib import PurePath
from typing import Any, Literal, Mapping

from pydantic import BaseModel

from suzent.core.prompt_row import display_name

SOURCE_KEY = "chat_source"
# Set on a chat that another of the user's own computers started over the
# peer channel: it stays with the user's chats instead of Inbound.
OWN_DEVICE_KEY = "own_device"
# Chat config key the ACP server marks its sessions with (acp/server.py).
ACP_SESSION_KEY = "_acp_server"

type SourceKind = Literal["chat_app", "circle", "editor", "suzent", "a2a"]

CHAT_APP_PLATFORMS = frozenset(
    {"telegram", "slack", "discord", "wechat", "whatsapp", "feishu"}
)


class ChatSource(BaseModel):
    """One sidebar group under Inbound: its kind and the name it shows."""

    kind: SourceKind
    # The circle, the ACP client or the chat app; empty where the kind alone
    # names the group (other Suzents, A2A).
    group: str = ""
    # Stable key for the group when its name can change (a circle's id).
    group_id: str = ""


def acp_source(
    client: str, origin: Mapping[str, Any] | None, cwd: str
) -> tuple[ChatSource, str]:
    """The source and title of a chat an ACP client opens with its first prompt.

    A prompt relayed from a shared room names the room in its origin
    (enoxian sends the circle as ``via``); anything else is a program the
    user drives directly, such as an editor. The sidebar already groups a
    room's chats under its name, so each one is titled after the agent and
    the channel it answers in, as ``suzent @ ops``; an older enoxian that
    names neither leaves the room's name.
    """
    origin = origin or {}
    room = display_name(origin.get("via"), "")
    if display_name(origin.get("author"), "") and room:
        circle_id = display_name(origin.get("circle_id"), "")
        channel = display_name(origin.get("channel"), "").lstrip("#")
        agent = display_name(origin.get("agent"), "")
        title = " @ ".join(part for part in (agent, channel) if part) or room
        return ChatSource(kind="circle", group=room, group_id=circle_id), title
    folder = PurePath(cwd).name or cwd
    return ChatSource(kind="editor", group=client), folder


def acp_source_from_messages(
    messages: list[Any], cwd: str
) -> tuple[ChatSource, str] | None:
    """Rebuild an older ACP chat's source from its first relayed prompt.

    Chats made before sources were stored only kept the origin on each
    prompt row: ``channel`` reads ``"<client> · <room>"`` for a relayed
    prompt; a direct prompt has ``channel`` ``"ACP"`` and the client as
    ``sender`` (routes/chat_routes._origin_metadata).
    """
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        metadata = message.get("metadata") or {}
        if not isinstance(metadata, dict) or metadata.get("source") != "acp":
            continue
        channel = str(metadata.get("channel") or "")
        if channel == "ACP":
            # A direct prompt: the sender is the client itself.
            return acp_source(display_name(metadata.get("sender"), "ACP"), {}, cwd)
        client, _, room = channel.partition(" · ")
        origin = {"author": metadata.get("sender"), "via": room} if room else {}
        return acp_source(client.strip() or "ACP", origin, cwd)
    return None


def chat_source(config: Mapping[str, Any] | None) -> ChatSource | None:
    """The Inbound group a chat belongs to, or None for the user's own chats."""
    if not config or config.get(OWN_DEVICE_KEY):
        return None
    stored = config.get(SOURCE_KEY)
    if isinstance(stored, dict):
        try:
            return ChatSource.model_validate(stored)
        except ValueError:
            pass
    if isinstance(config.get(ACP_SESSION_KEY), dict):
        return ChatSource(kind="editor", group="ACP")
    platform = str(config.get("platform") or "").lower()
    if platform in CHAT_APP_PLATFORMS:
        return ChatSource(kind="chat_app", group=platform)
    if platform == "suzent":
        return ChatSource(kind="suzent")
    if platform == "a2a":
        return ChatSource(kind="a2a")
    return None
