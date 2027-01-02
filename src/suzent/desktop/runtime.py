"""Bounded single-window execution. Never inherit outer tool approval."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
import time

from suzent.permissions.models import PermissionMode
from .actor import WorkingContext, valid_line
from .elements import (
    DesktopFrame,
    THUMB_WIDTH,
    THUMB_HEIGHT,
    frame_has_major_layout_shift,
)
from .conditions import matches_canvas
from .elements import ElementTable
from .session import CanvasStream, DesktopSession


def _target_changed(before: DesktopFrame, after: DesktopFrame, line: str) -> bool:
    """Ignore distant animation, never a changed pointer destination."""
    if line.startswith("scroll "):
        return frame_has_major_layout_shift(before, after)
    _, x, y = line.split()
    cx = round(int(x) * (THUMB_WIDTH - 1) / 1000)
    cy = round(int(y) * (THUMB_HEIGHT - 1) / 1000)
    for row in range(max(0, cy - 2), min(THUMB_HEIGHT, cy + 3)):
        for col in range(max(0, cx - 3), min(THUMB_WIDTH, cx + 4)):
            i = row * THUMB_WIDTH + col
            if abs(before.thumb_luma[i] - after.thumb_luma[i]) > 12:
                return True
    return False


async def _sample_canvas(
    session: DesktopSession,
    stream: CanvasStream,
    table: ElementTable,
    source: DesktopFrame,
    version: DesktopFrame | None,
    candidates: tuple[str, ...],
    prediction: asyncio.Task[int],
    invalid: set[str],
    epoch: int,
) -> bool:
    """Latch changes per candidate for this prediction, even past ring eviction."""
    app, wid = stream.app, stream.window_id
    args = {"action": "observe", "app": app, "window_id": wid}
    ring = session.store.ring
    if version and version.captured_at > source.captured_at:
        return False

    def blocked() -> bool:
        return session._aborted_since(epoch) or bool(
            session.denial_reason(action="observe", args=args)
        )

    while not prediction.done():
        # Skip extra work for fast selectors. Pace after completion, not start.
        await asyncio.wait((prediction,), timeout=0.2)
        if prediction.done():
            break
        try:
            async with session._lock:
                if (
                    blocked()
                    or (table.pid, wid) not in session.driver._zero_uia_windows
                ):
                    return False
                win = await session._resolve_active_scope_window(app, wid)
                if (
                    not win
                    or win.window_id != wid
                    or win.pid != table.pid
                    or not await session._is_window_foreground(win)
                    or blocked()
                    or ring.newest() is not version
                ):
                    return False
                since = time.monotonic()
                sample = await session.driver.capture_frame_only(
                    session.store, app=app, window_id=wid, full_desktop_frame=False
                )
                if (
                    sample is not None
                    and sample.window_pid == table.pid
                    and sample.window_id == wid
                    and sample.region != table.region
                    and not blocked()
                    and await session._is_window_foreground(win)
                ):
                    # Off-primary capture can return a desktop-sized frame. Never
                    # share it. Defer to the scoped recheck before dispatch.
                    if ring.newest() is not version and ring.newest() is not sample:
                        return False
                    version = ring.newest()
                    break
                if (
                    not sample
                    or not matches_canvas(sample, table, since)
                    or sample.window_title != source.window_title
                    or not await session._is_window_foreground(win)
                    or blocked()
                ):
                    return False
                # Native capture publishes directly. Support return-only drivers too.
                if ring.newest() is version:
                    ring.push(sample)
                if ring.newest() is not sample:
                    return False
                version = sample
                invalid.update(
                    line for line in candidates if _target_changed(source, sample, line)
                )
                stream.latest = sample
                stream.ready.set()
        except Exception:
            return False
    if not prediction.done():
        await asyncio.wait((prediction,))
    return not blocked() and ring.newest() is version


async def perform(
    session: DesktopSession,
    actor: Callable[[WorkingContext, bytes], Awaitable[int]],
    ctx: WorkingContext,
    *,
    app: str,
    window_id: int,
    mode: PermissionMode,
) -> tuple[str, DesktopFrame | None]:
    if (
        session.reactive_owner is not None
        or session._lock.locked()
        or session._capture_lock.locked()
    ):
        return "stopped: desktop busy", None
    if mode not in (PermissionMode.AUTO, PermissionMode.FULL_ACCESS):
        return "denied: use act for individually reviewed steps", None
    if (
        not app.strip()
        or window_id <= 0
        or not 1 <= len(ctx.remaining) <= 5
        or not all(map(valid_line, ctx.remaining))
    ):
        return "invalid_argument: invalid action scope", None
    epoch = session._abort_epoch
    session.reactive_owner = asyncio.current_task()
    session._perform_active = True
    session._abort_event.clear()
    session.reactive_status = "Observing target window"
    deadline = time.monotonic() + 30
    try:
        frame, table, _ = await session.observe_for_planner(
            app=app, window_id=window_id, include_screenshot=True
        )
        if not frame or table is None or not table.pid or table.window_id != window_id:
            return "stopped: no scoped observation", None

        def matches(cur: DesktopFrame | None) -> bool:
            return bool(
                cur
                and cur.jpeg
                and cur.window_id == window_id
                and cur.window_pid == table.pid
                and cur.region == table.region
                and len(cur.thumb_luma) == THUMB_WIDTH * THUMB_HEIGHT
            )

        for _ in range(6):
            if not matches(frame) or session._aborted_since(epoch):
                return "stopped: cancelled or scope changed", None
            if time.monotonic() >= deadline:
                break
            session.reactive_status = (
                f"Checking screen after {len(ctx.executed)} actions"
            )
            capture = getattr(session.driver, "capture_frame_only", None)
            canvas = (
                not len(table)
                and callable(capture)
                and (table.pid, window_id)
                in getattr(session.driver, "_zero_uia_windows", ())
            )
            invalid: set[str] = set()
            prediction = asyncio.create_task(actor(ctx, frame.jpeg))
            stop = asyncio.create_task(session._abort_event.wait())
            tasks = [prediction, stop]
            if canvas:
                stream = CanvasStream(app, window_id, asyncio.Event())
                session._canvas_stream = stream
                sampler = asyncio.create_task(
                    _sample_canvas(
                        session,
                        stream,
                        table,
                        frame,
                        session.store.ring.newest(),
                        ctx.remaining,
                        prediction,
                        invalid,
                        epoch,
                    )
                )
                tasks.append(sampler)
            try:
                # Drain any in-flight sample before rechecking, never race dispatch.
                done, _ = await asyncio.wait(
                    (sampler if canvas else prediction, stop),
                    timeout=max(0, deadline - time.monotonic()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if session._aborted_since(epoch) or not done:
                    break
                if canvas and not sampler.result():
                    return "stopped: canvas or target changed", None
                index = prediction.result()
            finally:
                if canvas:
                    session._canvas_stream = None
                    stream.ready.set()
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            if session._aborted_since(epoch):
                return "stopped: interrupted", None
            if index == 0:
                return (
                    f"ok: actor reports expected outcome after {len(ctx.executed)} actions; check image",
                    frame,
                )
            if not 1 <= index <= len(ctx.remaining):
                return "stopped: replan or verify manually", frame
            if canvas:
                if ctx.remaining[index - 1] in invalid:
                    return "stopped: canvas or target changed", None
                # Only recheck pixels on a known foreground canvas. Do not reuse
                # the actor's old image or accept a desktop-sized fallback crop.
                args = {"action": "observe", "app": app, "window_id": window_id}
                if session.denial_reason(action="observe", args=args):
                    return "denied: observation blocked", None
                async with session._lock:
                    win = await session._resolve_active_scope_window(app, window_id)
                    if (
                        win is None
                        or win.window_id != window_id
                        or win.pid != table.pid
                        or not await session._is_window_foreground(win)
                    ):
                        return "stopped: window or focus changed", None
                    since = time.monotonic()
                    fresh = await capture(
                        session.store,
                        app=app,
                        window_id=window_id,
                        full_desktop_frame=False,
                    )
                # A partial/off-primary window can yield a desktop-sized frame.
                # Reacquire the scoped observation outside the non-reentrant lock.
                if (
                    fresh is not None
                    and fresh.window_id == window_id
                    and fresh.window_pid == table.pid
                    and fresh.region != table.region
                ):
                    fresh, scoped, _ = await session.observe_for_planner(
                        app=app, window_id=window_id, include_screenshot=True
                    )
                    if (
                        scoped is None
                        or len(scoped)
                        or scoped.window_id != window_id
                        or scoped.pid != table.pid
                    ):
                        return "stopped: canvas scope changed", None
                if (
                    not matches(fresh)
                    or fresh.captured_at < since
                    or fresh.window_title != frame.window_title
                    or not await session._is_window_foreground(win)
                    or _target_changed(frame, fresh, ctx.remaining[index - 1])
                ):
                    return "stopped: canvas or target changed", None
            else:
                fresh, _, _ = await session.observe_for_planner(
                    app=app, window_id=window_id, include_screenshot=True
                )
                if not matches(fresh) or frame_has_major_layout_shift(frame, fresh):
                    return "stopped: window or layout changed", None
            if session._aborted_since(epoch) or time.monotonic() >= deadline:
                break
            line = ctx.remaining[index - 1]
            session.reactive_status = f"Action {len(ctx.executed) + 1}: {line}"
            result = await session.execute_lines(
                [line],
                app=app,
                window_id=window_id,
                allow_raw_coords=True,
                approved_by_tool_gate=False,
                mode_override=mode,
                observe_after=True,
                return_post_screenshot=True,
            )
            if not result.startswith("ok:") or any(
                tag in result for tag in ("[NO_CHANGE", "[WARN", "[NEW_WINDOW")
            ):
                return "stopped: " + result[:200], None
            ctx = replace(
                ctx,
                remaining=ctx.remaining[: index - 1] + ctx.remaining[index:],
                executed=(*ctx.executed, line),
            )
            frame = session.last_post_action_frame
        return "stopped: interrupted or dispatch budget exhausted", None
    finally:
        session.reactive_status = ""
        session._perform_active = False
        session.reactive_owner = None
