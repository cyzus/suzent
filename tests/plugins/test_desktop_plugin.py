"""Desktop plugin tests: manifest, opt-in enablement, approval policy, and DesktopTool actions."""

from __future__ import annotations

import importlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from suzent.desktop import (
    CaptureRegion,
    CuaDesktopDriver,
    DesktopFrame,
    DesktopSession,
    DesktopUnavailableError,
    ElementTable,
    TrackedElement,
    WindowSummary,
)
from suzent.permissions.models import PermissionMode
from suzent.plugins.manager import PluginManager
from suzent.plugins.manifest import PluginManifest
from suzent.tools.base import ToolErrorCode

REPO = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO / "plugins" / "desktop"


def _import_plugin() -> None:
    name = "suzent_plugin_desktop"
    if name in sys.modules:
        return
    spec = importlib.util.spec_from_file_location(
        name, PLUGIN_DIR / "__init__.py", submodule_search_locations=[str(PLUGIN_DIR)]
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)


_import_plugin()
tool_mod = importlib.import_module("suzent_plugin_desktop.tool")
DesktopTool = tool_mod.DesktopTool


def _make_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 200), (20, 40, 80)).save(buf, format="JPEG")
    return buf.getvalue()


class _FakeDriver(CuaDesktopDriver):
    def __init__(self) -> None:
        super().__init__(raw_driver=object())
        self.clicked: list[tuple[int, int]] = []
        self.typed: list[str] = []

    async def list_windows(
        self, *, include_minimized: bool = False, exclude_suzent: bool = False
    ) -> list[WindowSummary]:
        return [
            WindowSummary(
                pid=4200,
                window_id=9001,
                app_name="cloudmusic.exe",
                title="网易云音乐",
                x=100,
                y=80,
                width=1200,
                height=800,
            )
        ]

    async def find_window(
        self,
        query: str | None = None,
        *,
        window_id: int | None = None,
        include_minimized: bool = True,
        exclude_suzent: bool = False,
    ) -> WindowSummary | None:
        wins = await self.list_windows()
        return wins[0]

    async def observe(
        self,
        store,
        *,
        app: str | None = None,
        window_id: int | None = None,
        full_desktop_frame: bool = False,
        include_screenshot: bool = True,
        exclude_suzent_when_unscoped: bool = True,
    ):
        region = CaptureRegion(100, 80, 1200, 800, 1200, 800, 2.0)
        seq = store.next_seq()
        frame = (
            DesktopFrame(
                seq=seq,
                jpeg=_make_jpeg_bytes(),
                region=region,
                captured_at=1.0,
                window_pid=4200,
                window_id=9001,
                app_name="cloudmusic.exe",
                window_title="网易云音乐",
            )
            if include_screenshot
            else None
        )
        el_search = TrackedElement(
            num=1,
            token="tok-search",
            pid=4200,
            window_id=9001,
            snapshot_id="s1",
            role="textfield",
            label="搜索音乐",
            value="",
            actions=("click", "set_value"),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(300.0, 110.0, 240.0, 36.0),
            norm_center=(267, 60),
        )
        el_pwd = TrackedElement(
            num=2,
            token="tok-pwd",
            pid=4200,
            window_id=9001,
            snapshot_id="s1",
            role="textfield",
            label="登录密码",
            value="",
            actions=("click",),
            is_password=True,
            in_web_content=True,
            enabled=True,
            phys_rect=(300.0, 200.0, 240.0, 36.0),
            norm_center=(267, 173),
        )
        table = ElementTable(
            snapshot_id="s1",
            frame_seq=seq,
            pid=4200,
            window_id=9001,
            app_name="cloudmusic.exe",
            window_title="网易云音乐",
            region=region,
            elements={1: el_search, 2: el_pwd},
        )
        store.update(frame=frame, table=table)
        return frame, table

    async def click_element(
        self, el: TrackedElement, *, count: int = 1, button: str = "left"
    ) -> str:
        self.clicked.append((el.num, count))
        return f"ok: clicked #{el.num} ({el.describe()})"

    async def type_text(
        self, text: str, *, element: TrackedElement | None = None
    ) -> str:
        self.typed.append(text)
        return "ok: typed text"

    async def press_combo(self, combo: str, *, win=None) -> str:
        return f"ok: pressed {combo}"

    async def inspect_focused_control(self, *, win=None):
        from suzent.desktop.driver import FocusedControlInfo

        return FocusedControlInfo(
            role="searchfield", label="搜索音乐", is_password=False
        )


