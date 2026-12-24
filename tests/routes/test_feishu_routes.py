import time

import httpx
import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.channels.feishu_registration import (
    FeishuAppCredentials,
    FeishuRegistration,
    FeishuRegistrationClient,
    FeishuRegistrationError,
    RegistrationStatus,
)
from suzent.routes import feishu_routes


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def start(self: FeishuRegistrationClient) -> FeishuRegistration:
        return FeishuRegistration("device", "https://qr.test", time.time() + 600)

    monkeypatch.setattr(FeishuRegistrationClient, "start", start)
    monkeypatch.setattr(feishu_routes, "_sessions", {})
    return TestClient(
        Starlette(
            routes=[
                Route("/login", feishu_routes.start_feishu_login, methods=["POST"]),
                Route("/login/{session_id}", feishu_routes.poll_feishu_login),
            ]
        )
    )


def _poll_with(monkeypatch: pytest.MonkeyPatch, outcome) -> None:
    async def poll(self, registration: FeishuRegistration) -> None:
        if isinstance(outcome, Exception):
            raise outcome
        registration.status = RegistrationStatus.CONFIRMED
        registration.credentials = outcome

    monkeypatch.setattr(FeishuRegistrationClient, "poll", poll)


def test_confirmed_scan_can_be_read_again(client, monkeypatch) -> None:
    started = client.post("/login").json()
    assert started["status"] == "pending"
    assert "app_secret" not in started and "device" not in started.values()

    _poll_with(monkeypatch, FeishuAppCredentials("cli_1", "secret", open_id="ou_1"))
    for _ in range(2):
        body = client.get(f"/login/{started['session_id']}").json()
        assert body["status"] == "confirmed"
        assert (body["app_id"], body["app_secret"]) == ("cli_1", "secret")
        assert body["authorized_user_id"] == "ou_1"


def test_network_failure_keeps_the_code_usable(client, monkeypatch) -> None:
    session_id = client.post("/login").json()["session_id"]
    _poll_with(monkeypatch, httpx.ConnectError("offline"))
    response = client.get(f"/login/{session_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "pending"


def test_refusal_ends_the_session(client, monkeypatch) -> None:
    session_id = client.post("/login").json()["session_id"]
    _poll_with(monkeypatch, FeishuRegistrationError("nope"))
    assert client.get(f"/login/{session_id}").status_code == 502
    assert client.get(f"/login/{session_id}").status_code == 404
