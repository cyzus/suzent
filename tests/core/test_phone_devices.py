import asyncio
import json
from typing import Optional

import httpx
import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.core import phone_alerts, phone_devices, presence
from suzent.mobile.client_api import client_routes
from suzent.mobile.pairing import ClientPermissions, PairingStore
from suzent.routes.mobile_routes import mobile_routes

TOKEN_A = "szp_" + "a" * 43
TOKEN_B = "szp_" + "b" * 43


class FakeSecrets:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get_backend_only(self, key: str) -> Optional[str]:
        return self.values.get(key)

    def set_backend_only(self, key: str, value: str) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)


class Forwarder:
    """Stands in for push.suzent.com."""

    def __init__(self) -> None:
        self.alerts: list[tuple[str, dict]] = []
        self.deleted: list[str] = []
        self.alert_status = 202
        self.delete_status = 204

    def handle(self, request: httpx.Request) -> httpx.Response:
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if request.method == "POST" and request.url.path == "/v1/alerts":
            self.alerts.append((token, json.loads(request.content)))
            return httpx.Response(self.alert_status)
        if request.method == "DELETE" and request.url.path == "/v1/subscriptions/self":
            self.deleted.append(token)
            return httpx.Response(self.delete_status)
        return httpx.Response(404)


def pair(store: PairingStore, name: str = "Phone", **permissions) -> dict:
    invite = store.invite()
    pickup = store.claim(invite["pairing_id"], invite["invitation"], name, "ios")
    store.decide(invite["pairing_id"], ClientPermissions(**permissions))
    return store.collect(invite["pairing_id"], pickup["pickup_secret"])


@pytest.fixture
def secrets_store(monkeypatch: pytest.MonkeyPatch) -> FakeSecrets:
    store = FakeSecrets()
    monkeypatch.setattr(phone_devices, "get_secret_manager", lambda: store)
    monkeypatch.setattr(phone_alerts, "get_secret_manager", lambda: store)
    return store


@pytest.fixture
def pairing(tmp_path, monkeypatch: pytest.MonkeyPatch) -> PairingStore:
    store = PairingStore(tmp_path / "clients.json")
    monkeypatch.setattr(phone_devices, "_pairing", lambda: store)
    return store


@pytest.fixture
def forwarder(monkeypatch: pytest.MonkeyPatch) -> Forwarder:
    fake = Forwarder()
    monkeypatch.setattr(phone_devices, "_transport", httpx.MockTransport(fake.handle))
    return fake


def stored_entries(secrets_store: FakeSecrets) -> dict:
    raw = secrets_store.values.get(phone_devices.DEVICES_KEY)
    return json.loads(raw) if raw else {}


def stored_devices(secrets_store: FakeSecrets) -> dict:
    return {d: e["token"] for d, e in stored_entries(secrets_store).items()}


def queued(secrets_store: FakeSecrets) -> list:
    raw = secrets_store.values.get(phone_devices.REVOCATIONS_KEY)
    return json.loads(raw) if raw else []


def test_subscribe_rejects_anything_but_a_send_token(secrets_store):
    for bad in ("", "szr_" + "a" * 43, "szp_short", "https://evil.example/hook"):
        with pytest.raises(phone_devices.SendTokenError):
            phone_devices.subscribe("dev", bad)
    assert stored_devices(secrets_store) == {}


def test_new_token_replaces_and_queues_the_old_one(secrets_store):
    phone_devices.subscribe("dev", TOKEN_A)
    phone_devices.subscribe("dev", TOKEN_B)
    assert stored_devices(secrets_store) == {"dev": TOKEN_B}
    assert queued(secrets_store) == [TOKEN_A]


def test_recipients_follow_chat_access(secrets_store, pairing):
    everything = pair(pairing, all_chats=True)["device"]["device_id"]
    one_chat = pair(pairing, chat_ids=["chat-1"])["device"]["device_id"]
    phone_devices.subscribe(everything, TOKEN_A)
    phone_devices.subscribe(one_chat, TOKEN_B)

    assert {r.device_id for r in phone_devices.recipients("chat-1")} == {
        everything,
        one_chat,
    }
    assert [r.device_id for r in phone_devices.recipients("chat-2")] == [everything]
    assert [r.device_id for r in phone_devices.recipients(None)] == [everything]
    assert len(phone_devices.recipients(None, any_phone=True)) == 2


def test_recipients_follow_chosen_categories(secrets_store, pairing):
    quiet = pair(pairing, all_chats=True)["device"]["device_id"]
    chatty = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(quiet, TOKEN_A)
    phone_devices.subscribe(chatty, TOKEN_B, ["reply", "inbox"])

    def who(category):
        return {r.device_id for r in phone_devices.recipients("c", category)}

    assert who("attention") == {quiet, chatty}
    assert who("reply") == {chatty}
    assert who("inbox") == {chatty}
    assert stored_entries(secrets_store)[chatty]["events"] == ["inbox", "reply"]


