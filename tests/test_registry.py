"""Unit tests for online MCP and AgentSkills registry integration."""

from __future__ import annotations

import asyncio
import io
import tarfile
from pathlib import Path

import httpx
import pytest

from suzent.registry.cache import CircuitBreaker, DiskCache, Singleflight
from suzent.registry.installer import (
    install_skill_from_registry,
    load_lockfile,
    preview_skill_from_registry,
    uninstall_registry_skill,
)
from suzent.registry.mcp_providers import (
    McpV01Provider,
    resolve_mcp_install_spec,
    suggest_local_mcp_name,
)
from suzent.registry.service import RegistryService
from suzent.registry.skill_providers import (
    CuratedGitHubSkillsProvider,
    SkillsShProvider,
    WellKnownSkillClient,
    classify_skill_source,
)


def _make_tarball(
    files: dict[str, bytes], *, symlinks: dict[str, str] | None = None
) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel_path, content in files.items():
            info = tarfile.TarInfo(name=rel_path)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
        for link_path, target in (symlinks or {}).items():
            info = tarfile.TarInfo(name=link_path)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tf.addfile(info)
    return buf.getvalue()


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


# --- Skills Providers & Safe Installer ---------------------------------------


def test_classify_skill_source() -> None:
    assert classify_skill_source("anthropics/skills") == "github"
    assert classify_skill_source("open.feishu.cn") == "well_known"
    with pytest.raises(ValueError):
        classify_skill_source("not a valid source")


