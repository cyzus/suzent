"""Vector memory search is a separate switch from memory itself, off by default."""

import asyncio
from types import SimpleNamespace

from suzent.config.model import ConfigModel
from suzent.memory import lifecycle
from suzent.memory.indexer import CoreMemoryFileIndexer


class FakeRouter:
    def get_model_id(self, role: str) -> str | None:
        return "gemini/gemini-embedding-001" if role == "embedding" else None


def test_vector_memory_is_off_by_default():
    assert ConfigModel.model_fields["vector_memory_enabled"].default is False


def test_resolve_embedding_model_follows_the_setting(monkeypatch):
    monkeypatch.setattr("suzent.core.role_router.get_role_router", lambda: FakeRouter())

    monkeypatch.setattr(lifecycle.CONFIG, "vector_memory_enabled", False)
    assert lifecycle.resolve_embedding_model() is None

    monkeypatch.setattr(lifecycle.CONFIG, "vector_memory_enabled", True)
    assert lifecycle.resolve_embedding_model() == "gemini/gemini-embedding-001"


async def test_apply_embedding_settings_switches_model_and_watcher(monkeypatch):
    monkeypatch.setattr("suzent.core.role_router.get_role_router", lambda: FakeRouter())

    async def idle_watch(mgr, user_id, interval=300):
        await asyncio.Event().wait()

    monkeypatch.setattr(lifecycle, "_core_file_watch_loop", idle_watch)
    manager = SimpleNamespace(
        markdown_store=object(),
        embedding_gen=SimpleNamespace(model=None),
    )
    manager.set_embedding_model = lambda model: setattr(
        manager.embedding_gen, "model", model
    )
    monkeypatch.setattr(lifecycle, "memory_manager", manager)
    monkeypatch.setattr(lifecycle, "_watcher_task", None)

    monkeypatch.setattr(lifecycle.CONFIG, "vector_memory_enabled", True)
    lifecycle.apply_embedding_settings()
    watcher = lifecycle._watcher_task
    assert manager.embedding_gen.model == "gemini/gemini-embedding-001"
    assert watcher is not None and not watcher.done()

    monkeypatch.setattr(lifecycle.CONFIG, "vector_memory_enabled", False)
    lifecycle.apply_embedding_settings()
    await asyncio.sleep(0)
    assert manager.embedding_gen.model is None
    assert lifecycle._watcher_task is None
    assert watcher.cancelled()


class ExplodingStore:
    async def delete_all_memories(self, user_id):
        raise AssertionError("must not wipe the index without vectors")


async def test_indexer_leaves_the_index_alone_without_vectors():
    indexer = CoreMemoryFileIndexer()
    no_vectors = SimpleNamespace(model=None)

    stats = await indexer.clear_and_full_reindex(
        markdown_store=None,
        lancedb_store=ExplodingStore(),
        embedding_gen=no_vectors,
        user_id="u",
    )
    assert stats["chunks_indexed"] == 0

    indexed = await indexer.reindex_file_now(
        markdown_store=None,
        lancedb_store=ExplodingStore(),
        embedding_gen=no_vectors,
        user_id="u",
        label="archive",
        filename="2026-12-18.md",
    )
    assert indexed == 0
