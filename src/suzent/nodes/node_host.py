"""
Local node host — connects to the Suzent server as a node and exposes
device capabilities (speaker, camera) via the WebSocket protocol.

Usage:
    python -m suzent.nodes.node_host --name "My PC"
    suzent nodes host --name "My PC"
"""

import asyncio
import importlib.util
import json
import logging
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Coroutine

import websockets

from suzent.config import DEFAULT_PORT, DEFAULT_HOST
from suzent.import_caches import refresh_import_caches

logger = logging.getLogger(__name__)

# ─── Default config ──────────────────────────────────────────────────

DEFAULT_GATEWAY_URL = f"ws://{DEFAULT_HOST}:{DEFAULT_PORT}/ws/node"
DEFAULT_DISPLAY_NAME = "Local PC"
DEFAULT_PLATFORM = sys.platform
RECONNECT_DELAY = 5  # seconds between reconnect attempts


class NodeAuthError(Exception):
    """Raised when the server rejects the node's connection (do not retry)."""


# ─── Capability handlers ─────────────────────────────────────────────

_HANDLERS: dict[str, Callable[..., Coroutine[Any, Any, dict[str, Any]]]] = {}


def capability(
    name: str,
    description: str = "",
    params_schema: dict[str, str] | None = None,
    requires_module: str | None = None,
    requires_plugin: str | None = None,
):
    """Decorator to register a command handler as a node capability.

    ``requires_module`` names an optional import the handler needs (e.g.
    ``cv2``); ``requires_plugin`` names the plugin that switches it on (e.g.
    ``camera``). Unless both are satisfied the capability is not offered:
    removing the plugin turns it off at once, even while its packages remain
    installed until the next upgrade.
    """

    def decorator(fn: Callable[..., Coroutine[Any, Any, dict[str, Any]]]):
        fn._capability_meta = {  # type: ignore[attr-defined]
            "name": name,
            "description": description,
            "params_schema": params_schema or {},
            "requires_module": requires_module,
            "requires_plugin": requires_plugin,
        }
        _HANDLERS[name] = fn
        return fn

    return decorator


