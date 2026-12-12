from __future__ import annotations

import pytest

from suzent.config import CONFIG
from suzent.memory.lancedb_store import LanceDBMemoryStore


def _vec(*head: float) -> list[float]:
    dim = CONFIG.embedding_dimension
    values = list(head)
    if len(values) < dim:
        values.extend([0.0] * (dim - len(values)))
    return values[:dim]


@pytest.mark.asyncio
async def test_delete_memories_by_source_file_matches_non_ascii_and_exact_wildcards(
    tmp_path,
) -> None:
    store = LanceDBMemoryStore(
        uri=str(tmp_path / "lancedb"), embedding_dim=CONFIG.embedding_dimension
    )
    await store.connect()

    chinese_path = "2_Wiki/Concepts/ChatGPT PUA字符与前端渲染技术详解.md"
    similar_wildcard_path = "2XWiki/Concepts/ChatGPT PUA字符与前端渲染技术详解.md"
    quoted_path = "3_Personal/Suzy's Notes.md"

    await store.add_memory(
        content="Unicode 空间（简化）chunk 1",
        embedding=_vec(1.0, 0.0, 0.0),
        user_id="u1",
        metadata={"source_file": chinese_path, "chunk_index": 0},
    )
    await store.add_memory(
        content="Unicode 空间（简化）chunk 2",
        embedding=_vec(0.9, 0.1, 0.0),
        user_id="u1",
        metadata={"source_file": chinese_path, "chunk_index": 1},
    )
    keep_id = await store.add_memory(
        content="Sibling path with X instead of underscore",
        embedding=_vec(0.0, 1.0, 0.0),
        user_id="u1",
        metadata={"source_file": similar_wildcard_path, "chunk_index": 0},
    )
    await store.add_memory(
        content="Note with apostrophe in filename",
        embedding=_vec(0.0, 0.0, 1.0),
        user_id="u1",
        metadata={"source_file": quoted_path, "chunk_index": 0},
    )

    assert await store.delete_memories_by_source_file(chinese_path, "u1") is True
    assert await store.delete_memories_by_source_file(quoted_path, "u1") is True

    remaining = await store.list_memories(user_id="u1", limit=20)
    assert [row["id"] for row in remaining] == [keep_id]


@pytest.mark.asyncio
async def test_searches_deduplicate_identical_content_rows(tmp_path) -> None:
    store = LanceDBMemoryStore(
        uri=str(tmp_path / "lancedb"), embedding_dim=CONFIG.embedding_dimension
    )
    await store.connect()

    # Simulate legacy duplicate rows of the exact same chunk plus distinct neighbors.
    for idx in range(5):
        await store.add_memory(
            content="Unicode PUA architecture summary",
            embedding=_vec(1.0, 0.0, 0.0),
            user_id="u1",
            importance=0.5 + idx * 0.05,
            metadata={"source_file": f"dup-{idx}.md"},
        )
    await store.add_memory(
        content="Unicode PUA architecture   summary\n",
        embedding=_vec(0.99, 0.01, 0.0),
        user_id="u1",
        importance=0.5,
        metadata={"source_file": "dup-whitespace.md"},
    )
    await store.add_memory(
        content="Distinct second memory about Unicode PUA",
        embedding=_vec(0.8, 0.2, 0.0),
        user_id="u1",
        importance=0.6,
        metadata={"source_file": "second.md"},
    )
    await store.add_memory(
        content="Distinct third memory about Unicode PUA",
        embedding=_vec(0.7, 0.3, 0.0),
        user_id="u1",
        importance=0.6,
        metadata={"source_file": "third.md"},
    )

    hybrid = await store.hybrid_search(
        query_embedding=_vec(1.0, 0.0, 0.0),
        query_text="Unicode PUA",
        user_id="u1",
        limit=3,
        record_access=False,
    )
    assert len(hybrid) == 3
    assert len({" ".join(r["content"].split()) for r in hybrid}) == 3
    assert hybrid[0]["content"] == "Unicode PUA architecture summary"

    semantic = await store.semantic_search(
        query_embedding=_vec(1.0, 0.0, 0.0),
        user_id="u1",
        limit=3,
        record_access=False,
    )
    assert len(semantic) == 3
    assert len({" ".join(r["content"].split()) for r in semantic}) == 3

    fts = await store.fts_search(
        query_text="Unicode PUA",
        user_id="u1",
        limit=3,
        record_access=False,
    )
    assert len(fts) == 3
    assert len({" ".join(r["content"].split()) for r in fts}) == 3