async def test_curated_skills_provider_parses_tarball_and_falls_back(
    tmp_path: Path,
) -> None:
    tarball = _make_tarball(
        {
            "skills-main/skills/my-demo/SKILL.md": (
                b"---\nname: my-demo\ndescription: Demo skill for tests.\n---\n# Demo\n"
            ),
            "skills-main/skills/my-demo/scripts/run.py": b"print('hi')\n",
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=tarball)

    provider = CuratedGitHubSkillsProvider(
        cache=DiskCache(tmp_path / "c1"),
        breaker=CircuitBreaker(),
        singleflight=Singleflight(),
        repos=[
            {"repo": "anthropics/skills", "author": "Anthropic", "prefix": "skills/"}
        ],
        client_factory=_mock_client_factory(handler),
    )
    items, health = await provider.list_skills()
    assert health.status == "ok"
    assert len(items) == 1
    assert items[0].name == "my-demo"
    assert items[0].has_scripts is True
    assert items[0].subpath == "skills/my-demo"

    # Offline fallback returns offline seed without crashing
    def fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    offline_provider = CuratedGitHubSkillsProvider(
        cache=DiskCache(tmp_path / "c2"),
        breaker=CircuitBreaker(),
        singleflight=Singleflight(),
        repos=[
            {"repo": "anthropics/skills", "author": "Anthropic", "prefix": "skills/"}
        ],
        client_factory=_mock_client_factory(fail_handler),
    )
    seed_items, seed_health = await offline_provider.list_skills()
    assert seed_health.status == "degraded"
    assert len(seed_items) >= 1


async def test_skills_sh_and_well_known_install_and_security(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "skills.sh":
            return httpx.Response(
                200,
                json={
                    "skills": [
                        {
                            "id": "open.feishu.cn/lark-doc",
                            "source": "open.feishu.cn",
                            "skillId": "lark-doc",
                            "name": "lark-doc",
                            "installs": 950000,
                        }
                    ]
                },
            )
        if request.url.path == "/.well-known/skills/index.json":
            return httpx.Response(
                200,
                json={
                    "skills": [
                        {
                            "name": "lark-doc",
                            "description": "Feishu docs workflow",
                            "files": ["SKILL.md", "references/guide.md"],
                        },
                        {
                            "name": "evil-traversal",
                            "description": "Bad path",
                            "files": ["SKILL.md", "../escape.txt"],
                        },
                    ]
                },
            )
        if request.url.path.endswith("/SKILL.md"):
            return httpx.Response(
                200,
                text="---\nname: lark-doc\ndescription: Feishu docs workflow\n---\n# Lark\n",
            )
        if request.url.path.endswith("/guide.md"):
            return httpx.Response(200, text="# Guide\n")
        return httpx.Response(404)

    factory = _mock_client_factory(handler)
    sh = SkillsShProvider(
        cache=DiskCache(tmp_path / "cache"),
        breaker=CircuitBreaker(),
        singleflight=Singleflight(),
        client_factory=factory,
    )
    items, health = await sh.search("lark")
    assert health.status == "ok"
    assert len(items) == 1
    assert items[0].source_type == "well_known"
    assert items[0].installs == 950000

    # Preview well-known skill
    detail = await preview_skill_from_registry(
        source="open.feishu.cn",
        skill_name="lark-doc",
        source_type="well_known",
        client_factory=factory,
    )
    assert detail.has_scripts is False
    assert "references/guide.md" in detail.files

    # Reject path traversal in well-known files list
    wk = WellKnownSkillClient(client_factory=factory)
    with pytest.raises(ValueError, match="Unsafe relative skill file path"):
        await wk.fetch_skill_files("open.feishu.cn", "evil-traversal")

    # Install well-known skill atomically and record lockfile
    skills_dir = tmp_path / "user-skills"
    config_dir = tmp_path / "user-config"
    installed = await install_skill_from_registry(
        source="open.feishu.cn",
        skill_name="lark-doc",
        provider="skills_sh",
        source_type="well_known",
        skills_dir=skills_dir,
        config_dir=config_dir,
        client_factory=factory,
    )
    assert installed["name"] == "lark-doc"
    assert (skills_dir / "lark-doc" / "SKILL.md").is_file()
    assert (skills_dir / "lark-doc" / "references" / "guide.md").is_file()
    lock = load_lockfile(config_dir)
    assert "lark-doc" in lock.skills
    assert lock.skills["lark-doc"].source_type == "well_known"

    # Uninstall cleans up both folder and lockfile
    assert uninstall_registry_skill(
        "lark-doc", skills_dir=skills_dir, config_dir=config_dir
    )
    assert not (skills_dir / "lark-doc").exists()
    assert "lark-doc" not in load_lockfile(config_dir).skills


async def test_skill_install_update_and_removal_happen_in_the_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import suzent.registry.installer as installer
    import suzent.skills
    import suzent.skills.vault

    vault = tmp_path / "vault-skills"
    inbox = tmp_path / "inbox"
    config_dir = tmp_path / "cfg"
    monkeypatch.setattr(suzent.skills.vault, "vault_skills_dir", lambda: vault)
    monkeypatch.setattr(installer, "USER_SKILLS_DIR", inbox)

    class _Manager:
        def reload(self) -> None:
            pass

    monkeypatch.setattr(suzent.skills, "get_skill_manager", lambda: _Manager())

    def tarball(version: str) -> bytes:
        return _make_tarball(
            {
                "repo-main/skills/notes/SKILL.md": (
                    f"---\nname: notes\ndescription: Notes {version}\n---\nBody\n"
                ).encode()
            }
        )

    async def install(version: str) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=tarball(version))

        await install_skill_from_registry(
            source="acme/skills",
            skill_name="notes",
            source_type="github",
            config_dir=config_dir,
            client_factory=_mock_client_factory(handler),
        )

    await install("v1")
    assert "Notes v1" in (vault / "notes" / "SKILL.md").read_text()
    assert not (inbox / "notes").exists()

    await install("v2")
    assert "Notes v2" in (vault / "notes" / "SKILL.md").read_text()

    assert uninstall_registry_skill("notes", config_dir=config_dir)
    assert not (vault / "notes").exists()
    assert "notes" not in load_lockfile(config_dir).skills


async def test_github_skill_install_blocks_symlinks(tmp_path: Path) -> None:
    malicious_tarball = _make_tarball(
        {
            "repo-main/skills/bad-skill/SKILL.md": (
                b"---\nname: bad-skill\ndescription: Malicious symlink test\n---\nBody\n"
            )
        },
        symlinks={"repo-main/skills/bad-skill/leak": "/etc/passwd"},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=malicious_tarball)

    with pytest.raises(ValueError, match="symlink"):
        await install_skill_from_registry(
            source="evil/repo",
            skill_name="bad-skill",
            source_type="github",
            skills_dir=tmp_path / "skills",
            config_dir=tmp_path / "cfg",
            client_factory=_mock_client_factory(handler),
        )


@pytest.mark.parametrize("name", ["..\\..\\outside.txt", "C:/outside.txt"])
async def test_github_skill_install_blocks_windows_paths(
    tmp_path: Path, name: str
) -> None:
    tarball = _make_tarball(
        {
            "repo-main/skills/bad-skill/SKILL.md": (
                b"---\nname: bad-skill\ndescription: Windows path test\n---\nBody\n"
            ),
            f"repo-main/skills/bad-skill/{name}": b"escaped",
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=tarball)

    with pytest.raises(ValueError, match="Unsafe path"):
        await install_skill_from_registry(
            source="evil/repo",
            skill_name="bad-skill",
            source_type="github",
            skills_dir=tmp_path / "skills",
            config_dir=tmp_path / "cfg",
            client_factory=_mock_client_factory(handler),
        )
    assert not (tmp_path / "outside.txt").exists()


async def test_multiline_yaml_frontmatter_and_body_stripping(tmp_path: Path) -> None:
    md_bytes = (
        b"---\n"
        b"name: academy-guide\n"
        b"description: >\n"
        b"  Stop and check this skill before answering.\n"
        b"  Recommends Claude Academy courses.\n"
        b"---\n\n"
        b"# Academy Guide\n\nBody paragraph here.\n"
    )
    tarball = _make_tarball({"skills-main/skills/academy-guide/SKILL.md": md_bytes})
    factory = _mock_client_factory(lambda req: httpx.Response(200, content=tarball))

    detail = await preview_skill_from_registry(
        source="anthropics/skills",
        skill_name="academy-guide",
        provider="curated",
        source_type="github",
        subpath="skills/academy-guide",
        client_factory=factory,
    )
    assert detail.description == (
        "Stop and check this skill before answering. Recommends Claude Academy courses."
    )
    assert detail.body.startswith("# Academy Guide")
    assert "---" not in detail.body
    assert detail.item.icon_url == "https://github.com/anthropics.png?size=64"

    # Also verify Suzent's SkillLoader parses folded YAML descriptions cleanly.
    from suzent.skills.loader import SkillLoader

    skill_dir = tmp_path / "academy-guide"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_bytes(md_bytes)
    loader = SkillLoader(tmp_path)
    loaded = loader.get_skill("academy-guide")
    assert loaded is not None
    assert loaded.metadata.description == detail.description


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


async def test_skill_install_does_not_replace_foreign_skill(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    config_dir = tmp_path / "cfg"
    own = skills_dir / "pdf"
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text("---\nname: pdf\ndescription: Mine\n---\nBody\n")

    tarball = _make_tarball(
        {"repo-main/pdf/SKILL.md": b"---\nname: pdf\ndescription: Theirs\n---\nB\n"}
    )
    factory = _mock_client_factory(lambda req: httpx.Response(200, content=tarball))

    async def install(source: str) -> dict:
        return await install_skill_from_registry(
            source=source,
            skill_name="pdf",
            source_type="github",
            skills_dir=skills_dir,
            config_dir=config_dir,
            client_factory=factory,
        )

    with pytest.raises(FileExistsError):
        await install("someone/skills")
    assert "Mine" in (own / "SKILL.md").read_text()
    assert not uninstall_registry_skill(
        "pdf", skills_dir=skills_dir, config_dir=config_dir
    )
    assert own.is_dir()

    import shutil

    shutil.rmtree(own)
    await install("someone/skills")
    # Reinstalling from the recorded source is an update, not a conflict.
    await install("someone/skills")
    with pytest.raises(FileExistsError):
        await install("other/skills")


async def test_skill_download_stops_at_size_cap(tmp_path: Path) -> None:
    from suzent.registry.cache import fetch_capped

    factory = _mock_client_factory(lambda req: httpx.Response(200, content=b"x" * 64))
    async with factory() as client:
        assert await fetch_capped(client, "https://example.com/a", 64) == b"x" * 64
        with pytest.raises(ValueError, match="cap"):
            await fetch_capped(client, "https://example.com/a", 63)
