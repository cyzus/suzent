"""Small state machine used by the service memory watchdog."""

from __future__ import annotations

from dataclasses import dataclass

MIB = 1024 * 1024
DEFAULT_FLOOR_BYTES = 2048 * MIB
BASELINE_FACTOR = 2


@dataclass
class ResourceGuard:
    """Trip after the process stays over its memory limit for several samples.

    With no fixed ``max_rss_bytes`` the limit follows the first sample: a
    large notebook or many providers raise the normal footprint well past any
    one number, so only growth to ``BASELINE_FACTOR`` times where the service
    settled (and at least ``floor_bytes``) counts as a leak.
    """

    max_rss_bytes: int | None = None
    consecutive_limit: int = 5
    floor_bytes: int = DEFAULT_FLOOR_BYTES
    consecutive_over_limit: int = 0

    def observe(self, rss_bytes: int, busy: bool = False) -> bool:
        """Return True once the process stays over its limit long enough.

        A busy service keeps counting but does not trip, so a recycle never
        cuts a running turn short.
        """
        if self.max_rss_bytes is None:
            self.max_rss_bytes = max(self.floor_bytes, rss_bytes * BASELINE_FACTOR)
        if rss_bytes > self.max_rss_bytes:
            self.consecutive_over_limit += 1
        else:
            self.consecutive_over_limit = 0
        return not busy and self.consecutive_over_limit >= self.consecutive_limit
