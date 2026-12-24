"""
Configuration-related API routes.

Handles configuration endpoints that provide frontend-consumable
application settings including user preferences, API keys, and provider management.
"""

import copy
import json
import os
import traceback
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import asyncio

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from suzent.config import CONFIG
from suzent.core.providers import (
    PROVIDER_REGISTRY,
    ProviderFactory,
    get_default_chat_model,
    get_effective_memory_config,
    get_enabled_models_from_db,
    get_starred_models_from_db,
    invalidate_default_model_cache,
)
from suzent.tools.registry import (
    get_builtin_tool_names,
    get_tool_capabilities,
    migrate_shell_tool_names,
)
from suzent import network_region
from suzent.database import get_database
from suzent.core.volume_metadata import refresh_volume_metadata
from suzent.logger import get_logger

logger = get_logger(__name__)


def get_resource_path(path: str) -> Path:
    """Get absolute path to resource, using PROJECT_DIR for bundled/dev mode."""
    from suzent.config import PROJECT_DIR

    return PROJECT_DIR / path


def _schedule_volume_metadata_refresh(volumes: list[str]) -> None:
    """Refresh volume metadata without blocking the request path."""
    if not volumes:
        return

    async def _refresh() -> None:
        try:
            db = get_database()
            await asyncio.to_thread(refresh_volume_metadata, db, volumes)
        except Exception as exc:
            logger.warning("Volume metadata refresh failed: {}", exc)

    try:
        asyncio.create_task(_refresh())
    except RuntimeError:
        try:
            refresh_volume_metadata(get_database(), volumes)
        except Exception as exc:
            logger.warning("Volume metadata refresh failed: {}", exc)


def _parse_role_models_blob(blob: str | None) -> dict[str, list[str]]:
    if not blob:
        return {}
    try:
        parsed = json.loads(blob)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}

    roles: dict[str, list[str]] = {}
    for role, value in parsed.items():
        if isinstance(value, dict):
            models = value.get("models", [])
        elif isinstance(value, list):
            models = value
        else:
            continue
        if isinstance(models, list):
            roles[role] = [m for m in models if isinstance(m, str) and m]
    return roles


def _save_role_models_blob(db: Any, roles: dict[str, list[str]]) -> None:
    blob = json.dumps({role: {"models": models} for role, models in roles.items()})
    db.save_api_key("_ROLE_MODELS_", blob)
    os.environ["_ROLE_MODELS_"] = blob

    from suzent.core.role_router import get_role_router

    get_role_router().replace_from_dict(roles)


def _autofill_chat_roles_from_models(db: Any, model_ids: list[str]) -> bool:
    """Fill empty chat roles after a provider is connected."""
    if not model_ids:
        return False

    api_keys = db.get_api_keys() or {}
    roles = _parse_role_models_blob(api_keys.get("_ROLE_MODELS_"))

    changed = False
    for role in ("primary", "cheap"):
        if not roles.get(role):
            roles[role] = list(model_ids)
            changed = True

    if not roles.get("vision"):
        try:
            from suzent.core.model_registry import get_model_registry

            registry = get_model_registry()
            primary_has_vision = any(
                registry.supports_vision(m) for m in roles.get("primary", [])
            )
            vision_models = (
                []
                if primary_has_vision
                else [m for m in model_ids if registry.supports_vision(m)]
            )
        except Exception:
            vision_models = []
        if vision_models:
            roles["vision"] = vision_models
            changed = True

    if changed:
        _save_role_models_blob(db, roles)
    return changed


def _first_newly_enabled_provider_models(
    old_config: dict[str, Any], new_config: dict[str, Any]
) -> list[str]:
    """Return enabled models for the first provider that just gained models."""
    for provider in PROVIDER_REGISTRY:
        pid = provider.id
        old_models = old_config.get(pid, {}).get("enabled_models") or []
        new_models = new_config.get(pid, {}).get("enabled_models") or []
        if not old_models and new_models:
            return [m for m in new_models if isinstance(m, str) and m]
    return []


async def get_config(request: Request) -> JSONResponse:
    """Return frontend-consumable configuration merged with user preferences."""
    # Building it can import every tool module the first time, and while the
    # startup warmer holds the import lock the event loop would wait on it too.
    return JSONResponse(await asyncio.to_thread(_frontend_config))


def _model_without_key(model: str | None, default_model: str | None) -> dict | None:
    """The saved model and its provider, when this computer has no key for it."""
    if not model or not default_model or "/" not in model or model == default_model:
        return None
    from suzent.core.providers.catalog import PROVIDER_REGISTRY
    from suzent.core.providers.helpers import get_configured_provider_ids

    prefix = model.split("/", 1)[0]
    spec = next((p for p in PROVIDER_REGISTRY if prefix in (p.id, *p.aliases)), None)
    if spec is None or prefix in get_configured_provider_ids():
        return None
    return {"wanted": model, "provider": spec.label, "using": default_model}


def _frontend_config() -> dict[str, Any]:
    from suzent.core.context_compressor import resolve_context_limit
    from suzent.core.model_factory import resolve_thinking_support

    db = get_database()
    user_prefs = db.get_user_preferences()

    sandbox_enabled = getattr(CONFIG, "sandbox_enabled", False)
    sandbox_volumes = CONFIG.sandbox_volumes or []
    available_models = get_enabled_models_from_db()
    starred_models = get_starred_models_from_db()
    default_model = get_default_chat_model()
    mem_config = get_effective_memory_config()
    embedding_model = mem_config["embedding_model"]
    extraction_model = mem_config["extraction_model"]

    data: dict[str, Any] = {
        "title": CONFIG.title,
        "models": available_models,
        "starredModels": starred_models,
        "defaultModel": default_model,
        "agents": CONFIG.agent_options,
        # SkillTool used to be filtered out of both lists because it had no
        # capability group and was equipped behind the user's back. It is a
        # builtin now, so it belongs in the catalog -- shown, and locked on.
        # A catalog pinned in config predates the builtin flag, so union rather
        # than trust it: a locked tool missing from the picker while the agent
        # equips it is the one combination the user cannot make sense of.
        "tools": list(
            dict.fromkeys([*CONFIG.ensure_tool_options(), *get_builtin_tool_names()])
        ),
        "toolCapabilities": get_tool_capabilities(),
        "defaultTools": list(
            dict.fromkeys([*CONFIG.default_tools, *get_builtin_tool_names()])
        ),
        "builtinTools": get_builtin_tool_names(),
        "codeTag": CONFIG.code_tag,
        "userId": CONFIG.user_id,
        "globalSandboxVolumes": sandbox_volumes,
        "sandboxEnabled": sandbox_enabled,
        "defaultPermissionMode": CONFIG.default_permission_mode,
        "resumeAfterRestart": CONFIG.resume_after_restart,
        "vectorMemoryEnabled": CONFIG.vector_memory_enabled,
        # The context budget per model, so the panel can follow the model selector
        # immediately instead of waiting for a turn to report one. `default_model`
        # is only the last-resort fallback — it is not the chat's chosen model.
        "contextWindows": {
            model_id: resolve_context_limit(model_id) for model_id in available_models
        },
        "modelThinkingSupport": {
            model_id: resolve_thinking_support(model_id)
            for model_id in available_models
        },
        "maxContextTokens": resolve_context_limit(default_model),
        "embeddingModel": CONFIG.embedding_model,
        "extractionModel": CONFIG.extraction_model,
        "volumeMetadata": db.get_volume_metadata(sandbox_volumes),
    }

    if user_prefs:
        data["userPreferences"] = {
            "model": user_prefs.model,
            "agent": user_prefs.agent,
            "tools": (
                migrate_shell_tool_names(user_prefs.tools)
                if isinstance(user_prefs.tools, list)
                else user_prefs.tools
            ),
            "memory_enabled": user_prefs.memory_enabled,
            "thinking": user_prefs.thinking,
            "sandbox_enabled": user_prefs.sandbox_enabled,
            "sandbox_volumes": user_prefs.sandbox_volumes,
            "code_mode": user_prefs.code_mode,
            "embedding_model": embedding_model,
            "extraction_model": extraction_model,
        }
        if user_prefs.sandbox_volumes:
            data["userPreferences"]["volume_metadata"] = db.get_volume_metadata(
                user_prefs.sandbox_volumes
            )
        fallback = _model_without_key(user_prefs.model, default_model)
        if fallback:
            # Settings synced from another computer can name a model whose key
            # this computer doesn't have yet: start chats on one it can run.
            data["modelFallback"] = fallback
            data["userPreferences"]["model"] = default_model
    else:
        # Even if no user_prefs, provide memory config defaults
        data["userPreferences"] = {
            "embedding_model": embedding_model,
            "extraction_model": extraction_model,
        }

    return data


