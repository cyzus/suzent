import asyncio
import json
import os
from contextlib import nullcontext

from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.websockets import WebSocket
from suzent.logger import get_logger
from suzent.tools.browser.config import BrowserPreferences, BrowserSettings
from suzent.tools.browser.detection import available_browsers
from suzent.tools.browser.tool import BrowserSessionManager
from suzent.tools.browser.extension.session import session as extension_session
from suzent.tools.browser.extension.bridge import bridge
from suzent.tools.browser.extension.routes import local_setup_request
from suzent.tools.browser.desktop import (
    desktop_bridge,
    desktop_session,
    effective_mode,
)

logger = get_logger(__name__)


async def browser_status_endpoint(request: Request) -> JSONResponse:
    if not local_setup_request(request) or (
        request.method == "POST"
        and request.headers.get("x-suzent-browser-setup") != "1"
    ):
        return JSONResponse({"error": "Use the local Suzent app"}, status_code=403)
    settings = await asyncio.to_thread(BrowserSettings.load)
    manager = BrowserSessionManager.get_instance()
    mode = effective_mode(settings.connection_mode)
    result = {
        "mode": mode,
        "browser": settings.channel,
        "connected": False,
        "selected": False,
        "title": None,
    }
    try:
        if mode in {"extension", "desktop"}:
            connection = bridge if mode == "extension" else desktop_bridge
            result["connected"] = connection.socket is not None
            if connection.socket:
                result.update(await connection.request("status"))
            if request.method == "POST":
                await connection.request("focus")
        else:
            async with manager._action_lock:
                page = manager._page
                if (
                    effective_mode(manager.settings.connection_mode) == mode
                    and page
                    and not page.is_closed()
                ):
                    result.update(
                        connected=True, selected=True, title=await page.title()
                    )
                    if request.method == "POST":
                        await page.bring_to_front()
                elif request.method == "POST":
                    raise ValueError("No browser tab is selected")
        return JSONResponse(result)
    except Exception:
        return JSONResponse({"error": "Browser tab unavailable"}, status_code=409)


async def browser_preview_tab_endpoint(request: Request) -> JSONResponse:
    if (
        not local_setup_request(request)
        or request.headers.get("x-suzent-browser-setup") != "1"
    ):
        return JSONResponse({"error": "Use the local Suzent app"}, status_code=403)
    settings = await asyncio.to_thread(BrowserSettings.load)
    if settings.connection_mode != "extension" or bridge.socket is None:
        return JSONResponse({"error": "Browser extension unavailable"}, status_code=409)
    try:
        async with extension_session.lock:
            tabs = await bridge.request("tabs")
            tab = next((tab for tab in tabs if tab.get("selected")), None)
            if tab is None:
                tab = next((tab for tab in tabs if tab.get("focused")), None)
            if tab is None:
                tab = next((tab for tab in tabs if tab.get("active")), None)
            if tab is None:
                return JSONResponse(
                    {"error": "No browser tab available"}, status_code=409
                )
            if not tab.get("selected"):
                result = await bridge.request("select", id=tab["id"])
                tab_id = result["id"]
            else:
                tab_id = tab["id"]
            await extension_session.activate_selected_tab(tab_id)
            status = await bridge.request("status")
        return JSONResponse({"mode": "extension", "connected": True, **status})
    except Exception:
        return JSONResponse({"error": "Browser tab unavailable"}, status_code=409)


async def configure_desktop_browser() -> None:
    """Tell the app's browser whether to keep sign-ins; it closes its tabs."""
    if desktop_bridge.socket is None:
        return
    settings = await asyncio.to_thread(BrowserSettings.load)
    async with desktop_session.lock:
        try:
            await desktop_bridge.request(
                "configure", persistent=settings.desktop_persistent
            )
        except (ValueError, RuntimeError):
            logger.warning("Could not update the built-in browser's sign-in setting")
        await desktop_session.reset()