@pytest.fixture(autouse=True)
def _reset_sessions() -> None:
    tool_mod.reset_desktop_sessions()


def test_desktop_manifest_uses_desktop_extra_and_stays_opt_in() -> None:
    manifest = PluginManifest.from_file(PLUGIN_DIR / "plugin.yaml")
    assert manifest.id == "desktop"
    assert manifest.default_enabled is False
    assert manifest.extras == ["desktop"]
    assert manifest.binaries == []


def test_desktop_plugin_stays_off_until_enabled(tmp_path: Path) -> None:
    manager = PluginManager(
        plugin_dirs=[],
        builtin_dirs=[PLUGIN_DIR.parent],
        state_file=tmp_path / "plugins.json",
        entry_point_group=None,
    )
    record = manager.discover()["desktop"]
    assert record.enabled is False


def test_enabled_desktop_plugin_registers_the_tool_and_skill(tmp_path: Path) -> None:
    state_path = tmp_path / "plugins.json"
    state_path.write_text(
        json.dumps({"version": 1, "plugins": {"desktop": {"enabled": True}}}),
        encoding="utf-8",
    )
    manager = PluginManager(
        plugin_dirs=[],
        builtin_dirs=[PLUGIN_DIR.parent],
        state_file=state_path,
        entry_point_group=None,
    )
    manager.load()
    record = next(item for item in manager.records() if item.id == "desktop")
    assert [cls.tool_name for cls in record.tool_classes] == ["desktop"]
    skill_dirs = [
        path for plugin_id, path in manager.skill_dirs() if plugin_id == "desktop"
    ]
    assert (skill_dirs[0] / "suzent-desktop" / "SKILL.md").is_file()


def test_desktop_reads_are_read_only_and_act_requires_approval() -> None:
    assert DesktopTool.is_readonly_call({"action": "observe"}) is True
    assert (
        DesktopTool.is_readonly_call({"action": "observe", "screenshot_path": ""})
        is True
    )
    assert (
        DesktopTool.is_readonly_call(
            {"action": "observe", "screenshot_path": "shot.jpg"}
        )
        is False
    )
    assert DesktopTool.is_readonly_call({"action": "windows"}) is True
    assert DesktopTool.is_readonly_call({"action": "find", "target": "搜索"}) is True
    assert (
        DesktopTool.is_readonly_call({"action": "act", "lines": ["press enter"]})
        is False
    )

    assert (
        DesktopTool.remember_as(
            {"action": "observe", "screenshot_path": "shot.jpg"}
        ).match
        is None
    )
    remember = DesktopTool.remember_as({"action": "act", "lines": ["press enter"]})
    assert remember.label == "desktop act"
    assert remember.match == {"action": "act"}


def test_desktop_validates_invalid_calls_before_approval() -> None:
    for verb in ("wait_change", "wait_stable"):
        wait = f"{verb} 0 0 500 500 1000"
        for lines in ([wait], ["click 20 30", wait]):
            assert (
                DesktopTool.invalid_call_reason({"action": "act", "lines": lines})
                is None
            )
        assert (
            DesktopTool.invalid_call_reason(
                {"action": "act", "lines": [wait, "click 20 30"]}
            )
            is not None
        )
    assert DesktopTool.invalid_call_reason({"action": "bogus"}) is not None
    assert DesktopTool.invalid_call_reason({"action": "find"}) is not None
    assert DesktopTool.invalid_call_reason({"action": "act"}) is not None
    assert (
        DesktopTool.invalid_call_reason({"action": "act", "lines": ["unknown_verb x"]})
        is not None
    )
    assert (
        DesktopTool.invalid_call_reason(
            {"action": "act", "lines": ["click #1", 'type "周杰伦"', "press enter"]}
        )
        is None
    )


