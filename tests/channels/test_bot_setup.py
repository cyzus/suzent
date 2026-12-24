import json
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from suzent.channels.bot_setup import (
    DISCORD_MESSAGE_CONTENT_LIMITED,
    BotSetupClient,
    BotSetupError,
)

type Handler = Callable[[httpx.Request], httpx.Response]


def _client(handler: Handler) -> BotSetupClient:
    return BotSetupClient(httpx.MockTransport(handler))


async def test_telegram_links_to_the_bot() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/bot1:abc/getMe"
        return httpx.Response(200, json={"ok": True, "result": {"username": "my_bot"}})

    setup = await _client(handle).telegram("1:abc")
    assert (setup.bot_name, setup.link) == ("@my_bot", "https://t.me/my_bot")
    assert "1:abc" not in repr(setup)


async def test_telegram_network_error_does_not_carry_the_token() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed {request.url}")

    with pytest.raises(BotSetupError) as caught:
        await _client(handle).telegram("1:abc")
    assert caught.value.code == "unreachable"
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("token", ["1:abc\n2", "令牌"])
async def test_token_that_cannot_be_sent_is_invalid(token: str) -> None:
    client = _client(lambda request: httpx.Response(401, json={}))
    with pytest.raises(BotSetupError, match="invalid_token"):
        await client.telegram(token)
    with pytest.raises(BotSetupError, match="invalid_token"):
        await client.discord(token)


def _discord(app: dict, patches: list[dict], patch_status: int = 200) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bot token"
        if request.method == "PATCH":
            patches.append(json.loads(request.content))
            return httpx.Response(patch_status, json={})
        return httpx.Response(200, json=app)

    return handle


async def test_discord_turns_on_message_content_and_finds_the_owner() -> None:
    patches: list[dict] = []
    app = {"id": "42", "name": "Suzent", "flags": 1 << 13, "owner": {"id": "7"}}
    setup = await _client(_discord(app, patches)).discord("token")

    assert patches == [{"flags": 1 << 13 | DISCORD_MESSAGE_CONTENT_LIMITED}]
    assert setup.owner_id == "7"
    assert setup.reads_messages
    query = parse_qs(urlsplit(setup.link).query)
    assert query == {
        "client_id": ["42"],
        "scope": ["bot"],
        "permissions": [str(64 + 1024 + 2048 + 32768 + 65536)],
    }


async def test_discord_leaves_an_enabled_intent_and_uses_the_team_owner() -> None:
    patches: list[dict] = []
    app = {
        "id": "42",
        "flags": DISCORD_MESSAGE_CONTENT_LIMITED,
        "owner": {"id": "team-user"},
        "team": {"owner_user_id": "8"},
    }
    setup = await _client(_discord(app, patches)).discord("token")
    assert patches == []
    assert setup.owner_id == "8"


async def test_discord_reports_a_refused_intent() -> None:
    setup = await _client(_discord({"id": "42"}, [], 403)).discord("token")
    assert not setup.reads_messages


def _slack(**answers: dict) -> Handler:
    def handle(request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[1].replace(".", "_")
        return httpx.Response(200, json=answers.get(method, {"ok": False}))

    return handle


AUTH = {"ok": True, "team_id": "T1", "user_id": "U1", "user": "suzent", "bot_id": "B1"}


async def test_slack_links_to_the_app() -> None:
    client = _client(
        _slack(
            auth_test=AUTH,
            apps_connections_open={"ok": True, "url": "wss://x"},
            bots_info={"ok": True, "bot": {"app_id": "A1"}},
        )
    )
    setup = await client.slack("xoxb", "xapp")
    assert setup.link == "https://slack.com/app_redirect?team=T1&app=A1"
    assert setup.bot_name == "@suzent"


@pytest.mark.parametrize(
    ("answers", "code"),
    [
        ({}, "invalid_bot_token"),
        ({"auth_test": {**AUTH, "bot_id": None}}, "invalid_bot_token"),
        ({"auth_test": AUTH}, "invalid_app_token"),
    ],
)
async def test_slack_names_the_token_it_refused(answers: dict, code: str) -> None:
    with pytest.raises(BotSetupError, match=code):
        await _client(_slack(**answers)).slack("xoxb", "xapp")
