"""Upstream AgentSkills providers: Curated Official GitHub repos, skills.sh, and /.well-known/skills/."""

from __future__ import annotations

import io
import re
import tarfile
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

import httpx
import yaml

from suzent.logger import get_logger
from suzent.registry.cache import (
    DOWNLOAD_READ_TIMEOUT,
    CircuitBreaker,
    DiskCache,
    Singleflight,
    make_http_client,
)
from suzent.registry.models import ProviderHealth, RegistrySkillItem

logger = get_logger(__name__)

SKILLS_SH_SEARCH_URL = "https://skills.sh/api/search"
CURATED_FRESH_TTL = 6 * 3600.0
SEARCH_FRESH_TTL = 10 * 60.0
STALE_TTL = 14 * 24 * 3600.0
MAX_TARBALL_BYTES = 50 * 1024 * 1024
MAX_WELL_KNOWN_FILE_BYTES = 2 * 1024 * 1024
MAX_WELL_KNOWN_TOTAL_BYTES = 20 * 1024 * 1024

CURATED_REPOS: list[dict[str, str]] = [
    {
        "repo": "anthropics/skills",
        "author": "Anthropic",
        "prefix": "skills/",
    },
    {
        "repo": "openai/skills",
        "author": "OpenAI",
        "prefix": "skills/.curated/",
    },
    {
        "repo": "vercel-labs/agent-skills",
        "author": "Vercel",
        "prefix": "skills/",
    },
]

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_GITHUB_SOURCE_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_DOMAIN_SOURCE_RE = re.compile(
    r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9-]+)+$"
)

# Minimal offline seed so a completely air-gapped first launch still shows
# curated pointers rather than an empty screen.
OFFLINE_CURATED_SEED: list[dict[str, Any]] = [
    {
        "provider": "curated",
        "uid": "curated:anthropics/skills/frontend-design",
        "name": "frontend-design",
        "title": "frontend-design",
        "description": "Create distinctive, production-grade frontend interfaces.",
        "source": "anthropics/skills",
        "source_type": "github",
        "author": "Anthropic",
        "trust_badge": "official",
        "homepage_url": "https://github.com/anthropics/skills/tree/main/skills/frontend-design",
        "icon_url": "https://github.com/anthropics.png?size=64",
        "subpath": "skills/frontend-design",
    },
    {
        "provider": "curated",
        "uid": "curated:anthropics/skills/mcp-builder",
        "name": "mcp-builder",
        "title": "mcp-builder",
        "description": "Guide for creating high-quality MCP servers for LLM integrations.",
        "source": "anthropics/skills",
        "source_type": "github",
        "author": "Anthropic",
        "trust_badge": "official",
        "homepage_url": "https://github.com/anthropics/skills/tree/main/skills/mcp-builder",
        "icon_url": "https://github.com/anthropics.png?size=64",
        "subpath": "skills/mcp-builder",
    },
    {
        "provider": "curated",
        "uid": "curated:openai/skills/security-best-practices",
        "name": "security-best-practices",
        "title": "security-best-practices",
        "description": "Language and framework security review best practices.",
        "source": "openai/skills",
        "source_type": "github",
        "author": "OpenAI",
        "trust_badge": "official",
        "homepage_url": "https://github.com/openai/skills/tree/main/skills/.curated/security-best-practices",
        "icon_url": "https://github.com/openai.png?size=64",
        "subpath": "skills/.curated/security-best-practices",
    },
    {
        "provider": "curated",
        "uid": "curated:vercel-labs/agent-skills/vercel-react-best-practices",
        "name": "vercel-react-best-practices",
        "title": "vercel-react-best-practices",
        "description": "React and Next.js performance optimization guidelines from Vercel Engineering.",
        "source": "vercel-labs/agent-skills",
        "source_type": "github",
        "author": "Vercel",
        "trust_badge": "official",
        "homepage_url": "https://github.com/vercel-labs/agent-skills/tree/main/skills/vercel-react-best-practices",
        "icon_url": "https://github.com/vercel-labs.png?size=64",
        "subpath": "skills/vercel-react-best-practices",
    },
]


