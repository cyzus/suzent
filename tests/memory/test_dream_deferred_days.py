"""A batch the dream cannot consolidate is set aside and retried, not forgotten."""

import pytest

from suzent.core import dream_runner as dr_mod
from suzent.core.dream_runner import DreamRunner
from suzent.memory.indexer import CoreMemoryFileIndexer
from suzent.memory.markdown_store import MarkdownMemoryStore

TODAY = "2026-12-20"


class _Mgr:
    def __init__(self, store):
        self.markdown_store = store
        self.llm_client = object()

    async def ensure_memory_map(self):
        return None


@pytest.fixture
def store(tmp_path):
    return MarkdownMemoryStore(
        base_dir=tmp_path / "memory", notebook_dir=tmp_path / "notebook"
    )


@pytest.fixture
def runner(monkeypatch, store):
    r = DreamRunner()
    r.agent_fails = False
    r.ranges = []

    async def _agent(mgr, start, end, confirmations=None):
        r.ranges.append((start, end))
        if r.agent_fails:
            raise TimeoutError
        page = store.notebook_dir / "page.md"
        page.write_text(f"run {len(r.ranges)}")

    async def _noop(*a, **k):
        return None

    monkeypatch.setattr("suzent.memory.vault_history.get_history", lambda: None)
    monkeypatch.setattr(dr_mod, "get_memory_manager", lambda: _Mgr(store))
    monkeypatch.setattr(r, "_run_agent", _agent)
    monkeypatch.setattr(r, "_reset_dream_chat", _noop)
    monkeypatch.setattr(r, "_schedule_reindex", lambda mgr: None)
    monkeypatch.setattr(r, "_today_utc", lambda: TODAY)
    monkeypatch.setattr(r, "_days_gone_wrong", lambda: set())
    monkeypatch.setattr(r, "_lint_due", lambda mgr: False)
    return r


async def _log(store, *days):
    for day in days:
        await store.append_daily_log("c1", [{"content": f"fact of {day}"}], date=day)


async def test_a_batch_that_keeps_failing_is_set_aside(runner, store):
    await _log(store, "2026-12-01", "2026-12-02")
    runner.agent_fails = True

    for _ in range(4):
        await runner.force_run()

    assert store.read_watermark() == "2026-12-02"
    assert set(store.read_deferred_days()) == {"2026-12-01", "2026-12-02"}
    assert len(runner.ranges) == 3


async def test_a_deferred_day_is_retried_alone_and_settled(runner, store):
    await _log(store, "2026-12-01", "2026-12-02", "2026-12-10")
    store.write_watermark("2026-12-10")
    store.write_deferred_days(
        {
            "2026-12-01": {"attempts": 0, "last": "2026-12-10"},
            "2026-12-02": {"attempts": 0, "last": "2026-12-10"},
        }
    )

    await runner._tick()

    assert runner.ranges == [("2026-11-30", "2026-12-01")]
    assert set(store.read_deferred_days()) == {"2026-12-02"}
    assert store.read_watermark() == "2026-12-10"


async def test_a_retry_that_fails_waits_longer(runner, store):
    await _log(store, "2026-12-01")
    store.write_watermark("2026-12-10")
    store.write_deferred_days({"2026-12-01": {"attempts": 0, "last": "2026-12-10"}})
    runner.agent_fails = True

    result = await runner.force_run()

    assert result["advanced"] is False
    assert store.read_deferred_days() == {"2026-12-01": {"attempts": 1, "last": TODAY}}
    assert runner._deferred_due(_Mgr(store)) is None
    assert store.read_dream_failures() == {}


async def test_a_day_that_went_wrong_is_read_even_without_a_log(
    runner, store, monkeypatch
):
    """Nothing captured and nothing to file is still a finished run."""
    monkeypatch.setattr(runner, "_days_gone_wrong", lambda: {"2026-12-05"})

    async def _finds_nothing(mgr, start, end, confirmations=None):
        runner.ranges.append((start, end))

    monkeypatch.setattr(runner, "_run_agent", _finds_nothing)

    await runner._tick()

    assert len(runner.ranges) == 1
    assert store.read_watermark() == "2026-12-05"
    assert store.read_dream_failures() == {}


async def test_a_deferred_log_stays_in_the_search_index(store):
    await _log(store, "2026-12-01", "2026-12-02")
    store.write_deferred_days({"2026-12-01": {"attempts": 0, "last": TODAY}})
    store.write_watermark("2026-12-02")

    class _Rows:
        def __getattr__(self, name):
            async def _call(*a, **k):
                return []

            return _call

    indexer = CoreMemoryFileIndexer()
    await indexer._check_and_update_impl(
        store, _Rows(), type("E", (), {"model": None})(), "u1"
    )

    assert indexer._swept == {"archive:2026-12-02.md"}
