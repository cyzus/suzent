"""Unified registry aggregation service for Suzent."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from suzent.config.paths import USER_CONFIG_DIR
from suzent.logger import get_logger
from suzent.registry.cache import CircuitBreaker, DiskCache, Singleflight
from suzent.registry.installer import load_lockfile
from suzent.registry.mcp_providers import (
    GITHUB_MCP_BASE,
    OFFICIAL_MCP_BASE,
    McpV01Provider,
)
from suzent.registry.models import (
    ProviderHealth,
    RegistryMcpSearchResponse,
    RegistryMcpServer,
    RegistrySkillItem,
    RegistrySkillSearchResponse,
)
from suzent.registry.skill_providers import (
    CuratedGitHubSkillsProvider,
    SkillsShProvider,
)

logger = get_logger(__name__)


def _load_custom_mcp_registries(
    config_dir: Path | None = None,
) -> list[tuple[str, str]]:
    """Load optional user-configured MCP v0.1 registries from registries.json."""
    path = (config_dir or USER_CONFIG_DIR) / "registries.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = raw.get("mcp") if isinstance(raw, dict) else None
        if not isinstance(entries, list):
            return []
        result: list[tuple[str, str]] = []
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("enabled") is False:
                continue
            pid = str(entry.get("id") or "").strip()
            url = str(entry.get("url") or "").strip()
            if pid and url.startswith(("http://", "https://")):
                result.append((pid, url))
        return result
    except Exception as exc:
        logger.warning("Failed to parse {}: {}", path, exc)
        return []


class RegistryService:
    """Coordinates upstream MCP and Skills registry providers with caching and failover."""

    def __init__(
        self,
        *,
        cache: DiskCache | None = None,
        breaker: CircuitBreaker | None = None,
        singleflight: Singleflight | None = None,
        config_dir: Path | None = None,
        client_factory: Any = None,
    ) -> None:
        self.cache = cache or DiskCache()
        self.breaker = breaker or CircuitBreaker()
        self.singleflight = singleflight or Singleflight()
        self.config_dir = config_dir
        self._client_factory = client_factory

        self.mcp_providers: dict[str, McpV01Provider] = {
            "github": McpV01Provider(
                "github",
                GITHUB_MCP_BASE,
                cache=self.cache,
                breaker=self.breaker,
                singleflight=self.singleflight,
                send_version_latest=False,
                client_factory=client_factory,
            ),
            "official": McpV01Provider(
                "official",
                OFFICIAL_MCP_BASE,
                cache=self.cache,
                breaker=self.breaker,
                singleflight=self.singleflight,
                send_version_latest=True,
                client_factory=client_factory,
            ),
        }
        for custom_id, custom_url in _load_custom_mcp_registries(config_dir):
            if custom_id not in self.mcp_providers:
                self.mcp_providers[custom_id] = McpV01Provider(
                    custom_id,
                    custom_url,
                    cache=self.cache,
                    breaker=self.breaker,
                    singleflight=self.singleflight,
                    send_version_latest=True,
                    client_factory=client_factory,
                )

        self.curated_skills = CuratedGitHubSkillsProvider(
            cache=self.cache,
            breaker=self.breaker,
            singleflight=self.singleflight,
            client_factory=client_factory,
        )
        self.skills_sh = SkillsShProvider(
            cache=self.cache,
            breaker=self.breaker,
            singleflight=self.singleflight,
            client_factory=client_factory,
        )

    async def search_mcp(
        self,
        *,
        query: str = "",
        source: str = "all",
        cursor: str | None = None,
        limit: int = 24,
        force_refresh: bool = False,
    ) -> RegistryMcpSearchResponse:
        q = query.strip()
        if source != "all" and source in self.mcp_providers:
            selected_ids = [source]
        elif not q and cursor is None:
            # Default browse uses GitHub MCP Registry first (curated & star-sorted),
            # automatically failing over to Official MCP Registry if GitHub is down.
            selected_ids = ["github"]
        else:
            selected_ids = list(self.mcp_providers.keys())

        results = await asyncio.gather(
            *(
                self.mcp_providers[pid].list_servers(
                    query=q,
                    cursor=cursor if len(selected_ids) == 1 else None,
                    limit=limit,
                    force_refresh=force_refresh,
                )
                for pid in selected_ids
            )
        )

        # Automatic primary->secondary failover for default browse when GitHub is empty/degraded.
        if (
            selected_ids == ["github"]
            and not results[0][0]
            and "official" in self.mcp_providers
        ):
            fallback_res = await self.mcp_providers["official"].list_servers(
                query=q, cursor=cursor, limit=limit, force_refresh=force_refresh
            )
            results = [results[0], fallback_res]
            selected_ids = ["github", "official"]

        items: list[RegistryMcpServer] = []
        seen_names: set[str] = set()
        next_cursors: dict[str, str | None] = {}
        health: list[ProviderHealth] = []

        for pid, (provider_items, next_cursor, provider_health) in zip(
            selected_ids, results, strict=True
        ):
            health.append(provider_health)
            next_cursors[pid] = next_cursor
            for item in provider_items:
                key = item.name.lower()
                if key in seen_names:
                    continue
                seen_names.add(key)
                items.append(item)

        self._mark_installed_mcp(items)
        from_cache = bool(health) and all(h.from_cache for h in health)
        return RegistryMcpSearchResponse(
            items=items,
            next_cursors=next_cursors,
            source_health=health,
            from_cache=from_cache,
        )

    async def search_skills(
        self,
        *,
        query: str = "",
        source: str = "all",
        limit: int = 30,
        force_refresh: bool = False,
    ) -> RegistrySkillSearchResponse:
        q = query.strip()
        tasks: list[Any] = []
        task_names: list[str] = []

        if source in ("all", "curated"):
            tasks.append(
                self.curated_skills.list_skills(query=q, force_refresh=force_refresh)
            )
            task_names.append("curated")
        if source in ("all", "skills_sh") and len(q) >= 2:
            tasks.append(
                self.skills_sh.search(q, limit=limit, force_refresh=force_refresh)
            )
            task_names.append("skills_sh")

        results = await asyncio.gather(*tasks) if tasks else []

        items: list[RegistrySkillItem] = []
        seen_keys: set[tuple[str, str]] = set()
        health: list[ProviderHealth] = []

        for provider_items, provider_health in results:
            health.append(provider_health)
            for item in provider_items:
                dedup_key = (item.source.lower(), item.name.lower())
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                items.append(item)

        self._mark_installed_skills(items)
        from_cache = bool(health) and all(h.from_cache for h in health)
        return RegistrySkillSearchResponse(
            items=items[:limit] if q else items,
            source_health=health,
            from_cache=from_cache,
        )

    def _mark_installed_mcp(self, items: list[RegistryMcpServer]) -> None:
        try:
            from suzent.core import mcp_store

            installed_local = {
                e["name"].lower(): e["name"] for e in mcp_store.get_all()
            }
            lock = load_lockfile(self.config_dir)
            by_registry_name = {
                rec.registry_name.lower(): rec.local_name
                for rec in lock.mcp.values()
                if rec.local_name.lower() in installed_local
            }
            for item in items:
                local = by_registry_name.get(item.name.lower())
                if local is None:
                    tail = item.name.rsplit("/", 1)[-1].lower()
                    local = installed_local.get(tail)
                if local is not None:
                    item.installed = True
                    item.installed_name = local
        except Exception as exc:
            logger.debug("Could not mark installed MCP servers: {}", exc)

    def _mark_installed_skills(self, items: list[RegistrySkillItem]) -> None:
        try:
            from suzent.skills import get_skill_manager

            manager = get_skill_manager()
            installed_names = {
                s.metadata.name.lower() for s in manager.loader.list_skills()
            }
            for item in items:
                if item.name.lower() in installed_names:
                    item.installed = True
        except Exception as exc:
            logger.debug("Could not mark installed skills: {}", exc)


_service_instance: RegistryService | None = None


def get_registry_service() -> RegistryService:
    global _service_instance
    if _service_instance is None:
        _service_instance = RegistryService()
    return _service_instance
