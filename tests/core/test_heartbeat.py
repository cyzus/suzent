"""Tests for HeartbeatRunner interval configuration."""

import asyncio
from types import SimpleNamespace

import pytest

from suzent.core.heartbeat import HeartbeatRunner, stream_controls


class TestHeartbeatInterval:
    """Tests for the polling_interval_minutes property on HeartbeatRunner."""

    def test_default_interval(self):
        runner = HeartbeatRunner()
        assert runner.polling_interval_minutes == 1

    def test_custom_initial_interval(self):
        runner = HeartbeatRunner(interval_minutes=10)
        assert runner.polling_interval_minutes == 10

    def test_get_status_includes_interval(self):
        runner = HeartbeatRunner(interval_minutes=42)
        status = runner.get_status()
        assert status["polling_interval"] == 42

    def test_active_session_status_includes_running_and_unread(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        chat = SimpleNamespace(
            id="chat-1",
            title="Daily report",
            config={
                "heartbeat_interval_minutes": 30,
                "heartbeat_last_run_at": None,
                "unread_count": 3,
            },
        )
        database = SimpleNamespace(get_active_heartbeats=lambda: [chat])
        monkeypatch.setattr("suzent.core.heartbeat.get_database", lambda: database)
        monkeypatch.setitem(stream_controls, "chat-1", object())

        status = HeartbeatRunner().get_status()

        assert status["active_sessions"][0]["is_running"] is True
        assert status["active_sessions"][0]["unread_count"] == 3


class TestHeartbeatAnnounce:
    """A heartbeat alert reaches the desktop app's notification queue."""

    def _capture(self, monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
        calls: list[tuple] = []
        scheduler = SimpleNamespace(
            add_notification=lambda source, result, title=None, chat_id=None: (
                calls.append((source, result, title, chat_id))
            )
        )
        monkeypatch.setattr(
            "suzent.core.scheduler.get_active_scheduler", lambda: scheduler
        )
        return calls

    def test_alert_is_queued_under_chat_title(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = self._capture(monkeypatch)
        db = SimpleNamespace(
            get_chat=lambda chat_id: SimpleNamespace(title="Inbox watch")
        )

        HeartbeatRunner._announce("chat-1234567890", "3 new invoices", db)

        assert calls == [
            ("heartbeat", "3 new invoices", "Inbox watch", "chat-1234567890")
        ]

    def test_untitled_chat_falls_back_to_short_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = self._capture(monkeypatch)
        db = SimpleNamespace(get_chat=lambda chat_id: None)

        HeartbeatRunner._announce("chat-1234567890", "alert", db)

        assert calls == [("heartbeat", "alert", "chat-123", "chat-1234567890")]


class TestHeartbeatOutcomesAndTrigger:
    """Honest trigger status, live running state, outcomes, and archive cleanup."""

    async def test_trigger_now_reports_not_found_busy_already_running_and_started(
        self, temp_db, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio

        monkeypatch.setattr("suzent.core.heartbeat.get_database", lambda: temp_db)
        temp_db.create_chat(
            title="Regent", config={"heartbeat_enabled": True}, chat_id="hb-trig"
        )
        runner = HeartbeatRunner()
        await runner.start()

        assert await runner.trigger_now("missing-chat") == "not_found"

        monkeypatch.setitem(stream_controls, "hb-trig", object())
        assert await runner.trigger_now("hb-trig") == "busy"
        monkeypatch.delitem(stream_controls, "hb-trig")

        runner._running_heartbeats.add("hb-trig")
        assert await runner.trigger_now("hb-trig") == "already_running"
        runner._running_heartbeats.clear()

        gate = asyncio.Event()

        async def fake_turn(*args, **kwargs):
            await gate.wait()
            return ""

        monkeypatch.setattr(runner, "run_bound_turn", fake_turn)
        assert await runner.trigger_now("hb-trig") == "started"
        await asyncio.sleep(0)
        assert runner.get_status("hb-trig")["is_running"] is True
        gate.set()
        await asyncio.sleep(0.05)
        status = runner.get_status("hb-trig")
        assert status["is_running"] is False
        assert status["last_outcome"] == "ok"
        assert status["last_run_at"] is not None
        assert runner._last_run_at is not None

    async def test_run_emits_bus_events_and_records_outcomes(
        self, temp_db, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("suzent.core.heartbeat.get_database", lambda: temp_db)
        events: list[dict] = []
        monkeypatch.setattr(
            "suzent.core.heartbeat.emit_bus_event",
            lambda payload: events.append(payload),
        )
        temp_db.create_chat(
            title="Work", config={"heartbeat_enabled": True}, chat_id="hb-ev"
        )
        runner = HeartbeatRunner()
        await runner.start()
        events.clear()

        async def ok_turn(*args, **kwargs):
            return ""

        monkeypatch.setattr(runner, "run_bound_turn", ok_turn)
        await runner._run_chat_heartbeat("hb-ev", "", temp_db)

        assert len(events) == 2
        assert events[0]["event"] == "heartbeat_status"
        assert events[0]["status"]["is_running"] is True
        assert events[1]["status"]["is_running"] is False
        assert events[1]["status"]["last_outcome"] == "ok"

    def test_archiving_chat_disables_and_excludes_heartbeat(self, temp_db) -> None:
        project_id = temp_db.create_project("Alpha", "alpha")
        chat_id = temp_db.create_chat(
            title="Old watch",
            config={"heartbeat_enabled": True},
            project_id=project_id,
        )
        assert temp_db.find_heartbeat_enabled_chat_in_project(project_id) is not None
        assert any(c.id == chat_id for c in temp_db.get_active_heartbeats())

        temp_db.update_chat(chat_id, archived=True)

        assert temp_db.find_heartbeat_enabled_chat_in_project(project_id) is None
        assert all(c.id != chat_id for c in temp_db.get_active_heartbeats())
        assert temp_db.get_chat(chat_id).config.get("heartbeat_enabled") is False

    async def test_focal_gate_skip_records_outcome_and_updates_last_run_at(
        self, temp_db, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from suzent.core.focal_agent import FOCAL_CHAT_ID, get_or_create_focal_chat

        monkeypatch.setattr("suzent.core.heartbeat.get_database", lambda: temp_db)
        monkeypatch.setattr("suzent.core.focal_agent.get_database", lambda: temp_db)
        monkeypatch.setattr(
            "suzent.core.regent_next_steps.suggestions_due", lambda *args: False
        )
        get_or_create_focal_chat()

        events: list[dict] = []
        monkeypatch.setattr(
            "suzent.core.heartbeat.emit_bus_event",
            lambda payload: events.append(payload),
        )
        runner = HeartbeatRunner()
        await runner.start()
        events.clear()

        runner.mark_heartbeat_pending(FOCAL_CHAT_ID)

        status = runner.get_status(FOCAL_CHAT_ID)
        assert status["last_outcome"] == "skipped"
        assert status["last_outcome_reason"] == "no_new_findings"
        assert status["last_run_at"] is not None
        assert runner._last_run_at is not None
        assert len(events) == 1
        assert events[0]["status"]["last_outcome"] == "skipped"

    async def test_emit_status_broadcasts_on_event_loop_thread(
        self, temp_db, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from suzent.core.stream_registry import (
            register_bus_subscriber,
            unregister_bus_subscriber,
        )

        monkeypatch.setattr("suzent.core.heartbeat.get_database", lambda: temp_db)
        chat_id = temp_db.create_chat(title="Watch", config={"heartbeat_enabled": True})
        runner = HeartbeatRunner()
        await runner.start()

        loop = asyncio.get_running_loop()
        prev_debug = loop.get_debug()
        loop.set_debug(True)
        q = register_bus_subscriber()
        try:
            waiter = asyncio.create_task(q.get())
            await asyncio.sleep(0)
            await runner.emit_status(chat_id)
            event = await asyncio.wait_for(waiter, timeout=2.0)
            assert event["event"] == "heartbeat_status"
            assert event["chat_id"] == chat_id
            assert event["status"]["enabled"] is True
        finally:
            unregister_bus_subscriber(q)
            loop.set_debug(prev_debug)