def _module_available(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _enabled_plugins() -> set[str]:
    """Ids of enabled plugins. Fails closed: hardware stays off on error."""
    try:
        from suzent.plugins import get_plugin_manager

        return get_plugin_manager().enabled_ids()
    except Exception as e:
        logger.warning(
            "Could not read plugin state; plugin-gated capabilities off: %s", e
        )
        return set()


def available_handlers(
    capabilities: list[str] | None = None,
) -> dict[str, Callable[..., Coroutine[Any, Any, dict[str, Any]]]]:
    """Handlers this machine can actually serve, optionally filtered by name.

    A capability whose optional dependency is missing, or whose plugin is not
    enabled, is left out, so a node never advertises (or runs) it.
    """
    handlers = {}
    enabled: set[str] | None = None
    for name, fn in _HANDLERS.items():
        if capabilities and name not in capabilities:
            continue
        meta = fn._capability_meta  # type: ignore[attr-defined]
        required = meta.get("requires_module")
        if required and not _module_available(required):
            logger.info(
                "Skipping capability %s: optional module %r is not installed",
                name,
                required,
            )
            continue
        plugin = meta.get("requires_plugin")
        if plugin:
            if enabled is None:
                enabled = _enabled_plugins()
            if plugin not in enabled:
                logger.info(
                    "Skipping capability %s: plugin %r is not enabled", name, plugin
                )
                continue
        handlers[name] = fn
    return handlers


# ─── Built-in handlers ───────────────────────────────────────────────


@capability(
    name="speaker.speak",
    description="Speak text aloud using text-to-speech on the local speakers",
    params_schema={
        "text": "(required) The text content to speak aloud",
        "prompt": "(optional) Describe the emotion and tone, e.g. 'cheerful and warm'",
    },
)
async def handle_speaker_speak(params: dict[str, Any]) -> dict[str, Any]:
    """Use local TTS to speak text through the system speakers."""
    text = params.get("text", "")
    prompt = params.get("prompt", "")

    if not text:
        return {"error": "No text provided"}

    from suzent.config import CONFIG
    from suzent.core.role_router import get_role_router
    from suzent.voice.audio_io import SoundDeviceSink
    from suzent.voice.settings import get_voice_settings
    from suzent.voice.speech import SpeechOutput

    voice_settings = get_voice_settings()
    role_tts_model = get_role_router().get_model_id("tts")
    tts_model = role_tts_model or CONFIG.tts_model or "openai/tts-1"
    api_voice = voice_settings.voice if voice_settings.engine == "api" else ""
    if role_tts_model:
        # Leave empty when unset so synthesize_api_tts applies the provider's default
        # (e.g. "Kore" for Gemini, "alloy" for OpenAI).
        tts_voice = api_voice
    else:
        tts_voice = api_voice or CONFIG.tts_voice or ""

    sink = SoundDeviceSink(sample_rate=24000)
    try:
        speech = SpeechOutput(
            audio_sink=sink,
            tts_model=tts_model,
            tts_voice=tts_voice,
            output_rate=24000,
        )
        await speech.speak(text, prompt=prompt)
        return {"spoke": text}
    finally:
        sink.close()


@capability(
    name="camera.snap",
    description="Capture a photo from the default webcam and save to a temp file",
    params_schema={
        "format": "(optional) Image format: 'png' or 'jpg' (default: png)",
    },
    requires_module="cv2",
    requires_plugin="camera",
)
async def handle_camera_snap(params: dict[str, Any]) -> dict[str, Any]:
    """Capture a frame from the default camera."""
    fmt = params.get("format", "png")
    if fmt not in ("png", "jpg", "jpeg"):
        fmt = "png"

    def _capture() -> str:
        try:
            import cv2
        except ImportError as e:
            raise RuntimeError(
                "Camera support is not installed. Run `suzent plugin install camera`."
            ) from e

        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            raise RuntimeError("Cannot open camera")
        try:
            ret, frame = cap.read()
            if not ret:
                raise RuntimeError("Failed to capture frame")

            suffix = ".jpg" if fmt in ("jpg", "jpeg") else ".png"
            path = Path(tempfile.mktemp(suffix=suffix, prefix="suzent_snap_"))
            cv2.imwrite(str(path), frame)
            return str(path)
        finally:
            cap.release()

    path = await asyncio.to_thread(_capture)
    return {"file": path, "format": fmt}


# NOTE: agent.run was removed. Triggering a device's agent now goes through the
# Suzent channel (POST /channels/suzent/inbound), not a node capability. Node
# capabilities are for device hardware (speaker, camera). See
# docs/08-developing/protocols/node-protocol.md (Peer agents).


# ─── Durable device-token persistence (node side) ────────────────────


def _device_token_path():
    from suzent.config import USER_CONFIG_DIR

    return USER_CONFIG_DIR / "node_host_devices.json"


def _load_device_token(gateway_url: str) -> str:
    """Load this node's saved per-device token for a given gateway, if any."""
    try:
        path = _device_token_path()
        if not path.exists():
            return ""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return (data.get("tokens", {}) or {}).get(gateway_url, "")
    except Exception as e:
        logger.warning(f"Could not load device token: {e}")
        return ""


def _save_device_token(gateway_url: str, token: str) -> None:
    """Persist a per-device token keyed by gateway URL."""
    try:
        path = _device_token_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if path.exists():
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        data.setdefault("tokens", {})[gateway_url] = token
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.warning(f"Could not persist device token: {e}")


# ─── Node host core ──────────────────────────────────────────────────


class NodeHost:
    """WebSocket client that connects to Suzent as a local node.

    Args:
        gateway_url: WebSocket URL of the Suzent server node endpoint.
        display_name: Human-readable name for this node.
        platform: Platform identifier (e.g., "win32", "darwin", "linux").
        capabilities: List of capability names to advertise. If None, all
            registered handlers are advertised.
    """

    def __init__(
        self,
        gateway_url: str = DEFAULT_GATEWAY_URL,
        display_name: str = DEFAULT_DISPLAY_NAME,
        platform: str = DEFAULT_PLATFORM,
        capabilities: list[str] | None = None,
    ):
        self.gateway_url = gateway_url
        self.display_name = display_name
        self.platform = platform
        # Durable per-device token from a prior approval, presented on connect.
        self.device_token = _load_device_token(gateway_url)
        self._stop = False
        self._node_id: str | None = None
        # Observable state for the outbound-connection UI:
        # idle | connecting | pending | connected | reconnecting | error | stopped
        self.status: str = "idle"
        self.pairing_code: str | None = None
        self.last_error: str | None = None

        # Filter handlers to requested capabilities
        self._capability_filter = capabilities
        self._handlers = available_handlers(capabilities)
        self._ws = None  # the live connection, while one is open

    @property
    def node_id(self) -> str | None:
        return self._node_id

    async def refresh_capabilities(self) -> list[str]:
        """Recompute capabilities, e.g. after a plugin installed OpenCV.

        The server only learns capabilities from the connect handshake, so when
        they change on a live connection this closes it; ``run()`` reconnects
        at once and the new handshake advertises the new set.
        Returns the capability names now advertised.
        """
        refresh_import_caches()  # find_spec caches directory listings
        handlers = available_handlers(self._capability_filter)
        changed = handlers.keys() != self._handlers.keys()
        self._handlers = handlers
        if changed and self._ws is not None:
            logger.info("Capabilities changed; reconnecting to re-advertise them")
            await self._ws.close()
        return list(handlers)

    def _build_connect_message(self) -> dict[str, Any]:
        """Build the handshake message."""
        caps = []
        for fn in self._handlers.values():
            meta = fn._capability_meta  # type: ignore[attr-defined]
            caps.append(
                {
                    "name": meta["name"],
                    "description": meta["description"],
                    "params_schema": meta["params_schema"],
                }
            )

        return {
            "type": "connect",
            "display_name": self.display_name,
            "platform": self.platform,
            "capabilities": caps,
            "device_token": self.device_token,
        }

    async def _handle_invoke(self, ws, data: dict[str, Any]) -> None:
        """Dispatch an invoke message to the matching handler."""
        request_id = data.get("request_id", "")
        command = data.get("command", "")
        params = data.get("params", {})

        handler = self._handlers.get(command)
        if not handler:
            await ws.send(
                json.dumps(
                    {
                        "type": "result",
                        "request_id": request_id,
                        "success": False,
                        "error": f"Unknown command: {command}",
                    }
                )
            )
            return

        try:
            logger.info(f"⚡ Invoking {command}")
            result = await handler(params)
            await ws.send(
                json.dumps(
                    {
                        "type": "result",
                        "request_id": request_id,
                        "success": True,
                        "result": result,
                    }
                )
            )
        except Exception as e:
            logger.error(f"Handler error for {command}: {e}")
            await ws.send(
                json.dumps(
                    {
                        "type": "result",
                        "request_id": request_id,
                        "success": False,
                        "error": str(e),
                    }
                )
            )

    async def run_once(self) -> None:
        """Connect, handshake, and run the message loop until disconnect."""
        logger.info(f"🔌 Connecting to {self.gateway_url} ...")
        self.status = "connecting"

        async with websockets.connect(self.gateway_url) as ws:
            self._ws = ws  # cleared by run() once this connection ends
            # Handshake — may receive a "pending" while awaiting operator
            # approval (approve mode) before "connected" or "error".
            await ws.send(json.dumps(self._build_connect_message()))

            while True:
                resp = json.loads(await ws.recv())
                rtype = resp.get("type")

                if rtype == "pending":
                    code = resp.get("pairing_code", "")
                    self.status = "pending"
                    self.pairing_code = code
                    logger.info(
                        f"⏳ Awaiting approval. Share this code with the operator: "
                        f"{code}  (approve with: suzent node approve {code})"
                    )
                    continue  # keep waiting for connected/error

                if rtype == "error":
                    # Auth rejections are fatal — reconnecting would just spam.
                    raise NodeAuthError(resp.get("message") or "Handshake rejected")

                if rtype == "connected":
                    self._node_id = resp.get("node_id")
                    self.status = "connected"
                    self.pairing_code = None
                    self.last_error = None
                    new_token = resp.get("device_token") or ""
                    if new_token and new_token != self.device_token:
                        self.device_token = new_token
                        _save_device_token(self.gateway_url, new_token)
                        logger.info("🔐 Device approved; saved durable token.")
                    break

                raise ConnectionError(f"Unexpected handshake message: {rtype}")

            cap_names = ", ".join(self._handlers.keys())
            logger.info(
                f"✅ Connected as '{self.display_name}' "
                f"(id={self._node_id}, capabilities=[{cap_names}])"
            )

            # Message loop
            async for message in ws:
                if self._stop:
                    break

                data = json.loads(message)
                msg_type = data.get("type")

                if msg_type == "invoke":
                    await self._handle_invoke(ws, data)
                elif msg_type == "ping":
                    await ws.send(json.dumps({"type": "pong"}))
                else:
                    logger.debug(f"Unhandled message type: {msg_type}")

    async def run(self) -> None:
        """Run with automatic reconnection."""
        # Load stored API keys into os.environ so capabilities that call
        # providers (e.g. speaker.speak → litellm TTS) find their keys. The node
        # host is a separate process from the main server, which does this on its
        # own startup; without it, TTS/etc. fail with "API key not valid".
        try:
            from suzent.core.secrets import get_secret_manager

            n = get_secret_manager().inject_all_to_env()
            if n:
                logger.info(f"🔑 Loaded {n} stored secret(s) into env")
        except Exception as e:
            logger.warning(f"Could not load stored secrets: {e}")

        while not self._stop:
            try:
                try:
                    await self.run_once()
                finally:
                    self._ws = None
            except NodeAuthError as e:
                self.status = "error"
                self.last_error = str(e)
                self.pairing_code = None
                logger.error(
                    f"⛔ Connection rejected by server: {e}. Not retrying. "
                    f"Wait for the operator to approve this device."
                )
                break
            except (ConnectionError, OSError) as e:
                if self._stop:
                    break
                self.status = "reconnecting"
                self.last_error = str(e)
                logger.warning(
                    f"⚠️  Disconnected: {e}. Reconnecting in {RECONNECT_DELAY}s..."
                )
                await asyncio.sleep(RECONNECT_DELAY)
            except websockets.exceptions.ConnectionClosed as e:
                if self._stop:
                    break
                self.status = "reconnecting"
                self.last_error = str(e)
                logger.warning(
                    f"⚠️  Connection closed: {e}. Reconnecting in {RECONNECT_DELAY}s..."
                )
                await asyncio.sleep(RECONNECT_DELAY)
            except Exception as e:
                # Anything else (bad URL, DNS failure, handshake error): surface
                # it instead of crashing the task silently, then retry.
                if self._stop:
                    break
                self.status = "reconnecting"
                self.last_error = f"{type(e).__name__}: {e}"
                logger.warning(
                    f"⚠️  Connection error: {e}. Reconnecting in {RECONNECT_DELAY}s..."
                )
                await asyncio.sleep(RECONNECT_DELAY)

        if self._stop:
            self.status = "stopped"
        logger.info("🛑 Node host stopped.")

    def stop(self) -> None:
        """Signal the host to stop."""
        self._stop = True


# ─── CLI entry point ─────────────────────────────────────────────────


def main():
    """Start the node host from the command line."""
    import argparse

    parser = argparse.ArgumentParser(description="Suzent local node host")
    parser.add_argument("--name", default=DEFAULT_DISPLAY_NAME, help="Display name")
    parser.add_argument("--url", default=DEFAULT_GATEWAY_URL, help="Gateway WS URL")
    parser.add_argument(
        "--capabilities",
        default=None,
        help="Comma-separated capability filter (default: all)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    caps = args.capabilities.split(",") if args.capabilities else None
    host = NodeHost(
        gateway_url=args.url,
        display_name=args.name,
        capabilities=caps,
    )

    # Graceful shutdown on Ctrl+C
    def _signal_handler(sig, frame):
        logger.info("Shutting down...")
        host.stop()

    signal.signal(signal.SIGINT, _signal_handler)

    asyncio.run(host.run())


if __name__ == "__main__":
    main()
