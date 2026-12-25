"""The conversations behind the daily logs, for the dream to read.

A daily log holds one sentence per fact. When that is not enough to judge a fact, or
when a stretch went wrong and capture took no lesson from it, the dream reads the turns
themselves here. Only turns extraction has read are shown (see `processed_spans`).
"""

from dataclasses import dataclass
from typing import Optional

from suzent.memory.extraction_queue import (
    Entry,
    ExtractionQueue,
    _turns,
    format_turn,
    get_extraction_queue,
)
from suzent.memory.processed_spans import Span

PAGE_CHARS = 30000
TURN_CHARS = 15000
ARGS_CHARS = 600
OUTPUT_CHARS = 1500


@dataclass
class SourceChat:
    """One conversation with turns extracted in the requested days."""

    chat_id: str
    first_turn: int
    last_turn: int
    signal: bool

    def render(self) -> str:
        flag = " [something went wrong]" if self.signal else ""
        return f"{self.chat_id} (turns {self.first_turn}-{self.last_turn}){flag}"


@dataclass
class SourcePage:
    """Some turns of one conversation, and where the next page starts."""

    text: str
    total_turns: int
    next_turn: Optional[int]


class SourceChats:
    """Reads the chat logs through what extraction has already processed."""

    def __init__(self, queue: Optional[ExtractionQueue] = None) -> None:
        self._queue = queue or get_extraction_queue()

    def _readable_turns(self, chat_id: str, spans: list[Span]) -> list[list[Entry]]:
        entries = self._queue.view(chat_id).entries()
        return _turns([e for e in entries if any(s.covers(e["pos"]) for s in spans)])

    def in_days(self, after: str, through: str) -> list[SourceChat]:
        """Conversations extracted after *after*, through *through*.

        The ones where something went wrong come first.
        """
        chats: list[SourceChat] = []
        for chat_id, spans in self._queue.spans.read().items():
            due = [s for s in spans if after < s.date <= through]
            if not due:
                continue
            numbers = [
                number
                for number, turn in enumerate(self._readable_turns(chat_id, spans), 1)
                if any(s.covers(e["pos"]) for s in due for e in turn)
            ]
            # A deleted chat has no log left to read.
            if numbers:
                chats.append(
                    SourceChat(
                        chat_id, numbers[0], numbers[-1], any(s.signal for s in due)
                    )
                )
        return sorted(chats, key=lambda c: (not c.signal, c.chat_id))

    def days_gone_wrong(self) -> set[str]:
        """Days on which an extracted conversation held a failure or a correction."""
        return {
            span.date
            for spans in self._queue.spans.read().values()
            for span in spans
            if span.signal
        }

    def read(self, chat_id: str, from_turn: int = 1) -> Optional[SourcePage]:
        """A page of *chat_id* starting at turn *from_turn*, or None if not readable."""
        spans = self._queue.spans.read().get(chat_id)
        turns = self._readable_turns(chat_id, spans) if spans else []
        if not turns:
            return None
        parts: list[str] = []
        size = 0
        next_turn: Optional[int] = None
        for number, turn in enumerate(turns, 1):
            if number < from_turn:
                continue
            text = format_turn(
                turn,
                limit=TURN_CHARS,
                args_chars=ARGS_CHARS,
                output_chars=OUTPUT_CHARS,
                scheduled_label="SCHEDULED TASK",
            )
            text = text.replace("### Turn", f"### Turn {number}", 1)
            if parts and size + len(text) > PAGE_CHARS:
                next_turn = number
                break
            parts.append(text)
            size += len(text)
        return SourcePage("\n\n".join(parts), len(turns), next_turn)
