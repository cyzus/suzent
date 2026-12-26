"""The sidebar can say which memories a chat's latest turn used and what the chat saved."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from suzent.memory import lifecycle
from suzent.memory.markdown_store import MarkdownMemoryStore
from suzent.routes import memory_routes

CHAT = "3f2a9c1b-full-id"

OLD_LOG = """# Daily Log - 2026-10-19

## 22:40 — 3f2a9c1b
- [preference] Prefers dark editors `kind:user source:user_said`
"""

LOG = """# Daily Log - 2026-10-20

## 09:15 — 3f2a9c1b
- [preference] Prefers neutral grey themes `kind:user source:user_said`
- [technical] Runs `uv sync` before tests `kind:experience source:outcome`
  > "ModuleNotFoundError"

## 11:30 — 77aa0e11
- [goal] Wants a faster build `kind:user`

## 14:02 — 3f2a9c1b
- [preference] Prefers warm grey themes after all `kind:user revision`
"""


def _store(tmp_path) -> MarkdownMemoryStore:
    store = MarkdownMemoryStore(base_dir=tmp_path, notebook_dir=str(tmp_path / "nb"))
    store.archive_dir.mkdir(parents=True, exist_ok=True)
    (store.archive_dir / "2026-10-19.md").write_text(OLD_LOG, encoding="utf-8")
    (store.archive_dir / "2026-10-20.md").write_text(LOG, encoding="utf-8")
    return store


def test_chat_facts_come_from_its_own_headings_newest_first(tmp_path):
    facts = _store(tmp_path).find_chat_facts(
        CHAT, since="2026-10-20", include_legacy=True
    )

    assert [(f["time"], f["content"], f["kind"], f["revision"]) for f in facts] == [
        ("14:02", "Prefers warm grey themes after all", "user", True),
        ("09:15", "Runs `uv sync` before tests", "experience", False),
        ("09:15", "Prefers neutral grey themes", "user", False),
    ]


def test_chat_facts_reach_back_to_since_and_stop_at_limit(tmp_path):
    store = _store(tmp_path)

    assert len(store.find_chat_facts(CHAT, "2026-10-01", include_legacy=True)) == 4
    assert len(store.find_chat_facts(CHAT, "2026-10-01", 2, include_legacy=True)) == 2


async def test_new_logs_name_the_full_chat_so_shared_prefixes_stay_apart(tmp_path):
    store = MarkdownMemoryStore(base_dir=tmp_path, notebook_dir=str(tmp_path / "nb"))
    for chat_id, fact in [
        ("social-telegram-111", "Likes tea"),
        ("social-telegram-222", "Likes coffee"),
    ]:
        await store.append_daily_log(
            chat_id, [{"content": fact, "category": "preference"}], date="2026-10-20"
        )

    facts = store.find_chat_facts("social-telegram-111", since="2026-10-20")

    assert [f["content"] for f in facts] == ["Likes tea"]


def test_legacy_prefix_headings_count_only_when_the_caller_vouches(tmp_path):
    assert _store(tmp_path).find_chat_facts(CHAT, since="2026-10-01") == []


def test_recall_items_keep_what_the_sidebar_shows():
    items = lifecycle.recall_items(
        [
            {
                "id": 7,
                "content": "Prefers neutral grey themes",
                "metadata": {"category": "preference", "kind": "user", "x": 1},
            },
            {"id": "m2", "content": "No metadata", "metadata": "not-a-dict"},
        ]
    )

    assert items == [
        {
            "id": "7",
            "content": "Prefers neutral grey themes",
            "category": "preference",
            "kind": "user",
            "source_type": None,
            "source_file": None,
        },
        {
            "id": "m2",
            "content": "No metadata",
            "category": None,
            "kind": None,
            "source_type": None,
            "source_file": None,
        },
    ]


async def test_rag_hook_records_the_turn_and_injects_the_same_memories(monkeypatch):
    saved = {}
    memories = [{"id": "m1", "content": "Likes rain", "metadata": {}}]

    class _Manager:
        async def find_relevant_memories(self, **kwargs):
            return memories

    db = SimpleNamespace(
        set_memory_recall=lambda chat_id, items: saved.update({chat_id: items})
    )
    monkeypatch.setattr("suzent.database.get_database", lambda: db)

    result = await lifecycle._memory_rag_hook(
        CHAT, SimpleNamespace(memory_manager=_Manager(), user_id="u"), "rain?"
    )

    assert "Likes rain" in result
    assert saved == {CHAT: [lifecycle.recall_items(memories)[0]]}


async def test_rag_hook_skips_memories_already_in_the_chat(monkeypatch):
    from pydantic_ai.messages import ModelRequest, UserPromptPart

    from suzent.core.system_reminder import wrap_in_system_reminder

    memories = [{"id": "m1", "content": "Likes rain\n\n---\n\nand fog"}]

    class _Manager:
        async def find_relevant_memories(self, **kwargs):
            return list(memories)

    db = SimpleNamespace(set_memory_recall=lambda chat_id, items: None)
    monkeypatch.setattr("suzent.database.get_database", lambda: db)
    deps = SimpleNamespace(memory_manager=_Manager(), user_id="u", last_messages=[])

    first = await lifecycle._memory_rag_hook(CHAT, deps, "rain?")
    from suzent.core.system_reminder import as_sent

    deps.last_messages = [
        ModelRequest(
            parts=[UserPromptPart(content=wrap_in_system_reminder(as_sent(first)))]
        )
    ]
    assert await lifecycle._memory_rag_hook(CHAT, deps, "rain?") is None

    memories.append({"id": "m2", "content": "Likes"})
    again = await lifecycle._memory_rag_hook(CHAT, deps, "rain?")
    assert "- Likes\n" in again
    assert "rain" not in again


async def test_relevant_memories_can_leave_out_core_files():
    from suzent.memory.manager import MemoryManager

    core = [
        {"id": f"c{i}", "content": "x", "metadata": {"source_type": "core_file"}}
        for i in range(6)
    ]
    page = {"id": "p", "content": "y", "metadata": {"source_type": "notebook"}}
    recorded = []

    class _Store:
        async def get_memory_count(self, user_id):
            return 7

        async def fts_search(self, *, limit, record_access, **kwargs):
            assert not record_access
            return [*core, page][:limit]

        def record_accesses(self, results):
            recorded.extend(results)

    manager = object.__new__(MemoryManager)
    manager.store = _Store()
    manager.markdown_store = None

    found = await manager.find_relevant_memories(
        "q", use_embedding=False, exclude_core_files=True
    )

    assert found == [page]
    assert recorded == [page]


async def test_rag_hook_records_an_empty_turn(monkeypatch):
    saved = {}

    class _Manager:
        async def find_relevant_memories(self, **kwargs):
            return []

    db = SimpleNamespace(
        set_memory_recall=lambda chat_id, items: saved.update({chat_id: items})
    )
    monkeypatch.setattr("suzent.database.get_database", lambda: db)

    result = await lifecycle._memory_rag_hook(
        CHAT, SimpleNamespace(memory_manager=_Manager(), user_id="u"), "hi"
    )

    assert result is None
    assert saved == {CHAT: []}


async def test_activity_route_returns_recall_and_saved_facts(tmp_path, monkeypatch):
    chat = SimpleNamespace(
        id=CHAT, created_at=datetime(2026, 10, 20, 8, 0), messages=[]
    )
    recall = SimpleNamespace(
        items=[{"id": "m1", "content": "Likes rain"}],
        updated_at=datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc),
    )
    db = SimpleNamespace(
        get_chat=lambda chat_id: chat if chat_id == CHAT else None,
        get_memory_recall=lambda chat_id: recall,
        chat_log=SimpleNamespace(chat_ids=lambda: [CHAT, "77aa0e11-other"]),
    )
    monkeypatch.setattr(memory_routes, "get_database", lambda: db)
    manager = SimpleNamespace(markdown_store=_store(tmp_path))
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: manager)

    response = await memory_routes.get_chat_memory_activity(
        SimpleNamespace(path_params={"chat_id": CHAT})
    )
    body = json.loads(response.body)

    assert body["recalled"] == {
        "items": [
            {
                "id": "m1",
                "content": "Likes rain",
                "category": None,
                "kind": None,
                "page": None,
                "editable": False,
                "used": False,
                "lesson": None,
            }
        ],
        "updated_at": "2026-10-20T09:00:00+00:00",
    }
    # The 2026-10-19 fact predates the chat, so the prefix match is not trusted there.
    assert [f["date"] for f in body["saved"]] == ["2026-10-20"] * 3


async def test_activity_route_skips_legacy_prefixes_another_chat_shares(
    tmp_path, monkeypatch
):
    chat = SimpleNamespace(
        id=CHAT, created_at=datetime(2026, 10, 20, 8, 0), messages=[]
    )
    db = SimpleNamespace(
        get_chat=lambda chat_id: chat,
        get_memory_recall=lambda chat_id: None,
        chat_log=SimpleNamespace(chat_ids=lambda: [CHAT, "3f2a9c1b-another"]),
    )
    monkeypatch.setattr(memory_routes, "get_database", lambda: db)
    manager = SimpleNamespace(markdown_store=_store(tmp_path))
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: manager)

    response = await memory_routes.get_chat_memory_activity(
        SimpleNamespace(path_params={"chat_id": CHAT})
    )

    assert json.loads(response.body)["saved"] == []


async def test_activity_route_without_memory_or_recall(monkeypatch):
    chat = SimpleNamespace(
        id=CHAT, created_at=datetime(2026, 10, 20, 8, 0), messages=[]
    )
    db = SimpleNamespace(
        get_chat=lambda chat_id: chat, get_memory_recall=lambda c: None
    )
    monkeypatch.setattr(memory_routes, "get_database", lambda: db)
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: None)

    response = await memory_routes.get_chat_memory_activity(
        SimpleNamespace(path_params={"chat_id": CHAT})
    )

    assert json.loads(response.body) == {"recalled": None, "saved": []}


async def test_activity_route_404s_for_an_unknown_chat(monkeypatch):
    db = SimpleNamespace(get_chat=lambda chat_id: None)
    monkeypatch.setattr(memory_routes, "get_database", lambda: db)

    response = await memory_routes.get_chat_memory_activity(
        SimpleNamespace(path_params={"chat_id": "nope"})
    )

    assert response.status_code == 404


class _Recalls:
    """The chat's stored recall, and the one manager call a change makes."""

    def __init__(self, **item):
        self.items = [
            {
                "id": "m1",
                "content": "Likes rain",
                "category": "preference",
                "kind": "user",
                "source_type": "archive_log",
            }
            | item,
            {"id": "m2", "content": "Other"},
        ]
        self.updates = []

    def get_memory_recall(self, chat_id):
        return SimpleNamespace(items=self.items)

    def set_memory_recall(self, chat_id, items):
        self.items = items

    async def apply_memory_update(self, **kwargs):
        self.updates.append(kwargs)