@pytest.mark.asyncio
async def test_desktop_tool_observe_find_and_act_batch(tmp_path: Path) -> None:
    fake_driver = _FakeDriver()
    session = DesktopSession(
        "chat-1",
        driver=fake_driver,
        permission_mode_resolver=lambda _cid: PermissionMode.FULL_ACCESS,
    )
    tool_mod._SESSIONS["chat-1"] = session

    tool = DesktopTool()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(chat_id="chat-1", custom_workspace=str(tmp_path))
    )

    obs = await tool.forward(
        ctx, action="observe", app="网易云音乐", screenshot_path="shot.jpg"
    )
    assert obs.success is True
    assert '#1 textfield "搜索音乐" @267,60' in obs.message
    assert (tmp_path / "shot.jpg").is_file()

    fnd = await tool.forward(ctx, action="find", target="搜索音乐", app="网易云音乐")
    assert fnd.success is True
    assert "#1" in fnd.message

    act = await tool.forward(
        ctx,
        action="act",
        app="网易云音乐",
        lines=["click #1", 'type "周杰伦"', "press enter"],
        observe_after=True,
    )
    assert act.success is True
    assert fake_driver.clicked == [(1, 1)]
    assert fake_driver.typed == ["周杰伦"]
    assert "Elements (#N" in act.message

    denied = await tool.forward(
        ctx,
        action="act",
        app="网易云音乐",
        lines=["click #2"],
    )
    assert denied.success is False
    assert denied.error_code == ToolErrorCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_desktop_tool_reports_missing_driver_cleanly() -> None:
    class _UnavailableDriver(CuaDesktopDriver):
        async def list_windows(self, **_kw):
            raise DesktopUnavailableError("cua-driver missing")

    tool_mod._SESSIONS["chat-missing"] = DesktopSession(
        "chat-missing", driver=_UnavailableDriver(raw_driver=object())
    )
    tool = DesktopTool()
    ctx = SimpleNamespace(deps=SimpleNamespace(chat_id="chat-missing"))
    res = await tool.forward(ctx, action="windows")
    assert res.success is False
    assert res.error_code == ToolErrorCode.EXECUTION_FAILED
    assert "cua-driver missing" in res.message


