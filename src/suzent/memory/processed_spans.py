"""Which stretches of each chat memory extraction has read.

The dream may go back to the conversation behind a daily log. It may only read what
extraction already read, so turns said with memory switched off stay out of its reach:
extraction skips them, and a skipped stretch is never recorded here.
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, TypeAdapter, ValidationError

from suzent.logger import get_logger
from suzent.memory.sync_conflicts import atomic_write_text

logger = get_logger(__name__)

SPANS_FILE = ".memory_spans.json"
RETENTION_DAYS = 90

# (event seq, index within that event), as in the extraction cursors.
type Position = tuple[int, int]


class Span(BaseModel):
    """Messages after *start*, through *end*, extracted on *date* (UTC)."""

    date: str
    start: Position
    end: Position
    # The stretch shows a failure, or the user correcting the agent.
    signal: bool = False

    def covers(self, position: Position) -> bool:
        return self.start < position <= self.end


type SpanMap = dict[str, list[Span]]

_SPANS: TypeAdapter[SpanMap] = TypeAdapter(dict[str, list[Span]])


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class ProcessedSpans:
    """The spans file, kept next to the extraction cursors."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> SpanMap:
        try:
            return _SPANS.validate_json(self._path.read_bytes())
        except FileNotFoundError:
            return {}
        except (OSError, ValidationError) as e:
            logger.warning(f"Unreadable memory spans; starting over: {e}")
            return {}

    def add(
        self, chat_id: str, start: Position, end: Position, *, signal: bool = False
    ) -> None:
        """Record one extracted stretch and forget those past the retention."""
        day = today()
        cutoff = (date.fromisoformat(day) - timedelta(days=RETENTION_DAYS)).isoformat()
        spans = {
            key: kept
            for key, rows in self.read().items()
            if (kept := [row for row in rows if row.date >= cutoff])
        }
        rows = spans.setdefault(chat_id, [])
        last: Optional[Span] = rows[-1] if rows else None
        if last and last.date == day and last.end == start:
            last.end = end
            last.signal = last.signal or signal
        else:
            rows.append(Span(date=day, start=start, end=end, signal=signal))
        data = {
            key: [row.model_dump() for row in value] for key, value in spans.items()
        }
        atomic_write_text(self._path, json.dumps(data))