def test_tokens_stored_before_categories_still_load(secrets_store, pairing):
    device = pair(pairing, all_chats=True)["device"]["device_id"]
    secrets_store.values[phone_devices.DEVICES_KEY] = json.dumps({device: TOKEN_A})
    assert [r.send_token for r in phone_devices.recipients("c")] == [TOKEN_A]
    assert phone_devices.recipients("c", "reply") == []


def test_revoked_phone_is_dropped_and_its_subscription_queued(secrets_store, pairing):
    device = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(device, TOKEN_A)
    pairing.revoke(device)

    assert phone_devices.recipients("chat") == []
    assert stored_devices(secrets_store) == {}
    assert queued(secrets_store) == [TOKEN_A]


def test_subscribed_phones_lists_names(secrets_store, pairing):
    device = pair(pairing, "Ada's iPhone", all_chats=True)["device"]["device_id"]
    pair(pairing, "Not subscribed", all_chats=True)
    phone_devices.subscribe(device, TOKEN_A)
    pairing.rename(device, "Work phone")
    assert phone_devices.subscribed_phones() == [
        {"device_id": device, "name": "Work phone", "platform": "ios", "events": []}
    ]


async def test_deliver_all_sends_only_the_notification_id(secrets_store, forwarder):
    recipients = [phone_devices.Recipient("dev", TOKEN_A)]
    assert await phone_devices.deliver_all(recipients, "0" * 24) == 1
    assert forwarder.alerts == [
        (TOKEN_A, {"notification_id": "0" * 24, "kind": "attention"})
    ]


@pytest.mark.parametrize("status", [404, 410])
async def test_gone_subscription_is_forgotten(secrets_store, forwarder, status):
    phone_devices.subscribe("dev", TOKEN_A)
    forwarder.alert_status = status
    sent = await phone_devices.deliver_all(
        [phone_devices.Recipient("dev", TOKEN_A)], "0" * 24
    )
    assert sent == 0
    assert stored_devices(secrets_store) == {}


@pytest.mark.parametrize("status", [429, 502])
async def test_refused_alert_keeps_the_subscription(secrets_store, forwarder, status):
    phone_devices.subscribe("dev", TOKEN_A)
    forwarder.alert_status = status
    await phone_devices.deliver_all([phone_devices.Recipient("dev", TOKEN_A)], "0" * 24)
    assert stored_devices(secrets_store) == {"dev": TOKEN_A}


async def test_revocations_are_retried_until_the_forwarder_answers(
    secrets_store, forwarder
):
    phone_devices.subscribe("dev", TOKEN_A)
    phone_devices.unsubscribe("dev")
    forwarder.delete_status = 503
    await phone_devices.flush_revocations()
    assert queued(secrets_store) == [TOKEN_A]

    forwarder.delete_status = 404
    await phone_devices.flush_revocations()
    assert forwarder.deleted == [TOKEN_A, TOKEN_A]
    assert queued(secrets_store) == []


async def test_waiting_item_alerts_a_subscribed_phone(
    secrets_store, pairing, forwarder, monkeypatch
):
    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0)
    phone_alerts._sent.clear()
    presence.reset()
    device = pair(pairing, chat_ids=["chat-1"])["device"]["device_id"]
    phone_devices.subscribe(device, TOKEN_A)

    phone_alerts.alert("approval", "chat-1", "call-1", lambda: True)
    phone_alerts.alert("approval", "chat-1", "call-1", lambda: True)
    phone_alerts.alert("approval", "chat-2", "call-2", lambda: True)
    await asyncio.gather(*list(phone_alerts._tasks))

    assert len(forwarder.alerts) == 1
    token, body = forwarder.alerts[0]
    assert token == TOKEN_A
    assert body["notification_id"] == phone_alerts.notification_id(
        phone_devices.salt(), "approval", "chat-1\0call-1"
    )
    assert body["kind"] == "approval"
    phone_alerts._sent.clear()


async def test_failed_phone_alert_can_be_retried(
    secrets_store, pairing, forwarder, monkeypatch
):
    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0)
    phone_alerts._sent.clear()
    presence.reset()
    device = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(device, TOKEN_A)
    forwarder.alert_status = 502

    phone_alerts.alert("question", "chat", "surface", lambda: True)
    await asyncio.gather(*list(phone_alerts._tasks))
    forwarder.alert_status = 202
    phone_alerts.alert("question", "chat", "surface", lambda: True)
    await asyncio.gather(*list(phone_alerts._tasks))

    assert len(forwarder.alerts) == 2
    phone_alerts._sent.clear()


@pytest.fixture
def phone_client(secrets_store, pairing, forwarder):
    app = Starlette(routes=[*mobile_routes, *client_routes])
    app.state.mobile_store = pairing
    app.add_middleware(AuthBoundaryMiddleware)
    client = TestClient(app, base_url="https://testserver")
    paired = pair(pairing, all_chats=True)
    client.headers["Authorization"] = f"Bearer {paired['token']}"
    return client, paired["device"]["device_id"]


def test_capabilities_advertise_push_alerts(phone_client):
    client, _ = phone_client
    assert client.get("/mobile/capabilities").json()["push_alerts"] == 2


