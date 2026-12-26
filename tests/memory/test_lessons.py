"""What the tidy-up learned is read from the pages and the vault history: when, from
which conversation, and whether a chat then worked by it."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from suzent.memory import lessons, vault_history
from suzent.memory.indexer import CoreMemoryFileIndexer
from suzent.memory.markdown_store import MarkdownMemoryStore
from suzent.memory.vault_history import VaultHistory
from suzent.routes import memory_routes

CHAT = "3f2a9c1b-1111-2222-3333-444455556666"
PAGE = "2_Wiki/Experience/releases.md"
UV = "- Run `uv sync` before the tests: they failed on a missing module without it"
TAG = "- Push the tag after the release build passes: a failed build left a dead tag"


def _page(*bullets: str) -> str:
    return "\n".join(
        [
            "---",
            "type: experience",
            "---",
            "# Releases",
            "",
            "## Release workflow",
            *bullets,
            "",
            "## Related",
            "- [[tea]]",
            "",
        ]
    )


@pytest.fixture
def vault(tmp_path):
    vault = tmp_path / "vault"
    (vault / PAGE).parent.mkdir(parents=True)
    return vault


@pytest.fixture
async def history(tmp_path, vault, monkeypatch):
    history = VaultHistory(vault, tmp_path / "notebook.git")
    await history.start()
    monkeypatch.setattr(vault_history, "_history", history)
    monkeypatch.setattr(lessons, "_book", None)
    return history


async def _learn(history, *bullets, sources="", trailers=None, message="File a lesson"):
    (history.vault / PAGE).write_text(_page(*bullets), encoding="utf-8")
    body = (
        f"{message}\n\nIt failed twice.\n\nSources:\n{sources}" if sources else message
    )
    await history.commit(body, trailers=trailers)


def test_a_lesson_is_a_top_level_bullet_outside_the_link_sections():
    text = _page(
        "- **Run X** first (last confirmed 2026-12-20)",
        "  - tried: Y",
        "",
        "  - outcome: failed",
        "```",
        "- not one",
        "```",
        TAG,
    )

    first, second = lessons.page_lessons(text)

    assert first.text == "Run X first"
    assert first.detail == "- tried: Y\n\n- outcome: failed"
    assert first.heading == "Release workflow"
    assert second.text == TAG[2:]
    assert lessons.page_lessons(text.replace("experience", "personal")) == []


def test_taking_a_lesson_out_leaves_the_rest_as_it_was():
    text = _page(UV, "  - tried: pytest alone", TAG)

    shorter = lessons.without_lesson(text, lessons.page_lessons(text)[0].id)

    assert shorter == _page(TAG)
    assert lessons.without_lesson(text, "nope") is None


def test_sources_are_read_from_the_end_of_a_commit():
    body = (
        "Why it matters.\n\nSources:\n"
        f"- {CHAT} turn 4, 2026-12-24: pytest failed, uv sync fixed it\n"
        "- social-telegram-1, 2026-12-25: said it again\n"
        "\nDevice: DESK"
    )

    assert lessons.commit_sources(body) == [
        lessons.Source(CHAT, 4, "2026-12-24", "pytest failed, uv sync fixed it"),
        lessons.Source("social-telegram-1", None, "2026-12-25", "said it again"),
    ]
    assert lessons.commit_sources("Device: DESK") == []


async def test_a_reworded_lesson_keeps_its_day_and_gains_a_source(history):
    await _learn(history, UV, sources=f"- {CHAT} turn 4, 2026-12-24: first")
    [before] = await lessons.tidy_up_lessons()
    await _learn(
        history,
        UV + " (seen on CI too)",
        sources="- other turn 1, 2026-12-25: again",
    )

    [after] = await lessons.tidy_up_lessons()

    assert after.learned == before.learned
    assert after.text.endswith("(seen on CI too)")
    assert [s.chat for s in after.sources] == [CHAT, "other"]


async def test_only_what_the_tidy_up_filed_counts_as_learned(history):
    await _learn(history, UV, trailers={"Chat": "c1"})
    (history.vault / PAGE).write_text(_page(UV, TAG), encoding="utf-8")
    await history.record_outside_changes()

    assert await lessons.tidy_up_lessons() == []
    assert len(await lessons.get_lesson_book().current()) == 2


async def test_lessons_from_before_the_history_are_not_new(
    tmp_path, vault, monkeypatch
):
    (vault / PAGE).write_text(_page(UV), encoding="utf-8")
    history = VaultHistory(vault, tmp_path / "notebook.git")
    await history.start()
    monkeypatch.setattr(vault_history, "_history", history)
    monkeypatch.setattr(lessons, "_book", None)

    assert await lessons.tidy_up_lessons() == []


async def test_a_lesson_follows_its_page_and_goes_with_it(history):
    await _learn(history, UV)
    moved = history.vault / "Notes" / "ci.md"
    moved.parent.mkdir()
    (history.vault / PAGE).rename(moved)
    await history.commit("Move the page")
    [lesson] = await lessons.tidy_up_lessons()
    assert lesson.page == "Notes/ci.md"

    moved.unlink()
    assert await lessons.tidy_up_lessons() == []


def test_a_chat_is_found_by_the_names_a_commit_may_use():
    ids = [CHAT, "social:telegram:1", "social:telegram:12"]

    assert lessons.find_chat_id(CHAT, ids) == CHAT
    assert lessons.find_chat_id("3f2a9c1b", ids) == CHAT
    assert lessons.find_chat_id("002-social-telegram-1.md", ids) == "social:telegram:1"
    assert lessons.find_chat_id("social:telegram", ids) is None


def test_a_memory_is_used_when_its_command_or_most_of_its_words_show_in_the_work():
    uv = "Run `uv sync` before the tests: a module was missing without it"
    assert lessons.shows_in(uv, 'run_command {"command": "uv sync && pytest"}')
    assert not lessons.shows_in(uv, "Here is a poem about the tests of time")

    release = "发布前先跑完整构建，因为上次构建失败后标签已经推送"
    assert lessons.shows_in(release, "我会在发布前先跑完整构建，构建失败就不推送标签")
    assert not lessons.shows_in(release, "发布会的文案写好了")


def test_each_lesson_is_indexed_on_its_own():
    rest, chunks = lessons.split_for_index(_page(UV, "  - tried: pytest", TAG))

    assert chunks == [
        f"Release workflow\n{UV}\n  - tried: pytest",
        f"Release workflow\n{TAG}",
    ]
    assert "uv sync" not in rest and "[[tea]]" in rest


def test_headings_left_without_their_lessons_are_not_indexed():
    page = f"---\ntype: experience\n---\n# CI\n\n## Tests\n{UV}\n"
    assert lessons.split_for_index(page)[0] == ""
    assert "Ask first." in lessons.split_for_index(page + "\nAsk first.\n")[0]


async def test_the_index_holds_one_row_per_lesson():
    added = []

    class _Store:
        embedding_dim = 2

        async def delete_memories_by_source_file(self, *args):
            pass

        async def add_memory(self, **row):
            added.append(row)

    await CoreMemoryFileIndexer()._reindex_file(
        "notebook", PAGE, _page(UV, TAG), _Store(), None, "u"
    )

    rows = [row["content"] for row in added]
    assert f"Release workflow\n{UV}" in rows
    assert f"Release workflow\n{TAG}" in rows
    assert {row["metadata"]["category"] for row in added} == {"experience"}


def _db(messages=()):
    chat = SimpleNamespace(
        id=CHAT,
        title="Ship 1.4",
        created_at=datetime(2026, 12, 24, tzinfo=timezone.utc),
        messages=list(messages),
    )
    recall = SimpleNamespace(
        items=[
            {
                "id": "m1",
                "content": f"Release workflow\n{UV}",
                "source_type": "notebook",
                "source_file": PAGE,
            }
        ],
        updated_at=datetime.now(timezone.utc),
    )
    return SimpleNamespace(
        chat_log=SimpleNamespace(chat_ids=lambda: [CHAT]),
        get_chat=lambda chat_id: chat if chat_id == CHAT else None,
        get_memory_recall=lambda chat_id: recall,
    )


async def test_the_card_names_the_conversation_a_lesson_came_from(history, monkeypatch):
    await _learn(
        history,
        UV,
        sources=f"- {CHAT} turn 4, 2026-12-24: pytest failed\n- gone-chat turn 1, 2026-12-24: x",
    )
    monkeypatch.setattr(memory_routes, "get_database", _db)

    response = await memory_routes.get_learned_lessons(SimpleNamespace(query_params={}))

    [lesson] = json.loads(response.body)["lessons"]
    assert lesson["content"] == UV[2:]
    assert lesson["page"] == PAGE
    assert lesson["sources"] == [
        {
            "chat_id": CHAT,
            "title": "Ship 1.4",
            "turn": 4,
            "date": "2026-12-24",
            "note": "pytest failed",
        }
    ]


@pytest.mark.parametrize(
    ("reply", "used"),
    [("I ran `uv sync` first; the tests pass.", True), ("Good morning!", False)],
)
async def test_a_chat_says_which_memories_it_worked_by(
    history, monkeypatch, reply, used
):
    await _learn(history, UV)
    db = _db(
        [
            {"role": "user", "content": "run the tests"},
            {"role": "assistant", "content": reply},
        ]
    )
    monkeypatch.setattr(memory_routes, "get_database", lambda: db)
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: None)

    response = await memory_routes.get_chat_memory_activity(
        SimpleNamespace(path_params={"chat_id": CHAT})
    )

    [item] = json.loads(response.body)["recalled"]["items"]
    assert item["used"] is used
    assert item["page"] == PAGE
    assert item["lesson"]["content"] == UV[2:]

    # Once the page no longer says it, there is nothing left to show.
    (history.vault / PAGE).write_text(_page(TAG), encoding="utf-8")
    response = await memory_routes.get_chat_memory_activity(
        SimpleNamespace(path_params={"chat_id": CHAT})
    )
    assert json.loads(response.body)["recalled"]["items"] == []


class _Manager:
    """The memory manager, down to what a retraction touches."""

    def __init__(self, tmp_path, vault):
        self.markdown_store = MarkdownMemoryStore(
            base_dir=tmp_path / "mem", notebook_dir=str(vault)
        )
        self.store = SimpleNamespace(list_memories=self._rows)
        self.embedding_gen = None
        self.reindexed = []
        self._core_indexer = SimpleNamespace(reindex_file_now=self._reindex)
        self.rows = []

    async def _rows(self, **kwargs):
        return self.rows

    async def _reindex(self, **kwargs):
        self.reindexed.append(kwargs["filename"])

    async def search_memories(self, **kwargs):
        return []

    async def apply_memory_update(self, **kwargs):
        from suzent.memory.manager import MemoryManager

        return await MemoryManager.apply_memory_update(self, **kwargs)


async def test_withdrawing_takes_it_off_the_page_for_good(
    history, tmp_path, monkeypatch
):
    await _learn(history, UV, TAG)
    manager = _Manager(tmp_path, history.vault)
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: manager)
    wanted = lessons.lesson_id(UV[2:])

    response = await memory_routes.withdraw_lesson(
        SimpleNamespace(path_params={"lesson_id": wanted})
    )

    assert response.status_code == 200
    assert (history.vault / PAGE).read_text(encoding="utf-8") == _page(TAG)
    assert manager.markdown_store.is_rejected(UV[2:])
    assert manager.reindexed == [PAGE]
    [newest, *_] = await history.log()
    assert (newest.author, newest.subject) == ("You", "Withdraw a lesson from releases")
    assert [x.text for x in await lessons.tidy_up_lessons()] == [TAG[2:]]

    again = await memory_routes.withdraw_lesson(
        SimpleNamespace(path_params={"lesson_id": wanted})
    )
    assert again.status_code == 404


async def test_the_week_counts_lessons_filed_straight_to_a_page(
    history, tmp_path, monkeypatch
):
    await _learn(history, UV, TAG)
    manager = _Manager(tmp_path, history.vault)

    def row(content):
        return {
            "id": content,
            "content": content,
            "created_at": datetime.now(timezone.utc),
            "metadata": {"kind": "experience", "tags": []},
        }

    # The first is the logged form of a lesson already on the page.
    manager.rows = [row(UV[2:]), row("Quote paths with spaces in PowerShell")]
    monkeypatch.setattr(memory_routes, "get_memory_manager", lambda: manager)

    response = await memory_routes.get_recent_memory_changes(
        SimpleNamespace(query_params={})
    )

    assert json.loads(response.body)["added"] == {"experience": 3}
