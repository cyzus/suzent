"""Pydantic models for online MCP registry integration."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProviderStatus = Literal["ok", "stale", "degraded", "disabled"]
TrustBadge = Literal["official", "verified", "community"]
McpTransportKind = Literal["stdio", "streamable-http", "sse"]


class ProviderHealth(BaseModel):
    """Health snapshot reported for one upstream registry provider."""

    provider: str
    status: ProviderStatus = "ok"
    from_cache: bool = False
    cached_at: float | None = None
    error: str | None = None


class RegistryMcpServer(BaseModel):
    """Normalized MCP server entry from an upstream MCP Registry (v0.1)."""

    provider: str
    uid: str
    name: str
    title: str
    description: str = ""
    version: str = ""
    stars: int | None = None
    license: str | None = None
    repository_url: str | None = None
    website_url: str | None = None
    icon_url: str | None = None
    transports: list[McpTransportKind] = Field(default_factory=list)
    packages: list[dict[str, Any]] = Field(default_factory=list)
    remotes: list[dict[str, Any]] = Field(default_factory=list)
    trust_badge: TrustBadge = "community"
    installed: bool = False
    installed_name: str | None = None


class RegistryMcpSearchResponse(BaseModel):
    """Response returned by GET /registry/mcp."""

    items: list[RegistryMcpServer] = Field(default_factory=list)
    next_cursors: dict[str, str | None] = Field(default_factory=dict)
    source_health: list[ProviderHealth] = Field(default_factory=list)
    from_cache: bool = False


class InstalledMcpRecord(BaseModel):
    """Lockfile record for a registry-installed MCP server."""

    local_name: str
    registry_name: str
    provider: str
    version: str = ""
    installed_at: str


class RegistryLockfile(BaseModel):
    """Local lockfile stored at ~/.suzent/config/registry_lock.json."""

    # Older versions recorded where online skills came from; keep that on rewrite.
    model_config = ConfigDict(extra="allow")

    version: int = 1
    mcp: dict[str, InstalledMcpRecord] = Field(default_factory=dict)
