import asyncio

import pytest

from suzent.core import phone_alerts, phone_devices, presence

PHONE = phone_devices.Recipient(device_id="phone-1", send_token="szp_" + "a" * 43)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Alert ids delivered to one phone that has alerts on."""
    delivered: list[str] = []

    async def fake_deliver_all(phones, nid: str, kind: str = "attention") -> int:
        delivered.extend(nid for _ in phones)
        return len(phones)

    monkeypatch.setattr(phone_devices, "recipients", lambda *a, **k: [PHONE])
    monkeypatch.setattr(phone_devices, "salt", lambda: "salt")
    monkeypatch.setattr(phone_devices, "deliver_all", fake_deliver_all)
    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0)
    phone_alerts._sent.clear()
    presence.reset()
    yield delivered
    phone_alerts._sent.clear()


async def _drain() -> None:
    await asyncio.gather(*list(phone_alerts._tasks))


def test_notification_id_is_stable_and_opaque():
    first = phone_alerts.notification_id("hint", "approval", "call_1")
    assert first == phone_alerts.notification_id("hint", "approval", "call_1")
    assert first != phone_alerts.notification_id("hint", "question", "call_1")
    assert "call_1" not in first


async def test_alert_sends_once_per_item(sent):
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    await _drain()
    assert len(sent) == 1


async def test_alert_skips_answered_item(sent):
    phone_alerts.alert("approval", "chat1", "call_1", lambda: False)
    await _drain()
    assert sent == []


async def test_alert_skips_chat_on_screen(sent):
    presence.record_view("chat1")
    phone_alerts.alert("question", "chat1", "surface", lambda: True)
    await _drain()
    assert sent == []


async def test_alert_does_nothing_without_phones(sent, monkeypatch):
    monkeypatch.setattr(phone_devices, "recipients", lambda *a, **k: [])
    phone_alerts.alert("question", "chat1", "surface", lambda: True)
    await _drain()
    assert sent == []


async def test_failed_alert_can_be_retried(sent, monkeypatch):
    attempts: list[str] = []

    async def flaky(phones, nid: str, kind: str = "attention") -> int:
        attempts.append(nid)
        return 0 if len(attempts) == 1 else len(phones)

    monkeypatch.setattr(phone_devices, "deliver_all", flaky)
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    await _drain()
    phone_alerts.alert("approval", "chat1", "call_1", lambda: True)
    await _drain()
    assert len(attempts) == 2


async def test_open_question_triggers_alert(sent):
    from suzent.a2ui import pending

    future = pending.create("chat_q", "surface_q")
    await _drain()
    assert len(sent) == 1
    pending.cancel("chat_q", "surface_q")
    assert future.cancelled()


async def test_answered_question_sends_nothing(sent, monkeypatch):
    from suzent.a2ui import pending

    monkeypatch.setattr(phone_alerts, "GRACE_SECONDS", 0.01)
    pending.create("chat_a", "surface_a")
    pending.resolve("chat_a", "surface_a", {"ok": True})
    await _drain()
    assert sent == []


async def test_same_question_in_two_chats_alerts_for_both(sent):
    from suzent.a2ui import pending

    pending.create("chat_1", "which-branch")
    pending.create("chat_2", "which-branch")
    await _drain()
    assert len(sent) == 2
    pending.cancel("chat_1", "which-branch")
    pending.cancel("chat_2", "which-branch")


async def test_a_question_asked_again_alerts_again(sent):
    from suzent.a2ui import pending

    pending.create("chat_1", "which-branch")
    await _drain()
    pending.cancel("chat_1", "which-branch")
    pending.create("chat_1", "which-branch")
    await _drain()
    assert len(sent) == 2
    pending.cancel("chat_1", "which-branch")
