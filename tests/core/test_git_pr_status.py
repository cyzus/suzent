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


def test_resolve_pr_statuses_async_batches_dedupes_and_caches_tiered_ttls(
    monkeypatch,
) -> None:
    import asyncio

    prs.clear_pr_status_cache()
    probe_calls: list[tuple[str, str, int]] = []
    fail_mode = False

    def fake_gh(owner: str, repo: str, number: int):
        probe_calls.append((owner, repo, number))
        if fail_mode:
            return False, None
        if number == 1288:
            return True, {
                "number": 1288,
                "title": "feat: refine PR chip hover card",
                "state": "OPEN",
                "is_draft": False,
                "url": f"https://github.com/{owner}/{repo}/pull/1288",
                "head_sha": "sha-open",
                "head_branch": "feat/pr-chip",
                "owner": owner,
                "repo": repo,
                "review_status": "NONE",
                "merge_state": "CLEAN",
                "ci_status": "PASSING",
                "ci_passed": 5,
                "ci_failed": 0,
                "ci_pending": 0,
                "ci_total": 5,
            }
        if number == 1200:
            return True, {
                "number": 1200,
                "title": "fix: merged change",
                "state": "MERGED",
                "is_draft": False,
                "url": f"https://github.com/{owner}/{repo}/pull/1200",
                "head_sha": "sha-merged",
                "head_branch": "fix/merged",
                "owner": owner,
                "repo": repo,
                "review_status": "APPROVED",
                "merge_state": "CLEAN",
                "ci_status": "PASSING",
                "ci_passed": 3,
                "ci_failed": 0,
                "ci_pending": 0,
                "ci_total": 3,
            }
        return False, None

    monkeypatch.setattr(prs, "_probe_by_number_via_gh", fake_gh)
    monkeypatch.setattr(prs, "_probe_by_number_via_github_api", lambda o, r, n: None)

    result = asyncio.run(
        prs.resolve_pr_statuses_async(
            [
                ("cyzus", "suzent", 1288),
                ("Cyzus", "Suzent", 1288),  # duplicate (case-insensitive)
                ("cyzus", "suzent", 1200),
                ("cyzus", "suzent", 9999),  # unavailable -> negative cache
                ("../bad", "suzent", 1),  # invalid slug ignored
                ("cyzus", "suzent", 0),  # invalid number ignored
            ]
        )
    )

    assert len(probe_calls) == 3
    assert [p["number"] for p in result["pull_requests"]] == [1288, 1200]
    assert result["unavailable"] == ["cyzus/suzent#9999"]

    # Verify tiered TTLs in cache.
    open_entry = prs._pr_cache[prs._number_cache_key("cyzus", "suzent", 1288)]
    merged_entry = prs._pr_cache[prs._number_cache_key("cyzus", "suzent", 1200)]
    neg_entry = prs._pr_cache[prs._number_cache_key("cyzus", "suzent", 9999)]
    assert open_entry.ttl == prs._ON_DEMAND_OPEN_TTL_SECONDS
    assert merged_entry.ttl == prs._ON_DEMAND_TERMINAL_TTL_SECONDS
    assert neg_entry.ttl == prs._ON_DEMAND_NEGATIVE_TTL_SECONDS
    assert merged_entry.ttl > open_entry.ttl

    # Second call serves all three from cache (including negative cache) with zero new probes.
    cached_result = asyncio.run(
        prs.resolve_pr_statuses_async(
            [
                ("cyzus", "suzent", 1288),
                ("cyzus", "suzent", 1200),
                ("cyzus", "suzent", 9999),
            ]
        )
    )
    assert len(probe_calls) == 3
    assert [p["number"] for p in cached_result["pull_requests"]] == [1288, 1200]
    assert cached_result["unavailable"] == ["cyzus/suzent#9999"]

    # Force refresh while offline preserves previously cached PR rather than downgrading.
    fail_mode = True
    preserved = asyncio.run(
        prs.resolve_pr_statuses_async([("cyzus", "suzent", 1288)], force_refresh=True)
    )
    assert len(probe_calls) == 4
    assert len(preserved["pull_requests"]) == 1
    assert preserved["pull_requests"][0]["number"] == 1288
    assert preserved["unavailable"] == []
    prs.clear_pr_status_cache()


