from __future__ import annotations

import threading
import time
from pathlib import Path

from suzent.core import git_pr_status as prs


def test_nonblocking_pr_probe_caches_deduplicates_and_emits_event(
    tmp_path: Path, monkeypatch
) -> None:
    prs.clear_pr_status_cache()
    calls = 0
    probe_started = threading.Event()
    release_probe = threading.Event()
    emitted: list[dict] = []

    def fake_fetch(
        repo_root: Path, branch: str, *, detached: bool = False, head_sha: str = ""
    ):
        nonlocal calls
        calls += 1
        probe_started.set()
        release_probe.wait(timeout=2.0)
        pr = {
            "number": 1019,
            "title": "Unified worktree support",
            "state": "OPEN",
            "is_draft": False,
            "url": "https://github.com/cyzus/suzent/pull/1019",
            "head_sha": head_sha,
        }
        key = (prs._canonical_repo_key(repo_root), branch)
        with prs._cache_lock:
            prs._pr_cache[key] = prs.CachedPRStatus(
                pr=pr,
                head_sha=head_sha,
                fetched_at=time.monotonic(),
                ttl=30.0,
            )
        return pr

    monkeypatch.setattr(prs, "fetch_pr_status_sync", fake_fetch)
    monkeypatch.setattr(
        "suzent.core.stream_registry.emit_bus_event",
        lambda payload: emitted.append(payload),
    )

    # First call returns immediately with None while background probe starts.
    start = time.monotonic()
    first = prs.get_pr_status_nonblocking(
        tmp_path, "feat/wt", head_sha="abc123", chat_id="chat-1"
    )
    elapsed = time.monotonic() - start
    assert first is None
    assert elapsed < 0.2
    assert probe_started.wait(timeout=1.0)

    # Second overlapping call is deduplicated and does not launch a second probe.
    second = prs.get_pr_status_nonblocking(
        tmp_path, "feat/wt", head_sha="abc123", chat_id="chat-1"
    )
    assert second is None
    assert calls == 1

    # Release background probe -> emits git_status_updated and warms cache.
    release_probe.set()
    deadline = time.monotonic() + 2.0
    while not emitted and time.monotonic() < deadline:
        time.sleep(0.02)

    assert len(emitted) == 1
    assert emitted[0]["event"] == "git_status_updated"
    assert emitted[0]["chat_id"] == "chat-1"

    # Subsequent call hits warm cache without re-probing.
    cached = prs.get_pr_status_nonblocking(
        tmp_path, "feat/wt", head_sha="abc123", chat_id="chat-1"
    )
    assert cached is not None
    assert cached["number"] == 1019
    assert calls == 1

    prs.clear_pr_status_cache()


def test_skips_default_branches_and_detached_head(tmp_path: Path, monkeypatch) -> None:
    prs.clear_pr_status_cache()
    called = False

    def fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        return None

    monkeypatch.setattr(prs, "fetch_pr_status_sync", fail_if_called)

    assert prs.get_pr_status_nonblocking(tmp_path, "main", head_sha="aaa") is None
    assert prs.get_pr_status_nonblocking(tmp_path, "master", head_sha="aaa") is None
    assert (
        prs.get_pr_status_nonblocking(
            tmp_path, "detached@1234567", detached=True, head_sha="aaa"
        )
        is None
    )
    time.sleep(0.05)
    assert called is False
    prs.clear_pr_status_cache()


def test_parse_github_remote_urls() -> None:
    assert prs._parse_github_owner_repo("https://github.com/cyzus/suzent.git") == (
        "cyzus",
        "suzent",
    )
    assert prs._parse_github_owner_repo("git@github.com:cyzus/suzent.git") == (
        "cyzus",
        "suzent",
    )
    assert prs._parse_github_owner_repo("https://gitlab.com/org/repo.git") is None