@pytest.mark.asyncio
async def test_desktop_tool_connects_planner_approval_for_risky_labels_while_keeping_tier0() -> (
    None
):
    class _RiskyDriver(_FakeDriver):
        async def observe(self, store, **_kw):
            region = CaptureRegion(100, 80, 1200, 800, 1200, 800, 2.0)
            seq = store.next_seq()
            el_send = TrackedElement(
                num=1,
                token="tok-send",
                pid=4200,
                window_id=9001,
                snapshot_id="s-risky",
                role="button",
                label="Send Message",
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(400.0, 300.0, 120.0, 36.0),
                norm_center=(383, 298),
            )
            table = ElementTable(
                snapshot_id="s-risky",
                frame_seq=seq,
                pid=4200,
                window_id=9001,
                app_name="Mail",
                window_title="Compose",
                region=region,
                elements={1: el_send},
            )
            frame = DesktopFrame(
                seq=seq, jpeg=_make_jpeg_bytes(), region=region, captured_at=1.0
            )
            store.update(frame=frame, table=table)
            return frame, table

    async def _always_deny_decide(*_args, **_kwargs):
        return None

    fake_driver = _RiskyDriver()
    tool_mod._SESSIONS["chat-risky"] = DesktopSession(
        "chat-risky",
        driver=fake_driver,
        decide_fn=_always_deny_decide,
    )
    tool = DesktopTool()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-risky",
            permission_mode="default",
            tool_approval_policy={},
        )
    )

    await tool.forward(ctx, action="observe", app="Mail")

    # Planner tool execution reached after PermissionEngine approval must succeed for "Send Message"
    # rather than dead-ending in voice-only confirmation_required!
    ok_send = await tool.forward(
        ctx,
        action="act",
        app="Mail",
        lines=['click @"Send Message"'],
        observe_after=False,
    )
    assert ok_send.success is True
    assert fake_driver.clicked == [(1, 1)]

    # Tier 0 hard blocks (secret text, shell launch) and read-only modes remain enforced!
    secret_res = await tool.forward(
        ctx,
        action="act",
        app="Mail",
        lines=['type "sk-abcdefghijklmnopqrstuvwxyz123456"'],
        observe_after=False,
    )
    assert secret_res.success is False
    assert secret_res.error_code == ToolErrorCode.PERMISSION_DENIED

    readonly_ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-risky",
            permission_mode="plan",
            tool_approval_policy={},
        )
    )
    plan_res = await tool.forward(
        readonly_ctx,
        action="act",
        app="Mail",
        lines=['click @"Send Message"'],
        observe_after=False,
    )
    assert plan_res.success is False
    assert plan_res.error_code == ToolErrorCode.PERMISSION_DENIED

    # Saving an observation screenshot is a file mutation and must be denied in strict_readonly mode
    # without overwriting existing files!
    existing = Path(__file__).resolve().parent / "_tmp_readonly_guard.txt"
    try:
        existing.write_text("do-not-overwrite", encoding="utf-8")
        strict_ctx = SimpleNamespace(
            deps=SimpleNamespace(
                chat_id="chat-risky",
                permission_mode="strict_readonly",
                tool_approval_policy={},
            )
        )
        shot_deny = await tool.forward(
            strict_ctx,
            action="observe",
            app="Mail",
            screenshot_path=str(existing),
        )
        assert shot_deny.success is False
        assert shot_deny.error_code == ToolErrorCode.PERMISSION_DENIED
        assert existing.read_text(encoding="utf-8") == "do-not-overwrite"
    finally:
        existing.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_desktop_tool_honors_explicit_window_id_for_act_and_find(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import suzent.desktop.session as sess_mod

    fg_wid = {"id": 101}
    monkeypatch.setattr(
        sess_mod, "_is_win32_hwnd_foreground", lambda wid: wid == fg_wid["id"]
    )

    windows = {
        101: WindowSummary(10, 101, "msedge.exe", "Tab A", 0, 0, 800, 600),
        202: WindowSummary(10, 202, "msedge.exe", "Tab B", 1000, 0, 800, 600),
        666: WindowSummary(
            99, 666, "powershell.exe", "Windows PowerShell", 0, 600, 800, 600
        ),
    }

    class _MultiWindowDriver:
        def __init__(self) -> None:
            self.typed_on_fg: list[tuple[int, str]] = []
            self.grid_clicks: list[tuple[int, int, tuple[int, int] | None]] = []

        async def find_window(self, query=None, *, window_id=None, **_kw):
            if window_id is not None:
                return windows.get(window_id)
            if not query:
                return windows.get(fg_wid["id"])
            q = query.lower()
            for w in windows.values():
                if q in w.app_name.lower() or q in w.title.lower():
                    return w
            return None

        async def bring_to_front(self, win):
            fg_wid["id"] = win.window_id
            return win

        async def observe(self, store, *, window_id=None, **_kw):
            wid = window_id if window_id in windows else 101
            w = windows[wid]
            region = CaptureRegion(
                float(w.x),
                float(w.y),
                float(w.width),
                float(w.height),
                int(w.width),
                int(w.height),
                1.0,
            )
            seq = store.next_seq()
            label = "Button A" if wid == 101 else "Submit B"
            el = TrackedElement(
                num=1,
                token=f"tok-{wid}",
                pid=w.pid,
                window_id=wid,
                snapshot_id=f"s-{wid}-{seq}",
                role="button",
                label=label,
                value="",
                actions=("click",),
                is_password=False,
                in_web_content=True,
                enabled=True,
                phys_rect=(float(w.x + 100), float(w.y + 100), 80.0, 30.0),
                norm_center=(175, 191),
            )
            table = ElementTable(
                snapshot_id=f"s-{wid}-{seq}",
                frame_seq=seq,
                pid=w.pid,
                window_id=wid,
                app_name=w.app_name,
                window_title=w.title,
                region=region,
                elements={1: el},
            )
            frame = DesktopFrame(
                seq=seq,
                jpeg=_make_jpeg_bytes(),
                region=region,
                captured_at=sess_mod.time.monotonic(),
            )
            store.update(frame=frame, table=table)
            return frame, table

        async def type_text(self, text: str, **_kw) -> str:
            self.typed_on_fg.append((fg_wid["id"], text))
            return f"ok: typed {len(text)} chars"

        async def inspect_focused_control(self, *, win=None):
            from suzent.desktop.driver import FocusedControlInfo

            return FocusedControlInfo(
                role="textfield", label="Notes input", is_password=False
            )

        async def click_element(self, el: TrackedElement, **_kw) -> str:
            return f"ok: clicked {el.window_id}:{el.label}"

        async def click_phys_point(
            self, x: int, y: int, *, window_target=None, **_kw
        ) -> str:
            self.grid_clicks.append((x, y, window_target))
            return f"ok: clicked ({x},{y})"

    drv = _MultiWindowDriver()
    tool_mod._SESSIONS["chat-wid"] = DesktopSession("chat-wid", driver=drv)
    tool = DesktopTool()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-wid",
            permission_mode="full_access",
            tool_approval_policy={},
        )
    )

    # 1. Observe Window A (101)
    obs_a = await tool.forward(ctx, action="observe", window_id=101)
    assert obs_a.success is True
    assert obs_a.metadata["window_id"] == 101

    # 2. Act with explicit window_id=202 must NOT reuse Window A's #1 ref!
    stale_ref = await tool.forward(
        ctx,
        action="act",
        window_id=202,
        lines=["click #1"],
        observe_after=False,
    )
    assert stale_ref.success is False
    assert stale_ref.error_code == ToolErrorCode.NOT_FOUND

    # 3. Act with explicit window_id=202 focuses and types into Window B (202), NOT Window A (101)!
    fg_wid["id"] = 101
    act_type = await tool.forward(
        ctx,
        action="act",
        window_id=202,
        lines=['type "hello B"'],
        observe_after=False,
    )
    assert act_type.success is True
    assert drv.typed_on_fg == [(202, "hello B")]

    # 4. Raw grid coordinates with explicit window_id=202 map into Window B's region (x=1000..1800)
    await tool.forward(ctx, action="observe", window_id=101)
    act_grid = await tool.forward(
        ctx,
        action="act",
        window_id=202,
        lines=["click 500,500"],
        observe_after=False,
    )
    assert act_grid.success is True
    assert drv.grid_clicks == [(1400, 300, (10, 202))]

    # 5. Find with explicit window_id=202 searches Window B after observing Window A
    await tool.forward(ctx, action="observe", window_id=101)
    found_b = await tool.forward(
        ctx,
        action="find",
        target="Submit B",
        window_id=202,
    )
    assert found_b.success is True
    assert "Submit B" in found_b.message

    # 6. Conflicting app + window_id or shell window_id are rejected cleanly
    conflict = await tool.forward(
        ctx,
        action="act",
        app="Notepad",
        window_id=202,
        lines=['type "oops"'],
        observe_after=False,
    )
    assert conflict.success is False
    assert conflict.error_code == ToolErrorCode.NOT_FOUND

    shell_deny = await tool.forward(
        ctx,
        action="act",
        window_id=666,
        lines=['type "whoami"'],
        observe_after=False,
    )
    assert shell_deny.success is False
    assert shell_deny.error_code == ToolErrorCode.PERMISSION_DENIED


