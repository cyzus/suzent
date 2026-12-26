"""The enoxian daemon on this computer, which Circles talks to.

enoxian keeps each Circle (a shared folder, its chat and tasks) and syncs it
end to end between members. Suzent does not reimplement any of that: it finds
the ``enox`` program the user installed, starts its daemon when needed, and
calls the daemon's loopback API with the token from enoxian's own folder, as
``suzent.identity.enoxian_local`` already does.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

from suzent.identity.enoxian_local import api_base, api_token, enoxian_home
from suzent.logger import get_logger

logger = get_logger(__name__)

TIMEOUT = httpx.Timeout(10.0, connect=3.0)
START_WAIT_SECONDS = 15.0


class DaemonError(RuntimeError):
    """The enoxian daemon could not be reached or started."""


def locate_enox() -> Path | None:
    """The ``enox`` program: an explicit override, then PATH, then the installer's folders."""
    if override := os.environ.get("SUZENT_ENOX_BIN"):
        path = Path(override)
        return path if path.is_file() else None
    name = "enox.exe" if sys.platform == "win32" else "enox"
    if found := shutil.which(name):
        return Path(found)
    candidates = [Path.home() / ".local" / "bin" / name, Path("/usr/local/bin") / name]
    if sys.platform == "win32" and (local := os.environ.get("LOCALAPPDATA")):
        candidates.append(Path(local) / "Programs" / "enoxian" / name)
    return next((p for p in candidates if p.is_file()), None)


def headers() -> dict[str, str]:
    secret = api_token()
    return {"Authorization": f"Bearer {secret}"} if secret else {}


async def is_running(client: httpx.AsyncClient) -> bool:
    if not api_token():
        return False
    try:
        response = await client.get(
            f"{api_base()}/circles", headers=headers(), timeout=3.0
        )
    except httpx.HTTPError:
        return False
    return response.status_code == 200


async def status() -> dict:
    enox = locate_enox()
    async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
        running = await is_running(client)
    return {
        "installed": enox is not None,
        "running": running,
        "home": str(enoxian_home()),
    }


async def start() -> None:
    """Start the daemon with ``enox start`` and wait until its API answers."""
    async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
        if await is_running(client):
            return
        enox = locate_enox()
        if enox is None:
            raise DaemonError("enox is not installed on this computer")
        logger.info(f"Starting the enoxian daemon with {enox}")
        result = await asyncio.to_thread(
            subprocess.run,
            [str(enox), "start"],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            raise DaemonError(
                (result.stderr or result.stdout).strip() or "enox start failed"
            )
        deadline = asyncio.get_running_loop().time() + START_WAIT_SECONDS
        while asyncio.get_running_loop().time() < deadline:
            if await is_running(client):
                logger.info("The enoxian daemon is up")
                return
            await asyncio.sleep(0.5)
    raise DaemonError("the enoxian daemon did not answer after starting")
