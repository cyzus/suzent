import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.channels.base import UnifiedMessage
from suzent.channels.bot_setup import BotSetup, BotSetupClient, BotSetupError
from suzent.channels.claims import claims
from suzent.core.social_brain import SocialBrain
from suzent.routes import bot_setup_routes, config_routes


@pytest.fixture
def config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("suzent.config.paths.USER_CONFIG_DIR", tmp_path)
    path = tmp_path / "social.json"
    path.write_text(json.dumps({"telegram": {"enabled": True, "token": "saved"}}))
    return path


@pytest.fixture
def client(config_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def telegram(self: BotSetupClient, token: str) -> BotSetup:
        if token == "bad":
            raise BotSetupError("invalid_token")
        return BotSetup("@my_bot", "https://t.me/my_bot", credential=("token", token))

    monkeypatch.setattr(BotSetupClient, "telegram", telegram)
    app = Starlette(
        routes=[
            Route("/setup/claims/{claim_id}", bot_setup_routes.get_claim),
            Route("/setup/{platform}", bot_setup_routes.set_up_bot, methods=["POST"]),
            Route("/social", config_routes.save_social_config, methods=["POST"]),
        ]
    )
    app.state.reload = AsyncMock()
    monkeypatch.setattr(bot_setup_routes, "_apply_social_config", app.state.reload)
    monkeypatch.setattr(config_routes, "_apply_social_config", app.state.reload)
    return TestClient(app)


def _connect(client: TestClient, token: str) -> SocialBrain:
    channel = SimpleNamespace(is_connected=True, config={"token": token})
    manager = AsyncMock()
    manager.channels = {"telegram": channel}
    client.app.state.social_brain = SocialBrain(manager, {"telegram": []})
    return client.app.state.social_brain


def _message(text: str, *, direct: bool = True) -> UnifiedMessage:
    return UnifiedMessage(
        id="1",
        content=text,
        sender_id="7",
        sender_name="Me",
        platform="telegram",
        is_direct=direct,
    )


async def test_start_button_allows_the_person_who_scanned(client, config_path) -> None:
    setup = client.post("/setup/telegram", json={"token": "new"}).json()
    claim = setup["claim"]
    assert setup["link"] == f"https://t.me/my_bot?start={claim['code']}"

    def status() -> dict:
        return client.get(f"/setup/claims/{claim['id']}").json()

    _connect(client, "old")
    assert status() == {"status": "connecting"}
    brain = _connect(client, "new")
    assert status() == {"status": "waiting"}

    await brain._route_message(_message(f"/start {claim['code']}", direct=False))
    await brain._route_message(_message("/start WRONGCODE2"))
    assert status() == {"status": "waiting"}

    await brain._route_message(_message(f"/start {claim['code']}"))
    assert status() == {"status": "claimed", "user_id": "7"}
    assert brain._is_authorized(_message("hi"))
    assert json.loads(config_path.read_text())["telegram"]["allowed_users"] == ["7"]


async def test_a_code_works_once_and_only_for_its_bot(client) -> None:
    claim = claims.create("telegram", ("token", "new"))
    other_platform = _message(claim.code)
    other_platform.platform = "slack"
    assert not _connect(client, "new")._redeem_claim(other_platform)
    assert not _connect(client, "old")._redeem_claim(_message(claim.code))

    brain = _connect(client, "new")
    assert brain._redeem_claim(_message(f" {claim.code.lower()} "))
    assert not brain._redeem_claim(_message(claim.code))
    assert claim.user_id == "7"


def test_expired_code_is_refused(client) -> None:
    claim = claims.create("slack", ("bot_token", "x"))
    claim.expires_at = 0
    assert claims.find("slack", claim.code) is None
    assert client.get(f"/setup/claims/{claim.id}").json() == {"status": "expired"}


def test_masked_token_uses_the_saved_one_and_reconnects_it(client) -> None:
    body = client.post("/setup/telegram", json={"token": "********"}).json()
    assert claims.get(body["claim"]["id"]).credential == ("token", "saved")
    client.app.state.reload.assert_called_once()


def test_connected_or_unsaved_tokens_are_not_reconnected(client) -> None:
    client.post("/setup/telegram", json={"token": "new"})
    _connect(client, "saved")
    client.post("/setup/telegram", json={"token": "saved"})
    client.app.state.reload.assert_not_called()


@pytest.mark.parametrize(
    ("platform", "body", "code"),
    [
        ("telegram", {"token": "bad"}, "invalid_token"),
        ("telegram", {}, "missing_token"),
        ("wechat", {}, "unknown_platform"),
        ("telegram", [], "invalid_request"),
    ],
)
def test_refusals_name_the_reason(client, platform, body, code) -> None:
    response = client.post(f"/setup/{platform}", json=body)
    assert response.status_code == 400
    assert response.json() == {"error": code}


def test_saving_unchanged_settings_keeps_the_chat_apps_running(client) -> None:
    same = {"telegram": {"enabled": True, "token": "********"}}
    assert client.post("/social", json={"config": same}).json() == {"success": True}
    client.app.state.reload.assert_not_called()
    changed = {"telegram": {"enabled": True, "allowed_users": ["7"]}}
    client.post("/social", json={"config": changed})
    client.app.state.reload.assert_called_once()
