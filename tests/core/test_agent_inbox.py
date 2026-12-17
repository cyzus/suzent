import asyncio
from types import SimpleNamespace

import pytest

from suzent.core.agent_inbox import AgentInboxDispatcher


def _message(attempts: int = 1) -> dict:
    return {
        "message_id": "msg-1",
        "sender_chat_id": "agent-source",
        "target_chat_id": "agent-target",
        "content": "Please review",
        "attempts": attempts,
    }


@pytest.mark.asyncio
async def test_dispatcher_acknowledges_successful_delivery(monkeypatch):
    acknowledged = []

    class FakeDatabase:
        def get_chat(self, chat_id):
            return SimpleNamespace(messages=[])

        def acknowledge_agent_message(self, message_id, *, worker_id):
            acknowledged.append((message_id, worker_id))
            return True

    dispatcher = AgentInboxDispatcher()
    delivered = []

    async def deliver(message):
        delivered.append(message["message_id"])

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_run_target_turn", deliver)

    await dispatcher._deliver_claimed(_message())

    assert delivered == ["msg-1"]
    assert acknowledged == [("msg-1", dispatcher.worker_id)]


@pytest.mark.asyncio
async def test_dispatcher_acks_marker_without_redelivering(monkeypatch):
    acknowledged = []

    class FakeDatabase:
        def get_chat(self, chat_id):
            return SimpleNamespace(
                messages=[
                    {"role": "user", "content": "<!-- suzent-agent-inbox:msg-1 -->"}
                ]
            )

        def acknowledge_agent_message(self, message_id, *, worker_id):
            acknowledged.append(message_id)
            return True

    dispatcher = AgentInboxDispatcher()

    async def unexpected_delivery(message):
        pytest.fail("persisted inbox marker should suppress duplicate delivery")

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_run_target_turn", unexpected_delivery)

    await dispatcher._deliver_claimed(_message())

    assert acknowledged == ["msg-1"]


@pytest.mark.asyncio
async def test_dispatcher_releases_failed_delivery_for_retry(monkeypatch):
    retried = []
    errors = []

    class FakeDatabase:
        def get_chat(self, chat_id):
            return SimpleNamespace(messages=[])

        def retry_agent_message(self, message_id, **kwargs):
            retried.append((message_id, kwargs))
            return True

    dispatcher = AgentInboxDispatcher()

    async def fail_delivery(message):
        raise RuntimeError("temporary failure")

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_run_target_turn", fail_delivery)
    monkeypatch.setattr(
        "suzent.core.agent_inbox.logger.error",
        lambda message, *args: errors.append(message.format(*args)),
    )

    await dispatcher._deliver_claimed(_message(attempts=2))

    assert retried[0][0] == "msg-1"
    assert retried[0][1]["worker_id"] == dispatcher.worker_id
    assert retried[0][1]["retry_delay_seconds"] == 4
    assert errors
    assert "fail_delivery" in errors[0]
    assert "NoneType: None" not in errors[0]


@pytest.mark.asyncio
async def test_dispatcher_routes_peer_message_through_transport(monkeypatch):
    acknowledged = []
    delivered = []

    class FakeDatabase:
        def acknowledge_agent_message(self, message_id, *, worker_id):
            acknowledged.append((message_id, worker_id))
            return True

    class FakeTransport:
        async def deliver(self, message):
            delivered.append(message)

    message = {
        **_message(),
        "transport": "suzent_peer",
        "destination_peer_id": "peer-1",
    }
    dispatcher = AgentInboxDispatcher()
    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.nodes.agent_transport.get_peer_agent_transport",
        lambda: FakeTransport(),
    )

    await dispatcher._deliver_claimed(message)

    assert delivered == [message]
    assert acknowledged == [("msg-1", dispatcher.worker_id)]


