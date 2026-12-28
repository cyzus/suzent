"""Unit tests for online MCP registry integration."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from suzent.registry.cache import CircuitBreaker, DiskCache, Singleflight
from suzent.registry.installer import load_lockfile, save_lockfile
from suzent.registry.mcp_providers import (
    McpV01Provider,
    resolve_mcp_install_spec,
    suggest_local_mcp_name,
)
from suzent.registry.service import RegistryService


def _mock_client_factory(handler):
    transport = httpx.MockTransport(handler)
    return lambda: httpx.AsyncClient(transport=transport)


# --- Cache, CircuitBreaker, Singleflight -------------------------------------


def test_disk_cache_persists_and_checks_ttl(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "cache")
    entry = cache.set("k1", {"hello": "world"}, etag='"abc"')
    assert entry.is_fresh(60.0)
    assert entry.etag == '"abc"'

    # Reload in a fresh DiskCache instance to confirm disk persistence
    cache2 = DiskCache(tmp_path / "cache")
    reloaded = cache2.get("k1")
    assert reloaded is not None
    assert reloaded.data == {"hello": "world"}
    assert reloaded.etag == '"abc"'


def test_circuit_breaker_opens_and_recovers() -> None:
    cb = CircuitBreaker(failure_threshold=2, cooldown_seconds=60.0)
    assert not cb.is_open("github", now=100.0)
    cb.record_failure("github", "timeout", now=100.0)
    assert not cb.is_open("github", now=101.0)
    cb.record_failure("github", "timeout", now=102.0)
    assert cb.is_open("github", now=120.0)
    assert not cb.is_open("github", now=163.0)
    cb.record_success("github")
    assert not cb.is_open("github", now=164.0)


async def test_singleflight_coalesces_concurrent_calls() -> None:
    sf = Singleflight()
    calls = 0

    async def work() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        return "ok"

    results = await asyncio.gather(*(sf.do("same-key", work) for _ in range(5)))
    assert results == ["ok"] * 5
    assert calls == 1


# --- MCP Registry v0.1 Provider & Failover -----------------------------------


async def test_mcp_v01_provider_normalizes_and_caches(tmp_path: Path) -> None:
    hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal hits
        hits += 1
        return httpx.Response(
            200,
            headers={"ETag": '"v1"'},
            json={
                "servers": [
                    {
                        "server": {
                            "name": "microsoft/markitdown",
                            "description": "Convert files to Markdown.",
                            "version": "1.0.0",
                            "repository": {
                                "url": "https://github.com/microsoft/markitdown",
                                "source": "github",
                            },
                            "packages": [
                                {
                                    "registryType": "pypi",
                                    "identifier": "markitdown-mcp",
                                    "version": "0.0.1a4",
                                    "runtimeHint": "uvx",
                                    "transport": {"type": "stdio"},
                                }
                            ],
                            "_meta": {
                                "io.modelcontextprotocol.registry/publisher-provided": {
                                    "github": {
                                        "displayName": "MarkItDown",
                                        "stargazerCount": 95000,
                                        "isInOrganization": True,
                                        "license": "MIT",
                                    }
                                }
                            },
                        },
                        "_meta": {
                            "io.modelcontextprotocol.registry/official": {
                                "status": "active",
                                "isLatest": True,
                            }
                        },
                    }
                ],
                "metadata": {"nextCursor": "next-1"},
            },
        )

    provider = McpV01Provider(
        "github",
        "https://api.mcp.github.com/v0.1",
        cache=DiskCache(tmp_path),
        breaker=CircuitBreaker(),
        singleflight=Singleflight(),
        client_factory=_mock_client_factory(handler),
    )

    items, cursor, health = await provider.list_servers(limit=10)
    assert len(items) == 1
    assert items[0].title == "MarkItDown"
    assert items[0].stars == 95000
    assert items[0].trust_badge == "verified"
    assert items[0].transports == ["stdio"]
    assert cursor == "next-1"
    assert health.status == "ok"
    assert hits == 1

    # Second call should serve from fresh cache without hitting upstream
    items2, _, health2 = await provider.list_servers(limit=10)
    assert len(items2) == 1
    assert health2.from_cache is True
    assert hits == 1


async def test_mcp_service_fails_over_from_github_to_official(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.mcp.github.com":
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(
            200,
            json={
                "servers": [
                    {
                        "server": {
                            "name": "io.modelcontextprotocol/filesystem",
                            "title": "Filesystem",
                            "description": "Local filesystem MCP",
                            "version": "1.0.2",
                            "packages": [
                                {
                                    "registryType": "npm",
                                    "identifier": "@modelcontextprotocol/server-filesystem",
                                    "version": "1.0.2",
                                    "transport": {"type": "stdio"},
                                }
                            ],
                        }
                    }
                ],
                "metadata": {},
            },
        )

    service = RegistryService(
        cache=DiskCache(tmp_path / "cache"),
        config_dir=tmp_path / "config",
        client_factory=_mock_client_factory(handler),
    )
    res = await service.search_mcp(source="all")
    assert len(res.items) == 1
    assert res.items[0].provider == "official"
    assert res.items[0].trust_badge == "official"
    statuses = {h.provider: h.status for h in res.source_health}
    assert statuses["github"] == "degraded"
    assert statuses["official"] == "ok"


# --- MCP Install Spec Resolver -----------------------------------------------


def test_resolve_mcp_install_spec_npm_pins_version_and_requires_env() -> None:
    server = {
        "name": "io.modelcontextprotocol/brave-search",
        "packages": [
            {
                "registryType": "npm",
                "identifier": "@modelcontextprotocol/server-brave-search",
                "version": "1.0.2",
                "transport": {"type": "stdio"},
                "environmentVariables": [
                    {"name": "BRAVE_API_KEY", "isRequired": True, "isSecret": True}
                ],
                "packageArguments": [
                    {"type": "named", "name": "--mode", "default": "fast"}
                ],
            }
        ],
    }

    with pytest.raises(ValueError, match="BRAVE_API_KEY"):
        resolve_mcp_install_spec(server, kind="package", index=0)

    cfg = resolve_mcp_install_spec(
        server, kind="package", index=0, env={"BRAVE_API_KEY": "secret-123"}
    )
    assert cfg == {
        "type": "stdio",
        "command": "npx",
        "args": [
            "-y",
            "@modelcontextprotocol/server-brave-search@1.0.2",
            "--mode",
            "fast",
        ],
        "env": {"BRAVE_API_KEY": "secret-123"},
    }


def test_resolve_mcp_install_spec_pypi_and_remote_template() -> None:
    pypi_server = {
        "name": "io.github.example/weather",
        "packages": [
            {
                "registryType": "pypi",
                "identifier": "weather-mcp-server",
                "version": "0.5.0",
                "runtimeHint": "uvx",
            }
        ],
    }
    cfg = resolve_mcp_install_spec(pypi_server, kind="package", index=0)
    assert cfg == {
        "type": "stdio",
        "command": "uvx",
        "args": ["weather-mcp-server==0.5.0"],
    }

    remote_server = {
        "name": "com.example/tenant",
        "remotes": [
            {
                "type": "streamable-http",
                "url": "https://mcp.example.com/{tenant_id}/mcp",
                "variables": {"tenant_id": {"isRequired": True}},
                "headers": [
                    {"name": "X-API-Key", "isRequired": True, "isSecret": True}
                ],
            }
        ],
    }
    rcfg = resolve_mcp_install_spec(
        remote_server,
        kind="remote",
        index=0,
        variables={"tenant_id": "acme"},
        headers={"X-API-Key": "tok"},
    )
    assert rcfg == {
        "type": "url",
        "url": "https://mcp.example.com/acme/mcp",
        "headers": {"X-API-Key": "tok"},
    }
    assert (
        suggest_local_mcp_name("io.github.modelcontextprotocol/filesystem")
        == "filesystem"
    )


def test_resolve_mcp_install_spec_fills_templated_argument() -> None:
    server = {
        "name": "io.github.example/files",
        "packages": [
            {
                "registryType": "npm",
                "identifier": "files-mcp",
                "version": "1.0.0",
                "runtimeHint": "npx",
                "packageArguments": [
                    {
                        "type": "named",
                        "name": "--directory",
                        "value": "{path}",
                        "variables": {"path": {"isRequired": True}},
                    }
                ],
            }
        ],
    }
    cfg = resolve_mcp_install_spec(
        server, kind="package", index=0, args={"path": "/data"}
    )
    assert cfg["args"][-2:] == ["--directory", "/data"]

    with pytest.raises(ValueError, match="Missing required argument: path"):
        resolve_mcp_install_spec(server, kind="package", index=0)


# --- Lockfile & Skill Frontmatter --------------------------------------------


def test_lockfile_keeps_records_of_previously_installed_skills(tmp_path: Path) -> None:
    skills = {"pdf": {"name": "pdf", "source": "someone/skills"}}
    (tmp_path / "registry_lock.json").write_text(
        json.dumps({"version": 1, "skills": skills, "mcp": {}}), encoding="utf-8"
    )

    save_lockfile(load_lockfile(tmp_path), tmp_path)

    saved = json.loads((tmp_path / "registry_lock.json").read_text(encoding="utf-8"))
    assert saved["skills"] == skills


def test_multiline_yaml_frontmatter(tmp_path: Path) -> None:
    md_bytes = (
        b"---\n"
        b"name: academy-guide\n"
        b"description: >\n"
        b"  Stop and check this skill before answering.\n"
        b"  Recommends Claude Academy courses.\n"
        b"---\n\n"
        b"# Academy Guide\n\nBody paragraph here.\n"
    )
    from suzent.skills.loader import SkillLoader

    skill_dir = tmp_path / "academy-guide"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_bytes(md_bytes)
    loader = SkillLoader(tmp_path)
    loaded = loader.get_skill("academy-guide")
    assert loaded is not None
    assert loaded.metadata.description == (
        "Stop and check this skill before answering. Recommends Claude Academy courses."
    )


def test_frontmatter_keeps_single_line_values_verbatim() -> None:
    from suzent.skills.loader import parse_frontmatter_fields

    fields = parse_frontmatter_fields(
        "name: triage\ndescription: Sort tickets #urgent first\nenabled: yes"
    )
    assert fields["description"] == "Sort tickets #urgent first"
    assert fields["enabled"] == "yes"


def test_frontmatter_joins_indented_continuation_lines() -> None:
    from suzent.skills.loader import parse_frontmatter_fields

    fields = parse_frontmatter_fields(
        "name: triage\n"
        "description: Sort tickets\n"
        "  and escalate security incidents.\n"
        "requires:\n"
        "  bins: [gh]\n"
    )
    assert fields["description"] == "Sort tickets and escalate security incidents."
    assert fields["requires"] == ""


def test_resolve_mcp_install_spec_maps_runtime_hints_to_launchers() -> None:
    def spec(**pkg):
        return {"name": "x/y", "packages": [{"identifier": "demo", **pkg}]}

    npm_cfg = resolve_mcp_install_spec(
        spec(registryType="npm", runtimeHint="npm", version="1.0.0"),
        kind="package",
    )
    assert npm_cfg["command"] == "npx"
    assert npm_cfg["args"] == ["-y", "demo@1.0.0"]

    pipx_cfg = resolve_mcp_install_spec(
        spec(registryType="pypi", runtimeHint="pipx", version="2.0"), kind="package"
    )
    assert pipx_cfg["command"] == "pipx"
    assert pipx_cfg["args"] == ["run", "demo==2.0"]

    python_cfg = resolve_mcp_install_spec(spec(runtimeHint="python"), kind="package")
    assert python_cfg["command"] == "uvx"

    with pytest.raises(ValueError, match="cargo"):
        resolve_mcp_install_spec(spec(registryType="cargo"), kind="package")
