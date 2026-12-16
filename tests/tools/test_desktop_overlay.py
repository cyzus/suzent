"""Unit tests for backend desktop CUA overlay dispatch, redaction, and fallback."""

from __future__ import annotations

import asyncio
import functools
import importlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.testclient import TestClient

from suzent.plugins.binaries import PluginBinary
from suzent.plugins.manifest import PluginManifest
from suzent.tools.browser import desktop as browser_desktop
from suzent.tools.desktop_overlay import (
    build_overlay_event,
    desktop_overlay_connected,
    emit_desktop_overlay,
    fire_desktop_overlay,
    redact_overlay_text,
)

REPO = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO / "plugins" / "desktop"


def _load_desktop_plugin():
    name = "suzent_plugin_desktop"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name,
            PLUGIN_DIR / "__init__.py",
            submodule_search_locations=[str(PLUGIN_DIR)],
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        assert spec.loader is not None
        spec.loader.exec_module(module)
    return (
        importlib.import_module("suzent_plugin_desktop.catalog"),
        importlib.import_module("suzent_plugin_desktop.overlay"),
        importlib.import_module("suzent_plugin_desktop.runner"),
        importlib.import_module("suzent_plugin_desktop.tool").DesktopTool,
    )


catalog, plugin_overlay, runner, DesktopTool = _load_desktop_plugin()
SPEC = PluginManifest.from_file(PLUGIN_DIR / "plugin.yaml").binaries[0]


@pytest.fixture(autouse=True)
def _isolated_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browser_desktop, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(
        browser_desktop, "desktop_bridge", browser_desktop.DesktopBridge()
    )
    monkeypatch.setattr("suzent.config.paths.DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(runner, "_binary", PluginBinary("desktop", SPEC))
    plugin_overlay.ref_tracker.clear()
    runner.reset_binary_cache()


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(deps=SimpleNamespace(sandbox_enabled=False))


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
    # Browser bridge socket must remain untouched on transient overlay send timeout.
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
                    label="@e5 Submit",
                    count=2,
                )
            )
            assert delivered is True
            frame = socket.receive_json()
            assert frame["type"] == "overlay"
            assert frame["event"]["kind"] == "double_click"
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

    # Minimized Windows -32000 sentinel bounds are stripped automatically.
    ev = build_overlay_event(
        "click",
        bounds={"x": -32000, "y": -32000, "width": 300, "height": 50},
        label="Minimized",
    )
    assert "bounds" not in ev
    assert "x" not in ev


@pytest.mark.asyncio
async def test_desktop_plugin_emits_overlay_from_snapshot_cache_and_redacts_secure_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict] = []

    async def capture_notify(payload: dict, *, timeout: float = 0.15) -> bool:
        sent.append(payload)
        return True

    bridge = browser_desktop.desktop_bridge
    bridge.socket = SimpleNamespace()  # type: ignore[assignment]
    monkeypatch.setattr(bridge, "notify_overlay", capture_notify)

    cli_calls: list[list[str]] = []

    async def fake_run(
        _binary: str, argv: list[str], *, timeout: float
    ) -> tuple[int, str, str]:
        cli_calls.append(argv)
        if argv == ["version"]:
            return (
                0,
                json.dumps(
                    {"ok": True, "command": "version", "data": {"version": "1.2.0"}}
                ),
                "",
            )
        if argv[0] == "snapshot":
            return (
                0,
                json.dumps(
                    {
                        "ok": True,
                        "command": "snapshot",
                        "data": {
                            "app": "LoginApp",
                            "complete": True,
                            "snapshot_id": "s100",
                            "tree": {
                                "role": "window",
                                "children": [
                                    {
                                        "ref_id": "@s100:e1",
                                        "role": "textfield",
                                        "name": "Account",
                                        "states": ["secure"],
                                        "bounds": {
                                            "x": 200,
                                            "y": 150,
                                            "width": 240,
                                            "height": 36,
                                        },
                                    },
                                    {
                                        "ref_id": "@s100:e2",
                                        "role": "button",
                                        "name": "Sign In",
                                        "bounds": {
                                            "x": 200,
                                            "y": 210,
                                            "width": 120,
                                            "height": 40,
                                        },
                                    },
                                ],
                            },
                        },
                    }
                ),
                "",
            )
        return (
            0,
            json.dumps(
                {
                    "ok": True,
                    "command": argv[0],
                    "data": {
                        "disposition": {
                            "delivery": "delivered_verified",
                            "retry": "unsafe",
                        }
                    },
                }
            ),
            "",
        )

    monkeypatch.setattr(runner, "resolve_binary", lambda: "/usr/bin/agent-desktop")
    monkeypatch.setattr(runner, "run_cli", fake_run)

    tool = DesktopTool()
    await tool.forward(
        _ctx(),
        "snapshot",
        catalog.DesktopOptions(app="LoginApp", include_bounds=True),
    )
    assert sent == []

    # Typing into a `secure` field uses cached bounds without calling `get --property bounds`
    # and redacts the secret value automatically.
    await tool.forward(
        _ctx(),
        "type",
        catalog.DesktopOptions(ref="@s100:e1", text="TopSecretPassword!"),
    )
    assert len(sent) == 1
    assert sent[0]["kind"] == "type"
    assert sent[0]["redacted"] is True
    assert sent[0]["text"] == "[REDACTED]"
    assert sent[0]["x"] == 320.0
    assert sent[0]["y"] == 168.0
    assert not any(call[0] == "get" for call in cli_calls)

    await tool.forward(_ctx(), "click", catalog.DesktopOptions(ref="@s100:e2"))
    assert len(sent) == 2
    assert sent[1]["kind"] == "click"
    assert sent[1]["bounds"] == {"x": 200.0, "y": 210.0, "width": 120.0, "height": 40.0}
    assert "@e2 Sign In" in sent[1]["label"]


