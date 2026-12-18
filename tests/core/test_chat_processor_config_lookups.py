"""Turn-time checks that need only a chat's config must not load the whole chat.

A full ``get_chat`` projects the history from the chat log and serializes the
agent state. These checks run on the event loop several times a turn, so on a
long chat they stalled every request (issue #1087).
"""

from typing import Any, Optional

import pytest

from suzent.core import chat_processor
from suzent.core.chat_processor import ChatProcessor


class _ConfigOnlyDatabase:
    def __init__(self, configs: dict[str, dict[str, Any]], titles: dict[str, str]):
        self.configs = configs
        self.titles = titles

    def get_chat(self, *_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("loaded the whole chat for a config lookup")

    def get_chat_config(self, chat_id: str) -> Optional[dict[str, Any]]:
        return self.configs.get(chat_id)

    def get_chat_titles(self, chat_ids: list[str]) -> dict[str, str]:
        return {cid: self.titles[cid] for cid in chat_ids if cid in self.titles}


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> _ConfigOnlyDatabase:
    db = _ConfigOnlyDatabase(
        configs={
            "user": {"platform": "desktop"},
            "dream": {"platform": "dream"},
            "subagent": {"platform": "subagent"},
            "wakeup": {"platform": "subagent_wakeup"},
            "bare": {},
        },
        titles={"user": "Paper review"},
    )
    monkeypatch.setattr(chat_processor, "get_database", lambda: db)
    return db


@pytest.mark.parametrize(
    ("chat_id", "system", "subagent"),
    [
        ("user", False, False),
        ("dream", True, False),
        ("subagent", True, True),
        ("wakeup", True, False),
        ("bare", False, False),
        ("missing", False, False),
    ],
)
def test_platform_checks_read_only_the_config(
    database: _ConfigOnlyDatabase, chat_id: str, system: bool, subagent: bool
) -> None:
    processor = ChatProcessor()

    assert processor._is_system_chat(chat_id) is system
    assert processor._is_subagent_chat(chat_id) is subagent


async def test_vault_commit_names_the_chat_from_its_title_alone(
    database: _ConfigOnlyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    commits: list[tuple[str, dict[str, str]]] = []

    class _History:
        async def commit(self, message: str, trailers: dict[str, str]) -> None:
            commits.append((message, trailers))

    from suzent.memory import vault_history

    monkeypatch.setattr(vault_history, "get_history", lambda: _History())

    await ChatProcessor._commit_vault_changes("user")
    await ChatProcessor._commit_vault_changes("missing")

    assert commits == [
        ("Chat: Paper review", {"Chat": "user"}),
        ("Chat", {"Chat": "missing"}),
    ]
