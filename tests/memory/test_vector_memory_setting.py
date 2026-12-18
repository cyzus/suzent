"""Vector memory search is a separate switch from memory itself, off by default."""

from types import SimpleNamespace

from suzent.config.model import ConfigModel
from suzent.memory import lifecycle
from suzent.memory import indexer as indexer_module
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


class RecordingIndexer:
    def __init__(self):
        self.passes: list[str | None] = []

    async def check_and_update(self, *, embedding_gen, **kwargs):
        self.passes.append(embedding_gen.model)


async def test_apply_embedding_settings_switches_model_and_reindexes(monkeypatch):
    monkeypatch.setattr("suzent.core.role_router.get_role_router", lambda: FakeRouter())
    indexer = RecordingIndexer()
    manager = SimpleNamespace(
        markdown_store=object(),
        store=object(),
        embedding_gen=SimpleNamespace(model=None),
        _core_indexer=indexer,
    )
    manager.set_embedding_model = lambda model: setattr(
        manager.embedding_gen, "model", model
    )
    monkeypatch.setattr(lifecycle, "memory_manager", manager)
    monkeypatch.setattr(lifecycle, "_reindex_task", None)

    monkeypatch.setattr(lifecycle.CONFIG, "vector_memory_enabled", True)
    lifecycle.apply_embedding_settings()
    await lifecycle._reindex_task
    assert manager.embedding_gen.model == "gemini/gemini-embedding-001"
    assert indexer.passes == ["gemini/gemini-embedding-001"]

    lifecycle.apply_embedding_settings()
    assert indexer.passes == ["gemini/gemini-embedding-001"]

    monkeypatch.setattr(lifecycle.CONFIG, "vector_memory_enabled", False)
    lifecycle.apply_embedding_settings()
    await lifecycle._reindex_task
    assert manager.embedding_gen.model is None
    assert indexer.passes == ["gemini/gemini-embedding-001", None]


class FakeStore:
    embedding_dim = 3

    def __init__(self):
        self.wipes = 0

    async def delete_all_memories(self, user_id):
        self.wipes += 1


async def test_placeholder_vectors_while_vector_search_is_off():
    vector = await indexer_module._vector_for(
        SimpleNamespace(model=None), FakeStore(), "likes tea"
    )
    assert vector == [0.0, 0.0, 0.0]


async def _match(indexer, store, model):
    await indexer._match_index_model(store, SimpleNamespace(model=model), "u")


async def test_index_rebuilds_only_when_searched_vectors_would_not_match():
    indexer = CoreMemoryFileIndexer()
    store = FakeStore()

    # State saved before the model was recorded is taken to match.
    await _match(indexer, store, "model-a")
    assert store.wipes == 0

    indexer._mtimes = {"facts:MEMORY.md": 1.0}
    await _match(indexer, store, "model-b")
    assert store.wipes == 1
    assert indexer._mtimes == {}

    # Turning vectors off keeps the rows for full-text search.
    await _match(indexer, store, None)
    assert store.wipes == 1

    # Placeholder rows must go before vectors are searched again.
    await _match(indexer, store, "model-b")
    assert store.wipes == 2


async def test_indexer_skips_without_vectors_or_a_table_width():
    class NoWidthStore:
        embedding_dim = 0

        async def delete_all_memories(self, user_id):
            raise AssertionError("must not wipe the index")

    stats = await CoreMemoryFileIndexer().clear_and_full_reindex(
        markdown_store=None,
        lancedb_store=NoWidthStore(),
        embedding_gen=SimpleNamespace(model=None),
        user_id="u",
    )
    assert stats["chunks_indexed"] == 0
