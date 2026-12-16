import asyncio
import sys
from collections.abc import Awaitable, Callable, Coroutine
from urllib.parse import urlsplit
from typing import Annotated, Any, Literal, TypeVar
from playwright.async_api import (
    async_playwright,
    Playwright,
    Browser,
    BrowserContext,
    Page,
    CDPSession,
    ElementHandle,
    TimeoutError as PlaywrightTimeoutError,
    Error as PlaywrightError,
)
from starlette.websockets import WebSocket
from pydantic import Field, ValidationError
from suzent.tools.browser.config import (
    BrowserCommand,
    BrowserSettings,
    normalize_browser_url,
)
from suzent.tools.browser.connection import discover_browser_endpoint
from suzent.tools.browser.detection import available_browsers
from suzent.tools.browser.snapshot import (
    SNAPSHOT_SCRIPT,
    ELEMENT_STATE_SCRIPT,
    CONTROLS_READY_SCRIPT,
    format_snapshot_element,
)
from suzent.tools.browser.overlay import (
    BATCH_STEP_DELAY,
    CURSOR_GLIDE_DELAY,
    OVERLAY_DESTROY_SCRIPT,
    OVERLAY_SHOW_SCRIPT,
    build_action_event,
)
from suzent.tools.browser.preview import ActionBroadcaster, PreviewFrames
from suzent.tools.browser.script import (
    SCRIPT_TIMEOUT_MS,
    script_error,
    script_expression,
    script_result,
    script_stopped,
)
from suzent.tools.base import RememberAs, Tool, ToolGroup, ToolErrorCode, ToolResult
from suzent.logger import get_logger
from pydantic_ai import ApprovalRequired, RunContext

from suzent.core.agent_deps import AgentDeps

logger = get_logger(__name__)
T = TypeVar("T")


CHROMIUM_INSTALL_TIMEOUT = 600


async def install_chromium() -> None:
    """Download Playwright's Chromium, through the China mirrors when enabled."""
    from suzent.network_region import mirror_env

    logger.info("Downloading Chromium for the browser tool")
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "playwright",
        "install",
        "chromium",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        env=mirror_env(),
    )
    try:
        code = await asyncio.wait_for(process.wait(), timeout=CHROMIUM_INSTALL_TIMEOUT)
    except BaseException:
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise
    if code != 0:
        raise RuntimeError(
            "Chromium download failed. Install Chrome or Edge, or check the network and retry."
        ) from None


