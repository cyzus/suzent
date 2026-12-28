"""Installer and local lockfile management for online MCP registry entries."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from suzent.config.paths import USER_CONFIG_DIR
from suzent.logger import get_logger
from suzent.registry.mcp_providers import (
    resolve_mcp_install_spec,
    suggest_local_mcp_name,
)
from suzent.registry.models import InstalledMcpRecord, RegistryLockfile

logger = get_logger(__name__)


def _lockfile_path(config_dir: Path | None = None) -> Path:
    return (config_dir or USER_CONFIG_DIR) / "registry_lock.json"


def load_lockfile(config_dir: Path | None = None) -> RegistryLockfile:
    path = _lockfile_path(config_dir)
    if not path.is_file():
        return RegistryLockfile()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return RegistryLockfile.model_validate(raw)
    except Exception as exc:
        logger.warning("Failed to load registry lockfile {}: {}", path, exc)
        return RegistryLockfile()


def save_lockfile(lockfile: RegistryLockfile, config_dir: Path | None = None) -> None:
    path = _lockfile_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, suffix=".tmp", encoding="utf-8"
    ) as tmp:
        tmp.write(lockfile.model_dump_json(indent=2))
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def install_mcp_from_registry(
    *,
    server: dict[str, Any],
    provider: str,
    kind: str,
    index: int = 0,
    local_name: str | None = None,
    env: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    args: dict[str, Any] | None = None,
    variables: dict[str, str] | None = None,
    enable: bool = False,
    config_dir: Path | None = None,
    probe: bool = True,
) -> dict[str, Any]:
    """Resolve an upstream MCP server entry, save to mcp_store, probe, and record lockfile."""
    from suzent.core import mcp_health, mcp_store

    registry_name = str(server.get("name") or "").strip()
    if not registry_name:
        raise ValueError("Server payload is missing 'name'")

    chosen_name = (local_name or "").strip() or suggest_local_mcp_name(registry_name)
    config = resolve_mcp_install_spec(
        server,
        kind=kind,
        index=index,
        env=env,
        headers=headers,
        args=args,
        variables=variables,
    )

    if not mcp_store.add(chosen_name, config, enabled=enable):
        raise FileExistsError(f"MCP server '{chosen_name}' already exists")

    lock = load_lockfile(config_dir)
    lock.mcp[chosen_name] = InstalledMcpRecord(
        local_name=chosen_name,
        registry_name=registry_name,
        provider=provider,
        version=str(server.get("version") or ""),
        installed_at=_now_iso(),
    )
    save_lockfile(lock, config_dir)

    # Probing launches the third-party package, so only do it once the user
    # has chosen to enable the server.
    probe_result: dict[str, Any] | None = None
    stored = mcp_store.get(chosen_name) or config
    if probe and enable:
        from suzent.agent_manager import probe_mcp_server

        try:
            probe_result = await probe_mcp_server(stored, timeout=15.0)
        except Exception as exc:
            logger.warning("Probe of MCP server '{}' failed: {}", chosen_name, exc)
            probe_result = {"ok": False, "error": str(exc)}
        if probe_result.get("ok"):
            mcp_health.forget(chosen_name)
        else:
            mcp_health.warm_up([stored])
    elif enable:
        mcp_health.warm_up([stored])

    logger.info(
        "Installed MCP server '{}' from {}:{}", chosen_name, provider, registry_name
    )
    return {
        "success": True,
        "name": chosen_name,
        "config": config,
        "probe": probe_result,
    }
