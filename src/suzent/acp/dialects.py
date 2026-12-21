"""Dialect adapters and on-disk state probes for local ACP agents.

Mirrors Orca's ``acp-dialects`` & on-disk usage/auth inspection pattern:
- Normalizes vendor-specific error messages (auth required, quota/rate limits).
- Inspects on-disk CLI state (e.g. ``~/.claude``, ``~/.codex``, ``~/.gemini``)
  without waking up the agent subprocess, providing zero-cost auth & usage hints.
"""

from __future__ import annotations

from collections import OrderedDict
import json
import os
import re
import stat
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_DISCOVERY_CACHE_MAX_ENTRIES = 2048


class _BoundedMetadataCache:
    """Thread-safe bounded LRU cache keyed by ``(path, st_size, st_mtime_ns)``."""

    def __init__(self, maxsize: int = _DISCOVERY_CACHE_MAX_ENTRIES) -> None:
        self._maxsize = maxsize
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, int, int], Any] = OrderedDict()

    def get(self, key: tuple[str, int, int]) -> Any:
        with self._lock:
            value = self._entries.get(key)
            if value is not None:
                self._entries.move_to_end(key)
            return value

    def set(self, key: tuple[str, int, int], value: Any) -> None:
        with self._lock:
            self._entries[key] = value
            self._entries.move_to_end(key)
            while len(self._entries) > self._maxsize:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


_claude_session_cache = _BoundedMetadataCache(_DISCOVERY_CACHE_MAX_ENTRIES)
_codex_session_cache = _BoundedMetadataCache(_DISCOVERY_CACHE_MAX_ENTRIES)
_codex_titles_cache = _BoundedMetadataCache(64)
_antigravity_session_cache = _BoundedMetadataCache(_DISCOVERY_CACHE_MAX_ENTRIES)
_antigravity_history_cache = _BoundedMetadataCache(64)


def clear_discovery_cache() -> None:
    """Clear all in-process ACP session discovery metadata caches."""
    _claude_session_cache.clear()
    _codex_session_cache.clear()
    _codex_titles_cache.clear()
    _antigravity_session_cache.clear()
    _antigravity_history_cache.clear()


@dataclass(frozen=True)
class ACPDialect:
    """Per-agent protocol dialect and on-disk state hints."""

    id: str
    # Substrings in JSON-RPC error messages or stderr that indicate auth is required
    # even when the agent did not use standard JSON-RPC code -32000.
    auth_error_patterns: tuple[str, ...] = (
        "not logged in",
        "not signed in",
        "authentication required",
        "login required",
        "unauthorized",
        "please run `claude auth login`",
        "please run `codex login`",
        "please run `agy login`",
        "agy acp --login",
        "invalid api key",
        "api key not found",
    )
    # Substrings indicating quota/rate-limit exhaustion.
    quota_error_patterns: tuple[str, ...] = (
        "rate limit",
        "quota exceeded",
        "quota exhausted",
        "usage limit",
        "too many requests",
        "429",
    )
    # Environment variables to strip before launching this agent so inherited
    # process keys do not override the user's subscription login.
    env_to_strip: tuple[str, ...] = ()
    # Candidate paths (relative to user home) that prove the CLI has local credentials/state.
    auth_paths: tuple[str, ...] = ()
    # Candidate paths (relative to user home) where usage/quota state or config is stored.
    state_dir: str | None = None
    # Supported interaction modes or permission flags if any.
    supports_session_load: bool = True

    def is_auth_error(self, code: int | None, message: str, data: Any = None) -> bool:
        if code == -32000:
            return True
        haystack = f"{message} {data or ''}".lower()
        return any(pat in haystack for pat in self.auth_error_patterns)

    def is_quota_error(self, code: int | None, message: str, data: Any = None) -> bool:
        haystack = f"{message} {data or ''}".lower()
        return any(pat in haystack for pat in self.quota_error_patterns)


GENERIC_DIALECT = ACPDialect(id="generic")

