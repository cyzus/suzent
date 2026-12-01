"""
Unified cost tracking for all LLM calls.

Records every model invocation in a global ``cost_ledger`` table (survives
chat deletion) and maintains a denormalized ``chat_cost_summary`` for fast
per-chat queries.

Usage::

    tracker = get_cost_tracker()
    await tracker.log_cost(
        chat_id="abc-123",
        model="openai/gpt-4.1",
        role="primary",
        input_tokens=1500,
        output_tokens=800,
    )
    global_cost = await tracker.get_global_cost(days=30)
    chat_cost = await tracker.get_chat_cost("abc-123")
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from suzent.logger import get_logger

logger = get_logger(__name__)


def estimate_cost_usd(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_write_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> Optional[float]:
    """Price of one call in USD from genai-prices, or None for an unpriced model.

    ``input_tokens`` counts every input token, cache reads and writes included.
    """
    try:
        from genai_prices import calc_price
        from genai_prices.types import Usage as GPUsage

        gp_usage = GPUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_write_tokens=cache_write_tokens or None,
            cache_read_tokens=cache_read_tokens or None,
        )
        # Our model IDs are "provider/model-ref"; genai-prices wants them split
        if "/" in model:
            provider_id, model_ref = model.split("/", 1)
        else:
            provider_id, model_ref = None, model
        return float(
            calc_price(gp_usage, model_ref, provider_id=provider_id).total_price
        )
    except Exception:
        return None


def estimate_cache_savings_usd(
    model: str,
    *,
    actual_cost_usd: float,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int,
) -> float:
    """Estimated USD saved by prompt caching compared with uncached input pricing."""
    if cache_read_tokens <= 0 or input_tokens <= 0:
        return 0.0
    uncached = estimate_cost_usd(
        model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_write_tokens=0,
        cache_read_tokens=0,
    )
    if uncached is None:
        return 0.0
    return max(0.0, float(uncached) - float(actual_cost_usd))


def extract_provider_id(model: str) -> str:
    """Extract the provider prefix from a ``provider/model`` identifier."""
    if not model:
        return "unknown"
    if "/" in model:
        prefix = model.split("/", 1)[0].strip()
        return prefix or "unknown"
    return "other"


def _clamp_tz_offset(tz_offset_minutes: int) -> int:
    return max(-840, min(840, int(tz_offset_minutes or 0)))


def _cutoff_for_days(days: Optional[int]) -> Optional[datetime]:
    if days is None or days <= 0:
        return None
    return datetime.now(timezone.utc) - timedelta(days=days)


def _sqlite_local_day(col: Any, tz_offset_minutes: int):
    from sqlmodel import func

    offset = _clamp_tz_offset(tz_offset_minutes)
    if offset == 0:
        return func.date(col)
    return func.date(col, f"{offset:+d} minutes")


class CostTracker:
    """Unified cost tracker — writes to SQLite via ChatDatabase."""

    async def log_cost(
        self,
        chat_id: Optional[str],
        model: str,
        role: str,
        input_tokens: int,
        output_tokens: int,
        cache_write_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> None:
        """Record a single LLM call's cost, estimated via genai-prices."""
        cost_usd = (
            estimate_cost_usd(
                model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_write_tokens=cache_write_tokens,
                cache_read_tokens=cache_read_tokens,
            )
            or 0.0
        )

        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(
                None,
                self._write_cost,
                chat_id,
                model,
                role,
                input_tokens,
                output_tokens,
                cache_write_tokens,
                cache_read_tokens,
                cost_usd,
            )
        except Exception as e:
            logger.warning("Failed to log cost: {}", e)

    def _write_cost(
        self,
        chat_id: Optional[str],
        model: str,
        role: str,
        input_tokens: int,
        output_tokens: int,
        cache_write_tokens: int,
        cache_read_tokens: int,
        cost_usd: float,
    ) -> None:
        """Synchronous write — runs in executor."""
        from suzent.database import (
            get_database,
            CostLedgerModel,
            ChatCostSummaryModel,
        )
        from sqlmodel import Session

        db = get_database()
        now = datetime.now(timezone.utc)

        with Session(db.engine) as session:
            # 1. Insert ledger entry
            entry = CostLedgerModel(
                chat_id=chat_id,
                model=model,
                role=role,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_write_tokens=cache_write_tokens,
                cache_read_tokens=cache_read_tokens,
                cost_usd=cost_usd,
                created_at=now,
            )
            session.add(entry)

            # 2. Upsert chat cost summary (if chat_id is not None)
            if chat_id:
                summary = session.get(ChatCostSummaryModel, chat_id)
                if summary:
                    summary.total_cost_usd += cost_usd
                    summary.total_input_tokens += input_tokens
                    summary.total_output_tokens += output_tokens
                    summary.total_cache_write_tokens += cache_write_tokens
                    summary.total_cache_read_tokens += cache_read_tokens
                    summary.last_updated_at = now
                else:
                    summary = ChatCostSummaryModel(
                        chat_id=chat_id,
                        total_cost_usd=cost_usd,
                        total_input_tokens=input_tokens,
                        total_output_tokens=output_tokens,
                        total_cache_write_tokens=cache_write_tokens,
                        total_cache_read_tokens=cache_read_tokens,
                        last_updated_at=now,
                    )
                session.add(summary)

            session.commit()

    async def get_global_cost(
        self, days: Optional[int] = 30, tz_offset_minutes: int = 0
    ) -> Dict[str, Any]:
        """Get global cost summary for the last N days (or all-time when days <= 0 / None)."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._read_global_cost, days, tz_offset_minutes
        )

    def _read_global_cost(
        self, days: Optional[int], tz_offset_minutes: int = 0
    ) -> Dict[str, Any]:
        from suzent.database import get_database, CostLedgerModel
        from sqlmodel import Session, select, func

        db = get_database()
        cutoff = _cutoff_for_days(days)
        offset = _clamp_tz_offset(tz_offset_minutes)
        local_day_expr = _sqlite_local_day(CostLedgerModel.created_at, offset)

        with Session(db.engine) as session:
            stmt = select(
                func.sum(CostLedgerModel.cost_usd),
                func.sum(CostLedgerModel.input_tokens),
                func.sum(CostLedgerModel.output_tokens),
                func.sum(CostLedgerModel.cache_read_tokens),
                func.sum(CostLedgerModel.cache_write_tokens),
                func.count(CostLedgerModel.id),
                func.count(func.distinct(local_day_expr)),
                func.min(local_day_expr),
            )
            if cutoff is not None:
                stmt = stmt.where(CostLedgerModel.created_at >= cutoff)

            row = session.exec(stmt).one()
            total_cost = float(row[0] or 0.0)
            total_in = int(row[1] or 0)
            total_out = int(row[2] or 0)
            total_cache_read = int(row[3] or 0)
            total_cache_write = int(row[4] or 0)
            total_calls = int(row[5] or 0)
            active_days = int(row[6] or 0)
            earliest_day_str = str(row[7]) if row[7] else None

            # Estimate cache savings per distinct model in the selected window
            model_stmt = select(
                CostLedgerModel.model,
                func.sum(CostLedgerModel.cost_usd),
                func.sum(CostLedgerModel.input_tokens),
                func.sum(CostLedgerModel.output_tokens),
                func.sum(CostLedgerModel.cache_read_tokens),
            ).group_by(CostLedgerModel.model)
            if cutoff is not None:
                model_stmt = model_stmt.where(CostLedgerModel.created_at >= cutoff)

            estimated_savings = 0.0
            for m_row in session.exec(model_stmt).all():
                estimated_savings += estimate_cache_savings_usd(
                    str(m_row[0] or ""),
                    actual_cost_usd=float(m_row[1] or 0.0),
                    input_tokens=int(m_row[2] or 0),
                    output_tokens=int(m_row[3] or 0),
                    cache_read_tokens=int(m_row[4] or 0),
                )

            # Determine exact span_days for accurate daily averages
            if cutoff is not None and days is not None and days > 0:
                span_days = int(days)
            elif earliest_day_str:
                try:
                    earliest_dt = datetime.strptime(earliest_day_str, "%Y-%m-%d").date()
                    local_now = (
                        datetime.now(timezone.utc) + timedelta(minutes=offset)
                    ).date()
                    span_days = max(1, (local_now - earliest_dt).days + 1)
                except ValueError:
                    span_days = max(1, active_days)
            else:
                span_days = 1

            # Period-over-period comparison for bounded windows
            previous: Optional[Dict[str, Any]] = None
            if cutoff is not None and days is not None and days > 0:
                prev_start = cutoff - timedelta(days=days)
                prev_stmt = select(
                    func.sum(CostLedgerModel.cost_usd),
                    func.sum(CostLedgerModel.input_tokens),
                    func.sum(CostLedgerModel.output_tokens),
                    func.count(CostLedgerModel.id),
                ).where(
                    CostLedgerModel.created_at >= prev_start,
                    CostLedgerModel.created_at < cutoff,
                )
                prev_row = session.exec(prev_stmt).one()
                prev_in = int(prev_row[1] or 0)
                prev_out = int(prev_row[2] or 0)
                previous = {
                    "total_cost_usd": float(prev_row[0] or 0.0),
                    "total_tokens": prev_in + prev_out,
                    "total_calls": int(prev_row[3] or 0),
                }

            return {
                "total_cost_usd": total_cost,
                "total_input_tokens": total_in,
                "total_output_tokens": total_out,
                "total_cache_read_tokens": total_cache_read,
                "total_cache_write_tokens": total_cache_write,
                "estimated_cache_savings_usd": estimated_savings,
                "total_calls": total_calls,
                "active_days": active_days,
                "span_days": span_days,
                "days": days or 0,
                "previous": previous,
            }

    async def get_chat_cost(self, chat_id: str) -> Dict[str, Any]:
        """Get cost summary for a single chat."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._read_chat_cost, chat_id)

    def _read_chat_cost(self, chat_id: str) -> Dict[str, Any]:
        from suzent.database import (
            get_database,
            ChatCostSummaryModel,
            CostLedgerModel,
        )
        from sqlmodel import Session, select, func

        db = get_database()
        with Session(db.engine) as session:
            summary = session.get(ChatCostSummaryModel, chat_id)
            calls_row = session.exec(
                select(func.count(CostLedgerModel.id)).where(
                    CostLedgerModel.chat_id == chat_id
                )
            ).one()
            total_calls = int(calls_row or 0)
            if not summary:
                return {
                    "chat_id": chat_id,
                    "total_cost_usd": 0.0,
                    "total_input_tokens": 0,
                    "total_output_tokens": 0,
                    "total_cache_write_tokens": 0,
                    "total_cache_read_tokens": 0,
                    "total_calls": total_calls,
                }
            return {
                "chat_id": chat_id,
                "total_cost_usd": summary.total_cost_usd,
                "total_input_tokens": summary.total_input_tokens,
                "total_output_tokens": summary.total_output_tokens,
                "total_cache_write_tokens": summary.total_cache_write_tokens,
                "total_cache_read_tokens": summary.total_cache_read_tokens,
                "total_calls": total_calls,
            }

    async def get_daily_breakdown(
        self, days: Optional[int] = 30, tz_offset_minutes: int = 0
    ) -> List[Dict[str, Any]]:
        """Get per-local-day cost and token breakdown."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._read_daily_breakdown, days, tz_offset_minutes
        )

    def _read_daily_breakdown(
        self, days: Optional[int], tz_offset_minutes: int = 0
    ) -> List[Dict[str, Any]]:
        from suzent.database import get_database, CostLedgerModel
        from sqlmodel import Session, select, func

        db = get_database()
        cutoff = _cutoff_for_days(days)
        day_col = _sqlite_local_day(
            CostLedgerModel.created_at, tz_offset_minutes
        ).label("day")

        with Session(db.engine) as session:
            stmt = select(
                day_col,
                func.sum(CostLedgerModel.cost_usd).label("cost"),
                func.sum(CostLedgerModel.input_tokens).label("input_tokens"),
                func.sum(CostLedgerModel.output_tokens).label("output_tokens"),
                func.sum(CostLedgerModel.cache_read_tokens).label("cache_read_tokens"),
                func.sum(CostLedgerModel.cache_write_tokens).label(
                    "cache_write_tokens"
                ),
                func.count(CostLedgerModel.id).label("calls"),
            )
            if cutoff is not None:
                stmt = stmt.where(CostLedgerModel.created_at >= cutoff)
            stmt = stmt.group_by(day_col).order_by(day_col)
            rows = session.exec(stmt).all()
            return [
                {
                    "date": str(row[0]),
                    "cost_usd": float(row[1] or 0.0),
                    "input_tokens": int(row[2] or 0),
                    "output_tokens": int(row[3] or 0),
                    "cache_read_tokens": int(row[4] or 0),
                    "cache_write_tokens": int(row[5] or 0),
                    "calls": int(row[6] or 0),
                }
                for row in rows
                if row[0] is not None
            ]

    async def get_hourly_breakdown(self, days: int = 30) -> List[Dict[str, Any]]:
        """Get per-hour cost breakdown (UTC ISO timestamps)."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._read_hourly_breakdown, days)

    def _read_hourly_breakdown(self, days: int) -> List[Dict[str, Any]]:
        from suzent.database import get_database, CostLedgerModel
        from sqlmodel import Session, select, func

        db = get_database()
        cutoff = _cutoff_for_days(days)

        with Session(db.engine) as session:
            hour_col = func.strftime(
                "%Y-%m-%dT%H:00:00.000Z", CostLedgerModel.created_at
            ).label("hour")
            stmt = select(
                hour_col,
                func.sum(CostLedgerModel.cost_usd).label("cost"),
                func.sum(CostLedgerModel.input_tokens).label("input_tokens"),
                func.sum(CostLedgerModel.output_tokens).label("output_tokens"),
                func.sum(CostLedgerModel.cache_read_tokens).label("cache_read_tokens"),
                func.sum(CostLedgerModel.cache_write_tokens).label(
                    "cache_write_tokens"
                ),
                func.count(CostLedgerModel.id).label("calls"),
            )
            if cutoff is not None:
                stmt = stmt.where(CostLedgerModel.created_at >= cutoff)
            stmt = stmt.group_by(hour_col).order_by(hour_col)
            rows = session.exec(stmt).all()
            return [
                {
                    "date": str(row[0]),
                    "cost_usd": float(row[1] or 0.0),
                    "input_tokens": int(row[2] or 0),
                    "output_tokens": int(row[3] or 0),
                    "cache_read_tokens": int(row[4] or 0),
                    "cache_write_tokens": int(row[5] or 0),
                    "calls": int(row[6] or 0),
                }
                for row in rows
                if row[0] is not None
            ]

    async def get_activity_binned(
        self, days: Optional[int], interval_minutes: int
    ) -> List[Dict[str, Any]]:
        """Get cost breakdown binned by arbitrary minutes interval."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._read_activity_binned, days, interval_minutes
        )

    def _read_activity_binned(
        self, days: Optional[int], interval_minutes: int
    ) -> List[Dict[str, Any]]:
        from suzent.database import get_database, CostLedgerModel
        from sqlmodel import Session, select, func
        from sqlalchemy import cast, Integer

        db = get_database()
        cutoff = _cutoff_for_days(days)
        interval_secs = max(60, interval_minutes * 60)

        with Session(db.engine) as session:
            epoch_col = cast(func.strftime("%s", CostLedgerModel.created_at), Integer)
            # Use integer modulo instead of `/` because SQLAlchemy 2 compiles `/` to
            # floating-point true division (`+ 0.0`) on SQLite, which cancels `* interval_secs`.
            bin_col = (epoch_col - (epoch_col % interval_secs)).label("bin")

            stmt = select(
                bin_col,
                func.sum(CostLedgerModel.cost_usd).label("cost"),
                func.sum(CostLedgerModel.input_tokens).label("input_tokens"),
                func.sum(CostLedgerModel.output_tokens).label("output_tokens"),
                func.sum(CostLedgerModel.cache_read_tokens).label("cache_read_tokens"),
                func.sum(CostLedgerModel.cache_write_tokens).label(
                    "cache_write_tokens"
                ),
                func.count(CostLedgerModel.id).label("calls"),
            )
            if cutoff is not None:
                stmt = stmt.where(CostLedgerModel.created_at >= cutoff)
            stmt = stmt.group_by(bin_col).order_by(bin_col)
            rows = session.exec(stmt).all()

            result = []
            for row in rows:
                if row[0] is None:
                    continue
                dt = datetime.fromtimestamp(int(row[0]), timezone.utc)
                result.append(
                    {
                        "date": dt.strftime("%Y-%m-%dT%H:%M:00.000Z"),
                        "cost_usd": float(row[1] or 0.0),
                        "input_tokens": int(row[2] or 0),
                        "output_tokens": int(row[3] or 0),
                        "cache_read_tokens": int(row[4] or 0),
                        "cache_write_tokens": int(row[5] or 0),
                        "calls": int(row[6] or 0),
                    }
                )
            return result

    async def get_model_breakdown(
        self, days: Optional[int] = 30
    ) -> List[Dict[str, Any]]:
        """Get per-model cost breakdown."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._read_model_breakdown, days)

    def _read_model_breakdown(self, days: Optional[int]) -> List[Dict[str, Any]]:
        from suzent.database import get_database, CostLedgerModel
        from sqlmodel import Session, select, func

        db = get_database()
        cutoff = _cutoff_for_days(days)

        with Session(db.engine) as session:
            total_tok_expr = func.sum(
                CostLedgerModel.input_tokens + CostLedgerModel.output_tokens
            )
            stmt = select(
                CostLedgerModel.model,
                func.sum(CostLedgerModel.cost_usd).label("cost"),
                func.sum(CostLedgerModel.input_tokens).label("input_tokens"),
                func.sum(CostLedgerModel.output_tokens).label("output_tokens"),
                func.sum(CostLedgerModel.cache_read_tokens).label("cache_read_tokens"),
                func.sum(CostLedgerModel.cache_write_tokens).label(
                    "cache_write_tokens"
                ),
                func.count(CostLedgerModel.id).label("calls"),
            )
            if cutoff is not None:
                stmt = stmt.where(CostLedgerModel.created_at >= cutoff)
            stmt = stmt.group_by(CostLedgerModel.model).order_by(
                func.sum(CostLedgerModel.cost_usd).desc(),
                total_tok_expr.desc(),
            )
            rows = session.exec(stmt).all()
            items: List[Dict[str, Any]] = []
            for row in rows:
                model_name = str(row[0] or "unknown")
                cost_val = float(row[1] or 0.0)
                in_tok = int(row[2] or 0)
                out_tok = int(row[3] or 0)
                c_read = int(row[4] or 0)
                c_write = int(row[5] or 0)
                savings = estimate_cache_savings_usd(
                    model_name,
                    actual_cost_usd=cost_val,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    cache_read_tokens=c_read,
                )
                items.append(
                    {
                        "model": model_name,
                        "provider": extract_provider_id(model_name),
                        "cost_usd": cost_val,
                        "input_tokens": in_tok,
                        "output_tokens": out_tok,
                        "cache_read_tokens": c_read,
                        "cache_write_tokens": c_write,
                        "estimated_savings_usd": savings,
                        "calls": int(row[6] or 0),
                    }
                )
            return items

    async def get_usage_breakdowns(
        self, days: Optional[int] = 30, top_chats_limit: int = 15
    ) -> Dict[str, Any]:
        """Get multi-dimensional breakdowns: models, providers, projects, top chats, roles."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._read_usage_breakdowns, days, top_chats_limit
        )

    def _read_usage_breakdowns(
        self, days: Optional[int], top_chats_limit: int = 15
    ) -> Dict[str, Any]:
        from suzent.database import (
            get_database,
            CostLedgerModel,
            ChatModel,
            ProjectModel,
        )
        from sqlmodel import Session, select, func

        models = self._read_model_breakdown(days)

        # 1. Aggregate providers from models
        provider_map: Dict[str, Dict[str, Any]] = {}
        for m in models:
            prov = m["provider"]
            agg = provider_map.get(prov)
            if agg is None:
                agg = {
                    "provider": prov,
                    "model_count": 0,
                    "cost_usd": 0.0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cache_read_tokens": 0,
                    "cache_write_tokens": 0,
                    "estimated_savings_usd": 0.0,
                    "calls": 0,
                }
                provider_map[prov] = agg
            agg["model_count"] += 1
            agg["cost_usd"] += m["cost_usd"]
            agg["input_tokens"] += m["input_tokens"]
            agg["output_tokens"] += m["output_tokens"]
            agg["cache_read_tokens"] += m["cache_read_tokens"]
            agg["cache_write_tokens"] += m["cache_write_tokens"]
            agg["estimated_savings_usd"] += m["estimated_savings_usd"]
            agg["calls"] += m["calls"]

        providers = sorted(
            provider_map.values(),
            key=lambda x: (x["cost_usd"], x["input_tokens"] + x["output_tokens"]),
            reverse=True,
        )

        db = get_database()
        cutoff = _cutoff_for_days(days)

        with Session(db.engine) as session:
            # Map projects by ID and locate any default Home project
            proj_rows = session.exec(
                select(ProjectModel.id, ProjectModel.name, ProjectModel.slug)
            ).all()
            proj_by_id: Dict[str, tuple[str, str]] = {}
            home_proj_key: Optional[str] = None
            home_proj_name = "Home"
            for pid, pname, pslug in proj_rows:
                proj_by_id[str(pid)] = (str(pname), str(pslug or ""))
                if str(pslug or "").lower() == "home" or str(pname).lower() == "home":
                    home_proj_key = str(pid)
                    home_proj_name = str(pname)

            # Group ledger entries by (chat_id, role) so we only touch each chat's metadata once
            grp_stmt = select(
                CostLedgerModel.chat_id,
                CostLedgerModel.role,
                func.sum(CostLedgerModel.cost_usd),
                func.sum(CostLedgerModel.input_tokens),
                func.sum(CostLedgerModel.output_tokens),
                func.sum(CostLedgerModel.cache_read_tokens),
                func.count(CostLedgerModel.id),
            )
            if cutoff is not None:
                grp_stmt = grp_stmt.where(CostLedgerModel.created_at >= cutoff)
            grp_stmt = grp_stmt.group_by(CostLedgerModel.chat_id, CostLedgerModel.role)
            grp_rows = session.exec(grp_stmt).all()

            chat_ids = {
                str(r[0])
                for r in grp_rows
                if r[0] is not None and str(r[0]) != "system-dream-lint"
            }
            chat_meta: Dict[str, tuple[str, Optional[str], Dict[str, Any]]] = {}
            if chat_ids:
                # Fetch lightweight columns only (never load messages or agent_state)
                c_rows = session.exec(
                    select(
                        ChatModel.id,
                        ChatModel.title,
                        ChatModel.project_id,
                        ChatModel.config,
                    ).where(ChatModel.id.in_(chat_ids))
                ).all()
                for cid, ctitle, cproj_id, ccfg in c_rows:
                    chat_meta[str(cid)] = (
                        str(ctitle or "Untitled"),
                        str(cproj_id) if cproj_id else None,
                        ccfg if isinstance(ccfg, dict) else {},
                    )

            project_agg: Dict[str, Dict[str, Any]] = {}
            chat_agg: Dict[str, Dict[str, Any]] = {}
            role_agg: Dict[str, Dict[str, Any]] = {}

            for r_chat_id, r_role, r_cost, r_in, r_out, r_cread, r_calls in grp_rows:
                cid = str(r_chat_id) if r_chat_id is not None else None
                raw_role = str(r_role or "primary")
                cost_v = float(r_cost or 0.0)
                in_v = int(r_in or 0)
                out_v = int(r_out or 0)
                cread_v = int(r_cread or 0)
                calls_v = int(r_calls or 0)

                meta = chat_meta.get(cid) if cid else None
                platform = meta[2].get("platform") if meta else None
                is_focal = bool(meta[2].get("is_focal_agent")) if meta else False

                # Resolve effective role (retroactively enriches primary rows from subagents/cron/dream)
                eff_role = raw_role
                if cid == "system-dream-lint":
                    eff_role = "dream"
                elif eff_role == "primary" and platform in (
                    "subagent",
                    "dream",
                    "cron",
                ):
                    eff_role = str(platform)

                r_bucket = role_agg.get(eff_role)
                if r_bucket is None:
                    r_bucket = {
                        "role": eff_role,
                        "cost_usd": 0.0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cache_read_tokens": 0,
                        "calls": 0,
                    }
                    role_agg[eff_role] = r_bucket
                r_bucket["cost_usd"] += cost_v
                r_bucket["input_tokens"] += in_v
                r_bucket["output_tokens"] += out_v
                r_bucket["cache_read_tokens"] += cread_v
                r_bucket["calls"] += calls_v

                # Project resolution
                if cid is None or cid == "system-dream-lint":
                    proj_key = "__system__"
                    proj_name = "System"
                    proj_kind = "system"
                elif meta is None:
                    proj_key = "__deleted__"
                    proj_name = "Deleted"
                    proj_kind = "deleted"
                else:
                    cproj_id = meta[1]
                    if cproj_id and cproj_id in proj_by_id:
                        proj_key = cproj_id
                        proj_name = proj_by_id[cproj_id][0]
                        proj_kind = "project"
                    else:
                        proj_key = home_proj_key or "__home__"
                        proj_name = home_proj_name
                        proj_kind = "project"

                p_bucket = project_agg.get(proj_key)
                if p_bucket is None:
                    p_bucket = {
                        "project_id": proj_key,
                        "project_name": proj_name,
                        "kind": proj_kind,
                        "_chat_ids": set(),
                        "cost_usd": 0.0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cache_read_tokens": 0,
                        "calls": 0,
                    }
                    project_agg[proj_key] = p_bucket
                if cid and cid != "system-dream-lint":
                    p_bucket["_chat_ids"].add(cid)
                p_bucket["cost_usd"] += cost_v
                p_bucket["input_tokens"] += in_v
                p_bucket["output_tokens"] += out_v
                p_bucket["cache_read_tokens"] += cread_v
                p_bucket["calls"] += calls_v

                # Per-chat aggregation (excluding background system-only rows)
                if cid and cid != "system-dream-lint":
                    c_bucket = chat_agg.get(cid)
                    if c_bucket is None:
                        if is_focal:
                            chat_kind = "focal"
                        elif platform in ("subagent", "cron", "dream"):
                            chat_kind = str(platform)
                        else:
                            chat_kind = "chat"
                        c_bucket = {
                            "chat_id": cid,
                            "title": meta[0] if meta else cid[:8],
                            "deleted": meta is None,
                            "project_name": proj_name if meta else None,
                            "kind": chat_kind,
                            "cost_usd": 0.0,
                            "input_tokens": 0,
                            "output_tokens": 0,
                            "cache_read_tokens": 0,
                            "calls": 0,
                        }
                        chat_agg[cid] = c_bucket
                    c_bucket["cost_usd"] += cost_v
                    c_bucket["input_tokens"] += in_v
                    c_bucket["output_tokens"] += out_v
                    c_bucket["cache_read_tokens"] += cread_v
                    c_bucket["calls"] += calls_v

            projects: List[Dict[str, Any]] = []
            for pb in project_agg.values():
                chat_ids_set = pb.pop("_chat_ids")
                pb["chat_count"] = len(chat_ids_set)
                projects.append(pb)
            projects.sort(
                key=lambda x: (x["cost_usd"], x["input_tokens"] + x["output_tokens"]),
                reverse=True,
            )

            chats = sorted(
                chat_agg.values(),
                key=lambda x: (x["cost_usd"], x["input_tokens"] + x["output_tokens"]),
                reverse=True,
            )[: max(1, top_chats_limit)]

            roles = sorted(
                role_agg.values(),
                key=lambda x: (x["cost_usd"], x["input_tokens"] + x["output_tokens"]),
                reverse=True,
            )

            return {
                "models": models,
                "providers": providers,
                "projects": projects,
                "chats": chats,
                "roles": roles,
            }

    async def get_activity_stats(self, tz_offset_minutes: int = 0) -> Dict[str, Any]:
        """Get lifetime activity stats (streaks, peak, cumulative) in local timezone."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self._read_activity_stats, tz_offset_minutes
        )

    def _read_activity_stats(self, tz_offset_minutes: int = 0) -> Dict[str, Any]:
        from suzent.database import get_database, CostLedgerModel
        from sqlmodel import Session, select, func

        offset = _clamp_tz_offset(tz_offset_minutes)
        db = get_database()
        with Session(db.engine) as session:
            stmt_cum = select(
                func.sum(CostLedgerModel.input_tokens),
                func.sum(CostLedgerModel.output_tokens),
                func.sum(CostLedgerModel.cost_usd),
                func.count(CostLedgerModel.id),
            )
            cum_row = session.exec(stmt_cum).one()
            cum_input = int(cum_row[0] or 0)
            cum_output = int(cum_row[1] or 0)
            cumulative_tokens = cum_input + cum_output
            cumulative_cost_usd = float(cum_row[2] or 0.0)
            cumulative_calls = int(cum_row[3] or 0)

            day_col = _sqlite_local_day(CostLedgerModel.created_at, offset).label("day")
            stmt_daily = (
                select(
                    day_col,
                    func.sum(
                        CostLedgerModel.input_tokens + CostLedgerModel.output_tokens
                    ).label("total_tokens"),
                )
                .group_by(day_col)
                .order_by(day_col)
            )
            daily_rows = [r for r in session.exec(stmt_daily).all() if r[0] is not None]

            peak_tokens = 0
            current_streak = 0
            longest_streak = 0

            if daily_rows:
                peak_tokens = max((int(row[1] or 0) for row in daily_rows), default=0)

                streaks = []
                current = 0
                last_date = None
                today = (datetime.now(timezone.utc) + timedelta(minutes=offset)).date()

                for row in daily_rows:
                    dt = datetime.strptime(str(row[0]), "%Y-%m-%d").date()
                    if last_date is None:
                        current = 1
                    else:
                        if (dt - last_date).days == 1:
                            current += 1
                        elif (dt - last_date).days > 1:
                            streaks.append(current)
                            current = 1
                    last_date = dt
                if current > 0:
                    streaks.append(current)

                longest_streak = max(streaks, default=0)

                if last_date is not None:
                    if (today - last_date).days <= 1:
                        current_streak = current
                    else:
                        current_streak = 0

            return {
                "cumulative_tokens": cumulative_tokens,
                "cumulative_cost_usd": cumulative_cost_usd,
                "cumulative_calls": cumulative_calls,
                "active_days": len(daily_rows),
                "peak_tokens": peak_tokens,
                "current_streak": current_streak,
                "longest_streak": longest_streak,
            }


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_instance: Optional[CostTracker] = None


def get_cost_tracker() -> CostTracker:
    """Get the global CostTracker singleton."""
    global _instance
    if _instance is None:
        _instance = CostTracker()
    return _instance
