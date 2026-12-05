from datetime import datetime, timedelta, timezone

import pytest

from suzent.core import notify_gate, presence
from suzent.core.focal_agent import FOCAL_CHAT_ID, get_or_create_focal_chat
from suzent.database import ChatDatabase


@pytest.fixture
def db(temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch) -> ChatDatabase:
    from suzent.core import focal_agent

    for module in (notify_gate, focal_agent):
        monkeypatch.setattr(module, "get_database", lambda: temp_db)
    presence.reset()
    yield temp_db
    presence.reset()


@pytest.fixture
def enqueued(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    calls: list[dict] = []

    def enqueue(**kwargs):
        calls.append(kwargs)
        return {"message_id": f"msg-{len(calls)}", "status": "pending"}, True

    monkeypatch.setattr("suzent.core.agent_inbox.enqueue_agent_message", enqueue)
    return calls


def _go_away() -> datetime:
    left = datetime.now(timezone.utc) - presence.AWAY_AFTER - timedelta(minutes=1)
    presence.record_activity(now=left)
    return left


def test_nobody_seen_yet_counts_as_present() -> None:
    presence.reset()
    assert not presence.is_away()


def test_notifications_go_out_while_the_user_is_here(db) -> None:
    presence.record_activity()
    notify_gate.notify(source="cron", title="Digest", result="Done")

    assert [n.title for n in db.drain_background_notifications()] == ["Digest"]


def test_regents_messages_stay_quiet_while_regent_is_on_screen(db) -> None:
    presence.record_activity(chat_in_view=FOCAL_CHAT_ID)
    notify_gate.notify(source="focal", title="Regent", result="All done")
    presence.record_activity(chat_in_view="other-chat")
    notify_gate.notify(source="focal", title="Regent", result="One more")

    assert [n.result for n in db.drain_background_notifications()] == ["One more"]


def test_away_holds_everything_and_coming_back_sends_one_catch_up(db, enqueued) -> None:
    get_or_create_focal_chat()
    _go_away()
    notify_gate.notify(source="cron", title="Backup", result="Finished")
    notify_gate.notify(source="focal", title="Regent", result="Deploy chat failed")

    assert db.drain_background_notifications() == []

    presence.record_activity()

    assert len(enqueued) == 1
    assert enqueued[0]["target_chat_id"] == FOCAL_CHAT_ID
    assert enqueued[0]["kind"] == "catch_up_notification"
    assert "Deploy chat failed" in enqueued[0]["content"]
    assert "Needs you / Done / Failed / Still working" in enqueued[0]["content"]
    assert db.list_held_notifications() == []
    assert db.drain_background_notifications() == []


def test_without_regent_the_catch_up_is_one_plain_notification(db, enqueued) -> None:
    _go_away()
    notify_gate.notify(source="cron", title="Backup", result="Finished")
    notify_gate.notify(source="cron", title="Sync", result="Finished")

    presence.record_activity()

    [note] = db.drain_background_notifications()
    assert note.title == "While you were away · 2"
    assert enqueued == []


def test_a_burst_of_outside_notifications_becomes_one_regent_digest(
    db, enqueued
) -> None:
    get_or_create_focal_chat()
    presence.record_activity()
    for name in ("Newsletter", "GitHub", "Invoice"):
        notify_gate.notify(source="mailbox", title=name, result=f"{name} arrived")

    assert db.drain_background_notifications() == []
    assert notify_gate.release_due_notifications(datetime.now()) == 0

    later = datetime.now() + notify_gate.BATCH_WINDOW + timedelta(seconds=1)
    assert notify_gate.release_due_notifications(later) == 3

    assert [call["kind"] for call in enqueued] == ["notification_digest"]
    assert "Invoice arrived" in enqueued[0]["content"]
    assert db.drain_background_notifications() == []


def test_a_lone_outside_notification_goes_out_as_it_is(db, enqueued) -> None:
    get_or_create_focal_chat()
    presence.record_activity()
    notify_gate.notify(source="mailbox", title="GitHub", result="PR merged")

    later = datetime.now() + notify_gate.BATCH_WINDOW + timedelta(seconds=1)
    notify_gate.release_due_notifications(later)

    assert [n.title for n in db.drain_background_notifications()] == ["GitHub"]
    assert enqueued == []


def test_notifications_held_across_a_restart_come_back_on_first_activity(
    db, enqueued
) -> None:
    get_or_create_focal_chat()
    db.create_background_notification(
        source="cron",
        title="Backup",
        result="Finished",
        held_until=notify_gate.HELD_UNTIL_RETURN,
    )
    presence.reset()

    presence.record_activity()

    assert [call["kind"] for call in enqueued] == ["catch_up_notification"]
    assert db.list_held_notifications() == []


def test_leaving_regent_for_a_page_with_no_chat_ends_its_quiet(db) -> None:
    presence.record_activity(chat_in_view=FOCAL_CHAT_ID)
    presence.record_activity(chat_in_view=None)
    notify_gate.notify(source="focal", title="Regent", result="Done")
    presence.record_activity()

    assert not presence.chat_in_view(FOCAL_CHAT_ID)
    assert [n.result for n in db.drain_background_notifications()] == ["Done"]


def test_a_burst_spread_over_minutes_closes_as_one_batch(db, enqueued) -> None:
    get_or_create_focal_chat()
    presence.record_activity()
    notify_gate.notify(source="mailbox", title="First", result="a")
    first_due = db.list_held_notifications()[0].held_until
    db.create_background_notification(
        source="mailbox",
        title="Second",
        result="b",
        held_until=first_due + timedelta(minutes=5),
    )

    assert notify_gate.release_due_notifications(first_due + timedelta(seconds=1)) == 2
    assert [call["kind"] for call in enqueued] == ["notification_digest"]
