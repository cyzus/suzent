import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import async_playwright
from starlette.applications import Starlette
from starlette.datastructures import URL
from starlette.responses import HTMLResponse
from starlette.routing import Route
from starlette.websockets import WebSocketDisconnect

from suzent.routes import browser_routes
from suzent.tools.browser import tool as tool_module
from suzent.tools.browser.config import BrowserSettings
from suzent.tools.browser.extension import bridge as bridge_module
from suzent.tools.browser.extension import session as session_module
from suzent.tools.browser.overlay import (
    OVERLAY_DESTROY_SCRIPT,
    OVERLAY_SHOW_SCRIPT,
    build_action_event,
    is_sensitive_field,
)
from suzent.tools.browser.snapshot import SNAPSHOT_SCRIPT
from suzent.tools.browser.tool import BrowserSessionManager, BrowsingTool


def test_sensitive_fields_are_masked_in_action_events() -> None:
    assert is_sensitive_field({"type": "password", "label": "Account"})
    assert is_sensitive_field({"type": "text", "name": "totp_code", "label": "Code"})
    assert is_sensitive_field({"type": "text", "autocomplete": "cc-number"})
    assert is_sensitive_field({"type": "text", "label": "API Key"})
    assert is_sensitive_field({"type": "text", "label": "登录密码"})
    assert not is_sensitive_field({"type": "text", "name": "q", "label": "Search"})

    secret_ev = build_action_event(
        "fill",
        ref="@g1e2",
        item={"tag": "input", "type": "password", "label": "Password"},
        value="hunter2-super-secret",
        step_index=2,
        step_total=3,
    )
    assert secret_ev["sensitive"] is True
    assert secret_ev["value"] == "••••••"
    assert "hunter2" not in secret_ev["summary"]
    assert secret_ev["step"] == "2/3"

    press_char_ev = build_action_event(
        "press",
        ref="@g1e2",
        item={"tag": "input", "type": "password", "label": "Password"},
        value="7",
    )
    assert press_char_ev["sensitive"] is True
    assert press_char_ev["value"] == "••••••"
    assert "7" not in press_char_ev["summary"]

    press_enter_ev = build_action_event(
        "press",
        ref="@g1e2",
        item={"tag": "input", "type": "password", "label": "Password"},
        value="Enter",
    )
    assert press_enter_ev["sensitive"] is False
    assert press_enter_ev["value"] == "Enter"

    normal_ev = build_action_event(
        "fill",
        ref="@g1e1",
        item={"tag": "input", "type": "email", "label": "Email"},
        value="ada@example.com",
    )
    assert normal_ev["sensitive"] is False
    assert '"ada@example.com"' in normal_ev["summary"]
    assert normal_ev["step"] is None

    scroll_ev = build_action_event("scroll", dx=0, dy=-320)
    assert scroll_ev["value"] == "↑ 320px"
    assert "SCROLL · ↑ 320px" == scroll_ev["summary"]


async def test_events_only_websocket_receives_actions_without_starting_screencast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = BrowserSessionManager(BrowserSettings(connection_mode="extension"))
    connection = bridge_module.ExtensionBridge()
    extension = session_module.BridgeSession(connection)
    extension.start_streaming = AsyncMock()
    monkeypatch.setattr(
        browser_routes.BrowserSessionManager, "get_instance", lambda: manager
    )
    monkeypatch.setattr(browser_routes, "extension_session", extension)
    monkeypatch.setattr(
        browser_routes.BrowserSettings,
        "load",
        lambda: BrowserSettings(connection_mode="extension"),
    )

    websocket = AsyncMock()
    websocket.client = SimpleNamespace(host="127.0.0.1")
    websocket.url = URL("ws://127.0.0.1:25314/ws/browser?mode=extension&stream=0")
    websocket.headers = {"origin": "suzent://app"}
    websocket.query_params = {"mode": "extension", "stream": "0"}

    connected = asyncio.Event()
    release = asyncio.Event()

    async def receive_json() -> dict:
        connected.set()
        await release.wait()
        raise WebSocketDisconnect()

    websocket.receive_json.side_effect = receive_json

    task = asyncio.create_task(browser_routes.browser_websocket_endpoint(websocket))
    await asyncio.wait_for(connected.wait(), timeout=2)

    assert websocket in extension.event_clients
    assert websocket not in extension.clients
    extension.start_streaming.assert_not_awaited()

    event = build_action_event("click", ref="@g1e0", item={"label": "Submit"})
    extension.actions.emit(event)
    await asyncio.sleep(0.05)
    websocket.send_json.assert_awaited_once_with(event)

    release.set()
    await task
    assert websocket not in extension.event_clients


