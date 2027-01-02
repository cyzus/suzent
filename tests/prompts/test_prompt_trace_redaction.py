"""The prompt trace must say what the prompt contained, not what it said.

File logging records DEBUG unconditionally, so a full-text line puts persona,
user.md, MEMORY.md, the project context.md and repository instructions on disk
on every turn. AGENTS.md forbids logging secrets or PII.
"""

from types import SimpleNamespace

import pytest

from suzent.prompts import (
    resolve_full_system_prompt,
    resolve_system_prompt_sections,
)


class _FakeRunner:
    def __init__(self, name, text):
        self.function = SimpleNamespace(__name__=name)
        self._text = text

    async def run(self, ctx):
        return self._text


class _FakeAgent:
    def __init__(self, static, runners):
        self._static = static
        self._runners = runners
        self.functions = []

    def _get_instructions(self, _):
        return self._static, self._runners

    def _get_model(self, _):
        return None

    def instructions(self, fn):
        self.functions.append(fn)
        return fn


@pytest.fixture
def agent():
    return _FakeAgent(
        "STATIC RULES",
        [
            _FakeRunner("inject_memory_context", "SECRET-PERSONA and SECRET-FACTS"),
            _FakeRunner("inject_social_context", "hello"),
        ],
    )


@pytest.mark.asyncio
async def test_sections_carry_names_and_text(agent):
    sections = await resolve_system_prompt_sections(agent, SimpleNamespace())

    assert [name for name, _ in sections] == [
        "static",
        "inject_memory_context",
        "inject_social_context",
    ]


@pytest.mark.asyncio
async def test_full_prompt_still_matches_the_joined_sections(agent):
    sections = await resolve_system_prompt_sections(agent, SimpleNamespace())
    full = await resolve_full_system_prompt(agent, SimpleNamespace())

    assert full == "\n\n".join(text for _, text in sections)


@pytest.mark.asyncio
async def test_a_trace_line_can_be_built_without_any_body_text(agent):
    """The shape the chat processor logs: names and sizes, never content."""
    sections = await resolve_system_prompt_sections(agent, SimpleNamespace())
    line = ", ".join(f"{name}:{len(text)}" for name, text in sections)

    assert "inject_memory_context:31" in line
    assert "SECRET-PERSONA" not in line
    assert "SECRET-FACTS" not in line


def test_no_environment_flag_can_turn_the_full_prompt_back_on():
    """AGENTS.md states the prohibition without qualification, so there is no
    opt-in. A flag would also have to get truthiness right — SUZENT_PROMPT_TRACE
    read as a bare env lookup treated "false" and "0" as enabled."""
    import inspect

    from suzent.core import chat_processor

    source = inspect.getsource(chat_processor)
    trace_block = source[source.index("[SystemPrompt]") - 2000 :]

    assert "SUZENT_PROMPT_TRACE" not in source
    assert "full text" not in trace_block.split("# 8. Stream Response")[0]


def test_the_trace_logs_no_content_derived_digest():
    """A short unsalted hash of the prompt is a verifier for its contents:
    with the other sections predictable, candidate sender names or permission
    feedback can be hashed until one matches."""
    import inspect

    from suzent.core import chat_processor

    source = inspect.getsource(chat_processor)
    block = source[source.index("[SystemPrompt] chat=") - 1500 :][:2000]

    assert "hashlib" not in block
    assert "sha=" not in block


@pytest.mark.asyncio
async def test_resolve_system_prompt_sections_with_real_pydantic_ai_agent():
    """Real pydantic_ai.Agent._get_instructions returns list[SourcedInstruction]."""
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel

    real_agent = Agent(TestModel(), instructions="BASE STATIC INSTRUCTIONS")

    @real_agent.instructions
    def inject_memory_context(ctx) -> str:
        return "DYNAMIC MEMORY"

    @real_agent.instructions
    async def inject_async_section(ctx) -> str:
        return "ASYNC SECTION"

    sections = await resolve_system_prompt_sections(real_agent, SimpleNamespace())

    assert [name for name, _ in sections] == [
        "static",
        "inject_memory_context",
        "inject_async_section",
    ]
    assert [text for _, text in sections] == [
        "BASE STATIC INSTRUCTIONS",
        "DYNAMIC MEMORY",
        "ASYNC SECTION",
    ]