@pytest.mark.asyncio
async def test_desktop_plugin_resolves_live_bounds_when_connected_and_degrades_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict] = []

    async def capture_notify(payload: dict, *, timeout: float = 0.15) -> bool:
        sent.append(payload)
        return True

    bridge = browser_desktop.desktop_bridge
    bridge.socket = SimpleNamespace()  # type: ignore[assignment]
    monkeypatch.setattr(bridge, "notify_overlay", capture_notify)

    async def fake_run(
        _binary: str, argv: list[str], *, timeout: float
    ) -> tuple[int, str, str]:
        if argv == ["version"]:
            return (
                0,
                json.dumps(
                    {"ok": True, "command": "version", "data": {"version": "1.2.0"}}
                ),
                "",
            )
        if argv[:2] == ["get", "@s200:e9"]:
            return (
                0,
                json.dumps(
                    {
                        "ok": True,
                        "command": "get",
                        "data": {
                            "property": "bounds",
                            "ref": "@s200:e9",
                            "live": True,
                            "value": {"x": 500, "y": 400, "width": 80, "height": 30},
                        },
                    }
                ),
                "",
            )
        return (
            0,
            json.dumps({"ok": True, "command": argv[0], "data": {}}),
            "",
        )

    monkeypatch.setattr(runner, "resolve_binary", lambda: "/usr/bin/agent-desktop")
    monkeypatch.setattr(runner, "run_cli", fake_run)

    tool = DesktopTool()
    res = await tool.forward(_ctx(), "click", catalog.DesktopOptions(ref="@s200:e9"))
    assert res.success is True
    assert len(sent) == 1
    assert sent[0]["x"] == 540.0
    assert sent[0]["y"] == 415.0

    await tool.forward(
        _ctx(), "press", catalog.DesktopOptions(combo="ctrl+s", app="Notepad")
    )
    assert sent[-1]["kind"] == "key"
    assert sent[-1]["combo"] == "ctrl+s"

    await tool.forward(
        _ctx(),
        "drag",
        catalog.DesktopOptions(from_xy="100,120", to_xy="360,420", duration_ms=400),
    )
    assert sent[-1]["kind"] == "drag"
    assert sent[-1]["fromX"] == 100.0
    assert sent[-1]["x"] == 360.0

    await tool.forward(
        _ctx(),
        "mouse-wheel",
        catalog.DesktopOptions(x=300, y=300, dx=0, dy=120),
    )
    assert sent[-1]["kind"] == "scroll"
    assert sent[-1]["direction"] == "down"


