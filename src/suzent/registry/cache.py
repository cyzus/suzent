"""Resilience primitives for upstream registry access.

Provides:
- ``DiskCache``: atomic JSON cache under ``~/.suzent/cache/registry/`` with
  fresh/stale TTL windows (SWR) and optional ETag metadata.
- ``CircuitBreaker``: per-provider failure isolation (opens after N consecutive
  failures, cools down before a half-open probe).
- ``Singleflight``: coalesces concurrent async calls for the same cache key.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import httpx

from suzent.config.paths import CACHE_DIR
from suzent.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

DEFAULT_CONNECT_TIMEOUT = 4.0
DEFAULT_READ_TIMEOUT = 12.0
DOWNLOAD_READ_TIMEOUT = 60.0
USER_AGENT = "suzent-registry/1.0"


@dataclass
class CacheEntry:
    """One persisted cache record with freshness metadata."""

    data: Any
    stored_at: float
    etag: str | None = None

    def age_seconds(self, now: float | None = None) -> float:
        return max(0.0, (now if now is not None else time.time()) - self.stored_at)

    def is_fresh(self, fresh_ttl: float, now: float | None = None) -> bool:
        return self.age_seconds(now) <= fresh_ttl

    def is_usable_stale(self, stale_ttl: float, now: float | None = None) -> bool:
        return self.age_seconds(now) <= stale_ttl


class DiskCache:
    """Crash-safe JSON disk cache + lightweight in-memory L0 layer."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or (CACHE_DIR / "registry")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._mem: dict[str, CacheEntry] = {}

    def _path_for(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
        return self.root / f"{digest}.json"

    def get(self, key: str) -> CacheEntry | None:
        if key in self._mem:
            return self._mem[key]
        path = self._path_for(key)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or "stored_at" not in raw:
                return None
            entry = CacheEntry(
                data=raw.get("data"),
                stored_at=float(raw["stored_at"]),
                etag=raw.get("etag"),
            )
            self._mem[key] = entry
            return entry
        except Exception as exc:
            logger.debug("Ignoring unreadable registry cache {}: {}", path.name, exc)
            return None

    def set(self, key: str, data: Any, *, etag: str | None = None) -> CacheEntry:
        entry = CacheEntry(data=data, stored_at=time.time(), etag=etag)
        self._mem[key] = entry
        path = self._path_for(key)
        payload = {
            "key": key,
            "stored_at": entry.stored_at,
            "etag": entry.etag,
            "data": data,
        }
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", dir=self.root, delete=False, suffix=".tmp", encoding="utf-8"
            ) as tmp:
                json.dump(payload, tmp)
                tmp_path = Path(tmp.name)
            tmp_path.replace(path)
        except OSError as exc:
            logger.warning("Failed to persist registry cache {}: {}", key, exc)
        return entry

    def touch(self, key: str) -> CacheEntry | None:
        """Refresh stored_at on a 304 Not Modified response without rewriting data."""
        entry = self.get(key)
        if entry is None:
            return None
        return self.set(key, entry.data, etag=entry.etag)


@dataclass
class _BreakerState:
    failures: int = 0
    open_until: float = 0.0
    last_error: str | None = None


class CircuitBreaker:
    """Per-provider circuit breaker isolating flaky or rate-limited upstreams."""

    def __init__(
        self, *, failure_threshold: int = 3, cooldown_seconds: float = 300.0
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._states: dict[str, _BreakerState] = {}

    def is_open(self, provider: str, now: float | None = None) -> bool:
        state = self._states.get(provider)
        if state is None or state.open_until <= 0.0:
            return False
        current = now if now is not None else time.monotonic()
        return current < state.open_until

    def last_error(self, provider: str) -> str | None:
        state = self._states.get(provider)
        return state.last_error if state else None

    def record_success(self, provider: str) -> None:
        self._states.pop(provider, None)

    def record_failure(
        self, provider: str, error: str, now: float | None = None
    ) -> None:
        state = self._states.setdefault(provider, _BreakerState())
        state.failures += 1
        state.last_error = error
        if state.failures >= self.failure_threshold:
            current = now if now is not None else time.monotonic()
            state.open_until = current + self.cooldown_seconds
            logger.warning(
                "Registry provider '{}' circuit opened for {:.0f}s after {} failures: {}",
                provider,
                self.cooldown_seconds,
                state.failures,
                error,
            )


class Singleflight:
    """Coalesce concurrent async calls sharing the same key."""

    def __init__(self) -> None:
        self._inflight: dict[str, asyncio.Task[Any]] = {}

    async def do(self, key: str, fn: Callable[[], Awaitable[T]]) -> T:
        existing = self._inflight.get(key)
        if existing is not None:
            return await asyncio.shield(existing)

        task: asyncio.Task[T] = asyncio.create_task(fn())
        self._inflight[key] = task
        try:
            return await asyncio.shield(task)
        finally:
            if self._inflight.get(key) is task:
                self._inflight.pop(key, None)


def make_http_client(
    *,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    read_timeout: float = DEFAULT_READ_TIMEOUT,
) -> httpx.AsyncClient:
    """Create a configured AsyncClient honoring environment HTTP proxies."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(
            connect=connect_timeout,
            read=read_timeout,
            write=read_timeout,
            pool=connect_timeout,
        ),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=True,
    )


async def fetch_capped(client: httpx.AsyncClient, url: str, max_bytes: int) -> bytes:
    """GET ``url`` and stop reading once the body passes ``max_bytes``."""
    async with client.stream("GET", url) as resp:
        resp.raise_for_status()
        declared = resp.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise ValueError(f"Download exceeds {max_bytes} byte cap: {url}")
        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.aiter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Download exceeds {max_bytes} byte cap: {url}")
            chunks.append(chunk)
    return b"".join(chunks)