async def browser_settings_endpoint(request: Request) -> JSONResponse:
    try:
        if request.method == "POST":
            if (
                not local_setup_request(request)
                or request.headers.get("x-suzent-browser-setup") != "1"
            ):
                return JSONResponse(
                    {"error": "Use the local Suzent app"}, status_code=403
                )
            preferences = BrowserPreferences.model_validate(await request.json())
            if "connection_mode" in preferences.model_fields_set:
                manager = BrowserSessionManager.get_instance()
                async with manager._action_lock:
                    previous = await asyncio.to_thread(BrowserSettings.load)
                    await asyncio.to_thread(preferences.save_changes)
                    effective = await asyncio.to_thread(BrowserSettings.load)
                    if effective.connection_mode != "extension":
                        await extension_session.close()
                    if effective.connection_mode != "desktop":
                        await desktop_session.close()
                    if (
                        manager._playwright
                        and manager.settings.connection_mode
                        != effective.connection_mode
                    ):
                        await manager.close_session()
                    if previous.connection_mode != effective.connection_mode:
                        clients = (
                            list(manager._websockets)
                            + list(getattr(manager, "_event_websockets", []))
                            + list(extension_session.clients)
                            + list(getattr(extension_session, "event_clients", []))
                            + list(desktop_session.clients)
                            + list(getattr(desktop_session, "event_clients", []))
                        )
                        for client in clients:
                            await manager.remove_client(client)
                            await extension_session.remove_client(client)
                            await desktop_session.remove_client(client)
                            try:
                                await asyncio.wait_for(
                                    client.close(code=1000), timeout=1
                                )
                            except (RuntimeError, OSError, TimeoutError):
                                pass
            else:
                await asyncio.to_thread(preferences.save_changes)
            if "desktop_persistent" in preferences.model_fields_set:
                await configure_desktop_browser()
        settings = await asyncio.to_thread(BrowserSettings.load)
        return JSONResponse(
            {
                "settings": settings.model_dump(
                    include=set(BrowserPreferences.model_fields)
                ),
                "environment_overrides": [
                    field
                    for field in BrowserPreferences.model_fields
                    if f"SUZENT_BROWSER_{field.upper()}" in os.environ
                ],
                "available_browsers": await asyncio.to_thread(available_browsers),
            }
        )
    except (ValidationError, json.JSONDecodeError):
        return JSONResponse({"error": "Invalid browser settings"}, status_code=400)
    except OSError:
        logger.warning("Could not read or save browser settings")
        return JSONResponse(
            {"error": "Could not read or save browser settings"}, status_code=500
        )


async def browser_websocket_endpoint(websocket: WebSocket):
    # Browser WebSocket requests bypass CORS; loopback alone is not a UI identity.
    if not local_setup_request(websocket):
        await websocket.close(code=1008)
        return
    session_mgr = BrowserSessionManager.get_instance()

    close_code = 1000
    try:
        async with session_mgr._action_lock:
            mode = effective_mode(
                (await asyncio.to_thread(BrowserSettings.load)).connection_mode
            )
            if websocket.query_params.get("mode") != mode:
                close_code = 1008
                return
            events_only = websocket.query_params.get("stream") == "0"
            bridged = {"extension": extension_session, "desktop": desktop_session}
            if mode in bridged:
                if session_mgr._playwright:
                    await session_mgr.close_session()
                await websocket.accept()
                async with bridged[mode].lock:
                    actions = getattr(bridged[mode], "actions", None)
                    if events_only:
                        bridged[mode].event_clients.append(websocket)
                        if actions is not None:
                            await actions.send_recent(websocket)
                    else:
                        bridged[mode].clients.append(websocket)
                        if actions is not None:
                            await actions.send_recent(websocket)
                        await bridged[mode].start_streaming()
            else:
                if events_only:
                    await session_mgr.add_event_client(websocket)
                else:
                    await session_mgr.add_client(websocket)
        while True:
            data = await websocket.receive_json()
            if events_only:
                continue
            try:
                async with (
                    session_mgr._action_lock if mode in bridged else nullcontext()
                ):
                    current = effective_mode(
                        (await asyncio.to_thread(BrowserSettings.load)).connection_mode
                    )
                    if current != mode:
                        break
                    if mode in bridged:
                        await bridged[mode].handle_preview(data)
                if mode not in bridged:
                    await session_mgr.handle_client_message(data)
            except ValueError as exc:
                await websocket.send_json({"type": "error", "message": str(exc)})
    except Exception as e:
        logger.debug(f"WebSocket client disconnected: {e}")
    finally:
        await session_mgr.remove_client(websocket)
        await extension_session.remove_client(websocket)
        await desktop_session.remove_client(websocket)
        try:
            await asyncio.wait_for(websocket.close(code=close_code), timeout=1)
        except (RuntimeError, OSError, TimeoutError):
            pass
