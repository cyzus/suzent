"""
Base classes and data models for social messaging channels.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
import time
from pathlib import Path
import asyncio
import tempfile


class _MessageBreak:
    def __repr__(self) -> str:
        return "MESSAGE_BREAK"


# Yielded inside a reply stream to end the current chat message and start another.
MESSAGE_BREAK = _MessageBreak()


@dataclass
class UnifiedMessage:
    """
    A standardized message format for all social platforms.
    """

    id: str
    content: str
    sender_id: str
    sender_name: str
    platform: str
    timestamp: float = field(default_factory=time.time)
    thread_id: Optional[str] = None
    # A one-to-one conversation with the bot, not a group or channel.
    is_direct: bool = False
    attachments: List[Dict[str, Any]] = field(default_factory=list)
    raw_data: Dict[str, Any] = field(default_factory=dict)
    # Other verified platform IDs of the same sender, accepted in allowlists.
    sender_aliases: tuple[str, ...] = ()

    def get_chat_id(self) -> str:
        """
        Generate a unique chat ID for Suzent based on platform and sender.
        Format: "platform:sender_id"
        """
        id_val = self.thread_id or self.sender_id
        return f"{self.platform}:{id_val}"


class SocialChannel(ABC):
    """
    Abstract Base Class for social platform drivers.
    """

    # The platform's bot upload limit, checked before uploading so the agent hears why.
    max_file_bytes: Optional[int] = None
    supports_files: bool = True

    def __init__(self, name: str, config: Dict[str, Any]):
        self.name = name
        self.config = config
        self.on_message: Optional[Callable[[UnifiedMessage], Any]] = None

    @abstractmethod
    async def connect(self):
        """authenticate and establish connection/polling."""
        pass

    @abstractmethod
    async def disconnect(self):
        """Clean shutdown."""
        pass

    @abstractmethod
    async def send_message(self, target_id: str, content: str, **kwargs) -> bool:
        """Send text message."""
        pass

    @abstractmethod
    async def send_file(
        self, target_id: str, file_path: str, caption: str = None, **kwargs
    ) -> bool:
        """Send a file."""
        pass

    async def set_reaction(self, target_id: str, message_id: str, emoji: str) -> bool:
        """Set the bot's reaction on a message, replacing its previous one.

        An empty ``emoji`` removes it. Platforms without reactions return False.
        """
        return False

    @property
    def is_connected(self) -> bool:
        """True once the driver receives messages, for drivers that track it."""
        return False

    @property
    def supports_interactive(self) -> bool:
        """True if this channel can render interactive buttons."""
        return False

    async def send_options(
        self,
        target_id: str,
        text: str,
        options: list[tuple[str, str]],
        columns: int = 2,
    ) -> bool:
        """Send a message with selectable options.

        ``options`` is a list of ``(display_label, value)`` pairs where ``value``
        is the command string that will be dispatched when the user selects it.

        The default implementation falls back to a plain-text numbered list.
        Channels with button support should override this method.
        """
        lines = [text, ""]
        for label, value in options:
            lines.append(f"• {label}  ({value})")
        return await self.send_message(target_id, "\n".join(lines))

    async def prepare_incoming_message(self, message: UnifiedMessage) -> None:
        """Materialize deferred inbound data after the sender is authorized."""

    async def _invoke_callback(self, message: UnifiedMessage):
        """Helper to safely invoke the registered callback (sync or async)."""
        if self.on_message:
            if asyncio.iscoroutinefunction(self.on_message):
                await self.on_message(message)
            else:
                self.on_message(message)

    def _get_upload_path(self, filename: str) -> Path:
        """Get a standardized temp path for uploads."""
        tmp_dir = Path(tempfile.gettempdir()) / "suzent_uploads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        return tmp_dir / filename

    def set_callback(self, func: Callable[[UnifiedMessage], Any]):
        """Register the listener for incoming messages."""
        self.on_message = func
