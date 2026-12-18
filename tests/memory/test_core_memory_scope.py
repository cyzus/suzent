"""Core memory carries state, not procedure.

It is injected on every turn a chat has memory enabled, so anything in it is
paid for continuously. Notebook conventions, ingest and lint runbooks, and
filing policy are procedure — they belong to the `notebook` skill, which is
loaded only when the work actually calls for it.
"""

import re

import pytest

from suzent.memory.memory_context import format_core_memory_section

BLOCKS = {"persona": "p", "user": "u", "facts": "f", "context": "c"}


def _section(sandbox: bool = True, notebook: str | None = "/host/nb") -> str:
    return format_core_memory_section(
        BLOCKS,
        sandbox_enabled=sandbox,
        shared_path="/host/shared",
        mount_notebook=notebook,
    )


@pytest.mark.parametrize("sandbox", [True, False])
def test_core_memory_still_carries_the_blocks(sandbox: bool) -> None:
    """The state itself is the reason this section exists."""
    section = _section(sandbox)

    for value in BLOCKS.values():
        assert value in section


@pytest.mark.parametrize("sandbox", [True, False])
def test_notebook_procedure_is_not_in_the_always_on_prompt(sandbox: bool) -> None:
    section = _section(sandbox).lower()

    for procedure in (
        "index.md",
        "log.md",
        "schema.md",
        "ingest.md",
        "lint.md",
        "globtool",
        "query workflow",
        "durable output",
    ):
        assert procedure not in section, f"{procedure!r} belongs to the notebook skill"


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_fallback_covers_answering_as_well_as_writing(sandbox: bool) -> None:
    """Two different things can go wrong in a vault: a bad answer and a bad
    write. The fallback guarded only the second."""
    section = format_core_memory_section(
        BLOCKS,
        sandbox_enabled=sandbox,
        shared_path="/host/shared",
        mount_notebook="/host/nb",
        notebook_skill_available=False,
    )

    assert "index.md" in section and "cite" in section
    assert "schema.md" in section
    # The capture-policy exception matters here specifically: with no skill,
    # this text is the only thing authorising an automatic capture, and "only
    # when asked" silently disabled them.
    assert "capture policy" in section


@pytest.mark.parametrize("sandbox", [True, False])
def test_it_still_points_at_the_skill(sandbox: bool) -> None:
    """Removing the procedure must not remove the pointer to where it lives."""
    assert "`notebook` skill" in _section(sandbox)


def test_an_unconfigured_notebook_says_so_and_nothing_more() -> None:
    section = _section(sandbox=False, notebook=None)

    assert "No notebook is configured" in section
    assert "`notebook` skill" not in section


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_memory_map_rule_survives(sandbox: bool) -> None:
    """MEMORY.md is a map; an agent that writes facts into it rebuilds the summary
    the map replaced."""
    section = _section(sandbox)

    assert "MEMORY.md" in section
    assert "is a map" in section


@pytest.mark.parametrize("sandbox", [True, False])
def test_core_memory_stays_within_budget(sandbox: bool) -> None:
    """A ceiling so procedure cannot drift back in. Was 3264 chars."""
    assert len(_section(sandbox)) < 2600, len(_section(sandbox))


# --- the pointer has to be reachable ----------------------------------------


@pytest.mark.parametrize("sandbox", [True, False])
def test_without_the_skill_it_points_at_the_vault_instead(sandbox: bool) -> None:
    """Skills are disabled by default, so SkillTool is often not equipped.
    Naming a skill the model cannot load is worse than saying nothing — it looks
    like a route out of the problem and is not one."""
    section = format_core_memory_section(
        BLOCKS,
        sandbox_enabled=sandbox,
        shared_path="/host/shared",
        mount_notebook="/host/nb",
        notebook_skill_available=False,
    )

    assert "`notebook` skill" not in section
    assert "schema.md" in section
    assert "existing page" in section
    # Answering, not just writing. On a fresh install this is the only notebook
    # guidance the model gets, so omitting retrieval loses the query path
    # entirely rather than merely degrading it.
    assert "index.md" in section


