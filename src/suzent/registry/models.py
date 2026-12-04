"""Pydantic models for online MCP and Skills registry integration."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ProviderStatus = Literal["ok", "stale", "degraded", "disabled"]
TrustBadge = Literal["official", "verified", "community"]
SkillSourceType = Literal["github", "well_known"]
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


class RegistrySkillItem(BaseModel):
    """Normalized AgentSkill entry from curated GitHub repos or skills.sh."""

    provider: str
    uid: str
    name: str
    title: str
    description: str = ""
    source: str
    source_type: SkillSourceType = "github"
    author: str | None = None
    installs: int | None = None
    trust_badge: TrustBadge = "community"
    homepage_url: str | None = None
    icon_url: str | None = None
    subpath: str = ""
    has_scripts: bool | None = None
    installed: bool = False


class RegistrySkillDetail(BaseModel):
    """Preview payload for a single skill before installing."""

    item: RegistrySkillItem
    description: str = ""
    body: str = ""
    skill_md: str
    files: list[str] = Field(default_factory=list)
    has_scripts: bool = False


class RegistrySkillSearchResponse(BaseModel):
    """Response returned by GET /registry/skills."""

    items: list[RegistrySkillItem] = Field(default_factory=list)
    source_health: list[ProviderHealth] = Field(default_factory=list)
    from_cache: bool = False


class InstalledSkillRecord(BaseModel):
    """Lockfile record for a registry-installed skill."""

    name: str
    provider: str
    source: str
    source_type: SkillSourceType
    subpath: str = ""
    installed_at: str


class InstalledMcpRecord(BaseModel):
    """Lockfile record for a registry-installed MCP server."""

    local_name: str
    registry_name: str
    provider: str
    version: str = ""
    installed_at: str


class RegistryLockfile(BaseModel):
    """Local lockfile stored at ~/.suzent/config/registry_lock.json."""

    version: int = 1
    skills: dict[str, InstalledSkillRecord] = Field(default_factory=dict)
    mcp: dict[str, InstalledMcpRecord] = Field(default_factory=dict)
