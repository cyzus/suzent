"""Unit tests for Suzent's unified cua-driver + Freefall 3-tier CUA architecture."""

from __future__ import annotations

import asyncio
import base64
import io
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image
from pydantic_ai.messages import BinaryImage

from suzent.core.decisions import Decided
from suzent.desktop.driver import CuaDesktopDriver
from suzent.desktop.elements import (
    CaptureRegion,
    DesktopFrame,
    ElementStore,
    ElementTable,
    TrackedElement,
    frame_change_mad,
)
from suzent.desktop.resolver import DesktopResolver
from suzent.desktop.session import DesktopSession, parse_command_line
from suzent.permissions.models import PermissionMode
from suzent.voice.realtime import VoiceBridge, resolve_realtime_model
from suzent.voice.settings import VoiceSettings


def _png_b64(color: tuple[int, int, int] = (40, 90, 140)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (640, 400), color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _thumb_bytes(val: int) -> bytes:
    return bytes([val]) * (96 * 60)


def test_capture_region_clamping_and_norm1000_projection() -> None:
    # 200% DPI 2880x1800 desktop window positioned at (200, 100) size 1600x1000
    region = CaptureRegion(
        x=200.0,
        y=100.0,
        width=1600.0,
        height=1000.0,
        image_width=1280,
        image_height=800,
        scale_factor=2.0,
    )
    # Overflowing Electron CSS box extending far past the right edge (rw=4200)
    clamped = region.clamp_phys_rect(250.0, 300.0, 4200.0, 60.0, inset=2.0)
    assert clamped == (250.0, 300.0, 1548.0, 60.0)

    # Round-trip 0..1000 projection
    nx, ny = region.phys_to_norm1000(1000.0, 600.0)  # exact center
    assert (nx, ny) == (500, 500)
    assert region.norm1000_to_phys(nx, ny) == (1000, 600)

    # Point outside region returns None
    assert region.phys_to_norm1000(100.0, 500.0) is None


def test_wide_row_click_point_aims_at_primary_title_column() -> None:
    wide_row = TrackedElement(
        num=5,
        token=None,
        pid=1,
        window_id=2,
        snapshot_id="s1",
        role="row",
        label="La Mamá de la Mamá  El Alfa  Album",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=True,
        enabled=True,
        phys_rect=(400.0, 500.0, 1200.0, 54.0),
        norm_center=(500, 500),
    )
    cx, cy = wide_row.click_phys_point()
    # Avoids horizontal midpoint (1000) where album hyperlink sits; lands near x=600
    assert cx == 600
    assert cy == 527


def test_frame_change_mad_gates_identical_frames() -> None:
    reg = CaptureRegion(0, 0, 1920, 1080, 1280, 720)
    f1 = DesktopFrame(
        seq=1, jpeg=b"a", region=reg, captured_at=1.0, thumb_luma=_thumb_bytes(50)
    )
    f2 = DesktopFrame(
        seq=2, jpeg=b"a", region=reg, captured_at=2.0, thumb_luma=_thumb_bytes(51)
    )
    f3 = DesktopFrame(
        seq=3, jpeg=b"b", region=reg, captured_at=3.0, thumb_luma=_thumb_bytes(90)
    )

    assert frame_change_mad(None, f1) == 255.0
    assert frame_change_mad(f1, f2) == pytest.approx(1.0)
    assert frame_change_mad(f1, f3) == pytest.approx(40.0)


@pytest.mark.asyncio
async def test_3_tier_resolver_ax_choice_and_vision_cascade() -> None:
    region = CaptureRegion(100.0, 50.0, 1000.0, 800.0, 1000, 800)
    frame = DesktopFrame(seq=1, jpeg=b"jpeg", region=region, captured_at=1.0)
    elements = {
        1: TrackedElement(
            num=1,
            token="t1",
            pid=10,
            window_id=20,
            snapshot_id="s1",
            role="button",
            label="pause",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(560.0, 780.0, 48.0, 48.0),
            norm_center=(484, 943),
        ),
        2: TrackedElement(
            num=2,
            token="t2",
            pid=10,
            window_id=20,
            snapshot_id="s1",
            role="statictext",
            label="第一首歌 Alpha",
            value="",
            actions=(),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(300.0, 300.0, 220.0, 30.0),
            norm_center=(310, 331),
        ),
        3: TrackedElement(
            num=3,
            token="t3",
            pid=10,
            window_id=20,
            snapshot_id="s1",
            role="statictext",
            label="第二首歌 Beta",
            value="",
            actions=(),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(300.0, 360.0, 220.0, 30.0),
            norm_center=(310, 406),
        ),
        4: TrackedElement(
            num=4,
            token="t4",
            pid=10,
            window_id=20,
            snapshot_id="s1",
            role="button",
            label="MiniEqualizerWidget",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(920.0, 780.0, 40.0, 40.0),
            norm_center=(840, 938),
        ),
    }
    table = ElementTable(
        snapshot_id="s1",
        frame_seq=1,
        pid=10,
        window_id=20,
        app_name="cloudmusic.exe",
        window_title="网易云音乐",
        region=region,
        elements=elements,
    )

    decide_calls = 0
    vision_calls = 0

    async def fake_decide(output_type: type[Any], state: str, **_kw: Any) -> Any:
        nonlocal decide_calls
        decide_calls += 1
        if "音效均衡器" in state:
            return Decided(
                output=output_type(choice="4"),
                confidence={"choice": 0.9},
                model_id="test",
            )
        return Decided(
            output=output_type(choice="none"),
            confidence={"choice": 0.9},
            model_id="test",
        )

    async def fake_vision(target: str, f: DesktopFrame) -> tuple[int, int] | None:
        nonlocal vision_calls
        vision_calls += 1
        if "自定义画布波形" in target or "进度条" in target:
            return f.region.norm1000_to_phys(750, 600)
        return None

    resolver = DesktopResolver(decide_fn=fake_decide, vision_grounder=fake_vision)

    # Tier 0: direct #N ref (0 model calls)
    r0 = await resolver.resolve("#3", table=table, frame=frame)
    assert r0 is not None and r0.via == "ref" and r0.element == elements[3]
    assert decide_calls == 0 and vision_calls == 0

    # Tier 1: bilingual synonym ("暂停按钮" -> button "pause") + ordinal ("第二首 歌")
    r1_syn = await resolver.resolve("暂停按钮", table=table, frame=frame)
    assert r1_syn is not None and r1_syn.via == "ax" and r1_syn.element == elements[1]
    r1_ord = await resolver.resolve("第二首歌", table=table, frame=frame)
    assert r1_ord is not None and r1_ord.via == "ax" and r1_ord.element == elements[3]
    assert decide_calls == 0 and vision_calls == 0

    # Tier 2: semantic choice via decide() when lexical match fails
    r2 = await resolver.resolve("右下角的音效均衡器", table=table, frame=frame)
    assert r2 is not None and r2.via == "ax_choice" and r2.element == elements[4]
    assert decide_calls == 1 and vision_calls == 0

    # Tier 3: custom canvas control absent from AX tree falls through to Vision grounder
    # and preserves exact (px, py) without snapping to any parent container center!
    r3 = await resolver.resolve("底部进度条 31% 位置", table=table, frame=frame)
    assert r3 is not None and r3.via == "vision"
    assert r3.element is None
    assert (r3.phys_x, r3.phys_y) == (850, 530)  # 100 + 0.75*1000, 50 + 0.60*800
    assert vision_calls == 1
    # Visual-only target ("进度条 ... %") skips Tier 2 text decision completely!
    assert decide_calls == 1


def test_parse_command_line_enforces_live_voice_raw_coordinate_ban() -> None:
    # Live voice mode forbids raw pixel/grid coordinates
    with pytest.raises(ValueError, match="Raw coordinates are disabled"):
        parse_command_line("click 450 320", allow_raw_coords=False)

    # Planner mode allows 0..1000 grid coordinates
    cmd_grid = parse_command_line("click 450 320", allow_raw_coords=True)
    assert cmd_grid.verb == "click" and cmd_grid.coords == (450, 320)

    cmd_dbl = parse_command_line('double @"La Mamá de la Mamá"', allow_raw_coords=False)
    assert cmd_dbl.verb == "double" and cmd_dbl.target == "La Mamá de la Mamá"

    cmd_type = parse_command_line('type @"搜索框" "周杰伦"', allow_raw_coords=False)
    assert (
        cmd_type.verb == "type"
        and cmd_type.target == "搜索框"
        and cmd_type.text == "周杰伦"
    )

    # Multi-line text injection rejected
    with pytest.raises(ValueError, match="single-line"):
        parse_command_line('type "rm -rf\n"')


@pytest.mark.asyncio
async def test_cua_driver_filters_overlays_and_wakes_electron_tree(monkeypatch) -> None:
    """Verify NVIDIA Overlay ghost filtering and 150ms Chromium/Electron tree wakeup."""
    calls = {"get_window_state": 0}

    class FakeCuaModule:
        class ListWindowsInput:
            def __init__(self, **kw):
                self.kw = kw

        class GetScreenSizeInput:
            def __init__(self, **kw):
                pass

        class GetWindowStateInput:
            def __init__(self, **kw):
                self.kw = kw

    class FakeRawDriver:
        async def call_tool(self, name: str, payload: str):
            return SimpleNamespace(is_error=False, text="ok", structured_json="{}")

        async def get_screen_size(self, _inp):
            return SimpleNamespace(
                structured_json='{"width": 2880, "height": 1800, "scale_factor": 2.0}'
            )

        async def list_windows(self, _inp):
            return SimpleNamespace(
                windows=[
                    SimpleNamespace(
                        pid=99,
                        window_id=1,
                        app_name="NVIDIA Overlay.exe",
                        title="NVIDIA GeForce Overlay",
                        bounds=SimpleNamespace(x=0, y=0, width=2880, height=1800),
                        minimized=False,
                    ),
                    SimpleNamespace(
                        pid=500,
                        window_id=202,
                        app_name="cloudmusic.exe",
                        title="网易云音乐",
                        bounds=SimpleNamespace(x=200, y=100, width=1600, height=1000),
                        minimized=False,
                    ),
                ]
            )

        async def get_window_state(self, inp):
            calls["get_window_state"] += 1
            imgs = (
                [SimpleNamespace(data_base64=_png_b64())]
                if inp.kw["include_screenshot"]
                else []
            )
            if calls["get_window_state"] == 1:
                # Cold Electron window: only 3 caption buttons on first touch
                els = [
                    SimpleNamespace(
                        element_token=f"cap-{i}",
                        role="Button",
                        label=lbl,
                        value=None,
                        actions=["click"],
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        depth=1,
                        frame=SimpleNamespace(x=1700 + i * 20, y=110, w=18, h=18),
                    )
                    for i, lbl in enumerate(("最小化", "最大化", "关闭"))
                ]
            else:
                # Awakened Chromium web subtree!
                els = [
                    SimpleNamespace(
                        element_token=f"el-{i}",
                        role="StaticText",
                        label=f"Song {i}",
                        value=None,
                        actions=["click"],
                        is_password=False,
                        in_web_content=True,
                        enabled=True,
                        depth=5,
                        frame=SimpleNamespace(x=400, y=200 + i * 35, w=300, h=28),
                    )
                    for i in range(12)
                ]
            return SimpleNamespace(
                snapshot_id="snap-electron",
                app_name="cloudmusic.exe",
                window_title="网易云音乐",
                window_bounds=SimpleNamespace(x=200, y=100, width=1600, height=1000),
                screenshot_width=1280,
                screenshot_height=800,
                screenshot_scale=2.0,
                images=imgs,
                elements=els,
                truncated=False,
            )

    drv = CuaDesktopDriver(raw_driver=FakeRawDriver())
    monkeypatch.setattr(drv, "_load_cua_module", lambda: FakeCuaModule)

    wins = await drv.list_windows()
    assert len(wins) == 1
    assert wins[0].app_name == "cloudmusic.exe"

    store = ElementStore()
    frame, table = await drv.observe(store, app="cloudmusic")
    assert calls["get_window_state"] == 2
    assert frame is not None and len(frame.jpeg) > 100
    assert table is not None and len(table) == 12


@pytest.mark.asyncio
async def test_desktop_session_safety_tiers_and_single_use_confirmation() -> None:
    executed: list[str] = []

    class DummyDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            reg = CaptureRegion(0, 0, 1000, 800, 1000, 800)
            els = {
                1: TrackedElement(
                    num=1,
                    token="t1",
                    pid=1,
                    window_id=1,
                    snapshot_id="s1",
                    role="statictext",
                    label="晴天",
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(200, 300, 160, 30),
                    norm_center=(280, 394),
                ),
                2: TrackedElement(
                    num=2,
                    token="t2",
                    pid=1,
                    window_id=1,
                    snapshot_id="s1",
                    role="button",
                    label="删除歌单",
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(600, 300, 120, 32),
                    norm_center=(660, 395),
                ),
                3: TrackedElement(
                    num=3,
                    token="t3",
                    pid=1,
                    window_id=1,
                    snapshot_id="s1",
                    role="textfield",
                    label="账户密码",
                    value="",
                    actions=("click",),
                    is_password=True,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(200, 500, 200, 32),
                    norm_center=(300, 645),
                ),
            }
            tbl = ElementTable("s1", 1, 1, 1, "app", "win", reg, els)
            store.update(table=tbl)
            return None, tbl

        async def click_element(self, el, *, count=1, button="left"):
            executed.append(f"{button}:{count}:#{el.num}")
            return f"ok: clicked #{el.num}"

    async def strict_decide(output_type: type[Any], _state: str, **_kw: Any) -> Any:
        return Decided(
            output=output_type(allow=False),
            confidence={"allow": 0.95},
            model_id="test",
        )

    session = DesktopSession(
        "c1",
        driver=DummyDriver(),
        decide_fn=strict_decide,
        permission_mode_resolver=lambda _cid: PermissionMode.AUTO,
    )

    # Tier 0 blocks: shell launch, Win+R, and password field (even with confirmed_by_user=True!)
    assert (
        await session.execute_lines(['open "powershell"'], confirmed_by_user=True)
    ).startswith("denied:")
    assert (
        await session.execute_lines(["press win+r"], confirmed_by_user=True)
    ).startswith("denied:")
    assert (
        await session.execute_lines(['click @"账户密码"'], confirmed_by_user=True)
    ).startswith("denied:")

    # Tier 1 benign fast-pass: double-clicking song "晴天" executes immediately
    ok_res = await session.execute_lines(['double @"晴天"'])
    assert "ok: clicked #1" in ok_res
    assert executed == ["left:2:#1"]

    # Tier 2 risky button ("删除歌单"): first asks confirmation, self-bypass on same utterance fails
    ask1 = await session.execute_lines(['click @"删除歌单"'])
    assert ask1.startswith("confirmation_required:")
    bypass = await session.execute_lines(['click @"删除歌单"'], confirmed_by_user=True)
    assert bypass.startswith("confirmation_required:")

    # After user speaks a new utterance, single-use confirmation succeeds once, then resets!
    session.note_user_utterance()
    confirmed = await session.execute_lines(
        ['click @"删除歌单"'], confirmed_by_user=True
    )
    assert "ok: clicked #2" in confirmed
    replay = await session.execute_lines(['click @"删除歌单"'], confirmed_by_user=True)
    assert replay.startswith("confirmation_required:")


def test_gemini_realtime_enables_all_video_and_context_compression(monkeypatch) -> None:
    monkeypatch.setattr("suzent.voice.realtime.resolve_api_key", lambda _p: "test-key")
    _id, model = resolve_realtime_model(
        VoiceSettings(realtime_model="gemini/gemini-3.8-live")
    )
    assert model.settings["google_turn_coverage"] == "all_video"
    assert model.settings["google_context_compression"] == {}


@pytest.mark.asyncio
async def test_voice_bridge_screen_watch_streams_host_frames() -> None:
    sent_to_provider: list[tuple[Any, bool]] = []
    sent_to_client: list[dict[str, Any]] = []

    class FakeSession:
        audio_input_sample_rate = 16000
        audio_output_sample_rate = 24000

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def send(self, content: Any, *, respond: bool = True):
            sent_to_provider.append((content, respond))

        async def stream_audio(self):
            if False:
                yield b""

        async def stream_transcripts(self, **_kw):
            if False:
                yield None

        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(10)
            raise StopAsyncIteration

    class FakeWebSocket:
        def __init__(self) -> None:
            self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
            self._queue.put_nowait(
                {
                    "type": "websocket.receive",
                    "text": '{"type":"screen_watch","enabled":true}',
                }
            )

        async def send_json(self, msg: dict[str, Any]) -> None:
            sent_to_client.append(msg)
            if msg.get("type") == "screen_watch" and msg.get("enabled") is True:
                await self._queue.put(
                    {"type": "websocket.receive", "text": '{"type":"stop"}'}
                )

        async def send_bytes(self, _b: bytes) -> None:
            pass

        async def receive(self) -> dict[str, Any]:
            return await self._queue.get()

        async def close(self) -> None:
            pass

    class FakeWatchDesktop(DesktopSession):
        def __init__(self) -> None:
            self.closed = False

        def note_user_utterance(self) -> None:
            pass

        async def capture_watch_frame(self, *, app: str | None = None):
            reg = CaptureRegion(0, 0, 1920, 1080, 1280, 720)
            frame = DesktopFrame(
                seq=1,
                jpeg=b"\xff\xd8\xff\xe0fakejpeg\xff\xd9",
                region=reg,
                captured_at=1.0,
                thumb_luma=_thumb_bytes(80),
            )
            return frame, None

        async def close(self) -> None:
            self.closed = True

    fake_desktop = FakeWatchDesktop()
    bridge = VoiceBridge(
        FakeWebSocket(),  # type: ignore[arg-type]
        "chat-watch",
        session_factory=lambda: FakeSession(),
        startup_messages=[],
        persist=lambda _entries: None,
        desktop=fake_desktop,
        desktop_enabled=lambda: True,
    )
    await bridge.run()

    watch_acks = [m for m in sent_to_client if m.get("type") == "screen_watch"]
    assert watch_acks == [{"type": "screen_watch", "enabled": True}]
    images = [
        c
        for c, respond in sent_to_provider
        if isinstance(c, BinaryImage) and respond is False
    ]
    assert len(images) == 1
    assert images[0].media_type == "image/jpeg"
    assert fake_desktop.closed is True


def test_browser_tab_telemetry_stripping_and_suzent_webui_self_filter() -> None:
    from suzent.desktop.driver import _window_hosts_suzent_active_tab
    from suzent.desktop.elements import clean_ui_text

    assert (
        clean_ui_text(
            "潜影科技-Robot-Cameraman-BP-20261216(1).pdf - 睡眠 - 内存使用率 - 374 MB"
        )
        == "潜影科技-Robot-Cameraman-BP-20261216(1).pdf"
    )
    assert (
        clean_ui_text("trycua/cua - Discarded - Memory usage - 199 MB") == "trycua/cua"
    )

    suzent_tab_els = [
        SimpleNamespace(role="Document", label="Suzent", in_web_content=None),
        SimpleNamespace(role="Button", label="Open Regent", in_web_content=True),
        SimpleNamespace(role="Button", label="Start voice mode", in_web_content=True),
        SimpleNamespace(role="Text", label='click @"前沿科技"', in_web_content=True),
        SimpleNamespace(role="TabItem", label="潜影科技.pdf", in_web_content=None),
    ]
    assert _window_hosts_suzent_active_tab(suzent_tab_els) is True

    github_tab_els = [
        SimpleNamespace(
            role="Document", label="cyzus/suzent - GitHub", in_web_content=None
        ),
        SimpleNamespace(role="Button", label="Pull requests", in_web_content=True),
    ]
    assert _window_hosts_suzent_active_tab(github_tab_els) is False


@pytest.mark.asyncio
async def test_batch_focus_reuse_and_cross_step_reobserve() -> None:
    import time

    observe_calls = 0
    events: list[str] = []

    class BatchDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            nonlocal observe_calls
            observe_calls += 1
            reg = CaptureRegion(0, 0, 1000, 800, 1000, 800)
            # First observe shows Tab; second observe (after clicking Tab) reveals Page Input!
            if observe_calls == 1:
                els = {
                    1: TrackedElement(
                        num=1,
                        token="t1",
                        pid=1,
                        window_id=10,
                        snapshot_id="s1",
                        role="tab",
                        label="潜影科技.pdf",
                        value="",
                        actions=("click",),
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        phys_rect=(20.0, 200.0, 200.0, 40.0),
                        norm_center=(120, 275),
                    )
                }
            else:
                els = {
                    1: TrackedElement(
                        num=1,
                        token="t2",
                        pid=1,
                        window_id=10,
                        snapshot_id="s2",
                        role="textfield",
                        label="页码输入框",
                        value="3",
                        actions=("set_value",),
                        is_password=False,
                        in_web_content=True,
                        enabled=True,
                        phys_rect=(500.0, 100.0, 60.0, 32.0),
                        norm_center=(530, 145),
                    )
                }
            tbl = ElementTable(
                snapshot_id=f"s{observe_calls}",
                frame_seq=observe_calls,
                pid=1,
                window_id=10,
                app_name="msedge.exe",
                window_title="Edge",
                region=reg,
                elements=els,
            )
            frm = DesktopFrame(
                seq=observe_calls, jpeg=b"jpg", region=reg, captured_at=time.monotonic()
            )
            store.latest_frame = frm
            store.latest_table = tbl
            return frm, tbl

        async def click_element(self, el, *, count=1, button="left"):
            events.append(f"click:{el.label}")
            return f"ok: clicked #{el.num}"

        async def type_text(
            self, text, *, element=None, clear_first=None, already_focused=False
        ):
            eff_clear = (element is not None) if clear_first is None else clear_first
            events.append(f"type:{text}:clear={eff_clear}:reused={already_focused}")
            return f"ok: typed {text}"

        async def press_combo(self, combo, *, win=None):
            events.append(f"press:{combo}")
            return f"ok: pressed {combo}"

        async def inspect_focused_control(self, *, win=None):
            from suzent.desktop.driver import FocusedControlInfo

            return FocusedControlInfo(
                role="textfield", label="页码输入框", is_password=False
            )

    session = DesktopSession(
        "chat-batch",
        driver=BatchDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. Cross-UI batch: clicking tab invalidates pre-click table so step 2 re-observes & finds 页码输入框!
    out1 = await session.execute_lines(
        ['click @"潜影科技.pdf"', 'fill @"页码输入框" "19"', "press enter"]
    )
    assert "ok: typed 19" in out1
    assert observe_calls == 2
    assert events == [
        "click:潜影科技.pdf",
        "click:页码输入框",
        "type:19:clear=True:reused=True",
        "press:enter",
    ]

    # 2. Same-target batch: click @"页码输入框" -> press ctrl+a -> type @"页码输入框" "25"
    # reuses focus without re-observing or double-clicking!
    events.clear()
    out2 = await session.execute_lines(
        [
            'click @"页码输入框"',
            "press ctrl+a",
            "press backspace",
            'type @"页码输入框" "25"',
            "press enter",
        ]
    )
    assert "ok: typed 25" in out2
    assert events == [
        "click:页码输入框",
        "press:ctrl+a",
        "press:backspace",
        "type:25:clear=True:reused=True",
        "press:enter",
    ]


def test_at_hash_ref_parsing_and_web_url_resolution() -> None:
    from suzent.desktop.driver import _resolve_web_url

    c = parse_command_line("click @#153")
    assert c.verb == "click" and c.target == "#153"

    assert _resolve_web_url("google.com") == "https://google.com"
    assert (
        _resolve_web_url("docs.google.com/document")
        == "https://docs.google.com/document"
    )
    assert _resolve_web_url("Google Docs") == "https://docs.google.com"
    assert _resolve_web_url("cloudmusic.exe") is None
    assert _resolve_web_url("网易云音乐") is None


@pytest.mark.asyncio
async def test_global_physical_input_lock_serializes_concurrent_sessions() -> None:
    trace: list[str] = []

    class SlowActDriver:
        def __init__(self, tag: str) -> None:
            self.tag = tag

        async def press_combo(self, combo, *, win=None):
            trace.append(f"{self.tag}:start:{combo}")
            await asyncio.sleep(0.06)
            trace.append(f"{self.tag}:end:{combo}")
            return f"ok: pressed {combo}"

    s1 = DesktopSession(
        "chat-subagent-1",
        driver=SlowActDriver("A"),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    s2 = DesktopSession(
        "chat-subagent-2",
        driver=SlowActDriver("B"),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    await asyncio.gather(
        s1.execute_lines(["press enter", "press tab"]),
        s2.execute_lines(["press space", "press escape"]),
    )

    # All steps of the first batch must complete atomically before the second batch starts!
    assert trace[:4] in (
        ["A:start:enter", "A:end:enter", "A:start:tab", "A:end:tab"],
        ["B:start:space", "B:end:space", "B:start:escape", "B:end:escape"],
    )


@pytest.mark.asyncio
async def test_hedged_parallel_tier2_tier3_and_active_browser_tab_hijack_guard() -> (
    None
):
    import time

    region = CaptureRegion(
        x=0, y=0, width=1000, height=800, image_width=1000, image_height=800
    )
    frame = DesktopFrame(
        seq=1,
        jpeg=b"fake-jpeg",
        region=region,
        captured_at=time.monotonic(),
        app_name="msedge.exe",
        window_title="Google 文档 和另外 14 个页面 - 个人 - Microsoft Edge",
    )
    elements = {
        34: TrackedElement(
            num=34,
            token="t34",
            pid=1,
            window_id=10,
            snapshot_id="s1",
            role="tab",
            label="Google 文档",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(10.0, 200.0, 300.0, 50.0),
            norm_center=(155, 281),
        ),
        35: TrackedElement(
            num=35,
            token="t35",
            pid=1,
            window_id=10,
            snapshot_id="s1",
            role="tab",
            label="潜影科技-BP.pdf",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(10.0, 260.0, 300.0, 50.0),
            norm_center=(155, 356),
        ),
    }
    table = ElementTable(
        snapshot_id="s1",
        frame_seq=1,
        pid=1,
        window_id=10,
        app_name="msedge.exe",
        window_title="Google 文档 和另外 14 个页面 - 个人 - Microsoft Edge",
        region=region,
        elements=elements,
    )

    async def slow_hijacking_decide(
        output_type: type[Any], state: str, **_kw: Any
    ) -> Any:
        # Verify browser chrome tags are injected into the L2 prompt
        assert "[browser-tab]" in state
        await asyncio.sleep(0.16)
        if "前沿科技" in state:
            return Decided(
                output=output_type(choice="35"),
                confidence={"choice": 0.88},
                model_id="test",
            )
        # Simulate L2 mistakenly picking the already-active tab #34 ("Google 文档") for "空白文档"
        return Decided(
            output=output_type(choice="34"),
            confidence={"choice": 0.72},
            model_id="test",
        )

    async def parallel_vision(target: str, f: DesktopFrame) -> tuple[int, int] | None:
        await asyncio.sleep(0.20)
        if target == "空白文档":
            return (420, 360)
        return None

    resolver = DesktopResolver(
        decide_fn=slow_hijacking_decide,
        vision_grounder=parallel_vision,
        vision_hedge_delay_s=0.04,
    )

    # 1. "空白文档" rejects active tab #34 hijack AND completes via hedged parallel Vision (~0.24s < 0.36s serial)!
    t0 = time.perf_counter()
    res_blank = await resolver.resolve("空白文档", table=table, frame=frame)
    elapsed = time.perf_counter() - t0
    assert res_blank is not None
    assert res_blank.via == "vision"
    assert (res_blank.phys_x, res_blank.phys_y) == (420, 360)
    assert elapsed < 0.32

    # 2. Background tab switch ("前沿科技" -> inactive tab #35 "潜影科技-BP.pdf") is still allowed!
    res_bg = await resolver.resolve("前沿科技", table=table, frame=frame)
    assert res_bg is not None
    assert res_bg.via == "ax_choice"
    assert res_bg.element == elements[35]


@pytest.mark.asyncio
async def test_exe_suffix_window_matching_tile_change_and_voice_post_act_refresh() -> (
    None
):
    import time

    from suzent.desktop.driver import CuaDesktopDriver, WindowSummary
    from suzent.desktop.elements import (
        THUMB_HEIGHT,
        THUMB_WIDTH,
        frame_change_mad,
        frame_has_visual_change,
    )
    from suzent.desktop.resolver import match_element_table
    from suzent.voice.realtime import build_front_desk_agent

    # 1. .exe suffix in query or _active_app_hint ("cloudmusic.exe", "ChatGPT.exe") matches live windows!
    class StubWinDriver(CuaDesktopDriver):
        async def list_windows(
            self, *, include_minimized: bool = True, exclude_suzent: bool = False
        ):
            return [
                WindowSummary(
                    100, 1001, "cloudmusic.exe", "网易云音乐", 0, 0, 1200, 800, False
                ),
                WindowSummary(
                    200, 2002, "ChatGPT.exe", "ChatGPT", 0, 0, 1000, 700, False
                ),
            ]

    drv = StubWinDriver()
    w_cm = await drv.find_window("cloudmusic.exe")
    w_gpt = await drv.find_window("ChatGPT.exe")
    assert w_cm is not None and w_cm.window_id == 1001
    assert w_gpt is not None and w_gpt.window_id == 2002

    # 2. Sub-window 12x12 tile change with tiny global MAD (<0.3) triggers frame_has_visual_change!
    region = CaptureRegion(0, 0, 2880, 1800, 1280, 800)
    base_luma = bytes([40] * (THUMB_WIDTH * THUMB_HEIGHT))
    mut_arr = bytearray(base_luma)
    for dy in range(12):
        for dx in range(12):
            mut_arr[dy * THUMB_WIDTH + dx] = (
                52  # +12 in 1/40th tile -> global MAD = 0.30, tile MAD = 12.0
            )
    f_prev = DesktopFrame(
        1,
        b"j1",
        region,
        time.monotonic(),
        thumb_luma=base_luma,
        window_id=10,
        window_title="A",
    )
    f_same = DesktopFrame(
        2,
        b"j1",
        region,
        time.monotonic(),
        thumb_luma=base_luma,
        window_id=10,
        window_title="A",
    )
    f_tile = DesktopFrame(
        3,
        b"j2",
        region,
        time.monotonic(),
        thumb_luma=bytes(mut_arr),
        window_id=10,
        window_title="A",
    )
    assert not frame_has_visual_change(f_prev, f_same)
    assert frame_change_mad(f_prev, f_tile) < 0.35
    assert frame_has_visual_change(f_prev, f_tile)

    # 3. Song title statictext "STORM II" beats secondary Album hyperlink link "STORM"
    els = {
        1: TrackedElement(
            1,
            "t1",
            1,
            10,
            "s",
            "statictext",
            "STORM II (风暴 Part II)",
            "",
            (),
            False,
            False,
            True,
            (200, 400, 320, 36),
            (360, 418),
        ),
        2: TrackedElement(
            2,
            "t2",
            1,
            10,
            "s",
            "link",
            "STORM",
            "",
            (),
            False,
            False,
            True,
            (750, 400, 95, 35),
            (797, 418),
        ),
    }
    tbl = ElementTable("s", 1, 1, 10, "cloudmusic.exe", "网易云音乐", region, els)
    hit = match_element_table("STORM", tbl)
    assert hit is not None and hit[0].num == 1

    # 4. Voice desktop_look & desktop_act push fresh DesktopFrame and return [Updated window: ...]
    pushed_frames: list[DesktopFrame] = []

    class RefreshStubDriver:
        def __init__(self) -> None:
            self.page = 1

        async def press_combo(self, combo, *, win=None):
            self.page += 1
            return f"ok: pressed {combo}"

        async def observe(self, store, **_kw):
            f = DesktopFrame(
                self.page,
                b"fresh-jpeg",
                region,
                time.monotonic(),
                app_name="cloudmusic.exe",
                window_title=f"Page-{self.page}",
            )
            t = ElementTable(
                f"s{self.page}",
                self.page,
                1,
                1001,
                "cloudmusic.exe",
                f"Page-{self.page}",
                region,
                els,
            )
            store.update(frame=f, table=t)
            return f, t

    sess = DesktopSession(
        "voice-refresh-test",
        driver=RefreshStubDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    class StubRouter:
        async def delegate(self, req: str) -> str:
            return req

        async def cancel_task(self) -> str:
            return "cancelled"

    ag = build_front_desk_agent(
        StubRouter(),  # type: ignore[arg-type]
        desktop=sess,
        on_desktop_frame=lambda fr: pushed_frames.append(fr),
        share_frames=lambda: True,
        desktop_enabled=lambda: True,
    )
    tools = ag._function_toolset.tools
    look_out = await tools["desktop_look"].function()
    assert "Page-1" in look_out and len(pushed_frames) == 1
    act_out = await tools["desktop_act"].function(lines=["press enter"])
    assert "[Updated window: cloudmusic.exe — Page-2" in act_out
    assert len(pushed_frames) == 2 and pushed_frames[-1].window_title == "Page-2"


@pytest.mark.asyncio
async def test_denied_secret_and_password_commands_never_leak_into_logs_or_overlay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.session as session_mod

    logged_lines: list[str] = []
    overlay_events: list[dict[str, object]] = []

    def _capture_info(fmt: str, *args: object) -> None:
        logged_lines.append(fmt.format(*args) if args else fmt)

    async def _capture_overlay(action: str, **kwargs: object) -> None:
        overlay_events.append({"action": action, **kwargs})

    monkeypatch.setattr(session_mod.logger, "info", _capture_info)
    monkeypatch.setattr(session_mod, "emit_desktop_overlay", _capture_overlay)

    class _NoopDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

    sess = DesktopSession(
        "secret-redaction-test",
        driver=_NoopDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    secret_token = "sk-abcdefghijklmnopqrstuvwxyz123456"
    pwd_value = "SuperSecretPassphrase99!"

    out_secret = await sess.execute_lines([f'type "{secret_token}"'])
    out_pwd = await sess.execute_lines([f'type @"登录密码" "{pwd_value}"'])

    assert out_secret.startswith("denied:")
    assert out_pwd.startswith("denied:")
    combined_logs = "\n".join(logged_lines)
    combined_overlay = repr(overlay_events)
    assert secret_token not in combined_logs
    assert secret_token not in combined_overlay
    assert secret_token not in out_secret
    assert pwd_value not in combined_logs
    assert pwd_value not in combined_overlay
    assert pwd_value not in out_pwd
    assert "[REDACTED]" in combined_logs


@pytest.mark.asyncio
async def test_numbered_ref_revalidates_identity_or_rejects_stale_on_table_refresh() -> (
    None
):
    import time

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    clicked_labels: list[str] = []
    phase = "initial"

    def _el(
        num: int, label: str, y: float, *, role: str = "button", snap: str = "s1"
    ) -> TrackedElement:
        return TrackedElement(
            num=num,
            token=f"e{num}",
            pid=100,
            window_id=500,
            snapshot_id=snap,
            role=role,
            label=label,
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(100.0, y, 160.0, 36.0),
            norm_center=(180, round((y + 18.0) * 1000 / 800)),
        )

    class _ShiftingDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            if phase == "initial":
                # Caller observes #1="Open Menu", #2="Settings", #3="Temporary Banner"
                els = {
                    1: _el(1, "Open Menu", 80.0, snap="s1"),
                    2: _el(2, "Settings", 140.0, snap="s1"),
                    3: _el(3, "Temporary Banner", 200.0, snap="s1"),
                }
                tbl = ElementTable("s1", seq, 100, 500, "app", "Main", region, els)
            elif phase == "shifted":
                # Popup inserted at #1! Now #2 is "Delete Account", while "Settings" moved to #3
                # and "Temporary Banner" vanished completely!
                els = {
                    1: _el(1, "Popup Header", 40.0, snap="s2"),
                    2: _el(2, "Delete Account", 90.0, snap="s2"),
                    3: _el(3, "Settings", 180.0, snap="s2"),
                }
                tbl = ElementTable("s2", seq, 100, 500, "app", "Main", region, els)
            else:
                els = {}
                tbl = ElementTable("s3", seq, 100, 500, "app", "Main", region, els)
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el, *, count=1, button="left"):
            clicked_labels.append(el.label)
            return f"ok: clicked #{el.num} ({el.describe()})"

    sess = DesktopSession(
        "ref-identity-test",
        driver=_ShiftingDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. Expose initial snapshot (#2 = "Settings", #3 = "Temporary Banner")
    await sess.observe_for_planner()
    assert sess.store.exposed_table is not None
    assert sess.store.exposed_table.snapshot_id == "s1"

    # Simulate >2.2s elapsed AND UI insertion shifting indices in the live window
    sess.store.latest_table.captured_at = time.monotonic() - 5.0
    phase = "shifted"

    # Clicking #2 (which was "Settings" in exposed s1, even though s2's #2 is "Delete Account")
    # must revalidate identity onto s2's #3 ("Settings") and NEVER click "Delete Account"!
    res_shifted = await sess.execute_lines(["click #2"])
    assert "ok: clicked #3" in res_shifted
    assert clicked_labels == ["Settings"]

    # Clicking #3 (which was "Temporary Banner" in exposed s1, now gone in s2 while s2's #3 is "Settings")
    # must reject the stale #3 reference rather than clicking "Settings"!
    sess.store.latest_table.captured_at = time.monotonic() - 5.0
    res_stale = await sess.execute_lines(["click #3"])
    assert res_stale.startswith("not_found:")
    assert "stale" in res_stale
    assert clicked_labels == ["Settings"]


@pytest.mark.asyncio
async def test_voice_enforces_chat_desktop_denial_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.database as db_mod
    from suzent.voice.realtime import build_front_desk_agent

    executed: list[str] = []

    class _FakeChat:
        def __init__(self, policy: dict[str, str]) -> None:
            self.config = {
                "permission_mode": "auto",
                "tool_approval_policy": policy,
            }

    policies_by_chat = {
        "chat-deny-cls": _FakeChat({"DesktopTool": "always_deny"}),
        "chat-deny-alias": _FakeChat({"desktop": "always_deny"}),
    }

    class _FakeDB:
        def get_chat_config(self, cid: str):
            chat = policies_by_chat.get(cid)
            return chat.config if chat is not None else None

    monkeypatch.setattr(db_mod, "get_database", lambda: _FakeDB())

    class _RecordingDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def press_combo(self, combo, *, win=None):
            executed.append(combo)
            return f"ok: pressed {combo}"

        async def list_windows(self, **_kw):
            executed.append("list_windows")
            return []

    class _StubRouter:
        chat_id = "chat-deny-cls"

        async def delegate(self, req: str) -> str:
            return req

        async def cancel_task(self) -> str:
            return "cancelled"

    for cid in ("chat-deny-cls", "chat-deny-alias"):
        sess = DesktopSession(cid, driver=_RecordingDriver())
        ag = build_front_desk_agent(
            _StubRouter(),
            desktop=sess,
            desktop_enabled=lambda: True,
        )  # type: ignore[arg-type]
        tools = ag._function_toolset.tools
        act_res = await tools["desktop_act"].function(lines=["press enter"])
        look_res = await tools["desktop_look"].function()
        win_res = await tools["desktop_windows"].function()
        find_res = await tools["desktop_find"].function(target="Search")
        assert act_res.startswith("denied:")
        assert look_res.startswith("denied:")
        assert win_res.startswith("denied:")
        assert '"denied":true' in find_res
        assert executed == []


@pytest.mark.asyncio
async def test_secondary_monitor_coordinates_preserved_for_click_hover_and_drag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.driver as drv_mod

    overlay_events: list[dict[str, object]] = []

    async def _capture_overlay(action: str, **kwargs: object) -> None:
        overlay_events.append({"action": action, **kwargs})

    monkeypatch.setattr(drv_mod, "emit_desktop_overlay", _capture_overlay)
    monkeypatch.setattr(
        drv_mod, "_os_virtual_screen_rect", lambda w, h, _s: (0.0, 0.0, 3840.0, 1080.0)
    )

    clicks: list[tuple[object, object]] = []
    moves: list[tuple[float, float, object, object]] = []
    drags: list[tuple[float, float, float, float, object, object]] = []

    class _FakeCD:
        class ActionTarget:
            @staticmethod
            def DESKTOP(display_id: str):
                return ("desktop", display_id)

            @staticmethod
            def WINDOW(*, pid: int, window_id: int):
                return ("window", pid, window_id)

        class ClickPosition:
            @staticmethod
            def COORDINATES(x: float, y: float):
                return (x, y)

        class InputDeliveryMode:
            FOREGROUND = "foreground"

        class ClickButton:
            LEFT = "left"
            RIGHT = "right"
            MIDDLE = "middle"

        class DesktopScope:
            DESKTOP = "desktop"

        class MoveCursorInput:
            def __init__(self, *, x, y, target, scope, session):
                self.x, self.y, self.target, self.scope = x, y, target, scope

        class ClickInput:
            def __init__(self, *, target, position, **_kw):
                self.target, self.position = target, position

        class DragInput:
            def __init__(self, *, from_x, from_y, to_x, to_y, target, scope, **_kw):
                self.from_x, self.from_y, self.to_x, self.to_y = (
                    from_x,
                    from_y,
                    to_x,
                    to_y,
                )
                self.target, self.scope = target, scope

    class _RawMultiMonDriver:
        async def call_tool(self, name: str, payload: str):
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

        async def move_cursor(self, inp):
            moves.append((inp.x, inp.y, inp.target, inp.scope))
            return SimpleNamespace(is_error=False, text="ok")

        async def click(self, inp):
            clicks.append((inp.target, inp.position))
            return SimpleNamespace(is_error=False, text="ok")

        async def drag(self, inp):
            drags.append(
                (inp.from_x, inp.from_y, inp.to_x, inp.to_y, inp.target, inp.scope)
            )
            return SimpleNamespace(is_error=False, text="ok")

    drv = CuaDesktopDriver(raw_driver=_RawMultiMonDriver())
    drv._screen_size_cache = (1920.0, 1080.0, 1.0)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeCD)
    # Register an observed window on secondary monitor [1920..3840, 0..1080] with 960x540 CUA screenshot
    drv._cua_window_spaces[(77, 888)] = (1920.0, 0.0, 1920.0, 1080.0, 960, 540)

    # 1. Click at (2200, 500) on secondary monitor must NOT clamp to 1918 and must target WINDOW(77, 888)
    #    using window-scoped agent cursor (scope=None) rather than moving the real OS desktop mouse!
    out_click = await drv.click_phys_point(2200, 500, window_target=(77, 888))
    assert "(2200,500)" in out_click
    assert clicks == [(("window", 77, 888), (140.0, 250.0))]
    assert moves[-1] == (140.0, 250.0, ("window", 77, 888), None)

    # 2. Hover at (2500, 400) preserves physical coordinates!
    out_hover = await drv.hover_phys_point(2500, 400, window_target=(77, 888))
    assert "(2500,400)" in out_hover
    assert overlay_events[-1]["x"] == 2500.0 and overlay_events[-1]["y"] == 400.0

    # 3. Drag on secondary monitor inside same window dispatches window-local DragInput;
    # cross-window secondary drag dispatches desktop-scoped physical coordinates!
    out_drag = await drv.drag_phys_points(2100, 300, 2500, 700, window_target=(77, 888))
    assert "(2100,300) -> (2500,700)" in out_drag
    assert drags[-1] == (90.0, 150.0, 290.0, 350.0, ("window", 77, 888), None)


@pytest.mark.asyncio
async def test_launch_or_focus_url_selects_browser_that_opened_url_not_hardcoded_edge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import webbrowser
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import WindowSummary

    opened_urls: list[str] = []
    focused_ids: list[int] = []
    url_opened = False

    def _fake_open(url: str, new: int = 0) -> bool:
        nonlocal url_opened
        opened_urls.append(url)
        url_opened = True
        return True

    monkeypatch.setattr(webbrowser, "open", _fake_open)
    monkeypatch.setattr(drv_mod, "_detect_default_browser_hint", lambda: "chrome")
    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda wid: wid == 202)

    edge_win = WindowSummary(
        pid=10,
        window_id=101,
        app_name="msedge.exe",
        title="Unrelated Work Page - Microsoft Edge",
        x=0,
        y=0,
        width=1200,
        height=800,
    )
    chrome_before = WindowSummary(
        pid=20,
        window_id=202,
        app_name="chrome.exe",
        title="New Tab - Google Chrome",
        x=40,
        y=40,
        width=1200,
        height=800,
    )
    chrome_after = WindowSummary(
        pid=20,
        window_id=202,
        app_name="chrome.exe",
        title="Google Docs - Google Chrome",
        x=40,
        y=40,
        width=1200,
        height=800,
    )

    class _DualBrowserDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def list_windows(self, **_kw):
            if not url_opened:
                return [edge_win, chrome_before]
            # Even if Edge stays in list, Chrome retitled/foregrounded after webbrowser.open!
            return [edge_win, chrome_after]

        async def bring_to_front(self, win: WindowSummary) -> WindowSummary:
            focused_ids.append(win.window_id)
            return win

        async def _wait_for_browser_web_dom(self, win: WindowSummary, **_kw) -> None:
            return None

    drv = _DualBrowserDriver()
    chosen = await drv.launch_or_focus("docs.google.com")
    assert opened_urls == ["https://docs.google.com"]
    assert chosen.window_id == 202
    assert chosen.app_name == "chrome.exe"
    assert focused_ids == [202]


@pytest.mark.asyncio
async def test_observe_after_invalidates_stale_frame_and_targetless_type_focuses_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    import suzent.desktop.session as sess_mod
    from suzent.desktop.driver import WindowSummary
    from suzent.desktop.resolver import DesktopResolver

    monkeypatch.setattr(sess_mod, "_is_win32_hwnd_foreground", lambda _wid: False)

    vision_frames_seen: list[bytes] = []
    focused_windows: list[int] = []
    typed_texts: list[str] = []
    page_version = 1

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)

    class _PageDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            if query == "MissingApp":
                return None
            return WindowSummary(10, 555, "notepad.exe", "Notepad", 0, 0, 1000, 800)

        async def bring_to_front(self, win: WindowSummary) -> WindowSummary:
            focused_windows.append(win.window_id)
            return win

        async def observe(self, store, *, include_screenshot: bool = True, **_kw):
            seq = store.next_seq()
            frm = (
                DesktopFrame(
                    seq=seq,
                    jpeg=f"jpeg-v{page_version}".encode("utf-8"),
                    region=region,
                    captured_at=time.monotonic(),
                )
                if include_screenshot
                else None
            )
            tbl = ElementTable(
                f"s{seq}",
                seq,
                10,
                555,
                "notepad.exe",
                f"Notepad-v{page_version}",
                region,
                {},
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            return f"ok: clicked ({px},{py})"

        async def type_text(self, text: str, **_kw) -> str:
            typed_texts.append(text)
            return f"ok: typed {text}"

        async def inspect_focused_control(self, *, win=None):
            from suzent.desktop.driver import FocusedControlInfo

            return FocusedControlInfo(
                role="textfield", label="Notepad Editor", is_password=False
            )

        async def press_combo(self, combo: str, **_kw) -> str:
            nonlocal page_version
            page_version += 1
            return f"ok: pressed {combo}"

    async def _vision_grounder(
        _target: str, frame: DesktopFrame
    ) -> tuple[int, int] | None:
        vision_frames_seen.append(frame.jpeg)
        return (400, 300)

    async def _no_decide(*_a, **_kw):
        return None

    sess = DesktopSession(
        "frame-and-focus-test",
        driver=_PageDriver(),
        resolver=DesktopResolver(
            decide_fn=_no_decide, vision_grounder=_vision_grounder
        ),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. Initial observe captures jpeg-v1; act with observe_after=True advances page to v2
    # using include_screenshot=False. Immediate Vision grounding (<1s) MUST recapture jpeg-v2!
    await sess.observe_for_planner(app="Notepad")
    assert sess.store.latest_frame is not None
    assert sess.store.latest_frame.jpeg == b"jpeg-v1"

    await sess.execute_lines(["press enter"], app="Notepad", observe_after=True)
    assert sess.store.latest_frame is None

    await sess.execute_lines(['click @"Custom Canvas Button"'], app="Notepad")
    assert vision_frames_seen == [b"jpeg-v2"]

    # 2. Targetless `type "hello"` with `app="Notepad"` must focus Notepad before typing,
    # and fail with `not_found:` when `app="MissingApp"` cannot be found!
    focused_windows.clear()
    out_type = await sess.execute_lines(['type "hello world"'], app="Notepad")
    assert "ok: typed hello world" in out_type
    assert focused_windows == [555]
    assert typed_texts == ["hello world"]

    out_missing = await sess.execute_lines(['type "should not type"'], app="MissingApp")
    assert out_missing.startswith("not_found:")
    assert typed_texts == ["hello world"]


@pytest.mark.asyncio
async def test_unresolved_app_scope_rejected_and_watch_preserves_exposed_refs() -> None:
    import time
    from suzent.desktop.driver import WindowSummary

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    clicked_labels: list[str] = []
    watch_mode = False

    class _ScopedWatchDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            if query in (None, "Chrome", "chrome.exe"):
                return WindowSummary(10, 700, "chrome.exe", "Chrome", 0, 0, 1000, 800)
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            if not watch_mode:
                el = TrackedElement(
                    num=1,
                    token="e1",
                    pid=100,
                    window_id=700,
                    snapshot_id="s-look",
                    role="button",
                    label="Search",
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(120.0, 80.0, 100.0, 32.0),
                    norm_center=(170, 120),
                )
            else:
                # Background watch sees a popup inserted at #1 ("Dangerous Action"), shifting "Search" to #2
                el = TrackedElement(
                    num=1,
                    token="e1-watch",
                    pid=100,
                    window_id=700,
                    snapshot_id="s-watch",
                    role="button",
                    label="Dangerous Action",
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(120.0, 40.0, 140.0, 32.0),
                    norm_center=(190, 70),
                )
            els = {1: el}
            if watch_mode:
                els[2] = TrackedElement(
                    num=2,
                    token="e2-watch",
                    pid=100,
                    window_id=700,
                    snapshot_id="s-watch",
                    role="button",
                    label="Search",
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(120.0, 110.0, 100.0, 32.0),
                    norm_center=(170, 158),
                )
            tbl = ElementTable(
                "s-watch" if watch_mode else "s-look",
                seq,
                100,
                700,
                "chrome.exe",
                "Chrome",
                region,
                els,
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el, **_kw) -> str:
            clicked_labels.append(el.label)
            return f"ok: clicked #{el.num} ({el.describe()})"

    sess = DesktopSession(
        "app-scope-and-watch-test",
        driver=_ScopedWatchDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # Expose Chrome's #1 = "Search"
    await sess.observe_for_planner(app="Chrome")
    assert sess.store.exposed_table is not None
    assert sess.store.exposed_table.snapshot_id == "s-look"

    # 1. Unresolved explicit `app="NotRunningApp"` must return `not_found:` for BOTH semantic
    # and numbered targets without clicking Chrome's cached #1="Search"!
    miss_sem = await sess.execute_lines(['click @"Search"'], app="NotRunningApp")
    miss_num = await sess.execute_lines(["click #1"], app="NotRunningApp")
    miss_find = await sess.find_target("Search", app="NotRunningApp")
    assert miss_sem.startswith("not_found:")
    assert miss_num.startswith("not_found:")
    assert miss_find["found"] is False
    assert clicked_labels == []

    # 2. Background screen_watch tick captures s-watch (where #1 is "Dangerous Action" and #2 is "Search")
    # without exposing s-watch's #N table to the model. Clicking #1 must still refer to s-look's #1 ("Search")!
    watch_mode = True
    await sess.capture_watch_frame()
    assert sess.store.exposed_table is not None
    assert sess.store.exposed_table.snapshot_id == "s-look"

    ok_click = await sess.execute_lines(["click #1"], app="Chrome")
    assert "ok: clicked #2" in ok_click
    assert clicked_labels == ["Search"]


@pytest.mark.asyncio
async def test_shortcut_press_invalidates_observations_and_coord_type_extracts_text() -> (
    None
):
    import time

    # 1. `type 500 500 "hello"` and `type @250,400 "world"` must extract only the trailing text!
    c_space = parse_command_line('type 500 500 "hello"', allow_raw_coords=True)
    assert c_space.coords == (500, 500)
    assert c_space.target is None
    assert c_space.text == "hello"

    c_at = parse_command_line('type @250,400 "world"', allow_raw_coords=True)
    assert c_at.coords == (250, 400)
    assert c_at.target is None
    assert c_at.text == "world"

    # Bare numeric text `type "100 200"` or `type 100 200` without trailing text types into focus
    c_bare = parse_command_line('type "100 200"', allow_raw_coords=True)
    assert c_bare.coords is None
    assert c_bare.text == "100 200"

    # 2. `['press ctrl+tab', 'click #1']` must invalidate the pre-shortcut table and re-observe
    # before resolving `#1` (rejecting `#1` when the switched tab replaced `#1` with a different button)!
    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    tab_idx = 1
    observe_count = 0
    clicked: list[str] = []

    class _TabSwitchDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            nonlocal observe_count
            observe_count += 1
            seq = store.next_seq()
            lbl = "Tab1 Submit" if tab_idx == 1 else "Tab2 Delete All"
            el = TrackedElement(
                num=1,
                token=f"e-{tab_idx}",
                pid=10,
                window_id=90,
                snapshot_id=f"s-tab-{tab_idx}",
                role="button",
                label=lbl,
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(200.0, 150.0, 120.0, 36.0),
                norm_center=(260, 210),
            )
            tbl = ElementTable(
                f"s-tab-{tab_idx}",
                seq,
                10,
                90,
                "msedge.exe",
                f"Tab{tab_idx}",
                region,
                {1: el},
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def press_combo(self, combo: str, **_kw) -> str:
            nonlocal tab_idx
            if combo == "ctrl+tab":
                tab_idx = 2
            return f"ok: pressed {combo}"

        async def click_element(self, el, **_kw) -> str:
            clicked.append(el.label)
            return f"ok: clicked #{el.num}"

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            clicked.append(f"pt:{px},{py}")
            return f"ok: clicked ({px},{py})"

        async def type_text(self, text: str, **_kw) -> str:
            clicked.append(f"typed:{text}")
            return f"ok: typed {text}"

        async def inspect_focused_control(self, *, win=None):
            from suzent.desktop.driver import FocusedControlInfo

            return FocusedControlInfo(
                role="textfield", label="Tab input", is_password=False
            )

    sess = DesktopSession(
        "shortcut-invalidate-test",
        driver=_TabSwitchDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    await sess.observe_for_planner()
    assert observe_count == 1

    # `press ctrl+tab` switches to Tab 2 (where #1 is "Tab2 Delete All", NOT "Tab1 Submit").
    # `click #1` MUST re-observe (observe_count == 2) and reject stale #1 instead of clicking Tab 2's #1!
    res = await sess.execute_lines(["press ctrl+tab", "click #1"])
    assert observe_count == 2
    assert "not_found:" in res and "stale" in res
    assert clicked == []

    # And `type 500 500 "hello"` clicks (500, 400) and types only `"hello"`!
    res_type = await sess.execute_lines(['type 500 500 "hello"'], allow_raw_coords=True)
    assert "ok: typed hello" in res_type
    assert clicked == ["pt:500,400", "typed:hello"]


@pytest.mark.asyncio
async def test_shortcut_alias_tier0_block_scroll_focus_and_window_id_scope_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    import time
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import WindowSummary

    # 1. On Windows/Linux (`sys.platform != "darwin"`), `cmd+r` / `command+r` / `cmd+x`
    # normalize to `win+r` / `win+x` and MUST be blocked by Tier 0 (`0:shortcut`)!
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda _wid: False)

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    brought_to_front: list[int] = []
    clicked_wins: list[tuple[int, str]] = []
    scrolled_points: list[tuple[float, float]] = []

    win_a = WindowSummary(10, 111, "appa.exe", "App A", 0, 0, 1000, 800)
    win_b = WindowSummary(20, 222, "appb.exe", "App B", 100, 50, 800, 600)

    class _FakeScrollCD:
        class ScrollDirection:
            UP = "up"
            DOWN = "down"
            LEFT = "left"
            RIGHT = "right"

        class DesktopScope:
            DESKTOP = "desktop"

        class ScrollBy:
            LINE = "line"

        class ScrollInput:
            def __init__(self, *, x, y, **_kw):
                self.x, self.y = x, y

    class _RawScrollDriver:
        async def call_tool(self, name: str, payload: str):
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

        async def scroll(self, inp):
            scrolled_points.append((inp.x, inp.y))
            return SimpleNamespace(is_error=False, text="ok")

    class _TwoWindowDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawScrollDriver())

        def _load_cua_module(self):
            return _FakeScrollCD

        async def find_window(self, query=None, *, window_id=None, **_kw):
            if window_id == 111 or query in ("App A", "appa.exe"):
                return win_a
            if window_id == 222 or query in ("App B", "appb.exe"):
                return win_b
            return None

        async def bring_to_front(self, win: WindowSummary) -> WindowSummary:
            brought_to_front.append(win.window_id)
            return win

        async def observe(self, store, *, app=None, window_id=None, **_kw):
            seq = store.next_seq()
            w = win_b if (window_id == 222 or app in ("App B", "appb.exe")) else win_a
            lbl = "Button in B" if w.window_id == 222 else "Button in A"
            el = TrackedElement(
                num=1,
                token=f"tok-{w.window_id}",
                pid=w.pid,
                window_id=w.window_id,
                snapshot_id=f"s-{w.window_id}-{seq}",
                role="button",
                label=lbl,
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(w.x + 100.0, w.y + 80.0, 120.0, 36.0),
                norm_center=(200, 160),
            )
            tbl = ElementTable(
                f"s-{w.window_id}-{seq}",
                seq,
                w.pid,
                w.window_id,
                w.app_name,
                w.title,
                region,
                {1: el},
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el, **_kw) -> str:
            clicked_wins.append((el.window_id, el.label))
            return f"ok: clicked #{el.num} ({el.describe()})"

    sess = DesktopSession(
        "round6-test",
        driver=_TwoWindowDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. `press cmd+r` and `press command+x` on Windows are blocked by Tier 0!
    deny_cmd_r = await sess.execute_lines(["press cmd+r"])
    deny_cmd_x = await sess.execute_lines(["press command+x"])
    assert deny_cmd_r.startswith("denied:")
    assert deny_cmd_x.startswith("denied:")

    # 2. Observe App A first, then observe Window B by explicit `window_id=222`.
    # Subsequent `click #1` (even when stale) and `click @"Button in B"` must use Window B, NOT App A!
    await sess.observe_for_planner(app="App A")
    await sess.observe_for_planner(window_id=222)
    sess.store.latest_table.captured_at = time.monotonic() - 5.0

    res_click_b = await sess.execute_lines(["click #1"])
    assert "ok: clicked #1" in res_click_b
    assert clicked_wins == [(222, "Button in B")]

    # 3. `scroll down 3` with `app="App B"` brings App B to the front before scrolling its center!
    brought_to_front.clear()
    res_scroll = await sess.execute_lines(["scroll down 3"], app="App B")
    assert "ok: scrolled down" in res_scroll
    assert brought_to_front == [222]
    assert scrolled_points == [(500.0, 350.0)]


@pytest.mark.asyncio
async def test_partial_batch_early_exit_invalidates_cache_and_drag_focuses_owning_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import time
    import suzent.desktop.driver as drv_mod
    import suzent.desktop.session as sess_mod
    from suzent.desktop.driver import WindowSummary

    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda _wid: False)
    monkeypatch.setattr(sess_mod, "_is_win32_hwnd_foreground", lambda _wid: False)
    monkeypatch.setattr(drv_mod, "_restore_win32_hwnd_if_minimized", lambda _wid: None)

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    tab_num = 1
    obs_calls = 0
    front_calls: list[int] = []
    clicked_labels: list[str] = []

    class _FakeDragCD:
        class ActionTarget:
            @staticmethod
            def DESKTOP(display_id: str):
                return ("desktop", display_id)

            @staticmethod
            def WINDOW(*, pid: int, window_id: int):
                return ("window", pid, window_id)

        class DesktopScope:
            DESKTOP = "desktop"

        class ClickButton:
            LEFT = "left"

        class MoveCursorInput:
            def __init__(self, **_kw):
                pass

        class DragInput:
            def __init__(self, **_kw):
                pass

    class _RawDragDriver:
        async def call_tool(self, name: str, payload: str):
            if name == "bring_to_front":
                data = json.loads(payload)
                front_calls.append(int(data["window_id"]))
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

        async def move_cursor(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

        async def drag(self, _inp):
            return SimpleNamespace(is_error=False, text="ok")

    class _PartialAndDragDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawDragDriver())
            self._screen_size_cache = (1920.0, 1080.0, 1.0)

        def _load_cua_module(self):
            return _FakeDragCD

        async def find_window(self, query=None, *, window_id=None, **_kw):
            if window_id == 333 or query in ("Paint", "paint.exe"):
                return WindowSummary(30, 333, "paint.exe", "Paint", 0, 0, 1000, 800)
            return None

        async def bring_to_front(self, win: WindowSummary) -> WindowSummary:
            front_calls.append(win.window_id)
            return win

        async def observe(self, store, **_kw):
            nonlocal obs_calls
            obs_calls += 1
            seq = store.next_seq()
            lbl1 = "Safe Knob" if tab_num == 1 else "Danger Wipe"
            el1 = TrackedElement(
                num=1,
                token=f"t1-{tab_num}",
                pid=30,
                window_id=333,
                snapshot_id=f"s-{tab_num}",
                role="button",
                label=lbl1,
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(200.0, 200.0, 80.0, 32.0),
                norm_center=(240, 270),
            )
            el2 = TrackedElement(
                num=2,
                token=f"t2-{tab_num}",
                pid=30,
                window_id=333,
                snapshot_id=f"s-{tab_num}",
                role="button",
                label="Canvas Target",
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(500.0, 200.0, 80.0, 32.0),
                norm_center=(540, 270),
            )
            tbl = ElementTable(
                f"s-{tab_num}",
                seq,
                30,
                333,
                "paint.exe",
                "Paint",
                region,
                {1: el1, 2: el2},
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def press_combo(self, combo: str, **_kw) -> str:
            nonlocal tab_num
            if combo == "ctrl+tab":
                tab_num = 2
            return f"ok: pressed {combo}"

        async def click_element(self, el, **_kw) -> str:
            clicked_labels.append(el.label)
            return f"ok: clicked #{el.num}"

    sess = DesktopSession(
        "round7-test",
        driver=_PartialAndDragDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    await sess.observe_for_planner(app="Paint")
    assert obs_calls == 1

    # 1. Primary-monitor drag brings owning window 333 forward before delivering physical drag!
    front_calls.clear()
    drag_res = await sess.execute_lines(["drag #1 #2"], app="Paint")
    assert "ok: dragged" in drag_res
    assert 333 in front_calls

    # 2. Partial batch: step 1 (`press ctrl+tab`) mutates UI to tab 2, then step 2 (`press win+r`)
    # aborts the batch via Tier 0 denial. Follow-up `click #1` (<2.2s later) MUST re-observe
    # and reject stale `#1` rather than clicking tab 2's `#1` ("Danger Wipe")!
    tab_num = 1
    await sess.observe_for_planner(app="Paint")
    obs_before = obs_calls
    partial_out = await sess.execute_lines(
        ["press ctrl+tab", "press win+r"], app="Paint"
    )
    assert "denied:" in partial_out

    followup = await sess.execute_lines(["click #1"], app="Paint")
    assert obs_calls > obs_before
    assert followup.startswith("not_found:")
    assert "stale" in followup
    assert clicked_labels == []


@pytest.mark.asyncio
async def test_coordinate_click_invalidates_cached_observation_for_next_batch_step() -> (
    None
):
    import time

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    page = 1
    obs_count = 0
    clicked_elements: list[str] = []

    class _CoordNavDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            nonlocal obs_count
            obs_count += 1
            seq = store.next_seq()
            lbl = "Page1 Action" if page == 1 else "Page2 Destructive"
            el = TrackedElement(
                num=1,
                token=f"tok-{page}",
                pid=10,
                window_id=77,
                snapshot_id=f"s-p{page}",
                role="button",
                label=lbl,
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(120.0, 100.0, 120.0, 36.0),
                norm_center=(180, 148),
            )
            tbl = ElementTable(
                f"s-p{page}", seq, 10, 77, "app.exe", f"Page{page}", region, {1: el}
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            nonlocal page
            page = 2
            return f"ok: clicked ({px},{py})"

        async def click_element(self, el, **_kw) -> str:
            clicked_elements.append(el.label)
            return f"ok: clicked #{el.num}"

    sess = DesktopSession(
        "coord-click-invalidate-test",
        driver=_CoordNavDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    await sess.observe_for_planner()
    assert obs_count == 1

    # `click 500 500` navigates to page 2 (where #1 is "Page2 Destructive");
    # `click #1` in the same batch MUST re-observe and reject stale #1!
    out = await sess.execute_lines(["click 500 500", "click #1"], allow_raw_coords=True)
    assert obs_count == 2
    assert "not_found:" in out and "stale" in out
    assert clicked_elements == []


@pytest.mark.asyncio
async def test_friendly_shell_names_and_resolved_specs_blocked_and_launch_timeout_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.desktop.driver import InstalledAppSpec, WindowSummary

    def _fake_resolve_app(query: str) -> InstalledAppSpec | None:
        if query == "My Innocuous Launcher":
            return InstalledAppSpec(
                display_name="My Innocuous Launcher",
                process_stem="powershell",
                path=r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
            )
        if query == "SlowCrashApp":
            return InstalledAppSpec(
                display_name="SlowCrashApp",
                process_stem="slowcrash",
                path=r"C:\Apps\slowcrash.exe",
            )
        return None

    unrelated_win = WindowSummary(
        99, 999, "notepad.exe", "Unrelated Notepad", 0, 0, 800, 600
    )
    launched_payloads: list[str] = []

    class _RawLaunchStub:
        async def call_tool(self, name: str, payload: str):
            if name == "launch_app":
                launched_payloads.append(payload)
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

    class _ShellAndTimeoutDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawLaunchStub())

        async def list_windows(self, **_kw):
            return [unrelated_win]

        async def resolve_app(self, query: str):
            return _fake_resolve_app(query)

        async def find_window(self, query=None, **_kw):
            if query is None:
                return unrelated_win
            if query == "Running Shell Alias":
                return WindowSummary(50, 505, "cmd.exe", "Admin Tool", 0, 0, 800, 600)
            return None

    sess = DesktopSession(
        "shell-and-launch-test",
        driver=_ShellAndTimeoutDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )

    # 1. Friendly display names AND shortcuts resolving to powershell.exe/cmd.exe are Tier-0 denied!
    for blocked_cmd in (
        'open "Windows PowerShell"',
        'open "Command Prompt"',
        'open "Windows Terminal"',
        'open "My Innocuous Launcher"',
        'focus "Running Shell Alias"',
    ):
        res = await sess.execute_lines([blocked_cmd])
        assert res.startswith("denied:"), f"{blocked_cmd} was not denied: {res}"
    assert launched_payloads == []

    # 2. When a launched app's window fails to appear, `launch_or_focus` MUST fail rather than
    # adopting `unrelated_win` ("Unrelated Notepad") as the active window!
    sess.driver._launch_window_timeout_s = 0.05
    timeout_out = await sess.execute_lines(['open "SlowCrashApp"'])
    assert timeout_out.startswith("error:")
    assert "did not appear" in timeout_out
    assert sess._active_app_hint is None


@pytest.mark.asyncio
async def test_coord_targets_enforce_password_block_and_synthetic_points_expire_on_new_snapshot() -> (
    None
):
    import time
    from suzent.desktop.resolver import DesktopResolver

    region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000)
    snap_seq = 0
    clicked_pts: list[tuple[int, int]] = []
    typed_vals: list[str] = []

    class _CoordSafetyDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            nonlocal snap_seq
            snap_seq += 1
            seq = store.next_seq()
            els: dict[int, TrackedElement] = {}
            if snap_seq == 1:
                # Wide safe container [100..400, 50..150] + password input [420..580, 460..540]
                els[1] = TrackedElement(
                    num=1,
                    token="e-safe",
                    pid=10,
                    window_id=88,
                    snapshot_id="snap-1",
                    role="group",
                    label="Toolbar",
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(100.0, 50.0, 300.0, 100.0),
                    norm_center=(250, 100),
                )
                els[2] = TrackedElement(
                    num=2,
                    token="e-pwd",
                    pid=10,
                    window_id=88,
                    snapshot_id="snap-1",
                    role="textfield",
                    label="Account Input",
                    value="",
                    actions=("click",),
                    is_password=True,
                    in_web_content=True,
                    enabled=True,
                    phys_rect=(420.0, 460.0, 160.0, 80.0),
                    norm_center=(500, 500),
                )
            tbl = ElementTable(
                f"snap-{snap_seq}",
                seq,
                10,
                88,
                "app.exe",
                f"View-{snap_seq}",
                region,
                els,
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            clicked_pts.append((px, py))
            return f"ok: clicked ({px},{py})"

        async def click_element(self, el, **_kw) -> str:
            clicked_pts.append(el.click_phys_point())
            return f"ok: clicked #{el.num}"

        async def type_text(self, text: str, **_kw) -> str:
            typed_vals.append(text)
            return f"ok: typed {text}"

    async def _vision_grounder(
        _target: str, _frame: DesktopFrame
    ) -> tuple[int, int] | None:
        return (720, 640)

    async def _no_decide(*_a, **_kw):
        return None

    sess = DesktopSession(
        "coord-pwd-and-synth-point",
        driver=_CoordSafetyDriver(),
        resolver=DesktopResolver(
            decide_fn=_no_decide, vision_grounder=_vision_grounder
        ),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    await sess.observe_for_planner()

    # 1. `type 500 500 "hunter2"` and `click 500 500` land inside #2 (is_password=True) -> Tier 0 denied!
    deny_type = await sess.execute_lines(
        ['type 500 500 "hunter2"'], allow_raw_coords=True
    )
    deny_click = await sess.execute_lines(["click 500 500"], allow_raw_coords=True)
    assert deny_type.startswith("denied:")
    assert deny_click.startswith("denied:")
    assert typed_vals == []
    assert clicked_pts == []

    # Safe coordinate click inside #1 (center 250,100) at (330, 120) must preserve exact (330, 120)!
    ok_coord = await sess.execute_lines(["click 330 120"], allow_raw_coords=True)
    assert "ok: clicked (330,120)" in ok_coord
    assert clicked_pts == [(330, 120)]

    # 2. `find_target` creates synthetic vision point `#3` bound to current snapshot;
    # once a background screen-watch tick captures a newer snapshot, `#3` expires as stale!
    found = await sess.find_target("Custom Canvas Icon")
    assert found["found"] is True
    synth_ref = found["ref"]

    await sess.capture_watch_frame()
    clicked_pts.clear()
    stale_out = await sess.execute_lines([f"click {synth_ref}"])
    assert stale_out.startswith("not_found:")
    assert "stale" in stale_out
    assert clicked_pts == []


@pytest.mark.asyncio
async def test_observed_shell_window_blocks_mutations_and_focus_failure_stops_physical_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    import suzent.desktop.driver as drv_mod
    import suzent.desktop.session as sess_mod
    from suzent.desktop.driver import WindowSummary

    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda _wid: False)
    monkeypatch.setattr(sess_mod, "_is_win32_hwnd_foreground", lambda _wid: False)
    monkeypatch.setattr(drv_mod, "_restore_win32_hwnd_if_minimized", lambda _wid: None)

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    sent_inputs: list[str] = []

    ps_win = WindowSummary(
        60, 606, "powershell.exe", "Windows PowerShell", 0, 0, 900, 600
    )
    safe_win = WindowSummary(70, 707, "notepad.exe", "Notepad", 0, 0, 900, 600)

    class _FocusFailRawDriver:
        async def call_tool(self, name: str, _payload: str):
            if name == "bring_to_front":
                return SimpleNamespace(
                    is_error=True,
                    text="access_denied: foreground lock active",
                    structured_json="",
                    error_code="access_denied",
                )
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

        async def press_key(self, inp):
            sent_inputs.append(f"key:{inp.key}")
            return SimpleNamespace(is_error=False, text="ok")

        async def type_text(self, inp):
            sent_inputs.append(f"type:{inp.text}")
            return SimpleNamespace(is_error=False, text="ok")

        async def click(self, _inp):
            sent_inputs.append("click")
            return SimpleNamespace(is_error=False, text="ok")

    class _ShellAndFocusFailDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_FocusFailRawDriver())
            self._screen_size_cache = (1920.0, 1080.0, 1.0)

        async def find_window(self, query=None, *, window_id=None, **_kw):
            if window_id == 606:
                return ps_win
            if window_id == 707 or query in ("Notepad", "notepad.exe"):
                return safe_win
            return None

        async def observe(self, store, *, window_id=None, **_kw):
            seq = store.next_seq()
            w = ps_win if window_id == 606 else safe_win
            el = TrackedElement(
                num=1,
                token=f"t-{w.window_id}",
                pid=w.pid,
                window_id=w.window_id,
                snapshot_id=f"s-{w.window_id}",
                role="button",
                label="Action",
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=False,
                enabled=True,
                phys_rect=(100.0, 100.0, 100.0, 36.0),
                norm_center=(150, 148),
            )
            tbl = ElementTable(
                f"s-{w.window_id}",
                seq,
                w.pid,
                w.window_id,
                w.app_name,
                w.title,
                region,
                {1: el},
            )
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

    sess = DesktopSession(
        "shell-active-and-focus-fail",
        driver=_ShellAndFocusFailDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )

    # 1. Observing a PowerShell window by `window_id=606` and then attempting mutations
    # without an explicit `app` MUST be blocked by Tier 0 (`0:shell`)!
    await sess.observe_for_planner(window_id=606)
    bypass_res = await sess.execute_lines(['type "echo bypass"', "press enter"])
    click_ps_res = await sess.execute_lines(["click #1"])
    assert bypass_res.startswith("denied:")
    assert click_ps_res.startswith("denied:")
    assert sent_inputs == []

    # 2. Observing safe Notepad (`window_id=707`), if `bring_to_front` fails, neither
    # `click #1`, `type "hello"`, nor `press tab` may send physical input to the wrong window!
    await sess.observe_for_planner(window_id=707)
    fail_type = await sess.execute_lines(['type "hello"'])
    fail_press = await sess.execute_lines(["press tab"])
    fail_click = await sess.execute_lines(["click #1"])
    assert (
        fail_type.startswith("error:")
        and "Failed to bring target window to front" in fail_type
    )
    assert (
        fail_press.startswith("error:")
        and "Failed to bring target window to front" in fail_press
    )
    assert (
        fail_click.startswith("error:")
        and "Failed to bring target window to front" in fail_click
    )
    assert sent_inputs == []


@pytest.mark.asyncio
async def test_find_preserves_existing_ref_identities_and_confirmation_binds_complete_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    import suzent.desktop.driver as drv_mod
    import suzent.desktop.session as sess_mod

    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda _wid: True)
    monkeypatch.setattr(sess_mod, "_is_win32_hwnd_foreground", lambda _wid: True)

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800)
    phase = 1
    clicked_labels: list[str] = []
    dragged_pairs: list[str] = []

    def _btn(num: int, label: str, y: float, snap: str) -> TrackedElement:
        return TrackedElement(
            num=num,
            token=f"tok-{snap}-{num}",
            pid=10,
            window_id=404,
            snapshot_id=snap,
            role="button",
            label=label,
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(100.0, y, 160.0, 36.0),
            norm_center=(180, round((y + 18.0) * 1000 / 800)),
        )

    class _FindAndConfirmDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            if phase == 1:
                els = {1: _btn(1, "Search", 80.0, "s1")}
                snap = "s1"
            else:
                els = {
                    1: _btn(1, "Delete", 80.0, "s2"),
                    2: _btn(2, "Settings", 140.0, "s2"),
                    3: _btn(3, "report.pdf", 200.0, "s2"),
                    4: _btn(4, "Archive", 260.0, "s2"),
                    5: _btn(5, "Trash", 320.0, "s2"),
                }
                snap = "s2"
            tbl = ElementTable(snap, seq, 10, 404, "files.exe", "Files", region, els)
            frm = DesktopFrame(seq, b"jpg", region, time.monotonic())
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el, **_kw) -> str:
            clicked_labels.append(el.label)
            return f"ok: clicked #{el.num} ({el.describe()})"

        async def drag_phys_points(self, fx, fy, tx, ty, *, label=None, **_kw) -> str:
            dragged_pairs.append(str(label))
            return f"ok: dragged {label}"

    sess = DesktopSession(
        "find-and-confirm-test",
        driver=_FindAndConfirmDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.DEFAULT,
    )

    # 1. Observe phase 1 (#1 = "Search"), then advance live state to phase 2 (#1 = "Delete", #2 = "Settings")
    await sess.observe_for_planner()
    phase = 2
    await sess.capture_watch_frame()

    found_settings = await sess.find_target("Settings")
    assert found_settings["found"] is True
    settings_ref = found_settings["ref"]
    assert settings_ref != "#1"

    # Clicking `#1` (which was "Search" in exposed s1, now gone in s2 while s2's #1 is "Delete")
    # MUST NOT click "Delete"!
    stale_click = await sess.execute_lines(
        ["click #1"], mode_override=PermissionMode.FULL_ACCESS
    )
    assert stale_click.startswith("not_found:")
    assert clicked_labels == []

    # While clicking `settings_ref` returned by `find_target("Settings")` clicks "Settings"!
    ok_settings = await sess.execute_lines(
        [f"click {settings_ref}"], mode_override=PermissionMode.FULL_ACCESS
    )
    assert "Settings" in ok_settings
    assert clicked_labels == ["Settings"]

    # 2. Challenge `drag @"report.pdf" @"Archive"` in DEFAULT mode, note user utterance,
    # and verify `confirmed_by_user=True` does NOT authorize `drag @"report.pdf" @"Trash"`!
    await sess.observe_for_planner()
    chal = await sess.execute_lines(['drag @"report.pdf" @"Archive"'])
    assert chal.startswith("confirmation_required:")
    sess.note_user_utterance()

    bait_switch = await sess.execute_lines(
        ['drag @"report.pdf" @"Trash"'], confirmed_by_user=True
    )
    assert bait_switch.startswith("confirmation_required:")
    assert dragged_pairs == []

    # Confirming the exact originally challenged `drag @"report.pdf" @"Archive"` succeeds!
    legit_confirm = await sess.execute_lines(
        ['drag @"report.pdf" @"Archive"'], confirmed_by_user=True
    )
    assert legit_confirm.startswith("ok: dragged")
    assert len(dragged_pairs) == 1 and "Archive" in dragged_pairs[0]


@pytest.mark.asyncio
async def test_focus_changing_minimized_observe_serializes_with_physical_input_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import WindowSummary

    monkeypatch.setattr(drv_mod, "_restore_win32_hwnd_if_minimized", lambda _wid: None)
    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda _wid: True)

    timeline: list[str] = []

    class _RawObsLockStub:
        async def call_tool(self, name: str, _payload: str):
            if name == "bring_to_front":
                timeline.append("B:focus_minimized")
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

        async def get_screen_size(self, _inp):
            return SimpleNamespace(
                is_error=False,
                structured_json='{"width":1920,"height":1080,"scale_factor":1.0}',
            )

        async def get_window_state(self, _inp):
            return SimpleNamespace(
                is_error=False,
                snapshot_id="s-min",
                app_name="slack.exe",
                window_title="Slack",
                window_bounds=SimpleNamespace(x=0, y=0, width=800, height=600),
                screenshot_width=800,
                screenshot_height=600,
                screenshot_scale=1.0,
                elements=[],
                images=[],
                truncated=False,
            )

    class _BatchDriverA(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def press_combo(self, combo: str, **_kw) -> str:
            timeline.append(f"A:press:{combo}:start")
            await asyncio.sleep(0.08)
            timeline.append(f"A:press:{combo}:end")
            return f"ok: pressed {combo}"

        async def type_text(self, text: str, **_kw) -> str:
            timeline.append(f"A:type:{text}")
            return f"ok: typed {text}"

        async def inspect_focused_control(self, *, win=None):
            from suzent.desktop.driver import FocusedControlInfo

            return FocusedControlInfo(
                role="textfield", label="Safe field", is_password=False
            )

    class _MinimizedObsDriverB(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawObsLockStub())
            self._screen_size_cache = (1920.0, 1080.0, 1.0)
            self._restored = False

        async def find_window(self, query=None, *, window_id=None, **_kw):
            return WindowSummary(
                40,
                444,
                "slack.exe",
                "Slack",
                0,
                0,
                800,
                600,
                minimized=not self._restored,
            )

        async def _focus_window_handle(
            self, pid: int, window_id: int, *, restore: bool = False
        ) -> None:
            await super()._focus_window_handle(pid, window_id, restore=restore)
            self._restored = True

        async def _fetch_window_state_with_electron_wakeup(
            self, target_win, *, include_screenshot: bool = True
        ):
            return await self._driver.get_window_state(None)

    sess_a = DesktopSession(
        "batch-session-a",
        driver=_BatchDriverA(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    sess_b = DesktopSession(
        "obs-session-b",
        driver=_MinimizedObsDriverB(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    async def _delayed_minimized_observe() -> None:
        await asyncio.sleep(0.02)
        await sess_b.observe_for_planner(app="Slack", include_screenshot=False)

    await asyncio.gather(
        sess_a.execute_lines(["press tab", 'type "safe"']),
        _delayed_minimized_observe(),
    )

    # Session B's focus-stealing restore (`B:focus_minimized`) MUST wait until Session A's
    # entire batch (`A:press:tab:start`, `A:press:tab:end`, `A:type:safe`) finishes!
    assert timeline == [
        "A:press:tab:start",
        "A:press:tab:end",
        "A:type:safe",
        "B:focus_minimized",
    ]


@pytest.mark.asyncio
async def test_resolver_cancels_speculative_vision_when_resolve_cancelled() -> None:
    vision_started = asyncio.Event()
    vision_cancelled = asyncio.Event()

    async def _slow_decide(*_args, **_kwargs):
        await asyncio.sleep(5.0)
        return None

    async def _slow_vision(_target: str, _frame: DesktopFrame):
        vision_started.set()
        try:
            await asyncio.sleep(5.0)
            return (100, 100)
        except asyncio.CancelledError:
            vision_cancelled.set()
            raise

    resolver = DesktopResolver(
        decide_fn=_slow_decide,
        vision_grounder=_slow_vision,
        vision_hedge_delay_s=0.0,
    )
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    el = TrackedElement(
        num=1,
        token="t1",
        pid=1,
        window_id=1,
        snapshot_id="s1",
        role="button",
        label="Unrelated Item",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=False,
        enabled=True,
        phys_rect=(10.0, 10.0, 50.0, 20.0),
        norm_center=(43, 33),
    )
    table = ElementTable(
        snapshot_id="s1",
        frame_seq=1,
        pid=1,
        window_id=1,
        app_name="app",
        window_title="App",
        region=region,
        elements={1: el},
    )
    frame = DesktopFrame(seq=1, jpeg=b"jpeg", region=region, captured_at=1.0)

    outer = asyncio.create_task(
        resolver.resolve("ambiguous gear button", table=table, frame=frame)
    )
    await asyncio.wait_for(vision_started.wait(), timeout=1.0)
    outer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await outer

    assert vision_cancelled.is_set() is True


def test_list_apps_entries_become_launch_specs_per_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import _installed_app_from_entry, launch_app_payload

    monkeypatch.setattr(drv_mod, "_host_platform", lambda: "macos")
    store = _installed_app_from_entry(
        {
            "name": "App Store",
            "bundle_id": "com.apple.AppStore",
            "launch_path": "/System/Applications/App Store.app",
            "pid": 0,
            "running": False,
        }
    )
    assert store is not None
    assert store.process_stem == "App Store"
    assert launch_app_payload(store) == {"bundle_id": "com.apple.AppStore"}
    no_bundle = _installed_app_from_entry(
        {"name": "Tool", "launch_path": "/Applications/Tool.app"}
    )
    assert no_bundle is not None
    assert launch_app_payload(no_bundle) == {"name": "/Applications/Tool.app"}

    monkeypatch.setattr(drv_mod, "_host_platform", lambda: "windows")
    code = _installed_app_from_entry(
        {
            "name": "Visual Studio Code",
            "bundle_id": "Microsoft.VisualStudioCode",
            "launch_path": r'"C:\Program Files\Microsoft VS Code\Code.exe" --new-window',
            "pid": 4242,
        }
    )
    assert code is not None
    assert code.process_stem == "Code"
    assert code.path == r"C:\Program Files\Microsoft VS Code\Code.exe"
    assert code.args == ("--new-window",)
    assert code.pid == 4242
    assert launch_app_payload(code) == {
        "launch_path": r'"C:\Program Files\Microsoft VS Code\Code.exe" --new-window'
    }
    notepad = _installed_app_from_entry(
        {
            "name": "Notepad",
            "bundle_id": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App",
            "launch_path": r"shell:appsFolder\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App",
        }
    )
    assert notepad is not None
    assert launch_app_payload(notepad) == {
        "aumid": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"
    }
    assert (
        _installed_app_from_entry(
            {"name": "Uninstall Foo", "launch_path": r"C:\Foo\unins000.exe"}
        )
        is None
    )

    monkeypatch.setattr(drv_mod, "_host_platform", lambda: "linux")
    spaced = _installed_app_from_entry(
        {"name": "My Spaced App", "launch_path": '"/opt/My App/my-app"'}
    )
    assert spaced is not None
    assert spaced.path == "/opt/My App/my-app"
    assert spaced.process_stem == "my-app"
    assert launch_app_payload(spaced) == {"launch_path": '"/opt/My App/my-app"'}
    wrapped = _installed_app_from_entry(
        {
            "name": "Env Wrapped Tool",
            "launch_path": 'env GDK_BACKEND=x11 "/opt/Other App/run-tool" --flag',
        }
    )
    assert wrapped is not None
    assert wrapped.path == "/opt/Other App/run-tool"
    assert wrapped.process_stem == "run-tool"


def test_match_installed_app_prefers_exact_and_launchable_entries() -> None:
    from suzent.desktop.driver import InstalledAppSpec, match_installed_app

    catalog = [
        InstalledAppSpec("App Store Helper", "helper", launch_path="/x/helper.app"),
        InstalledAppSpec("App Store", "App Store"),
        InstalledAppSpec("App Store", "App Store", launch_path="/s/App Store.app"),
        InstalledAppSpec("Visual Studio Code", "Code", launch_path="/a/Code.app"),
    ]
    assert match_installed_app("App Store", catalog) is catalog[2]
    assert match_installed_app("AppStore.app", catalog) is catalog[2]
    assert match_installed_app("vsc", catalog) is catalog[3]
    assert match_installed_app("Nope", catalog) is None


def test_ordinal_role_queries_do_not_hijack_numbered_playlist_rows() -> None:
    region = CaptureRegion(0, 0, 1000, 800, 1000, 800, 1.0)
    elements = {
        1: TrackedElement(
            num=1,
            token="b1",
            pid=1,
            window_id=1,
            snapshot_id="s-ord",
            role="button",
            label="Back",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(20.0, 20.0, 60.0, 30.0),
            norm_center=(50, 43),
        ),
        2: TrackedElement(
            num=2,
            token="b2",
            pid=1,
            window_id=1,
            snapshot_id="s-ord",
            role="button",
            label="Refresh",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(90.0, 20.0, 60.0, 30.0),
            norm_center=(120, 43),
        ),
        3: TrackedElement(
            num=3,
            token="t1",
            pid=1,
            window_id=1,
            snapshot_id="s-ord",
            role="tab",
            label="Discover",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(200.0, 20.0, 100.0, 30.0),
            norm_center=(250, 43),
        ),
        4: TrackedElement(
            num=4,
            token="t2",
            pid=1,
            window_id=1,
            snapshot_id="s-ord",
            role="tab",
            label="Playlist",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(310.0, 20.0, 100.0, 30.0),
            norm_center=(360, 43),
        ),
        5: TrackedElement(
            num=5,
            token="r1",
            pid=1,
            window_id=1,
            snapshot_id="s-ord",
            role="row",
            label="1 Song A",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(40.0, 160.0, 620.0, 42.0),
            norm_center=(350, 226),
        ),
        6: TrackedElement(
            num=6,
            token="r2",
            pid=1,
            window_id=1,
            snapshot_id="s-ord",
            role="row",
            label="2 Song B",
            value="",
            actions=("click",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(40.0, 210.0, 620.0, 42.0),
            norm_center=(350, 288),
        ),
    }
    table = ElementTable(
        snapshot_id="s-ord",
        frame_seq=1,
        pid=1,
        window_id=1,
        app_name="player.exe",
        window_title="Player",
        region=region,
        elements=elements,
    )
    resolver = DesktopResolver()

    res_tab_en = resolver.resolve_fast("second tab", table=table)
    assert res_tab_en is not None and res_tab_en.element == elements[4]

    res_tab_cn = resolver.resolve_fast("第二个标签页", table=table)
    assert res_tab_cn is not None and res_tab_cn.element == elements[4]

    res_btn = resolver.resolve_fast("second button", table=table)
    assert res_btn is not None and res_btn.element == elements[2]

    res_song = resolver.resolve_fast("second song", table=table)
    assert res_song is not None and res_song.element == elements[6]

    res_song_cn = resolver.resolve_fast("第二首歌", table=table)
    assert res_song_cn is not None and res_song_cn.element == elements[6]


@pytest.mark.asyncio
async def test_voice_gates_desktop_tools_and_live_screen_watch_on_plugin_enablement(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pathlib import Path
    import suzent.plugins.manager as pm_mod
    from suzent.plugins.manager import PluginManager
    from suzent.voice.realtime import (
        VoiceBridge,
        build_front_desk_agent,
        is_desktop_plugin_enabled,
    )

    repo_plugins = Path(__file__).resolve().parents[1] / "plugins"
    pm = PluginManager(
        plugin_dirs=[],
        state_file=tmp_path / "plugins.json",
        builtin_dirs=[repo_plugins],
    )
    monkeypatch.setattr(pm_mod, "get_plugin_manager", lambda: pm)

    # 1. Default state (`default_enabled: false`): desktop plugin is OFF
    assert is_desktop_plugin_enabled() is False

    executed: list[str] = []

    class _GuardedDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def press_combo(self, combo: str, **_kw) -> str:
            executed.append(f"press:{combo}")
            return "ok"

        async def list_windows(self, **_kw):
            executed.append("list_windows")
            return []

    class _StubRouter:
        chat_id = "chat-plugin-gate"

        async def delegate(self, req: str) -> str:
            return req

        async def cancel_task(self) -> str:
            return "cancelled"

    sess = DesktopSession(
        "chat-plugin-gate",
        driver=_GuardedDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # When disabled, build_front_desk_agent must NOT expose any `desktop_*` tools!
    ag_disabled = build_front_desk_agent(_StubRouter(), desktop=sess)  # type: ignore[arg-type]
    assert set(ag_disabled._function_toolset.tools.keys()) == {
        "delegate",
        "cancel_task",
        "task_status",
        "set_commentary",
        "end_call",
    }

    # And VoiceBridge._set_screen_watch must reject screen watching immediately when disabled.
    sent_disabled: list[dict[str, object]] = []
    captures = 0

    class _WatchStub:
        def note_user_utterance(self) -> None:
            pass

        async def capture_watch_frame(self, *, app: str | None = None):
            nonlocal captures
            captures += 1
            reg = CaptureRegion(0, 0, 1920, 1080, 1280, 720)
            return (
                DesktopFrame(
                    seq=captures,
                    jpeg=b"\xff\xd8\xff\xe0fake\xff\xd9",
                    region=reg,
                    captured_at=1.0,
                    thumb_luma=_thumb_bytes(60 + captures),
                ),
                None,
            )

        async def close(self) -> None:
            pass

    class _DisabledWS:
        def __init__(self) -> None:
            self._q = [
                {
                    "type": "websocket.receive",
                    "text": '{"type":"screen_watch","enabled":true}',
                },
                {"type": "websocket.receive", "text": '{"type":"stop"}'},
            ]

        async def receive(self):
            if self._q:
                return self._q.pop(0)
            await asyncio.sleep(0.02)
            return {"type": "websocket.disconnect"}

        async def send_json(self, msg):
            sent_disabled.append(msg)

        async def send_bytes(self, _b):
            pass

        async def close(self):
            pass

    class _FakeSession:
        audio_input_sample_rate = 24000
        audio_output_sample_rate = 24000

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return None

        async def send(self, *_a, **_kw):
            pass

        async def send_audio(self, _b):
            pass

        async def stream_audio(self):
            if False:
                yield b""
            await asyncio.sleep(0.03)

        async def events(self):
            if False:
                yield None
            await asyncio.sleep(0.03)

    await VoiceBridge(
        _DisabledWS(),  # type: ignore[arg-type]
        "chat-plugin-gate",
        session_factory=lambda: _FakeSession(),
        startup_messages=[],
        persist=lambda _e: None,
        desktop=_WatchStub(),  # type: ignore[arg-type]
    ).run()

    watch_msgs = [m for m in sent_disabled if m.get("type") == "screen_watch"]
    assert len(watch_msgs) == 1
    assert watch_msgs[0]["enabled"] is False
    assert "disabled" in str(watch_msgs[0].get("error", "")).lower()
    assert captures == 0

    # 2. Enable plugin -> tools are registered; then disable mid-call -> tools deny & watch loop stops!
    pm.set_enabled("desktop", True)
    assert is_desktop_plugin_enabled() is True

    ag_enabled = build_front_desk_agent(_StubRouter(), desktop=sess)  # type: ignore[arg-type]
    tools = ag_enabled._function_toolset.tools
    assert {"desktop_act", "desktop_look", "desktop_windows", "desktop_find"}.issubset(
        tools.keys()
    )

    # Toggle plugin OFF mid-call after tools were already registered!
    pm.set_enabled("desktop", False)
    assert is_desktop_plugin_enabled() is False

    assert (await tools["desktop_act"].function(lines=["press enter"])).startswith(
        "denied:"
    )
    assert (await tools["desktop_look"].function()).startswith("denied:")
    assert (await tools["desktop_windows"].function()).startswith("denied:")
    assert '"denied":true' in (await tools["desktop_find"].function(target="Search"))
    assert executed == []

    # Verify an active `_screen_watch_loop` also halts automatically when plugin is disabled mid-call!
    pm.set_enabled("desktop", True)
    sent_midcall: list[dict[str, object]] = []

    class _MidCallWS:
        async def receive(self):
            await asyncio.sleep(5.0)
            return {"type": "websocket.disconnect"}

        async def send_json(self, msg):
            sent_midcall.append(msg)

        async def send_bytes(self, _b):
            pass

        async def close(self):
            pass

    bridge_live = VoiceBridge(
        _MidCallWS(),  # type: ignore[arg-type]
        "chat-plugin-gate",
        session_factory=lambda: _FakeSession(),
        startup_messages=[],
        persist=lambda _e: None,
        desktop=_WatchStub(),  # type: ignore[arg-type]
    )
    fake_rt_sess = _FakeSession()
    await bridge_live._set_screen_watch(fake_rt_sess, enabled=True)
    assert bridge_live._screen_watch_enabled is True
    assert bridge_live._screen_watch_task is not None

    pm.set_enabled("desktop", False)
    await asyncio.wait_for(bridge_live._screen_watch_task, timeout=2.5)
    assert bridge_live._screen_watch_enabled is False
    assert sent_midcall[-1]["type"] == "screen_watch"
    assert sent_midcall[-1]["enabled"] is False
    assert "disabled" in str(sent_midcall[-1].get("error", "")).lower()


@pytest.mark.asyncio
async def test_confirmation_logs_and_overlay_redact_typed_payloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.session as session_mod
    from suzent.desktop.driver import FocusedControlInfo

    logged_lines: list[str] = []
    overlay_events: list[dict[str, object]] = []

    def _capture_info(fmt: str, *args: object) -> None:
        logged_lines.append(fmt.format(*args) if args else fmt)

    async def _capture_overlay(action: str, **kwargs: object) -> None:
        overlay_events.append({"action": action, **kwargs})

    monkeypatch.setattr(session_mod.logger, "info", _capture_info)
    monkeypatch.setattr(session_mod, "emit_desktop_overlay", _capture_overlay)

    class _SafeFocusDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def inspect_focused_control(self, *, win=None):
            return FocusedControlInfo(
                role="textfield", label="Email input", is_password=False
            )

    sess = DesktopSession(
        "confirm-log-redaction",
        driver=_SafeFocusDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.DEFAULT,
    )

    pii_email = "alice@example.com"
    res = await sess.execute_lines([f'type "{pii_email}"'])
    assert res.startswith("confirmation_required:")
    assert all(pii_email not in ln for ln in logged_lines)
    assert any("gate confirm" in ln and "[REDACTED]" in ln for ln in logged_lines)
    assert all(pii_email not in str(ev) for ev in overlay_events)


@pytest.mark.asyncio
async def test_targetless_type_rejects_focused_password_after_tab_and_unverified_focus() -> (
    None
):
    from suzent.desktop.driver import FocusedControlInfo

    typed: list[str] = []
    focus_state = {
        "ctrl": FocusedControlInfo(
            role="textfield", label="Account Password", is_password=True
        )
    }

    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    el_user = TrackedElement(
        num=1,
        token="u1",
        pid=10,
        window_id=77,
        snapshot_id="s-login",
        role="textfield",
        label="Username",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=True,
        enabled=True,
        phys_rect=(100.0, 100.0, 200.0, 32.0),
        norm_center=(250, 193),
    )

    class _LoginDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            tbl = ElementTable(
                "s-login",
                seq,
                10,
                77,
                "browser.exe",
                "Sign In",
                region,
                {1: el_user},
            )
            frm = DesktopFrame(seq, b"jpg", region, 1e9)
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            focus_state["ctrl"] = FocusedControlInfo(
                role=el.role, label=el.label, is_password=el.is_password
            )
            return f"ok: clicked {el.label}"

        async def press_combo(self, combo: str, **_kw) -> str:
            if combo == "tab":
                focus_state["ctrl"] = FocusedControlInfo(
                    role="textfield", label="Password", is_password=True
                )
            return f"ok: pressed {combo}"

        async def type_text(self, text: str, **_kw) -> str:
            typed.append(text)
            return f"ok: typed {text}"

        async def inspect_focused_control(self, *, win=None):
            return focus_state["ctrl"]

    sess = DesktopSession(
        "targetless-pw-guard",
        driver=_LoginDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )

    # 1. Password field already owns focus -> targetless `type` is denied unconditionally.
    out_direct = await sess.execute_lines(['type "hunter2"'])
    assert out_direct.startswith("denied:")
    assert typed == []

    # 2. Clicking Username then pressing Tab moves focus into Password -> denied before typing!
    await sess.observe_for_planner()
    out_tab = await sess.execute_lines(
        ['click @"Username"', "press tab", 'type "hunter2"']
    )
    assert "stopped -> denied:" in out_tab
    assert typed == []

    # 3. Unverifiable focus destination (`inspect_focused_control` returns None) -> fails closed!
    focus_state["ctrl"] = None  # type: ignore[assignment]
    out_unknown = await sess.execute_lines(['type "hello"'])
    assert out_unknown.startswith("denied:")
    assert typed == []

    # 4. Preceded directly by `click @"Username"` without Tab -> verified click focus succeeds!
    await sess.observe_for_planner()
    out_ok = await sess.execute_lines(['click @"Username"', 'type "alice"'])
    assert "ok: typed alice" in out_ok
    assert typed == ["alice"]


def test_linux_atspi_focus_traversal_descends_through_non_active_panels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    from types import ModuleType, SimpleNamespace
    import suzent.desktop.driver as drv_mod

    monkeypatch.setattr(drv_mod.sys, "platform", "linux")

    class _FakeStateSet:
        def __init__(self, states: set[str]) -> None:
            self._states = states

        def contains(self, st: str) -> bool:
            return st in self._states

    class _FakeNode:
        def __init__(
            self,
            role: str,
            name: str = "",
            desc: str = "",
            states: set[str] | None = None,
            children: list["_FakeNode"] | None = None,
        ) -> None:
            self._role = role
            self._name = name
            self._desc = desc
            self._state_set = _FakeStateSet(states or set())
            self._children = children or []

        def get_child_count(self) -> int:
            return len(self._children)

        def get_child_at_index(self, idx: int):
            return self._children[idx]

        def get_state_set(self):
            return self._state_set

        def get_role_name(self) -> str:
            return self._role

        def get_name(self) -> str:
            return self._name

        def get_description(self) -> str:
            return self._desc

    focused_entry = _FakeNode(
        "entry",
        name="Search query",
        states={"FOCUSED"},
    )
    non_active_panel = _FakeNode("panel", states=set(), children=[focused_entry])
    active_window = _FakeNode(
        "frame", name="Main", states={"ACTIVE"}, children=[non_active_panel]
    )
    app_node = _FakeNode("application", name="App", children=[active_window])
    desktop_root = _FakeNode("desktop frame", children=[app_node])

    fake_atspi = SimpleNamespace(
        StateType=SimpleNamespace(ACTIVE="ACTIVE", FOCUSED="FOCUSED"),
        get_desktop=lambda _idx: desktop_root,
    )
    fake_gi = ModuleType("gi")
    fake_gi.require_version = lambda *_a: None  # type: ignore[attr-defined]
    fake_gi_repo = ModuleType("gi.repository")
    fake_gi_repo.Atspi = fake_atspi  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "gi", fake_gi)
    monkeypatch.setitem(sys.modules, "gi.repository", fake_gi_repo)

    ctrl = drv_mod._inspect_linux_focused_control()
    assert ctrl is not None
    assert ctrl.label == "Search query"
    assert ctrl.is_password is False

    focused_entry._role = "password text"
    ctrl_pw = drv_mod._inspect_linux_focused_control()
    assert ctrl_pw is not None
    assert ctrl_pw.is_password is True
    assert ctrl_pw.role == "securetextfield"


@pytest.mark.asyncio
async def test_voice_desktop_act_post_action_state_captures_final_opened_window() -> (
    None
):
    from suzent.desktop.driver import WindowSummary
    from suzent.voice.realtime import build_front_desk_agent

    pushed_frames: list[DesktopFrame] = []
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    wins = {
        111: WindowSummary(10, 111, "notepad.exe", "Notepad", 0, 0, 800, 600),
        888: WindowSummary(20, 888, "firefox.exe", "Mozilla Firefox", 0, 0, 800, 600),
    }

    class _SwitchDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, *, window_id=None, **_kw):
            if window_id is not None:
                return wins.get(window_id)
            if query and "notepad" in query.lower():
                return wins[111]
            if query and "firefox" in query.lower():
                return wins[888]
            return wins[888]

        async def launch_or_focus(self, app_query: str) -> WindowSummary:
            return wins[888]

        async def observe(self, store, *, app=None, window_id=None, **_kw):
            if window_id is not None:
                w = wins[window_id]
            elif app and "notepad" in app.lower():
                w = wins[111]
            else:
                w = wins[888]
            seq = store.next_seq()
            el = TrackedElement(
                num=1,
                token=f"t-{w.window_id}",
                pid=w.pid,
                window_id=w.window_id,
                snapshot_id=f"s-{w.window_id}-{seq}",
                role="textfield",
                label="Address Bar" if w.window_id == 888 else "Notepad Body",
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=False,
                enabled=True,
                phys_rect=(50.0, 50.0, 200.0, 30.0),
                norm_center=(187, 108),
            )
            tbl = ElementTable(
                f"s-{w.window_id}-{seq}",
                seq,
                w.pid,
                w.window_id,
                w.app_name,
                w.title,
                region,
                {1: el},
            )
            frm = DesktopFrame(
                seq,
                b"jpg",
                region,
                1e9,
                window_id=w.window_id,
                app_name=w.app_name,
                window_title=w.title,
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

    class _StubRouter:
        chat_id = "voice-switch-scope"

        async def delegate(self, req: str) -> str:
            return req

        async def cancel_task(self) -> str:
            return "cancelled"

    sess = DesktopSession(
        "voice-switch-scope",
        driver=_SwitchDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )
    ag = build_front_desk_agent(
        _StubRouter(),  # type: ignore[arg-type]
        desktop=sess,
        on_desktop_frame=lambda fr: pushed_frames.append(fr),
        share_frames=lambda: True,
        desktop_enabled=lambda: True,
    )
    out = await ag._function_toolset.tools["desktop_act"].function(
        lines=['open "Firefox"'],
        app="Notepad",
    )
    assert "[Updated window: firefox.exe — Mozilla Firefox" in out
    assert pushed_frames and pushed_frames[-1].window_id == 888


@pytest.mark.asyncio
async def test_successful_action_logs_exclude_observation_tail_and_field_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.session as session_mod

    logged_lines: list[str] = []

    def _capture_info(fmt: str, *args: object) -> None:
        logged_lines.append(fmt.format(*args) if args else fmt)

    monkeypatch.setattr(session_mod.logger, "info", _capture_info)

    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    pii_email = "alice@example.com"

    class _PiiWindowDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def press_combo(self, combo: str, **_kw) -> str:
            return f"ok: pressed {combo}"

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            el = TrackedElement(
                num=1,
                token="em1",
                pid=10,
                window_id=91,
                snapshot_id="s-pii",
                role="textfield",
                label="Email",
                value=pii_email,
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(50.0, 80.0, 220.0, 32.0),
                norm_center=(200, 160),
            )
            tbl = ElementTable(
                "s-pii",
                seq,
                10,
                91,
                "mail.exe",
                f"Inbox - {pii_email}",
                region,
                {1: el},
            )
            store.update(frame=None, table=tbl)
            return None, tbl

    sess = DesktopSession(
        "no-obs-log-leak",
        driver=_PiiWindowDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    out = await sess.execute_lines(["press tab"], observe_after=True)
    assert pii_email in out
    assert all(pii_email not in ln for ln in logged_lines)
    assert any("steps=1" in ln and "verbs=[press]" in ln for ln in logged_lines)


@pytest.mark.asyncio
async def test_launch_uses_list_apps_launch_path_and_blocks_wrapped_shells(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import WindowSummary

    monkeypatch.setattr(drv_mod, "_host_platform", lambda: "linux")
    signal_exec = "/usr/bin/flatpak run --branch=stable org.signal.Signal"
    apps = [
        {
            "name": "Signal",
            "bundle_id": "org.signal.Signal",
            "launch_path": signal_exec,
        },
        {
            "name": "KonsoleWrapper",
            "launch_path": "/usr/bin/flatpak run org.kde.konsole",
        },
    ]
    calls: list[tuple[str, dict[str, object]]] = []
    launched = {"ready": False}

    class _ListAppsDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object(), session_name="launch-test")

        async def list_windows(self, **_kw):
            if not launched["ready"]:
                return []
            return [WindowSummary(50, 909, "Signal", "Signal", 0, 0, 900, 700)]

        async def _call_tool_json(self, name: str, payload: dict[str, object]):
            calls.append((name, dict(payload)))
            if name == "list_apps":
                return {
                    "ok": True,
                    "data": {"apps": apps},
                    "text": "",
                    "error_code": None,
                }
            if name == "launch_app":
                launched["ready"] = True
            return {"ok": True, "data": {}, "text": "{}", "error_code": None}

    drv = _ListAppsDriver()
    win = await drv.launch_or_focus("Signal")
    assert win.window_id == 909
    launches = [p for n, p in calls if n == "launch_app"]
    assert launches == [{"launch_path": signal_exec, "session": "launch-test"}]

    with pytest.raises(PermissionError):
        await drv.launch_or_focus("KonsoleWrapper")
    assert len([n for n, _ in calls if n == "launch_app"]) == 1


@pytest.mark.asyncio
async def test_launch_failure_raises_tool_error_with_refusal_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import DesktopToolError

    monkeypatch.setattr(drv_mod, "_host_platform", lambda: "macos")

    class _RefusingDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def list_windows(self, **_kw):
            return []

        async def _call_tool_json(self, name: str, payload: dict[str, object]):
            if name == "list_apps":
                return {
                    "ok": True,
                    "data": {
                        "apps": [
                            {
                                "name": "App Store",
                                "bundle_id": "com.apple.AppStore",
                                "launch_path": "/System/Applications/App Store.app",
                            }
                        ]
                    },
                    "text": "",
                    "error_code": None,
                }
            return {
                "ok": False,
                "data": {"refusal": {"code": "invalid_arguments"}},
                "text": "launch_app refused",
                "error_code": None,
            }

    with pytest.raises(DesktopToolError) as exc_info:
        await _RefusingDriver().launch_or_focus("App Store")
    assert exc_info.value.error_code == "invalid_arguments"
    assert exc_info.value.tool == "launch_app"


@pytest.mark.asyncio
async def test_launch_waits_for_pid_of_app_whose_window_has_another_name() -> None:
    from suzent.desktop.driver import WindowSummary

    state = {"list_apps_calls": 0, "launched": False}

    class _SlowPidDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def list_windows(self, **_kw):
            if not state["launched"]:
                return []
            return [WindowSummary(77, 501, "Electron", "Workspace", 0, 0, 900, 700)]

        async def bring_to_front(self, win):
            return win

        async def _call_tool_json(self, name: str, payload: dict[str, object]):
            if name == "launch_app":
                state["launched"] = True
                return {"ok": True, "data": {}, "text": "{}", "error_code": None}
            state["list_apps_calls"] += 1
            entry: dict[str, object] = {
                "name": "Obsidian",
                "launch_path": "/Applications/Obsidian.app",
            }
            if state["list_apps_calls"] >= 3:
                entry.update(pid=77, running=True)
            return {
                "ok": True,
                "data": {"apps": [entry]},
                "text": "",
                "error_code": None,
            }

    drv = _SlowPidDriver()
    drv._launch_window_timeout_s = 2.0
    win = await drv.launch_or_focus("Obsidian")
    assert win.window_id == 501


@pytest.mark.asyncio
async def test_find_window_falls_back_to_running_app_pid() -> None:
    from suzent.desktop.driver import WindowSummary

    class _PidDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def list_windows(self, **_kw):
            return [WindowSummary(77, 501, "Electron", "Workspace", 0, 0, 900, 700)]

        async def _call_tool_json(self, name: str, payload: dict[str, object]):
            apps = [{"name": "Obsidian", "pid": 77, "running": True}]
            return {"ok": True, "data": {"apps": apps}, "text": "", "error_code": None}

    win = await _PidDriver().find_window("Obsidian")
    assert win is not None and win.window_id == 501


@pytest.mark.asyncio
async def test_auto_mode_evaluates_focused_context_before_press_enter_or_delete() -> (
    None
):
    import json
    from types import SimpleNamespace
    from suzent.desktop.driver import FocusedControlInfo

    pressed: list[str] = []
    decide_payloads: list[dict[str, object]] = []
    focus_box: dict[str, FocusedControlInfo | None] = {
        "ctrl": FocusedControlInfo(
            role="listitem", label="quarterly-budget.xlsx", is_password=False
        )
    }

    async def _mock_decide(_schema, state_str: str, **_kw):
        obj = json.loads(state_str)
        decide_payloads.append(obj)
        tgt = str(obj.get("target") or "").lower()
        allow = "search" in tgt and obj.get("combo") == "enter"
        return SimpleNamespace(
            output=SimpleNamespace(allow=allow),
            confidence=None,
        )

    class _KeyCtxDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def press_combo(self, combo: str, **_kw) -> str:
            pressed.append(combo)
            return f"ok: pressed {combo}"

        async def inspect_focused_control(self, *, win=None):
            return focus_box["ctrl"]

    sess = DesktopSession(
        "press-ctx-gate",
        driver=_KeyCtxDriver(),
        decide_fn=_mock_decide,
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )

    # 1. Pure navigation keys (`tab`, `down`) remain fast Tier-1 allows without invoking decide_fn.
    nav_out = await sess.execute_lines(["press down"])
    assert "ok: pressed down" in nav_out
    assert decide_payloads == []

    # 2. `press delete` in a file manager invokes decide_fn with focused item context and asks confirmation!
    del_out = await sess.execute_lines(["press delete"])
    assert del_out.startswith("confirmation_required:")
    assert decide_payloads and "quarterly-budget.xlsx" in str(
        decide_payloads[-1].get("target")
    )
    assert "delete" not in pressed

    # 3. `press enter` in a message composer invokes decide_fn and asks confirmation!
    focus_box["ctrl"] = FocusedControlInfo(
        role="textfield", label="Message composer", is_password=False
    )
    send_out = await sess.execute_lines(["press enter"])
    assert send_out.startswith("confirmation_required:")
    assert "Message composer" in str(decide_payloads[-1].get("target"))
    assert "enter" not in pressed

    # 4. `press enter` in a verified benign search input passes context to decide_fn and executes!
    focus_box["ctrl"] = FocusedControlInfo(
        role="searchfield", label="Search music", is_password=False
    )
    search_out = await sess.execute_lines(["press enter"])
    assert "ok: pressed enter" in search_out
    assert "enter" in pressed

    # 5. Unverifiable focus destination for `press delete` requires confirmation without running!
    pressed.clear()
    focus_box["ctrl"] = None
    unverified_out = await sess.execute_lines(["press delete"])
    assert unverified_out.startswith("confirmation_required:")
    assert pressed == []


def test_linux_focus_inspection_falls_back_to_ctypes_without_pygobject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import FocusedControlInfo

    monkeypatch.setattr(drv_mod.sys, "platform", "linux")
    # Simulate isolated uv venv where `import gi` raises ModuleNotFoundError
    monkeypatch.setitem(sys.modules, "gi", None)
    monkeypatch.setattr(
        drv_mod,
        "_inspect_linux_focused_control_ctypes",
        lambda: FocusedControlInfo(
            role="textfield", label="AT-SPI ctypes entry", is_password=False
        ),
    )

    ctrl = drv_mod._inspect_linux_focused_control()
    assert ctrl is not None
    assert ctrl.label == "AT-SPI ctypes entry"
    assert ctrl.is_password is False


@pytest.mark.asyncio
async def test_vision_grounding_failure_logs_never_record_raw_target_pii(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.core.role_router as rr_mod
    import suzent.desktop.resolver as res_mod
    from suzent.desktop.resolver import default_vision_grounder

    warnings_logged: list[str] = []

    def _capture_warn(fmt: str, *args: object) -> None:
        warnings_logged.append(fmt.format(*args) if args else fmt)

    monkeypatch.setattr(res_mod.logger, "warning", _capture_warn)

    pii_target = "alice@example.com"

    class _FakeRouter:
        def resolve(self, _role):
            return "fake-model"

        def get_model_id(self, _role):
            return "openai:gpt-4o-mini"

    class _FailingAgent:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def run(self, *_a, **_kw):
            raise RuntimeError(f"upstream failed while locating {pii_target}")

    import pydantic_ai

    monkeypatch.setattr(rr_mod, "get_role_router", lambda: _FakeRouter())
    monkeypatch.setattr(pydantic_ai, "Agent", _FailingAgent)

    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    frame = DesktopFrame(1, b"jpg", region, 1.0)
    out = await default_vision_grounder(pii_target, frame)
    assert out is None
    assert warnings_logged
    assert all(pii_target not in w for w in warnings_logged)


@pytest.mark.asyncio
async def test_click_button_that_autofocuses_password_blocks_subsequent_targetless_type() -> (
    None
):
    from suzent.desktop.driver import FocusedControlInfo

    typed: list[str] = []
    inspect_calls = 0
    focus_state = {
        "ctrl": FocusedControlInfo(role="button", label="Sign in", is_password=False)
    }
    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    sign_in_btn = TrackedElement(
        num=1,
        token="btn-signin",
        pid=10,
        window_id=81,
        snapshot_id="s-nav-pw",
        role="button",
        label="Sign in",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=True,
        enabled=True,
        phys_rect=(120.0, 140.0, 100.0, 36.0),
        norm_center=(212, 263),
    )

    class _NavLoginDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            tbl = ElementTable(
                "s-nav-pw",
                seq,
                10,
                81,
                "browser.exe",
                "Portal",
                region,
                {1: sign_in_btn},
            )
            frm = DesktopFrame(seq, b"jpg", region, 1e9)
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            # Clicking "Sign in" opens a modal that autofocuses a password field!
            focus_state["ctrl"] = FocusedControlInfo(
                role="securetextfield", label="Enter Password", is_password=True
            )
            return f"ok: clicked {el.label}"

        async def type_text(self, text: str, **_kw) -> str:
            typed.append(text)
            return f"ok: typed {text}"

        async def inspect_focused_control(self, *, win=None):
            nonlocal inspect_calls
            inspect_calls += 1
            return focus_state["ctrl"]

    sess = DesktopSession(
        "nav-autofocus-pw",
        driver=_NavLoginDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )
    await sess.observe_for_planner()
    res = await sess.execute_lines(["click #1", 'type "hunter2"'])
    assert "stopped -> denied:" in res
    assert inspect_calls >= 1
    assert typed == []


@pytest.mark.asyncio
async def test_non_windows_scoped_press_enter_inspects_focus_and_runs_decision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from types import SimpleNamespace
    import suzent.desktop.session as sess_mod
    from suzent.desktop.driver import FocusedControlInfo, WindowSummary

    # Simulate Linux/macOS (`os.name == 'posix'`, where `_is_win32_hwnd_foreground` returns False)
    monkeypatch.setattr(sess_mod.os, "name", "posix")

    inspect_calls = 0
    decide_targets: list[str] = []
    pressed: list[str] = []
    firefox_win = WindowSummary(42, 4242, "firefox", "Mozilla Firefox", 0, 0, 1200, 800)
    region = CaptureRegion(0, 0, 1200, 800, 1200, 800, 1.0)

    async def _decide(_schema, state_str: str, **_kw):
        obj = json.loads(state_str)
        decide_targets.append(str(obj.get("target") or ""))
        return SimpleNamespace(
            output=SimpleNamespace(allow=True),
            confidence=None,
        )

    class _PosixScopedDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, *, window_id=None, **_kw):
            return firefox_win

        async def bring_to_front(self, win):
            return win

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            tbl = ElementTable(
                "s-ff",
                seq,
                firefox_win.pid,
                firefox_win.window_id,
                firefox_win.app_name,
                firefox_win.title,
                region,
                {},
            )
            frm = DesktopFrame(seq, b"jpg", region, 1e9)
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def inspect_focused_control(self, *, win=None):
            nonlocal inspect_calls
            inspect_calls += 1
            return FocusedControlInfo(
                role="searchfield", label="Search the web", is_password=False
            )

        async def press_combo(self, combo: str, **_kw) -> str:
            pressed.append(combo)
            return f"ok: pressed {combo}"

    sess = DesktopSession(
        "posix-scoped-press",
        driver=_PosixScopedDriver(),
        decide_fn=_decide,
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )
    await sess.observe_for_planner(app="Firefox")
    out = await sess.execute_lines(["press enter"])
    assert "ok: pressed enter" in out
    assert inspect_calls >= 1
    assert decide_targets == ["Search the web"]
    assert pressed == ["enter"]


@pytest.mark.asyncio
async def test_expose_found_duplicate_controls_preserves_distinct_refs() -> None:
    import time

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800, 1.0)
    clicked_centers: list[tuple[int, int]] = []
    refresh_count = 0

    class _DupControlsDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            nonlocal refresh_count
            refresh_count += 1
            seq = store.next_seq()
            if refresh_count == 1:
                els = {
                    1: TrackedElement(
                        num=1,
                        token="d1",
                        pid=10,
                        window_id=95,
                        snapshot_id="s-dup-1",
                        role="button",
                        label="Remove",
                        value="",
                        actions=("click",),
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        phys_rect=(80.0, 80.0, 80.0, 32.0),
                        norm_center=(120, 120),
                    ),
                    2: TrackedElement(
                        num=2,
                        token="d2",
                        pid=10,
                        window_id=95,
                        snapshot_id="s-dup-1",
                        role="button",
                        label="Remove",
                        value="",
                        actions=("click",),
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        phys_rect=(80.0, 340.0, 80.0, 32.0),
                        norm_center=(120, 445),
                    ),
                }
                snap = "s-dup-1"
            else:
                # Internal refresh shifted indices by +1 (a header control appeared at #1)
                els = {
                    1: TrackedElement(
                        num=1,
                        token="hdr",
                        pid=10,
                        window_id=95,
                        snapshot_id=f"s-dup-{seq}",
                        role="button",
                        label="Filter",
                        value="",
                        actions=("click",),
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        phys_rect=(80.0, 20.0, 80.0, 24.0),
                        norm_center=(120, 40),
                    ),
                    2: TrackedElement(
                        num=2,
                        token="d1b",
                        pid=10,
                        window_id=95,
                        snapshot_id=f"s-dup-{seq}",
                        role="button",
                        label="Remove",
                        value="",
                        actions=("click",),
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        phys_rect=(80.0, 80.0, 80.0, 32.0),
                        norm_center=(120, 120),
                    ),
                    3: TrackedElement(
                        num=3,
                        token="d2b",
                        pid=10,
                        window_id=95,
                        snapshot_id=f"s-dup-{seq}",
                        role="button",
                        label="Remove",
                        value="",
                        actions=("click",),
                        is_password=False,
                        in_web_content=False,
                        enabled=True,
                        phys_rect=(80.0, 340.0, 80.0, 32.0),
                        norm_center=(120, 445),
                    ),
                }
                snap = f"s-dup-{seq}"
            tbl = ElementTable(
                snap,
                seq,
                10,
                95,
                "items.exe",
                "Items",
                region,
                els,
                captured_at=time.monotonic() - 5.0
                if refresh_count == 1
                else time.monotonic(),
            )
            frm = DesktopFrame(seq, b"jpg", region, tbl.captured_at)
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            clicked_centers.append(el.click_phys_point())
            return f"ok: clicked {el.num}"

    sess = DesktopSession(
        "dup-ref-preserve",
        driver=_DupControlsDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    await sess.observe_for_planner()
    assert sess.store.exposed_table is not None
    orig_first_pt = sess.store.exposed_table.elements[1].click_phys_point()

    found_second = await sess.find_target("second Remove button")
    assert found_second["found"] is True
    assert found_second["ref"] == "#2"

    # Exposed #1 MUST still point to the first Remove button (~y=96), NEVER the second (~y=356)!
    assert sess.store.exposed_table.elements[1].click_phys_point() == orig_first_pt
    await sess.execute_lines(
        ["click #1"], approved_by_tool_gate=True, observe_after=False
    )
    assert clicked_centers == [orig_first_pt]


@pytest.mark.asyncio
async def test_slow_vision_grounding_returns_consumable_ref_and_expires_on_new_snapshot() -> (
    None
):
    import time
    from suzent.desktop.elements import THUMB_HEIGHT, THUMB_WIDTH
    from suzent.desktop.resolver import ResolvedTarget

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800, 1.0)
    clicked_pts: list[tuple[int, int]] = []
    luma_steady = bytes([90] * (THUMB_WIDTH * THUMB_HEIGHT))

    class _SlowVisionDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())
            self.obs_seq = 0

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            self.obs_seq += 1
            seq = store.next_seq()
            # Simulate initial capture aging 3.0s while the Vision LLM runs on first observe
            cap_ts = time.monotonic() - 3.0 if self.obs_seq == 1 else time.monotonic()
            tbl = ElementTable(
                f"s-vis-{self.obs_seq}",
                seq,
                10,
                97,
                "canvas.exe",
                "Canvas",
                region,
                {},
                captured_at=cap_ts,
            )
            frm = DesktopFrame(
                seq, b"jpg", region, cap_ts, thumb_luma=luma_steady, window_id=97
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            clicked_pts.append(el.click_phys_point())
            return "ok: clicked point"

    async def _slow_vision(_target: str, _frame: DesktopFrame):
        return (420, 310)

    async def _no_decide(*_a, **_kw):
        return None

    sess = DesktopSession(
        "slow-vision-ref",
        driver=_SlowVisionDriver(),
        resolver=DesktopResolver(decide_fn=_no_decide, vision_grounder=_slow_vision),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. Direct registration on a 3s-old snapshot yields an immediately resolvable #N ref
    await sess.driver.observe(sess.store)
    assert sess.store.latest_table is not None
    assert (time.monotonic() - sess.store.latest_table.captured_at) >= 2.9
    reg = sess._register_vision_point_ref(
        ResolvedTarget(
            phys_x=420, phys_y=310, label="waveform", via="vision", elapsed_ms=3000.0
        ),
        "waveform",
    )
    assert reg is not None
    direct_ref = reg[0]
    resolved_now = await sess._resolve_numbered_ref(
        int(direct_ref.lstrip("#")), effective_app=None
    )
    assert resolved_now is not None
    assert (resolved_now.phys_x, resolved_now.phys_y) == (420, 310)

    # 2. Full `find_target` with >2.2s aged vision capture also returns a consumable #N ref
    sess.driver.obs_seq = 0  # type: ignore[attr-defined]
    sess.store.latest_table = None
    sess.store.latest_frame = None
    found = await sess.find_target("waveform peak")
    assert found["found"] is True
    vref = found["ref"]
    act_ok = await sess.execute_lines([f"click {vref}"], observe_after=False)
    assert "ok: clicked point" in act_ok
    assert clicked_pts == [(420, 310)]

    # 3. After a click/UI mutation or newer observe, the synthetic vision #N expires immediately!
    act_expired = await sess.execute_lines([f"click {vref}"], observe_after=False)
    assert act_expired.startswith("not_found:")


def test_unquote_single_pass_preserves_windows_backslash_paths() -> None:
    cmd_path = parse_command_line(r'type "C:\\notes\\today\\readme.txt"')
    assert cmd_path.verb == "type"
    assert cmd_path.text == r"C:\notes\today\readme.txt"

    cmd_target = parse_command_line(
        r'type @"Path (e.g. C:\\temp\\new)" "D:\\tools\\run.bat"'
    )
    assert cmd_target.target == r"Path (e.g. C:\temp\new)"
    assert cmd_target.text == r"D:\tools\run.bat"

    with pytest.raises(ValueError, match="single-line"):
        parse_command_line(r'type "line1\nline2"')


@pytest.mark.asyncio
async def test_action_failure_and_drag_logs_never_record_semantic_target_pii(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.session as session_mod

    logged_lines: list[str] = []

    def _capture_info(fmt: str, *args: object) -> None:
        logged_lines.append(fmt.format(*args) if args else fmt)

    monkeypatch.setattr(session_mod.logger, "info", _capture_info)

    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    el1 = TrackedElement(
        num=1,
        token="s1",
        pid=10,
        window_id=71,
        snapshot_id="s-nf",
        role="button",
        label="Start",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=False,
        enabled=True,
        phys_rect=(50.0, 50.0, 80.0, 32.0),
        norm_center=(112, 110),
    )

    class _EmptyMatchDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            tbl = ElementTable("s-nf", seq, 10, 71, "app.exe", "App", region, {1: el1})
            frm = DesktopFrame(seq, b"jpg", region, 1e9)
            store.update(frame=frm, table=tbl)
            return frm, tbl

    async def _no_decide(*_a, **_kw):
        return None

    async def _no_vision(*_a, **_kw):
        return None

    sess = DesktopSession(
        "target-pii-log-scrub",
        driver=_EmptyMatchDriver(),
        resolver=DesktopResolver(decide_fn=_no_decide, vision_grounder=_no_vision),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    await sess.observe_for_planner()

    pii = "alice@example.com"
    r1 = await sess.execute_lines([f'click @"{pii}"'])
    r2 = await sess.execute_lines([f'drag #1 @"{pii}"'])
    assert r1.startswith("not_found:")
    assert r2.startswith("not_found:")
    assert logged_lines
    assert all(pii not in ln for ln in logged_lines)


@pytest.mark.asyncio
async def test_driver_type_text_aborts_before_typing_when_select_all_or_backspace_fails() -> (
    None
):
    from types import SimpleNamespace

    calls: list[str] = []
    fail_mode = {"step": "hotkey"}

    class _ClearFailRawDriver:
        async def hotkey(self, _inp):
            calls.append("hotkey")
            if fail_mode["step"] == "hotkey":
                return SimpleNamespace(is_error=True, text="select-all failed")
            return SimpleNamespace(is_error=False, text="ok")

        async def press_key(self, _inp):
            calls.append("press_key")
            if fail_mode["step"] == "press_key":
                return SimpleNamespace(is_error=True, text="backspace failed")
            return SimpleNamespace(is_error=False, text="ok")

        async def type_text(self, _inp):
            calls.append("type_text")
            return SimpleNamespace(is_error=False, text="ok")

    drv = CuaDesktopDriver(raw_driver=_ClearFailRawDriver())

    # 1. Failed select-all aborts immediately before Backspace or text insertion!
    with pytest.raises(RuntimeError, match="select-all failed"):
        await drv.type_text("replacement", clear_first=True)
    assert calls == ["hotkey"]

    # 2. Failed Backspace aborts immediately before text insertion!
    calls.clear()
    fail_mode["step"] = "press_key"
    with pytest.raises(RuntimeError, match="backspace failed"):
        await drv.type_text("replacement", clear_first=True)
    assert calls == ["hotkey", "press_key"]


@pytest.mark.asyncio
async def test_post_action_preview_does_not_rebind_omitted_references() -> None:
    import time

    region = CaptureRegion(0, 0, 1000, 800, 1000, 800, 1.0)
    clicked: list[str] = []
    phase = {"n": 1}

    class _ManyControlsDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            els: dict[int, TrackedElement] = {}
            for idx in range(1, 27):
                lbl = f"Item {idx}"
                if idx == 25:
                    lbl = "Search" if phase["n"] == 1 else "Delete Account"
                els[idx] = TrackedElement(
                    num=idx,
                    token=f"tok-{phase['n']}-{idx}",
                    pid=10,
                    window_id=99,
                    snapshot_id=f"s-many-{phase['n']}",
                    role="button",
                    label=lbl,
                    value="",
                    actions=("click",),
                    is_password=False,
                    in_web_content=False,
                    enabled=True,
                    phys_rect=(40.0, float(idx * 25), 140.0, 22.0),
                    norm_center=(110, min(999, idx * 30)),
                )
            tbl = ElementTable(
                f"s-many-{phase['n']}",
                seq,
                10,
                99,
                "dashboard.exe",
                "Dashboard",
                region,
                els,
                captured_at=time.monotonic(),
            )
            frm = DesktopFrame(seq, b"jpg", region, tbl.captured_at)
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            clicked.append(el.label)
            return f"ok: clicked {el.label}"

    sess = DesktopSession(
        "post-action-preview-limit",
        driver=_ManyControlsDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. Full planner observe exposes #1..#26 (including #25 "Search").
    await sess.observe_for_planner()
    assert sess.store.exposed_table is not None
    assert sess.store.exposed_table.get(25) is not None

    # 2. Voice post-action refresh returns only first 24 controls (`max_lines=24`),
    # while live #25 changed to "Delete Account" (not shown in preview!).
    phase["n"] = 2
    _fr, _tb, preview_txt = await sess.capture_post_action_state(
        settle_s=0.0, max_lines=24
    )
    assert "#24 " in preview_txt
    assert "#25 " not in preview_txt

    # 3. Unseen #25 MUST be invalidated rather than silently clicking "Delete Account"!
    res_25 = await sess.execute_lines(
        ["click #25"], approved_by_tool_gate=True, observe_after=False
    )
    assert res_25.startswith("not_found:")
    assert clicked == []

    # 4. Shown #24 remains valid and clickable.
    res_24 = await sess.execute_lines(
        ["click #24"], approved_by_tool_gate=True, observe_after=False
    )
    assert "ok: clicked Item 24" in res_24
    assert clicked == ["Item 24"]


@pytest.mark.asyncio
async def test_platform_scoped_system_shortcuts_allow_macos_cmd_r_while_blocking_windows_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    pressed: list[str] = []

    class _ShortcutDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return None

        async def press_combo(self, combo: str, **_kw) -> str:
            pressed.append(combo)
            return f"ok: pressed {combo}"

    sess = DesktopSession(
        "plat-shortcut-gate",
        driver=_ShortcutDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )

    # 1. On macOS (`darwin`), `cmd+r` (`meta+r`, browser refresh) is allowed, while Force Quit (`cmd+alt+esc`) is blocked!
    monkeypatch.setattr(sys, "platform", "darwin")
    mac_refresh = await sess.execute_lines(["press cmd+r"])
    assert "ok: pressed cmd+r" in mac_refresh
    assert pressed == ["cmd+r"]
    mac_force_quit = await sess.execute_lines(["press cmd+alt+esc"])
    assert mac_force_quit.startswith("denied:")

    # 2. On Windows (`win32`), `cmd+r` and `win+r` map to the Run launcher and remain blocked!
    pressed.clear()
    monkeypatch.setattr(sys, "platform", "win32")
    win_cmd_r = await sess.execute_lines(["press cmd+r"])
    win_win_r = await sess.execute_lines(["press win+r"])
    assert win_cmd_r.startswith("denied:")
    assert win_win_r.startswith("denied:")
    assert pressed == []

    # 3. On Linux (`linux`), `alt+f2` (Run command dialog) is blocked!
    monkeypatch.setattr(sys, "platform", "linux")
    linux_run = await sess.execute_lines(["press alt+f2"])
    assert linux_run.startswith("denied:")
    assert pressed == []


@pytest.mark.asyncio
async def test_targeted_and_vision_type_abort_before_clear_or_type_when_click_focuses_password() -> (
    None
):
    from types import SimpleNamespace
    from suzent.desktop.driver import FocusedControlInfo

    raw_ops: list[str] = []
    focus_box = {
        "ctrl": FocusedControlInfo(role="button", label="Sign in", is_password=False)
    }

    class _RawCaptureDriver:
        async def hotkey(self, _inp):
            raw_ops.append("hotkey:select_all")
            return SimpleNamespace(is_error=False, text="ok")

        async def press_key(self, _inp):
            raw_ops.append("press_key:backspace")
            return SimpleNamespace(is_error=False, text="ok")

        async def type_text(self, _inp):
            raw_ops.append("type_text")
            return SimpleNamespace(is_error=False, text="ok")

    region = CaptureRegion(0, 0, 800, 600, 800, 600, 1.0)
    sign_in_el = TrackedElement(
        num=1,
        token="si-1",
        pid=10,
        window_id=66,
        snapshot_id="s-t-pw",
        role="button",
        label="Sign in",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=True,
        enabled=True,
        phys_rect=(100.0, 100.0, 100.0, 34.0),
        norm_center=(187, 195),
    )

    class _TargetedLoginDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawCaptureDriver())

        async def find_window(self, query=None, **_kw):
            return None

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            tbl = ElementTable(
                "s-t-pw",
                seq,
                10,
                66,
                "portal.exe",
                "Portal",
                region,
                {1: sign_in_el},
            )
            frm = DesktopFrame(seq, b"jpg", region, 1e9)
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            raw_ops.append(f"click:{el.label}")
            # Clicking "Sign in" opens a dialog that autofocuses a password input!
            focus_box["ctrl"] = FocusedControlInfo(
                role="securetextfield", label="Account Password", is_password=True
            )
            return f"ok: clicked {el.label}"

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            raw_ops.append(f"click_pt:{px},{py}")
            focus_box["ctrl"] = FocusedControlInfo(
                role="securetextfield", label="Account Password", is_password=True
            )
            return f"ok: clicked ({px},{py})"

        async def inspect_focused_control(self, *, win=None):
            return focus_box["ctrl"]

    drv = _TargetedLoginDriver()

    # 1. Direct `CuaDesktopDriver.type_text(text, element=sign_in_el)` must abort AFTER click
    # and BEFORE select-all, Backspace, or text insertion!
    with pytest.raises(PermissionError, match="password"):
        await drv.type_text("hunter2", element=sign_in_el)
    assert raw_ops == ["click:Sign in"]

    # 2. `DesktopSession` targeted `type #1 "hunter2"` must deny without clearing or typing!
    raw_ops.clear()
    focus_box["ctrl"] = FocusedControlInfo(
        role="button", label="Sign in", is_password=False
    )

    async def _vision_pt(_t: str, _f: DesktopFrame):
        return (350, 260)

    async def _no_decide(*_a, **_kw):
        return None

    sess = DesktopSession(
        "targeted-type-pw-guard",
        driver=drv,
        resolver=DesktopResolver(decide_fn=_no_decide, vision_grounder=_vision_pt),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    await sess.observe_for_planner()
    res_el = await sess.execute_lines(
        ['type #1 "hunter2"'], approved_by_tool_gate=True, observe_after=False
    )
    assert res_el.startswith("denied:")
    assert raw_ops == ["click:Sign in"]

    # 3. Vision-targeted `type @"custom canvas sign in" "hunter2"` also aborts before clear/type!
    raw_ops.clear()
    focus_box["ctrl"] = FocusedControlInfo(
        role="button", label="Sign in", is_password=False
    )
    res_vis = await sess.execute_lines(
        ['type @"custom canvas login trigger" "hunter2"'],
        approved_by_tool_gate=True,
        observe_after=False,
    )
    assert res_vis.startswith("denied:")
    assert raw_ops == ["click_pt:350,260"]


@pytest.mark.asyncio
async def test_opengl_window_empty_or_black_printwindow_falls_back_to_dwm_desktop_crop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import base64
    import io
    from types import SimpleNamespace
    from PIL import Image
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import WindowSummary

    def _png_b64(w: int, h: int, color: tuple[int, int, int]) -> str:
        buf = io.BytesIO()
        Image.new("RGB", (w, h), color).save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    black_win_b64 = _png_b64(800, 600, (0, 0, 0))
    desktop_b64 = _png_b64(1920, 1080, (42, 130, 88))

    class _FakeCuaMod:
        class GetDesktopStateInput:
            def __init__(self, **kw):
                self.kw = kw

    fg_state = {"fg": True}
    monkeypatch.setattr(
        drv_mod,
        "_is_win32_hwnd_foreground",
        lambda wid: fg_state["fg"] and wid == 855794,
    )

    ws_mode = {"images": []}

    class _RawOpenGLDriver:
        async def get_desktop_state(self, _inp):
            return SimpleNamespace(
                images=[SimpleNamespace(data_base64=desktop_b64)],
            )

    class _OpenGLTestDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawOpenGLDriver())

        def _load_cua_module(self):
            return _FakeCuaMod

        async def screen_geometry(self):
            return (1920.0, 1080.0, 1.0)

        async def find_window(self, query=None, *, window_id=None, **_kw):
            return WindowSummary(
                pid=28720,
                window_id=855794,
                app_name="Balatro.exe",
                title="Balatro",
                x=100.0,
                y=80.0,
                width=800.0,
                height=600.0,
            )

        async def _fetch_window_state_with_electron_wakeup(
            self, win, *, include_screenshot: bool
        ):
            return SimpleNamespace(
                snapshot_id="gl-snap",
                window_bounds=SimpleNamespace(
                    x=100.0, y=80.0, width=800.0, height=600.0
                ),
                screenshot_width=800,
                screenshot_height=600,
                screenshot_scale=1.0,
                images=list(ws_mode["images"]),
                elements=[],
            )

    store = ElementStore()
    d = _OpenGLTestDriver()

    # 1. Empty PrintWindow `images=[]` on foreground OpenGL game -> DWM crop fallback populates frame!
    frm1, tbl1 = await d.observe(store, window_id=855794, include_screenshot=True)
    assert frm1 is not None and tbl1 is not None
    assert (frm1.region.x, frm1.region.y, frm1.region.width, frm1.region.height) == (
        100.0,
        80.0,
        800.0,
        600.0,
    )
    assert max(frm1.thumb_luma) > 50

    # 2. All-zero 0x000000 PrintWindow swapchain buffer -> also falls back to DWM crop!
    ws_mode["images"] = [SimpleNamespace(data_base64=black_win_b64)]
    frm2, _tbl2 = await d.observe(store, window_id=855794, include_screenshot=True)
    assert frm2 is not None
    assert max(frm2.thumb_luma) > 50

    # 3. Background (non-foreground) window with empty PrintWindow does NOT leak foreground desktop pixels
    ws_mode["images"] = []
    fg_state["fg"] = False
    if drv_mod.os.name == "nt":
        frm3, _tbl3 = await d.observe(store, window_id=855794, include_screenshot=True)
        assert frm3 is None


@pytest.mark.asyncio
async def test_titlebar_only_window_skips_l2_decide_and_batches_multi_target_vision_with_layout_shift_guard() -> (
    None
):
    import time
    from suzent.desktop.driver import WindowSummary
    from suzent.desktop.elements import THUMB_HEIGHT, THUMB_WIDTH
    from suzent.desktop.resolver import DesktopResolver

    region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
    luma_hand_base = bytes([60] * (THUMB_WIDTH * THUMB_HEIGHT))
    # Local card selection pops up 1 card (~3% of screen tiles) -> < 35% major layout shift
    luma_card_pop = bytearray(luma_hand_base)
    for idx in range(36 * THUMB_WIDTH, 40 * THUMB_WIDTH):
        luma_card_pop[idx] = 150
    luma_card_pop_bytes = bytes(luma_card_pop)
    # Full scene transition (Title -> Blind Selection) changes 85% of screen pixels
    luma_new_scene = bytes([195] * (THUMB_WIDTH * THUMB_HEIGHT))

    chrome_els = {
        1: TrackedElement(
            1,
            "c1",
            28720,
            855794,
            "s-gl",
            "button",
            "最小化",
            "",
            ("click",),
            False,
            False,
            True,
            (880.0, 8.0, 32.0, 24.0),
            (896, 20),
        ),
        2: TrackedElement(
            2,
            "c2",
            28720,
            855794,
            "s-gl",
            "button",
            "最大化",
            "",
            ("click",),
            False,
            False,
            True,
            (920.0, 8.0, 32.0, 24.0),
            (936, 20),
        ),
        3: TrackedElement(
            3,
            "c3",
            28720,
            855794,
            "s-gl",
            "button",
            "关闭",
            "",
            ("click",),
            False,
            False,
            True,
            (960.0, 8.0, 32.0, 24.0),
            (976, 20),
        ),
    }

    clicked: list[tuple[int, int]] = []
    luma_queue: list[bytes] = [luma_hand_base]

    class _BalatroDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())

        async def find_window(self, query=None, **_kw):
            return WindowSummary(
                28720, 855794, "Balatro.exe", "Balatro", 0, 0, 1000, 1000
            )

        async def observe(self, store, *, include_screenshot: bool = True, **_kw):
            seq = store.next_seq()
            tbl = ElementTable(
                f"s-{seq}",
                seq,
                28720,
                855794,
                "Balatro.exe",
                "Balatro",
                region,
                dict(chrome_els),
            )
            if not include_screenshot:
                store.update(frame=None, table=tbl)
                return None, tbl
            cur_luma = luma_queue.pop(0) if len(luma_queue) > 1 else luma_queue[0]
            frm = DesktopFrame(
                seq,
                b"jpeg",
                region,
                time.monotonic(),
                thumb_luma=cur_luma,
                window_id=855794,
                app_name="Balatro.exe",
                window_title="Balatro",
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_element(self, el, **_kw) -> str:
            clicked.append(el.click_phys_point())
            return f"ok: clicked #{el.num}"

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            clicked.append((px, py))
            return f"ok: clicked ({px},{py})"

    decide_calls = 0
    single_vision_calls: list[str] = []
    batch_vision_calls: list[list[str]] = []

    async def _decide_spy(*_a, **_kw):
        nonlocal decide_calls
        decide_calls += 1
        return None

    async def _single_vision(target: str, _frame: DesktopFrame):
        single_vision_calls.append(target)
        return {"小盲注": (260, 540), "单张测试": (400, 600)}.get(target)

    async def _batch_vision(targets: list[str], _frame: DesktopFrame):
        batch_vision_calls.append(list(targets))
        coords_map = {
            "第一张 A": (320, 620),
            "第二张 A": (410, 620),
            "出牌": (480, 830),
            "开始游戏": (500, 760),
            "小盲注": (999, 999),  # stale pre-transition guess that must be discarded!
        }
        return [coords_map.get(t) for t in targets]

    resolver = DesktopResolver(
        decide_fn=_decide_spy,
        vision_grounder=_single_vision,
        batch_vision_grounder=_batch_vision,
    )
    sess = DesktopSession(
        "balatro-batch-vision",
        driver=_BalatroDriver(),
        resolver=resolver,
        decide_fn=_decide_spy,
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. Chrome synonym ("关闭") still hits Tier-1 resolve_fast in <2ms without decide or vision
    out_close = await sess.execute_lines(['click @"关闭"'], observe_after=False)
    assert "ok:" in out_close
    assert decide_calls == 0
    assert single_vision_calls == []
    assert batch_vision_calls == []

    # 2. Multi-card selection + Play Hand on same screen: 0 L2 decide calls, 1 batch Vision call for all 3 clicks!
    clicked.clear()
    luma_queue[:] = [luma_hand_base, luma_card_pop_bytes, luma_card_pop_bytes]
    out_play = await sess.execute_lines(
        ['click @"第一张 A"', 'click @"第二张 A"', 'click @"出牌"'],
        observe_after=False,
    )
    assert "ok:" in out_play
    assert decide_calls == 0
    assert batch_vision_calls == [["第一张 A", "第二张 A", "出牌"]]
    assert single_vision_calls == []
    assert clicked == [(320, 620), (410, 620), (480, 830)]

    # 3. Major layout shift (>=35% pixels changed after clicking "开始游戏") invalidates pre-grounded step 2
    # and re-grounds "小盲注" freshly via single_vision on the new screen!
    clicked.clear()
    batch_vision_calls.clear()
    luma_queue[:] = [luma_hand_base, luma_new_scene]
    out_nav = await sess.execute_lines(
        ['click @"开始游戏"', 'click @"小盲注"'],
        observe_after=False,
    )
    assert "ok:" in out_nav
    assert decide_calls == 0
    assert batch_vision_calls == [["开始游戏", "小盲注"]]
    assert single_vision_calls == ["小盲注"]
    assert clicked == [(500, 760), (260, 540)]

    # 4. Explicit `wait` stops pre-grounding across the wait boundary; window origin translation
    # invalidates pre-grounded physical points even when size & pixels stay identical!
    from suzent.desktop.elements import frame_has_major_layout_shift

    moved_region = CaptureRegion(300, 200, 1000, 1000, 1000, 1000, 1.0)
    f_orig = DesktopFrame(
        1, b"j", region, 1.0, thumb_luma=luma_hand_base, window_id=855794
    )
    f_moved = DesktopFrame(
        2, b"j", moved_region, 2.0, thumb_luma=luma_hand_base, window_id=855794
    )
    assert frame_has_major_layout_shift(f_orig, f_moved) is True

    batch_vision_calls.clear()
    single_vision_calls.clear()
    await sess.execute_lines(
        ["wait 10", 'click @"单张测试"', 'click @"小盲注"'],
        observe_after=False,
    )
    assert batch_vision_calls == []
    assert single_vision_calls == ["单张测试", "小盲注"]


@pytest.mark.asyncio
async def test_background_first_click_and_scroll_preserve_real_mouse_and_escalate_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.driver as drv_mod
    from suzent.desktop.driver import WindowSummary

    overlay_events: list[dict[str, object]] = []

    async def _capture_overlay(action: str, **kwargs: object) -> None:
        overlay_events.append({"action": action, **kwargs})

    monkeypatch.setattr(drv_mod, "emit_desktop_overlay", _capture_overlay)
    monkeypatch.setattr(drv_mod, "_is_win32_hwnd_foreground", lambda _wid: False)

    real_os_cursor = [120, 140]
    restored_positions: list[tuple[int, int]] = []
    focused_windows: list[tuple[int, int]] = []
    click_calls: list[tuple[object, object, str]] = []
    move_calls: list[tuple[float, float, object, object]] = []
    scroll_calls: list[tuple[float, float, object, object, object]] = []
    refuse_bg_on_wid = 0
    user_moved_mid_click = False

    monkeypatch.setattr(
        drv_mod, "_get_os_cursor_phys", lambda: (real_os_cursor[0], real_os_cursor[1])
    )

    def _fake_set_cursor(x: int, y: int) -> bool:
        real_os_cursor[0], real_os_cursor[1] = x, y
        restored_positions.append((x, y))
        return True

    monkeypatch.setattr(drv_mod, "_set_os_cursor_phys", _fake_set_cursor)

    class _FakeIndepCD:
        class ActionTarget:
            @staticmethod
            def DESKTOP(display_id: str):
                return ("desktop", display_id)

            @staticmethod
            def WINDOW(*, pid: int, window_id: int):
                return ("window", pid, window_id)

        class ClickPosition:
            @staticmethod
            def ELEMENT(element_token: str):
                return ("element", element_token)

            @staticmethod
            def COORDINATES(x: float, y: float):
                return ("coords", x, y)

        class InputDeliveryMode:
            BACKGROUND = "background"
            FOREGROUND = "foreground"

        class ClickButton:
            LEFT = "left"
            RIGHT = "right"
            MIDDLE = "middle"

        class DesktopScope:
            DESKTOP = "desktop"

        class ScrollDirection:
            UP = "up"
            DOWN = "down"
            LEFT = "left"
            RIGHT = "right"

        class ScrollBy:
            LINE = "line"

        class MoveCursorInput:
            def __init__(self, *, x, y, target, scope, session):
                self.x, self.y, self.target, self.scope = x, y, target, scope

        class ClickInput:
            def __init__(self, *, target, position, delivery_mode, **_kw):
                self.target = target
                self.position = position
                self.delivery_mode = delivery_mode

        class ScrollInput:
            def __init__(
                self,
                *,
                x,
                y,
                direction,
                target,
                scope,
                delivery_mode=None,
                **_kw,
            ):
                self.x, self.y = x, y
                self.direction = direction
                self.target = target
                self.scope = scope
                self.delivery_mode = delivery_mode

    class _RawIndepDriver:
        async def call_tool(self, _name: str, _payload: str):
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

        async def get_cursor_position(self, _inp):
            return SimpleNamespace(structured_json='{"x": 120, "y": 140}')

        async def move_cursor(self, inp):
            move_calls.append((inp.x, inp.y, inp.target, inp.scope))
            return SimpleNamespace(is_error=False, text="ok")

        async def click(self, inp):
            click_calls.append((inp.target, inp.position, inp.delivery_mode))
            if inp.delivery_mode == "background" and inp.target[2] == refuse_bg_on_wid:
                return SimpleNamespace(
                    effect=SimpleNamespace(name="REFUSED"),
                    error=SimpleNamespace(
                        code="background_unavailable", hint="needs sendinput"
                    ),
                    escalation=SimpleNamespace(
                        target=SimpleNamespace(name="FOREGROUND")
                    ),
                )
            if inp.delivery_mode == "foreground":
                # Simulate SendInput moving the real OS cursor to the target window coordinate
                real_os_cursor[0], real_os_cursor[1] = (
                    (900, 500) if not user_moved_mid_click else (300, 300)
                )
            return SimpleNamespace(
                effect=SimpleNamespace(name="CONFIRMED"),
                error=None,
                escalation=None,
            )

        async def scroll(self, inp):
            scroll_calls.append(
                (inp.x, inp.y, inp.target, inp.scope, inp.delivery_mode)
            )
            return SimpleNamespace(
                effect=SimpleNamespace(name="CONFIRMED"),
                error=None,
                escalation=None,
            )

    drv = CuaDesktopDriver(raw_driver=_RawIndepDriver())
    drv._owns_driver = True  # Enable real-cursor snapshot/restore path
    drv._screen_size_cache = (1920.0, 1080.0, 1.0)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeIndepCD)

    async def _fake_focus(pid: int, wid: int, **_kw) -> None:
        focused_windows.append((pid, wid))

    monkeypatch.setattr(drv, "_focus_window_handle", _fake_focus)

    # Primary-monitor window (pid=42, wid=500) at [100, 100, 1200, 800]
    drv._cua_window_spaces[(42, 500)] = (100.0, 100.0, 1200.0, 800.0, 1200, 800)

    native_btn = TrackedElement(
        num=7,
        token="tok-7",
        pid=42,
        window_id=500,
        snapshot_id="s1",
        role="button",
        label="Save",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=False,
        enabled=True,
        phys_rect=(860.0, 480.0, 80.0, 40.0),
        norm_center=(666, 500),
    )

    # 1. Native button click succeeds in BACKGROUND via element_token:
    #    ZERO foreground focus swap, ZERO desktop real-mouse move, real cursor stays at (120, 140)!
    out1 = await drv.click_element(native_btn)
    assert "ok: clicked #7" in out1
    assert focused_windows == []
    assert click_calls == [(("window", 42, 500), ("element", "tok-7"), "background")]
    assert all(m[3] is None and m[2] == ("window", 42, 500) for m in move_calls)
    assert real_os_cursor == [120, 140]
    assert restored_positions == []

    # 2. Custom-drawn / web-content window refuses BACKGROUND with `background_unavailable`:
    #    automatically escalates to FOREGROUND, focuses window, and immediately snaps real OS cursor back to (120, 140)!
    click_calls.clear()
    refuse_bg_on_wid = 500
    web_btn = TrackedElement(
        num=8,
        token="tok-8",
        pid=42,
        window_id=500,
        snapshot_id="s1",
        role="button",
        label="Play",
        value="",
        actions=("click",),
        is_password=False,
        in_web_content=True,
        enabled=True,
        phys_rect=(860.0, 480.0, 80.0, 40.0),
        norm_center=(666, 500),
    )
    out2 = await drv.click_element(web_btn)
    assert "ok: clicked #8" in out2
    assert click_calls == [
        (("window", 42, 500), ("coords", 800.0, 400.0), "background"),
        (("window", 42, 500), ("coords", 800.0, 400.0), "foreground"),
    ]
    assert focused_windows == [(42, 500)]
    assert restored_positions == [(120, 140)]
    assert real_os_cursor == [120, 140]

    # 3. If the user physically moved their mouse >24px away from target during foreground fallback,
    #    do NOT yank the cursor back out of the user's hand!
    restored_positions.clear()
    user_moved_mid_click = True
    await drv.click_element(web_btn)
    assert restored_positions == []
    assert real_os_cursor == [300, 300]

    # 4. Scroll on an on-screen window dispatches window-scoped BACKGROUND scroll without focus steal!
    win_summary = WindowSummary(42, 500, "notepad.exe", "Notepad", 100, 100, 1200, 800)
    focused_windows.clear()
    out_scroll = await drv.scroll("down", 5, win=win_summary)
    assert "ok: scrolled down" in out_scroll
    assert focused_windows == []
    assert scroll_calls == [(600.0, 400.0, ("window", 42, 500), None, "background")]

    # 5. Explicit hover on an uncached taskbar/desktop coordinate delivers real mouseover movement!
    move_calls.clear()
    out_hover = await drv.hover_phys_point(40, 1060)
    assert "ok: hovered" in out_hover
    assert move_calls[-1] == (40.0, 1060.0, ("desktop", "primary"), None)

    # 5b. Unscoped desktop coordinate click (`window_target=None`) uses desktop hit-testing
    #     (respecting live Z-order) rather than background-clicking a potentially occluded cached window!
    click_calls.clear()
    user_moved_mid_click = False
    real_os_cursor[:] = [120, 140]
    restored_positions.clear()
    out_unscoped = await drv.click_phys_point(900, 500)
    assert "ok: clicked (900,500)" in out_unscoped
    assert click_calls == [
        (("desktop", "primary"), ("coords", 900.0, 500.0), "foreground")
    ]
    assert restored_positions == [(120, 140)]

    # 6. Batch `click #7 -> type "hello"` where step 1 succeeded in BACKGROUND (`_last_click_foregrounded=False`)
    #    must NOT skip foregrounding before targetless `type "hello"`!
    refuse_bg_on_wid = 0
    brought_front: list[int] = []

    class _BgBatchDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=_RawIndepDriver())
            self._screen_size_cache = (1920.0, 1080.0, 1.0)
            self._cua_window_spaces[(42, 500)] = (
                100.0,
                100.0,
                1200.0,
                800.0,
                1200,
                800,
            )

        def _load_cua_module(self):
            return _FakeIndepCD

        async def find_window(self, query=None, *, window_id=None, **_kw):
            if window_id == 500 or query in ("Notepad", "notepad.exe"):
                return win_summary
            return None

        async def bring_to_front(self, win: WindowSummary) -> WindowSummary:
            brought_front.append(win.window_id)
            return win

        async def inspect_focused_control(self, *_a, **_kw):
            return SimpleNamespace(role="document", label="Editor", is_password=False)

        async def type_text(self, text: str, **_kw) -> str:
            return f"ok: typed {text}"

        async def observe(self, store, **_kw):
            seq = store.next_seq()
            reg = CaptureRegion(100, 100, 1200, 800, 1200, 800)
            tbl = ElementTable(
                "s1",
                seq,
                42,
                500,
                "notepad.exe",
                "Notepad",
                reg,
                {7: native_btn},
            )
            frm = DesktopFrame(seq, b"jpg", reg, 1.0)
            store.update(frame=frm, table=tbl)
            return frm, tbl

    import suzent.desktop.session as sess_mod

    monkeypatch.setattr(
        sess_mod,
        "_is_win32_hwnd_foreground",
        lambda wid: wid in brought_front,
    )
    bg_sess = DesktopSession(
        "bg-batch-type",
        driver=_BgBatchDriver(),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    await bg_sess.observe_for_planner(app="Notepad")
    batch_out = await bg_sess.execute_lines(
        ["click #7", 'type "hello"'],
        app="Notepad",
        observe_after=False,
    )
    assert "ok: clicked #7" in batch_out
    assert "ok: typed hello" in batch_out
    assert brought_front == [500]


@pytest.mark.asyncio
async def test_window_click_drag_fallback_on_screenshot_context_missing_and_post_action_refs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression for Voice 59703965: UIA-only / screen-watch windows without a cua-driver
    per-window screenshot frame must not fail clicks/drags with `screenshot_context_missing`,
    and `capture_post_action_state` must expose webpage refs past #24 (e.g. #25, #29).
    """
    from types import SimpleNamespace

    click_calls: list[tuple[object, object, str]] = []
    drag_calls: list[tuple[object, object]] = []
    focused_windows: list[tuple[int, int]] = []

    class _ToolErr(Exception):
        def __init__(self, tool: str, message: str, error_code: str) -> None:
            super().__init__(
                f"tool={tool!r}, message={message!r}, error_code={error_code!r}"
            )
            self.tool = tool
            self.message = message
            self.error_code = error_code

    class _FakeNoShotCD:
        class InputDeliveryMode:
            BACKGROUND = "background"
            FOREGROUND = "foreground"

        class ClickButton:
            LEFT = "left"
            RIGHT = "right"
            MIDDLE = "middle"

        class DesktopScope:
            DESKTOP = "desktop_scope"

        class ActionTarget:
            @staticmethod
            def WINDOW(pid: int, window_id: int):
                return ("window", pid, window_id)

            @staticmethod
            def DESKTOP(display_id: str):
                return ("desktop", display_id)

        class ClickPosition:
            @staticmethod
            def ELEMENT(token: str):
                return ("element", token)

            @staticmethod
            def COORDINATES(x: float, y: float):
                return ("coords", round(x, 1), round(y, 1))

        class ClickInput:
            def __init__(self, **kw) -> None:
                self.__dict__.update(kw)

        class DragInput:
            def __init__(self, **kw) -> None:
                self.__dict__.update(kw)

        class GetWindowStateInput:
            def __init__(self, **kw) -> None:
                self.__dict__.update(kw)

        class ListWindowsInput:
            def __init__(self, **kw) -> None:
                self.__dict__.update(kw)

    class _RawNoShotDriver:
        async def list_windows(self, _inp):
            return SimpleNamespace(
                windows=[
                    SimpleNamespace(
                        pid=28056,
                        window_id=67482,
                        app_name="msedge.exe",
                        title="BBC News - Microsoft Edge",
                        bounds=SimpleNamespace(
                            x=0.0, y=0.0, width=1920.0, height=1080.0
                        ),
                        minimized=False,
                    )
                ]
            )

        async def get_window_state(self, _inp):
            # Simulate UIA-only observe (`include_screenshot=False` -> `images=[]`)
            els = [
                SimpleNamespace(
                    element_token=f"tok-{i}",
                    role="link" if i >= 25 else "button",
                    label=f"Control {i}",
                    value="",
                    actions=["click"],
                    is_password=False,
                    in_web_content=(i >= 18),
                    enabled=True,
                    frame=SimpleNamespace(
                        x=120.0, y=float(20 + i * 24), w=240.0, h=20.0
                    ),
                    depth=2,
                )
                for i in range(1, 36)
            ]
            return SimpleNamespace(
                snapshot_id="snap-edge-1",
                app_name="msedge.exe",
                window_title="BBC News - Microsoft Edge",
                window_bounds=SimpleNamespace(
                    x=0.0, y=0.0, width=1920.0, height=1080.0
                ),
                screenshot_width=None,
                screenshot_height=None,
                screenshot_scale=1.0,
                images=[],
                elements=els,
                truncated=False,
            )

        async def click(self, inp):
            click_calls.append((inp.target, inp.position, inp.delivery_mode))
            # Real cua-driver rejects ANY window-coordinate click (both BACKGROUND and FOREGROUND)
            # when the window has never had a screenshot captured in this session!
            if inp.target[0] == "window" and inp.position[0] == "coords":
                raise _ToolErr(
                    "click",
                    "No screenshot of window 67482 in this session: it has not been read yet.",
                    "screenshot_context_missing",
                )
            return SimpleNamespace(
                effect=SimpleNamespace(name="CONFIRMED"),
                error=None,
                escalation=None,
                is_error=False,
            )

        async def drag(self, inp):
            drag_calls.append((inp.target, inp.scope))
            if inp.target is not None and inp.target[0] == "window":
                raise _ToolErr(
                    "drag",
                    "No screenshot of window 67482 in this session.",
                    "screenshot_context_missing",
                )
            return SimpleNamespace(is_error=False)

    drv = CuaDesktopDriver(raw_driver=_RawNoShotDriver())
    drv._screen_size_cache = (1920.0, 1080.0, 1.0)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeNoShotCD)

    async def _fake_focus(pid: int, wid: int, **_kw) -> None:
        focused_windows.append((pid, wid))

    monkeypatch.setattr(drv, "_focus_window_handle", _fake_focus)

    store = ElementStore()
    # 1. UIA-only observe (`include_screenshot=False`) marks window as lacking screenshot context:
    #    clicking a web link skips doomed WINDOW COORDINATES and succeeds cleanly via DESKTOP("primary")!
    _frm, tbl = await drv.observe(
        store, app="msedge.exe", full_desktop_frame=False, include_screenshot=False
    )
    assert tbl is not None and len(tbl) == 35
    assert (28056, 67482) in drv._cua_window_no_shot_context

    web_link_29 = tbl.get(29)
    assert web_link_29 is not None
    out_click = await drv.click_element(web_link_29)
    assert "ok: clicked #29" in out_click
    assert click_calls == [
        (("desktop", "primary"), ("coords", 240.0, 726.0), "foreground")
    ]

    # 2. Even if `_cua_window_no_shot_context` was initially clear (e.g. window resized mid-session)
    #    and cua-driver raises `screenshot_context_missing`, click & drag recover automatically!
    click_calls.clear()
    drv._cua_window_no_shot_context.clear()
    out_click2 = await drv.click_element(web_link_29)
    assert "ok: clicked #29" in out_click2
    assert click_calls[-1] == (
        ("desktop", "primary"),
        ("coords", 240.0, 726.0),
        "foreground",
    )
    assert (28056, 67482) in drv._cua_window_no_shot_context

    drv._cua_window_no_shot_context.clear()
    out_drag = await drv.drag_phys_points(
        200, 300, 400, 500, window_target=(28056, 67482)
    )
    assert "ok: dragged" in out_drag
    assert drag_calls[-1] == (("desktop", "primary"), None)

    # 3. `capture_post_action_state` exposes elements past #24 (e.g. #25 and #29) in both the
    #    summary text and `store.exposed_table` so subsequent `click #29` succeeds!
    sess = DesktopSession(
        "voice-post-scroll-refs",
        driver=drv,
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    _pf, _pt, post_summary = await sess.capture_post_action_state(
        app="msedge.exe", settle_s=0.0, max_settle_s=0.0
    )
    assert "#25 link" in post_summary
    assert "#29 link" in post_summary
    act_29 = await sess.execute_lines(["click #29"], app="msedge.exe")
    assert "ok: clicked #29" in act_29


@pytest.mark.asyncio
async def test_dpi_virtualized_printwindow_detection_dwm_and_background_crop(
    monkeypatch,
) -> None:
    """Fix 1: DPI_AWARENESS_UNAWARE windows (1/scale PrintWindow quadrant + black border) map 1:1."""
    import suzent.desktop.driver as driver_mod

    # 1. Verify _is_win32_hwnd_dpi_virtualized handles 64-bit pointer contexts & awareness values safely.
    seen_dpi_calls: list[tuple[str, int]] = []

    class _FakeDpiUser32:
        def GetWindowDpiAwarenessContext(self, hwnd_ptr):
            wid = getattr(hwnd_ptr, "value", hwnd_ptr) or 0
            seen_dpi_calls.append(("ctx", int(wid)))
            if wid == 9999:
                return 0
            if wid == 8888:
                raise OSError("bad hwnd")
            return 0xFFFFFFFF80000010 if wid == 1001 else 0xFFFFFFFF80000012

        def GetAwarenessFromDpiAwarenessContext(self, ctx_ptr):
            val = getattr(ctx_ptr, "value", ctx_ptr) or 0
            seen_dpi_calls.append(("aware", int(val)))
            return 0 if (int(val) & 0xF) == 0 else 2

    monkeypatch.setattr(driver_mod.os, "name", "nt")
    monkeypatch.setattr(
        driver_mod,
        "ctypes",
        SimpleNamespace(
            c_void_p=driver_mod.ctypes.c_void_p,
            c_int=driver_mod.ctypes.c_int,
            c_long=driver_mod.ctypes.c_long,
            windll=SimpleNamespace(user32=_FakeDpiUser32()),
        ),
    )
    assert driver_mod._is_win32_hwnd_dpi_virtualized(1001, 2.0) is True
    assert driver_mod._is_win32_hwnd_dpi_virtualized(1002, 2.0) is False
    assert driver_mod._is_win32_hwnd_dpi_virtualized(9999, 2.0) is False
    assert driver_mod._is_win32_hwnd_dpi_virtualized(8888, 2.0) is False
    assert driver_mod._is_win32_hwnd_dpi_virtualized(1001, 1.0) is False
    assert driver_mod._is_win32_hwnd_dpi_virtualized(0, 2.0) is False

    # 2. Build a 200%-DPI PrintWindow image (1440x900 logical drawn into top-left of 2880x1800,
    #    padded with pure 0x000000 black on x>=1440 and y>=900) and a bright target button at
    #    75% of logical window (1080, 675) -> should map to 75% of physical window (2160, 1350).
    pw_img = Image.new("RGB", (2880, 1800), (0, 0, 0))
    quadrant = Image.new("RGB", (1440, 900), (45, 70, 130))
    # Bright yellow marker centered at (1080, 675) inside the 1440x900 logical quadrant
    for mx in range(1040, 1120):
        for my in range(635, 715):
            quadrant.putpixel((mx, my), (250, 240, 20))
    pw_img.paste(quadrant, (0, 0))
    pw_buf = io.BytesIO()
    pw_img.save(pw_buf, format="PNG")
    pw_b64 = base64.b64encode(pw_buf.getvalue()).decode("ascii")

    _, _, _, pw_thumb = driver_mod.encode_screenshot_jpeg_and_thumb(pw_buf.getvalue())
    assert driver_mod._has_dpi_unscaled_black_padding(pw_thumb, 2.0) is True
    assert driver_mod._has_dpi_unscaled_black_padding(pw_thumb, 1.0) is False

    # Full-bleed dark-theme window (RGB 18,18,22) and blank 0x000000 swapchain must NOT trigger
    dark_buf = io.BytesIO()
    Image.new("RGB", (1280, 800), (18, 18, 22)).save(dark_buf, format="PNG")
    _, _, _, dark_thumb = driver_mod.encode_screenshot_jpeg_and_thumb(
        dark_buf.getvalue()
    )
    assert driver_mod._has_dpi_unscaled_black_padding(dark_thumb, 2.0) is False
    assert driver_mod._has_dpi_unscaled_black_padding(bytes(96 * 60), 2.0) is False

    # Full DWM desktop composite image (2880x1800) with distinct green color in LOVE2D window
    dwm_img = Image.new("RGB", (2880, 1800), (20, 190, 80))
    dwm_buf = io.BytesIO()
    dwm_img.save(dwm_buf, format="PNG")
    dwm_b64 = base64.b64encode(dwm_buf.getvalue()).decode("ascii")

    desktop_calls = 0

    class _FakeCD:
        class ListWindowsInput:
            def __init__(self, **kw):
                pass

        class GetWindowStateInput:
            def __init__(self, **kw):
                pass

        class GetDesktopStateInput:
            def __init__(self, **kw):
                pass

    class _RawDpiDriver:
        async def list_windows(self, _inp):
            return SimpleNamespace(
                windows=[
                    SimpleNamespace(
                        pid=7700,
                        window_id=1001,
                        app_name="love.exe",
                        title="Neon Asteroids",
                        bounds=SimpleNamespace(
                            x=0.0, y=0.0, width=2880.0, height=1800.0
                        ),
                        minimized=False,
                    )
                ]
            )

        async def get_window_state(self, _inp):
            return SimpleNamespace(
                snapshot_id="snap-love-dpi",
                app_name="love.exe",
                window_title="Neon Asteroids",
                window_bounds=SimpleNamespace(
                    x=0.0, y=0.0, width=2880.0, height=1800.0
                ),
                screenshot_width=2880,
                screenshot_height=1800,
                screenshot_scale=2.0,
                images=[SimpleNamespace(data_base64=pw_b64)],
                elements=[],
                truncated=False,
            )

        async def get_desktop_state(self, _inp):
            nonlocal desktop_calls
            desktop_calls += 1
            return SimpleNamespace(images=[SimpleNamespace(data_base64=dwm_b64)])

    drv = CuaDesktopDriver(raw_driver=_RawDpiDriver())
    drv._screen_size_cache = (2880.0, 1800.0, 2.0)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeCD)

    # 3A. Foreground DPI-virtualized window: falls through to crisp DWM desktop composite crop!
    monkeypatch.setattr(
        driver_mod, "_is_win32_hwnd_foreground", lambda wid: wid == 1001
    )
    store = ElementStore()
    fg_frame, fg_tbl = await drv.observe(store, app="love.exe")
    assert fg_frame is not None and fg_tbl is not None
    assert desktop_calls == 1
    assert (7700, 1001) in drv._cua_window_no_shot_context
    assert (7700, 1001) in drv._zero_uia_windows
    with Image.open(io.BytesIO(fg_frame.jpeg)) as im_fg:
        r_px, g_px, b_px = im_fg.convert("RGB").getpixel(
            (im_fg.width // 2, im_fg.height // 2)
        )
        assert (
            g_px > 150 and r_px < 60
        )  # DWM composite green, not PrintWindow blue/black

    # 3B. Background DPI-virtualized window: crops PrintWindow 1/scale quadrant to full physical bounds!
    monkeypatch.setattr(driver_mod, "_is_win32_hwnd_foreground", lambda _wid: False)
    bg_frame, _ = await drv.observe(store, app="love.exe")
    assert bg_frame is not None
    assert desktop_calls == 1  # get_desktop_state NOT called when occluded/backgrounded
    assert (7700, 1001) in drv._cua_window_no_shot_context
    assert (
        bg_frame.region.x,
        bg_frame.region.y,
        bg_frame.region.width,
        bg_frame.region.height,
    ) == (0.0, 0.0, 2880.0, 1800.0)
    with Image.open(io.BytesIO(bg_frame.jpeg)) as im_bg:
        rgb_bg = im_bg.convert("RGB")
        # Bottom-right corner is blue UI content (not 0x000000 black padding!)
        br_r, br_g, br_b = rgb_bg.getpixel((rgb_bg.width - 10, rgb_bg.height - 10))
        assert br_b > 90
        # Yellow button at 75% of logical quadrant now sits at 75% of the cropped JPEG,
        # so 0..1000 vision coordinate (750, 750) maps to physical (2160, 1350)!
        mk_r, mk_g, _ = rgb_bg.getpixel(
            (int(rgb_bg.width * 0.75), int(rgb_bg.height * 0.75))
        )
        assert mk_r > 200 and mk_g > 190
    assert bg_frame.region.norm1000_to_phys(750, 750) == (2160, 1350)


@pytest.mark.asyncio
async def test_primary_monitor_benign_post_click_foreground_unavailable_exemption(
    monkeypatch,
) -> None:
    """Fix 2: Transient post-click HWND 0x0 (`foreground_unavailable` + `after the click`) succeeds on primary monitor."""
    import suzent.desktop.driver as driver_mod

    class _ToolErr(Exception):
        def __init__(self, message: str, error_code: str) -> None:
            super().__init__(message)
            self.message = message
            self.error_code = error_code

    assert driver_mod._is_benign_post_click_foreground_warning(
        None,
        _ToolErr(
            "No foreground window (HWND 0x0) after the click",
            "foreground_unavailable",
        ),
    )
    assert not driver_mod._is_benign_post_click_foreground_warning(
        None,
        _ToolErr(
            "Desktop locked before click dispatch",
            "foreground_unavailable",
        ),
    )

    class _FakeCD:
        class InputDeliveryMode:
            BACKGROUND = "background"
            FOREGROUND = "foreground"

        class ClickButton:
            LEFT = "left"
            RIGHT = "right"
            MIDDLE = "middle"

        class ActionTarget:
            @staticmethod
            def WINDOW(pid: int, window_id: int):
                return ("window", pid, window_id)

            @staticmethod
            def DESKTOP(display_id: str):
                return ("desktop", display_id)

        class ClickPosition:
            @staticmethod
            def COORDINATES(x: float, y: float):
                return ("coords", x, y)

        class ClickInput:
            def __init__(self, **kw):
                self.__dict__.update(kw)

    mode = {"behavior": "win_raise"}
    calls: list[tuple[Any, str]] = []

    class _RawClickDriver:
        async def click(self, inp):
            calls.append((inp.target, inp.delivery_mode))
            if inp.delivery_mode == "background":
                raise _ToolErr("UIA background unavailable", "background_unavailable")
            beh = mode["behavior"]
            if beh == "win_raise":
                raise _ToolErr(
                    "Tool 'click' failed [foreground_unavailable]: HWND 0x0 after the click",
                    "foreground_unavailable",
                )
            if beh == "win_res":
                return SimpleNamespace(
                    is_error=True,
                    error_code="foreground_unavailable",
                    text="foreground_unavailable: HWND 0x0 after the click",
                )
            if beh == "prim_raise":
                raise _ToolErr(
                    "No foreground window reported after the click",
                    "foreground_unavailable",
                )
            if beh == "prim_real_error":
                raise _ToolErr(
                    "Workstation input desktop unavailable before click",
                    "foreground_unavailable",
                )
            return SimpleNamespace(
                is_error=True,
                error_code="foreground_unavailable",
                text="HWND 0x0 after the click",
            )

    drv = CuaDesktopDriver(raw_driver=_RawClickDriver())
    drv._screen_size_cache = (1920.0, 1080.0, 1.0)
    drv._cua_window_spaces[(500, 600)] = (0.0, 0.0, 1920.0, 1080.0, 1920, 1080)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeCD)
    monkeypatch.setattr(driver_mod, "_is_win32_hwnd_foreground", lambda _wid: True)

    # 1. ActionTarget.WINDOW FOREGROUND raising post-click HWND 0x0 succeeds without falling back to second click!
    out1 = await drv.click_phys_point(960, 540, window_target=(500, 600))
    assert out1 == "ok: clicked (960,540)"
    assert calls == [
        (("window", 500, 600), "background"),
        (("window", 500, 600), "foreground"),
    ]

    # 2. ActionTarget.WINDOW FOREGROUND returning error result with post-click HWND 0x0 succeeds!
    calls.clear()
    mode["behavior"] = "win_res"
    out2 = await drv.click_phys_point(960, 540, window_target=(500, 600))
    assert out2 == "ok: clicked (960,540)"

    # 3. ActionTarget.DESKTOP("primary") FOREGROUND raising or returning post-click HWND 0x0 succeeds!
    drv._cua_window_no_shot_context.add((500, 600))
    calls.clear()
    mode["behavior"] = "prim_raise"
    out3 = await drv.click_phys_point(960, 540, window_target=(500, 600))
    assert out3 == "ok: clicked (960,540)"
    assert calls == [(("desktop", "primary"), "foreground")]

    mode["behavior"] = "prim_res"
    out4 = await drv.click_phys_point(960, 540, window_target=(500, 600))
    assert out4 == "ok: clicked (960,540)"

    # 4. Genuine pre-click foreground failure still raises!
    mode["behavior"] = "prim_real_error"
    with pytest.raises(_ToolErr):
        await drv.click_phys_point(960, 540, window_target=(500, 600))


@pytest.mark.asyncio
async def test_zero_uia_canvas_frame_safe_physical_click_hold(monkeypatch) -> None:
    """Fix 3: 0-UIA game/canvas windows receive multi-frame Win32 hold clicks when _owns_driver=True."""
    import suzent.desktop.driver as driver_mod
    from suzent.desktop.driver import WindowSummary

    events: list[tuple[Any, ...]] = []
    sleeps: list[float] = []

    class _FakeCanvasUser32:
        def GetCursorPos(self, pt_ref):
            pt_ref._obj.x = 100
            pt_ref._obj.y = 120
            return 1

        def SetCursorPos(self, x: int, y: int):
            events.append(("cursor", int(x), int(y)))
            return 1

        def mouse_event(
            self, flags: int, dx: int, dy: int, data: int, extra: int
        ) -> None:
            events.append(("mouse", int(flags)))

    async def _fast_sleep(delay: float) -> None:
        sleeps.append(round(delay, 3))

    monkeypatch.setattr(driver_mod.os, "name", "nt")
    monkeypatch.setattr(driver_mod.asyncio, "sleep", _fast_sleep)
    monkeypatch.setattr(
        driver_mod,
        "ctypes",
        SimpleNamespace(
            Structure=driver_mod.ctypes.Structure,
            c_long=driver_mod.ctypes.c_long,
            c_void_p=driver_mod.ctypes.c_void_p,
            c_int=driver_mod.ctypes.c_int,
            byref=driver_mod.ctypes.byref,
            windll=SimpleNamespace(user32=_FakeCanvasUser32()),
        ),
    )

    class _FakeCD:
        class InputDeliveryMode:
            BACKGROUND = "background"
            FOREGROUND = "foreground"

        class ClickButton:
            LEFT = "left"
            RIGHT = "right"
            MIDDLE = "middle"

        class ActionTarget:
            @staticmethod
            def WINDOW(pid: int, window_id: int):
                return ("window", pid, window_id)

            @staticmethod
            def DESKTOP(display_id: str):
                return ("desktop", display_id)

        class ClickPosition:
            @staticmethod
            def COORDINATES(x: float, y: float):
                return ("coords", x, y)

        class ClickInput:
            def __init__(self, **kw):
                self.__dict__.update(kw)

    raw_clicks: list[Any] = []

    class _RawCanvasDriver:
        async def click(self, inp):
            raw_clicks.append(inp)
            return SimpleNamespace(is_error=False)

    drv = CuaDesktopDriver(raw_driver=_RawCanvasDriver())
    drv._screen_size_cache = (1920.0, 1080.0, 1.0)
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeCD)

    # 1. Verify _build_element_table tracks 0-UIA windows, evicts >32 FIFO, and clears once UIA populates.
    reg = CaptureRegion(0.0, 0.0, 1920.0, 1080.0, 1920, 1080, 1.0)
    for idx in range(35):
        w_i = WindowSummary(
            pid=1000 + idx,
            window_id=2000 + idx,
            app_name="love.exe",
            title=f"Game {idx}",
            x=0.0,
            y=0.0,
            width=1920.0,
            height=1080.0,
        )
        t_empty = drv._build_element_table(
            SimpleNamespace(elements=[]), w_i, reg, frame_seq=idx + 1
        )
        assert len(t_empty) == 0
    assert len(drv._zero_uia_windows) == 32
    assert (1000, 2000) not in drv._zero_uia_windows  # oldest evicted
    assert (1034, 2034) in drv._zero_uia_windows

    w_game = WindowSummary(
        pid=1034,
        window_id=2034,
        app_name="love.exe",
        title="Game 34",
        x=0.0,
        y=0.0,
        width=1920.0,
        height=1080.0,
    )
    t_populated = drv._build_element_table(
        SimpleNamespace(
            elements=[
                SimpleNamespace(
                    element_token="tok-btn",
                    role="button",
                    label="Start",
                    value="",
                    actions=["click"],
                    is_password=False,
                    in_web_content=False,
                    enabled=True,
                    frame=SimpleNamespace(x=400.0, y=300.0, w=160.0, h=48.0),
                    depth=1,
                )
            ]
        ),
        w_game,
        reg,
        frame_seq=99,
    )
    assert len(t_populated) == 1
    assert (1034, 2034) not in drv._zero_uia_windows

    # Re-mark (1034, 2034) as 0-UIA + no-shot-context and test owned-driver physical hold click
    drv._zero_uia_windows.add((1034, 2034))
    drv._cua_window_spaces[(1034, 2034)] = (0.0, 0.0, 1920.0, 1080.0, 1920, 1080)
    drv._cua_window_no_shot_context.add((1034, 2034))

    focused: list[tuple[int, int]] = []

    async def _fake_focus(pid: int, wid: int, **_kw) -> None:
        focused.append((pid, wid))

    monkeypatch.setattr(drv, "_focus_window_handle", _fake_focus)
    monkeypatch.setattr(driver_mod, "_is_win32_hwnd_foreground", lambda _wid: False)

    # 2. When _owns_driver=False (mock driver), uses drv.click as before.
    await drv.click_phys_point(640, 480, window_target=(1034, 2034))
    assert len(raw_clicks) == 1
    assert events == []

    # 3. When _owns_driver=True, focuses window and delivers multi-frame Win32 hold click, skipping drv.click!
    raw_clicks.clear()
    focused.clear()
    drv._owns_driver = True
    drv._cursor_initialized = True
    out_canvas = await drv.click_phys_point(
        640, 480, count=2, button="left", window_target=(1034, 2034)
    )
    assert out_canvas == "ok: double-clicked (640,480)"
    assert focused == [(1034, 2034)]
    assert raw_clicks == []  # drv.click skipped!
    # 1px micro-nudge -> SetCursorPos(640,480) -> MOVE -> DOWN -> UP -> DOWN -> UP (no cursor yank-back on canvas!)
    assert ("cursor", 639, 480) in events
    assert ("cursor", 640, 480) in events
    assert events[-1] != ("cursor", 100, 120)
    mouse_ops = [ev[1] for ev in events if ev[0] == "mouse"]
    assert mouse_ops == [0x0001, 0x0001, 0x0002, 0x0004, 0x0002, 0x0004]
    assert sleeps == [0.055, 0.048, 0.05, 0.048, 0.045]

    # 4. Windowed game exposing only OS chrome controls (Minimize/Maximize/Close) also stays in _zero_uia_windows!
    t_chrome_only = drv._build_element_table(
        SimpleNamespace(
            elements=[
                SimpleNamespace(
                    element_token="tok-close",
                    role="button",
                    label="关闭",
                    value="",
                    actions=["click"],
                    is_password=False,
                    in_web_content=False,
                    enabled=True,
                    frame=SimpleNamespace(x=1880.0, y=10.0, w=32.0, h=24.0),
                    depth=1,
                )
            ]
        ),
        w_game,
        reg,
        frame_seq=100,
    )
    assert len(t_chrome_only) == 1
    assert (1034, 2034) in drv._zero_uia_windows


@pytest.mark.asyncio
async def test_list_windows_filters_passthrough_topmost_overlays_and_parent_electron(
    monkeypatch,
) -> None:
    """Fix 4: Filter Suzent Desktop Overlay, Win32 click-through/noactivate overlays, and parent Electron PID."""
    import suzent.desktop.driver as driver_mod

    ex_styles = {
        301: 0x00080020,  # WS_EX_LAYERED | WS_EX_TRANSPARENT (Discord click-through overlay)
        302: -0x77FFFF78,  # 0x88000088 signed 32-bit: WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
        303: 0x00000100,  # Normal application window
    }

    class _FakeOverlayUser32:
        def GetWindowLongW(self, hwnd_ptr, idx: int) -> int:
            assert idx == -20
            wid = getattr(hwnd_ptr, "value", hwnd_ptr) or 0
            return ex_styles.get(int(wid), 0)

    monkeypatch.setattr(driver_mod.os, "name", "nt")
    monkeypatch.setattr(driver_mod.os, "getpid", lambda: 5000)
    monkeypatch.setattr(driver_mod.os, "getppid", lambda: 4999)
    monkeypatch.setattr(
        driver_mod,
        "ctypes",
        SimpleNamespace(
            c_void_p=driver_mod.ctypes.c_void_p,
            c_int=driver_mod.ctypes.c_int,
            c_long=driver_mod.ctypes.c_long,
            windll=SimpleNamespace(user32=_FakeOverlayUser32()),
        ),
    )

    assert driver_mod._is_win32_overlay_hwnd(301) is True
    assert driver_mod._is_win32_overlay_hwnd(302) is True
    assert driver_mod._is_win32_overlay_hwnd(303) is False
    assert driver_mod._is_win32_overlay_hwnd(0) is False

    class _FakeCD:
        class ListWindowsInput:
            def __init__(self, **kw):
                pass

    class _RawWinListDriver:
        async def list_windows(self, _inp):
            b = SimpleNamespace(x=0.0, y=0.0, width=1920.0, height=1080.0)
            return SimpleNamespace(
                windows=[
                    SimpleNamespace(
                        pid=4999,
                        window_id=300,
                        app_name="electron.exe",
                        title="Suzent Desktop Overlay",
                        bounds=b,
                        minimized=False,
                    ),
                    SimpleNamespace(
                        pid=8100,
                        window_id=301,
                        app_name="Discord.exe",
                        title="Discord Overlay",
                        bounds=b,
                        minimized=False,
                    ),
                    SimpleNamespace(
                        pid=8200,
                        window_id=302,
                        app_name="SteamOverlayUI.exe",
                        title="HUD",
                        bounds=b,
                        minimized=False,
                    ),
                    SimpleNamespace(
                        pid=4999,
                        window_id=304,
                        app_name="electron.exe",
                        title="Workspace — Agent Shell",
                        bounds=b,
                        minimized=False,
                    ),
                    SimpleNamespace(
                        pid=9100,
                        window_id=303,
                        app_name="love.exe",
                        title="Neon Asteroids",
                        bounds=b,
                        minimized=False,
                    ),
                ]
            )

    drv = CuaDesktopDriver(raw_driver=_RawWinListDriver())
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeCD)

    # Even with _owns_driver=False and exclude_suzent=False, "Suzent Desktop Overlay" is always stripped!
    wins_mock = await drv.list_windows(exclude_suzent=False)
    assert all(w.title != "Suzent Desktop Overlay" for w in wins_mock)

    # With _owns_driver=True, Win32 click-through (301) and topmost-noactivate (302) overlays are stripped,
    # and with exclude_suzent=True, parent Electron PID (4999, wid=304) is also excluded!
    drv._owns_driver = True
    drv._cursor_initialized = True
    wins_real = await drv.list_windows(exclude_suzent=True)
    assert [(w.window_id, w.app_name) for w in wins_real] == [(303, "love.exe")]


@pytest.mark.asyncio
async def test_per_monitor_dpi_thread_context_direct_dwm_bypass_and_install_location_exe(
    monkeypatch, tmp_path
) -> None:
    """Verify Per-Monitor DPI v2 thread context, DWM fast-path skipping PrintWindow, and Steam InstallLocation .exe scan."""
    import suzent.desktop.driver as driver_mod

    # 1. _pick_install_location_exe finds primary game .exe when DisplayIcon was an .ico (Steam pattern)
    game_dir = tmp_path / "Balatro"
    game_dir.mkdir()
    (game_dir / "UnityCrashHandler64.exe").write_bytes(b"MZ")
    (game_dir / "unins000.exe").write_bytes(b"MZ")
    main_exe = game_dir / "Balatro.exe"
    main_exe.write_bytes(b"MZ")
    assert driver_mod._pick_install_location_exe("Balatro", str(game_dir)) == str(
        main_exe
    )

    # 2. _win32_per_monitor_dpi_context promotes thread to -4 and restores previous context on exit
    dpi_transitions: list[int] = []

    class _FakeThreadDpiUser32:
        def SetThreadDpiAwarenessContext(self, ctx_ptr):
            raw = getattr(ctx_ptr, "value", ctx_ptr) or 0
            # c_void_p(-4).value on 64-bit is 0xFFFFFFFFFFFFFFFC
            signed = int(raw) - (1 << 64) if int(raw) >= (1 << 63) else int(raw)
            dpi_transitions.append(signed)
            return 0x1001 if signed == -4 else 0x2002

        def GetCursorPos(self, pt_ref):
            assert dpi_transitions[-1] == -4
            pt_ref._obj.x = 2400
            pt_ref._obj.y = 1500
            return 1

        def SetCursorPos(self, x: int, y: int):
            assert dpi_transitions[-1] == -4
            dpi_transitions.append(x + y)
            return 1

    monkeypatch.setattr(driver_mod.os, "name", "nt")
    monkeypatch.setattr(
        driver_mod,
        "ctypes",
        SimpleNamespace(
            c_void_p=driver_mod.ctypes.c_void_p,
            c_int=driver_mod.ctypes.c_int,
            c_long=driver_mod.ctypes.c_long,
            c_uint32=driver_mod.ctypes.c_uint32,
            byref=driver_mod.ctypes.byref,
            sizeof=driver_mod.ctypes.sizeof,
            POINTER=driver_mod.ctypes.POINTER,
            windll=SimpleNamespace(
                user32=_FakeThreadDpiUser32(),
                dwmapi=None,
            ),
        ),
    )
    assert driver_mod._get_os_cursor_phys() == (2400, 1500)
    assert dpi_transitions == [-4, 0x1001]
    dpi_transitions.clear()
    assert driver_mod._set_os_cursor_phys(1800, 1200) is True
    assert dpi_transitions == [-4, 3000, 0x1001]

    # 3. Foreground known 0-UIA / DPI-virtualized window skips slow get_window_state/PrintWindow
    #    completely on owned driver and crops DWM desktop capture using physical DWM bounds!
    dwm_img = Image.new("RGB", (2880, 1800), (190, 40, 60))
    dwm_buf = io.BytesIO()
    dwm_img.save(dwm_buf, format="PNG")
    dwm_b64 = base64.b64encode(dwm_buf.getvalue()).decode("ascii")

    ws_calls = 0
    ws_screenshot_flags: list[bool] = []
    ds_calls = 0
    ds_should_raise = {"value": False}
    mounted_elements: list[Any] = []
    pw_img = Image.new("RGB", (2880, 1800), (0, 0, 0))
    pw_img.paste(Image.new("RGB", (1440, 900), (35, 110, 210)), (0, 0))
    pw_buf = io.BytesIO()
    pw_img.save(pw_buf, format="PNG")
    pw_b64 = base64.b64encode(pw_buf.getvalue()).decode("ascii")

    class _FakeCD:
        class ListWindowsInput:
            def __init__(self, **kw):
                pass

        class GetWindowStateInput:
            def __init__(self, **kw):
                self.__dict__.update(kw)

        class GetDesktopStateInput:
            def __init__(self, **kw):
                pass

    class _RawFastGameDriver:
        async def list_windows(self, _inp):
            return SimpleNamespace(
                windows=[
                    SimpleNamespace(
                        pid=9900,
                        window_id=4400,
                        app_name="Balatro.exe",
                        title="Balatro",
                        bounds=SimpleNamespace(
                            x=0.0, y=0.0, width=1440.0, height=900.0
                        ),
                        minimized=False,
                    )
                ]
            )

        async def get_window_state(self, inp):
            nonlocal ws_calls
            ws_calls += 1
            inc_shot = bool(getattr(inp, "include_screenshot", False))
            ws_screenshot_flags.append(inc_shot)
            return SimpleNamespace(
                snapshot_id=f"snap-{ws_calls}",
                app_name="Balatro.exe",
                window_title="Balatro",
                window_bounds=SimpleNamespace(x=0.0, y=0.0, width=1440.0, height=900.0),
                screenshot_width=2880,
                screenshot_height=1800,
                screenshot_scale=2.0,
                images=[SimpleNamespace(data_base64=pw_b64)] if inc_shot else [],
                elements=list(mounted_elements),
                truncated=False,
            )

        async def get_desktop_state(self, _inp):
            nonlocal ds_calls
            ds_calls += 1
            if ds_should_raise["value"]:
                raise RuntimeError("DWM HDC unavailable")
            return SimpleNamespace(images=[SimpleNamespace(data_base64=dwm_b64)])

    drv = CuaDesktopDriver(raw_driver=_RawFastGameDriver())
    drv._owns_driver = True
    drv._cursor_initialized = True
    drv._screen_size_cache = (2880.0, 1800.0, 2.0)
    phys_box = {"rect": (0.0, 0.0, 2880.0, 1800.0)}
    monkeypatch.setattr(drv, "_load_cua_module", lambda: _FakeCD)
    monkeypatch.setattr(driver_mod, "_is_win32_overlay_hwnd", lambda _wid: False)
    monkeypatch.setattr(
        driver_mod, "_is_win32_hwnd_foreground", lambda wid: wid == 4400
    )
    monkeypatch.setattr(
        driver_mod,
        "_is_win32_hwnd_dpi_virtualized",
        lambda wid, sc: wid == 4400 and sc > 1.5,
    )
    monkeypatch.setattr(
        driver_mod,
        "_get_win32_hwnd_physical_bounds",
        lambda wid: phys_box["rect"] if wid == 4400 else None,
    )

    store = ElementStore()
    # 3A. Initial observe checks UIA once WITH include_screenshot=False (skipping PrintWindow)
    #     and records the TTL lease; immediate follow-up observe skips get_window_state completely!
    f_init, t_init = await drv.observe(store, app="Balatro.exe")
    assert ws_calls == 1 and ws_screenshot_flags == [False]
    assert ds_calls == 1
    assert f_init is not None and t_init is not None and len(t_init) == 0
    assert (f_init.region.width, f_init.region.height) == (2880.0, 1800.0)

    f_fast, t_fast = await drv.observe(store, app="Balatro.exe")
    assert ws_calls == 1  # Cached within TTL lease: UIA & PrintWindow both skipped!
    assert ds_calls == 2
    assert f_fast is not None and t_fast is not None

    # 3B. Once TTL expires, observe() revalidates UIA (without PrintWindow) so apps whose controls
    #     mounted after splash screen populate their ElementTable and exit _zero_uia_windows!
    drv._zero_uia_recheck_at[(9900, 4400)] = (1, 0.0)
    mounted_elements.append(
        SimpleNamespace(
            element_token="tok-play",
            role="button",
            label="Play",
            value="",
            actions=["click"],
            is_password=False,
            in_web_content=False,
            enabled=True,
            frame=SimpleNamespace(x=1000.0, y=1400.0, w=260.0, h=90.0),
            depth=1,
        )
    )
    f_recheck, t_recheck = await drv.observe(store, app="Balatro.exe")
    assert ws_calls == 2 and ws_screenshot_flags[-1] is False
    assert t_recheck is not None and len(t_recheck) == 1
    assert (9900, 4400) not in drv._zero_uia_windows

    # 3C. Secondary-monitor foreground window (outside primary [0, 2880] x [0, 1800]) does NOT
    #     bypass per-window PrintWindow screenshot, preserving full secondary-monitor capture!
    phys_box["rect"] = (2880.0, 0.0, 2880.0, 1800.0)
    f_sec, _ = await drv.observe(store, app="Balatro.exe")
    assert ws_calls == 3 and ws_screenshot_flags[-1] is True
    assert ds_calls == 3  # get_desktop_state NOT called for secondary-monitor window!
    assert f_sec is not None
    assert (f_sec.region.x, f_sec.region.width, f_sec.region.height) == (
        2880.0,
        2880.0,
        1800.0,
    )

    # 3D. Primary-monitor fg_direct_dwm window recovers cleanly via PrintWindow when get_desktop_state raises!
    phys_box["rect"] = (0.0, 0.0, 2880.0, 1800.0)
    ds_should_raise["value"] = True
    f_recov, _ = await drv.observe(store, app="Balatro.exe")
    assert f_recov is not None
    assert ws_screenshot_flags[-1] is True
    assert (f_recov.region.width, f_recov.region.height) == (2880.0, 1800.0)


@pytest.mark.asyncio
async def test_lock_free_frame_ring_watch_and_post_action_reuse() -> None:
    """Screen Watch uses lock-free screenshot-only FrameRing and wakes post-action verification without re-observing."""
    import time

    from suzent.desktop.driver import WindowSummary
    from suzent.desktop.elements import THUMB_HEIGHT, THUMB_WIDTH

    region = CaptureRegion(0, 0, 2880, 1800, 1280, 800, 2.0)
    observe_calls = 0
    frame_only_calls = 0

    class _RingDriver:
        def __init__(self) -> None:
            self._zero_uia_windows = {(43736, 13766742)}

        async def find_window(self, query=None, **_kw):
            return WindowSummary(
                43736, 13766742, "Balatro.exe", "Balatro", 0, 0, 2880, 1800
            )

        async def capture_frame_only(self, store: ElementStore, **_kw):
            nonlocal frame_only_calls
            frame_only_calls += 1
            seq = store.next_seq()
            frame = DesktopFrame(
                seq=seq,
                jpeg=b"\xff\xd8\xff\xe0ringjpeg\xff\xd9",
                region=region,
                captured_at=time.monotonic(),
                thumb_luma=bytes([40 + frame_only_calls])
                * (THUMB_WIDTH * THUMB_HEIGHT),
                window_pid=43736,
                window_id=13766742,
                app_name="Balatro.exe",
                window_title="Balatro",
            )
            store.ring.push(frame)
            return frame

        async def observe(self, store: ElementStore, **_kw):
            nonlocal observe_calls
            observe_calls += 1
            seq = store.next_seq()
            tbl = ElementTable(
                f"s-{seq}", seq, 43736, 13766742, "Balatro.exe", "Balatro", region, {}
            )
            frm = DesktopFrame(
                seq=seq,
                jpeg=b"\xff\xd8\xff\xe0obsjpeg\xff\xd9",
                region=region,
                captured_at=time.monotonic(),
                thumb_luma=bytes([20]) * (THUMB_WIDTH * THUMB_HEIGHT),
                window_pid=43736,
                window_id=13766742,
                app_name="Balatro.exe",
                window_title="Balatro",
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            return f"ok: clicked ({px},{py})"

    drv = _RingDriver()
    sess = DesktopSession(
        "frame-ring-test",
        driver=drv,  # type: ignore[arg-type]
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )

    # 1. capture_watch_frame succeeds without blocking even while DesktopSession._lock is held!
    async with sess._lock:
        watch_frame, watch_tbl = await asyncio.wait_for(
            sess.capture_watch_frame(), timeout=0.5
        )
    assert watch_frame is not None and watch_tbl is None
    assert frame_only_calls == 1 and observe_calls == 0
    assert sess.store.ring.newest() == watch_frame

    # 2. Seed initial 0-UIA table once, run an action, then push a post-action watch frame in background:
    #    capture_post_action_state consumes the FrameRing frame with 0 extra driver.observe calls!
    await sess.observe_for_planner(include_screenshot=True)
    assert observe_calls == 1
    out = await sess.execute_lines(["click 350 680"], allow_raw_coords=True)
    assert out.startswith("ok: clicked")
    assert "total_ms" in sess.last_action_timings
    assert sess.last_action_timings["via"] == {"grid": 1}

    async def _push_delayed() -> None:
        await asyncio.sleep(0.06)
        await sess.capture_watch_frame()

    pusher = asyncio.create_task(_push_delayed())
    post_frame, post_tbl, post_summary = await sess.capture_post_action_state(
        settle_s=0.04, max_settle_s=0.40
    )
    await pusher
    assert (
        post_frame is not None
        and post_frame.jpeg == b"\xff\xd8\xff\xe0ringjpeg\xff\xd9"
    )
    assert post_tbl is not None
    assert "[Updated window: Balatro.exe — Balatro (0 controls)]" in post_summary
    assert observe_calls == 1  # No redundant full observe needed!

    # Planner: the first post-click capture is unchanged. A late update from
    # Screen Watch should replace the second full observe, not the first.
    from suzent.desktop import session as session_module
    from unittest.mock import patch

    # Seed an unchanged baseline (the preceding Live test ended on changed pixels).
    await sess.observe_for_planner(window_id=13766742, include_screenshot=True)
    before = observe_calls
    real_wait = session_module.wait_canvas_frame

    async def push_on_wait(*args, **kwargs):
        await sess.capture_watch_frame()
        return await real_wait(*args, **kwargs)

    with patch.object(session_module, "wait_canvas_frame", push_on_wait):
        out = await sess.execute_lines(
            ["click 410 680"],
            window_id=13766742,
            allow_raw_coords=True,
            observe_after=True,
            return_post_screenshot=True,
        )
    assert out.startswith("ok: clicked")
    assert sess.last_action_timings["ring_hits"] == 1
    assert sess.last_post_action_frame is not None
    assert b"ringjpeg" in sess.last_post_action_frame.jpeg
    assert observe_calls == before + 1

    # Control: same driver with Screen Watch off, unchanged pixels require re-polling.
    sess._watch_last_pushed_at = 0.0
    await sess.observe_for_planner(window_id=13766742, include_screenshot=True)
    before = observe_calls
    await sess.execute_lines(
        ["click 460 680"],
        window_id=13766742,
        allow_raw_coords=True,
        observe_after=True,
        return_post_screenshot=True,
    )
    assert sess.last_action_timings["ring_hits"] == 0
    assert observe_calls - before >= 2
    assert sess.last_post_action_frame is not None
    assert b"obsjpeg" in sess.last_post_action_frame.jpeg


@pytest.mark.asyncio
async def test_desktop_tool_act_returns_post_action_jpeg_for_vision_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DesktopTool(action='act', observe_after=True) attaches post-action JPEG BinaryContent directly."""
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace

    from pydantic_ai import BinaryContent, RunContext, ToolReturn

    from suzent.desktop.elements import THUMB_HEIGHT, THUMB_WIDTH

    tool_path = Path(__file__).resolve().parents[1] / "plugins" / "desktop" / "tool.py"
    spec = importlib.util.spec_from_file_location(
        "desktop_plugin_tool_act_img", tool_path
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    region = CaptureRegion(0, 0, 2880, 1800, 1280, 800, 2.0)

    class _ActShotDriver:
        async def find_window(self, query=None, **_kw):
            return None

        async def observe(
            self, store: ElementStore, *, include_screenshot: bool = True, **_kw
        ):
            seq = store.next_seq()
            tbl = ElementTable(
                f"s-{seq}", seq, 100, 200, "Balatro.exe", "Balatro", region, {}
            )
            frm = (
                DesktopFrame(
                    seq=seq,
                    jpeg=b"\xff\xd8\xff\xe0post-act-jpeg\xff\xd9",
                    region=region,
                    captured_at=10.0,
                    thumb_luma=bytes([90]) * (THUMB_WIDTH * THUMB_HEIGHT),
                    window_pid=100,
                    window_id=200,
                    app_name="Balatro.exe",
                    window_title="Balatro",
                )
                if include_screenshot
                else None
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            return f"ok: clicked ({px},{py})"

    mod.reset_desktop_sessions()
    sess = DesktopSession(
        "vision-act-chat",
        driver=_ActShotDriver(),  # type: ignore[arg-type]
        permission_mode_resolver=lambda _c: PermissionMode.AUTO,
    )
    mod._SESSIONS["vision-act-chat"] = sess
    monkeypatch.setattr(mod, "_context_supports_vision", lambda _ctx: True)

    tool = mod.DesktopTool()
    fake_ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="vision-act-chat",
            permission_mode=PermissionMode.AUTO,
            tool_approval_policy={},
        )
    )
    ret = await tool.forward(
        fake_ctx,  # type: ignore[arg-type]
        action="act",
        lines=["click 352 348", "wait 20"],
        observe_after=True,
    )
    assert isinstance(ret, ToolReturn)
    assert ret.return_value.success is True
    assert "Screenshot: 1280x800 px" in ret.return_value.message
    assert len(ret.content) == 1
    assert isinstance(ret.content[0], BinaryContent)
    assert ret.content[0].data == b"\xff\xd8\xff\xe0post-act-jpeg\xff\xd9"

    # Text-only models still receive plain ToolResult without BinaryContent
    monkeypatch.setattr(mod, "_context_supports_vision", lambda _ctx: False)
    ret_text = await tool.forward(
        fake_ctx,  # type: ignore[arg-type]
        action="act",
        lines=["click 352 348"],
        observe_after=True,
    )
    assert not isinstance(ret_text, ToolReturn)
    assert ret_text.success is True
    _ = RunContext


@pytest.mark.asyncio
async def test_incremental_preground_keeps_batch_alive_across_cumulative_card_pops_and_micro_waits() -> (
    None
):
    """5-card game batch with interleaved micro-waits & cumulative >35% luma pops makes only 1 batch Vision call."""
    import time

    from suzent.desktop.driver import WindowSummary
    from suzent.desktop.elements import THUMB_HEIGHT, THUMB_WIDTH

    region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
    # Build 6 sequential frames where each card pop mutates 3 new 12x12 tiles (7.5% per step, <35% per step),
    # so by click 5 cumulative changed tiles vs frame 0 is 15/40 = 37.5% (>=35%), yet step-to-step is only 7.5%!
    frames_luma: list[bytes] = []
    buf = bytearray([50] * (THUMB_WIDTH * THUMB_HEIGHT))
    frames_luma.append(bytes(buf))
    for step in range(6):
        # Mutate 3 distinct 12x12 tiles per step by +60 luma
        for t_offset in range(3):
            tile_idx = step * 3 + t_offset
            tc = (tile_idx % 8) * 12
            tr = (tile_idx // 8) * 12
            for dy in range(12):
                for dx in range(12):
                    buf[(tr + dy) * THUMB_WIDTH + (tc + dx)] = 130
        frames_luma.append(bytes(buf))

    q = list(frames_luma)
    clicked: list[tuple[int, int]] = []

    class _IncrementalGameDriver(CuaDesktopDriver):
        def __init__(self) -> None:
            super().__init__(raw_driver=object())
            self._zero_uia_windows.add((10, 20))

        async def find_window(self, query=None, **_kw):
            return WindowSummary(10, 20, "Balatro.exe", "Balatro", 0, 0, 1000, 1000)

        async def observe(
            self, store: ElementStore, *, include_screenshot: bool = True, **_kw
        ):
            seq = store.next_seq()
            tbl = ElementTable(
                f"s-{seq}", seq, 10, 20, "Balatro.exe", "Balatro", region, {}
            )
            cur = q.pop(0) if len(q) > 1 else q[0]
            frm = (
                DesktopFrame(
                    seq,
                    b"j",
                    region,
                    time.monotonic(),
                    thumb_luma=cur,
                    window_id=20,
                    app_name="Balatro.exe",
                    window_title="Balatro",
                )
                if include_screenshot
                else None
            )
            store.update(frame=frm, table=tbl)
            return frm, tbl

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            clicked.append((px, py))
            return f"ok: clicked ({px},{py})"

    single_calls: list[str] = []
    batch_calls: list[list[str]] = []

    async def _single(t: str, _f: DesktopFrame):
        single_calls.append(t)
        return (999, 999)

    async def _batch(ts: list[str], _f: DesktopFrame):
        batch_calls.append(list(ts))
        return [(100 + i * 80, 680) for i in range(len(ts))]

    sess = DesktopSession(
        "inc-cards",
        driver=_IncrementalGameDriver(),
        resolver=DesktopResolver(
            vision_grounder=_single,
            batch_vision_grounder=_batch,
        ),
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    out = await sess.execute_lines(
        [
            'click @"card1"',
            "wait 20",
            'click @"card2"',
            'click @"card3"',
            'click @"card4"',
            'click @"card5"',
            'click @"play"',
        ],
        observe_after=False,
    )
    assert out.startswith("ok:")
    assert len(batch_calls) == 1
    assert batch_calls[0] == ["card1", "card2", "card3", "card4", "card5", "play"]
    assert single_calls == []
    assert len(clicked) == 6


@pytest.mark.asyncio
async def test_concurrent_ensure_driver_creates_one_native_driver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[Any] = []
    cursor_calls: list[str] = []

    class _RawDriver:
        async def call_tool(self, name: str, _payload: str):
            cursor_calls.append(name)
            await asyncio.sleep(0.01)
            return SimpleNamespace(is_error=False, text="{}", structured_json="{}")

    def _create() -> _RawDriver:
        import time as _time

        _time.sleep(0.05)
        raw = _RawDriver()
        created.append(raw)
        return raw

    fake_cd = SimpleNamespace(CuaDriver=SimpleNamespace(create=_create))
    drv = CuaDesktopDriver()
    monkeypatch.setattr(drv, "_load_cua_module", lambda: fake_cd)

    first, second = await asyncio.gather(drv.ensure_driver(), drv.ensure_driver())

    assert len(created) == 1
    assert first is second is created[0]
    assert cursor_calls == ["set_agent_cursor_enabled"]


async def test_fruitless_accessibility_wakeup_is_not_repeated_until_the_title_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window whose tree never fills in pays the wakeup delay once, not per observation."""
    from suzent.desktop.driver import WindowSummary

    elements = [SimpleNamespace(in_web_content=None) for _ in range(20)]
    calls = 0

    class _Raw:
        async def get_window_state(self, _inp: Any) -> Any:
            nonlocal calls
            calls += 1
            return SimpleNamespace(elements=elements, images=[])

    sleeps: list[float] = []

    async def _sleep(delay: float) -> None:
        sleeps.append(delay)

    driver = CuaDesktopDriver(raw_driver=_Raw())
    monkeypatch.setattr(
        driver,
        "_load_cua_module",
        lambda: SimpleNamespace(GetWindowStateInput=lambda **kw: kw),
    )
    monkeypatch.setattr("suzent.desktop.driver.asyncio.sleep", _sleep)

    async def _fetch(title: str) -> int:
        nonlocal calls
        calls = 0
        await driver._fetch_window_state_with_electron_wakeup(
            WindowSummary(1, 2, "Google Chrome", title, 0, 0, 900, 700),
            include_screenshot=False,
        )
        return calls

    assert await _fetch("New Tab") == 3
    assert sleeps == [0.18, 0.30]
    assert await _fetch("New Tab") == 1
    assert len(sleeps) == 2
    assert await _fetch("Other page") == 3


@pytest.mark.parametrize("ax_changes", [True, False])
async def test_post_action_screenshot_reads_the_window_once(ax_changes: bool) -> None:
    """A vision caller gets its settled post-action screenshot from a single observation."""
    import time

    from suzent.desktop.elements import THUMB_HEIGHT, THUMB_WIDTH

    region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
    observed: list[bool] = []
    clicked = False

    class _Driver:
        async def find_window(self, query=None, **_kw):
            return None

        async def observe(
            self, store: ElementStore, *, include_screenshot: bool = True, **_kw
        ):
            observed.append(include_screenshot)
            seq = store.next_seq()
            title = "After" if clicked and ax_changes else "Before"
            table = ElementTable(f"s-{seq}", seq, 1, 2, "App", title, region, {})
            frame = (
                DesktopFrame(
                    seq=seq,
                    jpeg=b"after" if clicked else b"before",
                    region=region,
                    captured_at=time.monotonic(),
                    thumb_luma=bytes([200 if clicked else 50])
                    * (THUMB_WIDTH * THUMB_HEIGHT),
                )
                if include_screenshot
                else None
            )
            store.update(frame=frame, table=table)
            return frame, table

        async def click_phys_point(self, px: int, py: int, **_kw) -> str:
            nonlocal clicked
            clicked = True
            return f"ok: clicked ({px},{py})"

    session = DesktopSession(
        "single-post-observe",
        driver=_Driver(),  # type: ignore[arg-type]
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    await session.observe_for_planner(include_screenshot=True)
    observed.clear()
    out = await session.execute_lines(
        ["click 500 500"],
        allow_raw_coords=True,
        observe_after=True,
        return_post_screenshot=True,
    )
    assert out.startswith("ok:")
    assert observed == [True]
    assert session.last_post_action_frame is not None
    assert session.last_post_action_frame.jpeg == b"after"
    assert "[NO_CHANGE" not in out


async def test_vision_grounding_timeout_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A timed out grounding call gives up instead of waiting out a second timeout."""
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel

    from suzent.core import model_factory, role_router
    from suzent.desktop.resolver import default_vision_grounder

    runs = 0

    async def _run(self: Any, *_a: Any, **_kw: Any) -> Any:
        nonlocal runs
        runs += 1
        raise TimeoutError

    monkeypatch.setattr(Agent, "run", _run)
    monkeypatch.setattr(
        role_router,
        "get_role_router",
        lambda: SimpleNamespace(
            resolve=lambda _r: TestModel(), get_model_id=lambda _r: "openai/x"
        ),
    )
    monkeypatch.setattr(
        model_factory, "build_thinking_settings", lambda *_a, **_kw: {"thinking": "low"}
    )
    region = CaptureRegion(0, 0, 100, 100, 100, 100, 1.0)
    frame = DesktopFrame(1, b"j", region, 0.0, thumb_luma=b"")
    assert await default_vision_grounder("Play", frame) is None
    assert runs == 1


class _QuickRaw:
    """Raw driver that records calls and advertises the post-action wait opt-out."""

    def __init__(
        self,
        *,
        supported: bool = True,
        active: bool = True,
        errors: dict[str, str] | None = None,
    ) -> None:
        self.supported = supported
        self.active = active
        self.errors = errors or {}
        self.tools: list[tuple[str, dict[str, Any]]] = []
        self.typed: list[str] = []

    def list_tools_json(self) -> str:
        import json

        props = {"post_action_wait": {}} if self.supported else {}
        return json.dumps(
            {
                "tools": [
                    {"name": n, "inputSchema": {"properties": props}}
                    for n in ("click", "press_key")
                ]
            }
        )

    async def call_tool(self, name: str, payload: str) -> Any:
        import json

        self.tools.append((name, json.loads(payload)))
        data = (
            {"apps": [{"pid": 1, "active": self.active}]} if name == "list_apps" else {}
        )
        error = self.errors.get(name)
        return SimpleNamespace(
            is_error=error is not None,
            text=error or "",
            error_code=error,
            structured_json=json.dumps(data),
            action=None,
        )

    async def click(self, _inp: Any) -> Any:
        self.typed.append("click")
        return SimpleNamespace(is_error=False)

    async def press_key(self, _inp: Any) -> Any:
        self.typed.append("press_key")
        return SimpleNamespace(is_error=False)


class _QuickCD:
    ActionTarget = SimpleNamespace(
        DESKTOP=lambda _d: "desktop", WINDOW=lambda **kw: ("window", kw)
    )
    ClickButton = SimpleNamespace(LEFT="left", RIGHT="right", MIDDLE="middle")
    ClickPosition = SimpleNamespace(
        ELEMENT=lambda t: ("element", t), COORDINATES=lambda x, y: ("xy", x, y)
    )
    InputDeliveryMode = SimpleNamespace(BACKGROUND="bg", FOREGROUND="fg")
    PressKeyInput = staticmethod(lambda **kw: kw)
    ClickInput = staticmethod(lambda **kw: kw)


def _quick_driver(monkeypatch: pytest.MonkeyPatch, raw: _QuickRaw) -> CuaDesktopDriver:
    from suzent.desktop.driver import WindowSummary

    driver = CuaDesktopDriver(raw_driver=raw)
    driver._cursor_initialized = True
    driver._cua_window_spaces[(1, 2)] = (0.0, 0.0, 400.0, 400.0, 400, 400)
    window = WindowSummary(1, 2, "Calculator", "Calculator", 0, 0, 400, 400)

    async def _windows(**_kw: Any) -> list[Any]:
        return [window]

    async def _clamp(px: int, py: int, **_kw: Any) -> tuple[int, int, bool]:
        return px, py, True

    monkeypatch.setattr(driver, "list_windows", _windows)
    monkeypatch.setattr(driver, "_clamp_virtual_point", _clamp)
    monkeypatch.setattr(driver, "_load_cua_module", lambda: _QuickCD)
    return driver


@pytest.mark.parametrize("supported", [True, False])
async def test_skip_wait_is_used_only_where_the_driver_advertises_it(
    monkeypatch: pytest.MonkeyPatch, supported: bool
) -> None:
    raw = _QuickRaw(supported=supported)
    driver = _quick_driver(monkeypatch, raw)
    await driver.click_phys_point(
        10, 10, window_target=(1, 2), element_token="t:1", skip_wait=True
    )
    quick = [(n, p["post_action_wait"]) for n, p in raw.tools]
    if supported:
        assert quick == [("click", "none")]
        assert raw.typed == []
    else:
        assert quick == []
        assert raw.typed == ["click"]


async def test_stale_token_on_a_quick_click_falls_back_to_the_point(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = _QuickRaw(errors={"click": "stale_element_token"})
    driver = _quick_driver(monkeypatch, raw)
    out = await driver.click_phys_point(
        10, 10, window_target=(1, 2), element_token="t:1", skip_wait=True
    )
    assert out.startswith("ok:")
    assert raw.typed == ["click"]


@pytest.mark.parametrize(
    ("platform", "active", "raises"),
    [("darwin", True, False), ("darwin", False, True), ("linux", True, True)],
)
async def test_key_press_refocuses_unless_the_app_is_verified_in_front(
    monkeypatch: pytest.MonkeyPatch, platform: str, active: bool, raises: bool
) -> None:
    """A top window is not enough: keys go to the active app, which can be another one."""
    raw = _QuickRaw(active=active)
    driver = _quick_driver(monkeypatch, raw)
    monkeypatch.setattr("suzent.desktop.driver.sys.platform", platform)
    window = await driver.find_window(None)
    await driver.press_combo("7", win=window)
    assert ("bring_to_front" in [n for n, _ in raw.tools]) is raises


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ('click @"7"', 'click @"8"', True),
        ("press 7", "press 8", False),
        ('click @"7"', 'click @"7"', False),
        ('click @"New"', 'type "hello"', False),
        ('click @"New"', "press 7", False),
        ('click @"7"', "click 500 500", False),
        ("click 500 500", 'click @"7"', False),
        ('double @"7"', 'click @"8"', False),
        ('click @"7"', None, False),
    ],
)
def test_wait_is_skipped_only_between_steps_that_cannot_misfire(
    first: str, second: str | None, expected: bool
) -> None:
    from suzent.desktop.session import _can_skip_wait_before, parse_command_line

    def _parse(line: str) -> Any:
        return parse_command_line(line, allow_raw_coords=True)

    following = _parse(second) if second else None
    assert _can_skip_wait_before(_parse(first), following) is expected


class _QuickSessionDriver:
    """Shows ``Summary`` only after ``appears_after`` observations that follow a click."""

    def __init__(self, appears_after: int = 0) -> None:
        self.appears_after = appears_after
        self.reads_after_click = 0
        self.clicks: list[tuple[str, bool]] = []
        self.on_click: Any = None

    async def can_skip_action_wait(self, _tool: str) -> bool:
        return True

    async def find_window(self, query: str | None = None, **_kw: Any) -> None:
        return None

    async def observe(
        self, store: ElementStore, *, include_screenshot: bool = True, **_kw: Any
    ) -> tuple[DesktopFrame | None, ElementTable]:
        region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
        if self.clicks:
            self.reads_after_click += 1
        labels = ["Details"]
        if self.clicks and self.reads_after_click > self.appears_after:
            labels.append("Summary")
        seq = store.next_seq()
        elements = {
            i: TrackedElement(
                num=i,
                token=f"t:{i}",
                role="button",
                label=label,
                value="",
                phys_rect=(100.0 * i, 100.0, 50.0, 20.0),
                pid=1,
                window_id=2,
                snapshot_id=f"s-{seq}",
                actions=("press",),
                is_password=False,
                in_web_content=False,
                enabled=True,
                norm_center=(100 * i + 25, 110),
            )
            for i, label in enumerate(labels, 1)
        }
        table = ElementTable(f"s-{seq}", seq, 1, 2, "App", "App", region, elements)
        store.update(frame=None, table=table)
        return None, table

    async def click_element(
        self, el: TrackedElement, *, skip_wait: bool = False, **_kw: Any
    ) -> str:
        self.clicks.append((el.label, skip_wait))
        if self.on_click is not None:
            self.on_click()
        return f"ok: clicked {el.label}"


def _quick_session(driver: _QuickSessionDriver) -> tuple[DesktopSession, list[str]]:
    session = DesktopSession(
        "quick-steps",
        driver=driver,  # type: ignore[arg-type]
        permission_mode_resolver=lambda _c: PermissionMode.FULL_ACCESS,
    )
    vision: list[str] = []

    async def _resolve(target: str, **_kw: Any) -> None:
        vision.append(target)

    session.resolver.resolve = _resolve  # type: ignore[method-assign]
    return session, vision


async def test_quick_click_waits_for_a_control_that_appears_late() -> None:
    driver = _QuickSessionDriver(appears_after=2)
    session, vision = _quick_session(driver)
    out = await session.execute_lines(['click @"Details"', 'click @"Summary"'])
    assert out.startswith("ok:"), out
    assert driver.clicks == [("Details", True), ("Summary", False)]
    assert vision == []


async def test_abort_after_a_quick_click_stops_the_remaining_steps() -> None:
    driver = _QuickSessionDriver(appears_after=1000)
    session, vision = _quick_session(driver)
    driver.on_click = lambda: session.request_abort("Stopped by user")
    out = await session.execute_lines(['click @"Details"', 'click @"Summary"'])
    assert "stopped: Stopped by user" in out
    assert [label for label, _ in driver.clicks] == ["Details"]
    assert vision == []


def test_bare_number_prefers_the_control_with_that_label() -> None:
    """``@"7"`` on a keypad is the 7 key, while ``#7`` stays the seventh control."""
    from suzent.desktop.resolver import match_element_table

    region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
    elements = {
        num: TrackedElement(
            num=num,
            token=f"t:{num}",
            pid=1,
            window_id=2,
            snapshot_id="s",
            role="button",
            label=label,
            value="",
            actions=("press",),
            is_password=False,
            in_web_content=False,
            enabled=True,
            phys_rect=(100.0 * num, 100.0, 50.0, 20.0),
            norm_center=(100 * num, 100),
        )
        for num, label in ((6, "7"), (7, "8"), (9, "Multiply"))
    }
    table = ElementTable("s", 1, 1, 2, "Calculator", "Calculator", region, elements)

    def _label(target: str) -> str | None:
        hit = match_element_table(target, table)
        return hit[0].label if hit else None

    assert _label("7") == "7"
    assert _label("#7") == "8"
    assert _label("9") == "Multiply"
    assert _label("5") is None


class _DialogDriver:
    """An app whose "Details" button brings up a dialog; both windows have "Apply"."""

    _last_click_foregrounded = False

    def __init__(self, *, opens_after: int = 0, takes_focus: bool = True) -> None:
        self.open_ids = [1]
        self.pending: int | None = None
        self.opens_after = opens_after
        self.takes_focus = takes_focus
        self.click_error: Exception | None = None
        self.clicks: list[tuple[int, str]] = []
        self.typed: list[str] = []

    def _window(self, wid: int) -> Any:
        from suzent.desktop.driver import WindowSummary

        title = "Main" if wid == 1 else "Dialog"
        return WindowSummary(7, wid, "App", title, 0, 0, 500, 400)

    async def list_windows(self, **_kw: Any) -> list[Any]:
        if self.pending is not None:
            self.pending -= 1
            if self.pending < 0:
                self.pending = None
                self.open_ids.insert(0, 2)
        return [self._window(wid) for wid in self.open_ids]

    async def find_opened_window(
        self, pid: int, known_ids: Any, windows: Any = None
    ) -> Any:
        windows = await self.list_windows() if windows is None else windows
        opened = [w for w in windows if w.window_id not in known_ids]
        return opened[0] if opened and self.takes_focus and pid == 7 else None

    async def find_window(
        self, query: str | None = None, *, window_id: int | None = None, **_kw: Any
    ) -> Any:
        ids = [w for w in self.open_ids if window_id is None or w == window_id]
        return self._window(ids[0]) if ids else None

    async def observe(
        self, store: ElementStore, *, window_id: int | None = None, **_kw: Any
    ) -> tuple[None, ElementTable | None]:
        wid = window_id or self.open_ids[0]
        if wid not in self.open_ids:
            return None, None
        region = CaptureRegion(0, 0, 1000, 1000, 1000, 1000, 1.0)
        seq = store.next_seq()
        labels = ["Details", "Apply"] if wid == 1 else ["OK", "Apply"]
        elements = {
            i: TrackedElement(
                num=i,
                token=f"t:{i}",
                role="button",
                label=label,
                value="",
                phys_rect=(100.0 * i, 100.0, 50.0, 20.0),
                pid=7,
                window_id=wid,
                snapshot_id=f"s-{seq}",
                actions=("press",),
                is_password=False,
                in_web_content=False,
                enabled=True,
                norm_center=(100 * i + 25, 110),
            )
            for i, label in enumerate(labels, 1)
        }
        title = self._window(wid).title
        table = ElementTable(f"s-{seq}", seq, 7, wid, "App", title, region, elements)
        store.update(frame=None, table=table)
        return None, table

    async def click_element(self, el: TrackedElement, **_kw: Any) -> str:
        self.clicks.append((el.window_id, el.label))
        if el.label == "Details":
            self.pending = self.opens_after
        if el.label == "OK":
            self.open_ids.remove(2)
        if self.click_error is not None:
            raise self.click_error
        return f"ok: clicked {el.label}"

    async def inspect_focused_control(self, **_kw: Any) -> Any:
        return SimpleNamespace(role="textfield", label="Name", is_password=False)

    async def bring_to_front(self, win: Any) -> Any:
        self.open_ids.sort(key=lambda wid: wid != win.window_id)
        return win

    async def type_text(self, text: str, **_kw: Any) -> str:
        self.typed.append(text)
        return "ok: typed text"


async def _dialog_session(driver: _DialogDriver) -> DesktopSession:
    session, _ = _quick_session(driver)  # type: ignore[arg-type]
    await session.observe_for_planner(app="App")
    return session


async def test_click_that_opens_a_dialog_shows_it_and_returns_when_it_closes() -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)

    out = await session.execute_lines(['click @"Details"'], observe_after=True)
    assert "NEW_WINDOW" in out and "NO_CHANGE" not in out
    assert "window_id=2" in out and '"OK"' in out

    out = await session.execute_lines(['click @"OK"'], observe_after=True)
    assert "WINDOW_CLOSED" in out and '"Details"' in out
    await session.execute_lines(['click @"Apply"'], observe_after=True)
    assert driver.clicks == [(1, "Details"), (2, "OK"), (1, "Apply")]


@pytest.mark.parametrize("line", ['click @"Apply"', 'type "hello"', "press enter"])
async def test_steps_planned_before_a_dialog_opened_are_not_sent(line: str) -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)
    out = await session.execute_lines(['click @"Details"', line], observe_after=True)
    assert driver.clicks == [(1, "Details")] and driver.typed == []
    assert "NOT_SENT" in out and "hello" not in out
    assert not out.startswith("completed [")


async def test_dialog_that_opens_after_the_batch_holds_back_the_next_one() -> None:
    driver = _DialogDriver(opens_after=1000)
    session = await _dialog_session(driver)
    await session.execute_lines(['click @"Details"'], observe_after=True)
    driver.pending = 0
    out = await session.execute_lines(['click @"Apply"'], observe_after=True)
    assert driver.clicks == [(1, "Details")]
    assert "NOT_SENT" in out and "window_id=2" in out
    await session.execute_lines(['click @"Apply"'], observe_after=True)
    assert driver.clicks[-1] == (2, "Apply")


async def test_suggestion_list_does_not_take_over_the_batch() -> None:
    driver = _DialogDriver(takes_focus=False)
    session = await _dialog_session(driver)
    out = await session.execute_lines(
        ['click @"Details"', 'click @"Apply"'], observe_after=True
    )
    assert driver.clicks == [(1, "Details"), (1, "Apply")]
    assert "NEW_WINDOW" not in out and "NOT_SENT" not in out


async def test_click_reported_failed_because_it_opened_an_alert_counts_as_done() -> (
    None
):
    driver = _DialogDriver()
    driver.click_error = RuntimeError("AXUIElementPerformAction returned -25204")
    session = await _dialog_session(driver)
    out = await session.execute_lines(['click @"Details"'], observe_after=True)
    assert out.startswith("ok:") and "NEW_WINDOW" in out

    driver = _DialogDriver(takes_focus=False)
    driver.click_error = RuntimeError("AXUIElementPerformAction returned -25204")
    session = await _dialog_session(driver)
    out = await session.execute_lines(['click @"Details"'], observe_after=True)
    assert "error:" in out


async def test_post_action_capture_follows_a_dialog() -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)
    await session.execute_lines(['click @"Details"'])
    _frame, table, text = await session.capture_post_action_state(settle_s=0)
    assert table is not None and table.window_id == 2
    assert "NEW_WINDOW" in text


async def test_keys_wait_for_the_dialog_that_the_click_before_them_opens() -> None:
    driver = _DialogDriver(opens_after=4)
    session = await _dialog_session(driver)
    out = await session.execute_lines(
        ['click @"Details"', 'type "hello"', "press enter"], observe_after=True
    )
    assert driver.typed == []
    assert "NEW_WINDOW" in out and "NOT_SENT" in out


async def test_dialog_that_fades_out_returns_to_its_parent() -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)
    await session.execute_lines(['click @"Details"'], observe_after=True)

    async def _fading(*_a: Any, **_kw: Any) -> tuple[None, None]:
        """The dialog is still listed but no longer has any controls."""
        driver.open_ids.remove(2)
        driver.observe = observe  # type: ignore[method-assign]
        return None, None

    observe, click = driver.observe, driver.click_element

    async def _close(el: TrackedElement, **kw: Any) -> str:
        out = await click(el, **kw)
        driver.open_ids.insert(0, 2)
        driver.observe = _fading  # type: ignore[method-assign]
        return out

    driver.click_element = _close  # type: ignore[method-assign]
    out = await session.execute_lines(['click @"OK"'], observe_after=True)
    assert "WINDOW_CLOSED" in out and '"Details"' in out


def test_wait_for_control_syntax() -> None:
    from suzent.desktop.session import parse_command_line

    cmd = parse_command_line('wait @"Save"')
    assert (cmd.verb, cmd.target, cmd.wait_ms) == ("wait", "Save", 3000)
    assert parse_command_line('wait for @"Save" 800ms').wait_ms == 800
    assert parse_command_line('wait @"Save" 99999').wait_ms == 10_000
    assert parse_command_line("wait 300").target is None
    for bad in ("wait #3", 'wait @"Save" soon'):
        with pytest.raises(ValueError):
            parse_command_line(bad)


async def test_wait_for_control_carries_the_batch_into_the_dialog() -> None:
    driver = _DialogDriver(opens_after=4)
    session = await _dialog_session(driver)
    out = await session.execute_lines(
        ['click @"Details"', 'wait @"OK"', 'type "hello"', 'click @"OK"'],
        app="App",
        observe_after=True,
    )
    assert driver.clicks == [(1, "Details"), (2, "OK")] and driver.typed == ["hello"]
    assert "NOT_SENT" not in out and "WINDOW_CLOSED" in out


async def test_wait_for_control_can_start_the_next_batch() -> None:
    driver = _DialogDriver(opens_after=1000)
    session = await _dialog_session(driver)
    await session.execute_lines(['click @"Details"'], observe_after=True)
    driver.pending = 0
    out = await session.execute_lines(['wait @"OK"', 'click @"OK"'], observe_after=True)
    assert driver.clicks == [(1, "Details"), (2, "OK")] and "NOT_SENT" not in out


async def test_wait_for_control_as_last_step_reports_the_new_window() -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)
    out = await session.execute_lines(
        ['click @"Details"', 'wait @"OK"'], observe_after=True
    )
    assert out.startswith("ok:") and "window_id=2" in out and "NO_CHANGE" not in out


async def test_wait_for_control_that_never_appears_holds_back_the_rest() -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)
    out = await session.execute_lines(
        ['click @"Details"', 'wait @"Upload" 50', 'click @"OK"', 'type "hello"'],
        observe_after=True,
    )
    assert driver.clicks == [(1, "Details")] and driver.typed == []
    assert "NOT_FOUND" in out and "NOT_SENT" in out and "hello" not in out
    assert "window_id=2" in out and '"OK"' in out


async def test_wait_for_control_stops_when_interrupted() -> None:
    driver = _DialogDriver()
    session = await _dialog_session(driver)
    task = asyncio.create_task(
        session.execute_lines(['wait @"Upload" 9000', 'click @"Apply"'])
    )
    await asyncio.sleep(0.05)
    session.request_abort("Interrupted by user")
    assert "stopped" in await asyncio.wait_for(task, timeout=2)
    assert driver.clicks == []


async def test_find_window_lists_every_window_only_when_not_on_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.desktop.driver import CuaDesktopDriver, WindowSummary

    on_screen = [
        WindowSummary(1, 10, "Notes", "Budget", 0, 0, 500, 400),
        WindowSummary(2, 20, "Mail", "Inbox", 0, 0, 500, 400),
    ]
    elsewhere = WindowSummary(3, 30, "Budget", "Plan", 0, 0, 500, 400, minimized=True)
    full_lists = 0
    driver = CuaDesktopDriver()

    async def _list(*, include_minimized: bool = False, **_kw: Any) -> list[Any]:
        nonlocal full_lists
        full_lists += include_minimized
        return [*on_screen, elsewhere] if include_minimized else on_screen

    monkeypatch.setattr(driver, "list_windows", _list)
    assert await driver.find_window(None, window_id=20) is on_screen[1]
    assert await driver.find_window("Mail") is on_screen[1]
    assert full_lists == 0
    # An exact app name still beats another app's title.
    assert await driver.find_window("Budget") is elsewhere
    assert await driver.find_window(None, window_id=30) is elsewhere
    assert full_lists == 2
