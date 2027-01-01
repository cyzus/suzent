"""Run with PYTHONPATH=src; argument: path to MiniSkydive/skydive-arena. A1 only."""

import asyncio
import json
import time
import argparse
import io
from pathlib import Path
from collections import deque
from PIL import Image
from playwright.async_api import async_playwright
from pydantic_ai import Agent, BinaryContent
from pydantic import BaseModel, Field
from suzent.core.model_factory import create_pydantic_ai_model, build_thinking_settings


class Pick(BaseModel):
    key: int = Field(ge=0, le=7)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Paid visual A1 benchmark: sends game frames to the chosen provider."
    )
    parser.add_argument("arena", type=Path)
    parser.add_argument("--task", choices=["A1"], default="A1")
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--interval-ms", type=int, default=210)
    parser.add_argument("--max-calls", type=int, default=60)
    parser.add_argument("--seconds", type=int, default=390)
    parser.add_argument("--allow-model", action="store_true", required=True)
    args = parser.parse_args(argv)
    if (
        not (args.arena / "cups.html").is_file()
        or not args.model.strip()
        or min(args.interval_ms, args.max_calls, args.seconds) < 1
    ):
        parser.error("Need cups.html, model ID and positive budgets")
    return args


async def timed_decision(request, *, timeout):
    try:
        return await asyncio.wait_for(request, timeout=timeout)
    except TimeoutError:
        # Never dispatch a late prediction. The next iteration uses fresh frames.
        return None


async def main(args):
    mid = args.model
    args.out.mkdir(parents=True, exist_ok=False)
    actor = Agent(
        create_pydantic_ai_model(mid),
        output_type=Pick,
        retries=0,
        model_settings=build_thinking_settings(
            False, provider_id=mid.partition("/")[0]
        ),
    )
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=["--mute-audio"])
        page = await browser.new_page(
            viewport={"width": 1280, "height": 800}, offline=True
        )
        page.set_default_timeout(4000)
        await page.goto(
            (args.arena.resolve() / "cups.html").as_uri() + "?lang=en&role=agent"
        )
        await page.get_by_text("Skydive prompt", exact=True).first.click()
        prompt = await page.locator("textarea:visible").first.input_value()
        assert prompt.strip()
        await page.get_by_text("Done", exact=True).first.click()
        await page.locator("#btnStart").click()
        start = time.monotonic()
        frames = deque(maxlen=24)
        calls = []

        async def capture():
            while True:
                raw = await page.screenshot(type="jpeg", quality=80)
                frames.append((time.monotonic() - start, raw))
                await asyncio.sleep(args.interval_ms / 1000)

        watcher = asyncio.create_task(capture())

        def montage(batch):
            sheet = Image.new("RGB", (1440, 225 * ((len(batch) + 3) // 4)))
            for i, (_, raw) in enumerate(batch):
                sheet.paste(
                    Image.open(io.BytesIO(raw)).resize((360, 225)),
                    (360 * (i % 4), 225 * (i // 4)),
                )
            out = io.BytesIO()
            sheet.save(out, "JPEG", quality=85)
            return BinaryContent(data=out.getvalue(), media_type="image/jpeg")

        await asyncio.sleep(5)
        try:
            while (
                time.monotonic() - start < args.seconds and len(calls) < args.max_calls
            ):
                if await page.locator("#resultsCard").is_visible():
                    break
                batch = list(frames)
                if watcher.done():
                    await watcher
                if not batch:
                    raise RuntimeError("No visual frames captured")
                t = time.monotonic()
                response = await timed_decision(
                    actor.run(
                        [
                            prompt
                            + "\nFirst image: recent frames in chronological row order. Last image: latest frame. Only answer on a visible pick cue. Use key 0 to wait or 1-7 to choose the most likely cup. Previous key events (seconds, key): "
                            + str(
                                [(r["at"], r["key"]) for r in calls if r["key"]][-3:]
                            ),
                            montage(batch),
                            BinaryContent(data=batch[-1][1], media_type="image/jpeg"),
                        ]
                    ),
                    timeout=min(24, max(0, args.seconds - (time.monotonic() - start))),
                )
                if response is None:
                    now = time.monotonic()
                    calls.append(
                        dict(
                            at=round(now - start, 3),
                            key=0,
                            latency=round(now - t, 3),
                            timeout=True,
                            input=None,
                            output=None,
                        )
                    )
                    continue
                k = response.output.key
                elapsed = time.monotonic() - t
                if await page.locator("#resultsCard").is_visible():
                    k = 0
                if k:
                    await page.keyboard.press(str(k))
                u = response.usage()
                calls.append(
                    dict(
                        at=round(time.monotonic() - start, 3),
                        key=k,
                        latency=round(elapsed, 3),
                        input=u.input_tokens,
                        output=u.output_tokens,
                    )
                )
                if k:
                    await asyncio.sleep(3)
                else:
                    await asyncio.sleep(0.35)
            await page.locator("#resultsCard").wait_for(state="visible", timeout=20000)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
            (args.out / "calls.json").write_text(
                json.dumps(
                    dict(
                        model=mid,
                        task=args.task,
                        interval_ms=args.interval_ms,
                        max_calls=args.max_calls,
                        seconds=args.seconds,
                        prompt=prompt,
                        calls=calls,
                    ),
                    indent=2,
                ),
                "utf8",
            )
        await page.screenshot(path=args.out / "final.png")
        print(
            "calls",
            len(calls),
            "result",
            (await page.locator("#resultsCard").inner_text())[:400],
        )
        print("buttons", await page.locator("#resultsCard button").all_text_contents())
        await page.locator("#btnRecords").click(force=True)
        async with page.expect_download() as event:
            await page.locator("#btnExportAll").click()
        await (await event.value).save_as(args.out / "export.json")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(parse_args()))