@pytest.mark.asyncio
async def test_peer_delivery_uses_offline_tolerant_retry_window(monkeypatch):
    retried = []

    class FakeDatabase:
        def retry_agent_message(self, message_id, **kwargs):
            retried.append(kwargs)
            return True

    class FailingTransport:
        async def deliver(self, message):
            raise RuntimeError("peer offline")

    message = {
        **_message(attempts=10),
        "transport": "suzent_peer",
        "destination_peer_id": "peer-1",
    }
    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.nodes.agent_transport.get_peer_agent_transport",
        lambda: FailingTransport(),
    )

    await AgentInboxDispatcher()._deliver_claimed(message)

    assert retried[0]["retry_delay_seconds"] == 1024


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent_message", "remote_agent_message"])
async def test_target_turn_uses_headless_config_and_delivery_marker(monkeypatch, kind):
    captured = {}
    target = SimpleNamespace(title="Target", config={"platform": "personal"})
    sender = SimpleNamespace(title="Review agent", config={})

    class FakeDatabase:
        def get_chat(self, chat_id):
            return {"agent-target": target, "agent-source": sender}.get(chat_id)

    class FakeProcessor:
        async def process_background_turn(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.ChatProcessor", lambda: FakeProcessor()
    )
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})

    message = _message()
    message["kind"] = kind
    message["payload"] = {
        "citation_sources": [
            {
                "id": "sa_sub_a_src_1",
                "type": "webpage",
                "title": "Evidence",
                "url": "https://example.com/evidence",
            }
        ]
    }
    await AgentInboxDispatcher()._run_target_turn(message)

    assert captured["chat_id"] == "agent-target"
    assert captured["config_override"]["interaction_profile"] == "headless"
    assert captured["message_content"] == ""
    reminder = captured["system_reminders"][0]
    assert "[Agent message from Review agent (agent-source)]" in reminder
    assert "<!-- suzent-agent-inbox:msg-1 -->" in reminder
    assert reminder.endswith("Please review")
    if kind == "remote_agent_message":
        assert captured["config_override"]["permission_mode"] == "auto"
    assert captured["incoming_citation_sources"][0]["id"] == "sa_sub_a_src_1"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["subagent_result", "background_task_result"])
async def test_subagent_result_is_delivered_as_system_reminder(monkeypatch, kind):
    captured = {}
    target = SimpleNamespace(title="Target", config={"platform": "personal"})
    sender = SimpleNamespace(title="Research agent", config={})

    class FakeDatabase:
        def get_chat(self, chat_id):
            return {"agent-target": target, "agent-source": sender}.get(chat_id)

    class FakeProcessor:
        async def process_background_turn(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.ChatProcessor", lambda: FakeProcessor()
    )
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})

    message = _message()
    message["kind"] = kind
    await AgentInboxDispatcher()._run_target_turn(message)

    assert captured["message_content"] == ""
    assert captured["system_reminders"] == [
        "<!-- suzent-agent-inbox:msg-1 -->\nPlease review"
    ]


@pytest.mark.asyncio
async def test_a_long_task_result_keeps_its_delivery_marker_through_the_budget(
    monkeypatch,
):
    from suzent.core.system_reminder import build_combined_reminder

    captured = {}
    target = SimpleNamespace(title="Target", config={"platform": "personal"})

    class FakeDatabase:
        def get_chat(self, chat_id):
            return target

    class FakeProcessor:
        async def process_background_turn(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.ChatProcessor", lambda: FakeProcessor()
    )
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})
    message = {**_message(), "kind": "subagent_result", "content": "x" * 7000}
    await AgentInboxDispatcher()._run_target_turn(message)

    # A retry recognises a finished delivery only by this marker, so truncating
    # an oversized result must not remove it.
    reminder = await build_combined_reminder(
        "agent-target",
        None,
        adhoc_reminders=captured["system_reminders"],
        display_trigger=captured["system_reminders"],
    )
    assert "<!-- suzent-agent-inbox:msg-1 -->" in reminder


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent_message", "remote_agent_message"])
async def test_acp_inbox_messages_go_through_the_shared_reminder_path(
    monkeypatch, kind
):
    captured = {}
    target = SimpleNamespace(title="Target", config={"runtime": "acp"})

    class FakeDatabase:
        def get_chat(self, chat_id):
            return target

    async def run_turn(chat_id, content, config, run_id, **kwargs):
        captured.update(content=content, **kwargs)

    monkeypatch.delenv("SUZENT_XML_SYSTEM_REMINDER", raising=False)
    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr("suzent.acp.runtime.run_acp_turn_text", run_turn)
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})
    await AgentInboxDispatcher()._run_target_turn({**_message(), "kind": kind})

    # Same inputs as the native background turn: no user text, the delivery as
    # the reminder. The ACP runtime assembles the block, not the inbox.
    assert captured["content"] == ""
    (delivered,) = captured["system_reminders"]
    assert "Please review" in delivered
    assert "<!-- suzent-agent-inbox:msg-1 -->" in delivered


