import asyncio
import json
from typing import Optional

import httpx
import pytest

from suzent.core import phone_alerts, presence
from suzent.core.phone_alerts import PushTarget, PushTargetUpdate


class FakeSecrets:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get_backend_only(self, key: str) -> Optional[str]:
        return self.values.get(key)

    def set_backend_only(self, key: str, value: str) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)


@pytest.fixture
def secrets_store(monkeypatch: pytest.MonkeyPatch) -> FakeSecrets:
    store = FakeSecrets()
    monkeypatch.setattr(phone_alerts, "get_secret_manager", lambda: store)
    return store


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    async def fake_deliver(target: PushTarget, nid: str) -> None:
        requests.append(phone_alerts.build_request(target, nid))

    monkeypatch.setattr(phone_alerts, "deliver", fake_deliver)
    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0)
    phone_alerts._sent.clear()
    presence.reset()
    yield requests
    phone_alerts._sent.clear()


def ntfy_target(**overrides) -> PushTarget:
    return PushTarget(
        kind="ntfy", server="https://ntfy.sh/", topic="suzent-x7k", **overrides
    )


async def _drain() -> None:
    await asyncio.gather(*list(phone_alerts._tasks))


def test_target_needs_topic_for_ntfy_and_bark():
    with pytest.raises(ValueError):
        PushTarget(kind="ntfy", server="https://ntfy.sh")
    with pytest.raises(ValueError):
        PushTarget(kind="bark", server="https://api.day.app", topic="  ")
    assert PushTarget(kind="webhook", server="https://example.com/hook").topic == ""


def test_target_rejects_non_http_server():
    with pytest.raises(ValueError):
        PushTarget(kind="webhook", server="file:///etc/passwd")


def test_ntfy_request_carries_only_generic_text():
    target = ntfy_target(token="tk_secret")
    request = phone_alerts.build_request(target, "nid")
    assert str(request.url) == "https://ntfy.sh/suzent-x7k"
    assert request.headers["Authorization"] == "Bearer tk_secret"
    assert request.headers["Title"] == "Suzent"
    assert request.content.decode() == phone_alerts.ALERT_TEXT["en"][1]


def test_bark_request_uses_device_key_and_language():
    target = PushTarget(
        kind="bark", server="https://api.day.app", topic="KEY123", language="zh"
    )
    request = phone_alerts.build_request(target, "nid")
    body = json.loads(request.content)
    assert str(request.url) == "https://api.day.app/push"
    assert body["device_key"] == "KEY123"
    assert body["body"] == phone_alerts.ALERT_TEXT["zh"][1]


def test_webhook_request_carries_hint_and_id_only():
    target = PushTarget(kind="webhook", server="https://example.com/hook")
    body = json.loads(phone_alerts.build_request(target, "nid123").content)
    assert body["desktop_hint"] == target.desktop_hint
    assert body["notification_id"] == "nid123"
    assert set(body) == {"type", "desktop_hint", "notification_id", "title", "body"}


def test_notification_id_is_stable_and_opaque():
    first = phone_alerts.notification_id("hint", "approval", "call_1")
    assert first == phone_alerts.notification_id("hint", "approval", "call_1")
    assert first != phone_alerts.notification_id("hint", "question", "call_1")
    assert "call_1" not in first


def test_save_keeps_hint_and_blank_token(secrets_store: FakeSecrets):
    first = phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="a", token="tk")
    )
    second = phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="b")
    )
    assert second.desktop_hint == first.desktop_hint
    assert second.token == "tk"
    assert phone_alerts.load_target() == second
    view = phone_alerts.public_view(second)
    assert "tk" not in json.dumps(view)
    phone_alerts.clear_target()
    assert phone_alerts.load_target() is None


async def test_alert_sends_once_per_item(secrets_store, sent):
    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    await _drain()
    assert len(sent) == 1


async def test_alert_skips_answered_item(secrets_store, sent):
    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    phone_alerts.alert("approval", "chat1", "call_1", lambda: False)
    await _drain()
    assert sent == []


async def test_alert_skips_chat_on_screen(secrets_store, sent):
    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    presence.record_view("chat1")
    phone_alerts.alert("question", "chat1", "surface", lambda: True)
    await _drain()
    assert sent == []


async def test_alert_does_nothing_when_not_set_up(secrets_store, sent):
    phone_alerts.alert("question", "chat1", "surface", lambda: True)
    await _drain()
    assert sent == []


async def test_failed_alert_can_be_retried(secrets_store, monkeypatch):
    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0)
    phone_alerts._sent.clear()
    presence.reset()
    attempts: list[str] = []

    async def flaky(target: PushTarget, nid: str) -> None:
        attempts.append(nid)
        if len(attempts) == 1:
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(phone_alerts, "deliver", flaky)
    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    await _drain()
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    await _drain()
    assert len(attempts) == 2
    phone_alerts._sent.clear()


async def test_open_question_triggers_alert(secrets_store, sent):
    from suzent.a2ui import pending

    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    future = pending.create("chat_q", "surface_q")
    await _drain()
    assert len(sent) == 1
    pending.cancel("chat_q", "surface_q")
    assert future.cancelled()


async def test_answered_question_sends_nothing(secrets_store, sent, monkeypatch):
    from suzent.a2ui import pending

    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0.01)
    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    pending.create("chat_a", "surface_a")
    pending.resolve("chat_a", "surface_a", {"ok": True})
    await _drain()
    assert sent == []


async def test_same_question_in_two_chats_alerts_for_both(secrets_store, sent):
    from suzent.a2ui import pending

    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    pending.create("chat_1", "which-branch")
    pending.create("chat_2", "which-branch")
    await _drain()
    assert len(sent) == 2
    pending.cancel("chat_1", "which-branch")
    pending.cancel("chat_2", "which-branch")


async def test_a_question_asked_again_alerts_again(secrets_store, sent):
    from suzent.a2ui import pending

    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic="t")
    )
    pending.create("chat_1", "which-branch")
    await _drain()
    pending.cancel("chat_1", "which-branch")
    pending.create("chat_1", "which-branch")
    await _drain()
    assert len(sent) == 2
    pending.cancel("chat_1", "which-branch")


async def test_failure_log_leaves_out_the_secret_url(
    secrets_store, monkeypatch, caplog
):
    from suzent.logger import get_logger

    loguru_logger = get_logger(__name__)

    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0)
    phone_alerts._sent.clear()
    presence.reset()
    secret = "my-secret-topic-9f2"

    async def refused(target: PushTarget, nid: str) -> None:
        request = phone_alerts.build_request(target, nid)
        raise httpx.HTTPStatusError(
            "Client error '403 Forbidden' for url " + str(request.url),
            request=request,
            response=httpx.Response(403, request=request),
        )

    monkeypatch.setattr(phone_alerts, "deliver", refused)
    phone_alerts.save_target(
        PushTargetUpdate(kind="ntfy", server="https://ntfy.sh", topic=secret)
    )
    messages: list[str] = []
    sink = loguru_logger.add(lambda m: messages.append(str(m)), level="WARNING")
    try:
        phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
        await _drain()
    finally:
        loguru_logger.remove(sink)
    assert any("HTTP 403" in m for m in messages)
    assert not any(secret in m for m in messages)
    phone_alerts._sent.clear()