def test_cua_prompt_budgets_and_rule_ownership() -> None:
    """Keep CUA prompts concise, single-sourced, and free of forced skill-load round-trips."""
    import typing

    from suzent.voice.realtime import FRONT_DESK_INSTRUCTIONS, build_front_desk_agent

    guidance = DesktopTool.session_guidance or ""
    assert len(guidance) < 340, len(guidance)
    assert "suzent-desktop" not in guidance
    assert "lines=[" not in guidance

    hints = typing.get_type_hints(DesktopTool.forward, include_extras=True)
    lines_meta = getattr(hints["lines"], "__metadata__", ())
    lines_desc = " ".join(getattr(m, "description", "") or "" for m in lines_meta)
    all_verbs = (
        "open",
        "focus",
        "click",
        "double",
        "right",
        "hover",
        "drag",
        "type",
        "press",
        "scroll",
        "wait",
    )
    for verb in all_verbs:
        assert verb in lines_desc, f"Missing verb '{verb}' in DesktopTool.lines schema"

    router = SimpleNamespace(
        chat_id="budget-check",
        delegate=lambda req: req,
        cancel_task=lambda: "cancelled",
    )
    sess = DesktopSession("budget-check", driver=_FakeDriver())
    ag = build_front_desk_agent(router, desktop=sess, desktop_enabled=lambda: True)  # type: ignore[arg-type]
    tool_docs = "\n".join(
        (t.description or "") for t in ag._function_toolset.tools.values()
    )
    act_doc = ag._function_toolset.tools["desktop_act"].description or ""
    for verb in all_verbs:
        assert verb in act_doc, f"Missing verb '{verb}' in desktop_act tool schema"

    assert len(FRONT_DESK_INSTRUCTIONS) < 2600, len(FRONT_DESK_INSTRUCTIONS)
    assert len(FRONT_DESK_INSTRUCTIONS) + len(tool_docs) < 4000, (
        len(FRONT_DESK_INSTRUCTIONS),
        len(tool_docs),
    )


