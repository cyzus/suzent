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


def test_normalize_pr_entry_summarizes_ci_review_and_merge_state() -> None:
    entry = prs._normalize_pr_entry(
        {
            "number": 1100,
            "title": "Upgrade assembly animation",
            "state": "OPEN",
            "isDraft": False,
            "url": "https://github.com/cyzus/suzent/pull/1100",
            "headRefName": "feat/assembly-slab-snap",
            "headRefOid": "52cc277a97",
            "reviewDecision": "APPROVED",
            "mergeStateStatus": "CLEAN",
            "statusCheckRollup": [
                {"status": "COMPLETED", "conclusion": "SUCCESS"},
                {"status": "COMPLETED", "conclusion": "SKIPPED"},
                {"state": "SUCCESS"},
            ],
        }
    )
    assert entry is not None
    assert entry["owner"] == "cyzus"
    assert entry["repo"] == "suzent"
    assert entry["head_branch"] == "feat/assembly-slab-snap"
    assert entry["review_status"] == "APPROVED"
    assert entry["merge_state"] == "CLEAN"
    assert entry["ci_status"] == "PASSING"
    assert entry["ci_passed"] == 3
    assert entry["ci_failed"] == 0
    assert entry["ci_total"] == 3

    failing = prs._summarize_check_rollup(
        [
            {"status": "COMPLETED", "conclusion": "SUCCESS"},
            {"status": "COMPLETED", "conclusion": "FAILURE"},
            {"status": "IN_PROGRESS", "conclusion": ""},
        ]
    )
    assert failing == {
        "ci_status": "FAILING",
        "ci_passed": 1,
        "ci_failed": 1,
        "ci_pending": 1,
        "ci_total": 3,
    }


def test_get_pr_by_number_nonblocking_caches_peeks_and_invalidates(monkeypatch) -> None:
    prs.clear_pr_status_cache()
    emitted: list[dict] = []
    calls = 0

    def fake_fetch_by_number(owner: str, repo: str, number: int):
        nonlocal calls
        calls += 1
        pr = {
            "number": number,
            "title": "Slab snap",
            "state": "MERGED" if calls > 1 else "OPEN",
            "is_draft": False,
            "url": f"https://github.com/{owner}/{repo}/pull/{number}",
            "head_sha": "abc",
            "head_branch": "feat/assembly-slab-snap",
            "owner": owner,
            "repo": repo,
            "review_status": "APPROVED",
            "merge_state": "CLEAN",
            "ci_status": "PASSING",
            "ci_passed": 12,
            "ci_failed": 0,
            "ci_pending": 0,
            "ci_total": 12,
        }
        key = prs._number_cache_key(owner, repo, number)
        with prs._cache_lock:
            prs._pr_cache[key] = prs.CachedPRStatus(
                pr=pr, head_sha="abc", fetched_at=time.monotonic(), ttl=30.0
            )
        return pr

    monkeypatch.setattr(prs, "fetch_pr_by_number_sync", fake_fetch_by_number)
    monkeypatch.setattr(
        "suzent.core.stream_registry.emit_bus_event",
        lambda payload: emitted.append(payload),
    )

    assert prs.peek_pr_status_cache("cyzus", "suzent", 1100) is None
    assert (
        prs.get_pr_by_number_nonblocking("cyzus", "suzent", 1100, chat_id="chat-1")
        is None
    )

    deadline = time.monotonic() + 2.0
    while not emitted and time.monotonic() < deadline:
        time.sleep(0.02)

    assert len(emitted) == 1
    peeked = prs.peek_pr_status_cache("cyzus", "suzent", 1100)
    assert peeked is not None
    assert peeked["state"] == "OPEN"
    assert peeked["ci_passed"] == 12

    # Invalidation keeps last-known PR while marking cache stale for next read.
    prs.invalidate_pr_cache(owner="cyzus", repo="suzent", number=1100)
    stale_return = prs.get_pr_by_number_nonblocking(
        "cyzus", "suzent", 1100, chat_id="chat-1"
    )
    assert stale_return is not None
    assert stale_return["state"] == "OPEN"

    deadline = time.monotonic() + 2.0
    while len(emitted) < 2 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert prs.peek_pr_status_cache("cyzus", "suzent", 1100)["state"] == "MERGED"
    prs.clear_pr_status_cache()


def test_enrich_rest_pr_combines_commit_statuses_and_paginates_reviews(
    monkeypatch,
) -> None:
    page1_checks = [
        {"status": "completed", "conclusion": "success"} for _ in range(100)
    ]
    page2_checks = [{"status": "completed", "conclusion": "failure"}]
    page1_reviews = [{"user": {"login": "alice"}, "state": "APPROVED"}] + [
        {"user": {"login": f"bot-{i}"}, "state": "COMMENTED"} for i in range(99)
    ]
    page2_reviews = [{"user": {"login": "alice"}, "state": "CHANGES_REQUESTED"}]

    def fake_get_json(_client, url: str, _token: str):
        if "check-runs?per_page=100&page=1" in url:
            return {"total_count": 101, "check_runs": page1_checks}
        if "check-runs?per_page=100&page=2" in url:
            return {"total_count": 101, "check_runs": page2_checks}
        if "status?per_page=100&page=1" in url:
            return {
                "total_count": 1,
                "statuses": [{"context": "external/ci", "state": "failure"}],
            }
        if "reviews?per_page=100&page=1" in url:
            return page1_reviews
        if "reviews?per_page=100&page=2" in url:
            return page2_reviews
        return None

    monkeypatch.setattr(prs, "_github_rest_get_json", fake_get_json)

    enriched = prs._enrich_rest_pr(
        None,  # type: ignore[arg-type]
        "https://api.github.com",
        "token",
        "cyzus",
        "suzent",
        {
            "number": 1101,
            "state": "OPEN",
            "head_sha": "deadbeef",
            "review_status": "NONE",
            "ci_status": "NONE",
            "ci_passed": 0,
            "ci_failed": 0,
            "ci_pending": 0,
            "ci_total": 0,
        },
    )
    assert enriched["ci_status"] == "FAILING"
    assert enriched["ci_passed"] == 100
    assert enriched["ci_failed"] == 2
    assert enriched["ci_total"] == 102
    assert enriched["review_status"] == "CHANGES_REQUESTED"