_DIALECTS: dict[str, ACPDialect] = {
    "claude-code": ACPDialect(
        id="claude-code",
        auth_paths=(
            ".claude/.credentials.json",
            ".claude.json",
            ".claude/settings.json",
        ),
        state_dir=".claude",
    ),
    "codex": ACPDialect(
        id="codex",
        auth_paths=(".codex/auth.json", ".codex/config.toml"),
        state_dir=".codex",
    ),
    "gemini": ACPDialect(
        id="gemini",
        auth_paths=(
            ".gemini/oauth_creds.json",
            ".gemini/settings.json",
            ".config/gemini/credentials.json",
        ),
        state_dir=".gemini",
    ),
    "antigravity": ACPDialect(
        id="antigravity",
        auth_paths=(
            ".gemini/antigravity-cli/settings.json",
            ".gemini/antigravity/settings.json",
            ".gemini/oauth_creds.json",
        ),
        state_dir=".gemini/antigravity-cli",
    ),
    "github-copilot-cli": ACPDialect(
        id="github-copilot-cli",
        auth_paths=(".copilot/config.json", ".config/github-copilot/hosts.json"),
        state_dir=".copilot",
    ),
    "qwen-code": ACPDialect(
        id="qwen-code",
        auth_paths=(".qwen/oauth_creds.json", ".qwen/settings.json"),
        state_dir=".qwen",
    ),
    "kimi-code": ACPDialect(
        id="kimi-code",
        auth_paths=(".kimi/config.toml", ".kimi/credentials.json", ".kimi/auth.json"),
        state_dir=".kimi",
    ),
    "grok": ACPDialect(
        id="grok",
        auth_paths=(
            ".grok/config.json",
            ".grok/credentials.json",
            ".config/grok/config.json",
        ),
        state_dir=".grok",
    ),
    "opencode": ACPDialect(
        id="opencode",
        auth_paths=(
            ".local/share/opencode/auth.json",
            ".config/opencode/opencode.json",
        ),
        state_dir=".local/share/opencode",
    ),
    "cursor": ACPDialect(
        id="cursor",
        auth_paths=(".cursor/cli-config.json", ".cursor/auth.json"),
        state_dir=".cursor",
    ),
    "cline": ACPDialect(
        id="cline",
        auth_paths=(".cline/config.json",),
        state_dir=".cline",
    ),
    "goose": ACPDialect(
        id="goose",
        auth_paths=(".config/goose/config.yaml", ".config/goose/profiles.yaml"),
        state_dir=".config/goose",
    ),
    "hermes": ACPDialect(
        id="hermes",
        auth_paths=(".hermes/config.yaml", ".hermes/.env"),
        state_dir=".hermes",
    ),
    "openclaw": ACPDialect(
        id="openclaw",
        auth_paths=(".openclaw/openclaw.json", ".openclaw/config.json"),
        state_dir=".openclaw",
    ),
    "auggie": ACPDialect(
        id="auggie",
        auth_paths=(".augment/session.json", ".config/augment/session.json"),
        state_dir=".augment",
    ),
    "kilo": ACPDialect(
        id="kilo",
        auth_paths=(".kilocode/config.json",),
        state_dir=".kilocode",
    ),
}


_DIALECT_ALIASES: dict[str, str] = {
    "antigravity-acp": "antigravity",
    "agy": "antigravity",
}


def get_dialect(agent_id: str) -> ACPDialect:
    canonical = _DIALECT_ALIASES.get(agent_id, agent_id)
    return _DIALECTS.get(canonical, GENERIC_DIALECT)


def inspect_local_agent_state(
    agent_id: str, agent_env: dict[str, str] | None = None
) -> dict[str, Any]:
    """Read on-disk CLI state without spawning the agent process.

    Returns a dictionary with:
    - ``auth_hint``: ``"ok"`` if local credentials/API key are detected, else ``None``.
    - ``usage_summary``: optional human-readable string (e.g. account email, plan, or
      recent token/session activity) when discoverable on disk.
    """
    dialect = get_dialect(agent_id)
    home = Path.home()
    env = {**os.environ, **(agent_env or {})}

    auth_hint: str | None = None
    usage_summary: str | None = None

    # 1. Check explicit API key env vars for API-backed agents
    if agent_id in ("claude-code", "claude-code-api") and env.get("ANTHROPIC_API_KEY"):
        auth_hint = "ok"
    elif agent_id == "codex" and env.get("OPENAI_API_KEY"):
        auth_hint = "ok"
    elif agent_id in ("gemini", "antigravity", "antigravity-acp", "agy") and (
        env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY")
    ):
        auth_hint = "ok"

    # 2. Check on-disk auth files
    for rel in dialect.auth_paths:
        candidate = home / rel
        try:
            if candidate.is_file() and candidate.stat().st_size > 2:
                auth_hint = "ok"
                summary = _extract_summary_from_file(agent_id, candidate)
                if summary:
                    usage_summary = summary
                break
        except OSError:
            continue

    # 3. Check state directory for usage/quota or recent session count if summary still empty
    if dialect.state_dir and not usage_summary:
        state_path = home / dialect.state_dir
        try:
            if state_path.is_dir():
                usage_summary = _extract_dir_usage_summary(agent_id, state_path)
        except OSError:
            pass

    return {
        "auth_hint": auth_hint,
        "usage_summary": usage_summary,
    }