@pytest.mark.asyncio
async def test_evicted_or_unobserved_type_refs_retrieve_states_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict] = []

    async def capture_notify(payload: dict, *, timeout: float = 0.15) -> bool:
        sent.append(payload)
        return True

    bridge = browser_desktop.desktop_bridge
    bridge.socket = SimpleNamespace()  # type: ignore[assignment]
    monkeypatch.setattr(bridge, "notify_overlay", capture_notify)

    async def fake_run(
        _binary: str, argv: list[str], *, timeout: float
    ) -> tuple[int, str, str]:
        if argv == ["version"]:
            return (
                0,
                json.dumps(
                    {"ok": True, "command": "version", "data": {"version": "1.2.0"}}
                ),
                "",
            )
        if argv[0] == "batch":
            entries = json.loads(argv[1])
            ref_id = entries[0]["args"]["ref_id"]
            if ref_id == "@s300:e1":
                # Evicted secure password field: live batch read recovers states=['secure']
                return (
                    0,
                    json.dumps(
                        {
                            "ok": True,
                            "command": "batch",
                            "data": {
                                "results": [
                                    {
                                        "ok": True,
                                        "command": "get",
                                        "data": {
                                            "property": "bounds",
                                            "ref": ref_id,
                                            "value": {
                                                "x": 100,
                                                "y": 100,
                                                "width": 160,
                                                "height": 32,
                                            },
                                        },
                                    },
                                    {
                                        "ok": True,
                                        "command": "get",
                                        "data": {
                                            "property": "states",
                                            "ref": ref_id,
                                            "value": ["secure"],
                                        },
                                    },
                                ]
                            },
                        }
                    ),
                    "",
                )
            if ref_id == "@s300:e2":
                # Live metadata read fails completely -> must fail closed and redact!
                raise runner.DesktopTimeout("timed out reading metadata")
            if ref_id == "@s300:e3":
                # Evicted ordinary non-secure field -> verified safe to display preview
                return (
                    0,
                    json.dumps(
                        {
                            "ok": True,
                            "command": "batch",
                            "data": {
                                "results": [
                                    {
                                        "ok": True,
                                        "command": "get",
                                        "data": {
                                            "property": "bounds",
                                            "ref": ref_id,
                                            "value": {
                                                "x": 100,
                                                "y": 200,
                                                "width": 160,
                                                "height": 32,
                                            },
                                        },
                                    },
                                    {
                                        "ok": True,
                                        "command": "get",
                                        "data": {
                                            "property": "states",
                                            "ref": ref_id,
                                            "value": ["focused"],
                                        },
                                    },
                                    {
                                        "ok": True,
                                        "command": "get",
                                        "data": {
                                            "property": "role",
                                            "ref": ref_id,
                                            "value": "textfield",
                                        },
                                    },
                                    {
                                        "ok": True,
                                        "command": "get",
                                        "data": {
                                            "property": "title",
                                            "ref": ref_id,
                                            "value": "Project Name",
                                        },
                                    },
                                ]
                            },
                        }
                    ),
                    "",
                )
        return (
            0,
            json.dumps({"ok": True, "command": argv[0], "data": {}}),
            "",
        )

    monkeypatch.setattr(runner, "resolve_binary", lambda: "/usr/bin/agent-desktop")
    monkeypatch.setattr(runner, "run_cli", fake_run)

    tool = DesktopTool()
    await tool.forward(
        _ctx(), "type", catalog.DesktopOptions(ref="@s300:e1", text="hunter2")
    )
    assert sent[0]["redacted"] is True
    assert sent[0]["text"] == "[REDACTED]"

    await tool.forward(
        _ctx(), "set-value", catalog.DesktopOptions(ref="@s300:e2", value="hunter2")
    )
    assert sent[1]["redacted"] is True
    assert sent[1]["text"] == "[REDACTED]"

    await tool.forward(
        _ctx(), "type", catalog.DesktopOptions(ref="@s300:e3", text="suzent-demo")
    )
    assert sent[2].get("redacted") is not True
    assert sent[2]["text"] == "suzent-demo"
    assert "@e3 Project Name" in sent[2]["label"]