async def test_batch_paces_only_when_observer_is_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    original_sleep = asyncio.sleep

    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)
        await original_sleep(0)

    monkeypatch.setattr(tool_module.asyncio, "sleep", record_sleep)
    monkeypatch.setattr(tool_module, "OBSERVE_DELAY", 0)

    manager = BrowserSessionManager(BrowserSettings(headless=True))
    tool = BrowsingTool()
    tool.session_mgr = manager

    recorded_steps: list[tuple[int, int] | None] = []

    async def fake_run(
        command: str, arguments: list[str] | None = None, site: str | None = None
    ):
        if command != "snapshot":
            recorded_steps.append(tool._batch_step)
        return tool_module.ToolResult.success_result("ok")

    monkeypatch.setattr(tool, "_run", fake_run)

    # Headless without preview clients: zero batch pacing sleeps
    await tool._execute("batch", ["fill @g1e0 Ada", "click @g1e1"])
    assert recorded_steps == [(1, 2), (2, 2)]
    assert tool_module.BATCH_STEP_DELAY not in sleeps

    # With a live preview client watching: paces between steps
    sleeps.clear()
    recorded_steps.clear()
    manager._websockets.append(AsyncMock())
    await tool._execute("batch", ["fill @g1e0 Ada", "click @g1e1"])
    assert recorded_steps == [(1, 2), (2, 2)]
    assert sleeps.count(tool_module.BATCH_STEP_DELAY) == 1


