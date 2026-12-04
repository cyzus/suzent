"""Standard MCP Registry v0.1 client and install-spec resolver.

Both GitHub MCP Registry (``https://api.mcp.github.com/v0.1``) and the Official
MCP Registry (``https://registry.modelcontextprotocol.io/v0.1``) implement the
same MCP Registry v0.1 REST API and ``server.json`` schema, so a single
``McpV01Provider`` handles both as well as any custom/enterprise v0.1 registry.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from suzent.logger import get_logger
from suzent.registry.cache import (
    CircuitBreaker,
    DiskCache,
    Singleflight,
    make_http_client,
)
from suzent.registry.models import (
    McpTransportKind,
    ProviderHealth,
    RegistryMcpServer,
    TrustBadge,
)

logger = get_logger(__name__)

GITHUB_MCP_BASE = "https://api.mcp.github.com/v0.1"
OFFICIAL_MCP_BASE = "https://registry.modelcontextprotocol.io/v0.1"

BROWSE_FRESH_TTL = 6 * 3600.0
SEARCH_FRESH_TTL = 10 * 60.0
STALE_TTL = 14 * 24 * 3600.0

_SAFE_LOCAL_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _extract_transports(
    packages: list[dict[str, Any]], remotes: list[dict[str, Any]]
) -> list[McpTransportKind]:
    found: list[McpTransportKind] = []
    for pkg in packages:
        t = (pkg.get("transport") or {}).get("type") or "stdio"
        if t in ("stdio", "streamable-http", "sse") and t not in found:
            found.append(t)
    for rem in remotes:
        t = rem.get("type")
        if t in ("streamable-http", "sse") and t not in found:
            found.append(t)
    return found


def _normalize_v01_entry(
    provider_id: str, raw: dict[str, Any]
) -> RegistryMcpServer | None:
    """Normalize one ``{"server": ..., "_meta": ...}`` entry from v0.1/servers."""
    server = raw.get("server") if isinstance(raw.get("server"), dict) else raw
    if not isinstance(server, dict):
        return None
    name = str(server.get("name") or "").strip()
    if not name:
        return None

    # Ignore non-active entries when official metadata is present.
    outer_meta = raw.get("_meta") if isinstance(raw.get("_meta"), dict) else {}
    official_meta = outer_meta.get("io.modelcontextprotocol.registry/official") or {}
    if isinstance(official_meta, dict):
        status = official_meta.get("status")
        if status and status != "active":
            return None

    inner_meta = server.get("_meta") if isinstance(server.get("_meta"), dict) else {}
    pub_meta = (
        inner_meta.get("io.modelcontextprotocol.registry/publisher-provided") or {}
    )
    gh_meta = pub_meta.get("github") if isinstance(pub_meta, dict) else None
    if not isinstance(gh_meta, dict):
        gh_meta = {}

    packages = [p for p in (server.get("packages") or []) if isinstance(p, dict)]
    remotes = [r for r in (server.get("remotes") or []) if isinstance(r, dict)]
    if not packages and not remotes:
        # Skip entries with no actionable install target (e.g. docs-only stubs)
        # unless they at least have a website URL.
        if not server.get("websiteUrl"):
            return None

    repo = (
        server.get("repository") if isinstance(server.get("repository"), dict) else {}
    )
    repo_url = repo.get("url")
    title = (
        str(server.get("title") or "").strip()
        or str(gh_meta.get("displayName") or "").strip()
        or name.split("/")[-1]
    )
    stars_raw = gh_meta.get("stargazerCount")
    stars = int(stars_raw) if isinstance(stars_raw, int) else None
    icon_url = gh_meta.get("preferredImage") or gh_meta.get("ownerAvatarUrl")
    if not icon_url and isinstance(repo_url, str):
        m = re.match(r"^https?://github\.com/([A-Za-z0-9_.-]+)/", repo_url)
        if m:
            icon_url = f"https://github.com/{m.group(1)}.png?size=64"
    license_name = gh_meta.get("license")

    trust: TrustBadge = "community"
    if name.startswith(("io.modelcontextprotocol/", "io.github.modelcontextprotocol/")):
        trust = "official"
    elif provider_id == "github" and gh_meta.get("isInOrganization"):
        trust = "verified"

    return RegistryMcpServer(
        provider=provider_id,
        uid=f"{provider_id}:{name}",
        name=name,
        title=title,
        description=str(server.get("description") or "").strip(),
        version=str(server.get("version") or "").strip(),
        stars=stars,
        license=str(license_name) if license_name else None,
        repository_url=str(repo_url) if repo_url else None,
        website_url=str(server.get("websiteUrl")) if server.get("websiteUrl") else None,
        icon_url=str(icon_url) if icon_url else None,
        transports=_extract_transports(packages, remotes),
        packages=packages,
        remotes=remotes,
        trust_badge=trust,
    )


class McpV01Provider:
    """Client for any MCP Registry v0.1 compatible server."""

    def __init__(
        self,
        provider_id: str,
        base_url: str,
        *,
        cache: DiskCache,
        breaker: CircuitBreaker,
        singleflight: Singleflight,
        send_version_latest: bool = True,
        client_factory: Any = None,
    ) -> None:
        self.provider_id = provider_id
        self.base_url = base_url.rstrip("/")
        self.cache = cache
        self.breaker = breaker
        self.singleflight = singleflight
        self.send_version_latest = send_version_latest
        self._client_factory = client_factory or make_http_client

    async def list_servers(
        self,
        *,
        query: str = "",
        cursor: str | None = None,
        limit: int = 24,
        force_refresh: bool = False,
    ) -> tuple[list[RegistryMcpServer], str | None, ProviderHealth]:
        q = query.strip()
        cache_key = f"mcp:{self.provider_id}:q={q}:c={cursor or ''}:l={limit}"
        fresh_ttl = SEARCH_FRESH_TTL if q else BROWSE_FRESH_TTL
        cached = self.cache.get(cache_key)

        if not force_refresh and cached is not None and cached.is_fresh(fresh_ttl):
            items, next_cursor = self._parse_cached_payload(cached.data)
            return (
                items,
                next_cursor,
                ProviderHealth(
                    provider=self.provider_id,
                    status="ok",
                    from_cache=True,
                    cached_at=cached.stored_at,
                ),
            )

        if self.breaker.is_open(self.provider_id):
            return self._fallback_to_cache(
                cached,
                self.breaker.last_error(self.provider_id) or "Provider circuit open",
            )

        async def _fetch() -> tuple[dict[str, Any], str | None, bool]:
            params: dict[str, Any] = {"limit": max(1, min(limit, 50))}
            if q:
                params["search"] = q
            if cursor:
                params["cursor"] = cursor
            if self.send_version_latest:
                params["version"] = "latest"

            headers: dict[str, str] = {}
            if cached is not None and cached.etag and not force_refresh:
                headers["If-None-Match"] = cached.etag

            async with self._client_factory() as client:
                resp = await client.get(
                    f"{self.base_url}/servers", params=params, headers=headers
                )
            if resp.status_code == 304 and cached is not None:
                self.cache.touch(cache_key)
                return cached.data, cached.etag, True
            resp.raise_for_status()
            payload = resp.json()
            if not isinstance(payload, dict) or not isinstance(
                payload.get("servers"), list
            ):
                raise ValueError("Unexpected MCP registry payload shape")
            etag = resp.headers.get("etag")
            self.cache.set(cache_key, payload, etag=etag)
            return payload, etag, False

        try:
            payload, _, was_304 = await self.singleflight.do(cache_key, _fetch)
            self.breaker.record_success(self.provider_id)
            items, next_cursor = self._parse_cached_payload(payload)
            return (
                items,
                next_cursor,
                ProviderHealth(
                    provider=self.provider_id,
                    status="ok",
                    from_cache=was_304,
                    cached_at=cached.stored_at if was_304 and cached else None,
                ),
            )
        except Exception as exc:
            err = _format_http_error(exc)
            self.breaker.record_failure(self.provider_id, err)
            logger.warning("MCP registry '{}' fetch failed: {}", self.provider_id, err)
            return self._fallback_to_cache(cached, err)

    async def get_server(
        self, server_name: str, version: str = "latest"
    ) -> RegistryMcpServer | None:
        encoded_name = quote(server_name, safe="")
        encoded_ver = quote(version, safe="")
        cache_key = f"mcp:{self.provider_id}:detail:{server_name}:{version}"
        cached = self.cache.get(cache_key)
        if cached is not None and cached.is_fresh(BROWSE_FRESH_TTL):
            return _normalize_v01_entry(self.provider_id, cached.data)
        if self.breaker.is_open(self.provider_id):
            return (
                _normalize_v01_entry(self.provider_id, cached.data)
                if cached is not None
                else None
            )
        try:
            async with self._client_factory() as client:
                resp = await client.get(
                    f"{self.base_url}/servers/{encoded_name}/versions/{encoded_ver}"
                )
            resp.raise_for_status()
            payload = resp.json()
            self.cache.set(cache_key, payload, etag=resp.headers.get("etag"))
            self.breaker.record_success(self.provider_id)
            return _normalize_v01_entry(self.provider_id, payload)
        except Exception as exc:
            self.breaker.record_failure(self.provider_id, _format_http_error(exc))
            if cached is not None:
                return _normalize_v01_entry(self.provider_id, cached.data)
            return None

    def _parse_cached_payload(
        self, payload: Any
    ) -> tuple[list[RegistryMcpServer], str | None]:
        if not isinstance(payload, dict):
            return [], None
        items: list[RegistryMcpServer] = []
        seen: set[str] = set()
        for raw in payload.get("servers") or []:
            if not isinstance(raw, dict):
                continue
            item = _normalize_v01_entry(self.provider_id, raw)
            if item is None or item.name in seen:
                continue
            seen.add(item.name)
            items.append(item)
        meta = (
            payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        )
        next_cursor = meta.get("nextCursor")
        return items, str(next_cursor) if next_cursor else None

    def _fallback_to_cache(
        self, cached: Any, error: str
    ) -> tuple[list[RegistryMcpServer], str | None, ProviderHealth]:
        if cached is not None and cached.is_usable_stale(STALE_TTL):
            items, next_cursor = self._parse_cached_payload(cached.data)
            return (
                items,
                next_cursor,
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
            None,
            ProviderHealth(
                provider=self.provider_id,
                status="degraded",
                from_cache=False,
                error=error,
            ),
        )


def _format_http_error(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "Request timed out"
    if isinstance(exc, httpx.RequestError):
        return f"Network error: {type(exc).__name__}"
    return str(exc) or type(exc).__name__


def suggest_local_mcp_name(registry_name: str) -> str:
    """Turn a reverse-DNS server name into a clean local mcp_store key."""
    tail = registry_name.strip().split("/")[-1] or registry_name.strip()
    cleaned = _SAFE_LOCAL_NAME_RE.sub("-", tail).strip("-")
    return cleaned or "mcp-server"


def _substitute_template(text: str, values: dict[str, str]) -> str:
    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        return values.get(key, match.group(0))

    return re.sub(r"\{([^{}]+)\}", _repl, text)


def _resolve_argument_list(
    specs: list[dict[str, Any]], user_values: dict[str, Any]
) -> list[str]:
    """Resolve MCP server.json packageArguments / runtimeArguments into CLI tokens."""
    tokens: list[str] = []
    for idx, spec in enumerate(specs):
        arg_type = spec.get("type") or "positional"
        name = spec.get("name")
        value_hint = spec.get("valueHint")
        key = str(name or value_hint or f"arg_{idx}")

        fixed_value = spec.get("value")
        default_value = spec.get("default")
        variables = (
            spec.get("variables") if isinstance(spec.get("variables"), dict) else {}
        )

        if fixed_value is not None and not variables:
            val_items = [str(fixed_value)]
        elif fixed_value is not None and variables:
            resolved_vars = {
                vname: str(
                    user_values.get(vname)
                    or (vspec.get("default") if isinstance(vspec, dict) else "")
                    or ""
                )
                for vname, vspec in variables.items()
            }
            for vname, vspec in variables.items():
                if (
                    isinstance(vspec, dict)
                    and vspec.get("isRequired")
                    and not resolved_vars[vname]
                ):
                    raise ValueError(f"Missing required argument: {vname}")
            val_items = [_substitute_template(str(fixed_value), resolved_vars)]
        else:
            raw_val = user_values.get(key)
            if raw_val is None or raw_val == "":
                raw_val = default_value
            if raw_val is None or raw_val == "":
                if spec.get("isRequired"):
                    raise ValueError(f"Missing required argument: {key}")
                continue
            if isinstance(raw_val, list):
                val_items = [str(v).strip() for v in raw_val if str(v).strip()]
            else:
                val_items = [str(raw_val).strip()]

        for item in val_items:
            if not item:
                continue
            if arg_type == "named" and name:
                tokens.extend([str(name), item])
            else:
                tokens.append(item)
    return tokens


def resolve_mcp_install_spec(
    server: dict[str, Any],
    *,
    kind: str,
    index: int = 0,
    env: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    args: dict[str, Any] | None = None,
    variables: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Translate a selected ``remote`` or ``package`` from server.json into mcp_store config.

    Packages pin the exact declared version (``pkg@ver`` / ``pkg==ver``) so a
    server does not silently float onto an unverified release.
    """
    user_env = {k: str(v) for k, v in (env or {}).items() if str(v) != ""}
    user_headers = {k: str(v) for k, v in (headers or {}).items() if str(v) != ""}
    user_args = dict(args or {})
    user_vars = {k: str(v) for k, v in (variables or {}).items() if str(v) != ""}

    if kind == "remote":
        remotes = server.get("remotes") or []
        if not (0 <= index < len(remotes)):
            raise ValueError("Selected remote transport index is out of range")
        remote = remotes[index]
        raw_url = str(remote.get("url") or "").strip()
        if not raw_url:
            raise ValueError("Remote transport is missing url")

        rem_vars = (
            remote.get("variables") if isinstance(remote.get("variables"), dict) else {}
        )
        resolved_vars: dict[str, str] = {}
        for vname, vspec in rem_vars.items():
            val = user_vars.get(vname) or (
                str(vspec.get("default"))
                if isinstance(vspec, dict) and vspec.get("default") is not None
                else ""
            )
            if not val and isinstance(vspec, dict) and vspec.get("isRequired"):
                raise ValueError(f"Missing required URL variable: {vname}")
            if val:
                resolved_vars[vname] = val
        url = _substitute_template(raw_url, resolved_vars)
        if not url.startswith(("http://", "https://")):
            raise ValueError("Remote MCP URL must start with http:// or https://")

        final_headers: dict[str, str] = {}
        for hspec in remote.get("headers") or []:
            if not isinstance(hspec, dict) or not hspec.get("name"):
                continue
            hname = str(hspec["name"])
            val = user_headers.get(hname)
            if val is None and hspec.get("value") is not None:
                val = str(hspec["value"])
            if val is None and hspec.get("default") is not None:
                val = str(hspec["default"])
            if not val and hspec.get("isRequired"):
                raise ValueError(f"Missing required header: {hname}")
            if val:
                final_headers[hname] = val
        for hname, hval in user_headers.items():
            final_headers.setdefault(hname, hval)

        cfg: dict[str, Any] = {"type": "url", "url": url}
        if final_headers:
            cfg["headers"] = final_headers
        return cfg

    if kind == "package":
        packages = server.get("packages") or []
        if not (0 <= index < len(packages)):
            raise ValueError("Selected package index is out of range")
        pkg = packages[index]
        reg_type = str(
            pkg.get("registryType") or pkg.get("registry_name") or ""
        ).lower()
        identifier = str(pkg.get("identifier") or pkg.get("name") or "").strip()
        version = str(pkg.get("version") or "").strip()
        runtime_hint = str(
            pkg.get("runtimeHint") or pkg.get("runtime_hint") or ""
        ).strip()

        if not identifier:
            raise ValueError("Package entry is missing identifier")

        # Validate required environment variables
        final_env: dict[str, str] = {}
        for espec in pkg.get("environmentVariables") or []:
            if not isinstance(espec, dict) or not espec.get("name"):
                continue
            ename = str(espec["name"])
            val = user_env.get(ename)
            if val is None and espec.get("default") is not None:
                val = str(espec["default"])
            if not val and espec.get("isRequired"):
                raise ValueError(f"Missing required environment variable: {ename}")
            if val:
                final_env[ename] = val
        for ename, eval_ in user_env.items():
            final_env.setdefault(ename, eval_)

        runtime_args = _resolve_argument_list(
            pkg.get("runtimeArguments") or [], user_args
        )
        package_args = _resolve_argument_list(
            pkg.get("packageArguments") or [], user_args
        )

        # Infer registry type from runtimeHint when omitted (seen on some GitHub MCP entries).
        if not reg_type:
            if runtime_hint in ("npx", "npm", "pnpx", "bunx"):
                reg_type = "npm"
            elif runtime_hint in ("uvx", "pipx", "python"):
                reg_type = "pypi"
            elif runtime_hint == "docker":
                reg_type = "oci"

        if reg_type == "npm":
            # `npm` itself cannot run a package; only these launchers can.
            command = runtime_hint if runtime_hint in ("npx", "pnpx", "bunx") else "npx"
            pinned = f"{identifier}@{version}" if version else identifier
            base_args = list(runtime_args)
            if command == "npx" and "-y" not in base_args and "--yes" not in base_args:
                base_args.insert(0, "-y")
            cmd_args = [*base_args, pinned, *package_args]
        elif reg_type == "pypi":
            pinned = f"{identifier}=={version}" if version else identifier
            if runtime_hint == "pipx":
                command = "pipx"
                cmd_args = ["run", *runtime_args, pinned, *package_args]
            else:
                command = "uvx"
                cmd_args = [*runtime_args, pinned, *package_args]
        elif reg_type == "oci":
            command = runtime_hint or "docker"
            image = identifier
            if version and ":" not in image.rsplit("/", 1)[-1]:
                image = f"{image}:{version}"
            env_flags: list[str] = []
            for ename in final_env:
                env_flags.extend(["-e", ename])
            cmd_args = [
                "run",
                "-i",
                "--rm",
                *env_flags,
                *runtime_args,
                image,
                *package_args,
            ]
        elif reg_type == "nuget":
            command = runtime_hint or "dnx"
            pinned = f"{identifier}@{version}" if version else identifier
            cmd_args = [*runtime_args, pinned]
            if package_args:
                cmd_args.extend(["--", *package_args])
        else:
            raise ValueError(
                f"Unsupported MCP package registryType: {reg_type or 'unknown'}"
            )

        cfg = {
            "type": "stdio",
            "command": command,
            "args": cmd_args,
        }
        if final_env:
            cfg["env"] = final_env
        return cfg

    raise ValueError(f"Unsupported MCP install kind: {kind!r}")
