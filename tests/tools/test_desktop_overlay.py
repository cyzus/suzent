"""Unit tests for backend desktop CUA overlay dispatch, redaction, and CuaDesktopDriver integration."""

from __future__ import annotations

import asyncio
import functools
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.testclient import TestClient

from suzent.desktop.driver import CuaDesktopDriver, WindowSummary
from suzent.desktop.elements import TrackedElement
from suzent.tools.browser import desktop as browser_desktop
from suzent.tools.desktop_overlay import (
    build_overlay_event,
    desktop_overlay_connected,
    emit_desktop_overlay,
    fire_desktop_overlay,
    redact_overlay_text,
)


@pytest.fixture(autouse=True)
def _isolated_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browser_desktop, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(
        browser_desktop, "desktop_bridge", browser_desktop.DesktopBridge()
    )


@pytest.mark.asyncio
async def test_silent_noop_when_desktop_shell_is_disconnected() -> None:
    assert desktop_overlay_connected() is False
    assert await emit_desktop_overlay("click", x=120, y=240, label="Save") is False
    assert fire_desktop_overlay("key", combo="ctrl+s") is False


@pytest.mark.asyncio
async def test_unreachable_or_hung_bridge_never_raises_or_closes_socket() -> None:
    bridge = browser_desktop.desktop_bridge

    async def slow_send(_payload: dict) -> None:
        await asyncio.sleep(5.0)

    fake_socket = SimpleNamespace(send_json=slow_send, close=AsyncMock())
    bridge.socket = fake_socket  # type: ignore[assignment]
    assert desktop_overlay_connected() is True

    ok = await emit_desktop_overlay("click", x=100, y=200, timeout=0.03)
    assert ok is False
    fake_socket.close.assert_not_awaited()

    async def broken_send(_payload: dict) -> None:
        raise RuntimeError("socket closed")

    bridge.socket = SimpleNamespace(send_json=broken_send)  # type: ignore[assignment]
    assert await emit_desktop_overlay("key", combo="return") is False


def test_overlay_frames_stream_over_authenticated_desktop_websocket(
    tmp_path: Path,
) -> None:
    bridge = browser_desktop.desktop_bridge
    bridge.publish(4321)
    token = (tmp_path / "desktop-browser-4321.token").read_text(encoding="utf-8")
    ws_app = Starlette(
        routes=[
            WebSocketRoute(
                "/ws/browser-desktop", browser_desktop.desktop_browser_websocket
            )
        ]
    )

    with TestClient(ws_app) as client:
        with client.websocket_connect("/ws/browser-desktop") as socket:
            socket.send_json({"token": token})
            ready = socket.receive_json()
            assert ready["type"] == "ready"
            assert desktop_overlay_connected() is True

            assert client.portal is not None
            delivered = client.portal.call(
                functools.partial(
                    emit_desktop_overlay,
                    "click",
                    bounds={"x": 400, "y": 300, "width": 100, "height": 40},
                    label="#5 Submit",
                    count=2,
                    space="physical",
                )
            )
            assert delivered is True
            frame = socket.receive_json()
            assert frame["type"] == "overlay"
            assert frame["event"]["kind"] == "double_click"
            assert frame["event"]["space"] == "physical"
            assert frame["event"]["x"] == 450.0
            assert frame["event"]["y"] == 320.0
            assert frame["event"]["bounds"] == {
                "x": 400.0,
                "y": 300.0,
                "width": 100.0,
                "height": 40.0,
            }


