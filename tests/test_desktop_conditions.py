import asyncio
import time
from dataclasses import replace

import pytest

from suzent.desktop.conditions import wait_canvas_frame
from suzent.desktop.elements import (
    THUMB_HEIGHT,
    THUMB_WIDTH,
    CaptureRegion,
    DesktopFrame,
    ElementTable,
    FrameRing,
)


@pytest.mark.asyncio
async def test_canvas_wait_scope_and_freshness():
    ring = FrameRing()
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    table = ElementTable("initial", 1, 7, 8, "Test", "Test", region, {})
    since = time.monotonic()
    frame = DesktopFrame(
        2, b"jpeg", region, since, bytes(THUMB_HEIGHT * THUMB_WIDTH), 7, 8
    )
    abort = asyncio.Event()
    for invalid in (
        replace(frame, window_pid=9),
        replace(frame, window_id=9),
        replace(frame, region=replace(region, x=1)),
        replace(frame, jpeg=b""),
        replace(frame, captured_at=since - 1),
        replace(frame, thumb_luma=b""),
    ):
        ring.push(frame)
        ring.push(invalid)
        assert (
            await wait_canvas_frame(ring, table, since=since, timeout=0, abort=abort)
            is None
        )
    ring.push(frame)
    assert (
        await wait_canvas_frame(
            ring, table, since=since, timeout=0.01, abort=abort, changed_from=frame
        )
        is None
    )
    assert (
        await wait_canvas_frame(ring, table, since=since, timeout=0, abort=abort)
        is frame
    )
    waiting = asyncio.create_task(
        wait_canvas_frame(
            ring, table, since=since, timeout=10, abort=abort, changed_from=frame
        )
    )
    await asyncio.sleep(0)
    abort.set()
    assert await asyncio.wait_for(waiting, 1) is None