async def test_overlay_respects_strict_csp_trusted_types_hit_testing_and_snapshot() -> (
    None
):
    import socket
    import uvicorn

    strict_app = Starlette(
        routes=[
            Route(
                "/strict",
                lambda _: HTMLResponse(
                    "<!doctype html><html><head><title>Strict CSP</title></head>"
                    '<body><label for="pw">Password</label>'
                    '<input id="pw" type="password" />'
                    '<button id="go">Confirm Order</button></body></html>',
                    headers={
                        "Content-Security-Policy": (
                            "default-src 'none'; style-src 'none'; "
                            "require-trusted-types-for 'script'"
                        )
                    },
                ),
            )
        ]
    )

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(strict_app, log_level="error", lifespan="off")
    )
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with async_playwright() as pw:
            try:
                browser = await pw.chromium.launch(headless=True)
            except PlaywrightError as exc:
                if "Executable doesn't exist" in str(exc):
                    pytest.skip("Playwright Chromium is not installed")
                raise
            try:
                page = await browser.new_page(viewport={"width": 960, "height": 640})
                await page.goto(f"http://127.0.0.1:{port}/strict")

                pw_handle = await page.query_selector("#pw")
                btn_handle = await page.query_selector("#go")
                assert pw_handle is not None and btn_handle is not None

                # Trigger overlay on a password field even if caller forgot sensitive=True
                raw_event = {
                    "type": "action",
                    "command": "fill",
                    "tag": "FILL",
                    "ref": "@g1e0",
                    "target": "Password",
                    "value": '"leaked-secret"',
                    "summary": 'FILL · "Password" · "leaked-secret"',
                    "step": "1/2",
                }
                ok = await pw_handle.evaluate(OVERLAY_SHOW_SCRIPT, raw_event)
                assert ok is True

                # Mounted on <html> (outside <body>), closed shadow root, pointer-events: none
                dom_check = await page.evaluate(
                    """() => {
                        const host = document.querySelector('[data-suzent-overlay]');
                        const btn = document.getElementById('go');
                        const r = btn.getBoundingClientRect();
                        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                        const ov = globalThis.__suzentOverlay;
                        const frameRect = ov?.frame?.getBoundingClientRect();
                        const hudRect = ov?.hud?.getBoundingClientRect();
                        return {
                            exists: Boolean(host),
                            parentTag: host?.parentElement?.tagName,
                            inBody: document.body.contains(host),
                            shadowRootOpen: host?.shadowRoot !== null,
                            pointerEvents: host ? getComputedStyle(host).pointerEvents : null,
                            ariaHidden: host?.getAttribute('aria-hidden'),
                            hitId: hit?.id,
                            hudMasked: ov?.hudText?.textContent,
                            frameVisible: Boolean(frameRect && frameRect.width >= 900 && frameRect.height >= 600),
                            hudInViewport: Boolean(
                                hudRect &&
                                hudRect.width > 50 &&
                                hudRect.right <= window.innerWidth &&
                                hudRect.bottom <= window.innerHeight &&
                                hudRect.left > 0 &&
                                hudRect.top > 0
                            ),
                        };
                    }"""
                )
                assert dom_check["exists"] is True
                assert dom_check["parentTag"] == "HTML"
                assert dom_check["inBody"] is False
                assert dom_check["shadowRootOpen"] is False
                assert dom_check["pointerEvents"] == "none"
                assert dom_check["ariaHidden"] == "true"
                assert dom_check["hitId"] == "go"
                assert "leaked-secret" not in dom_check["hudMasked"]
                assert "REDACTED" in dom_check["hudMasked"]
                assert dom_check["frameVisible"] is True
                assert dom_check["hudInViewport"] is True

                # Trigger click animation & verify SNAPSHOT_SCRIPT ignores overlay completely
                click_event = build_action_event(
                    "click",
                    ref="@g1e1",
                    item={"tag": "button", "label": "Confirm Order"},
                    step_index=2,
                    step_total=2,
                )
                await btn_handle.evaluate(OVERLAY_SHOW_SCRIPT, click_event)
                snap = await page.evaluate(
                    f"({SNAPSHOT_SCRIPT})({{offset: 0, limit: 50, interactiveOnly: false}}).data"
                )
                assert len(snap["items"]) == 2
                assert "SUZENT" not in snap["text"]
                assert "CLICK" not in snap["text"]

                # Follow click immediately with scroll: cursor & trail hide instead of sticking
                scroll_ev = build_action_event("scroll", dx=0, dy=400)
                await page.evaluate(
                    f"(payload) => ({OVERLAY_SHOW_SCRIPT})(null, payload)", scroll_ev
                )
                after_scroll = await page.evaluate(
                    """() => ({
                        cursorOpacity: globalThis.__suzentOverlay.cursor.style.opacity,
                        trailOpacity: globalThis.__suzentOverlay.trailSvg.style.opacity,
                        scrollOpacity: globalThis.__suzentOverlay.scrollPill.style.opacity,
                    })"""
                )
                assert after_scroll == {
                    "cursorOpacity": "0",
                    "trailOpacity": "0",
                    "scrollOpacity": "1",
                }

                # Follow scroll immediately with click: scrollPill hides and cursor interpolates mid-glide
                glide_check = await page.evaluate(
                    f"""() => {{
                        globalThis.__suzentOverlay.lastX = 100;
                        globalThis.__suzentOverlay.lastY = 100;
                        ({OVERLAY_SHOW_SCRIPT})(null, {{
                            type: 'action',
                            command: 'click_coords',
                            tag: 'CLICK',
                            summary: 'CLICK · (500, 400)',
                            x: 500,
                            y: 400,
                        }});
                        const anims = globalThis.__suzentOverlay.cursor.getAnimations();
                        if (anims.length > 0) anims[0].currentTime = 35;
                        const matrix = getComputedStyle(globalThis.__suzentOverlay.cursor).transform;
                        return {{
                            scrollOpacity: globalThis.__suzentOverlay.scrollPill.style.opacity,
                            animCount: anims.length,
                            matrix,
                        }};
                    }}"""
                )
                assert glide_check["scrollOpacity"] == "0"
                assert glide_check["animCount"] == 1
                # At t=35ms of 130ms glide from (100,100) to (500,400), computed transform is mid-flight, not teleported to destination
                assert "498.5" not in glide_check["matrix"]
                assert "500" not in glide_check["matrix"]

                # Clean up overlay completely
                await page.evaluate(OVERLAY_DESTROY_SCRIPT)
                assert await page.evaluate(
                    "document.querySelector('[data-suzent-overlay]') === null"
                )
            finally:
                await browser.close()
    finally:
        server.should_exit = True
        await serving
        listener.close()