def github_owner_icon(source: str) -> str | None:
    """Return a GitHub organization/user avatar URL for ``owner/repo`` sources."""
    owner = source.strip().split("/", 1)[0]
    if owner and re.fullmatch(r"[A-Za-z0-9_.-]+", owner):
        return f"https://github.com/{owner}.png?size=64"
    return None


def split_skill_md(content: str) -> tuple[dict[str, str], str]:
    """Split a SKILL.md into ``(frontmatter_dict, markdown_body)``.

    Uses ``yaml.safe_load`` so folded/multiline scalars (``description: >``)
    parse accurately, falling back to flat ``key: value`` lines for unquoted
    colons.
    """
    m = _FRONTMATTER_RE.match(content)
    if not m:
        return {}, content.strip()
    raw_fm = m.group(1)
    body = content[m.end() :].strip()
    meta: dict[str, str] = {}
    try:
        loaded = yaml.safe_load(raw_fm)
        if isinstance(loaded, dict):
            for key, value in loaded.items():
                if isinstance(key, str) and value is not None:
                    if isinstance(value, str):
                        meta[key.strip()] = " ".join(value.split())
                    elif isinstance(value, (int, float, bool)):
                        meta[key.strip()] = str(value)
    except yaml.YAMLError:
        pass
    if "name" not in meta or "description" not in meta:
        for line in raw_fm.strip().splitlines():
            if ":" in line and not line.startswith((" ", "\t")):
                key, value = line.split(":", 1)
                k = key.strip()
                v = value.strip().strip("\"'")
                if k and v and k not in meta:
                    meta[k] = v
    return meta, body


def parse_frontmatter(content: str) -> dict[str, str]:
    """Parse YAML frontmatter from SKILL.md."""
    meta, _ = split_skill_md(content)
    return meta


def classify_skill_source(source: str) -> str:
    """Return ``'github'`` for ``owner/repo`` or ``'well_known'`` for a domain."""
    cleaned = (
        source.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
    )
    if _GITHUB_SOURCE_RE.match(cleaned):
        return "github"
    if _DOMAIN_SOURCE_RE.match(cleaned):
        return "well_known"
    raise ValueError(f"Unrecognized skill source: {source!r}")


