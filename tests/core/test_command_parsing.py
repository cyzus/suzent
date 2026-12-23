from collections.abc import Iterator

import json
from types import SimpleNamespace

import pytest
import typer

from suzent.core.commands import CommandContext, dispatch
from suzent.core.commands import base
from suzent.routes.commands_routes import get_commands


@pytest.fixture
def note_command() -> Iterator[list[list[str]]]:
    """A free-text command that records the words it was given."""
    seen: list[list[str]] = []

    @base.register_command(["/testnote"], free_text=True)
    def _note(ctx: typer.Context, words: list[str] = typer.Argument(None)):
        async def _impl() -> str:
            seen.append(list(words or []))
            return "noted"

        return _impl

    yield seen
    base.unregister_plugin_command("/testnote")


def _context(surface: str = "frontend") -> CommandContext:
    return CommandContext(chat_id="missing-chat", user_id="user", surface=surface)


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("/testnote don't stop", ["don't", "stop"]),
        ("/testnote don't stop if it can't", ["don't", "stop", "if", "it", "can't"]),
        ('/testnote say "hi"', ["say", '"hi"']),
        ("/testnote --fast path only", ["--fast", "path", "only"]),
        ("/testnote -- keep decisions", ["keep", "decisions"]),
        ("/TestNote", []),
    ],
)
async def test_free_text_is_kept_as_typed(
    note_command: list[list[str]], message: str, words: list[str]
) -> None:
    assert await dispatch(_context(), message) == "noted"
    assert note_command == [words]


@pytest.mark.parametrize("command", ["/goal", "/subgoal", "/compact", "/skill"])
async def test_commands_that_take_prose_accept_an_apostrophe(command: str) -> None:
    reply = await dispatch(_context(), f"{command} don't stop")
    assert reply is not None
    assert "quotation mark" not in reply
    assert "Usage error" not in reply


@pytest.mark.parametrize(
    "message",
    [
        "/status of the build?",
        "/status what's up",
        "/help me write a letter",
        "/clear the table for me",
        "/fork this repo",
        "/model is slow, why?",
    ],
)
async def test_a_sentence_starting_with_a_command_goes_to_the_agent(
    message: str,
) -> None:
    assert await dispatch(_context(), message) is None


async def test_command_help_is_still_answered() -> None:
    assert "Usage" in (await dispatch(_context(), "/status --help") or "")
    assert "Usage" in (await dispatch(_context(), "/goal --help") or "")


async def test_node_is_not_a_desktop_command() -> None:
    assert await dispatch(_context(), "/node") is None
    assert "Usage error" in (await dispatch(_context("cli"), "/node") or "")


async def test_shell_style_arguments_still_report_an_open_quote() -> None:
    reply = await dispatch(_context("cli"), "/node invoke phone 'open")
    assert reply == "Error: Unclosed quotation mark in command."


async def test_the_menu_says_which_commands_take_no_text() -> None:
    response = await get_commands(SimpleNamespace(query_params={"surface": "frontend"}))
    limits = {c["name"]: c["max_words"] for c in json.loads(response.body)}
    assert limits["clear"] == 0
    assert limits["goal"] is None