def _extract_summary_from_file(agent_id: str, path: Path) -> str | None:
    """Best-effort, non-secret metadata extraction (plan tier or account label)."""
    if path.suffix != ".json":
        return None
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        if len(raw) > 512_000:
            return None
        data = json.loads(raw)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None

    # Claude credentials / config metadata (never expose tokens!)
    if agent_id in ("claude-code", "claude-code-api"):
        oauth = data.get("claudeAiOauth")
        if isinstance(oauth, dict):
            sub = oauth.get("subscriptionType") or oauth.get("rateLimitTier")
            if isinstance(sub, str) and sub.strip():
                return f"Plan: {sub.strip()}"
        acct = data.get("oauthAccount")
        if isinstance(acct, dict):
            email = acct.get("emailAddress")
            if isinstance(email, str) and email.strip():
                return email.strip()

    # Codex auth.json metadata
    if agent_id == "codex":
        tokens = data.get("tokens")
        if isinstance(tokens, dict) and tokens.get("account_id"):
            return "ChatGPT Account"
        if data.get("OPENAI_API_KEY"):
            return "API Key"

    return None


def _extract_dir_usage_summary(agent_id: str, state_path: Path) -> str | None:
    """Check on-disk usage or stats files when present."""
    # Claude stats-cache.json if present
    if agent_id in ("claude-code", "claude-code-api"):
        stats_file = state_path / "stats-cache.json"
        if stats_file.is_file():
            try:
                data = json.loads(
                    stats_file.read_text(encoding="utf-8", errors="replace")
                )
                if isinstance(data, dict):
                    total_sessions = data.get("totalSessions")
                    if isinstance(total_sessions, int) and total_sessions > 0:
                        return f"{total_sessions} local CLI sessions"
            except Exception:
                pass
    return None


def _normalize_cwd_for_match(cwd: str) -> str:
    """Normalize a path string for case-insensitive workspace comparison."""
    cleaned = str(cwd or "").strip()
    if cleaned.lower().startswith("file:///"):
        cleaned = cleaned[8:]
    elif cleaned.lower().startswith("file://"):
        cleaned = cleaned[7:]
    cleaned = cleaned.replace("\\", "/").rstrip("/")
    return cleaned.lower()


def _encode_claude_project_slug(cwd: str) -> str:
    """Encode a filesystem path the way Claude Code names ``~/.claude/projects/<slug>``."""
    import re

    cleaned = str(cwd or "").strip().rstrip("\\/")
    return re.sub(r"[^a-zA-Z0-9]", "-", cleaned).lower()


def _clean_session_title(raw: str, max_len: int = 120) -> str:
    text = " ".join(str(raw or "").split())
    if not text:
        return ""
    return text[: max_len - 1] + "…" if len(text) > max_len else text


def discover_local_agent_sessions(
    agent_id: str | None = None,
    cwd: str | None = None,
    *,
    query: str | None = None,
    limit: int = 15,
    exclude_ids: set[str] | None = None,
    home: Path | None = None,
) -> list[dict[str, Any]]:
    """Zero-wakeup local disk discovery of external CLI sessions (metadata only).

    Scans on-disk session files for ``agent_id`` (or all supported agents when
    omitted/``"all"``) without spawning any subprocess. Returns a list of
    ``{session_id, agent_id, title, cwd, updated_at, mtime}`` sorted
    newest-first, optionally filtered by ``query``.
    """
    base_home = home or Path.home()
    target_cwd_norm = _normalize_cwd_for_match(cwd) if cwd else ""
    aid = (agent_id or "").strip().lower()
    q_norm = (query or "").strip().lower()

    items: list[dict[str, Any]] = []
    if not aid or aid in ("all", "claude-code", "claude-code-api", "claude-acp"):
        items.extend(
            _discover_claude_sessions(
                base_home,
                target_cwd_norm,
                cwd or "",
                limit=limit,
                query_norm=q_norm,
                exclude_ids=exclude_ids,
            )
        )
    if not aid or aid in ("all", "codex"):
        items.extend(
            _discover_codex_sessions(
                base_home,
                target_cwd_norm,
                limit=limit,
                query_norm=q_norm,
                exclude_ids=exclude_ids,
            )
        )
    if not aid or aid in ("all", "antigravity", "antigravity-acp", "agy"):
        items.extend(
            _discover_antigravity_sessions(
                base_home,
                target_cwd_norm,
                limit=limit,
                query_norm=q_norm,
                exclude_ids=exclude_ids,
            )
        )

    if exclude_ids:
        items = [it for it in items if it.get("session_id") not in exclude_ids]

    items.sort(key=lambda it: float(it.get("mtime") or 0.0), reverse=True)
    return items[:limit]


