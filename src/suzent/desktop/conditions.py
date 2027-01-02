"""Bounded, cancellable canvas reaction checks. Never authorizes an action."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from .elements import (
    THUMB_HEIGHT,
    THUMB_WIDTH,
    DesktopFrame,
    ElementTable,
    FrameRing,
    frame_has_visual_change,
)


def validate_perform_options(
    expected_title: str | None, after_action_wait: str | None
) -> None:
    if expected_title is not None and not (
        isinstance(expected_title, str)
        and expected_title.strip()
        and len(expected_title) <= 400
    ):
        raise ValueError(
            "expected_title requires an exact nonblank title up to 400 characters"
        )
    if after_action_wait is not None:
        if (
            not isinstance(after_action_wait, str)
            or len(after_action_wait) > 100
            or len(after_action_wait.splitlines()) != 1
        ):
            raise ValueError("after_action_wait requires a single region wait")
        RegionWait.parse(after_action_wait)


def matches_canvas(frame: DesktopFrame, table: ElementTable, since: float) -> bool:
    return bool(
        table.pid
        and table.window_id
        and not len(table)
        and frame.window_pid == table.pid
        and frame.window_id == table.window_id
        and frame.region == table.region
        and frame.jpeg
        and len(frame.thumb_luma) == THUMB_WIDTH * THUMB_HEIGHT
        and since <= frame.captured_at <= time.monotonic()
    )


async def wait_canvas_frame(
    ring: FrameRing,
    table: ElementTable,
    *,
    since: float,
    timeout: float,
    abort: asyncio.Event,
    changed_from: DesktopFrame | None = None,
) -> DesktopFrame | None:
    """Use only the newest frame; a newer foreign window invalidates older hits."""

    def ready(frame: DesktopFrame) -> bool:
        return (
            frame is ring.newest()
            and matches_canvas(frame, table, since)
            and (changed_from is None or frame_has_visual_change(changed_from, frame))
        )

    if abort.is_set():
        return None
    pending = asyncio.create_task(ring.wait_for(ready, timeout_s=timeout))
    stopped = asyncio.create_task(abort.wait())
    try:
        await asyncio.wait((pending, stopped), return_when=asyncio.FIRST_COMPLETED)
        if abort.is_set():
            return None
        frame = pending.result()
        return frame if frame is not None and ready(frame) else None
    finally:
        pending.cancel()
        stopped.cancel()
        await asyncio.gather(pending, stopped, return_exceptions=True)


@dataclass(frozen=True)
class RegionWait:
    verb: str
    box: tuple[int, int, int, int]
    timeout_ms: int
    stable_ms: int

    @classmethod
    def parse(cls, line: str) -> "RegionWait":
        verb, *args = line.lower().split()
        stable = verb == "wait_stable"
        if verb not in {"wait_change", "wait_stable"} or not (
            4 <= len(args) <= (6 if stable else 5)
            and all(a.isascii() and a.isdecimal() and len(a) <= 4 for a in args)
        ):
            raise ValueError(
                "Expected wait_change|wait_stable x0 y0 x1 y1 [timeout_ms] [stable_ms]"
            )
        x0, y0, x1, y1, *times = map(int, args)
        timeout = times[0] if times else 2000
        quiet = times[1] if len(times) > 1 else min(250, timeout // 2)
        if not (0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000):
            raise ValueError("Expected ordered region corners in 0..1000")
        if not (100 <= timeout <= 5000 and 50 <= quiet < timeout):
            raise ValueError(
                "Expected timeout 100..5000ms and stability 50ms to below timeout"
            )
        return cls(verb, (x0, y0, x1, y1), timeout, quiet)

    def pixels(self, frame: DesktopFrame) -> bytes:
        x0, y0, x1, y1 = self.box
        left = x0 * THUMB_WIDTH // 1000
        right = (x1 * THUMB_WIDTH + 999) // 1000
        top = y0 * THUMB_HEIGHT // 1000
        bottom = (y1 * THUMB_HEIGHT + 999) // 1000
        return b"".join(
            frame.thumb_luma[row + left : row + right]
            for row in range(top * THUMB_WIDTH, bottom * THUMB_WIDTH, THUMB_WIDTH)
        )


async def wait_region(
    spec: RegionWait,
    ring: FrameRing,
    table: ElementTable,
    capture: Callable[[], Awaitable[DesktopFrame | None]],
    abort: asyncio.Event,
    baseline: DesktopFrame | None = None,
) -> bool:
    """Compare fresh samples against a fixed change or rolling stability anchor."""
    since = time.monotonic()

    def valid(frame: DesktopFrame | None, floor: float) -> bool:
        return bool(
            frame
            and frame.jpeg
            and table.pid
            and table.window_id
            and frame.window_pid == table.pid
            and frame.window_id == table.window_id
            and frame.region == table.region
            and len(frame.thumb_luma) == THUMB_WIDTH * THUMB_HEIGHT
            and floor <= frame.captured_at <= time.monotonic()
        )

    async def poll() -> bool:
        anchor = None
        change = spec.verb == "wait_change"
        if change and baseline is not None and valid(baseline, since - 1.2):
            anchor = spec.pixels(baseline)
        last = since
        quiet_since = since
        while not abort.is_set():
            frame = ring.newest()
            if not valid(frame, last) or frame.captured_at <= last:
                frame = await capture()
            if abort.is_set():
                return False
            if not valid(frame, last) or frame.captured_at <= last:
                if not change:
                    anchor = None
            else:
                last = frame.captured_at
                pixels = spec.pixels(frame)
                if anchor is None:
                    anchor, quiet_since = pixels, last
                elif sum(
                    abs(a - b) for a, b in zip(anchor, pixels, strict=True)
                ) >= 3 * len(pixels):
                    if change:
                        return True
                    anchor, quiet_since = pixels, last
                elif not change and last - quiet_since >= spec.stable_ms / 1000:
                    return True
            await asyncio.sleep(0.05)
        return False

    if abort.is_set():
        return False
    pending = asyncio.create_task(poll())
    stopped = asyncio.create_task(abort.wait())
    try:
        done, _ = await asyncio.wait(
            (pending, stopped),
            timeout=spec.timeout_ms / 1000,
            return_when=asyncio.FIRST_COMPLETED,
        )
        return not abort.is_set() and pending in done and pending.result()
    finally:
        pending.cancel()
        stopped.cancel()
        await asyncio.gather(pending, stopped, return_exceptions=True)