@pytest.mark.parametrize("sandbox", [True, False])
def test_the_fallback_stays_short(sandbox: bool) -> None:
    """It is a pointer to the vault's own authority, not the runbook again."""
    section = format_core_memory_section(
        BLOCKS,
        sandbox_enabled=sandbox,
        shared_path="/host/shared",
        mount_notebook="/host/nb",
        notebook_skill_available=False,
    )

    for procedure in ("ingest.md", "lint.md", "log.md", "query workflow"):
        assert procedure not in section.lower()
    assert len(section) < 2600, len(section)


def test_availability_reads_the_runs_own_skill_manager() -> None:
    """A repository-provided skill is discovered into a per-chat manager whose
    skills are enabled by default, so the global singleton can say 'disabled'
    while this run can load it fine."""
    from types import SimpleNamespace

    from suzent.prompts import _notebook_skill_available

    enabled = SimpleNamespace(
        skill_manager=SimpleNamespace(is_skill_enabled=lambda n: True)
    )
    disabled = SimpleNamespace(
        skill_manager=SimpleNamespace(is_skill_enabled=lambda n: False)
    )

    assert _notebook_skill_available(enabled) is True
    assert _notebook_skill_available(disabled) is False


def test_no_skill_manager_is_treated_as_unavailable() -> None:
    from types import SimpleNamespace

    from suzent.prompts import _notebook_skill_available

    assert _notebook_skill_available(SimpleNamespace()) is False
    assert _notebook_skill_available(SimpleNamespace(skill_manager=None)) is False


def test_a_broken_skill_manager_is_treated_as_unavailable() -> None:
    """Pointing at the vault always works; pointing at an absent tool does not."""
    from types import SimpleNamespace

    from suzent.prompts import _notebook_skill_available

    def boom(name: str) -> bool:
        raise RuntimeError("skill state unreadable")

    deps = SimpleNamespace(skill_manager=SimpleNamespace(is_skill_enabled=boom))

    assert _notebook_skill_available(deps) is False


@pytest.mark.asyncio
async def test_toggling_the_skill_invalidates_the_cached_section(tmp_path) -> None:
    """The section is cached on memory-file revisions, so without this in the
    key an existing chat would keep the old wording forever after a toggle."""
    from suzent.memory.manager import MemoryManager
    from suzent.memory.markdown_store import MarkdownMemoryStore

    store = MarkdownMemoryStore(
        base_dir=tmp_path / "memory", notebook_dir=tmp_path / "notebook"
    )
    manager = MemoryManager(store=None, markdown_store=store)

    without = await manager.get_core_memory_context(
        chat_id="c1", user_id="u1", notebook_skill_available=False
    )
    with_skill = await manager.get_core_memory_context(
        chat_id="c1", user_id="u1", notebook_skill_available=True
    )

    assert "schema.md" in without
    assert "`notebook` skill" in with_skill


def test_enabling_a_skill_rebuilds_the_agent() -> None:
    """SkillTool equipment is fixed in create_agent, so skill state has to be
    part of the agent cache key. Otherwise a toggle updates persistence, the
    per-request manager reports the skill as enabled, and the prompt points at
    a tool the cached agent never equipped."""
    from suzent.agent_manager import _TRANSIENT_KEYS

    assert "_skills_enabled" not in _TRANSIENT_KEYS


def test_skill_state_is_recorded_in_the_agent_config() -> None:
    import inspect

    from suzent.core import chat_processor

    source = inspect.getsource(chat_processor.ChatProcessor.process_turn)

    assert "_skills_enabled" in source
    # Through the per-chat manager, not the singleton: toggle_skill persists via
    # a per-chat manager and never reloads the singleton, so the singleton can
    # answer with pre-toggle state for the life of the process.
    # Called directly or handed to asyncio.to_thread.
    assert re.search(r"get_skill_manager_for_chat\s*[(,]", source)
    assert "SkillManager.get_instance()" not in source