async def save_preferences(request: Request) -> JSONResponse:
    """Save user preferences to the database."""
    data = await request.json()

    db = get_database()

    # Save user preferences (non-memory settings)
    selected_tools = data.get("tools")
    if isinstance(selected_tools, list):
        selected_tools = migrate_shell_tool_names(selected_tools)

    success = db.save_user_preferences(
        model=data.get("model"),
        agent=data.get("agent"),
        tools=selected_tools,
        memory_enabled=data.get("memory_enabled"),
        thinking=data.get("thinking"),
        sandbox_enabled=data.get("sandbox_enabled"),
        sandbox_volumes=data.get("sandbox_volumes"),
        code_mode=data.get("code_mode"),
    )
    if success and data.get("sandbox_volumes") is not None:
        _schedule_volume_metadata_refresh(data.get("sandbox_volumes") or [])

    # Save memory configuration separately
    if (
        data.get("embedding_model") is not None
        or data.get("extraction_model") is not None
    ):
        db.save_memory_config(
            embedding_model=data.get("embedding_model"),
            extraction_model=data.get("extraction_model"),
        )

    if success:
        return JSONResponse({"success": True})
    return JSONResponse({"error": "Failed to save preferences"}, status_code=500)


async def save_default_permission_mode(request: Request) -> JSONResponse:
    """Persist the default permission mode used by new chats."""
    data = await request.json()
    mode = str(data.get("mode") or "").strip().lower()
    if mode not in {"default", "auto", "full_access"}:
        return JSONResponse(
            {
                "error": "Invalid default permission mode",
                "validModes": ["default", "auto", "full_access"],
            },
            status_code=400,
        )

    try:
        from suzent.config import PROJECT_DIR, USER_CONFIG_DIR
        from suzent.permissions.loader import persist_default_permission_mode

        persist_default_permission_mode(
            PROJECT_DIR,
            logger,
            mode,
            user_config_dir=USER_CONFIG_DIR,
        )
        CONFIG.default_permission_mode = mode
        return JSONResponse({"mode": mode})
    except Exception as exc:
        logger.warning("Failed to persist default permission mode: {}", exc)
        return JSONResponse(
            {"error": "Failed to persist default permission mode"},
            status_code=500,
        )


def _get_default_config_path() -> Path:
    from suzent.config.shared import shared_config_file

    return shared_config_file("default.yaml")


def _load_default_config_file() -> dict[str, Any]:
    path = _get_default_config_path()
    if not path.exists():
        return {}

    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "PyYAML is required to update global sandbox mounts"
        ) from exc

    with path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}

    if not isinstance(data, dict):
        raise ValueError("config/default.yaml must contain a mapping at the root")
    return data


def _save_default_config_file(config_data: dict[str, Any]) -> None:
    path = _get_default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "PyYAML is required to update global sandbox mounts"
        ) from exc

    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(config_data, file, sort_keys=False, allow_unicode=False)


