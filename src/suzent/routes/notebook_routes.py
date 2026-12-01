"""Where the notebook lives: status, picking a new folder, and moving there."""

import asyncio
import platform
import subprocess
import traceback
from dataclasses import asdict
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.logger import get_logger
from suzent.memory.lifecycle import resolve_notebook_dir
from suzent.memory.notebook_location import (
    LocationError,
    MergeMode,
    default_notebook_dir,
    detect_provider,
    inspect_folder,
    list_devices,
    notebook_health,
    switch_notebook,
)

logger = get_logger(__name__)

_switch_lock = asyncio.Lock()


def _status() -> dict:
    vault = Path(resolve_notebook_dir())
    health = notebook_health(vault) if vault.is_dir() else None
    return {
        "path": str(vault),
        "exists": vault.is_dir(),
        "isDefault": vault.resolve() == default_notebook_dir(),
        "provider": detect_provider(vault),
        "obsidian": (vault / ".obsidian").is_dir(),
        "conflicts": health.conflicts if health else 0,
        "onlineOnly": health.online_only if health else 0,
        "devices": [
            {
                "name": d.name,
                "thisDevice": d.this_device,
                "tidiedAt": d.tidied_at,
                "lastLog": d.last_log,
            }
            for d in list_devices(vault)
        ],
        "switching": _switch_lock.locked(),
    }


async def get_notebook_status(request: Request) -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_status))


def _path_from(data: object) -> Path | None:
    raw = data.get("path") if isinstance(data, dict) else None
    return Path(raw.strip()) if isinstance(raw, str) and raw.strip() else None


def _location_error(e: LocationError) -> JSONResponse:
    return JSONResponse({"error": str(e), "code": e.code}, status_code=400)


async def inspect_notebook_folder(request: Request) -> JSONResponse:
    target = _path_from(await request.json())
    if target is None:
        return JSONResponse({"error": "Path is required"}, status_code=400)
    try:
        inspection = await asyncio.to_thread(
            inspect_folder, target, Path(resolve_notebook_dir())
        )
    except LocationError as e:
        return _location_error(e)
    return JSONResponse(asdict(inspection))


async def set_notebook_location(request: Request) -> JSONResponse:
    data = await request.json()
    target = _path_from(data)
    if target is None:
        return JSONResponse({"error": "Path is required"}, status_code=400)
    try:
        mode = MergeMode(data.get("mode") or MergeMode.MERGE)
    except ValueError:
        return JSONResponse({"error": "Unknown mode"}, status_code=400)
    if _switch_lock.locked():
        return JSONResponse(
            {"error": "The notebook is already moving", "code": "busy"},
            status_code=409,
        )
    async with _switch_lock:
        try:
            report = await switch_notebook(target, mode)
        except LocationError as e:
            return _location_error(e)
        except OSError as e:
            logger.error(f"Moving the notebook failed: {traceback.format_exc()}")
            return JSONResponse({"error": str(e), "code": "io_error"}, status_code=500)
    logger.info(f"Notebook now at {target}")
    return JSONResponse({"report": report.to_dict(), "status": _status()})


async def open_notebook_folder(request: Request) -> JSONResponse:
    vault = Path(resolve_notebook_dir())
    if not vault.is_dir():
        return JSONResponse({"error": "Notebook folder not found"}, status_code=404)
    match platform.system():
        case "Windows":
            command = ["explorer", str(vault)]
        case "Darwin":
            command = ["open", str(vault)]
        case _:
            command = ["xdg-open", str(vault)]
    try:
        subprocess.Popen(command)
    except OSError as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return JSONResponse({"status": "success"})