@pytest.mark.asyncio
async def test_desktop_tool_observe_returns_multimodal_binary_content_only_for_vision_run_context(
    monkeypatch,
) -> None:
    """Fix 5: observe attaches BinaryContent(image/jpeg) inside ToolReturn for vision-capable RunContext models."""
    import suzent.core.model_registry as reg_mod
    from pydantic_ai import BinaryContent, RunContext, RunUsage, ToolReturn
    from pydantic_ai.models.test import TestModel

    from suzent.tools.base import ToolResult

    fake_driver = _FakeDriver()
    tool_mod._SESSIONS["chat-vis"] = DesktopSession(
        "chat-vis",
        driver=fake_driver,
        permission_mode_resolver=lambda _cid: PermissionMode.FULL_ACCESS,
    )
    tool = DesktopTool()

    vision_models = {"gemini/gemini-2.5-pro", "gpt-4o"}

    class _FakeRegistry:
        def supports_vision(self, model_id: str) -> bool:
            return model_id in vision_models

    monkeypatch.setattr(reg_mod, "get_model_registry", lambda: _FakeRegistry())

    # 1. Direct SimpleNamespace context (unit test harness) continues receiving plain ToolResult.
    ns_ctx = SimpleNamespace(
        deps=SimpleNamespace(chat_id="chat-vis", model_id="gemini/gemini-2.5-pro")
    )
    ns_res = await tool.forward(ns_ctx, action="observe", app="网易云音乐")
    assert isinstance(ns_res, ToolResult)
    assert ns_res.success is True

    # 2. Real RunContext with a vision-capable deps.model_id returns ToolReturn + BinaryContent(image/jpeg)!
    vis_ctx = RunContext(
        deps=SimpleNamespace(chat_id="chat-vis", model_id="gemini/gemini-2.5-pro"),
        model=TestModel(),
        usage=RunUsage(),
    )
    vis_ret = await tool.forward(vis_ctx, action="observe", app="网易云音乐")
    assert isinstance(vis_ret, ToolReturn)
    assert isinstance(vis_ret.return_value, ToolResult)
    assert vis_ret.return_value.success is True
    assert vis_ret.return_value.metadata["window_id"] == 9001
    assert vis_ret.content is not None and len(vis_ret.content) == 1
    part = vis_ret.content[0]
    assert isinstance(part, BinaryContent)
    assert part.media_type == "image/jpeg"
    assert part.data == _make_jpeg_bytes()

    # 3. Fallback to ctx.model.model_name when deps.model_id is None also attaches BinaryContent if vision-capable.
    fallback_ctx = RunContext(
        deps=SimpleNamespace(chat_id="chat-vis", model_id=None),
        model=SimpleNamespace(model_name="gpt-4o"),  # type: ignore[arg-type]
        usage=RunUsage(),
    )
    fb_ret = await tool.forward(fallback_ctx, action="observe", app="网易云音乐")
    assert isinstance(fb_ret, ToolReturn)

    # 4. Real RunContext with a text-only model returns plain ToolResult (no image sent to non-vision model).
    txt_ctx = RunContext(
        deps=SimpleNamespace(chat_id="chat-vis", model_id="deepseek/deepseek-reasoner"),
        model=TestModel(),
        usage=RunUsage(),
    )
    txt_res = await tool.forward(txt_ctx, action="observe", app="网易云音乐")
    assert isinstance(txt_res, ToolResult)
    assert txt_res.success is True