def _acp_inbox(monkeypatch, run_turn) -> None:
    target = SimpleNamespace(title="Target", config={"runtime": "acp"})

    class FakeDatabase:
        def get_chat(self, chat_id):
            return target

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr("suzent.acp.runtime.run_acp_turn_text", run_turn)
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})


@pytest.mark.asyncio
async def test_acp_inbox_turn_streams_so_its_approvals_can_be_answered(monkeypatch):
    from suzent.core import stream_registry

    seen = {}

    async def run_turn(chat_id, content, config, stream_queue, **kwargs):
        seen["queue"] = stream_queue
        seen["registered"] = stream_registry.get_background_queue(chat_id)
        return "Done"

    _acp_inbox(monkeypatch, run_turn)
    reply = await AgentInboxDispatcher()._run_target_turn(_message())

    assert reply.text == "Done"
    assert seen["queue"] is not None
    assert seen["registered"] is seen["queue"]
    assert not seen["queue"].producer_active


@pytest.mark.asyncio
async def test_acp_inbox_turn_that_fails_says_so(monkeypatch):
    async def run_turn(chat_id, content, config, stream_queue, **kwargs):
        kwargs["errors_out"].append("Not authenticated with Codex")
        return ""

    _acp_inbox(monkeypatch, run_turn)
    reply = await AgentInboxDispatcher()._run_target_turn(_message())

    assert reply.text == (
        "[The ACP agent could not run this: Not authenticated with Codex]"
    )


def _subagent_chat(parent_chat_id: str = "agent-source") -> SimpleNamespace:
    return SimpleNamespace(
        id="agent-target",
        title="Sub-agent: research",
        messages=[],
        config={
            "platform": "subagent",
            "parent_chat_id": parent_chat_id,
            "subagent_task_id": "sub_abc",
        },
    )


def _capture_enqueue(monkeypatch) -> list[dict]:
    queued: list[dict] = []

    def enqueue(**kwargs):
        queued.append(kwargs)
        return {"message_id": kwargs["message_id"], "status": "pending"}, True

    monkeypatch.setattr("suzent.core.agent_inbox.enqueue_agent_message", enqueue)
    return queued


