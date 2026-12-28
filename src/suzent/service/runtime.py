"""Foreground entry point used by operating-system service managers."""

from __future__ import annotations

import os
import runpy
import sys

from suzent.config.paths import bundled_resources_dir

# An installed app ships every .pyc. Writing more would change the signed app
# bundle on macOS and break its code seal; service definitions written by
# older versions start Python without -B, so this has to happen here.
if bundled_resources_dir():
    sys.dont_write_bytecode = True

from suzent.config import DEFAULT_PORT, SERVICE_LOG_PATH
from suzent.logger import logger
from suzent.service.state import ServiceInstanceLock

# The server's own exit path ends with os._exit, which skips the finally below,
# so a restart releases the lock through this first.
_active_lock: ServiceInstanceLock | None = None


def release_active_lock() -> None:
    """Release the running service's lock, if this process holds one."""
    if _active_lock is not None:
        _active_lock.release()


def run_service() -> None:
    """Run the normal Suzent server under a service lifetime lock."""
    os.environ["SUZENT_RUN_MODE"] = "service"
    os.environ.setdefault("SUZENT_HOST", "127.0.0.1")
    os.environ.setdefault("SUZENT_PORT", str(DEFAULT_PORT))
    # The console reads this file to answer "what did the host do before it
    # stopped talking to me", so the service writes it on every platform
    # rather than relying on the service manager to capture stdout -- systemd
    # sends stdout to the journal, and Windows discards it.
    os.environ.setdefault("LOG_FILE", str(SERVICE_LOG_PATH))
    port = int(os.environ["SUZENT_PORT"])

    global _active_lock
    lock = ServiceInstanceLock(port=port)
    try:
        state = lock.acquire()
    except RuntimeError as exc:
        logger.error("Suzent service could not acquire its instance lock: {}", exc)
        raise SystemExit(73) from exc
    os.environ["SUZENT_SERVICE_CONTROL_TOKEN"] = state.control_token
    _active_lock = lock
    logger.info("Suzent service starting with PID {} on port {}", state.pid, port)
    try:
        # alter_sys makes the server the real `__main__`, so it can register
        # itself as `suzent.server` for the routes that import it.
        runpy.run_module("suzent.server", run_name="__main__", alter_sys=True)
    finally:
        lock.release()
        logger.info("Suzent service stopped")
    if os.environ.pop("SUZENT_SERVICE_RECYCLE", "") == "1":
        raise SystemExit(75)


if __name__ == "__main__":
    run_service()