def _parse_claude_session_file(fpath: Path) -> dict[str, Any] | None:
    """Parse query-independent metadata from a Claude Code session JSONL file."""
    session_id = fpath.stem
    custom_title = ""
    first_user_title = ""
    session_cwd = ""
    updated_iso = ""
    is_sidechain = False
    try:
        with fpath.open("r", encoding="utf-8", errors="replace") as fh:
            for idx, line in enumerate(fh):
                if idx > 80:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get("isSidechain") is True:
                    is_sidechain = True
                    break
                if not session_cwd and isinstance(obj.get("cwd"), str):
                    session_cwd = obj["cwd"]
                if isinstance(obj.get("timestamp"), str):
                    updated_iso = obj["timestamp"]
                ltype = obj.get("type")
                if ltype == "custom-title" and isinstance(obj.get("customTitle"), str):
                    ct = obj["customTitle"].strip()
                    if ct and ct.lower() != "new session":
                        custom_title = _clean_session_title(ct)
                elif ltype == "summary" and isinstance(obj.get("summary"), str):
                    st_txt = obj["summary"].strip()
                    if st_txt and not custom_title:
                        custom_title = _clean_session_title(st_txt)
                elif not first_user_title:
                    if ltype == "queue-operation" and isinstance(
                        obj.get("content"), str
                    ):
                        first_user_title = _clean_session_title(obj["content"])
                    elif ltype == "user":
                        msg = obj.get("message")
                        if isinstance(msg, dict):
                            content = msg.get("content")
                            if isinstance(content, str):
                                first_user_title = _clean_session_title(content)
                            elif isinstance(content, list):
                                for blk in content:
                                    if isinstance(blk, dict) and isinstance(
                                        blk.get("text"), str
                                    ):
                                        first_user_title = _clean_session_title(
                                            blk["text"]
                                        )
                                        if first_user_title:
                                            break
                if custom_title and session_cwd:
                    break
    except OSError:
        return None

    return {
        "session_id": session_id,
        "custom_title": custom_title,
        "first_user_title": first_user_title,
        "session_cwd": session_cwd,
        "updated_iso": updated_iso,
        "is_sidechain": is_sidechain,
    }