@pytest.mark.asyncio
async def test_subagent_reply_to_its_parent_wakes_the_parent(monkeypatch):
    from suzent.core.agent_inbox import AgentReply

    target = _subagent_chat()
    monkeypatch.setattr(
        "suzent.core.agent_inbox.get_database",
        lambda: SimpleNamespace(get_chat=lambda chat_id: target),
    )
    queued = _capture_enqueue(monkeypatch)
    dispatcher = AgentInboxDispatcher()

    async def run_turn(message):
        return AgentReply(
            text="Found it in core/x.py",
            citation_sources=[{"id": "src_1", "title": "Doc", "url": "https://a.b"}],
        )

    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)

    await dispatcher._deliver({**_message(), "kind": "agent_message"})

    assert len(queued) == 1
    reply = queued[0]
    assert reply["message_id"] == "subagent-reply-msg-1"
    assert reply["sender_chat_id"] == "agent-target"
    assert reply["target_chat_id"] == "agent-source"
    assert reply["kind"] == "subagent_result"
    assert "Sub-agent `sub_abc` replied" in reply["content"]
    assert "Your message: Please review" in reply["content"]
    assert "Found it in core/x.py" in reply["content"]
    sources = reply["payload"]["citation_sources"]
    assert sources[0]["id"] == "sa_sub_abc_msg_1_src_1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "kind"),
    [
        (_subagent_chat(parent_chat_id="someone-else"), "agent_message"),
        (
            SimpleNamespace(config={"platform": "personal"}, messages=[]),
            "agent_message",
        ),
        (_subagent_chat(), "subagent_result"),
    ],
)
async def test_other_replies_stay_in_the_target_chat(monkeypatch, target, kind):
    from suzent.core.agent_inbox import AgentReply

    monkeypatch.setattr(
        "suzent.core.agent_inbox.get_database",
        lambda: SimpleNamespace(get_chat=lambda chat_id: target),
    )
    queued = _capture_enqueue(monkeypatch)
    dispatcher = AgentInboxDispatcher()

    async def run_turn(message):
        return AgentReply(text="done")

    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)

    await dispatcher._deliver({**_message(), "kind": kind})

    assert queued == []


@pytest.mark.asyncio
async def test_message_joining_a_live_turn_sends_no_separate_reply(monkeypatch):
    target = _subagent_chat()
    monkeypatch.setattr(
        "suzent.core.agent_inbox.get_database",
        lambda: SimpleNamespace(get_chat=lambda chat_id: target),
    )
    queued = _capture_enqueue(monkeypatch)
    dispatcher = AgentInboxDispatcher()

    async def run_turn(message):
        return None

    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)

    await dispatcher._deliver({**_message(), "kind": "agent_message"})

    assert queued == []


@pytest.mark.asyncio
async def test_target_turn_returns_its_reply_and_sources(monkeypatch):
    target = SimpleNamespace(title="Target", config={"platform": "subagent"})

    class FakeProcessor:
        async def process_background_turn(self, **kwargs):
            kwargs["citation_sources_out"].append({"id": "src_1"})
            return "All tests pass"

    monkeypatch.setattr(
        "suzent.core.agent_inbox.get_database",
        lambda: SimpleNamespace(get_chat=lambda chat_id: target),
    )
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.ChatProcessor", lambda: FakeProcessor()
    )
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})

    reply = await AgentInboxDispatcher()._run_target_turn(_message())

    assert reply.text == "All tests pass"
    assert reply.citation_sources == [{"id": "src_1"}]


@pytest.mark.asyncio
async def test_deliver_and_wait_returns_the_reply_without_queueing(monkeypatch):
    from suzent.core import agent_inbox
    from suzent.core.agent_inbox import AgentReply, deliver_and_wait

    delivered = []
    dispatcher = AgentInboxDispatcher()

    async def run_turn(message):
        delivered.append(message)
        return AgentReply(text="Fixed")

    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)
    monkeypatch.setattr(agent_inbox, "get_agent_inbox_dispatcher", lambda: dispatcher)
    queued = _capture_enqueue(monkeypatch)

    reply = await deliver_and_wait(
        sender_chat_id="agent-source", target_chat_id="agent-target", content="Fix"
    )

    assert reply.text == "Fixed"
    assert delivered[0]["content"] == "Fix"
    assert delivered[0]["kind"] == "agent_message"
    assert queued == []


@pytest.mark.asyncio
async def test_cancelled_wait_lets_the_turn_finish_and_routes_the_reply(monkeypatch):
    from suzent.core import agent_inbox
    from suzent.core.agent_inbox import AgentReply, deliver_and_wait

    release = asyncio.Event()
    dispatcher = AgentInboxDispatcher()

    async def run_turn(message):
        await release.wait()
        return AgentReply(text="Finished anyway")

    target = _subagent_chat()
    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)
    monkeypatch.setattr(agent_inbox, "get_agent_inbox_dispatcher", lambda: dispatcher)
    monkeypatch.setattr(
        "suzent.core.agent_inbox.get_database",
        lambda: SimpleNamespace(get_chat=lambda chat_id: target),
    )
    queued = _capture_enqueue(monkeypatch)

    waiter = asyncio.create_task(
        deliver_and_wait(
            sender_chat_id="agent-source", target_chat_id="agent-target", content="Go"
        )
    )
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter

    release.set()
    for _ in range(5):
        await asyncio.sleep(0)

    assert len(queued) == 1
    assert "Finished anyway" in queued[0]["content"]
    assert queued[0]["target_chat_id"] == "agent-source"