def _load_local_config_file() -> dict[str, Any]:
    from suzent.core.user_config import get_local_config_path

    path = get_local_config_path()
    if not path.exists():
        return {}
    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "PyYAML is required to update global sandbox mounts"
        ) from exc
    with path.open("r", encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError("config/local.yaml must contain a mapping at the root")
    return data


def _save_local_config_file(config_data: dict[str, Any]) -> None:
    from suzent.core.user_config import get_local_config_path

    path = get_local_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import yaml  # type: ignore
    except Exception as exc:
        raise RuntimeError(
            "PyYAML is required to update global sandbox mounts"
        ) from exc
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(config_data, file, sort_keys=False, allow_unicode=False)


def _normalize_sandbox_volumes(raw_volumes: Any) -> list[str]:
    if not isinstance(raw_volumes, list):
        raise ValueError("sandbox_volumes must be an array of strings")

    normalized: list[str] = []
    seen: set[str] = set()
    for volume in raw_volumes:
        if not isinstance(volume, str):
            raise ValueError("sandbox_volumes must contain only strings")

        cleaned = volume.strip()
        if not cleaned or cleaned in seen:
            continue

        normalized.append(cleaned)
        seen.add(cleaned)

    return normalized


async def save_global_sandbox_config(request: Request) -> JSONResponse:
    """Persist global sandbox settings to the machine-local config file.

    sandbox_volumes are machine-specific (host paths differ per device) and must
    live in ~/.suzent/config/local.yaml, which the loader merges LAST and which is
    never synced across devices. Writing them to default.yaml would be silently
    overridden by local.yaml on the next restart.
    """
    try:
        payload = await request.json()
        sandbox_volumes = _normalize_sandbox_volumes(payload.get("sandbox_volumes", []))

        config_data = _load_local_config_file()
        config_data["sandbox_volumes"] = sandbox_volumes
        _save_local_config_file(config_data)

        # Keep runtime config in sync without requiring restart.
        CONFIG.sandbox_volumes = sandbox_volumes
        db = get_database()
        _schedule_volume_metadata_refresh(sandbox_volumes)

        return JSONResponse(
            {
                "success": True,
                "globalSandboxVolumes": sandbox_volumes,
                "volumeMetadata": db.get_volume_metadata(sandbox_volumes),
            }
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


async def save_resume_after_restart(request: Request) -> JSONResponse:
    """Turn continuing interrupted runs after a restart on or off, on this machine."""
    try:
        payload = await request.json()
    except Exception:
        payload = None
    enabled = payload.get("enabled") if isinstance(payload, dict) else None
    if not isinstance(enabled, bool):
        return JSONResponse({"error": "enabled_must_be_boolean"}, status_code=400)
    try:
        config_data = _load_local_config_file()
        config_data["resume_after_restart"] = enabled
        _save_local_config_file(config_data)
    except (OSError, RuntimeError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
    CONFIG.resume_after_restart = enabled
    return JSONResponse({"success": True, "resumeAfterRestart": enabled})


async def save_vector_memory(request: Request) -> JSONResponse:
    """Turn embedding-based memory search on or off, on this machine."""
    try:
        payload = await request.json()
    except Exception:
        payload = None
    enabled = payload.get("enabled") if isinstance(payload, dict) else None
    if not isinstance(enabled, bool):
        return JSONResponse({"error": "enabled_must_be_boolean"}, status_code=400)
    try:
        config_data = _load_local_config_file()
        config_data["vector_memory_enabled"] = enabled
        _save_local_config_file(config_data)
    except (OSError, RuntimeError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
    CONFIG.vector_memory_enabled = enabled

    from suzent.memory import lifecycle

    lifecycle.apply_embedding_settings()
    return JSONResponse({"success": True, "vectorMemoryEnabled": enabled})


# Providers that work without a VPN from mainland China, in the order a new
# user there should see them.
_CHINA_FIRST = (
    "deepseek",
    "dashscope",
    "moonshot",
    "kimi_code",
    "zhipuai",
    "bailian_plan",
    "tencent",
    "volcengine",
    "stepfun",
    "qianfan",
    "huaweicloud",
    "minimax",
    "xiaomi_mimo",
    "ollama",
)


def _display_order(specs):
    """The registry order, with China-reachable providers first in China mode."""
    if not network_region.china_mode():
        return list(specs)
    rank = {provider_id: i for i, provider_id in enumerate(_CHINA_FIRST)}
    return sorted(specs, key=lambda spec: rank.get(spec.id, len(rank)))


async def get_api_keys_status(request: Request) -> JSONResponse:
    """Get configured providers and their status with masked secrets."""
    try:
        from suzent.core.secrets import get_secret_manager

        sm = get_secret_manager()

        db = get_database()
        api_keys = db.get_api_keys() or {}

        provider_config_blob = api_keys.get("_PROVIDER_CONFIG_")
        custom_config: dict[str, Any] = {}
        if provider_config_blob:
            try:
                custom_config = json.loads(provider_config_blob)
            except json.JSONDecodeError:
                pass

        providers = []
        for spec in _display_order(PROVIDER_REGISTRY):
            provider_id = spec.id
            user_conf = custom_config.get(provider_id, {})

            provider_data: dict[str, Any] = {
                "id": provider_id,
                "label": spec.label,
                "logo_url": spec.logo_url,
                "key_url": spec.key_url,
                "default_models": spec.default_models,
                "user_defined": spec.user_defined,
                "regions": spec.regions,
                "region_label": spec.region_label,
                "group": spec.group,
                "split_accounts": spec.split_accounts,
                "fields": [],
                "models": [],
            }

            for field in spec.fields:
                key = field["key"]
                # Use SecretManager to check all sources
                val = sm.get(key)
                source = sm.get_source(key)

                display_val = ""
                if val:
                    if field["type"] == "secret":
                        if source == "env":
                            display_val = (
                                "Set in env"
                                if len(val) < 8
                                else f"{val[:4]}...{val[-4:]} (env)"
                            )
                        else:
                            display_val = (
                                f"{val[:4]}...{val[-4:]}" if len(val) >= 8 else "••••"
                            )
                    else:
                        display_val = val

                provider_data["fields"].append(
                    {
                        "key": key,
                        "label": field["label"],
                        "placeholder": field["placeholder"],
                        "type": field["type"],
                        "value": display_val,
                        "isSet": bool(val),
                        "source": source,
                    }
                )

            from suzent.core.providers.helpers import _normalize_provider_model_id

            raw_starred = (
                user_conf.get("starred_models", [])
                if "starred_models" in user_conf
                else []
            )
            enabled_models = {
                norm
                for m in raw_starred
                if (norm := _normalize_provider_model_id(provider_id, m)) is not None
            }
            custom_models_list = [
                norm
                for m in user_conf.get("custom_models", [])
                if (norm := _normalize_provider_model_id(provider_id, m)) is not None
            ]

            from suzent.core.model_registry import list_provider_chat_models
            from suzent.core.providers.base import Model

            known_ids = list_provider_chat_models(provider_id)
            default_map = {m["id"]: m.get("name", m["id"]) for m in spec.default_models}
            discovered_models = []
            seen_ids: set[str] = set()
            for m in spec.default_models:
                mid = m["id"]
                seen_ids.add(mid)
                discovered_models.append(
                    _model_details(Model(id=mid, name=m.get("name", mid)))
                )
            for mid in known_ids:
                if mid in seen_ids:
                    continue
                seen_ids.add(mid)
                short_name = default_map.get(
                    mid,
                    mid.split("/", 1)[1] if mid.startswith(f"{provider_id}/") else mid,
                )
                discovered_models.append(_model_details(Model(id=mid, name=short_name)))
            provider_data["models"] = discovered_models

            provider_data["user_config"] = {
                "enabled_models": list(enabled_models),
                "custom_models": custom_models_list,
            }

            providers.append(provider_data)

        return JSONResponse(
            {"providers": providers, "china_mode": network_region.china_mode()}
        )
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def save_api_keys(request: Request) -> JSONResponse:
    """Save API keys via SecretManager and inject into runtime environment."""
    try:
        from suzent.core.secrets import get_secret_manager

        sm = get_secret_manager()

        data = await request.json()
        keys = data.get("keys", {})

        db = get_database()
        count = 0

        # Track which provider field keys are being set/cleared
        newly_set_keys: set[str] = set()
        cleared_keys: set[str] = set()

        for key, value in keys.items():
            if not isinstance(key, str) or not isinstance(value, str):
                continue

            # Skip unchanged masked values echoed back by the UI. The status
            # endpoint masks secrets as "{first4}...{last4}" (optionally with a
            # " (env)" suffix); persisting that placeholder would clobber the
            # real key. Match the mask shape, not just "(env)" — a backend-stored
            # key is masked WITHOUT the "(env)" suffix, so the old
            # `"..." and "(env)"` check let it through and overwrote the key.
            if "..." in value and (" (env)" in value or len(value) <= 12):
                continue

            if key == "_PROVIDER_CONFIG_":
                # Handled below after processing all plain keys
                continue

            if not value:
                sm.delete(key)
                cleared_keys.add(key)
            else:
                sm.set(key, value)
                newly_set_keys.add(key)
                count += 1

        # Process _PROVIDER_CONFIG_ with auto-population of default_models
        provider_config_blob = keys.get("_PROVIDER_CONFIG_")
        if isinstance(provider_config_blob, str) and provider_config_blob:
            existing_provider_config: dict[str, Any] = {}
            try:
                existing_blob = (db.get_api_keys() or {}).get("_PROVIDER_CONFIG_")
                existing_provider_config = (
                    json.loads(existing_blob)
                    if isinstance(existing_blob, str) and existing_blob
                    else {}
                )
                if not isinstance(existing_provider_config, dict):
                    existing_provider_config = {}
            except json.JSONDecodeError:
                existing_provider_config = {}

            try:
                custom_config: dict[str, Any] = json.loads(provider_config_blob)
            except json.JSONDecodeError:
                custom_config = {}

            provider_defaults: dict[str, list[str]] = {}
            for p in PROVIDER_REGISTRY:
                pid = p.id
                provider_defaults[pid] = [m["id"] for m in p.default_models]

            # For each provider whose key was newly set and has no enabled_models,
            # auto-populate with default_models so the UI shows options immediately.
            for provider in PROVIDER_REGISTRY:
                pid = provider.id
                provider_key_was_set = any(
                    field["key"] in newly_set_keys for field in provider.fields
                )
                if provider_key_was_set and not custom_config.get(pid, {}).get(
                    "enabled_models"
                ):
                    defaults = provider_defaults.get(pid, [])
                    if defaults:
                        if pid not in custom_config:
                            custom_config[pid] = {}
                        if not custom_config[pid].get("enabled_models"):
                            custom_config[pid]["enabled_models"] = defaults

            for pid, pconf in list(custom_config.items()):
                if not isinstance(pconf, dict):
                    continue
                if "starred_models" in pconf:
                    starred_list = list(pconf.get("starred_models") or [])
                    if starred_list:
                        pconf["enabled_models"] = starred_list
                    else:
                        pconf.pop("enabled_models", None)

            updated_blob = json.dumps(custom_config)
            db.save_api_key("_PROVIDER_CONFIG_", updated_blob)
            os.environ["_PROVIDER_CONFIG_"] = updated_blob
            count += 1
            invalidate_default_model_cache()
            models_for_role_autofill = _first_newly_enabled_provider_models(
                existing_provider_config, custom_config
            )
            if _autofill_chat_roles_from_models(db, models_for_role_autofill):
                count += 1

        return JSONResponse({"success": True, "updated": count})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


def _model_details(model: Any) -> dict[str, Any]:
    """Add known capabilities to a discovered model without guessing missing data."""
    from suzent.core.model_registry import get_model_registry

    details: dict[str, Any] = model.model_dump()
    caps = get_model_registry().get_capabilities(model.id)
    if caps is None or caps.is_stub:
        return details
    if caps.context_window:
        details["context_length"] = caps.context_window
    details["mode"] = caps.mode
    details["supports_vision"] = caps.supports_vision
    details["supports_reasoning"] = caps.supports_reasoning
    details["supports_function_calling"] = caps.supports_function_calling
    return details


def _ensure_provider_roles_autofilled(
    provider_id: str, discovered_ids: list[str]
) -> None:
    """Fill empty chat roles when a provider first discovers models, without
    bloating the user's starred ``enabled_models`` list with every model in the
    provider's catalog.
    """
    if not discovered_ids:
        return
    try:
        from suzent.core.model_registry import get_model_registry, DECISIONS_ENDPOINT

        registry = get_model_registry()
        chat_ids: list[str] = []
        for mid in discovered_ids:
            caps = registry.get_capabilities(mid)
            if caps is not None:
                if caps.mode != "chat":
                    continue
                if caps.supported_endpoints == (DECISIONS_ENDPOINT,):
                    continue
            chat_ids.append(mid)

        if not chat_ids:
            return

        db = get_database()
        invalidate_default_model_cache()
        _autofill_chat_roles_from_models(db, chat_ids)
    except Exception as exc:
        logger.warning("Failed to autofill chat roles from discovered models: {}", exc)


async def toggle_starred_model(request: Request) -> JSONResponse:
    """POST /config/models/star — star or unstar a model ID in _PROVIDER_CONFIG_."""
    try:
        from suzent.core.providers.helpers import _normalize_provider_model_id

        data = await request.json()
        raw_model = str(data.get("model") or "").strip()
        if not raw_model or "/" not in raw_model:
            return JSONResponse({"error": "Invalid model ID"}, status_code=400)

        provider_id = raw_model.split("/", 1)[0]
        model_id = _normalize_provider_model_id(provider_id, raw_model)
        if not model_id:
            return JSONResponse({"error": "Invalid model ID"}, status_code=400)

        starred_flag = data.get("starred")

        db = get_database()
        api_keys = db.get_api_keys() or {}
        blob = api_keys.get("_PROVIDER_CONFIG_")
        custom_config: dict[str, Any] = {}
        if isinstance(blob, str) and blob:
            try:
                parsed = json.loads(blob)
                if isinstance(parsed, dict):
                    custom_config = parsed
            except json.JSONDecodeError:
                custom_config = {}

        entry = custom_config.get(provider_id)
        if not isinstance(entry, dict):
            entry = {}

        raw_starred = entry.get("starred_models") if "starred_models" in entry else []
        current = [
            norm
            for m in list(raw_starred or [])
            if (norm := _normalize_provider_model_id(provider_id, m)) is not None
        ]
        should_star = (
            (model_id not in current) if starred_flag is None else bool(starred_flag)
        )
        if should_star:
            if model_id not in current:
                current.append(model_id)
        else:
            current = [m for m in current if m != model_id]

        entry["starred_models"] = current
        if current:
            entry["enabled_models"] = current
        else:
            # Remove empty enabled_models key so the provider remains active for
            # auto-discovered models rather than looking explicitly disabled.
            entry.pop("enabled_models", None)

        custom_config[provider_id] = entry
        updated_blob = json.dumps(custom_config)
        db.save_api_key("_PROVIDER_CONFIG_", updated_blob)
        os.environ["_PROVIDER_CONFIG_"] = updated_blob
        invalidate_default_model_cache()

        return JSONResponse(
            {
                "success": True,
                "model": model_id,
                "starred": should_star,
                "starredModels": get_starred_models_from_db(),
            }
        )
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


async def verify_provider(request: Request) -> JSONResponse:
    """Verify provider credentials and fetch available models."""
    try:
        provider_id = request.path_params["provider_id"]
        data = await request.json()
        config = data.get("config", {})

        if provider_id == "chatgpt":
            from suzent.core.providers.chatgpt import ChatGPTProvider

            provider = ChatGPTProvider("chatgpt", config)
            connected = await asyncio.to_thread(provider.is_authenticated)
            if not connected:
                return JSONResponse(
                    {
                        "success": False,
                        "models": [],
                        "message": "Not signed in. Use Settings → ChatGPT Subscription to sign in.",
                    }
                )
            models = await provider.list_models()
            if models:
                from suzent.core.model_registry import (
                    save_discovered_models,
                    prune_stale_models,
                    get_model_registry,
                )

                chatgpt_ids = [m.id for m in models]
                save_discovered_models("chatgpt", chatgpt_ids)
                prune_stale_models("chatgpt", chatgpt_ids)
                get_model_registry().reload()
                _ensure_provider_roles_autofilled("chatgpt", chatgpt_ids)
            return JSONResponse(
                {
                    "success": True,
                    "models": [_model_details(m) for m in models],
                }
            )

        try:
            provider = ProviderFactory.get_provider(provider_id, config)
        except ValueError:
            return JSONResponse(
                {"error": f"Provider {provider_id} not supported"},
                status_code=400,
            )

        models = await provider.list_models()
        # A refused key still yields catalog defaults; reporting those as a
        # working connection would hide the bad key until the first chat.
        key_refused = bool(
            re.search(r"HTTP 40[13]\b", getattr(provider, "discovery_error", "") or "")
        )

        if key_refused:
            models = []
        elif models and not getattr(provider, "used_catalog_fallback", False):
            from suzent.core.model_registry import (
                save_discovered_models,
                prune_stale_models,
                get_model_registry,
            )

            discovered_ids = [m.id for m in models]
            save_discovered_models(provider_id, discovered_ids)
            prune_stale_models(provider_id, discovered_ids)
            get_model_registry().reload()
            _ensure_provider_roles_autofilled(provider_id, discovered_ids)
        elif models:
            _ensure_provider_roles_autofilled(provider_id, [m.id for m in models])

        return JSONResponse(
            {
                "success": len(models) > 0,
                "models": [_model_details(m) for m in models],
                "used_catalog_fallback": getattr(
                    provider, "used_catalog_fallback", False
                ),
                "discovery_error": getattr(provider, "discovery_error", None),
            }
        )
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


async def refresh_all_provider_models(request: Request) -> JSONResponse:
    """POST /config/providers/refresh-models — concurrently discover models from
    all configured providers and return the updated model list.
    """
    try:
        from suzent.core.providers.helpers import (
            _provider_is_configured,
            _load_user_provider_config,
        )
        from suzent.core.model_registry import (
            save_discovered_models,
            prune_stale_models,
            get_model_registry,
        )
        from suzent.core.context_compressor import resolve_context_limit

        user_config = _load_user_provider_config() or {}
        specs_to_refresh = []
        for spec in PROVIDER_REGISTRY:
            entry = user_config.get(spec.id, {})
            if isinstance(entry, dict) and entry.get("enabled") is False:
                continue
            if spec.api_key_optional and not (
                isinstance(entry, dict)
                and (entry.get("enabled_models") or entry.get("custom_models"))
            ):
                continue
            if _provider_is_configured(spec):
                specs_to_refresh.append(spec)

        async def _discover_one(spec) -> tuple[str, list[str]]:
            pid = spec.id
            try:
                if pid == "chatgpt":
                    from suzent.core.providers.chatgpt import ChatGPTProvider

                    prov = ChatGPTProvider("chatgpt", {})
                    connected = await asyncio.to_thread(
                        prov.is_authenticated, refresh=False
                    )
                    if not connected:
                        return pid, []
                    models = await asyncio.wait_for(prov.list_models(), timeout=12.0)
                    return pid, [m.id for m in models]

                prov = ProviderFactory.get_provider(pid, {})
                models = await asyncio.wait_for(prov.list_models(), timeout=12.0)
                if getattr(prov, "used_catalog_fallback", False):
                    return pid, []
                return pid, [m.id for m in models]
            except Exception as exc:
                logger.debug("Background model discovery failed for {}: {}", pid, exc)
                return pid, []

        results = await asyncio.gather(*(_discover_one(s) for s in specs_to_refresh))

        any_discovered = False
        provider_counts: dict[str, int] = {}
        for pid, model_ids in results:
            if model_ids:
                save_discovered_models(pid, model_ids)
                prune_stale_models(pid, model_ids)
                any_discovered = True
                provider_counts[pid] = len(model_ids)

        if any_discovered:
            get_model_registry().reload()
            for pid, model_ids in results:
                if model_ids:
                    _ensure_provider_roles_autofilled(pid, model_ids)

        available_models = get_enabled_models_from_db()
        starred_models = get_starred_models_from_db()
        default_model = get_default_chat_model()
        context_windows = {
            model_id: resolve_context_limit(model_id) for model_id in available_models
        }
        from suzent.core.model_factory import resolve_thinking_support

        thinking_support = {
            model_id: resolve_thinking_support(model_id)
            for model_id in available_models
        }
        return JSONResponse(
            {
                "success": True,
                "models": available_models,
                "starredModels": starred_models,
                "defaultModel": default_model,
                "contextWindows": context_windows,
                "modelThinkingSupport": thinking_support,
                "providers": provider_counts,
            }
        )
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_embedding_models(request: Request) -> JSONResponse:
    """
    Fetch available embedding models from configured providers.

    Uses LiteLLM's get_valid_models() with provider endpoint checking,
    then filters for models containing 'embedding' in the name.
    """
    try:
        import litellm

        # Fetch valid models from all configured providers
        all_models = litellm.get_valid_models(check_provider_endpoint=True)

        # Filter for embedding models
        embedding_models = [
            model for model in all_models if "embedding" in model.lower()
        ]

        # Sort for consistent ordering
        embedding_models.sort()

        return JSONResponse({"models": embedding_models})
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"error": str(e), "models": []}, status_code=500)


def _mask_social_config(config: dict) -> dict:
    """Recursively mask secret fields in the configuration."""
    masked = {}
    for key, value in config.items():
        if isinstance(value, dict):
            masked[key] = _mask_social_config(value)
        elif (
            isinstance(value, str)
            and any(s in key.lower() for s in ["token", "secret", "password", "key"])
            and "public" not in key.lower()
            and key != "key"
        ):  # "key" might be generic, but let's be safe. key usually implies secret.
            # allowed_users doesn't match 'key'/'secret' etc.
            # But wait, 'encrypt_key', 'app_secret', 'bot_token'
            if value:
                masked[key] = "********"
            else:
                masked[key] = value
        else:
            masked[key] = value
    return masked


def _merge_social_config(existing: dict, incoming: dict):
    """Recursively merge incoming config into existing, ignoring masked values."""
    for key, value in incoming.items():
        if isinstance(value, dict):
            if key not in existing or not isinstance(existing[key], dict):
                existing[key] = {}
            _merge_social_config(existing[key], value)
        else:
            # If value is the mask, keep existing value
            if value == "********":
                continue
            existing[key] = value


async def get_social_config(request: Request) -> JSONResponse:
    """Get the current social configuration."""
    try:
        from suzent.config.paths import user_config_file

        config_path = user_config_file("social.json")
        if not config_path.exists():
            return JSONResponse({"config": {}})

        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

        # Load defaults from example file to ensure all platforms are visible
        # This keeps it DRY by using the example file as the source of truth
        defaults_path = get_resource_path("config/social.example.json")
        if defaults_path.exists():
            try:
                with open(defaults_path, "r", encoding="utf-8") as f:
                    defaults = json.load(f)

                import copy

                # Iterate over defaults (which includes all supported platforms)
                for key, default_settings in defaults.items():
                    # Skip top-level non-platform keys
                    if not isinstance(default_settings, dict):
                        continue

                    # Prepare sanitized default (disabled by default)
                    sanitized_default = copy.deepcopy(default_settings)
                    if "enabled" in sanitized_default:
                        sanitized_default["enabled"] = False

                    if key not in config:
                        config[key] = sanitized_default
                    elif isinstance(config[key], dict):
                        # Ensure all default fields exist
                        for k, v in sanitized_default.items():
                            if k not in config[key]:
                                config[key][k] = v
            except Exception as e:
                # Log but continue if defaults load fails
                logger.warning(f"Failed to load social defaults: {e}")

        masked_config = _mask_social_config(config)

        # Include active model from memory if available
        active_model = None
        if (
            hasattr(request.app.state, "social_brain")
            and request.app.state.social_brain
        ):
            active_model = request.app.state.social_brain.model

        return JSONResponse({"config": masked_config, "active_model": active_model})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def _apply_social_config(app, social_config: dict) -> None:
    """Turn on the plugin of each chat app that is now set up, install its
    packages, then restart the chat apps with the new settings."""
    from suzent.plugins import get_plugin_manager
    from suzent.plugins.deps import DependencyError
    from suzent.plugins.manager import channel_configured
    from suzent.server import reload_social

    from suzent.config import PROJECT_DIR

    manager = get_plugin_manager()
    for platform, settings in social_config.items():
        if not channel_configured(settings):
            continue
        record = manager.for_channel(platform)
        if record is None or record.status == "error":
            continue
        if not record.enabled:
            manager.set_enabled(record.id, True, requested_as=platform)
        if manager.missing_packages(record):
            try:
                await asyncio.to_thread(
                    manager.install_dependencies, record, PROJECT_DIR
                )
            except DependencyError as exc:
                logger.warning(f"Installing packages for {platform} failed: {exc}")
        manager.activate(record.id)
    await reload_social(app, social_config)


async def save_social_config(request: Request) -> JSONResponse:
    """Save the social configuration."""
    try:
        data = await request.json()
        incoming_config = data.get("config", {})

        from suzent.config.paths import user_config_file

        config_path = user_config_file("social.json")
        existing_config = {}
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                existing_config = json.load(f)

        # Merge incoming into existing (handling masks)
        previous_config = copy.deepcopy(existing_config)
        _merge_social_config(existing_config, incoming_config)
        # Restarting the chat apps drops messages that arrive meanwhile.
        if existing_config == previous_config:
            return JSONResponse({"success": True})

        config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(existing_config, f, indent=4)

        asyncio.create_task(_apply_social_config(request.app, existing_config))

        return JSONResponse({"success": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# Cost Tracking Endpoints
# ---------------------------------------------------------------------------


def _parse_cost_days(request: Request, default: int = 30) -> int | None:
    raw = (request.query_params.get("days") or "").strip().lower()
    if not raw:
        return default
    if raw in ("all", "0"):
        return None
    try:
        val = int(raw)
    except ValueError:
        return default
    return None if val <= 0 else val


def _parse_tz_offset(request: Request) -> int:
    raw = (request.query_params.get("tz_offset") or "0").strip()
    try:
        return int(raw)
    except ValueError:
        return 0


async def get_global_cost(request: Request) -> JSONResponse:
    """GET /api/config/cost/global?days=30&tz_offset=480 — global cost overview."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        days = _parse_cost_days(request, default=30)
        tz_offset = _parse_tz_offset(request)
        tracker = get_cost_tracker()
        data = await tracker.get_global_cost(days=days, tz_offset_minutes=tz_offset)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_chat_cost(request: Request) -> JSONResponse:
    """GET /api/config/cost/chat/{chat_id} — single chat cost."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        chat_id = request.path_params["chat_id"]
        tracker = get_cost_tracker()
        data = await tracker.get_chat_cost(chat_id)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_daily_cost(request: Request) -> JSONResponse:
    """GET /api/config/cost/daily?days=30&tz_offset=480 — daily cost breakdown."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        days = _parse_cost_days(request, default=30)
        tz_offset = _parse_tz_offset(request)
        tracker = get_cost_tracker()
        data = await tracker.get_daily_breakdown(days=days, tz_offset_minutes=tz_offset)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_hourly_cost(request: Request) -> JSONResponse:
    """GET /api/config/cost/hourly?days=1 — hourly cost breakdown."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        days = _parse_cost_days(request, default=1) or 1
        tracker = get_cost_tracker()
        data = await tracker.get_hourly_breakdown(days=days)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_activity_grid(request: Request) -> JSONResponse:
    """GET /api/config/cost/activity-grid?range=1|7|30|90|all&tz_offset=480."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        rng = (request.query_params.get("range") or "30").strip().lower()
        tz_offset = _parse_tz_offset(request)
        tracker = get_cost_tracker()

        if rng == "1":
            data = await tracker.get_activity_binned(days=2, interval_minutes=15)
        elif rng == "7":
            data = await tracker.get_activity_binned(days=8, interval_minutes=60)
        elif rng == "30":
            data = await tracker.get_daily_breakdown(
                days=31, tz_offset_minutes=tz_offset
            )
        elif rng == "90":
            data = await tracker.get_daily_breakdown(
                days=98, tz_offset_minutes=tz_offset
            )
        else:
            data = await tracker.get_daily_breakdown(
                days=371, tz_offset_minutes=tz_offset
            )

        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_models_cost(request: Request) -> JSONResponse:
    """GET /api/config/cost/models?days=30 — model cost breakdown."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        days = _parse_cost_days(request, default=30)
        tracker = get_cost_tracker()
        data = await tracker.get_model_breakdown(days=days)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_cost_breakdowns(request: Request) -> JSONResponse:
    """GET /api/config/cost/breakdowns?days=30 — models, providers, projects, chats, roles."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        days = _parse_cost_days(request, default=30)
        tracker = get_cost_tracker()
        data = await tracker.get_usage_breakdowns(days=days)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_activity_cost(request: Request) -> JSONResponse:
    """GET /api/config/cost/activity?tz_offset=480 — lifetime activity statistics."""
    try:
        from suzent.core.cost_tracker import get_cost_tracker

        tz_offset = _parse_tz_offset(request)
        tracker = get_cost_tracker()
        data = await tracker.get_activity_stats(tz_offset_minutes=tz_offset)
        return JSONResponse(data)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# Role Model Endpoints
# ---------------------------------------------------------------------------


async def get_role_models(request: Request) -> JSONResponse:
    """GET /api/config/role-models — get current role→model mappings."""
    try:
        from suzent.core.role_router import get_role_router

        router = get_role_router()
        return JSONResponse({"roles": router.list_roles()})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def save_role_models(request: Request) -> JSONResponse:
    """POST /api/config/role-models — save role→model mappings."""
    try:
        from suzent.core.role_router import get_role_router

        data = await request.json()
        roles = data.get("roles", {})

        router = get_role_router()
        router.replace_from_dict(roles)
        router.save_to_db()

        from suzent.memory import lifecycle

        if lifecycle.memory_manager is not None:
            lifecycle.memory_manager.set_extraction_model(
                router.get_model_id("memory_extraction")
            )
            lifecycle.apply_embedding_settings()

        return JSONResponse({"success": True, "roles": router.list_roles()})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# Role Suggestions Endpoint
# ---------------------------------------------------------------------------


def _build_role_suggestions(
    registry: Any, enabled_models: list[str], configured_providers: set[str]
) -> dict[str, list[str]]:
    """Build role suggestions without hiding enabled models we cannot classify.

    Unknown models remain available as explicit user overrides. They are kept in
    a separate metadata bucket so the UI can label them as capability-unverified
    instead of presenting them as known-compatible suggestions.
    """
    enabled_models = [
        model
        for model in enabled_models
        if model.partition("/")[0] in configured_providers
        # A decisions-only model can't write text, so no chat role may use it.
        and not registry.decisions_only(model)
    ]
    vision_models = [
        model for model in enabled_models if registry.supports_vision(model)
    ]
    unregistered_models = [
        model for model in enabled_models if registry.get_capabilities(model) is None
    ]

    caps = {
        model: cap
        for model, cap in registry._capabilities.items()
        if model.partition("/")[0] in configured_providers
    }
    return {
        "primary": enabled_models,
        "cheap": enabled_models,
        "title": enabled_models,
        "suggestion": enabled_models,
        "memory_extraction": enabled_models,
        "decision": enabled_models,
        "goal_judge": enabled_models,
        "permission_review": enabled_models,
        "dream": enabled_models,
        "vision": vision_models,
        "embedding": sorted(
            model for model, cap in caps.items() if cap.mode == "embedding"
        ),
        "image_generation": sorted(
            model for model, cap in caps.items() if cap.mode == "image_generation"
        ),
        "image_edit": sorted(
            model
            for model, cap in caps.items()
            if getattr(cap, "supports_image_edit", None) is True
        ),
        "_image_edit_unknown": sorted(
            model
            for model in enabled_models
            if registry.get_capabilities(model) is None
            or getattr(registry.get_capabilities(model), "supports_image_edit", None)
            is None
        ),
        "video_generation": sorted(
            model for model, cap in caps.items() if cap.mode == "video_generation"
        ),
        "tts": sorted(model for model, cap in caps.items() if cap.mode == "tts"),
        "transcription": _transcription_suggestions(
            enabled_models, registry, configured_providers
        ),
        "decision_model": sorted(
            model for model in caps if registry.supports_decisions(model)
        ),
        "_unregistered": unregistered_models,
    }


def _transcription_suggestions(
    enabled_models: list[str], registry: Any, configured_providers: set[str]
) -> list[str]:
    """Speech-to-text models and enabled models that hear audio."""
    from suzent.voice.dictation import suggestions

    return suggestions(
        configured_providers, list(registry._capabilities), enabled_models
    )


async def get_role_suggestions(request: Request) -> JSONResponse:
    """GET /api/config/role-suggestions — mode-filtered model suggestions per role.

    Returns a dict mapping each role to a list of suitable model IDs drawn
    from the enabled provider models (chat roles) and the model capabilities
    registry (embedding / tts / image_generation roles).
    """
    try:
        from suzent.core.model_registry import get_model_registry
        from suzent.core.providers.helpers import get_enabled_models_from_db

        registry = get_model_registry()
        chat_models = get_enabled_models_from_db()

        from suzent.core.providers.helpers import get_configured_provider_ids

        return JSONResponse(
            _build_role_suggestions(
                registry, chat_models, get_configured_provider_ids()
            )
        )
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


# ---------------------------------------------------------------------------
# Custom Provider Endpoint
# ---------------------------------------------------------------------------


_CUSTOM_PROVIDER_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
#: Only these honour a custom base_url; the rest are tied to one vendor.
_CUSTOM_PROVIDER_API_TYPES = ("openai", "anthropic")


def _custom_provider_error(data: dict[str, Any]) -> str | None:
    """Why a custom provider can't be saved, or None if it can."""
    from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID

    provider_id = data.get("id")
    if not isinstance(provider_id, str) or not _CUSTOM_PROVIDER_ID.match(provider_id):
        # A slash would split the provider off the model name in every model id.
        return "Provider ID must be lowercase letters, digits and underscores, starting with a letter"
    if provider_id in PROVIDER_REGISTRY_BY_ID:
        return f"Provider '{provider_id}' already exists"
    if not isinstance(data.get("label"), str) or not data["label"].strip():
        return "Missing required field: label"
    if data.get("api_type") not in _CUSTOM_PROVIDER_API_TYPES:
        return "api_type must be 'openai' or 'anthropic'"
    base_url = data.get("base_url")
    if not isinstance(base_url, str) or urlparse(base_url).scheme not in (
        "http",
        "https",
    ):
        return "base_url must be an http(s) URL"
    for field in data.get("fields", []):
        key = field.get("key") if isinstance(field, dict) else None
        if not isinstance(key, str) or not key:
            return "Every field needs a key"
        # Sharing a built-in's variable would quietly share its secret.
        for spec in PROVIDER_REGISTRY_BY_ID.values():
            if any(f.get("key") == key for f in spec.fields):
                return f"'{key}' is already used by {spec.label}"
    return None


async def save_custom_provider(request: Request) -> JSONResponse:
    """POST /api/config/providers/custom — add a user-defined provider."""
    try:
        from suzent.core.providers.catalog import (
            load_user_provider_entries,
            reload_registry,
            save_user_provider_entries,
        )

        data = await request.json()
        if not isinstance(data, dict):
            return JSONResponse({"error": "Expected a JSON object"}, status_code=400)
        error = _custom_provider_error(data)
        if error:
            status = 409 if error.endswith("already exists") else 400
            return JSONResponse({"error": error}, status_code=status)

        save_user_provider_entries([*load_user_provider_entries(), data])
        reload_registry()

        return JSONResponse({"success": True, "provider_id": data["id"]})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def sync_capabilities(request: Request) -> JSONResponse:
    """POST /api/config/capabilities/sync — pull LiteLLM capability data."""
    try:
        from suzent.core.model_registry import sync_from_litellm, get_model_registry

        stats = await sync_from_litellm()
        get_model_registry().reload()

        total = sum(stats.values())
        return JSONResponse(
            {"success": True, "providers": len(stats), "models": total, "detail": stats}
        )
    except Exception as e:
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


async def delete_custom_provider(request: Request) -> JSONResponse:
    """DELETE /api/config/providers/custom/{provider_id} — remove a user-defined provider."""
    try:
        from suzent.core.providers.catalog import (
            load_user_provider_entries,
            reload_registry,
            save_user_provider_entries,
        )

        provider_id = request.path_params["provider_id"]
        providers = load_user_provider_entries()
        filtered = [p for p in providers if p.get("id") != provider_id]
        if len(filtered) == len(providers):
            return JSONResponse(
                {"error": f"Provider '{provider_id}' not found"}, status_code=404
            )

        save_user_provider_entries(filtered)
        reload_registry()

        return JSONResponse({"success": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


def _dictation_fields() -> dict:
    from suzent.voice.dictation import resolve_model
    from suzent.voice.live_dictation import is_live_transcription

    model = resolve_model() or ""
    return {"dictation_model": model, "dictation_live": is_live_transcription(model)}


async def voice_settings(request: Request) -> JSONResponse:
    """Speech defaults and the existing TTS role are edited together."""
    from suzent.voice.realtime import (
        list_realtime_options,
        resolve_default_realtime_model,
    )
    from suzent.voice.settings import VoiceSettingsUpdate, get_voice_settings
    from suzent.core.role_router import get_role_router

    router = get_role_router()
    if request.method == "GET":
        return JSONResponse(
            {
                **get_voice_settings().model_dump(),
                "tts_models": router.get_model_ids("tts"),
                # Checking providers can import litellm cold; keep it off the loop.
                "realtime_options": await asyncio.to_thread(list_realtime_options),
                **await asyncio.to_thread(_dictation_fields),
                "default_realtime_model": await asyncio.to_thread(
                    resolve_default_realtime_model
                ),
            }
        )
    try:
        update = VoiceSettingsUpdate.model_validate(await request.json())
        if update.tts_models is not None and any(
            not model.strip() or "/" not in model for model in update.tts_models
        ):
            raise ValueError("TTS model IDs must use provider/model format.")
        settings = update.model_dump(exclude={"tts_models"})
        config_data = _load_local_config_file()
        config_data["voice_settings"] = settings
        _save_local_config_file(config_data)
        CONFIG.voice_settings = settings
        if update.tts_models is not None:
            router.set_role("tts", update.tts_models)
            router.save_to_db()
        return JSONResponse(
            {
                **settings,
                "tts_models": router.get_model_ids("tts"),
                # Checking providers can import litellm cold; keep it off the loop.
                "realtime_options": await asyncio.to_thread(list_realtime_options),
                **await asyncio.to_thread(_dictation_fields),
                "default_realtime_model": await asyncio.to_thread(
                    resolve_default_realtime_model
                ),
            }
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def voice_preview(request: Request) -> Response:
    """Synthesize a short sample clip for the current TTS or Realtime voice settings."""
    from typing import Literal

    from pydantic import BaseModel, ConfigDict, Field, ValidationError

    from suzent.core.role_router import get_role_router
    from suzent.voice.realtime import (
        MissingApiKey,
        NoRealtimeModel,
        RealtimeVoiceError,
        UnsupportedProvider,
    )
    from suzent.voice.settings import VoiceSettings, get_voice_settings
    from suzent.voice.synthesis import (
        AUDIO_MEDIA_TYPES,
        default_preview_text,
        synthesize_api_tts,
        synthesize_realtime_preview,
    )

    class _PreviewRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        mode: Literal["realtime", "tts"]
        text: str = Field(default="", max_length=300)
        locale: str = Field(default="", max_length=20)
        tts_model: str | None = Field(default=None, max_length=200)
        voice: str | None = Field(default=None, max_length=200)
        speed: float | None = Field(default=None, ge=0.25, le=4)
        response_format: Literal["auto", "mp3", "wav", "opus", "aac", "flac"] | None = (
            None
        )
        instructions: str | None = Field(default=None, max_length=4000)
        realtime_model: str | None = Field(default=None, max_length=200)
        realtime_voice: str | None = Field(default=None, max_length=200)
        realtime_instructions: str | None = Field(default=None, max_length=2000)
        realtime_speed: float | None = Field(default=None, ge=0.25, le=1.5)

    try:
        payload = _PreviewRequest.model_validate(await request.json())
        overrides = payload.model_dump(
            exclude={"mode", "text", "locale", "tts_model"},
            exclude_none=True,
        )
        effective = VoiceSettings.model_validate(
            get_voice_settings().model_dump() | overrides
        )
        sample_text = payload.text.strip() or default_preview_text(payload.locale)

        if payload.mode == "realtime":
            audio_bytes, media_type = await synthesize_realtime_preview(
                effective, sample_text
            )
            return Response(
                content=audio_bytes,
                media_type=media_type,
                headers={"Cache-Control": "no-store"},
            )

        tts_model = (payload.tts_model or "").strip() or (
            get_role_router().get_model_id("tts") or ""
        )
        if not tts_model:
            raise ValueError("Configure a speech model before previewing AI speech.")
        if "/" not in tts_model:
            raise ValueError("TTS model IDs must use provider/model format.")

        audio_bytes, audio_format = await synthesize_api_tts(
            model=tts_model,
            text=sample_text,
            settings=effective,
            timeout=30,
        )
        return Response(
            content=audio_bytes,
            media_type=AUDIO_MEDIA_TYPES.get(audio_format, "application/octet-stream"),
            headers={"Cache-Control": "no-store"},
        )
    except (
        ValidationError,
        ValueError,
        NoRealtimeModel,
        MissingApiKey,
        UnsupportedProvider,
    ) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except (RealtimeVoiceError, TimeoutError, Exception) as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


async def phone_alert_settings(request: Request) -> JSONResponse:
    """The paired phones that have Suzent app alerts on."""
    from suzent.core import phone_devices

    phones = await asyncio.to_thread(phone_devices.subscribed_phones)
    return JSONResponse({"phones": phones})


async def send_test_phone_alert(request: Request) -> JSONResponse:
    """Send one alert now so the user can check it reaches their phones."""
    from suzent.core import phone_alerts

    sent = await phone_alerts.send_test_to_phones()
    if not sent:
        return JSONResponse(
            {"error": "No phone with alerts on took the test alert"},
            status_code=502,
        )
    return JSONResponse({"sent": True, "phones": sent})