class BrowserSessionManager:
    _instance = None

    def __init__(self, settings: BrowserSettings | None = None) -> None:
        self._reload_settings = settings is None
        self.settings = settings or BrowserSettings.load()
        self._action_lock = asyncio.Lock()
        self._snapshot_generation = 0
        self._selector_map: dict[str, tuple[ElementHandle, dict[str, Any]]] = {}
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._client: CDPSession | None = None
        self._websockets: list[WebSocket] = []
        self._event_websockets: list[WebSocket] = []
        self._frames = PreviewFrames(self._websockets)
        self._actions = ActionBroadcaster(self._websockets, self._event_websockets)
        self._streaming = False
        self._attached = False
        self._tabs: dict[str, Page] = {}
        self._next_tab_id = 0
        self._init_lock: asyncio.Lock | None = None

    @classmethod
    def get_instance(cls) -> "BrowserSessionManager":
        if cls._instance is None:
            cls._instance = BrowserSessionManager()
        return cls._instance

    def set_main_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Set the main application event loop for thread safety."""
        self._main_loop = loop
        # Initialize lock on the main loop
        self._init_lock = asyncio.Lock()

    async def _run_on_main_loop(self, coro: Coroutine[Any, Any, T]) -> T:
        """Execute a coroutine on the main loop, handling cross-thread awaiting."""
        # If no main loop set (e.g. testing), try to use current or assume safety
        if not hasattr(self, "_main_loop") or self._main_loop is None:
            # Only warn once to avoid log spam
            if not getattr(self, "_warned_loop", False):
                logger.warning(
                    "No main loop set for BrowserSessionManager. Assuming current loop."
                )
                self._warned_loop = True
            return await coro

        # If we are already on the main loop, just await
        try:
            current_loop = asyncio.get_running_loop()
            if current_loop is self._main_loop:
                logger.debug("Already on main loop, awaiting coroutine directly.")
                return await coro
        except RuntimeError:
            logger.debug("No running loop in current thread.")
            pass

        # Otherwise, we are in a worker thread/loop -> dispatch to main
        logger.debug("Dispatching coroutine to main loop via threadsafe future.")
        future = asyncio.run_coroutine_threadsafe(coro, self._main_loop)

        try:
            # Add a timeout to avoid infinite hangs in the synchronization layer
            return await asyncio.wait_for(asyncio.wrap_future(future), timeout=60.0)
        except asyncio.TimeoutError:
            logger.error("Timeout waiting for main loop coroutine to complete.")
            raise RuntimeError("Browser action timed out during loop synchronization.")

    async def ensure_session(self, headless: bool | None = None) -> bool:
        """Apply saved settings between actions; return whether a session was replaced."""

        async def _launch() -> bool:
            if self._init_lock is None:
                self._init_lock = asyncio.Lock()
            async with self._init_lock, self._action_lock:
                desired = (
                    await asyncio.to_thread(BrowserSettings.load)
                    if self._reload_settings
                    else self.settings
                )
                changed = desired != self.settings
                replaced = self._page is not None
                if (
                    not changed
                    and self._page
                    and not self._page.is_closed()
                    and self._browser
                    and self._browser.is_connected()
                ):
                    return False
                await self.close_session()
                self.settings = desired
                try:
                    self._playwright = await async_playwright().start()
                    await self._launch_with_fallback(headless)
                    self._context.set_default_timeout(5000)
                    self._context.set_default_navigation_timeout(15000)
                    self._page = (
                        await self._context.new_page()
                        if self._attached
                        else next(iter(self._context.pages), None)
                        or await self._context.new_page()
                    )
                    self._page.on("framenavigated", self._on_navigation)
                    self._client = await self._context.new_cdp_session(self._page)
                    self._client.on("Page.screencastFrame", self._on_screencast_frame)
                    if self._websockets:
                        await self.start_streaming()
                    logger.info("Browser session started")
                    return replaced
                except BaseException:
                    await self.close_session()
                    raise

        return await self._run_on_main_loop(_launch())

    async def _launch_with_fallback(self, headless: bool | None) -> None:
        """Launch, preferring an installed Chrome or Edge over a Chromium download."""
        try:
            await self._launch_context(headless)
            return
        except Exception as exc:
            if (
                self.settings.channel != "chromium"
                or self.settings.connection_mode == "existing"
                or "executable doesn't exist" not in str(exc).lower()
            ):
                raise
        installed = await asyncio.to_thread(available_browsers)
        for channel in ("chrome", "msedge"):
            if not installed[channel]:
                continue
            try:
                await self._launch_context(headless, channel=channel)
                logger.info(f"Chromium is not downloaded; using installed {channel}")
                return
            except PlaywrightError as exc:
                logger.warning(f"Could not launch installed {channel}: {exc}")
        await install_chromium()
        await self._launch_context(headless)

    async def _launch_context(
        self, headless: bool | None, channel: str | None = None
    ) -> None:
        if self.settings.connection_mode == "existing":
            endpoint = await asyncio.to_thread(
                discover_browser_endpoint, self.settings.channel
            )
            self._attached = True
            try:
                self._browser = await self._playwright.chromium.connect_over_cdp(
                    endpoint, timeout=30000
                )
            except PlaywrightError:
                raise ValueError(
                    "Could not attach to the selected browser. Keep it running, enable "
                    "remote debugging in its inspect page, and approve the browser's "
                    "connection prompt before retrying."
                ) from None
            self._context = self._browser.contexts[0]
            return
        options = {
            "headless": self.settings.headless if headless is None else headless,
            "channel": channel
            or (None if self.settings.channel == "chromium" else self.settings.channel),
            "timeout": 30000,
        }
        if self.settings.persistent:
            profile = self.settings.profile_dir.expanduser().resolve()
            profile.mkdir(parents=True, exist_ok=True)
            self._context = await self._playwright.chromium.launch_persistent_context(
                str(profile),
                viewport={"width": 1280, "height": 800},
                **options,
            )
            self._browser = self._context.browser
        else:
            self._browser = await self._playwright.chromium.launch(**options)
            self._context = await self._browser.new_context(
                viewport={"width": 1280, "height": 800}
            )

    def _register_tabs(self) -> None:
        """Give every open page a stable id, and forget closed ones."""
        pages = self._context.pages
        self._tabs = {key: page for key, page in self._tabs.items() if page in pages}
        for page in pages:
            if page not in self._tabs.values():
                self._next_tab_id += 1
                self._tabs[f"tab-{self._next_tab_id}"] = page

    async def tabs(self) -> ToolResult:
        async def _list() -> ToolResult:
            async with self._action_lock:
                self._register_tabs()
                items = [
                    {
                        "id": key,
                        "url": page.url,
                        "selected": page == self._page,
                        "focused": None,
                    }
                    for key, page in self._tabs.items()
                ]
                return ToolResult.success_result(
                    "\n".join(
                        f"{item['id']}"
                        f"{' [controlled]' if item['selected'] else ''}"
                        f" {item['url']}"
                        for item in items
                    ),
                    metadata={"tabs": items},
                )

        return await self._run_on_main_loop(_list())

    async def select_tab(self, tab_id: str) -> ToolResult:
        async def _select() -> ToolResult:
            async with self._action_lock:
                page = self._tabs.get(tab_id)
                if page is None or page.is_closed():
                    return ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT,
                        "Tab expired or unknown. Call tabs again.",
                    )
                await self.stop_streaming()
                await self._destroy_page_overlay()
                await self._dispose_refs()
                self._snapshot_generation += 1
                if self._client:
                    await self._client.detach()
                if self._page:
                    self._page.remove_listener("framenavigated", self._on_navigation)
                self._page = page
                page.on("framenavigated", self._on_navigation)
                self._client = await self._context.new_cdp_session(page)
                self._client.on("Page.screencastFrame", self._on_screencast_frame)
                if self._websockets:
                    await self.start_streaming()
                return ToolResult.success_result(
                    "Tab selected. Call snapshot before interacting."
                )

        return await self._run_on_main_loop(_select())

    async def new_tab(self, url: str) -> ToolResult:
        async def _open() -> str:
            async with self._action_lock:
                self._register_tabs()
                page = await self._context.new_page()
                self._register_tabs()
                tab_id = next(key for key, other in self._tabs.items() if other == page)
                if url != "about:blank":
                    await page.goto(url, wait_until="domcontentloaded", timeout=15000)
                return tab_id

        tab_id = await self._run_on_main_loop(_open())
        selected = await self.select_tab(tab_id)
        if not selected.success:
            return selected
        return ToolResult.success_result(f"new_tab opened {tab_id}.")

    async def close_tab(self, tab_id: str) -> ToolResult:
        async def _next() -> str | ToolResult:
            async with self._action_lock:
                page = self._tabs.get(tab_id)
                if page is None or page.is_closed():
                    return ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT,
                        "Tab expired or unknown. Call tabs again.",
                    )
                others = [
                    key
                    for key, other in self._tabs.items()
                    if key != tab_id and not other.is_closed()
                ]
                if not others:
                    return ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT,
                        "This is the only tab. Open another page in it instead.",
                    )
                return others[-1] if page == self._page else ""

        next_tab = await self._run_on_main_loop(_next())
        if isinstance(next_tab, ToolResult):
            return next_tab
        # Move off the tab first, so nothing is left attached to a closed page.
        if next_tab:
            selected = await self.select_tab(next_tab)
            if not selected.success:
                return selected

        async def _close() -> None:
            async with self._action_lock:
                page = self._tabs.pop(tab_id, None)
                if page is not None and not page.is_closed():
                    await page.close()

        await self._run_on_main_loop(_close())
        return ToolResult.success_result("close_tab completed.")

    def _on_navigation(self, frame: Any) -> None:
        if self._page and frame == self._page.main_frame:
            self._snapshot_generation += 1

    # --- Wrapper methods for Thread Safety ---

    async def _page_action(
        self,
        action: Callable[[], Awaitable[Any]],
        *,
        invalidates_refs: bool = True,
    ) -> None:
        """Run a page action on the main loop, under the action lock.

        *invalidates_refs* bumps the snapshot generation, which expires the
        element handles a previous snapshot handed out. Every action that can
        move or replace the page needs it; a plain scroll does not, because the
        nodes it moves are the same nodes.

        ``action`` is called inside the lock, so the coroutine it returns is
        created there too -- building it in the caller would start nothing, but
        it would be a coroutine awaited under a lock it was not made under.
        """

        async def _fn() -> None:
            async with self._action_lock:
                if invalidates_refs:
                    self._snapshot_generation += 1
                await action()

        await self._run_on_main_loop(_fn())

    def has_page_observer(self) -> bool:
        """Whether a human can see the browser window or live preview stream."""
        return bool(not self.settings.headless or self._attached or self._websockets)

    async def _show_page_overlay(
        self, event: dict[str, Any], element: ElementHandle | None = None
    ) -> None:
        try:
            if element is not None:
                await element.evaluate(OVERLAY_SHOW_SCRIPT, event)
            elif self._page and not self._page.is_closed():
                await self._page.evaluate(
                    f"(payload) => ({OVERLAY_SHOW_SCRIPT})(null, payload)", event
                )
        except Exception:
            pass

    async def _destroy_page_overlay(self) -> None:
        try:
            if self._page and not self._page.is_closed():
                await self._page.evaluate(OVERLAY_DESTROY_SCRIPT)
        except Exception:
            pass

    async def goto(
        self,
        url: str,
        *,
        step_index: int | None = None,
        step_total: int | None = None,
    ) -> None:
        url = normalize_browser_url(url)
        self._actions.emit(
            build_action_event(
                "open", url=url, step_index=step_index, step_total=step_total
            )
        )
        await self._page_action(
            lambda: self._page.goto(url, wait_until="domcontentloaded", timeout=15000)
        )

    async def click(
        self,
        x: int,
        y: int,
        *,
        step_index: int | None = None,
        step_total: int | None = None,
    ) -> dict[str, Any]:
        event = build_action_event(
            "click_coords",
            x=x,
            y=y,
            step_index=step_index,
            step_total=step_total,
        )

        async def _do_click() -> None:
            self._actions.emit(event)
            await self._show_page_overlay(event)
            if self.has_page_observer():
                await asyncio.sleep(CURSOR_GLIDE_DELAY)
            await self._page.mouse.click(x, y)

        await self._page_action(_do_click)
        return event

    async def scroll(
        self,
        dx: int,
        dy: int,
        *,
        step_index: int | None = None,
        step_total: int | None = None,
    ) -> dict[str, Any]:
        event = build_action_event(
            "scroll",
            dx=dx,
            dy=dy,
            step_index=step_index,
            step_total=step_total,
        )

        async def _do_scroll() -> None:
            self._actions.emit(event)
            await self._show_page_overlay(event)
            await self._page.mouse.wheel(dx, dy)

        await self._page_action(_do_scroll, invalidates_refs=False)
        return event

    async def back(
        self, *, step_index: int | None = None, step_total: int | None = None
    ) -> None:
        self._actions.emit(
            build_action_event("back", step_index=step_index, step_total=step_total)
        )
        await self._page_action(
            lambda: self._page.go_back(wait_until="domcontentloaded")
        )

    async def forward(
        self, *, step_index: int | None = None, step_total: int | None = None
    ) -> None:
        self._actions.emit(
            build_action_event("forward", step_index=step_index, step_total=step_total)
        )
        await self._page_action(
            lambda: self._page.go_forward(wait_until="domcontentloaded")
        )

    async def reload(
        self, *, step_index: int | None = None, step_total: int | None = None
    ) -> None:
        self._actions.emit(
            build_action_event("reload", step_index=step_index, step_total=step_total)
        )
        await self._page_action(
            lambda: self._page.reload(wait_until="domcontentloaded")
        )

    async def _dispose_refs(self) -> None:
        refs, self._selector_map = self._selector_map, {}
        for element, _ in refs.values():
            try:
                await element.dispose()
            except Exception:
                pass

    async def get_snapshot(
        self, interactive_only: bool = False, offset: int = 0, limit: int = 80
    ) -> ToolResult:
        async def _snap() -> ToolResult:
            async with self._action_lock:
                await self._dispose_refs()
                self._snapshot_generation += 1
                generation = self._snapshot_generation
                snapshot = None
                try:
                    await self._page.wait_for_load_state(
                        "domcontentloaded", timeout=5000
                    )
                    # Hydration can follow DOMContentLoaded; empty documents remain valid observations.
                    try:
                        ready = await self._page.wait_for_function(
                            CONTROLS_READY_SCRIPT, timeout=750
                        )
                        await ready.dispose()
                    except PlaywrightTimeoutError:
                        pass
                    snapshot = await self._page.evaluate_handle(
                        SNAPSHOT_SCRIPT,
                        {
                            "offset": offset,
                            "limit": limit,
                            "interactiveOnly": interactive_only,
                        },
                    )
                    data_handle = await snapshot.get_property("data")
                    try:
                        data = await data_handle.json_value()
                    finally:
                        await data_handle.dispose()
                    nodes = await snapshot.get_property("nodes")
                    try:
                        properties = await nodes.get_properties()
                    finally:
                        await nodes.dispose()
                    for index, item in enumerate(data["items"]):
                        element = properties[str(index)].as_element()
                        ref = f"@g{generation}e{offset + index}"
                        self._selector_map[ref] = (element, item)
                    if generation != self._snapshot_generation:
                        await self._dispose_refs()
                        return ToolResult.error_result(
                            ToolErrorCode.EXECUTION_FAILED,
                            "Page navigated during observation. Call snapshot again.",
                        )
                    metadata = {
                        key: value
                        for key, value in data.items()
                        if key not in {"items", "text"}
                    }
                    metadata.update(
                        {
                            "snapshot_id": generation,
                            "offset": offset,
                            "element_count": len(data["items"]),
                            "interactive_only": interactive_only,
                        }
                    )
                    next_offset = offset + len(data["items"])
                    metadata["truncated"] = next_offset < data["total"]
                    lines = [
                        f"[Page: {data['title'][:200]} | URL: {data['url'][:1000]} | State: {data['ready_state']} | Snapshot: {generation}]"
                    ]
                    if data["text"]:
                        lines.append(data["text"])
                    if data["text_truncated"]:
                        lines.append("[Page text truncated to 4000 characters.]")
                    for ref, (_, item) in self._selector_map.items():
                        lines.append(format_snapshot_element(ref, item))
                    if not data["items"]:
                        lines.append(
                            "No interactive elements in this range. The page may be loading or contain no controls."
                        )
                    if metadata["truncated"]:
                        metadata["next_offset"] = next_offset
                        lines.append(
                            f'More elements: snapshot arguments=["{next_offset}", "{limit}"]. New snapshots expire previous refs.'
                        )
                    if data["frame_count"]:
                        lines.append(
                            "[Embedded frames are not included in this snapshot.]"
                        )
                    return ToolResult.success_result(
                        "\n".join(lines), metadata=metadata
                    )
                except PlaywrightTimeoutError:
                    await self._dispose_refs()
                    return ToolResult.error_result(
                        ToolErrorCode.TIMEOUT,
                        "Page is still loading. Call snapshot again.",
                    )
                except Exception:
                    await self._dispose_refs()
                    return ToolResult.error_result(
                        ToolErrorCode.EXECUTION_FAILED,
                        "Snapshot failed; the page may have changed. Call snapshot again.",
                    )
                finally:
                    if snapshot is not None:
                        try:
                            await snapshot.dispose()
                        except Exception:
                            pass

        return await self._run_on_main_loop(_snap())

    async def run_script(self, site: str, code: str) -> ToolResult:
        async def _evaluate() -> dict[str, Any]:
            async with self._action_lock:
                self._snapshot_generation += 1
                # The same DevTools call as the bridges, so a top-level throw
                # ends the script on every backend alike.
                devtools = await self._page.context.new_cdp_session(self._page)
                try:
                    return await devtools.send(
                        "Runtime.evaluate",
                        {
                            "expression": script_expression(site, code),
                            "awaitPromise": True,
                            "returnByValue": True,
                            "userGesture": True,
                            "timeout": SCRIPT_TIMEOUT_MS,
                        },
                    )
                finally:
                    await devtools.detach()

        try:
            result = await self._run_on_main_loop(_evaluate())
        except PlaywrightError as exc:
            return script_stopped(str(exc).splitlines()[0])
        details = result.get("exceptionDetails")
        if details:
            exception = details.get("exception") or {}
            return script_error(
                site, str(exception.get("description") or details.get("text") or "")
            )
        return script_result(result["result"].get("value"))

    async def interact(
        self,
        action: str,
        ref: str,
        value: str | None = None,
        *,
        step_index: int | None = None,
        step_total: int | None = None,
    ) -> ToolResult:
        async def _act() -> ToolResult:
            async with self._action_lock:
                target = self._selector_map.get(ref)
                if target is None or not ref.startswith(
                    f"@g{self._snapshot_generation}e"
                ):
                    return ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT,
                        "Ref expired or unknown. Call snapshot again.",
                    )
                element, observed = target
                try:
                    current = await element.evaluate(ELEMENT_STATE_SCRIPT)
                    if not current["connected"] or any(
                        current[key] != observed[key]
                        for key in ("tag", "type", "label", "href", "name")
                    ):
                        return ToolResult.error_result(
                            ToolErrorCode.INVALID_ARGUMENT,
                            "Element changed. Call snapshot again.",
                        )
                    if action not in {
                        "click",
                        "dblclick",
                        "hover",
                        "fill",
                        "type",
                        "press",
                    }:
                        return ToolResult.error_result(
                            ToolErrorCode.INVALID_ARGUMENT, "Unknown interaction."
                        )
                    box: dict[str, float] | None = None
                    cx: float | None = None
                    cy: float | None = None
                    try:
                        await element.scroll_into_view_if_needed(timeout=2000)
                        raw_box = await element.bounding_box()
                        if raw_box and raw_box["width"] > 0 and raw_box["height"] > 0:
                            box = {
                                "x": raw_box["x"],
                                "y": raw_box["y"],
                                "width": raw_box["width"],
                                "height": raw_box["height"],
                            }
                            cx = raw_box["x"] + raw_box["width"] / 2
                            cy = raw_box["y"] + raw_box["height"] / 2
                    except Exception:
                        pass
                    live_item = (
                        {**observed, **current}
                        if isinstance(current, dict)
                        else observed
                    )
                    event = build_action_event(
                        action,
                        ref=ref,
                        item=live_item,
                        value=value,
                        x=cx,
                        y=cy,
                        rect=box,
                        step_index=step_index,
                        step_total=step_total,
                    )
                    self._actions.emit(event)
                    await self._show_page_overlay(event, element=element)
                    if self.has_page_observer() and action in {
                        "click",
                        "dblclick",
                        "hover",
                        "fill",
                        "type",
                    }:
                        await asyncio.sleep(CURSOR_GLIDE_DELAY)
                    match action:
                        case "click":
                            await element.click(timeout=5000)
                        case "dblclick":
                            await element.dblclick(timeout=5000)
                        case "hover":
                            await element.hover(timeout=5000)
                        case "fill":
                            await element.fill(value or "", timeout=5000)
                        case "type":
                            await element.type(value or "", timeout=5000)
                        case "press":
                            await element.press(value, timeout=5000)
                    return ToolResult.success_result(
                        f"{action} completed on {ref}.",
                        metadata={
                            "action": action,
                            "ref": ref,
                            "target": event["target"],
                        },
                    )
                except PlaywrightTimeoutError:
                    return ToolResult.error_result(
                        ToolErrorCode.TIMEOUT,
                        "Element was not actionable within 5 seconds. Call snapshot again.",
                    )
                except Exception:
                    return ToolResult.error_result(
                        ToolErrorCode.EXECUTION_FAILED,
                        "Interaction failed; the element may have changed. Call snapshot again.",
                    )

        return await self._run_on_main_loop(_act())

    async def _on_screencast_frame(self, params):
        """Handle incoming CDP screencast frames."""
        try:
            # Acknowledge the frame so CDP keeps sending them
            await self._client.send(
                "Page.screencastFrameAck", {"sessionId": params.get("sessionId")}
            )

            data = params.get("data")  # Base64 string
            metadata = params.get("metadata")

            if not data or not self._websockets:
                return

            self._frames.offer(
                {
                    "type": "frame",
                    "data": data,
                    "timestamp": (metadata or {}).get("timestamp"),
                }
            )

        except Exception as e:
            logger.error(f"Error handling screencast frame: {e}")

    async def start_streaming(self):
        # No-op if browser not initialized yet (lazy init)
        if self._streaming or not self._client:
            return
        logger.info("Starting CDP Screencast...")
        await self._client.send(
            "Page.startScreencast",
            {
                "format": "jpeg",
                "quality": 60,
                "maxWidth": 1280,
                "maxHeight": 800,
                "everyNthFrame": 1,
            },
        )
        self._streaming = True

    async def stop_streaming(self):
        await self._frames.clear()
        if not self._streaming or not self._client:
            return
        try:
            await self._client.send("Page.stopScreencast")
        except Exception as e:
            # Ignore if target is closed (browser/page already gone)
            logger.debug(f"Error stopping screencast (likely closed): {e}")
        self._streaming = False

    async def add_client(self, websocket: WebSocket):
        """Accept WebSocket client without launching browser (lazy init)."""
        await websocket.accept()
        self._websockets.append(websocket)
        await self._actions.send_recent(websocket)
        # If browser already running, start streaming for this client
        if self._client and not self._streaming:
            await self.start_streaming()
        # Otherwise, browser will be launched lazily when needed

    async def add_event_client(self, websocket: WebSocket) -> None:
        """Accept an events-only WebSocket client without starting screencast."""
        await websocket.accept()
        self._event_websockets.append(websocket)
        await self._actions.send_recent(websocket)

    async def remove_client(self, websocket: WebSocket):
        if websocket in self._websockets:
            self._websockets.remove(websocket)
        if websocket in self._event_websockets:
            self._event_websockets.remove(websocket)
        # If no clients left, maybe stop streaming to save resources?
        if not self._websockets:
            await self.stop_streaming()

    def _get_mouse_coords(self, message: dict) -> tuple[float | None, float | None]:
        """Extract and validate mouse coordinates from a message."""
        return message.get("x"), message.get("y")

    async def handle_client_message(self, message: dict[str, Any]) -> None:
        async def _handle() -> None:
            if message.get("type") == "navigate":
                await self._handle_client_message(message)
                return
            async with self._action_lock:
                self._snapshot_generation += 1
                await self._handle_client_message(message)

        await self._run_on_main_loop(_handle())

    async def _handle_client_message(self, message: dict[str, Any]) -> None:
        """Process interaction events from the frontend."""
        action = message.get("type")

        # Lazy init: launch browser on navigate command
        if action == "navigate":
            url = message.get("url")
            if url:
                await self.ensure_session()
                await self.start_streaming()
                await self.goto(normalize_browser_url(url))
            return

        # Other actions require browser to be already running
        if not self._page:
            return

        try:
            # Mouse actions with coordinate validation
            if action in ("click", "mousedown", "mouseup", "mousemove"):
                x, y = self._get_mouse_coords(message)
                if x is None or y is None:
                    return

                if action == "click":
                    await self._page.mouse.click(x, y)
                elif action == "mousedown":
                    await self._page.mouse.move(x, y)
                    await self._page.mouse.down()
                elif action == "mouseup":
                    await self._page.mouse.move(x, y)
                    await self._page.mouse.up()
                elif action == "mousemove":
                    await self._page.mouse.move(x, y)

            elif action == "type":
                text = message.get("text")
                if text:
                    await self._page.keyboard.type(text)

            elif action == "key":
                key = message.get("key")
                if key:
                    await self._page.keyboard.press(key)

            elif action == "scroll":
                dx, dy = message.get("dx", 0), message.get("dy", 0)
                await self._page.mouse.wheel(dx, dy)

        except Exception as e:
            logger.error(f"Error handling client browser interaction: {e}")

    async def close_session(self):
        """Clean up browser resources."""
        logger.info("Closing Browser Session...")
        await self.stop_streaming()
        await self._actions.clear()
        if self._attached:
            await self._destroy_page_overlay()
        self._snapshot_generation += 1
        await self._dispose_refs()

        if self._page:
            self._page.remove_listener("framenavigated", self._on_navigation)
        if self._client:
            try:
                await self._client.detach()
            except Exception:
                pass
        if self._context and not self._attached:
            try:
                await self._context.close()
            except Exception as e:
                logger.debug(f"Ignored error closing context: {e}")
            self._context = None

        if self._browser and not self._attached:
            try:
                await self._browser.close()
            except Exception as e:
                # Common race condition on Ctrl+C: driver dies before we close
                logger.debug(
                    f"Ignored error closing browser (likely already closed): {e}"
                )
            self._browser = None

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception as e:
                logger.debug(f"Ignored error stopping playwright: {e}")
            self._playwright = None

        self._context = None
        self._browser = None
        self._attached = False
        self._tabs.clear()
        self._page = None
        self._client = None
        logger.info("Browser Session Closed.")


# Commands that can replace or rearrange the page. Typing, hovering and
# scrolling leave the snapshot's refs valid, so they return a short receipt.
OBSERVED_AFTER = frozenset(
    {
        "open",
        "click",
        "dblclick",
        "press",
        "back",
        "forward",
        "reload",
        "refresh",
        "click_coords",
        "select_tab",
        "new_tab",
        "close_tab",
        "run_js",
    }
)
OBSERVE_DELAY = 0.3
NOT_IN_BATCH = frozenset({"batch", "run_js", "snapshot"})
VALUE_COMMANDS = frozenset({"fill", "type", "press"})


def parse_batch_step(step: str) -> tuple[str, list[str]]:
    """``"fill @g1e2 some text"`` becomes ``("fill", ["@g1e2", "some text"])``."""
    command, _, rest = step.strip().partition(" ")
    if command in NOT_IN_BATCH:
        raise ValueError(f"batch steps cannot use {command}")
    if command in VALUE_COMMANDS:
        ref, _, value = rest.strip().partition(" ")
        return command, [ref, value]
    return command, rest.split()


class BrowsingTool(Tool):
    name = "BrowsingTool"
    tool_name = "browser_action"
    group = ToolGroup.WEB

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.session_mgr = BrowserSessionManager.get_instance()
        self._batch_step: tuple[int, int] | None = None

    # Only run_js asks first: it runs arbitrary code with the user's sign-in on
    # that site, where every other command is one bounded, visible action.

    @classmethod
    def is_readonly_call(cls, args: dict[str, Any]) -> bool:
        return args.get("command") != "run_js"

    @classmethod
    def invalid_call_reason(cls, args: dict[str, Any]) -> str | None:
        if args.get("command") != "run_js":
            return None
        try:
            BrowserCommand.model_validate(
                {
                    "command": "run_js",
                    "arguments": args.get("arguments") or [],
                    "site": args.get("site"),
                }
            )
        except ValidationError as exc:
            return "; ".join(e["msg"] for e in exc.errors(include_input=False))
        return None

    @classmethod
    def remember_as(cls, args: dict[str, Any]) -> RememberAs:
        site = str(args.get("site") or "")
        if args.get("command") != "run_js" or not site:
            return RememberAs(None)
        return RememberAs(
            {"command": "run_js", "site": site},
            f"scripts on {urlsplit(site).netloc}",
        )

    async def _execute(
        self,
        command: str,
        arguments: list[str] | None = None,
        site: str | None = None,
    ) -> ToolResult:
        """Run *command*; after one that can change the page, observe it too.

        Returning the new page with the action saves the agent a separate
        snapshot call per step, as Playwright MCP and browser-use do.
        """
        if command == "batch":
            return await self._batch(arguments)
        result = await self._run(command, arguments, site)
        if not result.success or command not in OBSERVED_AFTER:
            return result
        return await self._observed(result, command)

    async def _observed(self, result: ToolResult, command: str) -> ToolResult:
        # Let a click that starts a navigation commit before observing.
        await asyncio.sleep(OBSERVE_DELAY)
        observed = await self._run("snapshot", [])
        head = (
            result.message
            if command in {"run_js", "batch", "new_tab"}
            else f"{command} completed."
        )
        if not observed.success:
            return ToolResult(
                success=result.success,
                message=f"{head} Call snapshot to observe the page.",
                error_code=result.error_code,
                metadata=result.metadata,
            )
        return ToolResult(
            success=result.success,
            message=f"{head}\nCurrent page:\n{observed.message}",
            error_code=result.error_code,
            metadata={**result.metadata, "snapshot": observed.metadata},
        )

    async def _should_pace_batch(self) -> bool:
        """Return whether a human observer may be watching batch steps execute."""
        if (
            isinstance(self.session_mgr, BrowserSessionManager)
            and self.session_mgr._reload_settings
        ):
            try:
                from suzent.tools.browser.desktop import effective_mode

                settings = await asyncio.to_thread(BrowserSettings.load)
                mode = effective_mode(settings.connection_mode)
                if mode in {"extension", "desktop"}:
                    return True
            except Exception:
                pass
        if isinstance(self.session_mgr, BrowserSessionManager):
            return self.session_mgr.has_page_observer()
        return False

    async def _batch(self, steps: list[str] | None) -> ToolResult:
        """Run several actions in one call, stopping at the first that fails."""
        try:
            BrowserCommand.model_validate(
                {"command": "batch", "arguments": steps or []}
            )
            parsed = [parse_batch_step(step) for step in steps or []]
        except (ValidationError, ValueError) as exc:
            message = (
                "; ".join(e["msg"] for e in exc.errors(include_input=False))
                if isinstance(exc, ValidationError)
                else str(exc)
            )
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, message)
        total = len(parsed)
        try:
            for index, (command, arguments) in enumerate(parsed, start=1):
                self._batch_step = (index, total)
                result = await self._run(command, arguments)
                if not result.success:
                    failed = ToolResult.error_result(
                        result.error_code or ToolErrorCode.EXECUTION_FAILED,
                        f"Step {index} ({command}) failed: {result.message} "
                        f"Steps before it completed.",
                    )
                    return await self._observed(failed, "batch")
                if index < total and await self._should_pace_batch():
                    await asyncio.sleep(BATCH_STEP_DELAY)
        finally:
            self._batch_step = None
        done = ToolResult.success_result(
            f"batch completed {len(parsed)} steps.", metadata={"command": "batch"}
        )
        return await self._observed(done, "batch")

    async def _run(
        self,
        command: str,
        arguments: list[str] | None = None,
        site: str | None = None,
    ) -> ToolResult:
        try:
            request = BrowserCommand.model_validate(
                {
                    "command": command,
                    "arguments": arguments if arguments is not None else [],
                    "site": site,
                }
            )
        except ValidationError as exc:
            details = "; ".join(
                error["msg"] for error in exc.errors(include_input=False)
            )
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, details)
        args = request.arguments
        step_index, step_total = self._batch_step or (None, None)
        step_kw = (
            {"step_index": step_index, "step_total": step_total}
            if self._batch_step
            else {}
        )
        try:
            if (
                isinstance(self.session_mgr, BrowserSessionManager)
                and self.session_mgr._reload_settings
            ):
                from suzent.tools.browser.desktop import (
                    desktop_session,
                    effective_mode,
                )
                from suzent.tools.browser.extension.session import session as extension

                async def bridge_action() -> ToolResult | None:
                    async with self.session_mgr._action_lock:
                        settings = await asyncio.to_thread(BrowserSettings.load)
                        mode = effective_mode(settings.connection_mode)
                        chosen = {"extension": extension, "desktop": desktop_session}
                        for name, bridged in chosen.items():
                            if name != mode and bridged.selected:
                                await bridged.close()
                        if mode in chosen:
                            if self.session_mgr._playwright:
                                await self.session_mgr.close_session()
                            return await chosen[mode].execute(
                                request,
                                interactive_only=arguments == ["-i"],
                                step_index=step_index,
                                step_total=step_total,
                            )
                    return None

                result = await self.session_mgr._run_on_main_loop(bridge_action())
                if result is not None:
                    return result
            replaced = await self.session_mgr.ensure_session()
            if replaced and request.command not in {
                "open",
                "snapshot",
                "tabs",
                "select_tab",
                "new_tab",
            }:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Browser connection changed or restarted. Open a page or call snapshot before interacting.",
                )
            extra_meta: dict[str, Any] = {}
            match request.command:
                case "tabs":
                    return await self.session_mgr.tabs()
                case "select_tab":
                    res = await self.session_mgr.select_tab(args[0])
                    if res.success and isinstance(
                        self.session_mgr, BrowserSessionManager
                    ):
                        self.session_mgr._actions.emit(
                            build_action_event(
                                "select_tab",
                                ref=args[0],
                                step_index=step_index,
                                step_total=step_total,
                            )
                        )
                    return res
                case "new_tab":
                    res = await self.session_mgr.new_tab(args[0])
                    if res.success and isinstance(
                        self.session_mgr, BrowserSessionManager
                    ):
                        self.session_mgr._actions.emit(
                            build_action_event(
                                "new_tab",
                                url=args[0],
                                step_index=step_index,
                                step_total=step_total,
                            )
                        )
                    return res
                case "close_tab":
                    res = await self.session_mgr.close_tab(args[0])
                    if res.success and isinstance(
                        self.session_mgr, BrowserSessionManager
                    ):
                        self.session_mgr._actions.emit(
                            build_action_event(
                                "close_tab",
                                ref=args[0],
                                step_index=step_index,
                                step_total=step_total,
                            )
                        )
                    return res
                case "run_js":
                    if isinstance(self.session_mgr, BrowserSessionManager):
                        self.session_mgr._actions.emit(
                            build_action_event("run_js", url=str(request.site))
                        )
                    return await self.session_mgr.run_script(str(request.site), args[0])
                case "snapshot":
                    snap = await self.session_mgr.get_snapshot(
                        interactive_only=arguments == ["-i"],
                        offset=int(args[0]) if args else 0,
                        limit=int(args[1]) if len(args) > 1 else 80,
                    )
                    if snap.success and isinstance(
                        self.session_mgr, BrowserSessionManager
                    ):
                        self.session_mgr._actions.emit(build_action_event("snapshot"))
                    return snap
                case "click" | "dblclick" | "hover" | "fill" | "type" | "press":
                    return await self.session_mgr.interact(
                        command,
                        args[0],
                        args[1] if len(args) > 1 else None,
                        **step_kw,
                    )
                case "open":
                    await self.session_mgr.goto(args[0], **step_kw)
                case "back":
                    await self.session_mgr.back(**step_kw)
                case "forward":
                    await self.session_mgr.forward(**step_kw)
                case "reload" | "refresh":
                    await self.session_mgr.reload(**step_kw)
                case "click_coords":
                    ev = await self.session_mgr.click(
                        int(args[0]), int(args[1]), **step_kw
                    )
                    if isinstance(ev, dict):
                        extra_meta = {
                            "target": ev["target"],
                            "summary": ev["summary"],
                        }
                case "scroll":
                    ev = await self.session_mgr.scroll(
                        int(args[0]), int(args[1]), **step_kw
                    )
                    if isinstance(ev, dict):
                        extra_meta = {"summary": ev["summary"]}
            return ToolResult.success_result(
                f"{command} completed.",
                metadata={"command": command, **extra_meta},
            )
        except ValueError as exc:
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, str(exc))
        except PlaywrightTimeoutError:
            return ToolResult.error_result(
                ToolErrorCode.TIMEOUT,
                "Browser action timed out. Call snapshot to inspect the current page before retrying.",
            )
        except Exception:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                "Browser action failed. Check browser installation/profile configuration, or call snapshot if a page is open.",
            )

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        command: Annotated[
            Literal[
                "open",
                "snapshot",
                "click",
                "dblclick",
                "hover",
                "fill",
                "type",
                "press",
                "back",
                "forward",
                "reload",
                "refresh",
                "click_coords",
                "scroll",
                "tabs",
                "select_tab",
                "new_tab",
                "close_tab",
                "batch",
                "run_js",
            ],
            Field(description="Browser command to execute."),
        ],
        arguments: Annotated[
            list[str] | None,
            Field(
                description="tabs: [] lists stable tab IDs ([controlled] marks the tab this tool acts on, [user-viewing] marks the tab the user is currently looking at); select_tab: [tab-id] switches tabs; new_tab: [url] or [] opens a page in a new tab; close_tab: [tab-id]; open: [url] or [] opens it in the current tab; snapshot: [] or [offset, limit<=100] or [-i]; click/dblclick/hover: [ref]; fill/type/press: [ref, value]; click_coords: [x, y]; scroll: [dx, dy] or []; back/forward/reload/refresh: []; batch: up to 20 steps written as '<command> <arguments>', e.g. ['fill @g1e2 Ada Lovelace', 'fill @g1e3 ada@example.com', 'click @g1e4']; run_js: [code], the body of an async function run in the page, which may await and returns a JSON value. Use exact @gNeN refs from the latest snapshot; selectors are not accepted.",
            ),
        ] = None,
        site: Annotated[
            str | None,
            Field(
                description="run_js only: the origin of the page the code runs on, e.g. https://example.com. The user approves code per site, and it is refused if the page is elsewhere.",
            ),
        ] = None,
    ) -> ToolResult:
        """Control a browser session to navigate and interact with web pages.

        open, new_tab, close_tab, click, press, back/forward/reload, click_coords, select_tab, batch and run_js return the updated page with fresh element refs, so act on those directly; call snapshot only to page through more elements or after fill/type/hover/scroll.

        Use batch for several known steps, such as filling a form. Use run_js only when the snapshot and actions cannot do the job, such as reading data from many elements at once: the user is asked before code runs on a site.

        Args:
            command: The command to execute (open, snapshot, click, fill, scroll, back, forward, refresh, click_coords, batch, run_js).
            arguments: Command-specific string arguments. Refs expire after navigation or another snapshot.
            site: The page's origin, for run_js.
        """
        if command == "run_js" and not ctx.tool_call_approved:
            raise ApprovalRequired(metadata={"site": site})
        return await self._execute(command, arguments, site)