async def _change(monkeypatch, recalls, method, body=None, memory_id="m1"):
    monkeypatch.setattr(memory_routes, "get_database", lambda: recalls)
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: recalls)

    async def _json():
        return body

    response = await memory_routes.change_recalled_memory(
        SimpleNamespace(
            path_params={"chat_id": CHAT, "memory_id": memory_id},
            method=method,
            json=_json,
        )
    )
    return response.status_code


async def test_a_recalled_fact_can_be_corrected_under_the_reply(monkeypatch):
    recalls = _Recalls()

    assert await _change(monkeypatch, recalls, "PUT", {"content": "Likes  snow"}) == 200

    [update] = recalls.updates
    assert (update["retract"], update["fact"]) == ("Likes rain", "Likes snow")
    # A rejected claim would also block the wording that corrects it.
    assert update["retract_as"] == "outdated"
    assert (update["kind"], update["category"]) == ("user", "preference")
    assert [x["content"] for x in recalls.items] == ["Likes snow", "Other"]


async def test_a_recalled_fact_can_be_forgotten_under_the_reply(monkeypatch):
    recalls = _Recalls()

    assert await _change(monkeypatch, recalls, "DELETE") == 200

    [update] = recalls.updates
    assert update["fact"] is None
    # Deleted for good: the tidy-up must not file it from the day's log either.
    assert update["retract_as"] == "wrong"
    assert update["exact"] is True
    assert [x["id"] for x in recalls.items] == ["m2"]


async def test_only_a_known_logged_fact_can_be_changed_there(monkeypatch):
    page = _Recalls(source_type="notebook")
    assert await _change(monkeypatch, page, "DELETE") == 409
    recalls = _Recalls()
    assert await _change(monkeypatch, recalls, "DELETE", memory_id="gone") == 404
    assert await _change(monkeypatch, recalls, "PUT", {"content": " "}) == 400
    assert page.updates == recalls.updates == []