def test_credential_redaction_and_offscreen_bounds_filtering() -> None:
    assert redact_overlay_text("s3cr3t!", field_hint="Password") == ("[REDACTED]", True)
    assert redact_overlay_text("1234", field_hint="输入密码") == ("[REDACTED]", True)
    assert redact_overlay_text("plain", secure=True) == ("[REDACTED]", True)
    assert redact_overlay_text("sk-proj-1234567890abcdefghijklmno") == (
        "[REDACTED]",
        True,
    )
    assert redact_overlay_text("ghp_1234567890abcdefghijklmnopqrstuv") == (
        "[REDACTED]",
        True,
    )
    assert redact_overlay_text("hello world", field_hint="Search box") == (
        "hello world",
        False,
    )

    ev = build_overlay_event(
        "click",
        bounds={"x": -32000, "y": -32000, "width": 300, "height": 50},
        label="Minimized",
    )
    assert "bounds" not in ev
    assert "x" not in ev


@pytest.mark.asyncio
async def test_cua_desktop_driver_emits_overlay_for_click_hover_type_key_and_scroll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict] = []

    async def capture_notify(payload: dict, *, timeout: float = 0.15) -> bool:
        sent.append(payload)
        return True

    bridge = browser_desktop.desktop_bridge
    bridge.socket = SimpleNamespace()  # type: ignore[assignment]
    monkeypatch.setattr(bridge, "notify_overlay", capture_notify)

    class FakeCuaModule:
        class ClickButton:
            LEFT = "left"
            RIGHT = "right"
            MIDDLE = "middle"

        class ActionTarget:
            @staticmethod
            def DESKTOP(_d: str) -> str:
                return "desktop"

        class ClickPosition:
            @staticmethod
            def COORDINATES(x: float, y: float) -> tuple[float, float]:
                return (x, y)

        class InputDeliveryMode:
            FOREGROUND = "foreground"

        class DesktopScope:
            DESKTOP = "desktop"

        class ClickInput:
            def __init__(self, **kw):
                self.kw = kw

        class MoveCursorInput:
            def __init__(self, **kw):
                self.kw = kw

        class GetCursorPositionInput:
            def __init__(self, **kw):
                pass

        class TypeTextInput:
            def __init__(self, **kw):
                pass

        class PressKeyInput:
            def __init__(self, **kw):
                pass

        class ScrollDirection:
            UP = "up"
            DOWN = "down"
            LEFT = "left"
            RIGHT = "right"

        class ScrollBy:
            LINE = "line"

        class ScrollInput:
            def __init__(self, **kw):
                pass

    class FakeRawDriver:
        async def call_tool(self, _name: str, _payload: str):
            return SimpleNamespace(is_error=False, text="ok", structured_json="{}")

        async def get_cursor_position(self, _inp):
            return SimpleNamespace(structured_json='{"x": 200, "y": 200}')

        async def move_cursor(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

        async def click(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

        async def type_text(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

        async def press_key(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

        async def scroll(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

    drv = CuaDesktopDriver(raw_driver=FakeRawDriver())
    drv._screen_size_cache = (2880.0, 1800.0, 2.0)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: FakeCuaModule)

    song = TrackedElement(
        num=93,
        token="s1:93",
        pid=100,
        window_id=200,
        snapshot_id="s1",
        role="statictext",
        label="STORM II",
        value="",
        actions=("invoke",),
        is_password=False,
        in_web_content=True,
        enabled=True,
        phys_rect=(1068.0, 835.0, 101.0, 38.0),
        norm_center=(388, 474),
    )

    await drv.click_element(song, count=2)
    await drv.hover_element(song)
    await drv.type_text("Yung Lean")
    await drv.press_combo(
        "enter",
        win=WindowSummary(
            100, 200, "cloudmusic.exe", "网易云音乐", 382, 100, 2117, 1504
        ),
    )
    await drv.scroll("down", 4, point=(1200, 900))

    kinds = [ev["kind"] for ev in sent]
    assert kinds == ["double_click", "move", "type", "key", "scroll"]
    assert sent[0]["x"] == 1118.0
    assert sent[0]["y"] == 854.0
    assert sent[0]["fromX"] == 200.0
    assert sent[0]["space"] == "physical"
    assert sent[0]["bounds"] == {
        "x": 1068.0,
        "y": 835.0,
        "width": 101.0,
        "height": 38.0,
    }
    assert sent[2]["text"] == "Yung Lean"
    assert sent[3]["combo"] == "enter"


def test_status_overlay_event_carries_session_transcript_watch_and_redacts_secrets() -> (
    None
):
    ev = build_overlay_event(
        "status",
        phase="locating",
        session_active=True,
        watching_screen=True,
        watch_tick=True,
        working=False,
        speaker="user",
        transcript="帮我双击第二首歌",
        transcript_final=True,
        step='Locating "02 晴天"',
        x=640,
        y=420,
    )
    assert ev == {
        "kind": "status",
        "space": "auto",
        "x": 640.0,
        "y": 420.0,
        "phase": "locating",
        "sessionActive": True,
        "watchingScreen": True,
        "watchTick": True,
        "working": False,
        "speaker": "user",
        "transcript": "帮我双击第二首歌",
        "transcriptFinal": True,
        "step": 'Locating "02 晴天"',
    }

    secret_ev = build_overlay_event(
        "status",
        phase="user_speaking",
        speaker="user",
        transcript="token is sk-proj-1234567890abcdefghijklmno",
        step="password=supersecret",
    )
    assert secret_ev["transcript"] == "[REDACTED]"
    assert secret_ev["step"] == "[REDACTED]"


@pytest.mark.asyncio
async def test_voice_bridge_streams_status_transcript_and_clear_to_overlay_only_when_desktop_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.voice.realtime import VoiceBridge

    sent: list[dict] = []

    async def capture_notify(payload: dict, *, timeout: float = 0.15) -> bool:
        sent.append(payload)
        return True

    bridge_bus = browser_desktop.desktop_bridge
    bridge_bus.socket = SimpleNamespace()  # type: ignore[assignment]
    monkeypatch.setattr(bridge_bus, "notify_overlay", capture_notify)

    ws_out: list[dict] = []
    fake_ws = SimpleNamespace(
        send_json=AsyncMock(side_effect=lambda msg: ws_out.append(msg)),
        send_bytes=AsyncMock(),
        close=AsyncMock(),
    )

    # 1. Desktop plugin disabled -> zero overlay traffic
    vb_off = VoiceBridge(
        fake_ws,
        "c-off",
        persist=lambda _e: None,
        desktop_enabled=lambda: False,
    )
    await vb_off._set_state("listening")
    await vb_off._on_transcript(1, "user", "你好", True)
    await asyncio.sleep(0.02)
    assert sent == []

    # 2. Desktop plugin enabled -> state, transcript, working step, and watch state emit cleanly
    vb_on = VoiceBridge(
        fake_ws,
        "c-on",
        persist=lambda _e: None,
        desktop_enabled=lambda: True,
    )
    await vb_on._set_state("listening")
    await vb_on._on_transcript(1, "user", "播放晴天", True)
    await vb_on._send_working(True)
    await vb_on._send_working_step("web_search")
    await asyncio.sleep(0.05)

    assert len(sent) >= 3
    assert all(ev["kind"] == "status" and ev["sessionActive"] is True for ev in sent)
    tr_events = [ev for ev in sent if ev.get("transcript") == "播放晴天"]
    assert len(tr_events) == 1
    assert tr_events[0]["speaker"] == "user"
    assert tr_events[0]["transcriptFinal"] is True
    step_events = [ev for ev in sent if ev.get("step") == "agent · web_search"]
    assert len(step_events) >= 1

    # 3. Silent active call renews the Electron overlay session lease via heartbeat
    sent.clear()
    vb_on._overlay_heartbeat_interval = 0.02
    hb_task = asyncio.create_task(vb_on._overlay_heartbeat_loop())
    await asyncio.sleep(0.055)
    vb_on._stopping.set()
    hb_task.cancel()
    await asyncio.gather(hb_task, return_exceptions=True)
    assert len(sent) >= 1
    assert sent[0]["kind"] == "status"
    assert sent[0]["sessionActive"] is True


@pytest.mark.asyncio
async def test_cua_verify_adaptive_settle_no_change_repeat_guard_check_and_overlay_abort(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    from suzent.desktop.driver import CuaDesktopDriver
    from suzent.desktop.elements import (
        THUMB_HEIGHT,
        THUMB_WIDTH,
        CaptureRegion,
        DesktopFrame,
        ElementTable,
        TrackedElement,
    )
    from suzent.desktop.session import DesktopSession
    from suzent.permissions.models import PermissionMode
    from suzent.tools.desktop_overlay import handle_overlay_control

    region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
    luma_a = bytes([40] * (THUMB_WIDTH * THUMB_HEIGHT))
    # Change bottom playback bar tiles (rows 48..59)
    luma_b_arr = bytearray(luma_a)
    for idx in range(48 * THUMB_WIDTH, THUMB_HEIGHT * THUMB_WIDTH):
        luma_b_arr[idx] = 180
    luma_b = bytes(luma_b_arr)

    btn = TrackedElement(
        num=1,
        token="b1",
        pid=10,
        window_id=55,
        snapshot_id="s1",
        role="row",
        label="02 晴天",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=False,
        enabled=True,
        phys_rect=(100.0, 200.0, 500.0, 36.0),
        norm_center=(200, 218),
    )

    class _VerifyDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())
            self.luma_queue: list[bytes] = [luma_a]

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, *, include_screenshot: bool = True, **_kw):
            seq = store.next_seq()
            tbl = ElementTable(
                "s-v", seq, 10, 55, "music.exe", "CloudMusic", region, {1: btn}
            )
            if not include_screenshot:
                store.update(frame=None, table=tbl)
                return None, tbl
            cur_luma = (
                self.luma_queue.pop(0)
                if len(self.luma_queue) > 1
                else self.luma_queue[0]
            )
            frm = DesktopFrame(
                seq,
                b"jpeg-bytes",
                region,
                time.monotonic(),
                thumb_luma=cur_luma,
                window_id=55,
                app_name="music.exe",
                window_title="CloudMusic",
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            return f"ok: double-clicked {el.label}"

        async def scroll(self, direction: str, amount: int, **_kw) -> str:
            return f"ok: scrolled {direction} {amount}"

        async def type_text(self, text: str, **_kw) -> str:
            return f"ok: typed {len(text)} chars"

    drv = _VerifyDriver()

    async def _fake_verifier(question: str, *, frame, table, decide_fn):
        assert frame is not None and table is not None
        return ("yes", 0.94, f"Verified playback for: {question}")

    sess = DesktopSession(
        "verify-and-abort",
        driver=drv,
        verifier_fn=_fake_verifier,
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    await sess.observe_for_planner()

    # 1. No visual or AX change -> emits [NO_CHANGE]; 2nd repeat -> [REPEAT_WARNING]; 3rd repeat -> stuck!
    await sess.execute_lines(["double #1"], observe_after=False)
    _f1, _t1, post1 = await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.03, poll_interval_s=0.01
    )
    assert "[NO_CHANGE:" in post1
    assert "[REPEAT_WARNING:" not in post1

    await sess.execute_lines(["double #1"], observe_after=False)
    _f2, _t2, post2 = await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.03, poll_interval_s=0.01
    )
    assert "[NO_CHANGE:" in post2
    assert "[REPEAT_WARNING:" in post2

    stuck_res = await sess.execute_lines(["double #1"], observe_after=False)
    assert stuck_res.startswith("stuck:")

    # 2. Delayed UI reaction (1st poll unchanged luma_a, 2nd poll changed luma_b) -> settles cleanly & reports region!
    drv.luma_queue = [luma_a, luma_b]
    await sess.execute_lines(["double #1"], observe_after=False)
    _f3, _t3, post3 = await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.25, poll_interval_s=0.02
    )
    assert "[NO_CHANGE:" not in post3
    assert "[Screen updated in region @" in post3

    # 3. Fast outcome check (`check_screen`)
    verdict = await sess.check_screen("Is 02 晴天 playing?")
    assert verdict["ok"] is True
    assert verdict["answer"] == "yes"
    assert verdict["verified"] is True
    assert verdict["confidence"] == 0.94

    # 4. Overlay interactive Stop control aborts an in-flight multi-step batch mid-execution
    async def _trigger_stop_soon() -> None:
        await asyncio.sleep(0.04)
        await handle_overlay_control({"action": "stop"})

    stopper = asyncio.create_task(_trigger_stop_soon())
    aborted_out = await sess.execute_lines(
        ["wait 120", "double #1"], observe_after=False
    )
    await stopper
    assert "stopped:" in aborted_out

    # 5. Planner `observe_after=True` on a canvas app (constant AX tree, changing pixels)
    # captures visual luma before judging change -> must NOT emit [NO_CHANGE] or advance repeat guard,
    # while still keeping `store.latest_frame is None`!
    drv.luma_queue = [luma_a, luma_b]
    await sess.observe_for_planner()
    canvas_scroll = await sess.execute_lines(["scroll down 3"], observe_after=True)
    assert "[NO_CHANGE:" not in canvas_scroll
    assert "[Screen updated in region @" in canvas_scroll
    assert sess.store.latest_frame is None

    # 6. Dismissing the overlay while a voice desktop_act is running stays dismissed on completion callback
    from suzent.voice.realtime import VoiceBridge

    fake_ws = SimpleNamespace(
        send_json=AsyncMock(), send_bytes=AsyncMock(), close=AsyncMock()
    )
    vb = VoiceBridge(
        fake_ws, "c-dismiss", persist=lambda _e: None, desktop_enabled=lambda: True
    )
    await vb._send_desktop_action('double @"02 晴天"', is_start=True)
    assert vb._overlay_dismissed is False
    await vb.handle_overlay_control("close")
    assert vb._overlay_dismissed is True
    await vb._send_desktop_action("stopped: Stopped by user", is_start=False)
    assert vb._overlay_dismissed is True

    # 7. Distinct untargeted `type "..."` payloads do NOT collide in the repeat guard despite log redaction
    drv.luma_queue = [luma_a]
    await sess.observe_for_planner()
    await sess.execute_lines(['type "first"'], observe_after=False)
    await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.02, poll_interval_s=0.01
    )
    await sess.execute_lines(['type "second"'], observe_after=False)
    await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.02, poll_interval_s=0.01
    )
    third_distinct = await sess.execute_lines(['type "third"'], observe_after=False)
    assert not third_distinct.startswith("stuck:")

    # 8. Repeat guard is scoped per target app/window: 2 unchanged scrolls in CloudMusic do NOT block scrolling in Browser
    await sess.execute_lines(["scroll down 3"], app="CloudMusic", observe_after=False)
    await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.02, poll_interval_s=0.01
    )
    await sess.execute_lines(["scroll down 3"], app="CloudMusic", observe_after=False)
    await sess.capture_post_action_state(
        settle_s=0.01, max_settle_s=0.02, poll_interval_s=0.01
    )
    other_app_scroll = await sess.execute_lines(
        ["scroll down 3"], app="Browser", observe_after=False
    )
    assert not other_app_scroll.startswith("stuck:")