def _discover_claude_sessions(
    home: Path,
    target_cwd_norm: str,
    raw_cwd: str,
    *,
    limit: int = 15,
    query_norm: str = "",
    exclude_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    projects_root = home / ".claude" / "projects"
    if not projects_root.is_dir():
        return []

    target_slug = _encode_claude_project_slug(raw_cwd) if raw_cwd else ""
    candidate_dirs: list[Path] = []
    try:
        for entry in projects_root.iterdir():
            if not entry.is_dir():
                continue
            name_lower = entry.name.lower()
            if target_slug and name_lower == target_slug:
                candidate_dirs.insert(0, entry)
            elif not target_slug or name_lower.startswith(target_slug):
                candidate_dirs.append(entry)
    except OSError:
        return []

    files: list[tuple[float, int, int, Path]] = []
    for d in candidate_dirs:
        try:
            for f in d.glob("*.jsonl"):
                try:
                    st = f.stat()
                    if st.st_size > 0:
                        files.append((st.st_mtime, st.st_size, st.st_mtime_ns, f))
                except OSError:
                    continue
        except OSError:
            continue

    files.sort(key=lambda item: (item[2], item[0]), reverse=True)
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for mtime, st_size, st_mtime_ns, fpath in files:
        if len(results) >= limit:
            break
        session_id = fpath.stem
        if (
            not session_id
            or session_id in seen_ids
            or (exclude_ids and session_id in exclude_ids)
        ):
            continue

        cache_key = (str(fpath), st_size, st_mtime_ns)
        meta = _claude_session_cache.get(cache_key)
        if meta is None:
            meta = _parse_claude_session_file(fpath)
            if meta is None:
                continue
            _claude_session_cache.set(cache_key, meta)

        custom_title = meta["custom_title"]
        first_user_title = meta["first_user_title"]
        session_cwd = meta["session_cwd"]
        updated_iso = meta["updated_iso"]
        is_sidechain = meta["is_sidechain"]

        title = custom_title or first_user_title
        if is_sidechain or not title:
            continue
        if (
            target_cwd_norm
            and session_cwd
            and _normalize_cwd_for_match(session_cwd) != target_cwd_norm
        ):
            continue
        effective_cwd = session_cwd or raw_cwd
        if query_norm and not (
            query_norm in title.lower()
            or query_norm in session_id.lower()
            or query_norm in effective_cwd.lower()
            or query_norm in "claude-code"
        ):
            continue
        latest_iso = (
            datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
            if mtime > 0
            else updated_iso
        )

        seen_ids.add(session_id)
        results.append(
            {
                "session_id": session_id,
                "agent_id": "claude-code",
                "title": title,
                "cwd": effective_cwd,
                "updated_at": latest_iso or updated_iso,
                "mtime": mtime,
            }
        )
    return results


def _load_codex_session_titles(home: Path) -> dict[str, str]:
    """Read AI-generated thread titles from ``~/.codex/session_index.jsonl``."""
    index_file = home / ".codex" / "session_index.jsonl"
    try:
        st = index_file.stat()
    except OSError:
        return {}
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
        return {}

    cache_key = (str(index_file), st.st_size, st.st_mtime_ns)
    cached = _codex_titles_cache.get(cache_key)
    if cached is not None:
        return dict(cached)

    titles: dict[str, str] = {}
    try:
        with index_file.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                sid = str(obj.get("id") or "").strip()
                tname = str(obj.get("thread_name") or "").strip()
                if sid and tname and not tname.startswith("<"):
                    cleaned = _clean_session_title(tname)
                    if cleaned:
                        titles[sid] = cleaned
    except OSError:
        return {}

    _codex_titles_cache.set(cache_key, titles)
    return dict(titles)


def _extract_codex_tail_timestamp(chunk: str) -> str:
    """Extract the latest non-settings ISO timestamp from a Codex rollout tail chunk."""
    for raw_line in reversed(chunk.splitlines()):
        raw_line = raw_line.strip()
        if not raw_line or not raw_line.startswith("{"):
            continue
        try:
            obj = json.loads(raw_line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        if (
            obj.get("type") == "event_msg"
            and payload.get("type") == "thread_settings_applied"
        ):
            continue
        ts = obj.get("timestamp")
        if isinstance(ts, str) and ts.strip():
            return ts.strip()
    return ""


def _tail_codex_activity_timestamp(fpath: Path) -> str:
    """Return the latest non-settings ISO timestamp from the tail of a Codex rollout JSONL.

    ``codex-acp`` appends a ``thread_settings_applied`` event whenever ``session/load``
    runs, touching ``st_mtime`` on disk without any user/assistant turn occurring.
    Scanning the last 8 KiB in reverse recovers the true last turn timestamp.
    """
    try:
        size = fpath.stat().st_size
        if size <= 0:
            return ""
        with fpath.open("rb") as fh:
            fh.seek(max(0, size - 8192))
            chunk = fh.read().decode("utf-8", errors="replace")
        return _extract_codex_tail_timestamp(chunk)
    except OSError:
        return ""


def _parse_codex_session_file(fpath: Path, file_size: int) -> dict[str, Any] | None:
    """Parse query-independent metadata from a Codex rollout JSONL file in one open."""
    session_id = ""
    session_cwd = ""
    updated_iso = ""
    title = ""
    is_subagent = False
    tail_ts = ""

    try:
        with fpath.open("rb") as fh:
            for idx, raw_line in enumerate(fh):
                if idx > 50:
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                ltype = obj.get("type")
                payload = (
                    obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
                )
                if isinstance(obj.get("timestamp"), str):
                    updated_iso = obj["timestamp"]

                if ltype == "session_meta":
                    if (
                        payload.get("thread_source") == "guardian_review"
                        or payload.get("attached_thread") is True
                        or isinstance(payload.get("source"), dict)
                    ):
                        is_subagent = True
                        break
                    session_id = str(
                        payload.get("id") or payload.get("session_id") or ""
                    ).strip()
                    if isinstance(payload.get("cwd"), str):
                        session_cwd = payload["cwd"]
                elif (
                    ltype == "response_item"
                    and payload.get("type") == "message"
                    and payload.get("role") == "user"
                ):
                    content = payload.get("content")
                    if isinstance(content, list):
                        for blk in content:
                            if isinstance(blk, dict) and isinstance(
                                blk.get("text"), str
                            ):
                                txt = blk["text"].strip()
                                if txt and not txt.startswith("<"):
                                    title = _clean_session_title(txt)
                                    break
                elif ltype == "event_msg" and payload.get("type") == "item_completed":
                    item = payload.get("item")
                    if isinstance(item, dict) and item.get("type") == "UserMessage":
                        for blk in item.get("content") or []:
                            if isinstance(blk, dict) and isinstance(
                                blk.get("text"), str
                            ):
                                txt = blk["text"].strip()
                                if txt and not txt.startswith("<"):
                                    title = _clean_session_title(txt)
                                    break
                if session_id and title:
                    break

            if not is_subagent and session_id and file_size > 0:
                fh.seek(max(0, file_size - 8192))
                chunk = fh.read().decode("utf-8", errors="replace")
                tail_ts = _extract_codex_tail_timestamp(chunk)
    except OSError:
        return None

    return {
        "session_id": session_id,
        "session_cwd": session_cwd,
        "updated_iso": updated_iso,
        "title": title,
        "is_subagent": is_subagent,
        "tail_ts": tail_ts,
    }


def _discover_codex_sessions(
    home: Path,
    target_cwd_norm: str,
    *,
    limit: int = 15,
    query_norm: str = "",
    exclude_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []
    sessions_root = home / ".codex" / "sessions"
    if not sessions_root.is_dir():
        return []

    indexed_titles = _load_codex_session_titles(home)

    files: list[tuple[float, int, int, Path]] = []
    try:
        for f in sessions_root.rglob("rollout-*.jsonl"):
            try:
                st = f.stat()
                if st.st_size > 0:
                    files.append((st.st_mtime, st.st_size, st.st_mtime_ns, f))
            except OSError:
                continue
    except OSError:
        return []

    files.sort(key=lambda item: (item[2], item[0]), reverse=True)
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    scan_cap = max(limit * 2, limit + 10)

    for mtime, st_size, st_mtime_ns, fpath in files:
        if len(results) >= scan_cap:
            break

        cache_key = (str(fpath), st_size, st_mtime_ns)
        meta = _codex_session_cache.get(cache_key)
        if meta is None:
            meta = _parse_codex_session_file(fpath, st_size)
            if meta is None:
                continue
            _codex_session_cache.set(cache_key, meta)

        session_id = meta["session_id"]
        session_cwd = meta["session_cwd"]
        updated_iso = meta["updated_iso"]
        title = meta["title"]
        is_subagent = meta["is_subagent"]
        tail_ts = meta["tail_ts"]

        if session_id and session_id in indexed_titles:
            title = indexed_titles[session_id]
        if (
            is_subagent
            or not session_id
            or not title
            or session_id in seen_ids
            or (exclude_ids and session_id in exclude_ids)
        ):
            continue
        if (
            target_cwd_norm
            and session_cwd
            and _normalize_cwd_for_match(session_cwd) != target_cwd_norm
        ):
            continue
        if query_norm and not (
            query_norm in title.lower()
            or query_norm in session_id.lower()
            or query_norm in session_cwd.lower()
            or query_norm in "codex"
        ):
            continue

        effective_mtime = mtime
        if tail_ts:
            try:
                parsed_tail = datetime.fromisoformat(tail_ts.replace("Z", "+00:00"))
                effective_mtime = parsed_tail.timestamp()
            except ValueError:
                pass
        latest_iso = (
            tail_ts
            if tail_ts
            else (
                datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
                if mtime > 0
                else updated_iso
            )
        )

        seen_ids.add(session_id)
        results.append(
            {
                "session_id": session_id,
                "agent_id": "codex",
                "title": title,
                "cwd": session_cwd,
                "updated_at": latest_iso or updated_iso,
                "mtime": effective_mtime,
            }
        )
    results.sort(key=lambda it: float(it.get("mtime") or 0.0), reverse=True)
    return results[:limit]


_ANTIGRAVITY_USER_REQUEST_RE = re.compile(
    r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>",
    re.IGNORECASE | re.DOTALL,
)
_ANTIGRAVITY_METADATA_BLOCK_RE = re.compile(
    r"<(?P<tag>"
    r"ADDITIONAL_METADATA"
    r"|USER_SETTINGS_CHANGE"
    r"|SYSTEM_REMINDER"
    r"|ADDITIONAL_CONTEXT"
    r"|EPHEMERAL_MESSAGE"
    r")\b[^>]*>.*?</(?P=tag)>",
    re.IGNORECASE | re.DOTALL,
)


def _antigravity_roots(home: Path) -> tuple[Path, Path]:
    """Candidate local Antigravity state roots (CLI first, then App/IDE)."""
    return (
        home / ".gemini" / "antigravity-cli",
        home / ".gemini" / "antigravity",
    )


def _clean_antigravity_user_text(raw: Any) -> str:
    if isinstance(raw, list):
        parts: list[str] = []
        for item in raw:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                txt = item["text"].strip()
                if txt:
                    parts.append(txt)
        text = "\n\n".join(parts)
    elif isinstance(raw, str):
        text = raw
    else:
        return ""
    if not text.strip():
        return ""
    match = _ANTIGRAVITY_USER_REQUEST_RE.search(text)
    if match:
        return match.group(1).strip()
    return _ANTIGRAVITY_METADATA_BLOCK_RE.sub("", text).strip()


def _parse_antigravity_timestamp(raw: Any) -> tuple[float, str]:
    """Return ``(epoch_seconds, iso_string)`` from ISO text or numeric epoch."""
    if isinstance(raw, (int, float)) and raw > 0:
        secs = float(raw) / 1000.0 if raw > 1e12 else float(raw)
        try:
            iso = datetime.fromtimestamp(secs, tz=timezone.utc).isoformat()
            return secs, iso
        except (OSError, OverflowError, ValueError):
            return 0.0, ""
    if isinstance(raw, str):
        cleaned = raw.strip()
        if not cleaned:
            return 0.0, ""
        try:
            parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp(), cleaned
        except ValueError:
            pass
    return 0.0, ""


def _load_antigravity_history_index(root: Path) -> dict[str, dict[str, Any]]:
    """Read session metadata indexed in ``<root>/history.jsonl``."""
    history_file = root / "history.jsonl"
    try:
        st = history_file.stat()
    except OSError:
        return {}
    if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
        return {}

    cache_key = (str(history_file), st.st_size, st.st_mtime_ns)
    cached = _antigravity_history_cache.get(cache_key)
    if cached is not None:
        return {k: dict(v) for k, v in cached.items()}

    entries: dict[str, dict[str, Any]] = {}
    try:
        with history_file.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                sid = str(
                    obj.get("conversationId")
                    or obj.get("conversation_id")
                    or obj.get("sessionId")
                    or obj.get("session_id")
                    or obj.get("id")
                    or ""
                ).strip()
                if not sid:
                    continue
                raw_title = (
                    obj.get("title") or obj.get("display") or obj.get("prompt") or ""
                )
                cleaned_title = _clean_session_title(
                    _clean_antigravity_user_text(raw_title)
                )
                workspace = str(
                    obj.get("workspace") or obj.get("cwd") or obj.get("project") or ""
                ).strip()
                ts_epoch, ts_iso = _parse_antigravity_timestamp(
                    obj.get("timestamp")
                    or obj.get("updated_at")
                    or obj.get("created_at")
                )

                current = entries.get(sid)
                if current is None:
                    entries[sid] = {
                        "title": cleaned_title,
                        "cwd": workspace,
                        "updated_iso": ts_iso,
                        "mtime": ts_epoch,
                    }
                else:
                    if not current["title"] and cleaned_title:
                        current["title"] = cleaned_title
                    elif isinstance(obj.get("title"), str) and cleaned_title:
                        current["title"] = cleaned_title
                    if workspace:
                        current["cwd"] = workspace
                    if ts_epoch >= current["mtime"]:
                        current["mtime"] = ts_epoch
                        if ts_iso:
                            current["updated_iso"] = ts_iso
    except OSError:
        return {}

    _antigravity_history_cache.set(cache_key, entries)
    return {k: dict(v) for k, v in entries.items()}


def _extract_antigravity_tail_timestamp(chunk: str) -> str:
    for raw_line in reversed(chunk.splitlines()):
        raw_line = raw_line.strip()
        if not raw_line or not raw_line.startswith("{"):
            continue
        try:
            obj = json.loads(raw_line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        for key in ("created_at", "timestamp", "updated_at"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def _parse_antigravity_session_file(
    fpath: Path, file_size: int
) -> dict[str, Any] | None:
    """Parse query-independent metadata from an Antigravity ``transcript*.jsonl`` file."""
    title = ""
    first_user_title = ""
    session_cwd = ""
    updated_iso = ""
    tail_ts = ""
    is_subagent = False

    try:
        with fpath.open("rb") as fh:
            for idx, raw_line in enumerate(fh):
                if idx > 80:
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue

                if obj.get("is_subagent") is True or obj.get("isSubagent") is True:
                    is_subagent = True
                    break

                for key in ("created_at", "timestamp", "updated_at"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        updated_iso = val.strip()
                        break

                if not session_cwd:
                    for key in ("workspace", "cwd"):
                        val = obj.get(key)
                        if isinstance(val, str) and val.strip():
                            session_cwd = val.strip()
                            break

                ltype = str(obj.get("type") or "").upper()
                if not title and ltype in ("SESSION_META", "METADATA", "SUMMARY"):
                    raw_t = obj.get("title") or obj.get("summary")
                    if isinstance(raw_t, str) and raw_t.strip():
                        title = _clean_session_title(raw_t)
                elif not first_user_title and (
                    ltype == "USER_INPUT" or obj.get("role") == "user"
                ):
                    cleaned = _clean_antigravity_user_text(
                        obj.get("content")
                        if obj.get("content") is not None
                        else obj.get("text")
                    )
                    if cleaned:
                        first_user_title = _clean_session_title(cleaned)

                if first_user_title and session_cwd:
                    break

            if not is_subagent and file_size > 0:
                fh.seek(max(0, file_size - 8192))
                chunk = fh.read().decode("utf-8", errors="replace")
                tail_ts = _extract_antigravity_tail_timestamp(chunk)
    except OSError:
        return None

    return {
        "title": title,
        "first_user_title": first_user_title,
        "session_cwd": session_cwd,
        "updated_iso": updated_iso,
        "tail_ts": tail_ts,
        "is_subagent": is_subagent,
    }


def _discover_antigravity_sessions(
    home: Path,
    target_cwd_norm: str,
    *,
    limit: int = 15,
    query_norm: str = "",
    exclude_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    if limit <= 0:
        return []

    history_by_id: dict[str, dict[str, Any]] = {}
    transcript_candidates: list[tuple[float, int, int, str, Path]] = []

    for root in _antigravity_roots(home):
        if not root.is_dir():
            continue
        root_history = _load_antigravity_history_index(root)
        for sid, info in root_history.items():
            existing = history_by_id.get(sid)
            if existing is None or info["mtime"] > existing["mtime"]:
                merged = dict(existing or {})
                merged.update({k: v for k, v in info.items() if v})
                merged.setdefault("title", "")
                merged.setdefault("cwd", "")
                merged.setdefault("updated_iso", "")
                merged.setdefault("mtime", 0.0)
                history_by_id[sid] = merged

        brain_root = root / "brain"
        if not brain_root.is_dir():
            continue
        try:
            brain_entries = list(brain_root.iterdir())
        except OSError:
            continue
        for entry in brain_entries:
            if not entry.is_dir():
                continue
            sid = entry.name.strip()
            if not sid:
                continue
            logs_dir = entry / ".system_generated" / "logs"
            chosen: Path | None = None
            for fname in ("transcript.jsonl", "transcript_full.jsonl"):
                candidate = logs_dir / fname
                try:
                    st = candidate.stat()
                    if stat.S_ISREG(st.st_mode) and st.st_size > 0:
                        chosen = candidate
                        transcript_candidates.append(
                            (st.st_mtime, st.st_size, st.st_mtime_ns, sid, chosen)
                        )
                        break
                except OSError:
                    continue

    transcript_candidates.sort(key=lambda item: (item[2], item[0]), reverse=True)
    results_by_id: dict[str, dict[str, Any]] = {}
    scan_cap = max(limit * 2, limit + 10)

    for mtime, st_size, st_mtime_ns, session_id, fpath in transcript_candidates:
        if len(results_by_id) >= scan_cap and not query_norm:
            break
        if session_id in results_by_id or (exclude_ids and session_id in exclude_ids):
            continue

        cache_key = (str(fpath), st_size, st_mtime_ns)
        meta = _antigravity_session_cache.get(cache_key)
        if meta is None:
            meta = _parse_antigravity_session_file(fpath, st_size)
            if meta is None:
                continue
            _antigravity_session_cache.set(cache_key, meta)

        if meta["is_subagent"]:
            continue

        hist = history_by_id.get(session_id) or {}
        title = hist.get("title") or meta["title"] or meta["first_user_title"]
        if not title:
            continue

        session_cwd = str(hist.get("cwd") or meta["session_cwd"] or "").strip()
        if (
            target_cwd_norm
            and session_cwd
            and _normalize_cwd_for_match(session_cwd) != target_cwd_norm
        ):
            continue

        if query_norm and not (
            query_norm in title.lower()
            or query_norm in session_id.lower()
            or query_norm in session_cwd.lower()
            or query_norm in "antigravity"
            or query_norm in "agy"
        ):
            continue

        effective_mtime = mtime
        tail_ts = meta["tail_ts"]
        if tail_ts:
            tail_epoch, _ = _parse_antigravity_timestamp(tail_ts)
            if tail_epoch > 0:
                effective_mtime = tail_epoch
        hist_mtime = float(hist.get("mtime") or 0.0)
        if hist_mtime > effective_mtime:
            effective_mtime = hist_mtime

        latest_iso = (
            tail_ts
            or str(hist.get("updated_iso") or "")
            or (
                datetime.fromtimestamp(effective_mtime, tz=timezone.utc).isoformat()
                if effective_mtime > 0
                else meta["updated_iso"]
            )
        )

        results_by_id[session_id] = {
            "session_id": session_id,
            "agent_id": "antigravity",
            "title": title,
            "cwd": session_cwd,
            "updated_at": latest_iso or meta["updated_iso"],
            "mtime": effective_mtime,
        }

    # Include sessions recorded in history.jsonl even when no brain transcript
    # JSONL exists yet (e.g. CLI sessions stored only in SQLite).
    for session_id, hist in history_by_id.items():
        if session_id in results_by_id or (exclude_ids and session_id in exclude_ids):
            continue
        title = str(hist.get("title") or "").strip()
        if not title:
            continue
        session_cwd = str(hist.get("cwd") or "").strip()
        if (
            target_cwd_norm
            and session_cwd
            and _normalize_cwd_for_match(session_cwd) != target_cwd_norm
        ):
            continue
        if query_norm and not (
            query_norm in title.lower()
            or query_norm in session_id.lower()
            or query_norm in session_cwd.lower()
            or query_norm in "antigravity"
            or query_norm in "agy"
        ):
            continue
        effective_mtime = float(hist.get("mtime") or 0.0)
        updated_iso = str(hist.get("updated_iso") or "") or (
            datetime.fromtimestamp(effective_mtime, tz=timezone.utc).isoformat()
            if effective_mtime > 0
            else ""
        )
        results_by_id[session_id] = {
            "session_id": session_id,
            "agent_id": "antigravity",
            "title": title,
            "cwd": session_cwd,
            "updated_at": updated_iso,
            "mtime": effective_mtime,
        }

    results = list(results_by_id.values())
    results.sort(key=lambda it: float(it.get("mtime") or 0.0), reverse=True)
    return results[:limit]
