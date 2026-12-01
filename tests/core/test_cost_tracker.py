"""Unit tests for CostTracker analytics, timezone bucketing, and auxiliary LLM cost logging."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlmodel import SQLModel, Session, create_engine

from suzent.core.cost_tracker import (
    CostTracker,
    estimate_cache_savings_usd,
    extract_provider_id,
)
from suzent.database.models import (
    ChatModel,
    CostLedgerModel,
    ProjectModel,
)


@pytest.fixture
def fake_db(tmp_path):
    db_path = tmp_path / "cost_test.sqlite"
    engine = create_engine(f"sqlite:///{db_path}")
    SQLModel.metadata.create_all(engine)
    db = SimpleNamespace(engine=engine)
    with patch("suzent.database.get_database", return_value=db):
        yield db


@pytest.mark.asyncio
async def test_global_cost_all_time_span_and_previous_period(fake_db):
    now = datetime.now(timezone.utc)
    ten_days_ago = now - timedelta(days=9)
    forty_days_ago = now - timedelta(days=40)

    with Session(fake_db.engine) as session:
        session.add_all(
            [
                CostLedgerModel(
                    chat_id="c1",
                    model="anthropic/claude-sonnet-4-5",
                    role="primary",
                    input_tokens=100_000,
                    output_tokens=10_000,
                    cache_read_tokens=80_000,
                    cache_write_tokens=5_000,
                    cost_usd=0.25,
                    created_at=now - timedelta(days=1),
                ),
                CostLedgerModel(
                    chat_id="c1",
                    model="anthropic/claude-sonnet-4-5",
                    role="compaction",
                    input_tokens=20_000,
                    output_tokens=2_000,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    cost_usd=0.09,
                    created_at=ten_days_ago,
                ),
                CostLedgerModel(
                    chat_id="c2",
                    model="openai/gpt-4.1-mini",
                    role="primary",
                    input_tokens=50_000,
                    output_tokens=5_000,
                    cost_usd=0.12,
                    created_at=forty_days_ago,
                ),
            ]
        )
        session.commit()

    tracker = CostTracker()

    # 30-day window includes first two calls; previous 30-day window includes the 40-day-old call
    res_30 = await tracker.get_global_cost(days=30, tz_offset_minutes=0)
    assert res_30["total_calls"] == 2
    assert pytest.approx(res_30["total_cost_usd"], rel=1e-4) == 0.34
    assert res_30["total_input_tokens"] == 120_000
    assert res_30["total_output_tokens"] == 12_000
    assert res_30["total_cache_read_tokens"] == 80_000
    assert res_30["total_cache_write_tokens"] == 5_000
    assert res_30["span_days"] == 30
    assert res_30["previous"] is not None
    assert res_30["previous"]["total_calls"] == 1
    assert pytest.approx(res_30["previous"]["total_cost_usd"], rel=1e-4) == 0.12
    assert res_30["previous"]["total_tokens"] == 55_000

    # All-time window (days=None) includes all 3 calls and computes span from earliest entry (~41 days, not 365)
    res_all = await tracker.get_global_cost(days=None, tz_offset_minutes=0)
    assert res_all["total_calls"] == 3
    assert pytest.approx(res_all["total_cost_usd"], rel=1e-4) == 0.46
    assert 40 <= res_all["span_days"] <= 42
    assert res_all["previous"] is None


@pytest.mark.asyncio
async def test_local_timezone_bucketing_in_daily_breakdown(fake_db):
    # 2026-11-29 20:30 UTC is 2026-11-30 04:30 in UTC+8 (+480 minutes)
    ts_utc = datetime(2026, 11, 29, 20, 30, 0, tzinfo=timezone.utc)
    with Session(fake_db.engine) as session:
        session.add(
            CostLedgerModel(
                chat_id="c1",
                model="local/qwen3",
                role="primary",
                input_tokens=4_000,
                output_tokens=1_000,
                cache_read_tokens=2_500,
                cost_usd=0.0,
                created_at=ts_utc,
            )
        )
        session.commit()

    tracker = CostTracker()
    utc_days = await tracker.get_daily_breakdown(days=None, tz_offset_minutes=0)
    utc8_days = await tracker.get_daily_breakdown(days=None, tz_offset_minutes=480)

    assert len(utc_days) == 1
    assert utc_days[0]["date"] == "2026-11-29"
    assert utc_days[0]["cache_read_tokens"] == 2_500

    assert len(utc8_days) == 1
    assert utc8_days[0]["date"] == "2026-11-30"


@pytest.mark.asyncio
async def test_usage_breakdowns_projects_chats_roles_and_providers(fake_db):
    now = datetime.now(timezone.utc)
    with Session(fake_db.engine) as session:
        proj_suzent = ProjectModel(id="proj-1", name="SUZENT", slug="suzent")
        proj_home = ProjectModel(id="proj-home", name="Home", slug="home")
        session.add_all([proj_suzent, proj_home])

        session.add_all(
            [
                ChatModel(
                    id="chat-main",
                    title="Main Feature Chat",
                    created_at=now,
                    updated_at=now,
                    project_id="proj-1",
                    config={},
                ),
                ChatModel(
                    id="chat-sub",
                    title="Explore Subagent",
                    created_at=now,
                    updated_at=now,
                    project_id="proj-1",
                    config={"platform": "subagent", "parent_chat_id": "chat-main"},
                ),
                ChatModel(
                    id="chat-home",
                    title="Quick Note",
                    created_at=now,
                    updated_at=now,
                    project_id=None,  # unassigned -> merges into Home
                    config={},
                ),
            ]
        )

        session.add_all(
            [
                CostLedgerModel(
                    chat_id="chat-main",
                    model="anthropic/claude-sonnet-4-5",
                    role="primary",
                    input_tokens=50_000,
                    output_tokens=5_000,
                    cache_read_tokens=40_000,
                    cost_usd=0.20,
                    created_at=now,
                ),
                # Legacy primary row on a subagent chat should be classified as "subagent"
                CostLedgerModel(
                    chat_id="chat-sub",
                    model="openai/gpt-4.1-mini",
                    role="primary",
                    input_tokens=30_000,
                    output_tokens=3_000,
                    cost_usd=0.05,
                    created_at=now,
                ),
                # Unpriced local model ($0) with high tokens still ranks cleanly
                CostLedgerModel(
                    chat_id="chat-home",
                    model="vllm/qwen3-coder",
                    role="title",
                    input_tokens=10_000,
                    output_tokens=500,
                    cost_usd=0.0,
                    created_at=now,
                ),
                # Deleted chat entry survives in ledger
                CostLedgerModel(
                    chat_id="chat-deleted",
                    model="openai/gpt-4.1-mini",
                    role="primary",
                    input_tokens=8_000,
                    output_tokens=1_000,
                    cost_usd=0.02,
                    created_at=now,
                ),
                # Background system call without chat_id
                CostLedgerModel(
                    chat_id=None,
                    model="openai/text-embedding-3-small",
                    role="embedding",
                    input_tokens=12_000,
                    output_tokens=0,
                    cost_usd=0.001,
                    created_at=now,
                ),
            ]
        )
        session.commit()

    tracker = CostTracker()
    bd = await tracker.get_usage_breakdowns(days=30)

    # Providers
    provs = {p["provider"]: p for p in bd["providers"]}
    assert set(provs.keys()) == {"anthropic", "openai", "vllm"}
    assert provs["openai"]["model_count"] == 2
    assert provs["openai"]["calls"] == 3

    # Projects: SUZENT, Deleted, System, Home
    projs = {p["project_name"]: p for p in bd["projects"]}
    assert projs["SUZENT"]["chat_count"] == 2
    assert pytest.approx(projs["SUZENT"]["cost_usd"], rel=1e-4) == 0.25
    assert projs["Home"]["chat_count"] == 1
    assert projs["Deleted"]["kind"] == "deleted"
    assert projs["System"]["kind"] == "system"

    # Roles: primary, subagent (retroactively resolved!), embedding, title
    roles = {r["role"]: r for r in bd["roles"]}
    assert roles["primary"]["calls"] == 2  # chat-main + chat-deleted
    assert roles["subagent"]["calls"] == 1  # chat-sub
    assert roles["title"]["calls"] == 1
    assert roles["embedding"]["calls"] == 1

    # Chats: excludes None chat_id, marks deleted chat
    chats_by_id = {c["chat_id"]: c for c in bd["chats"]}
    assert "chat-main" in chats_by_id
    assert chats_by_id["chat-sub"]["kind"] == "subagent"
    assert chats_by_id["chat-deleted"]["deleted"] is True


def test_cache_savings_and_provider_helpers():
    assert extract_provider_id("anthropic/claude-sonnet-4-5") == "anthropic"
    assert extract_provider_id("gpt-4o") == "other"
    assert extract_provider_id("") == "unknown"

    with patch(
        "suzent.core.cost_tracker.estimate_cost_usd", return_value=1.20
    ) as mock_est:
        saved = estimate_cache_savings_usd(
            "anthropic/claude-sonnet-4-5",
            actual_cost_usd=0.45,
            input_tokens=100_000,
            output_tokens=5_000,
            cache_read_tokens=80_000,
        )
        assert pytest.approx(saved, rel=1e-4) == 0.75
        mock_est.assert_called_once()


@pytest.mark.asyncio
async def test_llm_client_logs_auxiliary_usage_and_ignores_mocks(fake_db):
    from suzent.llm import LLMClient

    real_response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Short Title"))],
        usage=SimpleNamespace(
            prompt_tokens=180,
            completion_tokens=12,
            prompt_tokens_details=SimpleNamespace(
                cached_tokens=100, cache_creation_tokens=0
            ),
        ),
    )
    mock_ll = MagicMock()
    mock_ll.acompletion = AsyncMock(return_value=real_response)

    with patch("suzent.llm._litellm", return_value=mock_ll):
        client = LLMClient(
            model="openai/gpt-4.1-mini", role="title", chat_id="chat-title-1"
        )
        out = await client.complete("Hello world")
        assert out == "Short Title"

    tracker = CostTracker()
    chat_cost = await tracker.get_chat_cost("chat-title-1")
    assert chat_cost["total_input_tokens"] == 180
    assert chat_cost["total_output_tokens"] == 12
    assert chat_cost["total_cache_read_tokens"] == 100
    assert chat_cost["total_calls"] == 1

    # Ensure bare MagicMock response (used in unrelated unit tests) does NOT write bogus rows
    bare_mock_response = MagicMock()
    bare_mock_response.choices = [
        SimpleNamespace(message=SimpleNamespace(content="Fallback"))
    ]
    mock_ll.acompletion = AsyncMock(return_value=bare_mock_response)

    with patch("suzent.llm._litellm", return_value=mock_ll):
        await LLMClient(model="openai/gpt-4.1-mini", role="decision").complete("Test")

    global_cost = await tracker.get_global_cost(days=None)
    assert global_cost["total_calls"] == 1


def test_parse_cost_days_handles_malformed_query_params():
    from suzent.routes.config_routes import _parse_cost_days, _parse_tz_offset

    req_bad = SimpleNamespace(query_params={"days": "abc", "tz_offset": "bad"})
    assert _parse_cost_days(req_bad, default=30) == 30
    assert _parse_tz_offset(req_bad) == 0

    req_all = SimpleNamespace(query_params={"days": "all", "tz_offset": "480"})
    assert _parse_cost_days(req_all, default=30) is None
    assert _parse_tz_offset(req_all) == 480

    req_neg = SimpleNamespace(query_params={"days": "-5"})
    assert _parse_cost_days(req_neg, default=30) is None


@pytest.mark.asyncio
async def test_activity_binned_floors_integer_intervals_without_float_cancel(fake_db):
    base = datetime.now(timezone.utc).replace(
        minute=5, second=10, microsecond=0
    ) - timedelta(hours=2)
    with Session(fake_db.engine) as session:
        for idx in range(5):
            session.add(
                CostLedgerModel(
                    chat_id="c-bin",
                    model="openai/gpt-4.1-mini",
                    role="primary",
                    input_tokens=100,
                    output_tokens=20,
                    cost_usd=0.01,
                    created_at=base + timedelta(minutes=idx * 2, seconds=idx),
                )
            )
        session.commit()

    tracker = CostTracker()
    hourly_bins = await tracker.get_activity_binned(days=2, interval_minutes=60)
    assert len(hourly_bins) == 1
    assert hourly_bins[0]["calls"] == 5
    assert hourly_bins[0]["input_tokens"] == 500

    quarter_bins = await tracker.get_activity_binned(days=2, interval_minutes=15)
    assert len(quarter_bins) == 1
    assert quarter_bins[0]["calls"] == 5
