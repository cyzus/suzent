"""The conversations behind the daily logs, for the dream to read.

A daily log holds one sentence per fact. When that is not enough to judge a fact, or
when a stretch went wrong and capture took no lesson from it, the dream reads the turns
themselves, exported as text files it opens with its ordinary file tools. Only turns
extraction has read are shown (see `processed_spans`), so the chat logs, which also hold
what was said with memory off, are never handed over as they are.
"""

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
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
    # The latest day (UTC) it was extracted on, among the days asked for.
    date: str = ""

    def render(self) -> str:
        flag = " [something went wrong]" if self.signal else ""
        return f"{self.chat_id} (turns {self.first_turn}-{self.last_turn}, {self.date}){flag}"


@dataclass
class SourcePage:
    """Some turns of one conversation, and where the next page starts."""

    next_turn: Optional[int] = None
    # The rendered turns by number.
    turns: dict[int, str] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n\n".join(self.turns.values())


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
                        chat_id,
                        numbers[0],
                        numbers[-1],
                        any(s.signal for s in due),
                        max(s.date for s in due),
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

    def turns(self, chat_id: str) -> dict[int, str]:
        """The readable turns of *chat_id* as text, by number."""
        spans = self._queue.spans.read().get(chat_id)
        if not spans:
            return {}
        return {
            number: format_turn(
                turn,
                limit=TURN_CHARS,
                args_chars=ARGS_CHARS,
                output_chars=OUTPUT_CHARS,
                scheduled_label="SCHEDULED TASK",
            ).replace("### Turn", f"### Turn {number}", 1)
            for number, turn in enumerate(self._readable_turns(chat_id, spans), 1)
        }

    def read(
        self, chat_id: str, from_turn: int = 1, through_turn: Optional[int] = None
    ) -> SourcePage:
        """A page of *chat_id* from turn *from_turn*, holding at least one turn."""
        page = SourcePage()
        size = 0
        for number, text in self.turns(chat_id).items():
            if number < from_turn or (through_turn and number > through_turn):
                continue
            if page.turns and size + len(text) > PAGE_CHARS:
                page.next_turn = number
                break
            page.turns[number] = text
            size += len(text)
        return page

    def export(self, chats: list[SourceChat], folder: Path) -> dict[str, str]:
        """Write *chats* to *folder*, one file each, replacing what is there.

        Returns the file name of each chat id.
        """
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        names: dict[str, str] = {}
        for number, chat in enumerate(chats, 1):
            stem = re.sub(r"[^\w-]+", "-", chat.chat_id)[:80]
            name = names[chat.chat_id] = f"{number:03}-{stem}.md"
            text = "\n\n".join(self.turns(chat.chat_id).values())
            (folder / name).write_text(text + "\n", encoding="utf-8")
        return names