@pytest.mark.asyncio
async def test_retry_after_a_lost_reply_sends_it_from_the_transcript(monkeypatch):
    target = _subagent_chat()
    target.messages = [
        {"role": "user", "content": "<!-- suzent-agent-inbox:msg-1 -->\nPlease review"},
        {"role": "assistant", "parts": [{"type": "text", "text": "Reviewed: 2 bugs"}]},
    ]
    acknowledged = []

    class FakeDatabase:
        def get_chat(self, chat_id):
            return target

        def acknowledge_agent_message(self, message_id, *, worker_id):
            acknowledged.append(message_id)
            return True

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    queued = _capture_enqueue(monkeypatch)
    dispatcher = AgentInboxDispatcher()

    async def unexpected_turn(message):
        pytest.fail("a persisted turn must not run again")

    monkeypatch.setattr(dispatcher, "_run_target_turn", unexpected_turn)

    await dispatcher._deliver_claimed({**_message(), "kind": "agent_message"})

    assert acknowledged == ["msg-1"]
    assert len(queued) == 1
    assert queued[0]["message_id"] == "subagent-reply-msg-1"
    assert "Reviewed: 2 bugs" in queued[0]["content"]


@pytest.mark.asyncio
async def test_a_failed_reply_enqueue_retries_the_delivery(monkeypatch):
    from suzent.core.agent_inbox import AgentReply

    target = _subagent_chat()
    retried = []

    class FakeDatabase:
        def get_chat(self, chat_id):
            return target

        def acknowledge_agent_message(self, message_id, *, worker_id):
            pytest.fail("a delivery whose reply was lost must not be acknowledged")

        def retry_agent_message(self, message_id, **kwargs):
            retried.append(message_id)
            return True

    def failing_enqueue(**kwargs):
        raise RuntimeError("database is locked")

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.core.agent_inbox.enqueue_agent_message", failing_enqueue
    )
    dispatcher = AgentInboxDispatcher()

    async def run_turn(message):
        return AgentReply(text="done")

    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)

    await dispatcher._deliver_claimed({**_message(), "kind": "agent_message"})

    assert retried == ["msg-1"]


@pytest.mark.asyncio
async def test_long_turn_does_not_hold_up_another_chat(monkeypatch):
    queue = [
        {**_message(), "message_id": "msg-slow", "target_chat_id": "slow-chat"},
        {**_message(), "message_id": "msg-fast", "target_chat_id": "fast-chat"},
    ]
    acknowledged = []

    class FakeDatabase:
        def claim_next_agent_message(self, *, worker_id, lease_seconds):
            return queue.pop(0) if queue else None

        def get_chat(self, chat_id):
            return SimpleNamespace(messages=[])

        def acknowledge_agent_message(self, message_id, *, worker_id):
            acknowledged.append(message_id)
            return True

    release_slow = asyncio.Event()
    fast_delivered = asyncio.Event()

    async def run_turn(message):
        if message["message_id"] == "msg-slow":
            await release_slow.wait()
        else:
            fast_delivered.set()

    dispatcher = AgentInboxDispatcher(poll_interval_seconds=0.01)
    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_run_target_turn", run_turn)

    await dispatcher.start()
    try:
        await asyncio.wait_for(fast_delivered.wait(), timeout=2)
        assert "msg-slow" not in acknowledged
        release_slow.set()
        for _ in range(100):
            if len(acknowledged) == 2:
                break
            await asyncio.sleep(0.01)
    finally:
        await dispatcher.stop()

    assert sorted(acknowledged) == ["msg-fast", "msg-slow"]


