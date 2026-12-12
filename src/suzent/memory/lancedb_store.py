"""
LanceDB memory store implementation.

This module provides a LanceDB-based backend for Suzent's memory system,
offering both semantic (vector) and full-text search capabilities for
memory blocks and archival memories.

Features:
- Core memory blocks (key-value storage with user/chat scoping)
- Archival memories with vector embeddings for semantic search
- Hybrid search combining semantic similarity, FTS, recency, and importance
- Full SQL injection protection via escaping
- Timezone-aware datetime handling
"""

import asyncio
import json
import os
import statistics
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import lancedb
from lancedb.index import FTS
from lancedb.pydantic import LanceModel, Vector

from suzent.config import CONFIG
from suzent.logger import get_logger
from suzent.memory.topics import describe

logger = get_logger(__name__)


# --- Constants ---

CHAT_MATCH_BONUS = 10
USER_MATCH_BONUS = 5


# --- Helper Functions ---


def _escape_sql(value: Optional[str]) -> str:
    """Escape SQL string literals to prevent injection."""
    if value is None:
        return "NULL"
    return value.replace("'", "''")


def _metadata_kv_contains_clause(key: str, value: str) -> str:
    """Build a DataFusion SQL predicate matching a JSON string key/value pair.

    Uses `contains()` instead of `LIKE` so backslashes (`\\uXXXX` escapes from
    `json.dumps(..., ensure_ascii=True)`), underscores (`2_Wiki`), and `%` are
    matched literally, and covers both ASCII-escaped and raw UTF-8 JSON forms.
    """
    candidates = list(
        dict.fromkeys(
            (
                json.dumps(value, ensure_ascii=True),
                json.dumps(value, ensure_ascii=False),
            )
        )
    )
    parts = [
        f"contains(metadata, '\"{_escape_sql(key)}\": {_escape_sql(lit)}')"
        for lit in candidates
    ]
    return parts[0] if len(parts) == 1 else f"({' OR '.join(parts)})"


def deduplicate_memory_results(
    results: List[Dict[str, Any]], limit: Optional[int] = None
) -> List[Dict[str, Any]]:
    """Keep the highest-ranked entry per normalized content string up to *limit*."""
    if not results or (limit is not None and limit <= 0):
        return []
    seen: set[str] = set()
    deduped: List[Dict[str, Any]] = []
    for item in results:
        key = " ".join(str(item.get("content") or "").split())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if limit is not None and len(deduped) >= limit:
            break
    return deduped


def matches_metadata(
    meta: Dict[str, Any],
    source_types: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    tags: Optional[List[str]] = None,
    kinds: Optional[List[str]] = None,
    topics: Optional[List[str]] = None,
) -> bool:
    """Whether a memory's metadata passes the source/category/tag/kind/topic filters.

    Each list is an OR within itself and an AND across the lists; kinds and topics
    are read off the metadata by `describe`. `metadata` is a JSON *string* column,
    so none of this can be pushed into a SQL clause — it has to happen in Python,
    after the rows are read. The list path already materialises
    and sorts the full set there, so this costs one more pass over the same list;
    the search path reuses it so both routes filter identically.
    """
    # A row written before `source_type` existed reports as "unknown" here and in
    # the facet counts, so the two agree on what the filter bar is offering.
    if source_types and (meta.get("source_type") or "unknown") not in source_types:
        return False
    if categories and meta.get("category") not in categories:
        return False
    if tags:
        row_tags = meta.get("tags") or []
        if not isinstance(row_tags, list):
            return False
        if not set(tags) & {str(t) for t in row_tags}:
            return False
    if kinds or topics:
        derived = describe(meta)
        if kinds and derived["kind"] not in kinds:
            return False
        if topics and not set(topics) & set(derived["topics"]):
            return False
    return True


def _utc_now() -> datetime:
    """Get current UTC datetime."""
    return datetime.now(timezone.utc)


# --- Data Classes ---


@dataclass
class ScoredResult:
    """Helper for hybrid search scoring."""

    doc: Dict[str, Any]
    sem_score: float = 0.0
    fts_score: float = 0.0

    def calculate_final_score(
        self, sem_weight: float, fts_weight: float, imp_boost: float, rec_boost: float
    ) -> float:
        """Calculate weighted final score."""
        imp = self.doc["importance"]

        # Handle both timezone-aware and timezone-naive datetimes
        created_at = self.doc["created_at"]
        if created_at.tzinfo is None:
            # Make naive datetime UTC-aware
            created_at = created_at.replace(tzinfo=timezone.utc)

        age_days = (datetime.now(timezone.utc) - created_at).days
        recency = 1.0 / (1.0 + age_days)

        return (
            self.sem_score * sem_weight
            + self.fts_score * fts_weight
            + imp * imp_boost
            + recency * rec_boost
        )


@dataclass
class HybridSearchParams:
    """Parameters for hybrid search configuration."""

    semantic_weight: float = 0.7
    fts_weight: float = 0.3
    recency_boost: float = 0.1
    importance_boost: float = 0.2