def test_phone_hands_over_and_withdraws_its_token(phone_client, secrets_store):
    client, device = phone_client
    response = client.put("/mobile/client/push", json={"send_token": TOKEN_A})
    assert response.status_code == 200
    assert stored_devices(secrets_store) == {device: TOKEN_A}

    assert client.delete("/mobile/client/push").json() == {"ok": True}
    assert stored_devices(secrets_store) == {}
    assert queued(secrets_store) == [TOKEN_A]


def test_phone_chooses_categories(phone_client, secrets_store):
    client, device = phone_client
    body = {"send_token": TOKEN_A, "events": ["reply"]}
    assert client.put("/mobile/client/push", json=body).status_code == 200
    assert stored_entries(secrets_store)[device]["events"] == ["reply"]
    body["events"] = ["marketing"]
    assert client.put("/mobile/client/push", json=body).status_code == 400
    assert stored_entries(secrets_store)[device]["events"] == ["reply"]


def test_phone_route_rejects_bad_bodies(phone_client, secrets_store):
    client, _ = phone_client
    assert (
        client.put("/mobile/client/push", json={"send_token": "x"}).status_code == 400
    )
    assert (
        client.put(
            "/mobile/client/push", json={"send_token": TOKEN_A, "url": "https://x"}
        ).status_code
        == 400
    )
    assert stored_devices(secrets_store) == {}


def test_phone_route_needs_a_phone_credential(phone_client):
    client, _ = phone_client
    del client.headers["Authorization"]
    assert (
        client.put("/mobile/client/push", json={"send_token": TOKEN_A}).status_code
        == 401
    )


def test_forgetting_the_pairing_drops_the_token(phone_client, secrets_store):
    client, _ = phone_client
    client.put("/mobile/client/push", json={"send_token": TOKEN_A})
    client.post("/mobile/client/pairing/forget", json={})
    assert stored_devices(secrets_store) == {}


async def _until(condition, timeout: float = 2.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not condition():
        assert asyncio.get_running_loop().time() < deadline
        await asyncio.sleep(0.01)


async def test_removing_the_last_phone_deletes_its_subscription_at_once(
    secrets_store, pairing, forwarder, monkeypatch
):
    monkeypatch.setattr(phone_devices, "_retry", None)
    monkeypatch.setattr(phone_devices, "_flushing", None)
    monkeypatch.setattr(phone_devices, "REVOCATION_RETRY_SECONDS", 0.05)
    phone_devices.bind(lambda: pairing, asyncio.get_running_loop())
    device = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(device, TOKEN_A)
    forwarder.delete_status = 503

    await asyncio.to_thread(phone_devices.unsubscribe, device)
    await _until(lambda: forwarder.deleted == [TOKEN_A])
    assert queued(secrets_store) == [TOKEN_A]

    forwarder.delete_status = 204
    await _until(lambda: queued(secrets_store) == [])
    assert forwarder.deleted == [TOKEN_A, TOKEN_A]
    monkeypatch.setattr(phone_devices, "_loop", None)


async def test_reply_and_inbox_alerts_reach_only_phones_that_chose_them(
    secrets_store, pairing, forwarder
):
    phone_alerts._sent.clear()
    presence.reset()
    quiet = pair(pairing, all_chats=True)["device"]["device_id"]
    chatty = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(quiet, TOKEN_A)
    phone_devices.subscribe(chatty, TOKEN_B, ["reply", "inbox"])

    phone_alerts.reply_ready("chat-1")
    phone_alerts.reply_ready("chat-1")
    phone_alerts.inbox_item(7, None)
    phone_alerts.inbox_item(7, None)
    await asyncio.gather(*list(phone_alerts._tasks))

    kinds = sorted(body["kind"] for token, body in forwarder.alerts)
    assert kinds == ["inbox", "reply", "reply"]
    assert {token for token, _ in forwarder.alerts} == {TOKEN_B}
    replies = {
        b["notification_id"] for _, b in forwarder.alerts if b["kind"] == "reply"
    }
    assert len(replies) == 1
    phone_alerts._sent.clear()


async def test_reply_alert_waits_out_a_chat_on_screen(
    secrets_store, pairing, forwarder, monkeypatch
):
    presence.reset()
    monkeypatch.setattr(presence, "in_view", lambda view: view == "chat-1")
    device = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(device, TOKEN_A, ["reply", "inbox"])

    phone_alerts.reply_ready("chat-1")
    phone_alerts.inbox_item(1, "chat-1")
    await asyncio.gather(*list(phone_alerts._tasks))
    assert forwarder.alerts == []


async def test_inbox_alert_from_another_thread_uses_the_server_loop(
    secrets_store, pairing, forwarder, monkeypatch
):
    phone_alerts._sent.clear()
    presence.reset()
    monkeypatch.setattr(phone_devices, "_loop", asyncio.get_running_loop())
    device = pair(pairing, all_chats=True)["device"]["device_id"]
    phone_devices.subscribe(device, TOKEN_A, ["inbox"])

    await asyncio.to_thread(phone_alerts.inbox_item, 42, None)
    await _until(lambda: len(forwarder.alerts) == 1)
    assert forwarder.alerts[0][1]["kind"] == "inbox"
    phone_alerts._sent.clear()
