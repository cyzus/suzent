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
from .session import DesktopSession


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


async def perform(
    session: DesktopSession,
    actor: Callable[[WorkingContext, bytes], Awaitable[int]],
    ctx: WorkingContext,
    *,
    app: str,
    window_id: int,
    mode: PermissionMode,
) -> tuple[str, DesktopFrame | None]:
    if session.reactive_owner is not None or session._lock.locked():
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
            prediction = asyncio.create_task(actor(ctx, frame.jpeg))
            stop = asyncio.create_task(session._abort_event.wait())
            try:
                await asyncio.wait(
                    (prediction, stop),
                    timeout=max(0, deadline - time.monotonic()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if session._aborted_since(epoch) or not prediction.done():
                    break
                index = prediction.result()
            finally:
                prediction.cancel()
                stop.cancel()
                await asyncio.gather(prediction, stop, return_exceptions=True)
            if session._aborted_since(epoch):
                return "stopped: interrupted", None
            if index == 0:
                return (
                    f"ok: actor reports expected outcome after {len(ctx.executed)} actions; check image",
                    frame,
                )
            if not 1 <= index <= len(ctx.remaining):
                return "stopped: replan or verify manually", frame
            capture = getattr(session.driver, "capture_frame_only", None)
            if (
                not len(table)
                and callable(capture)
                and (table.pid, window_id)
                in getattr(session.driver, "_zero_uia_windows", ())
            ):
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
        session.reactive_owner = None