@pytest.mark.asyncio
async def test_kind_filtered_search_deduplicates_after_metadata_filter(
    tmp_path,
) -> None:
    from types import SimpleNamespace

    from suzent.memory.manager import MemoryManager

    store = LanceDBMemoryStore(
        uri=str(tmp_path / "lancedb"), embedding_dim=CONFIG.embedding_dimension
    )
    await store.connect()

    # Identical text stored twice: a higher-importance world fact and a lower-importance
    # experience lesson. Filtering by kinds=["experience"] must still find the lesson.
    shared_text = "Always run ruff before pushing backend changes."
    await store.add_memory(
        content=shared_text,
        embedding=_vec(1.0, 0.0, 0.0),
        user_id="u1",
        importance=0.95,
        metadata={
            "source_type": "archive_log",
            "source_file": "2026-12-01.md",
            "tags": ["kind:world"],
        },
    )
    exp_id = await store.add_memory(
        content=shared_text,
        embedding=_vec(0.98, 0.02, 0.0),
        user_id="u1",
        importance=0.5,
        metadata={
            "source_type": "notebook",
            "source_file": "2_Wiki/Experience/ci.md",
            "category": "experience",
        },
    )
    # Also add a duplicate experience row so post-filter deduplication collapses it.
    await store.add_memory(
        content=shared_text,
        embedding=_vec(0.95, 0.05, 0.0),
        user_id="u1",
        importance=0.4,
        metadata={
            "source_type": "notebook",
            "source_file": "2_Wiki/Experience/ci-old.md",
            "category": "experience",
        },
    )

    manager = MemoryManager.__new__(MemoryManager)
    manager.store = store
    manager.embedding_gen = SimpleNamespace(model=None)
    manager._log_recalls = lambda *_args, **_kwargs: None

    hits = await manager.search_memories(
        query="ruff pushing backend",
        limit=5,
        user_id="u1",
        kinds=["experience"],
        record_access=False,
    )
    assert len(hits) == 1
    assert hits[0]["id"] == exp_id
    assert hits[0]["metadata"]["category"] == "experience"


@pytest.mark.asyncio
async def test_retraction_reindexes_every_archive_day_holding_duplicate_fact(
    tmp_path,
) -> None:
    from types import SimpleNamespace

    from suzent.memory.manager import MemoryManager

    store = LanceDBMemoryStore(
        uri=str(tmp_path / "lancedb"), embedding_dim=CONFIG.embedding_dimension
    )
    await store.connect()

    fact = "User lives in London."
    await store.add_memory(
        content=fact,
        embedding=_vec(1.0, 0.0, 0.0),
        user_id="u1",
        importance=0.8,
        metadata={"source_type": "archive_log", "source_file": "2026-09-13.md"},
    )
    await store.add_memory(
        content=fact,
        embedding=_vec(1.0, 0.0, 0.0),
        user_id="u1",
        importance=0.8,
        metadata={"source_type": "archive_log", "source_file": "2026-09-14.md"},
    )

    reindexed_days: list[str] = []

    class _FakeMarkdownStore:
        async def append_rejected(self, *_args, **_kwargs) -> None:
            return None

        async def append_tombstone(self, *_args, **_kwargs) -> None:
            return None

    manager = MemoryManager.__new__(MemoryManager)
    manager.store = store
    manager.markdown_store = _FakeMarkdownStore()
    manager.embedding_gen = SimpleNamespace(model=None)
    manager._log_recalls = lambda *_args, **_kwargs: None

    async def _fake_index_daily_log(day: str, _user_id: str) -> None:
        reindexed_days.append(day)

    manager._index_daily_log = _fake_index_daily_log

    await manager.apply_memory_update(
        user_id="u1",
        chat_id="c1",
        retract=fact,
    )
    assert set(reindexed_days) == {"2026-09-13", "2026-09-14"}
