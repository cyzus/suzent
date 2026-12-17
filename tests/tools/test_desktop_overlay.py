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
