import asyncio
import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from suzent.desktop.actor import FastActor, WorkingContext
from suzent.desktop.elements import (
    CaptureRegion,
    DesktopFrame,
    ElementTable,
    THUMB_HEIGHT,
    THUMB_WIDTH,
)
from suzent.desktop.runtime import perform
from suzent.desktop.session import DesktopSession
from suzent.permissions.models import PermissionMode


@pytest.fixture
def case():
    session = DesktopSession("reactive-test")
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    frame = DesktopFrame(
        1, b"jpeg", region, 1.0, bytes(THUMB_HEIGHT * THUMB_WIDTH), 7, 8
    )
    table = ElementTable("initial", 1, 7, 8, "Test", "Test", region, {})
    session._resolve_active_scope_window = AsyncMock(
        return_value=SimpleNamespace(window_id=8, pid=7, minimized=False)
    )
    session._is_window_foreground = AsyncMock(return_value=True)
    session.observe_for_planner = AsyncMock(return_value=(frame, table, ""))
    session.observe_for_planner.side_effect = lambda **kw: (
        replace(frame, captured_at=time.monotonic()),
        table,
        "",
    )

    async def dispatch(*args, **kwargs):
        session.last_post_action_frame = replace(frame, captured_at=time.monotonic())
        return "ok: clicked"

    session.execute_lines = AsyncMock(side_effect=dispatch)

    async def snap(*args, **kwargs):
        return replace(frame, captured_at=time.monotonic())

    session.driver._zero_uia_windows = {(7, 8)}
    session.driver.capture_frame_only = AsyncMock(side_effect=snap)
    return dict(
        session=session,
        actor=AsyncMock(side_effect=[1, 0]),
        ctx=WorkingContext("navigate", "selected", ("click 100 200",)),
        app="Test",
        window_id=8,
        mode=PermissionMode.AUTO,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", ["match", "wrong", "stale", "foreign", "abort", "timeout"]
)
async def test_title_proof_and_wait(case, kind):
    s = case["session"]
    f, _, _ = s.observe_for_planner.return_value
    wait = "wait_stable 0 0 1000 1000 500 100"
    case["ctx"] = replace(case["ctx"], expected_title="Ready", after_action_wait=wait)

    async def dispatch(lines, **kwargs):
        assert lines == ["click 100 200", wait]
        assert kwargs["approved_by_tool_gate"] is False
        post = replace(
            f,
            captured_at=1 if kind == "stale" else time.monotonic(),
            window_pid=99 if kind == "foreign" else 7,
            window_title="ready" if kind == "wrong" else "Ready",
        )
        s.last_post_action_frame = post
        s.store.ring.push(post)
        s.store.latest_frame = post
        if kind == "abort":
            s.request_abort()
        return (
            "completed [click]; stopped -> timeout: wait_stable"
            if kind == "timeout"
            else "ok: clicked"
        )

    s.execute_lines.side_effect = dispatch
    status, _ = await perform(**case)
    assert status.startswith("ok:") == (kind == "match")
    case["actor"].assert_awaited_once()
    s.execute_lines.assert_awaited_once()
    assert s.store.ring.newest() is None and s.store.latest_frame is None
    assert s.last_post_action_frame is None


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [0, 100, THUMB_WIDTH * THUMB_HEIGHT])
async def test_visual_change_only_controls_comparison(case, size):
    s = case["session"]
    f, _, _ = s.observe_for_planner.return_value

    async def dispatch(*args, **kwargs):
        s.last_post_action_frame = replace(
            f,
            captured_at=time.monotonic(),
            jpeg=b"post",
            thumb_luma=b"\xff" * size + f.thumb_luma[size:],
        )
        return "ok: clicked"

    s.execute_lines.side_effect = dispatch
    case["actor"].side_effect = [1, -1]
    assert (await perform(**case))[0].startswith("stopped:")
    first, last = case["actor"].await_args_list
    assert first.args[0].previous_jpeg is None
    assert last.args[0].previous_jpeg == (f.jpeg if size == 100 else None)
    assert last.args[1] == b"post"