def test_resolve_pr_statuses_async_single_flight_deduplicates_concurrent_requests(
    monkeypatch,
) -> None:
    import asyncio

    prs.clear_pr_status_cache()
    calls = 0
    started = threading.Event()
    release = threading.Event()

    def slow_gh(owner: str, repo: str, number: int):
        nonlocal calls
        calls += 1
        started.set()
        release.wait(timeout=2.0)
        return True, {
            "number": number,
            "title": "Single flight PR",
            "state": "OPEN",
            "is_draft": True,
            "url": f"https://github.com/{owner}/{repo}/pull/{number}",
            "head_sha": "abc",
            "head_branch": "feat/sf",
            "owner": owner,
            "repo": repo,
            "review_status": "NONE",
            "merge_state": "UNKNOWN",
            "ci_status": "PENDING",
            "ci_passed": 1,
            "ci_failed": 0,
            "ci_pending": 2,
            "ci_total": 3,
        }

    monkeypatch.setattr(prs, "_probe_by_number_via_gh", slow_gh)
    monkeypatch.setattr(prs, "_probe_by_number_via_github_api", lambda o, r, n: None)

    async def _run():
        t1 = asyncio.create_task(
            prs.resolve_pr_statuses_async([("cyzus", "suzent", 1301)])
        )
        await asyncio.to_thread(started.wait, 1.0)
        t2 = asyncio.create_task(
            prs.resolve_pr_statuses_async([("cyzus", "suzent", 1301)])
        )
        await asyncio.sleep(0.05)
        release.set()
        return await asyncio.gather(t1, t2)

    r1, r2 = asyncio.run(_run())
    assert calls == 1
    assert r1["pull_requests"][0]["number"] == 1301
    assert r1["pull_requests"][0]["is_draft"] is True
    assert r2["pull_requests"][0]["number"] == 1301
    prs.clear_pr_status_cache()


def test_pull_request_statuses_route_validation_and_response(monkeypatch) -> None:
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from suzent.routes.chat_routes import get_pull_request_statuses_route

    prs.clear_pr_status_cache()

    async def fake_resolve(refs, *, force_refresh: bool = False):
        assert refs == [("cyzus", "suzent", 1288)]
        assert force_refresh is True
        return {
            "pull_requests": [
                {
                    "number": 1288,
                    "title": "PR 1288",
                    "state": "OPEN",
                    "is_draft": False,
                    "url": "https://github.com/cyzus/suzent/pull/1288",
                    "head_branch": "feat/x",
                    "owner": "cyzus",
                    "repo": "suzent",
                    "review_status": "NONE",
                    "merge_state": "CLEAN",
                    "ci_status": "PASSING",
                    "ci_passed": 2,
                    "ci_failed": 0,
                    "ci_pending": 0,
                    "ci_total": 2,
                }
            ],
            "unavailable": [],
        }

    monkeypatch.setattr(prs, "resolve_pr_statuses_async", fake_resolve)

    app = Starlette(
        routes=[
            Route(
                "/api/git/pull-requests/status",
                get_pull_request_statuses_route,
                methods=["POST"],
            )
        ]
    )
    client = TestClient(app)

    bad_json = client.post(
        "/api/git/pull-requests/status",
        content="not-json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400

    bad_schema = client.post(
        "/api/git/pull-requests/status",
        json={"pull_requests": [{"owner": "cyzus", "repo": "suzent", "number": -5}]},
    )
    assert bad_schema.status_code == 400

    ok = client.post(
        "/api/git/pull-requests/status",
        json={
            "pull_requests": [{"owner": "cyzus", "repo": "suzent", "number": 1288}],
            "refresh": True,
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert len(body["pull_requests"]) == 1
    assert body["pull_requests"][0]["number"] == 1288
    assert body["unavailable"] == []