@pytest.mark.asyncio
async def test_overlay_voice_mute_hangup_sync_and_luma_grid_downsampling() -> None:
    from suzent.tools.desktop_overlay import (
        LUMA_GRID_CELLS,
        downsample_luma_grid,
        handle_overlay_control,
    )
    from suzent.voice.realtime import VoiceBridge

    # 1. 96x60 luma buffer downsamples accurately to 12x8 (96 cells): left dark (18), right bright (242)
    rows = []
    for _y in range(60):
        rows.append(bytes([18] * 48 + [242] * 48))
    raw_thumb = b"".join(rows)
    grid = downsample_luma_grid(raw_thumb)
    assert grid is not None and len(grid) == LUMA_GRID_CELLS
    assert grid[0] == 18
    assert grid[11] == 242

    ev = build_overlay_event("status", phase="listening", muted=True, luma_grid=grid)
    assert ev["muted"] is True
    assert ev["lumaGrid"] == grid

    # 1b. Small non-maximized window at (0, 0) must NOT overwrite full-screen luma grid
    from suzent.desktop.elements import CaptureRegion, DesktopFrame

    fake_ws_luma = SimpleNamespace(
        send_json=AsyncMock(), send_bytes=AsyncMock(), close=AsyncMock()
    )
    vb_luma = VoiceBridge(
        fake_ws_luma,
        "c-luma-bounds",
        persist=lambda _e: None,
        desktop_enabled=lambda: True,
    )
    vb_luma.desktop.driver._screen_size_cache = (2880.0, 1800.0, 2.0)
    small_frame = DesktopFrame(
        seq=1,
        jpeg=b"x",
        region=CaptureRegion(0.0, 0.0, 640.0, 480.0, 640, 480, 2.0),
        captured_at=1.0,
        thumb_luma=raw_thumb,
        window_id=101,
    )
    assert vb_luma._update_luma_grid(small_frame) is False
    assert vb_luma._latest_luma_grid is None

    full_frame = DesktopFrame(
        seq=2,
        jpeg=b"x",
        region=CaptureRegion(0.0, 0.0, 2880.0, 1800.0, 1280, 800, 2.0),
        captured_at=2.0,
        thumb_luma=raw_thumb,
        window_id=None,
    )
    assert vb_luma._update_luma_grid(full_frame) is True
    assert vb_luma._latest_luma_grid == grid

    # 2. VoiceBridge bidirectional mute & hangup control from overlay
    sent_ws: list[dict] = []

    async def _rec_json(msg: dict) -> None:
        sent_ws.append(msg)

    fake_ws = SimpleNamespace(
        send_json=_rec_json, send_bytes=AsyncMock(), close=AsyncMock()
    )
    vb = VoiceBridge(
        fake_ws,
        "c-mute-hangup",
        persist=lambda _e: None,
        desktop_enabled=lambda: True,
    )

    out_mute = await handle_overlay_control({"action": "toggle_mute"})
    assert out_mute["ok"] is True
    assert vb._mic_muted is True
    assert sent_ws[-1] == {
        "type": "voice_control",
        "action": "set_muted",
        "muted": True,
    }

    # While muted, incoming PCM chunks are scrubbed to digital silence (0x00) rather than
    # dropped so server-side VAD still receives trailing silence to finalize any utterance.
    forwarded_pcm: list[bytes] = []
    rx_queue = [
        {"type": "websocket.receive", "bytes": b"\x12\x34\x56\x78"},
        {"type": "websocket.disconnect"},
    ]

    async def _fake_rx() -> dict:
        return rx_queue.pop(0)

    fake_ws.receive = _fake_rx
    fake_rt_sess = SimpleNamespace(
        send_audio=AsyncMock(side_effect=lambda b: forwarded_pcm.append(b))
    )
    await vb._mic_loop(fake_rt_sess)
    assert forwarded_pcm == [b"\x00\x00\x00\x00"]
    vb._stopping.clear()

    out_unmute = await handle_overlay_control({"action": "toggle_mute"})
    assert out_unmute["ok"] is True
    assert vb._mic_muted is False
    assert sent_ws[-1] == {
        "type": "voice_control",
        "action": "set_muted",
        "muted": False,
    }

    out_hangup = await handle_overlay_control({"action": "hangup"})
    assert out_hangup["ok"] is True
    assert vb._stopping.is_set() is True
    assert sent_ws[-1] == {"type": "voice_control", "action": "hangup"}