async def test_live_dom_id_and_autocomplete_mask_broadcast_before_emit() -> None:
    # 1. Managed BrowserSessionManager with <input type="text" id="otp" autocomplete="one-time-code">
    manager = BrowserSessionManager(BrowserSettings(headless=True))
    try:
        await manager.ensure_session()
    except PlaywrightError as exc:
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Playwright Chromium is not installed")
        raise
    try:
        await manager._page.set_content(
            '<input type="text" id="otp" autocomplete="one-time-code" aria-label="Code">'
        )
        snap = await manager.get_snapshot()
        assert snap.success
        ref = next(iter(manager._selector_map))
        res = await manager.interact("fill", ref, "984512")
        assert res.success
        assert "984512" not in res.model_dump_json()
        assert manager._actions.last_action is not None
        assert manager._actions.last_action["sensitive"] is True
        assert manager._actions.last_action["value"] == "••••••"
        assert "984512" not in manager._actions.last_action["summary"]

        # Automatic post-action snapshot must not overwrite last_action
        tool = BrowsingTool()
        tool.session_mgr = manager
        await tool._run("snapshot", [])
        assert manager._actions.last_action["command"] == "fill"
    finally:
        await manager.close_session()

    # 2. Bridged BridgeSession with live state containing autocomplete="one-time-code"
    connection = bridge_module.ExtensionBridge()
    connection.socket = AsyncMock()
    bridged = session_module.BridgeSession(connection)
    bridged.connection_generation = connection.generation
    bridged.selected = "tab-1"
    bridged.world = 7
    bridged.refs["@g0e0"] = (
        0,
        {"tag": "input", "type": "text", "name": None, "href": None, "label": "Code"},
    )

    async def fake_cdp(method: str, **params):
        if method == "Runtime.evaluate":
            expr = params.get("expression", "")
            if "scrollIntoView" in expr:
                return {
                    "result": {
                        "value": {
                            "x": 50,
                            "y": 30,
                            "state": {
                                "connected": True,
                                "tag": "input",
                                "type": "text",
                                "dom_type": "text",
                                "id": "otp",
                                "autocomplete": "one-time-code",
                                "placeholder": None,
                                "label": "Code",
                            },
                            "rect": {"x": 10, "y": 15, "width": 80, "height": 30},
                        }
                    }
                }
            return {"result": {"value": True}}
        return {}

    bridged.cdp = AsyncMock(side_effect=fake_cdp)
    out = await bridged.execute(
        tool_module.BrowserCommand(command="fill", arguments=["@g0e0", "984512"])
    )
    assert out.success
    assert "984512" not in out.model_dump_json()
    assert bridged.actions.last_action is not None
    assert bridged.actions.last_action["sensitive"] is True
    assert bridged.actions.last_action["value"] == "••••••"
    assert "984512" not in bridged.actions.last_action["summary"]
