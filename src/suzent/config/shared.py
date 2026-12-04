"""Settings shared through the memory vault.

`config.yaml` (preferences, memory settings, provider setup and model roles),
`default.yaml` (hand-edited defaults) and `providers.user.json` (providers the
user added) live in the vault's `sovereign-brain/config/`, beside the agent's
core files, so every computer that shares the vault shares them.
`local.yaml` and everything else in `~/.suzent/config/` stay on this computer,
and API keys stay in the system keyring.

The vault's location must not depend on anything stored in the vault, so it is
read from `local.yaml` alone, the file the vault picker writes.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from suzent.config import paths
from suzent.logger import get_logger

logger = get_logger(__name__)

SHARED_CONFIG_FILES = ("config.yaml", "default.yaml", "providers.user.json")
SHARED_CONFIG_REL = Path("sovereign-brain") / "config"
MOVED_SUFFIX = ".moved-to-vault"
# Settings that describe this computer. They never go into the vault; a shared
# file that has them (an older default.yaml) leaves them to local.yaml.
LOCAL_KEYS = frozenset(
    {
        "notebook_dir",
        "sandbox_volumes",
        "sandbox_data_path",
        "workspace_root",
        "lancedb_uri",
        "resume_after_restart",
        "voice_settings",
        "server_url",
        "host",
        "port",
    }
)
# Preferences (config.yaml's user_preferences) that describe this computer; they
# live in local.yaml's user_preferences instead.
LOCAL_PREFERENCES = frozenset(
    {"sandbox_volumes", "sandbox_data_path", "workspace_root", "lancedb_uri"}
)
_NOTEBOOK_MOUNT = ":/mnt/notebook"


def read_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        logger.debug("Could not read {}: {}", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            yaml.safe_dump(data, fh, sort_keys=False, allow_unicode=True)
        Path(tmp).replace(path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _config_dir(config_dir: Path | None) -> Path:
    return config_dir if config_dir is not None else paths.USER_CONFIG_DIR


def vault_dir(config_dir: Path | None = None) -> Path:
    """Where this computer keeps its vault, from local.yaml only."""
    config_dir = _config_dir(config_dir)
    local = read_yaml(config_dir / "local.yaml")
    for volume in local.get("sandbox_volumes") or []:
        if isinstance(volume, str) and _NOTEBOOK_MOUNT in volume:
            host = volume.split(_NOTEBOOK_MOUNT, 1)[0]
            if host:
                return Path(host).expanduser()
    notebook = local.get("notebook_dir")
    if isinstance(notebook, str) and notebook.strip():
        return Path(notebook).expanduser()
    # The default vault sits beside the config folder, in the data dir.
    return config_dir.parent / "notebook"


def shared_config_dir(config_dir: Path | None = None) -> Path | None:
    """The vault's settings folder, or None while there is no vault folder."""
    vault = vault_dir(config_dir)
    return vault / SHARED_CONFIG_REL if vault.is_dir() else None


def _merge(base: dict[str, Any], winner: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in winner.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _bring_into_vault(name: str, shared_dir: Path, config_dir: Path) -> None:
    """Move this computer's copy of a shared file into the vault, once.

    Its computer-specific keys go to local.yaml. When the vault already has the
    file (another computer brought it), the vault's values win and this
    computer's fill in what the vault lacks. The old file stays beside the
    others as `<name>.moved-to-vault`, unread.
    """
    local_file = config_dir / name
    if not local_file.is_file():
        return
    target = shared_dir / name
    if local_file.suffix == ".json":
        # Custom providers: the vault's list wins once another computer brought one.
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local_file, target)
        os.replace(local_file, local_file.with_name(name + MOVED_SUFFIX))
        logger.info("Moved {} into the memory vault", name)
        return
    data = read_yaml(local_file)
    own = {k: v for k, v in data.items() if str(k).lower() in LOCAL_KEYS}
    shared = {k: v for k, v in data.items() if str(k).lower() not in LOCAL_KEYS}
    prefs = shared.get("user_preferences")
    if isinstance(prefs, dict) and LOCAL_PREFERENCES & set(prefs):
        own["user_preferences"] = {
            k: v for k, v in prefs.items() if k in LOCAL_PREFERENCES
        }
        shared["user_preferences"] = {
            k: v for k, v in prefs.items() if k not in LOCAL_PREFERENCES
        }
    if own:
        local_yaml = config_dir / "local.yaml"
        write_yaml(local_yaml, _merge(own, read_yaml(local_yaml)))
    if target.exists():
        merged = _merge(shared, read_yaml(target))
        if merged != read_yaml(target):
            write_yaml(target, merged)
    else:
        write_yaml(target, shared)
    os.replace(local_file, local_file.with_name(name + MOVED_SUFFIX))
    logger.info("Moved {} into the memory vault", name)


def shared_config_file(name: str, config_dir: Path | None = None) -> Path:
    """Path of a shared settings file: in the vault when there is one."""
    config_dir = _config_dir(config_dir)
    local_file = paths.user_config_file(name, user_config_dir=config_dir)
    shared_dir = shared_config_dir(config_dir)
    if shared_dir is None:
        return local_file
    try:
        _bring_into_vault(name, shared_dir, config_dir)
    except OSError as exc:
        logger.warning("Could not move {} into the memory vault: {}", name, exc)
        return local_file
    return shared_dir / name


def shared_values(data: dict[str, Any]) -> dict[str, Any]:
    """A shared file's values without computer-specific keys."""
    return {k: v for k, v in data.items() if str(k).lower() not in LOCAL_KEYS}