@pytest.mark.asyncio
async def test_dispatcher_waits_for_a_free_slot(monkeypatch):
    claims = []

    class FakeDatabase:
        def claim_next_agent_message(self, *, worker_id, lease_seconds):
            claims.append(worker_id)
            return {**_message(), "message_id": f"msg-{len(claims)}"}

    dispatcher = AgentInboxDispatcher(max_concurrent_deliveries=2)
    dispatcher._running = True

    async def never_finish(message):
        await asyncio.Event().wait()

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_deliver_claimed", never_finish)

    assert await dispatcher._drain_available() is True
    assert len(claims) == 2
    assert await dispatcher._drain_available() is False
    assert len(claims) == 2
    await dispatcher.stop()


@pytest.mark.asyncio
async def test_long_delivery_keeps_its_lease(monkeypatch):
    renewed = []

    class FakeDatabase:
        def get_chat(self, chat_id):
            return SimpleNamespace(messages=[])

        def renew_agent_message_lease(self, message_id, *, worker_id, lease_seconds):
            renewed.append(message_id)
            return True

        def acknowledge_agent_message(self, message_id, *, worker_id):
            return True

    async def slow_turn(message):
        await asyncio.sleep(0.05)

    dispatcher = AgentInboxDispatcher(lease_seconds=0.03)
    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_run_target_turn", slow_turn)

    await dispatcher._deliver_claimed(_message())

    assert renewed and set(renewed) == {"msg-1"}


def _result(message_id: str, content: str = "done") -> dict:
    return {
        "message_id": message_id,
        "sender_chat_id": None,
        "target_chat_id": "agent-target",
        "kind": "subagent_result",
        "content": content,
        "payload": {"citation_sources": [{"id": f"{message_id}_src"}]},
        "attempts": 1,
    }


class _BatchDatabase:
    def __init__(self, siblings, persisted=()):
        self.siblings = siblings
        self.persisted = persisted
        self.claims = []
        self.acknowledged = []
        self.retried = []

    def get_chat(self, chat_id):
        return SimpleNamespace(
            messages=[
                {"role": "user", "content": f"<!-- suzent-agent-inbox:{message_id} -->"}
                for message_id in self.persisted
            ]
        )

    def claim_agent_messages_for_target(self, target_chat_id, **kwargs):
        self.claims.append((target_chat_id, kwargs["kinds"]))
        return self.siblings

    def acknowledge_agent_message(self, message_id, *, worker_id):
        self.acknowledged.append(message_id)
        return True

    def retry_agent_message(self, message_id, **kwargs):
        self.retried.append(message_id)
        return True


@pytest.mark.asyncio
async def test_task_results_that_finish_together_wake_the_agent_once(monkeypatch):
    database = _BatchDatabase([_result("msg-2", "second"), _result("msg-3", "third")])
    dispatcher = AgentInboxDispatcher(result_batch_window_seconds=0)
    delivered = []

    async def deliver(message):
        delivered.append(message)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: database)
    monkeypatch.setattr(dispatcher, "_deliver", deliver)

    await dispatcher._deliver_claimed(_result("msg-1", "first"))

    assert len(delivered) == 1
    combined = delivered[0]
    assert combined["message_id"] == "msg-1"
    content = combined["content"]
    # The turn adds msg-1's own marker; the others must lead the content.
    assert content.index("suzent-agent-inbox:msg-2") < content.index("first")
    assert content.index("suzent-agent-inbox:msg-3") < content.index("first")
    assert "3 background tasks finished" in content
    assert content.index("first") < content.index("second") < content.index("third")
    assert [source["id"] for source in combined["payload"]["citation_sources"]] == [
        "msg-1_src",
        "msg-2_src",
        "msg-3_src",
    ]
    assert database.acknowledged == ["msg-1", "msg-2", "msg-3"]


