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