@pytest.mark.asyncio
async def test_wait_cannot_smuggle_an_input(case):
    case["ctx"] = replace(
        case["ctx"], after_action_wait="wait_change 0 0 100 100\nclick 10 20"
    )
    assert (await perform(**case))[0].startswith("invalid_argument:")
    case["actor"].assert_not_called()
    case["session"].execute_lines.assert_not_called()


@pytest.mark.asyncio
async def test_actor_image_order_and_reset(case):
    actor = FastActor.__new__(FastActor)
    actor.agent = SimpleNamespace(
        run=AsyncMock(return_value=SimpleNamespace(output=SimpleNamespace(index=0)))
    )
    await actor(replace(case["ctx"], previous_jpeg=b"before"), b"now")
    await actor(case["ctx"], b"next")
    assert [
        [part.data for part in call.args[0] if not isinstance(part, str)]
        for call in actor.agent.run.await_args_list
    ] == [[b"before", b"now"], [b"next"]]


@pytest.mark.asyncio
async def test_limited_selector(case):
    session = case["session"]
    assert (await perform(**case))[0].startswith("ok:")
    session.execute_lines.assert_awaited_once()
    assert session.execute_lines.await_args.kwargs["approved_by_tool_gate"] is False
    assert case["actor"].await_args.args[0].remaining == ()
    assert session.reactive_owner is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", ["changed", "invalid", "unsupported", "readonly", "busy"]
)
async def test_reject_before_input(case, kind):
    session = case["session"]
    if kind == "changed":
        session._is_window_foreground.return_value = False
    elif kind == "invalid":
        case["actor"] = AsyncMock(return_value=2)
    elif kind == "unsupported":
        case["ctx"] = replace(case["ctx"], remaining=("type secret",))
    elif kind == "readonly":
        case["mode"] = PermissionMode.PLAN
    else:
        session.reactive_owner = asyncio.current_task()
    assert not (await perform(**case))[0].startswith("ok:")
    session.execute_lines.assert_not_called()


@pytest.mark.asyncio
async def test_animated_canvas_skips_second_observe(case):
    # A 0-UIA menu animates between frames; the actor's frame is still usable
    # while the same window stays focused, so no second (3.7s) observe runs.
    from suzent.desktop.elements import frame_has_major_layout_shift

    session = case["session"]
    frame, table, _ = session.observe_for_planner.return_value
    pixels = bytearray(frame.thumb_luma)
    pixels[len(pixels) // 2 :] = bytes([255]) * (len(pixels) // 2)
    moved = replace(frame, thumb_luma=bytes(pixels))
    assert frame_has_major_layout_shift(frame, moved)
    session.driver.capture_frame_only.side_effect = lambda *a, **kw: replace(
        moved, captured_at=time.monotonic()
    )
    assert (await perform(**case))[0].startswith("ok:")
    assert session.observe_for_planner.await_count == 1
    session.execute_lines.assert_awaited_once()


@pytest.mark.asyncio
async def test_interrupt_selector(case):
    started = asyncio.Event()

    async def slow(*args):
        started.set()
        await asyncio.sleep(30)

    case["actor"] = slow
    run = asyncio.create_task(perform(**case))
    await asyncio.wait_for(started.wait(), 1)
    session = case["session"]
    session.request_abort()
    assert (await asyncio.wait_for(run, 1))[0].startswith("stopped:")
    assert not session.reactive_status and session.reactive_owner is None
    session.execute_lines.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["pid", "pixel", "stale", "missing", "unknown"])
async def test_canvas_recheck_rejects_stale_target(case, reason):
    session = case["session"]
    frame, table, _ = session.observe_for_planner.return_value

    def snap(*a, **kw):
        if reason == "missing":
            return None
        if reason == "stale":
            return frame
        pixels = bytearray(frame.thumb_luma)
        if reason == "pixel":
            pixels[12 * THUMB_WIDTH + 10] = 255
        return replace(
            frame,
            thumb_luma=bytes(pixels),
            window_pid=9 if reason == "pid" else 7,
            captured_at=time.monotonic(),
        )

    session.driver.capture_frame_only.side_effect = snap
    if reason == "unknown":
        session.driver._zero_uia_windows.clear()
        session.observe_for_planner.side_effect = [
            (replace(frame, captured_at=time.monotonic()), table, ""),
            (replace(frame, window_pid=9), table, ""),
        ]
    assert (await perform(**case))[0].startswith("stopped:")
    session.execute_lines.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [True, False])
