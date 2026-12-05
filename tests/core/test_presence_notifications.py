from datetime import datetime, timedelta, timezone

import pytest

from suzent.core import notify_gate, presence
from suzent.database import ChatDatabase


@pytest.fixture(autouse=True)
def _fresh_presence():
    presence.reset()
    yield
    presence.reset()


def _notify(db: ChatDatabase, **kwargs):
    return notify_gate.notify(source="cron", title="Done", result="ok", db=db, **kwargs)


def test_every_notification_goes_out_on_its_own(temp_db: ChatDatabase) -> None:
    _notify(temp_db, chat_id="a")
    _notify(temp_db, chat_id="b")
    _notify(temp_db)

    assert len(temp_db.drain_background_notifications()) == 3


def test_no_notification_for_the_chat_on_screen(temp_db: ChatDatabase) -> None:
    presence.record_view("a")

    assert _notify(temp_db, chat_id="a") is None
    _notify(temp_db, chat_id="b")

    [note] = temp_db.drain_background_notifications()
    assert note.chat_id == "b"


def test_no_mailbox_notification_while_the_mailbox_is_open(
    temp_db: ChatDatabase,
) -> None:
    presence.record_view(presence.MAILBOX_VIEW)

    notify_gate.notify(source="mailbox", title="New", result="x", db=temp_db)
    _notify(temp_db)

    [note] = temp_db.drain_background_notifications()
    assert note.source == "cron"


def test_a_view_the_desktop_stopped_reporting_no_longer_counts() -> None:
    then = datetime.now(timezone.utc)
    presence.record_view("a", now=then)

    assert presence.in_view("a", now=then + timedelta(seconds=30))
    assert not presence.in_view("a", now=then + presence.IN_VIEW_FOR)
    presence.record_view(None)
    assert not presence.in_view("a")
