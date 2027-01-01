"""Run python scripts/benchmark_cua_local.py with Playwright Chromium installed.
Synthetic data only. Browser input is isolated; no desktop screenshots or cloud calls.
"""

import argparse
import asyncio
import io
import json
import math
import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch


def stats(values):
    return dict(
        n=len(values),
        p50_ms=round(statistics.median(values), 3),
        p95_ms=round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 3),
        samples_ms=[round(x, 3) for x in values],
    )


def measure(fn, n=20):
    fn()
    values = []
    for _ in range(n):
        start = time.perf_counter()
        fn()
        values.append((time.perf_counter() - start) * 1000)
    return stats(values)


def local(directory, report):
    from PIL import Image
    from suzent.database import ChatDatabase
    from suzent.desktop.driver import encode_screenshot_jpeg_and_thumb
    from suzent.desktop.session import resolve_chat_desktop_denial

    db = ChatDatabase(str(directory / "chats.db"))
    try:
        with patch("suzent.database.get_database", return_value=db):
            for size in (0, 10, 50, 150):
                cid = db.create_chat(
                    title="synthetic",
                    config={"tool_approval_policy": {"desktop": "always_deny"}},
                    messages=[
                        {"role": "user", "content": str(i) + "x" * (1024 * 1024 - 4)}
                        for i in range(size)
                    ],
                )

                def policy(cid=cid):
                    assert resolve_chat_desktop_denial(cid)

                def full(cid=cid):
                    assert (
                        db.get_chat(cid).config["tool_approval_policy"]["desktop"]
                        == "always_deny"
                    )

                report[f"config_{size}MiB"] = measure(policy)
                report[f"full_{size}MiB"] = measure(full, 5)
                db.merge_chat_config(cid, {"tool_approval_policy": {}})
                assert resolve_chat_desktop_denial(cid) is None
    finally:
        db.engine.dispose()
    for w, h in [(1920, 1080), (2560, 1440), (3840, 2160)]:
        buf = io.BytesIO()
        img = Image.linear_gradient("L").resize((w, h)).convert("RGB")
        img.save(buf, format="PNG")
        raw = buf.getvalue()
        report[f"encode_{h}p"] = measure(
            lambda raw=raw: encode_screenshot_jpeg_and_thumb(raw)
        )


async def canvas(report):
    from playwright.async_api import async_playwright
    from PIL import Image
    from suzent.desktop.runtime import perform
    from suzent.desktop.actor import WorkingContext
    from suzent.desktop.session import DesktopSession
    from suzent.desktop.driver import encode_screenshot_jpeg_and_thumb
    from suzent.desktop.elements import CaptureRegion, DesktopFrame, ElementTable
    from suzent.permissions.models import PermissionMode

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        try:
            page = await browser.new_page(
                viewport={"width": 960, "height": 600}, offline=True
            )
            await page.set_content("""<body style="margin:0"><canvas id="c" width="960" height="600"></canvas><script>
            const g=c.getContext('2d');let x,y,blocked;
            window.draw=([a,b,phase])=>{x=a;y=b;blocked=phase==='cover';if(phase==='move')x+=200;
            g.fillStyle=phase==='background'?'#777':'#111';g.fillRect(0,0,960,600);
            g.fillStyle='#fff';g.fillRect(x-60,y-45,120,90);
            if(blocked){g.fillStyle='#555';g.fillRect(x-70,y-55,140,110)}};
            c.onclick=e=>{window.clicks++;window.hit=!blocked&&Math.abs(e.clientX-x)<60&&Math.abs(e.clientY-y)<45};
            </script>""")
            rng = random.Random(1277)
            region = CaptureRegion(0, 0, 960, 600, 960, 600, 1.0)
            table = ElementTable("canvas", 1, 7, 8, "Test", "Test", region, {})
            session = DesktopSession("isolated")
            session._denial_policy_resolver = lambda *a, **kw: None
            session._resolve_active_scope_window = AsyncMock(
                return_value=SimpleNamespace(pid=7, window_id=8)
            )
            session._is_window_foreground = AsyncMock(return_value=True)
            session.driver._zero_uia_windows = {(7, 8)}

            async def capture(*a, **kw):
                ts = time.monotonic()
                jpeg, _, _, thumb = encode_screenshot_jpeg_and_thumb(
                    await page.screenshot()
                )
                return DesktopFrame(1, jpeg, region, ts, thumb, 7, 8)

            async def observe(**kw):
                return await capture(), table, ""

            async def dispatch(lines, **kw):
                _, x, y = lines[0].split()
                await page.mouse.click(int(x) * 0.96, int(y) * 0.6)
                session.last_post_action_frame = await capture()
                return "ok: clicked"

            session.driver.capture_frame_only = capture
            session.observe_for_planner = observe
            session.execute_lines = dispatch
            for mode in ["static", "background", "move", "cover"]:
                times = []
                correct = clicks = hits = 0
                for _ in range(20):
                    x, y = rng.randrange(120, 650), rng.randrange(100, 490)
                    await page.evaluate("()=>{window.hit=false;window.clicks=0}")
                    await page.evaluate("args=>draw(args)", [x, y, "initial"])
                    start = time.perf_counter()
                    initial = await capture()
                    # Generate candidate using pixels, not the page's target position.
                    bbox = (
                        Image.open(io.BytesIO(initial.jpeg))
                        .convert("L")
                        .point(lambda v: 255 if v > 220 else 0)
                        .getbbox()
                    )
                    assert bbox
                    a, b, d, e = bbox
                    line = f"click {round((a + d) / 1.92)} {round((b + e) / 1.2)}"

                    async def choose(ctx, jpeg, mode=mode, x=x, y=y):
                        if ctx.executed:
                            return 0
                        await page.evaluate("args=>draw(args)", [x, y, mode])
                        return 1

                    status, _ = await perform(
                        session,
                        choose,
                        WorkingContext("select white rectangle", "selected", (line,)),
                        app="Test",
                        window_id=8,
                        mode=PermissionMode.AUTO,
                    )
                    times.append((time.perf_counter() - start) * 1000)
                    n, hit = await page.evaluate("()=>[window.clicks,window.hit]")
                    clicks += n
                    hits += int(hit)
                    correct += int(
                        (n == 1 and hit and status.startswith("ok:"))
                        if mode in ("static", "background")
                        else (
                            n == 0
                            and status.startswith(
                                (
                                    "stopped: canvas or target changed",
                                    "stopped: window or layout changed",
                                )
                            )
                        )
                    )
                report[mode] = {
                    **stats(times),
                    "correct": correct,
                    "clicks": clicks,
                    "hits": hits,
                }
        finally:
            await browser.close()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=["all", "canvas", "l1"], default="all")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit nonzero for missed targets or unsafe clicks",
    )
    args = parser.parse_args()
    data = {}
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["SUZENT_DATA_DIR"] = tmp
        if args.task != "canvas":
            local(Path(tmp), data)
        if args.task != "l1":
            asyncio.run(canvas(data))
    print(json.dumps(data))
    if args.strict and any(
        row.get("correct", row["n"]) != row["n"] for row in data.values()
    ):
        sys.exit(1)