@pytest.mark.parametrize("slow", [True, False])
async def test_canvas_crop_fallback(case, changed, slow):
    if slow:
        original = case["actor"]

        async def delayed(ctx, jpeg):
            await asyncio.sleep(0.28)
            return await original(ctx, jpeg)

        case["actor"] = delayed
    s = case["session"]
    f, t, _ = s.observe_for_planner.return_value
    s.driver.capture_frame_only.side_effect = lambda *a, **kw: replace(
        f, region=replace(f.region, width=2000), captured_at=time.monotonic()
    )
    s.observe_for_planner.side_effect = lambda **kw: (
        replace(f, captured_at=time.monotonic(), window_pid=9 if changed else 7)
        if s.observe_for_planner.await_count > 1
        else replace(f, captured_at=time.monotonic()),
        t,
        "",
    )
    status, _ = await asyncio.wait_for(perform(**case), 2)
    assert s.observe_for_planner.await_count == 2
    assert status.startswith("stopped:" if changed else "ok:")
    assert s.execute_lines.await_count == int(not changed)


@pytest.mark.asyncio
@pytest.mark.parametrize("transient", [True, False])
async def test_inference_shares_watch_and_latches_target(case, transient):
    s = case["session"]
    frame, _, _ = s.observe_for_planner.return_value
    restored = asyncio.Event()
    samples = []

    async def capture(store, **kwargs):
        assert kwargs == dict(app="Test", window_id=8, full_desktop_frame=False)
        pixels = bytearray(frame.thumb_luma)
        if not samples:
            pixels[12 * THUMB_WIDTH + 10 if transient else -1] = 255
        snap = replace(
            frame,
            seq=len(samples) + 2,
            captured_at=time.monotonic(),
            thumb_luma=bytes(pixels),
        )
        samples.append(snap)
        if len(samples) == 2:
            restored.set()
        return store.ring.push(snap)

    async def choose(ctx, jpeg):
        if ctx.executed:
            return 0
        assert await s.capture_watch_frame(app="Other") == (None, None)
        watches = await asyncio.gather(
            *(s.capture_watch_frame(app="test") for _ in range(3))
        )
        assert len(samples) == 1 and all(f is samples[0] for f, _ in watches)
        await restored.wait()
        return 1

    async def dispatch(*args, **kwargs):
        s.last_post_action_frame = replace(frame, seq=5, captured_at=time.monotonic())
        return "ok: clicked"

    s.execute_lines.side_effect = dispatch
    s.driver.capture_frame_only.side_effect = capture
    case["actor"] = choose
    status, _ = await asyncio.wait_for(perform(**case), 3)
    assert status.startswith("stopped:" if transient else "ok:")
    assert len(samples) == (2 if transient else 3)
    assert s.execute_lines.await_count == int(not transient)
    assert s._canvas_stream is None


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["abort", "denied", "pid", "version"])
async def test_inference_stream_fails_closed(case, reason):
    s = case["session"]
    frame, _, _ = s.observe_for_planner.return_value
    cancelled = asyncio.Event()

    async def capture(*args, **kwargs):
        if reason == "abort":
            s.request_abort()
            try:
                await asyncio.sleep(30)
            finally:
                cancelled.set()
        return replace(frame, window_pid=99, captured_at=time.monotonic())

    async def choose(*args):
        if reason == "version":
            s.store.ring.push(replace(frame, seq=2))
            return 1
        if reason == "denied":
            s.denial_reason = lambda **kwargs: "blocked"
        await asyncio.sleep(30)

    s.driver.capture_frame_only.side_effect = capture
    case["actor"] = choose
    status, _ = await asyncio.wait_for(perform(**case), 2)
    assert status.startswith("stopped:")
    assert cancelled.is_set() == (reason == "abort")
    assert s.driver.capture_frame_only.await_count == int(reason in ("abort", "pid"))
    assert (
        s._canvas_stream is None and s.reactive_owner is None and not s._lock.locked()
    )
    s.execute_lines.assert_not_called()
