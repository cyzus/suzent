from __future__ import annotations

from suzent.database import notifications


def test_background_notifications_survive_until_drained(temp_db):
    first_id = temp_db.create_background_notification(
        source="cron",
        title="Morning report",
        result="All systems operational",
        job_id=7,
    )
    second_id = temp_db.create_background_notification(
        source="heartbeat",
        title="Heartbeat",
        result="Action required",
    )

    notifications = temp_db.drain_background_notifications()

    assert [notification.id for notification in notifications] == [
        first_id,
        second_id,
    ]
    assert notifications[0].job_id == 7
    assert notifications[0].result == "All systems operational"
    assert all(notification.delivered_at is not None for notification in notifications)
    assert temp_db.drain_background_notifications() == []


def test_background_notification_payload_is_bounded(temp_db):
    temp_db.create_background_notification(
        source="x" * 100,
        title="y" * 500,
        result="z" * 5000,
    )

    notification = temp_db.drain_background_notifications()[0]

    assert len(notification.source) == 50
    assert len(notification.title) == 200
    assert len(notification.result) == 2000


def test_pending_notification_count_is_bounded(temp_db, monkeypatch):
    monkeypatch.setattr(notifications, "MAX_PENDING_NOTIFICATIONS", 3)
    for index in range(5):
        temp_db.create_background_notification(
            source="cron", title=f"Job {index}", result="done"
        )

    drained = temp_db.drain_background_notifications(limit=10)

    assert [item.title for item in drained] == ["Job 2", "Job 3", "Job 4"]


def test_scheduler_notification_keeps_its_title(temp_db, monkeypatch):
    from suzent.core import scheduler

    monkeypatch.setattr(scheduler, "get_database", lambda: temp_db)
    brain = scheduler.SchedulerBrain()

    brain.add_notification("heartbeat", "Action required", title="Inbox watch")
    brain.add_notification("goal", "Goal reached")

    drained = brain.drain_notifications()

    assert [(n["source"], n["job_name"]) for n in drained] == [
        ("heartbeat", "Inbox watch"),
        ("goal", "goal"),
    ]


def test_notification_remembers_the_chat_it_opens(temp_db, monkeypatch):
    from suzent.core import scheduler

    monkeypatch.setattr(scheduler, "get_database", lambda: temp_db)
    brain = scheduler.SchedulerBrain()

    brain.add_notification("cron", "Done", title="Report", job_id=3, chat_id="chat-1")
    brain.add_notification("heartbeat", "Quiet")

    drained = brain.drain_notifications()

    assert [n["chat_id"] for n in drained] == ["chat-1", None]


def test_older_notification_table_gains_chat_id(tmp_path):
    import sqlite3

    from suzent.database import ChatDatabase

    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE background_notifications ("
            "id INTEGER PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, "
            "result TEXT NOT NULL, job_id INTEGER, created_at DATETIME NOT NULL, "
            "delivered_at DATETIME)"
        )

    db = ChatDatabase(str(path))
    db.create_background_notification(
        source="focal", title="Regent", result="hi", chat_id="focal-suzent"
    )

    assert db.drain_background_notifications()[0].chat_id == "focal-suzent"


def test_background_notifications_and_chat_preview_strip_citation_markers(temp_db):
    from suzent.database.chats import _summarize_messages

    temp_db.create_background_notification(
        source="cron",
        title="Digest \ue200cite\ue202t2_src_1\ue201",
        result="UK record is 40.3C \ue200cite\ue202t10_src_70\ue201, per [t10_src_71].",
    )
    drained = temp_db.drain_background_notifications()
    assert drained[0].title == "Digest"
    assert drained[0].result == "UK record is 40.3C, per."

    visible_count, last_message = _summarize_messages(
        [
            {
                "role": "assistant",
                "content": "Summary ready \ue200cite\ue202t10_src_70\ue201. Check [[cite:t10_src_71]].",
            }
        ]
    )
    assert visible_count == 1
    assert last_message == "Summary ready. Check."
