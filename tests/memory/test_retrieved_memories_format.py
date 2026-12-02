from suzent.memory.memory_context import (
    MAX_RETRIEVED_MEMORY_CHARS,
    format_retrieved_memories_section,
)


def test_long_memories_are_capped_so_every_hit_stays_visible() -> None:
    memories = [
        {"content": f"page {i} " + "y" * 20_000, "metadata": {"category": "entity"}}
        for i in range(5)
    ]

    section = format_retrieved_memories_section(memories)

    for i in range(5):
        assert f"[entity] page {i} " in section
    assert section.count("cut from 20007 characters; memory_search") == 5
    assert len(section) < 5 * (MAX_RETRIEVED_MEMORY_CHARS + 100) + 400


def test_short_memories_are_unchanged() -> None:
    section = format_retrieved_memories_section(["prefers dark mode"])

    assert "- prefers dark mode\n" in section
    assert "cut from" not in section