# --- LanceDB Models ---


class MemoryBlockModel(LanceModel):
    """Schema for core memory blocks (key-value)."""

    label: str
    content: str
    chat_id: Optional[str] = None
    user_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ArchivalMemoryModel(LanceModel):
    """Schema for archival memories with embeddings."""

    id: str
    content: str
    vector: Vector(CONFIG.embedding_dimension)
    user_id: str
    chat_id: Optional[str] = None
    metadata: str  # JSON string
    importance: float
    created_at: datetime
    updated_at: datetime
    accessed_at: Optional[datetime] = None
    access_count: int = 0


# --- Main Store Class ---


class LanceDBMemoryStore:
    """
    LanceDB-based memory store with vector and full-text search.

    This store manages two types of memory:
    1. Memory Blocks: Key-value pairs scoped by user/chat (e.g., persona, system prompts)
    2. Archival Memories: Vector-embedded content with hybrid search capabilities

    The store supports:
    - Semantic search using cosine similarity on embeddings
    - Full-text search using LanceDB's native FTS index
    - Hybrid search combining multiple ranking signals
    - User/chat scoping with priority matching
    - SQL injection protection
    """

    def __init__(
        self,
        uri: str = ".suzent/data/memory",
        embedding_dim: int = CONFIG.embedding_dimension,
    ):
        self.uri: str = uri
        self.embedding_dim: int = embedding_dim
        self.db: Optional[lancedb.AsyncDatabase] = None
        self.archival_table = None
        self.blocks_table = None
        # Detached access-recording tasks (best-effort; kept referenced so the
        # event loop doesn't GC them mid-flight, and drainable in tests).
        self._access_tasks: set = set()

    async def connect(self) -> None:
        """Initialize connection to LanceDB."""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.uri)), exist_ok=True)
            self.db = await lancedb.connect_async(self.uri)
            await self._init_tables()
            logger.info(f"LanceDB connection established at {self.uri}")
        except Exception as e:
            logger.error(f"Failed to connect to LanceDB: {e}")
            raise

    async def _init_tables(self) -> None:
        """Initialize tables if they don't exist."""
        # list_tables() returns a paginated result object, not a list — `"x" not in
        # <that object>` is always True, so both branches below took the create path on
        # every startup and were saved only by exist_ok. Harmless today, but it means
        # "the table did not exist" was never actually known.
        listing = await self.db.list_tables()
        table_names = list(getattr(listing, "tables", listing) or [])

        # Memory Blocks
        if "memory_blocks" not in table_names:
            self.blocks_table = await self.db.create_table(
                "memory_blocks", schema=MemoryBlockModel, exist_ok=True
            )
            logger.info("Created memory_blocks table")
        else:
            self.blocks_table = await self.db.open_table("memory_blocks")

        # Archival Memories
        if "archival_memories" not in table_names:
            self.archival_table = await self.db.create_table(
                "archival_memories", schema=ArchivalMemoryModel, exist_ok=True
            )
            logger.info("Created archival_memories table")

            try:
                await self.archival_table.create_index(
                    "content",
                    config=FTS(language="English", stem=True, remove_stop_words=True),
                )
                logger.info("Created FTS index on archival_memories.content")
            except Exception as e:
                logger.warning(f"Could not create FTS index: {e}")
        else:
            self.archival_table = await self.db.open_table("archival_memories")

        # Validate embedding dimension
        if self.archival_table:
            try:
                schema = await self.archival_table.schema()
                vector_field = schema.field("vector")
                actual_dim = vector_field.type.list_size

                if actual_dim != self.embedding_dim:
                    raise ValueError(
                        f"Embedding dimension mismatch!\n"
                        f"  Existing table: {actual_dim} dimensions\n"
                        f"  Current config: {self.embedding_dim} dimensions\n"
                        f"Solution: Delete '{self.uri}' or update CONFIG.embedding_dimension"
                    )
                logger.info(f"Validated embedding dimension: {actual_dim}D")
            except Exception as e:
                logger.warning(f"Could not validate embedding dimension: {e}")

    async def close(self) -> None:
        """Close connection (no-op for LanceDB async client)."""
        # LanceDB async client doesn't require explicit cleanup
        pass

    # --- Filter Building Helpers ---

    @staticmethod
    def _build_user_chat_filter(user_id: str, chat_id: Optional[str] = None) -> str:
        """Build common user/chat filter with SQL escaping."""
        filters = [f"user_id = '{_escape_sql(user_id)}'"]
        if chat_id:
            filters.append(f"(chat_id = '{_escape_sql(chat_id)}' OR chat_id IS NULL)")
        return " AND ".join(filters)

    # --- Scoring Helpers ---

    @staticmethod
    def _calculate_block_priority(
        row: Dict[str, Any], chat_id: Optional[str], user_id: Optional[str]
    ) -> int:
        """Calculate priority score for a memory block."""
        score = 0
        if chat_id and row.get("chat_id") == chat_id:
            score += CHAT_MATCH_BONUS
        if user_id and row.get("user_id") == user_id:
            score += USER_MATCH_BONUS
        return score

    def _score_memory_block(
        self, row: Dict[str, Any], chat_id: Optional[str], user_id: Optional[str]
    ) -> Tuple[int, datetime]:
        """Score a memory block for priority sorting (higher is better)."""
        score = self._calculate_block_priority(row, chat_id, user_id)
        return (score, row["created_at"])

    # --- Result Formatting Helpers ---

    @staticmethod
    def _format_memory_result(row: Dict[str, Any], **extra_fields) -> Dict[str, Any]:
        """Format a memory row into a standard result dict."""
        result = {
            "id": row["id"],
            "content": row["content"],
            "metadata": (meta := json.loads(row["metadata"])) | describe(meta),
            "importance": row["importance"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "access_count": row["access_count"],
        }
        result.update(extra_fields)
        return result

    # --- Core Memory Block Operations ---

    async def get_memory_block(
        self, label: str, chat_id: Optional[str] = None, user_id: Optional[str] = None
    ) -> Optional[str]:
        """Get a core memory block with prioritized matching."""
        try:
            # Build filter conditions
            conditions = [f"label = '{_escape_sql(label)}'"]

            if user_id is not None:
                conditions.append(f"user_id = '{_escape_sql(user_id)}'")
            else:
                conditions.append("user_id IS NULL")

            if chat_id is not None:
                conditions.append(
                    f"(chat_id = '{_escape_sql(chat_id)}' OR chat_id IS NULL)"
                )
            else:
                conditions.append("chat_id IS NULL")

            clause = " AND ".join(conditions)
            query = self.blocks_table.query()
            results = await query.where(clause).to_arrow()

            if len(results) == 0:
                return None

            # Sort by priority: chat match > user match > recency
            rows = results.to_pylist()
            rows.sort(
                key=lambda r: self._score_memory_block(r, chat_id, user_id),
                reverse=True,
            )
            return rows[0]["content"]

        except Exception as e:
            logger.error(f"Error getting memory block: {e}")
            return None

    async def get_all_memory_blocks(
        self, chat_id: Optional[str] = None, user_id: Optional[str] = None
    ) -> Dict[str, str]:
        """Get all core memory blocks as a dictionary, with priority matching."""
        try:
            conditions = []

            if chat_id:
                conditions.append(
                    f"(chat_id = '{_escape_sql(chat_id)}' OR chat_id IS NULL)"
                )
            else:
                conditions.append("chat_id IS NULL")

            if user_id:
                conditions.append(
                    f"(user_id = '{_escape_sql(user_id)}' OR user_id IS NULL)"
                )
            else:
                conditions.append("user_id IS NULL")

            clause = " AND ".join(conditions)
            query = self.blocks_table.query()
            results = await query.where(clause).to_arrow()
            rows = results.to_pylist()

            # Group by label and pick the best match for each
            best_blocks = {}
            for row in rows:
                label = row["label"]
                score = self._calculate_block_priority(row, chat_id, user_id)

                if label not in best_blocks:
                    best_blocks[label] = (score, row)
                else:
                    cur_score, cur_row = best_blocks[label]
                    # Replace if higher score, or same score but newer
                    if score > cur_score or (
                        score == cur_score and row["created_at"] > cur_row["created_at"]
                    ):
                        best_blocks[label] = (score, row)

            return {label: row["content"] for label, (_, row) in best_blocks.items()}

        except Exception as e:
            logger.error(f"Error fetching memory blocks: {e}")
            return {}

    async def set_memory_block(
        self,
        label: str,
        content: str,
        chat_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> bool:
        """Set or update a core memory block (replaces existing)."""
        try:
            # Build delete clause to remove existing block with same label/user/chat
            conditions = [f"label = '{_escape_sql(label)}'"]

            if chat_id is not None:
                conditions.append(f"chat_id = '{_escape_sql(chat_id)}'")
            else:
                conditions.append("chat_id IS NULL")

            if user_id is not None:
                conditions.append(f"user_id = '{_escape_sql(user_id)}'")
            else:
                conditions.append("user_id IS NULL")

            clause = " AND ".join(conditions)
            await self.blocks_table.delete(clause)

            # Add new block
            new_block = MemoryBlockModel(
                label=label,
                content=content,
                chat_id=chat_id,
                user_id=user_id,
                created_at=_utc_now(),
                updated_at=_utc_now(),
            )

            await self.blocks_table.add([new_block])
            return True

        except Exception as e:
            logger.error(f"Error setting memory block: {e}")
            return False

    # --- Archival Memory Operations ---

    async def add_memory(
        self,
        content: str,
        embedding: List[float],
        user_id: str,
        chat_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        importance: float = 0.5,
        created_at: Optional[datetime] = None,
    ) -> str:
        """Add a memory with vector embedding.

        `created_at` is when the *content* dates from, not when this row was written.
        Indexed rows must pass it: a vault page re-embedded today is not a memory
        from today, and leaving it at the write time makes every reindex look like a
        burst of new memories — to the date headers, to the "new" badge, and to the
        recency term in `calculate_final_score`, which would hand a whole reindexed
        corpus the maximum freshness boost. `updated_at` stays at write time, which
        is what it actually means.
        """
        try:
            mem_id = str(uuid.uuid4())
            new_mem = ArchivalMemoryModel(
                id=mem_id,
                content=content,
                vector=embedding,
                user_id=user_id,
                chat_id=chat_id,
                metadata=json.dumps(metadata or {}),
                importance=importance,
                created_at=created_at or _utc_now(),
                updated_at=_utc_now(),
                accessed_at=None,
                access_count=0,
            )

            await self.archival_table.add([new_mem])
            return mem_id

        except Exception as e:
            logger.error(f"Error adding memory: {e}")
            raise

    async def semantic_search(
        self,
        query_embedding: List[float],
        user_id: str,
        limit: int = 10,
        chat_id: Optional[str] = None,
        min_importance: float = 0.0,
        record_access: bool = True,
        deduplicate: bool = True,
    ) -> List[Dict[str, Any]]:
        """Pure semantic search using vector similarity."""
        try:
            where = self._build_user_chat_filter(user_id, chat_id)
            if min_importance > 0:
                where += f" AND importance >= {min_importance}"

            qb = await self.archival_table.search(
                query_embedding, vector_column_name="vector"
            )
            candidate_limit = max(limit * 3, limit + 10) if deduplicate else limit
            results = await (
                qb.distance_type("cosine").where(where).limit(candidate_limit).to_list()
            )

            formatted = [
                self._format_memory_result(r, similarity=1.0 - r["_distance"])
                for r in results
            ]
            formatted_results = (
                deduplicate_memory_results(formatted, limit)
                if deduplicate
                else formatted[:limit]
            )

            if record_access:
                self._schedule_access_recording(formatted_results)

            return formatted_results

        except Exception as e:
            logger.error(f"Semantic search failed: {e}")
            return []

    # --- Hybrid Search Helpers ---

    async def _perform_semantic_search_internal(
        self, query_embedding: List[float], where: str, limit: int
    ) -> List[Dict[str, Any]]:
        """Execute semantic search query."""
        qb = await self.archival_table.search(
            query_embedding, vector_column_name="vector"
        )
        return await qb.distance_type("cosine").where(where).limit(limit).to_list()

    async def _perform_fts_search(
        self, query_text: str, where: str, limit: int
    ) -> List[Dict[str, Any]]:
        """Execute full-text search query."""
        try:
            qb = await self.archival_table.search(query_text, query_type="fts")
            results = await qb.where(where).limit(limit).to_list()
            logger.debug(
                f"FTS search for '{query_text}' returned {len(results)} results"
            )
            return results
        except Exception as e:
            logger.warning(f"FTS failed (index might be missing): {e}")
            return []

    async def fts_search(
        self,
        query_text: str,
        user_id: str,
        chat_id: Optional[str] = None,
        limit: int = 10,
        record_access: bool = True,
        deduplicate: bool = True,
    ) -> List[Dict[str, Any]]:
        """Public FTS-only search (no embedding API call, purely local)."""
        where = self._build_user_chat_filter(user_id, chat_id)
        candidate_limit = max(limit * 3, limit + 10) if deduplicate else limit
        results = await self._perform_fts_search(query_text, where, candidate_limit)
        formatted = [
            self._format_memory_result(r, score=r.get("_score", 0.0)) for r in results
        ]
        formatted_results = (
            deduplicate_memory_results(formatted, limit)
            if deduplicate
            else formatted[:limit]
        )
        if record_access:
            self._schedule_access_recording(formatted_results)
        return formatted_results

    @staticmethod
    def _normalize_fts_scores(fts_results: List[Dict[str, Any]]) -> float:
        """Get max FTS score for normalization."""
        if not fts_results:
            return 1.0
        return max(r.get("_score", 1.0) for r in fts_results)

    @staticmethod
    def _merge_search_results(
        sem_results: List[Dict[str, Any]],
        fts_results: List[Dict[str, Any]],
        max_fts_score: float,
    ) -> Dict[str, ScoredResult]:
        """Merge semantic and FTS results into combined scored results."""
        combined = {}

        for r in sem_results:
            combined[r["id"]] = ScoredResult(
                doc=r, sem_score=1.0 - r["_distance"], fts_score=0.0
            )

        for r in fts_results:
            fts_score_normalized = (
                r.get("_score", 0.0) / max_fts_score if max_fts_score > 0 else 0.0
            )

            if r["id"] not in combined:
                combined[r["id"]] = ScoredResult(
                    doc=r, sem_score=0.0, fts_score=fts_score_normalized
                )
            else:
                combined[r["id"]].fts_score = fts_score_normalized

        return combined

    def _calculate_final_scores(
        self, combined: Dict[str, ScoredResult], params: HybridSearchParams
    ) -> List[Dict[str, Any]]:
        """Calculate final scores and format results."""
        scored_results = []

        for mid, scored in combined.items():
            final_score = scored.calculate_final_score(
                params.semantic_weight,
                params.fts_weight,
                params.importance_boost,
                params.recency_boost,
            )

            result = self._format_memory_result(scored.doc, score=final_score)
            scored_results.append(result)

        return scored_results

    def record_accesses(self, results: List[Dict[str, Any]]) -> None:
        """Count *results* as accessed, for a caller that searched with ``record_access=False``."""
        self._schedule_access_recording(results)

    def _schedule_access_recording(self, results: List[Dict[str, Any]]) -> None:
        """Fire-and-forget access-counter bookkeeping.

        Each update is a predicate write that, on a large table, costs hundreds of
        ms — done sequentially per result it added seconds to every search and could
        block indefinitely under commit-lock contention with the background indexer.
        Access counts are best-effort telemetry, so we detach them from the search
        hot path: search returns immediately and the writes happen in the background.
        """
        if not results:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(self._record_memory_accesses(results))
        self._access_tasks.add(task)
        task.add_done_callback(self._access_tasks.discard)

    async def flush_access_recording(self) -> None:
        """Wait for any pending detached access-counter writes to complete.

        Used by tests (and shutdown) that need access counts to be visible. Not
        called on the search hot path — that's the whole point of detaching them.
        """
        if self._access_tasks:
            await asyncio.gather(*list(self._access_tasks), return_exceptions=True)

    async def _record_memory_accesses(self, results: List[Dict[str, Any]]) -> None:
        """Increment access counters for retrieved memories (background task)."""
        if not results:
            return

        now = _utc_now()
        for result in results:
            memory_id = result.get("id")
            if not memory_id:
                continue

            current_access_count = int(result.get("access_count", 0))
            try:
                await self.archival_table.update(
                    where=f"id = '{_escape_sql(str(memory_id))}'",
                    updates={
                        "access_count": current_access_count + 1,
                        "accessed_at": now,
                    },
                )
            except Exception as e:
                logger.debug(f"Access-count update skipped for {memory_id}: {e}")

    async def hybrid_search(
        self,
        query_embedding: List[float],
        query_text: str,
        user_id: str,
        limit: int = 10,
        chat_id: Optional[str] = None,
        semantic_weight: float = 0.7,
        fts_weight: float = 0.3,
        recency_boost: float = 0.1,
        importance_boost: float = 0.2,
        record_access: bool = True,
        deduplicate: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid search combining semantic similarity, full-text search,
        recency, and importance scoring.
        """
        try:
            params = HybridSearchParams(
                semantic_weight, fts_weight, recency_boost, importance_boost
            )

            where = self._build_user_chat_filter(user_id, chat_id)

            # Execute searches in parallel with headroom so duplicate rows in
            # legacy tables cannot crowd out distinct top-K memories.
            candidate_limit = max(limit * 4, limit + 10) if deduplicate else limit * 2
            sem_results, fts_results = await asyncio.gather(
                self._perform_semantic_search_internal(
                    query_embedding, where, candidate_limit
                ),
                self._perform_fts_search(query_text, where, candidate_limit),
            )

            # Merge and score
            max_fts_score = self._normalize_fts_scores(fts_results)
            combined = self._merge_search_results(
                sem_results, fts_results, max_fts_score
            )
            scored_results = self._calculate_final_scores(combined, params)

            # Sort, optionally deduplicate by content, and limit
            scored_results.sort(key=lambda x: x["score"], reverse=True)
            final_results = (
                deduplicate_memory_results(scored_results, limit)
                if deduplicate
                else scored_results[:limit]
            )
            if record_access:
                self._schedule_access_recording(final_results)

            return final_results

        except Exception as e:
            logger.error(f"Hybrid search failed: {e}")
            return []

    # --- Update/Delete Operations ---

    async def update_memory(
        self,
        memory_id: str,
        content: Optional[str] = None,
        embedding: Optional[List[float]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        importance: Optional[float] = None,
    ) -> bool:
        """Update memory content and/or embedding."""
        try:
            vals = {"updated_at": _utc_now()}

            if content is not None:
                vals["content"] = content
            if embedding is not None:
                vals["vector"] = embedding
            if metadata is not None:
                vals["metadata"] = json.dumps(metadata)
            if importance is not None:
                vals["importance"] = importance

            await self.archival_table.update(
                where=f"id = '{_escape_sql(memory_id)}'", updates=vals
            )
            return True

        except Exception as e:
            logger.error(f"Update failed: {e}")
            return False

    async def get_memory(self, memory_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single archival memory by id (content + parsed metadata), or None."""
        try:
            results = await (
                self.archival_table.query()
                .where(f"id = '{_escape_sql(memory_id)}'")
                .limit(1)
                .to_arrow()
            )
            rows = results.to_pylist()
            if not rows:
                return None
            row = rows[0]
            meta = row.get("metadata")
            try:
                meta = json.loads(meta) if isinstance(meta, str) else (meta or {})
            except Exception:
                meta = {}
            return {
                "id": row.get("id"),
                "content": row.get("content", ""),
                "user_id": row.get("user_id"),
                "metadata": meta,
            }
        except Exception as e:
            logger.error(f"get_memory failed: {e}")
            return None

    async def delete_memory(self, memory_id: str) -> bool:
        """Delete a memory."""
        try:
            await self.archival_table.delete(f"id = '{_escape_sql(memory_id)}'")
            return True
        except Exception as e:
            logger.error(f"Delete failed: {e}")
            return False

    async def delete_all_memories(
        self, user_id: str, chat_id: Optional[str] = None
    ) -> bool:
        """Delete all archival memories for a user/chat."""
        try:
            clause = f"user_id = '{_escape_sql(user_id)}'"
            if chat_id:
                clause += f" AND chat_id = '{_escape_sql(chat_id)}'"

            await self.archival_table.delete(clause)
            return True
        except Exception as e:
            logger.error(f"Delete all memories failed: {e}")
            return False

    async def delete_memories_by_source_file(
        self, source_file: str, user_id: str
    ) -> bool:
        """Delete all archival memories that originated from a specific source file.

        Used by CoreMemoryFileIndexer to clear stale chunks before re-indexing.
        Matches both ASCII-escaped (`\\uXXXX`) and UTF-8 JSON metadata forms
        using literal `contains()` predicates so non-ASCII filenames and SQL
        wildcards (`_`, `%`) are handled accurately.

        Args:
            source_file: File name or vault-relative path
            user_id: User scope
        """
        try:
            safe_user = _escape_sql(user_id)
            file_clause = _metadata_kv_contains_clause("source_file", source_file)
            clause = f"user_id = '{safe_user}' AND {file_clause}"
            await self.archival_table.delete(clause)
            logger.debug(f"Deleted archival memories for source_file={source_file}")
            return True
        except Exception as e:
            logger.error(f"delete_memories_by_source_file failed: {e}")
            return False

    async def delete_memories_by_source_date(self, date: str, user_id: str) -> bool:
        """Delete archival memories for a given archive date (YYYY-MM-DD).

        Covers both old entries (source_date field, no source_file) and new
        entries (source_file = YYYY-MM-DD.md) so re-indexing archive files
        does not produce duplicates regardless of how they were first written.

        Args:
            date: Date string in YYYY-MM-DD format
            user_id: User scope
        """
        try:
            safe_user = _escape_sql(user_id)
            date_clause = _metadata_kv_contains_clause("source_date", date)
            file_clause = _metadata_kv_contains_clause("source_file", f"{date}.md")
            clause = f"user_id = '{safe_user}' AND ({date_clause} OR {file_clause})"
            await self.archival_table.delete(clause)
            logger.debug(f"Deleted archival memories for source_date={date}")
            return True
        except Exception as e:
            logger.error(f"delete_memories_by_source_date failed: {e}")
            return False

    async def list_source_rows(
        self, source_date: str, user_id: str
    ) -> List[Dict[str, Any]]:
        """`[{"id", "content", "metadata"}]` for one archive date — no vectors.

        Lets the indexer diff a daily log against what is already indexed instead of
        re-embedding the whole file. Mirrors the matching in
        `delete_memories_by_source_date`, including the legacy `source_date` rows, so
        the diff sees exactly the rows that a full delete would have removed.

        `metadata` comes back because a legacy row matching a log line is not the same
        as that line being indexed: only a row carrying `source_file` is owned by the
        file and will be maintained with it. The indexer needs to tell them apart.
        """
        try:
            safe_user = _escape_sql(user_id)
            date_clause = _metadata_kv_contains_clause("source_date", source_date)
            file_clause = _metadata_kv_contains_clause(
                "source_file", f"{source_date}.md"
            )
            clause = f"user_id = '{safe_user}' AND ({date_clause} OR {file_clause})"
            res = await (
                self.archival_table.query()
                .where(clause)
                .select(["id", "content", "metadata"])
            ).to_arrow()
            return res.to_pylist()
        except Exception as e:
            logger.error(f"list_source_rows failed for {source_date}: {e}")
            return []

    # --- Query Operations ---

    # Columns the list view needs. Never the embedding `vector`: reading thousands of
    # high-dimensional rows off disk for a list nobody scrolls is what made this slow.
    LIST_COLUMNS = [
        "id",
        "content",
        "metadata",
        "importance",
        "created_at",
        "updated_at",
        "accessed_at",
        "access_count",
    ]

    def _scalar_clause(
        self,
        user_id: str,
        chat_id: Optional[str],
        min_importance: Optional[float],
        max_importance: Optional[float],
    ) -> str:
        """The part of a list filter SQL can do: scope and importance band."""
        clause = f"user_id = '{_escape_sql(user_id)}'"
        if chat_id:
            clause += f" AND chat_id = '{_escape_sql(chat_id)}'"
        if min_importance is not None:
            clause += f" AND importance >= {float(min_importance)}"
        if max_importance is not None:
            clause += f" AND importance < {float(max_importance)}"
        return clause

    @staticmethod
    def _row_metadata(row: Dict[str, Any]) -> Dict[str, Any]:
        """Metadata of a raw row as a dict, whatever shape it is stored in."""
        meta = row.get("metadata")
        if isinstance(meta, str):
            try:
                meta = json.loads(meta or "{}")
            except Exception:
                return {}
        return meta if isinstance(meta, dict) else {}

    _matches_metadata = staticmethod(matches_metadata)

    async def _list_rows(
        self,
        user_id: str,
        chat_id: Optional[str] = None,
        min_importance: Optional[float] = None,
        max_importance: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Every row matching the scalar filters, minus the embedding column."""
        query = (
            self.archival_table.query()
            .where(
                self._scalar_clause(user_id, chat_id, min_importance, max_importance)
            )
            .select(self.LIST_COLUMNS)
        )
        return (await query.to_arrow()).to_pylist()

    async def get_memory_count(
        self,
        user_id: str,
        chat_id: Optional[str] = None,
        min_importance: Optional[float] = None,
        max_importance: Optional[float] = None,
        source_types: Optional[List[str]] = None,
        categories: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        kinds: Optional[List[str]] = None,
        topics: Optional[List[str]] = None,
    ) -> int:
        """Get the number of memories for a user, optionally within an importance band."""
        try:
            filters = (source_types, categories, tags, kinds, topics)
            if not any(filters):
                return await self.archival_table.count_rows(
                    self._scalar_clause(
                        user_id, chat_id, min_importance, max_importance
                    )
                )

            rows = await self._list_rows(
                user_id, chat_id, min_importance, max_importance
            )
            return sum(
                1
                for r in rows
                if self._matches_metadata(self._row_metadata(r), *filters)
            )
        except Exception as e:
            logger.error(f"Get memory count failed: {e}")
            return 0

    async def get_memory_facets(
        self,
        user_id: str,
        chat_id: Optional[str] = None,
        min_importance: Optional[float] = None,
        max_importance: Optional[float] = None,
        max_tags: int = 24,
        source_types: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Counts per source type, category and kind, and for the commonest tags and topics.

        Deliberately computed over the set *before* metadata filtering: a facet count
        that shrinks as you tick its own box tells you nothing about what else you
        could have picked. The exception is `source_types`, the shelf being browsed:
        every count except the per-source one is taken within it, so a kind or topic
        count matches what its tab will list.
        """
        try:
            rows = await self._list_rows(
                user_id, chat_id, min_importance, max_importance
            )
            source_counts: Dict[str, int] = {}
            categories: Dict[str, int] = {}
            tag_counts: Dict[str, int] = {}
            kinds: Dict[str, int] = {}
            topic_counts: Dict[str, int] = {}
            for row in rows:
                meta = self._row_metadata(row)
                st = meta.get("source_type") or "unknown"
                source_counts[st] = source_counts.get(st, 0) + 1
                if source_types and st not in source_types:
                    continue
                cat = meta.get("category") or "uncategorized"
                categories[cat] = categories.get(cat, 0) + 1
                for tag in meta.get("tags") or []:
                    tag = str(tag)
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
                derived = describe(meta)
                kinds[derived["kind"]] = kinds.get(derived["kind"], 0) + 1
                for topic in derived["topics"]:
                    topic_counts[topic] = topic_counts.get(topic, 0) + 1

            top_tags = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            top_topics = sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            return {
                "source_types": dict(
                    sorted(source_counts.items(), key=lambda kv: -kv[1])
                ),
                "categories": dict(sorted(categories.items(), key=lambda kv: -kv[1])),
                "tags": dict(top_tags[:max_tags]),
                "kinds": dict(sorted(kinds.items(), key=lambda kv: -kv[1])),
                "topics": dict(top_topics[:max_tags]),
            }
        except Exception as e:
            logger.error(f"Get memory facets failed: {e}")
            return {
                "source_types": {},
                "categories": {},
                "tags": {},
                "kinds": {},
                "topics": {},
            }

    async def list_memories(
        self,
        user_id: str,
        chat_id: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
        order_by: str = "created_at",
        order_desc: bool = True,
        min_importance: Optional[float] = None,
        max_importance: Optional[float] = None,
        source_types: Optional[List[str]] = None,
        categories: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        kinds: Optional[List[str]] = None,
        topics: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """List memories with pagination, ordering, and an importance band.

        The importance band is half-open — `min_importance` is inclusive and
        `max_importance` exclusive — so adjacent bands (low/medium/high) tile the
        range without overlapping. `source_types`, `categories` and `tags` narrow by
        metadata; each is an OR within itself and an AND across the three. Filtering
        happens before pagination, so offset paging stays correct for the filtered set.
        """
        try:
            rows = await self._list_rows(
                user_id, chat_id, min_importance, max_importance
            )
            filters = (source_types, categories, tags, kinds, topics)
            if any(filters):
                rows = [
                    r
                    for r in rows
                    if self._matches_metadata(self._row_metadata(r), *filters)
                ]

            # Sort by specified column (full set, so offset paging is stable/correct).
            reverse = order_desc
            if order_by in ["created_at", "updated_at", "accessed_at"]:
                rows.sort(
                    key=lambda x: x.get(order_by) or datetime.min, reverse=reverse
                )
            elif order_by in ["importance", "access_count"]:
                rows.sort(key=lambda x: x.get(order_by, 0), reverse=reverse)

            # Apply offset and limit
            final = rows[offset : offset + limit]

            return [self._format_memory_result(r) for r in final]

        except Exception as e:
            logger.error(f"List memories failed: {e}")
            return []

    # --- Statistics Operations ---

    @staticmethod
    def _empty_stats() -> Dict[str, Any]:
        """Return empty statistics structure."""
        return {
            "total_memories": 0,
            "avg_importance": 0.0,
            "max_importance": 0.0,
            "min_importance": 0.0,
            "total_accesses": 0,
            "avg_access_count": 0.0,
            "importance_distribution": {"high": 0, "medium": 0, "low": 0},
            "utilized_memories": 0,
            "utilization_rate": 0.0,
            "recently_accessed_memories_7d": 0,
            "recent_activity_rate_7d": 0.0,
            "cold_memories": 0,
            "cold_memory_ratio": 0.0,
            "access_distribution": {"unaccessed": 0, "light": 0, "engaged": 0},
        }

    @staticmethod
    def _categorize_importance(importances: List[float]) -> Dict[str, int]:
        """Categorize importance scores into high/medium/low."""
        categories = [
            "high" if imp >= 0.8 else "medium" if imp >= 0.5 else "low"
            for imp in importances
        ]
        counts = Counter(categories)
        return {
            "high": counts.get("high", 0),
            "medium": counts.get("medium", 0),
            "low": counts.get("low", 0),
        }

    @staticmethod
    def _categorize_access(access_counts: List[int]) -> Dict[str, int]:
        """Group memories by access intensity."""
        categories = [
            "unaccessed" if count <= 0 else "light" if count <= 2 else "engaged"
            for count in access_counts
        ]
        counts = Counter(categories)
        return {
            "unaccessed": counts.get("unaccessed", 0),
            "light": counts.get("light", 0),
            "engaged": counts.get("engaged", 0),
        }

    @staticmethod
    def _is_recent_access(accessed_at: Optional[datetime], now: datetime) -> bool:
        """Check if memory has been accessed in the last 7 days."""
        if accessed_at is None:
            return False

        if accessed_at.tzinfo is None:
            accessed_at = accessed_at.replace(tzinfo=timezone.utc)

        return (now - accessed_at).days < 7

    async def get_memory_stats(self, user_id: str) -> Dict[str, Any]:
        """Get memory statistics for a user."""
        try:
            clause = f"user_id = '{_escape_sql(user_id)}'"
            # Stats only aggregate three scalar columns — never read the embedding
            # `vector` (reading every high-dim vector just to count/average scalars is
            # what made /stats slow). Compute over the Arrow columns directly rather
            # than materializing every row into a Python dict (the table can hold tens
            # of thousands of rows).
            table = await (
                self.archival_table.query()
                .where(clause)
                .select(["importance", "access_count", "accessed_at"])
                .to_arrow()
            )

            total_memories = table.num_rows
            if total_memories == 0:
                return self._empty_stats()

            importances = table.column("importance").to_pylist()
            access_counts = table.column("access_count").to_pylist()
            accessed_at = table.column("accessed_at").to_pylist()

            now = datetime.now(timezone.utc)
            utilized_memories = sum(1 for count in access_counts if count > 0)
            cold_memories = total_memories - utilized_memories
            recently_accessed_memories_7d = sum(
                1 for ts in accessed_at if self._is_recent_access(ts, now)
            )

            return {
                "total_memories": total_memories,
                "avg_importance": statistics.mean(importances),
                "max_importance": max(importances),
                "min_importance": min(importances),
                "total_accesses": sum(access_counts),
                "avg_access_count": statistics.mean(access_counts)
                if access_counts
                else 0.0,
                "importance_distribution": self._categorize_importance(importances),
                "utilized_memories": utilized_memories,
                "utilization_rate": utilized_memories / total_memories,
                "recently_accessed_memories_7d": recently_accessed_memories_7d,
                "recent_activity_rate_7d": recently_accessed_memories_7d
                / total_memories,
                "cold_memories": cold_memories,
                "cold_memory_ratio": cold_memories / total_memories,
                "access_distribution": self._categorize_access(access_counts),
            }

        except Exception as e:
            logger.error(f"Failed to get memory stats: {e}")
            return self._empty_stats()

    async def optimize(self) -> None:
        """Compact the archival table: merge the many small data fragments that
        accumulate from per-fact inserts into a few large ones.

        Fragmentation — not the query code — is the dominant cost for list/stats/search:
        an un-compacted table scans hundreds of tiny `.lance` files per query (seconds),
        while a compacted one answers in tens of milliseconds. Called periodically by the
        dream runner after consolidation.
        """
        if not self.archival_table:
            return
        try:
            await self.archival_table.optimize()
            logger.info("Compacted archival_memories table")
        except Exception as e:
            logger.warning(f"Archival table optimize failed: {e}")