@pytest.mark.asyncio
async def test_batched_results_share_the_reminder_budget(monkeypatch):
    from suzent.core.agent_inbox import _RESULT_BATCH_CHARS

    database = _BatchDatabase([_result("msg-2", "B" * 6000 + "tail-2")])
    dispatcher = AgentInboxDispatcher(result_batch_window_seconds=0)
    delivered = []

    async def deliver(message):
        delivered.append(message)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: database)
    monkeypatch.setattr(dispatcher, "_deliver", deliver)

    await dispatcher._deliver_claimed(_result("msg-1", "A" * 6000 + "tail-1"))

    content = delivered[0]["content"]
    assert len(content) < _RESULT_BATCH_CHARS + 500
    # Each result keeps the end of its output, where a command's verdict is.
    assert "tail-1" in content and "tail-2" in content


@pytest.mark.asyncio
async def test_a_failed_batch_releases_every_result_for_retry(monkeypatch):
    database = _BatchDatabase([_result("msg-2")])
    dispatcher = AgentInboxDispatcher(result_batch_window_seconds=0)

    async def fail(message):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: database)
    monkeypatch.setattr(dispatcher, "_deliver", fail)

    await dispatcher._deliver_claimed(_result("msg-1"))

    assert database.retried == ["msg-1", "msg-2"]
    assert database.acknowledged == []


@pytest.mark.asyncio
async def test_already_delivered_results_are_not_redelivered_in_a_batch(monkeypatch):
    database = _BatchDatabase([_result("msg-2")], persisted=["msg-2"])
    dispatcher = AgentInboxDispatcher(result_batch_window_seconds=0)
    delivered = []

    async def deliver(message):
        delivered.append(message)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: database)
    monkeypatch.setattr(dispatcher, "_deliver", deliver)

    await dispatcher._deliver_claimed(_result("msg-1", "first"))

    assert [message["content"] for message in delivered] == ["first"]
    assert sorted(database.acknowledged) == ["msg-1", "msg-2"]


@pytest.mark.asyncio
async def test_agent_messages_are_not_batched(monkeypatch):
    database = _BatchDatabase([_result("msg-2")])
    dispatcher = AgentInboxDispatcher(result_batch_window_seconds=0)

    async def deliver(message):
        pass

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: database)
    monkeypatch.setattr(dispatcher, "_deliver", deliver)

    await dispatcher._deliver_claimed({**_message(), "kind": "agent_message"})

    assert database.claims == []


@pytest.mark.asyncio
async def test_a_full_batch_keeps_every_result_through_the_reminder_budget(
    monkeypatch,
):
    from suzent.core.agent_inbox import _MAX_RESULT_BATCH, _combine_task_results
    from suzent.core.system_reminder import build_combined_reminder

    captured = {}
    target = SimpleNamespace(title="Target", config={"platform": "personal"})

    class FakeDatabase:
        def get_chat(self, chat_id):
            return target

    class FakeProcessor:
        async def process_background_turn(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda base_config, **_kw: base_config,
    )
    monkeypatch.setattr(
        "suzent.core.chat_processor.ChatProcessor", lambda: FakeProcessor()
    )
    monkeypatch.setattr("suzent.core.stream_registry.stream_controls", {})
    results = [
        _result(f"msg-{index:02d}", "x" * 2000 + f" verdict-{index:02d}")
        for index in range(1, _MAX_RESULT_BATCH + 1)
    ]
    await AgentInboxDispatcher()._run_target_turn(_combine_task_results(results))

    reminder = await build_combined_reminder(
        "agent-target",
        None,
        adhoc_reminders=captured["system_reminders"],
        display_trigger=captured["system_reminders"],
    )
    # Every row in the batch is acknowledged, so none may lose its marker or
    # its verdict to the budget's cut from the end.
    assert "truncated" not in reminder
    for index in range(1, _MAX_RESULT_BATCH + 1):
        assert f"suzent-agent-inbox:msg-{index:02d}" in reminder
        assert f"verdict-{index:02d}" in reminder


def _regent_notice(message_id: str, kind: str, content: str) -> dict:
    return {
        **_result(message_id, content),
        "kind": kind,
        "target_chat_id": "focal-suzent",
        "payload": {},
    }