def _parse_skills_from_tarball(
    tarball_bytes: bytes, *, repo: str, author: str, prefix: str
) -> list[dict[str, Any]]:
    """Index all valid SKILL.md folders inside a GitHub repo archive tarball."""
    skills_by_dir: dict[str, dict[str, Any]] = {}
    scripts_dirs: set[str] = set()

    with tarfile.open(fileobj=io.BytesIO(tarball_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = PurePosixPath(member.name).parts
            if len(parts) < 2:
                continue
            rel = "/".join(parts[1:])
            if prefix and not rel.startswith(prefix):
                continue

            if rel.endswith("/SKILL.md") or rel == "SKILL.md":
                skill_dir = rel.rsplit("/", 1)[0] if "/" in rel else ""
                if member.size > 512 * 1024:
                    continue
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                text = fh.read().decode("utf-8", errors="replace")
                meta = parse_frontmatter(text)
                name = (meta.get("name") or "").strip()
                desc = (meta.get("description") or "").strip()
                if not name or not desc:
                    continue
                skills_by_dir[skill_dir] = {
                    "provider": "curated",
                    "uid": f"curated:{repo}/{name}",
                    "name": name,
                    "title": name,
                    "description": desc,
                    "source": repo,
                    "source_type": "github",
                    "author": author,
                    "trust_badge": "official",
                    "homepage_url": f"https://github.com/{repo}/tree/main/{skill_dir}"
                    if skill_dir
                    else f"https://github.com/{repo}",
                    "icon_url": github_owner_icon(repo),
                    "subpath": skill_dir,
                }
            elif "/scripts/" in f"/{rel}":
                # Record parent skill dir if any file lives inside scripts/
                idx = rel.find("/scripts/")
                if idx > 0:
                    scripts_dirs.add(rel[:idx])

    results: list[dict[str, Any]] = []
    for skill_dir, item in sorted(skills_by_dir.items()):
        item["has_scripts"] = skill_dir in scripts_dirs
        results.append(item)
    return results


class CuratedGitHubSkillsProvider:
    """Indexes official first-party skill repos via codeload tarballs (zero API rate-limit)."""

    provider_id = "curated"

    def __init__(
        self,
        *,
        cache: DiskCache,
        breaker: CircuitBreaker,
        singleflight: Singleflight,
        repos: list[dict[str, str]] | None = None,
        client_factory: Any = None,
    ) -> None:
        self.cache = cache
        self.breaker = breaker
        self.singleflight = singleflight
        self.repos = repos if repos is not None else CURATED_REPOS
        self._client_factory = client_factory or (
            lambda: make_http_client(read_timeout=DOWNLOAD_READ_TIMEOUT)
        )

    async def list_skills(
        self, *, query: str = "", force_refresh: bool = False
    ) -> tuple[list[RegistrySkillItem], ProviderHealth]:
        cache_key = "skills:curated:v2"
        cached = self.cache.get(cache_key)

        raw_items: list[dict[str, Any]] | None = None
        health = ProviderHealth(provider=self.provider_id, status="ok")

        if (
            not force_refresh
            and cached is not None
            and cached.is_fresh(CURATED_FRESH_TTL)
        ):
            raw_items = cached.data if isinstance(cached.data, list) else []
            health = ProviderHealth(
                provider=self.provider_id,
                status="ok",
                from_cache=True,
                cached_at=cached.stored_at,
            )
        elif self.breaker.is_open(self.provider_id):
            raw_items, health = self._fallback(
                cached, self.breaker.last_error(self.provider_id) or "Circuit open"
            )
        else:
            try:
                raw_items = await self.singleflight.do(cache_key, self._fetch_all_repos)
                if raw_items:
                    self.cache.set(cache_key, raw_items)
                    self.breaker.record_success(self.provider_id)
                else:
                    raise RuntimeError("Curated skill repositories returned no entries")
            except Exception as exc:
                err = str(exc) or type(exc).__name__
                self.breaker.record_failure(self.provider_id, err)
                logger.warning("Curated skills refresh failed: {}", err)
                raw_items, health = self._fallback(cached, err)

        items = [RegistrySkillItem.model_validate(item) for item in (raw_items or [])]
        q = query.strip().lower()
        if q:
            items = [
                item
                for item in items
                if q in item.name.lower()
                or q in item.description.lower()
                or q in (item.author or "").lower()
                or q in item.source.lower()
            ]
        return items, health

    async def _fetch_all_repos(self) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        errors: list[str] = []
        async with self._client_factory() as client:
            for spec in self.repos:
                repo = spec["repo"]
                url = f"https://codeload.github.com/{repo}/tar.gz/HEAD"
                try:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    data = resp.content
                    if len(data) > MAX_TARBALL_BYTES:
                        raise ValueError(f"{repo} archive exceeds size cap")
                    collected.extend(
                        _parse_skills_from_tarball(
                            data,
                            repo=repo,
                            author=spec["author"],
                            prefix=spec.get("prefix", ""),
                        )
                    )
                except Exception as exc:
                    errors.append(f"{repo}: {exc}")
                    logger.warning("Failed to fetch curated repo {}: {}", repo, exc)
        if not collected and errors:
            raise RuntimeError("; ".join(errors))
        return collected

    def _fallback(
        self, cached: Any, error: str
    ) -> tuple[list[dict[str, Any]], ProviderHealth]:
        if cached is not None and cached.is_usable_stale(STALE_TTL):
            return (
                cached.data if isinstance(cached.data, list) else [],
                ProviderHealth(
                    provider=self.provider_id,
                    status="stale",
                    from_cache=True,
                    cached_at=cached.stored_at,
                    error=error,
                ),
            )
        return (
            list(OFFLINE_CURATED_SEED),
            ProviderHealth(
                provider=self.provider_id,
                status="degraded",
                from_cache=True,
                error=error,
            ),
        )


class SkillsShProvider:
    """Public unauthenticated search client for Vercel's skills.sh directory."""

    provider_id = "skills_sh"

    def __init__(
        self,
        *,
        cache: DiskCache,
        breaker: CircuitBreaker,
        singleflight: Singleflight,
        search_url: str = SKILLS_SH_SEARCH_URL,
        client_factory: Any = None,
    ) -> None:
        self.cache = cache
        self.breaker = breaker
        self.singleflight = singleflight
        self.search_url = search_url
        self._client_factory = client_factory or make_http_client

    async def search(
        self, query: str, *, limit: int = 24, force_refresh: bool = False
    ) -> tuple[list[RegistrySkillItem], ProviderHealth]:
        q = query.strip()
        if len(q) < 2:
            return [], ProviderHealth(provider=self.provider_id, status="ok")

        cache_key = f"skills:skills_sh:q={q.lower()}:l={limit}"
        cached = self.cache.get(cache_key)
        if (
            not force_refresh
            and cached is not None
            and cached.is_fresh(SEARCH_FRESH_TTL)
        ):
            return (
                self._parse_payload(cached.data),
                ProviderHealth(
                    provider=self.provider_id,
                    status="ok",
                    from_cache=True,
                    cached_at=cached.stored_at,
                ),
            )

        if self.breaker.is_open(self.provider_id):
            return self._fallback(
                cached, self.breaker.last_error(self.provider_id) or "Circuit open"
            )

        async def _fetch() -> dict[str, Any]:
            async with self._client_factory() as client:
                resp = await client.get(
                    self.search_url,
                    params={"q": q, "limit": max(1, min(limit, 50))},
                )
            resp.raise_for_status()
            payload = resp.json()
            if not isinstance(payload, dict) or not isinstance(
                payload.get("skills"), list
            ):
                raise ValueError("Unexpected skills.sh search payload")
            self.cache.set(cache_key, payload)
            return payload

        try:
            payload = await self.singleflight.do(cache_key, _fetch)
            self.breaker.record_success(self.provider_id)
            return (
                self._parse_payload(payload),
                ProviderHealth(provider=self.provider_id, status="ok"),
            )
        except Exception as exc:
            err = (
                f"HTTP {exc.response.status_code}"
                if isinstance(exc, httpx.HTTPStatusError)
                else str(exc) or type(exc).__name__
            )
            self.breaker.record_failure(self.provider_id, err)
            logger.warning("skills.sh search failed: {}", err)
            return self._fallback(cached, err)

    def _parse_payload(self, payload: Any) -> list[RegistrySkillItem]:
        if not isinstance(payload, dict):
            return []
        items: list[RegistrySkillItem] = []
        seen: set[str] = set()
        for raw in payload.get("skills") or []:
            if not isinstance(raw, dict):
                continue
            source = str(raw.get("source") or "").strip()
            skill_id = str(raw.get("skillId") or raw.get("name") or "").strip()
            if not source or not skill_id:
                continue
            try:
                source_type = classify_skill_source(source)
            except ValueError:
                continue
            uid = f"skills_sh:{source}/{skill_id}"
            if uid in seen:
                continue
            seen.add(uid)
            author = source.split("/", 1)[0] if source_type == "github" else source
            trust = (
                "official"
                if source
                in (
                    "anthropics/skills",
                    "openai/skills",
                    "vercel-labs/agent-skills",
                    "vercel-labs/skills",
                )
                else "community"
            )
            homepage = (
                f"https://skills.sh/{source}/{skill_id}"
                if source_type == "github"
                else f"https://skills.sh/site/{source}/{skill_id}"
            )
            installs_raw = raw.get("installs")
            installs = int(installs_raw) if isinstance(installs_raw, int) else None
            items.append(
                RegistrySkillItem(
                    provider=self.provider_id,
                    uid=uid,
                    name=skill_id,
                    title=str(raw.get("name") or skill_id),
                    description="",
                    source=source,
                    source_type=source_type,  # type: ignore[arg-type]
                    author=author,
                    installs=installs,
                    trust_badge=trust,  # type: ignore[arg-type]
                    homepage_url=homepage,
                    icon_url=(
                        github_owner_icon(source) if source_type == "github" else None
                    ),
                    subpath="",
                )
            )
        return items

    def _fallback(
        self, cached: Any, error: str
    ) -> tuple[list[RegistrySkillItem], ProviderHealth]:
        if cached is not None and cached.is_usable_stale(STALE_TTL):
            return (
                self._parse_payload(cached.data),
                ProviderHealth(
                    provider=self.provider_id,
                    status="stale",
                    from_cache=True,
                    cached_at=cached.stored_at,
                    error=error,
                ),
            )
        return (
            [],
            ProviderHealth(provider=self.provider_id, status="degraded", error=error),
        )


def _validate_rel_path(rel_path: str) -> PurePosixPath:
    """Reject absolute paths, traversal segments, and empty paths."""
    p = PurePosixPath(rel_path)
    if (
        not rel_path
        or p.is_absolute()
        or ".." in p.parts
        or any(part in ("", ".") for part in p.parts)
        or "\\" in rel_path
    ):
        raise ValueError(f"Unsafe relative skill file path: {rel_path!r}")
    return p


class WellKnownSkillClient:
    """Fetches skills published via ``https://<domain>/.well-known/skills/index.json``."""

    def __init__(self, *, client_factory: Any = None) -> None:
        self._client_factory = client_factory or (
            lambda: make_http_client(read_timeout=DOWNLOAD_READ_TIMEOUT)
        )

    async def fetch_index(self, domain: str) -> dict[str, Any]:
        clean = (
            domain.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
        )
        if not _DOMAIN_SOURCE_RE.match(clean):
            raise ValueError(f"Invalid well-known domain: {domain!r}")
        url = f"https://{clean}/.well-known/skills/index.json"
        async with self._client_factory() as client:
            resp = await client.get(url)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
            raise ValueError(f"Invalid /.well-known/skills/index.json on {clean}")
        return data

    async def fetch_skill_files(
        self, domain: str, skill_name: str
    ) -> tuple[dict[str, bytes], str]:
        """Download all files declared for ``skill_name`` in ``index.json``."""
        clean = (
            domain.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
        )
        index = await self.fetch_index(clean)
        entry = next(
            (
                s
                for s in index["skills"]
                if isinstance(s, dict) and s.get("name") == skill_name
            ),
            None,
        )
        if entry is None:
            raise ValueError(f"Skill '{skill_name}' not found on {clean}")

        declared_files = [
            str(f) for f in (entry.get("files") or ["SKILL.md"]) if isinstance(f, str)
        ]
        if "SKILL.md" not in declared_files:
            declared_files.insert(0, "SKILL.md")

        files: dict[str, bytes] = {}
        total_bytes = 0
        encoded_skill = quote(skill_name, safe="")
        async with self._client_factory() as client:
            for rel in declared_files:
                safe_rel = _validate_rel_path(rel)
                encoded_rel = "/".join(quote(part, safe="") for part in safe_rel.parts)
                url = (
                    f"https://{clean}/.well-known/skills/{encoded_skill}/{encoded_rel}"
                )
                resp = await client.get(url)
                resp.raise_for_status()
                content = resp.content
                if len(content) > MAX_WELL_KNOWN_FILE_BYTES:
                    raise ValueError(f"Skill file exceeds size limit: {rel}")
                total_bytes += len(content)
                if total_bytes > MAX_WELL_KNOWN_TOTAL_BYTES:
                    raise ValueError("Skill download exceeds total size cap")
                files[safe_rel.as_posix()] = content

        description = str(entry.get("description") or "")
        return files, description
