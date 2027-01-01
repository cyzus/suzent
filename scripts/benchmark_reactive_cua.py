"""Offline planner benchmark. From the worktree root in PowerShell:

$env:PYTHONPATH = "$PWD/src"
& D:/workspace/suzent/.venv/Scripts/python.exe -B scripts/benchmark_reactive_cua.py

Synthetic canvas changes 220 ms after input. Watch samples at +180 and
+250 ms; fallback simulates a stream stalling after the unchanged sample.
This measures the specified frame delivery schedule, not live watch FPS.
"""

import asyncio
import math
import statistics
import time
from dataclasses import dataclass
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from suzent.desktop.driver import WindowSummary
from suzent.desktop.elements import (
    THUMB_HEIGHT,
    THUMB_WIDTH,
    CaptureRegion,
    DesktopFrame,
    ElementTable,
)
from suzent.desktop.session import DesktopSession
from suzent.permissions.models import PermissionMode

N = 24
MODES = ("off", "on", "fallback")
PID, WID = 43736, 13766742
APP, TITLE = "Bench.exe", "Canvas"
REGION = CaptureRegion(0, 0, 1280, 800, 1280, 800, 1.0)
DELAY = 0.220


def pixels(level):
    buf = BytesIO()
    Image.new("RGB", (1280, 800), (level,) * 3).save(buf, "JPEG")
    return buf.getvalue(), bytes([level]) * (THUMB_WIDTH * THUMB_HEIGHT)


BEFORE, AFTER = pixels(20), pixels(180)


class Canvas:
    _zero_uia_windows = {(PID, WID)}

    def __init__(self):
        self.clicked = asyncio.Event()
        self.click_time = math.inf
        self.clicks = []
        self.full = []
        self.watch = []

    async def find_window(self, query=None, **kwargs):
        return WindowSummary(PID, WID, APP, TITLE, 0, 0, 1280, 800)

    async def click_phys_point(self, px, py, **kwargs):
        self.clicks.append((px, py))
        self.click_time = time.monotonic()
        self.clicked.set()
        return f"ok: clicked ({px},{py})"

    def frame(self, store):
        now = time.monotonic()
        jpeg, thumb = AFTER if now >= self.click_time + DELAY else BEFORE
        return DesktopFrame(
            seq=store.next_seq(),
            captured_at=now,
            region=REGION,
            jpeg=jpeg,
            thumb_luma=thumb,
            window_pid=PID,
            window_id=WID,
            app_name=APP,
            window_title=TITLE,
        )

    async def observe(self, store, **kwargs):
        frame = self.frame(store)
        self.full.append(frame)
        table = ElementTable(
            f"s-{frame.seq}", frame.seq, PID, WID, APP, TITLE, REGION, {}
        )
        store.update(frame=frame, table=table)
        return frame, table

    async def capture_frame_only(self, store, **kwargs):
        frame = self.frame(store)
        self.watch.append(frame)
        store.ring.push(frame)
        return frame


async def no_model(*args, **kwargs):
    raise AssertionError("Unexpected model call")


@dataclass
class Sample:
    ms: float
    full: int
    watch: int
    hits: int
    correct: bool
    expected_path: bool


async def trial(mode):
    driver = Canvas()
    session = DesktopSession(
        "offline-benchmark",
        driver=driver,
        decide_fn=no_model,
        verifier_fn=no_model,
        permission_mode_resolver=lambda _: PermissionMode.FULL_ACCESS,
        denial_policy_resolver=lambda *a, **kw: None,
    )
    await session.observe_for_planner(window_id=WID, include_screenshot=True)
    if mode != "off":
        await session.capture_watch_frame()
    # Count only captures during execute_lines, not baseline or watch priming.
    driver.full.clear()
    driver.watch.clear()

    async def deliver():
        await driver.clicked.wait()
        for offset in (0.180, 0.250) if mode == "on" else (0.180,):
            await asyncio.sleep(max(0, driver.click_time + offset - time.monotonic()))
            await session.capture_watch_frame()

    producer = asyncio.create_task(deliver()) if mode != "off" else None
    try:
        start = time.perf_counter()
        result = await session.execute_lines(
            ["click 410 680"],
            window_id=WID,
            allow_raw_coords=True,
            observe_after=True,
            return_post_screenshot=True,
        )
        ms = (time.perf_counter() - start) * 1000
    finally:
        if producer is not None:
            producer.cancel()
            try:
                await producer
            except asyncio.CancelledError:
                pass

    post = session.last_post_action_frame
    hits = session.last_action_timings["ring_hits"]
    correct = (
        result.startswith("ok: clicked")
        and "[NO_CHANGE]" not in result
        and len(driver.clicks) == 1
        and post is not None
        and (post.window_pid, post.window_id) == (PID, WID)
        and post.captured_at >= driver.click_time + DELAY
        and (post.jpeg, post.thumb_luma) == AFTER
    )
    expected_path = (
        len(driver.full) == (1 if mode == "on" else 2)
        and driver.full[0].jpeg == BEFORE[0]
        and len(driver.watch) == {"off": 0, "on": 2, "fallback": 1}[mode]
        and (not driver.watch or driver.watch[0].jpeg == BEFORE[0])
        and hits == int(mode == "on")
        and post is (driver.watch if mode == "on" else driver.full)[-1]
    )
    return Sample(ms, len(driver.full), len(driver.watch), hits, correct, expected_path)


async def main():
    samples = {mode: [] for mode in MODES}
    # Rotate order to distribute startup and scheduling effects across arms.
    for i in range(N):
        k = i % len(MODES)
        for mode in MODES[k:] + MODES[:k]:
            samples[mode].append(await trial(mode))

    print("Latency: wall ms (median, nearest-rank p95); counts: timed totals")
    print(
        "mode       n   p50_ms   p95_ms  full  watch  total  hits  correct  expected_path"
    )
    for mode, rows in samples.items():
        times = sorted(r.ms for r in rows)
        full = sum(r.full for r in rows)
        watch = sum(r.watch for r in rows)
        print(
            f"{mode:9} {N:2} {statistics.median(times):8.2f} "
            f"{times[math.ceil(0.95 * N) - 1]:8.2f} {full:5} {watch:6} "
            f"{full + watch:6} {sum(r.hits for r in rows):5} "
            f"{sum(r.correct for r in rows):8} {sum(r.expected_path for r in rows):14}"
        )
    return int(
        any(
            not (r.correct and r.expected_path)
            for rows in samples.values()
            for r in rows
        )
    )


if __name__ == "__main__":
    # Session can query Win32 focus independently of the injected driver.
    with patch(
        "suzent.desktop.session._is_win32_hwnd_foreground", lambda wid: wid == WID
    ):
        raise SystemExit(asyncio.run(main()))