@pytest.mark.asyncio
async def test_session_reports_queued_together_give_regent_one_turn(monkeypatch):
    from suzent.core.agent_inbox import _REGENT_NOTICE_KINDS

    database = _BatchDatabase(
        [_regent_notice("msg-2", "session_waiting_notification", "Pick a region")]
    )
    dispatcher = AgentInboxDispatcher()
    delivered = []

    async def deliver(message):
        delivered.append(message)

    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: database)
    monkeypatch.setattr(dispatcher, "_deliver", deliver)

    # Nothing waits for reports that might still come: only the queued one joins.
    await asyncio.wait_for(
        dispatcher._deliver_claimed(
            _regent_notice("msg-1", "session_finished_notification", "Site shipped")
        ),
        timeout=5,
    )

    assert database.claims == [("focal-suzent", _REGENT_NOTICE_KINDS)]
    [combined] = delivered
    assert "2 updates from your sessions" in combined["content"]
    assert "Needs you / Done / Failed / Still working" in combined["content"]
    # A quiet answer to the batch must still reach the user: part of it waits on them.
    assert combined["kind"] == "session_waiting_notification"
    assert database.acknowledged == ["msg-1", "msg-2"]


@pytest.mark.asyncio
async def test_a_failed_claim_does_not_stop_the_dispatcher(monkeypatch):
    import sqlite3

    delivered = asyncio.Event()
    claims = []

    class FakeDatabase:
        def claim_next_agent_message(self, *, worker_id, lease_seconds):
            claims.append(worker_id)
            if len(claims) == 1:
                raise sqlite3.OperationalError("database is locked")
            if len(claims) == 2:
                return _message()
            return None

    async def deliver(message):
        delivered.set()

    dispatcher = AgentInboxDispatcher(poll_interval_seconds=0.01)
    monkeypatch.setattr("suzent.core.agent_inbox.get_database", lambda: FakeDatabase())
    monkeypatch.setattr(dispatcher, "_deliver_claimed", deliver)

    await dispatcher.start()
    try:
        # A locked database once must delay delivery, not end it for good.
        await asyncio.wait_for(delivered.wait(), timeout=2)
        assert not dispatcher._task.done()
    finally:
        await dispatcher.stop()


@pytest.mark.asyncio
async def test_a_dispatcher_that_dies_logs_it_and_can_start_again(monkeypatch):
    errors = []

    async def crash():
        raise RuntimeError("boom")

    dispatcher = AgentInboxDispatcher()
    monkeypatch.setattr(dispatcher, "_run", crash)
    monkeypatch.setattr(
        "suzent.core.agent_inbox.logger.error",
        lambda message, *args: errors.append(message.format(*args)),
    )

    await dispatcher.start()
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert errors and "boom" in errors[0]
    assert dispatcher._running is False


@pytest.mark.asyncio
async def test_drain_available_claims_off_the_event_loop_thread(monkeypatch):
    import threading

    loop_thread = threading.get_ident()
    claim_threads: list[int] = []
    claim_entered = threading.Event()
    release_claim = threading.Event()

    class BlockingDatabase:
        def claim_next_agent_message(self, *, worker_id, lease_seconds):
            claim_threads.append(threading.get_ident())
            claim_entered.set()
            release_claim.wait(timeout=2.0)
            return None

    dispatcher = AgentInboxDispatcher()
    dispatcher._running = True
    monkeypatch.setattr(
        "suzent.core.agent_inbox.get_database", lambda: BlockingDatabase()
    )

    drain_task = asyncio.create_task(dispatcher._drain_available())
    # Wait until the worker thread is blocked inside claim_next_agent_message,
    # proving the event loop stays responsive while SQLite waits on a lock.
    while not claim_entered.is_set():
        await asyncio.sleep(0.005)
    loop_responsive = True
    release_claim.set()
    started = await drain_task

    assert loop_responsive is True
    assert started is False
    assert claim_threads and claim_threads[0] != loop_thread
