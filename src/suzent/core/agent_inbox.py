"""Durable dispatcher for messages sent between agent-backed chat sessions."""

import asyncio
import json
import os
import traceback
import uuid
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Optional

from suzent.config import CONFIG
from suzent.database import get_database
from suzent.logger import get_logger

logger = get_logger(__name__)

_POLL_INTERVAL_SECONDS = 1.0
_LEASE_SECONDS = 180
# Deliveries to different chats run side by side, so one long turn does not
# hold up messages for every other chat; the claim keeps each chat in order.
_MAX_CONCURRENT_DELIVERIES = 8
_DELIVERY_MARKER_PREFIX = "suzent-agent-inbox"


# Fallback ceiling for waiting out a busy target when its run cannot take an
# injected message (no live pydantic-ai run, or it ended before draining). The
# injection path above handles the normal case, so reaching this is unusual.
_BUSY_TARGET_WAIT_SECONDS = 120.0

_TASK_RESULT_KINDS = frozenset({"subagent_result", "background_task_result"})
# Task results for one chat that land within this window of each other wake it
# once: parallel sub-agents and commands tend to finish together, and a turn
# per result re-reads the whole conversation each time.
_RESULT_BATCH_WINDOW_SECONDS = 2.0
_MAX_RESULT_BATCH = 20
# A batched wakeup is one reminder fragment, and the reminder budget truncates
# a fragment from the end, so each result is clipped to its share up front
# rather than letting the last ones fall off.
_RESULT_BATCH_CHARS = 5000


def _delivery_marker(message_id: str) -> str:
    return f"<!-- {_DELIVERY_MARKER_PREFIX}:{message_id} -->"


# Reports from sessions to Regent go out at once: waiting for others that may
# never come only delays them. Those already queued when one is claimed, as
# while Regent was busy with the last one, join it in one turn and one message
# to the user.
_REGENT_NOTICE_KINDS = frozenset(
    {
        "session_reply_notification",
        "session_finished_notification",
        "session_failed_notification",
        "session_waiting_notification",
        "task_blocked_notification",
        "user_words_notification",
    }
)


def _batch_kinds(message: dict[str, Any]) -> frozenset[str]:
    """The kinds this message can share one wakeup with; empty when it goes alone."""
    if message.get("transport", "local") != "local":
        return frozenset()
    kind = message.get("kind")
    if kind in _TASK_RESULT_KINDS:
        return _TASK_RESULT_KINDS
    if kind in _REGENT_NOTICE_KINDS:
        from suzent.core.focal_agent import FOCAL_CHAT_ID

        if message.get("target_chat_id") == FOCAL_CHAT_ID:
            return _REGENT_NOTICE_KINDS
    return frozenset()


def _is_batchable(message: dict[str, Any]) -> bool:
    return bool(_batch_kinds(message))


def _clip_middle(text: str, limit: int) -> str:
    """Keep the head and tail of ``text``: a header and the end of its output."""
    if len(text) <= limit:
        return text
    marker = f"\n[... {len(text) - limit} characters omitted ...]\n"
    if limit <= len(marker):
        return text[-limit:] if limit > 0 else ""
    head = limit // 3
    tail = limit - head - len(marker)
    return text[:head] + marker + (text[-tail:] if tail else "")


def _combine_task_results(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Fold several task results for one chat into a single delivery.

    The combined row carries the first message's id, whose marker the turn adds
    itself; the others' markers lead the content, ahead of anything the
    reminder budget could cut, so a retry still recognises each as delivered.
    """
    from suzent.prompts import BACKGROUND_RESULTS_BATCH, REGENT_NOTICES_BATCH

    first = messages[0]
    count = len(messages)
    markers = "\n".join(
        _delivery_marker(str(message["message_id"])) for message in messages[1:]
    )
    batch_text = (
        REGENT_NOTICES_BATCH
        if first.get("kind") in _REGENT_NOTICE_KINDS
        else BACKGROUND_RESULTS_BATCH
    )
    intro = f"{markers}\n{batch_text.format(count=count)}\n\n"
    headers = [f"--- Result {index} of {count} ---\n" for index in range(1, count + 1)]
    separator = "\n\n"
    from suzent.core.system_reminder import render_trigger_block

    # Everything but the result bodies, including the first marker the turn
    # prepends and the trigger envelope, comes out of the budget before the
    # bodies split what is left.
    overhead = (
        len(render_trigger_block(""))
        + len(_delivery_marker(str(first["message_id"])))
        + 1
        + len(intro)
        + sum(len(header) for header in headers)
        + len(separator) * (count - 1)
    )
    share = max(0, (_RESULT_BATCH_CHARS - overhead) // count)
    sections = separator.join(
        header + _clip_middle(str(message["content"]).strip(), share)
        for header, message in zip(headers, messages)
    )
    sources = [
        source
        for message in messages
        for source in (message.get("payload") or {}).get("citation_sources") or []
    ]
    # A quiet answer to a batch still reaches the user when any part waits on them.
    kind = next(
        (
            message["kind"]
            for message in messages
            if message.get("kind")
            in ("task_blocked_notification", "session_waiting_notification")
        ),
        first.get("kind"),
    )
    return {
        **first,
        "kind": kind,
        "content": intro + sections,
        "payload": {**(first.get("payload") or {}), "citation_sources": sources},
    }


@dataclass
class AgentReply:
    """The final answer of a turn an inbox message started."""

    text: str
    citation_sources: list[dict[str, Any]] = field(default_factory=list)


def route_subagent_reply(message: dict[str, Any], reply: AgentReply) -> bool:
    """Send a sub-agent's answer to its parent's message back to the parent.

    Returns True when the reply was queued; replies from any other agent stay
    in that agent's own chat, as before.
    """
    if message.get("kind", "agent_message") != "agent_message":
        return False
    from suzent.core.subagent_runner import is_subagent_of, queue_subagent_reply

    target = get_database().get_chat(str(message["target_chat_id"]))
    if not is_subagent_of(target, message.get("sender_chat_id")):
        return False
    queue_subagent_reply(
        target,
        message_id=str(message["message_id"]),
        request=str(message.get("content") or ""),
        reply_text=reply.text,
        citation_sources=reply.citation_sources,
    )
    return True


def _route_reply(message: dict[str, Any], reply: AgentReply) -> None:
    """Send a turn's answer back to whoever asked: a parent agent, or Regent."""
    if route_subagent_reply(message, reply):
        return
    from suzent.core.focal_agent import route_focal_reply

    route_focal_reply(message, reply.text)


class AgentInboxDispatcher:
    """Claims durable inbox rows and delivers them as background chat turns."""

    def __init__(
        self,
        poll_interval_seconds: float = _POLL_INTERVAL_SECONDS,
        max_concurrent_deliveries: int = _MAX_CONCURRENT_DELIVERIES,
        lease_seconds: int = _LEASE_SECONDS,
        result_batch_window_seconds: float = _RESULT_BATCH_WINDOW_SECONDS,
    ):
        self.poll_interval_seconds = poll_interval_seconds
        self.max_concurrent_deliveries = max_concurrent_deliveries
        self.lease_seconds = lease_seconds
        self.result_batch_window_seconds = result_batch_window_seconds
        self.worker_id = f"{os.getpid()}-{uuid.uuid4().hex[:12]}"
        self._running = False
        self._task: Optional[asyncio.Task[None]] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._wake_event = asyncio.Event()
        self._deliveries: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._loop = asyncio.get_running_loop()
        self._task = asyncio.create_task(
            self._run(), name=f"agent_inbox_{self.worker_id}"
        )
        self._task.add_done_callback(self._run_finished)
        logger.info("Agent inbox dispatcher started")

    def _run_finished(self, task: asyncio.Task[None]) -> None:
        if task.cancelled() or (error := task.exception()) is None:
            return
        # An unobserved task dies silently, and messages then queue up with
        # nothing to say why. Clearing _running also lets start() run again.
        self._running = False
        logger.error(
            "Agent inbox dispatcher stopped unexpectedly: {}\n{}",
            error,
            "".join(traceback.format_exception(error)),
        )

    async def stop(self) -> None:
        self._running = False
        self._wake_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        deliveries = list(self._deliveries)
        for delivery in deliveries:
            delivery.cancel()
        await asyncio.gather(*deliveries, return_exceptions=True)
        logger.info("Agent inbox dispatcher stopped")

    def notify(self) -> None:
        """Wake the local worker after a producer inserts a message."""
        loop = self._loop
        try:
            current = asyncio.get_running_loop()
        except RuntimeError:
            current = None
        # Producers also run in worker threads; asyncio.Event is not thread-safe.
        if loop is None or loop is current or loop.is_closed():
            self._wake_event.set()
        else:
            loop.call_soon_threadsafe(self._wake_event.set)

    async def _run(self) -> None:
        while self._running:
            try:
                delivered_any = await self._drain_available()
            except Exception as exc:  # noqa: BLE001 - this loop is the only worker
                # A claim can fail on a transient SQLite lock. Ending the task
                # here would stop every later delivery until restart while the
                # rows sat queued, so back off one poll interval and claim
                # again. Sleeping rather than waiting on the wake event keeps
                # a stream of new messages from turning this into a busy loop.
                logger.warning("Agent inbox claim failed, retrying: {}", exc)
                await asyncio.sleep(self.poll_interval_seconds)
                continue
            if delivered_any:
                continue
            try:
                await asyncio.wait_for(
                    self._wake_event.wait(), timeout=self.poll_interval_seconds
                )
            except asyncio.TimeoutError:
                pass
            finally:
                self._wake_event.clear()

    async def _drain_available(self) -> bool:
        """Start a delivery for each claimable message while slots are free.

        Returns without waiting for the deliveries; each one wakes the loop
        when it finishes, since its chat's next message may then be claimable.
        """
        started_any = False
        while self._running and len(self._deliveries) < self.max_concurrent_deliveries:
            message = await asyncio.to_thread(
                get_database().claim_next_agent_message,
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
            )
            if message is None:
                return started_any
            started_any = True
            delivery = asyncio.create_task(
                self._deliver_claimed(message),
                name=f"agent_inbox_delivery_{message['message_id']}",
            )
            self._deliveries.add(delivery)
            delivery.add_done_callback(self._delivery_finished)
        return started_any

    def _delivery_finished(self, delivery: asyncio.Task[None]) -> None:
        self._deliveries.discard(delivery)
        self._wake_event.set()

    async def _keep_lease(self, message_id: str) -> None:
        """Renew the lease until cancelled, so a long turn is not claimed twice."""
        while True:
            await asyncio.sleep(self.lease_seconds / 3)
            try:
                renewed = await asyncio.to_thread(
                    get_database().renew_agent_message_lease,
                    message_id,
                    worker_id=self.worker_id,
                    lease_seconds=self.lease_seconds,
                )
            except Exception as exc:
                logger.warning(
                    "Could not renew the lease on agent message {}: {}",
                    message_id,
                    exc,
                )
                continue
            if not renewed:
                logger.warning("Lost the lease on agent message {}", message_id)
                return

    async def _deliver_claimed(self, message: dict[str, Any]) -> None:
        lease_keepers = [
            asyncio.create_task(self._keep_lease(str(message["message_id"])))
        ]
        try:
            batch = [message]
            if kinds := _batch_kinds(message):
                siblings = await self._claim_result_siblings(message, kinds)
                lease_keepers.extend(
                    asyncio.create_task(self._keep_lease(str(sibling["message_id"])))
                    for sibling in siblings
                )
                batch.extend(siblings)
            await self._deliver_claimed_leased(batch)
        finally:
            for lease_keeper in lease_keepers:
                lease_keeper.cancel()

    async def _claim_result_siblings(
        self, message: dict[str, Any], kinds: frozenset[str] = _TASK_RESULT_KINDS
    ) -> list[dict[str, Any]]:
        """Lease the target's other messages of *kinds* so one turn takes them all."""
        if kinds is _TASK_RESULT_KINDS and self.result_batch_window_seconds > 0:
            await asyncio.sleep(self.result_batch_window_seconds)
        try:
            siblings = await asyncio.to_thread(
                get_database().claim_agent_messages_for_target,
                str(message["target_chat_id"]),
                kinds=kinds,
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
                limit=_MAX_RESULT_BATCH - 1,
            )
        except Exception as exc:
            logger.warning(
                "Could not batch task results for {}: {}",
                message["target_chat_id"],
                exc,
            )
            return []
        if siblings:
            logger.debug(
                "Batched {} task result(s) for {} into one wakeup",
                len(siblings) + 1,
                message["target_chat_id"],
            )
        return siblings

    @staticmethod
    def _wakeup_suppressed(message: dict[str, Any]) -> bool:
        if message.get("kind") != "background_task_result":
            return False
        from suzent.core.background_commands import get_background_commands

        return get_background_commands().suppress_wakeup(
            (message.get("payload") or {}).get("task_id", "")
        )

    def _release_for_retry(self, message: dict[str, Any], exc: Exception) -> None:
        message_id = str(message["message_id"])
        retry_cap = 3600 if message.get("transport") == "suzent_peer" else 60
        retry_delay = min(retry_cap, 2 ** int(message.get("attempts", 1)))
        get_database().retry_agent_message(
            message_id,
            worker_id=self.worker_id,
            error=str(exc),
            retry_delay_seconds=retry_delay,
        )
        logger.error(
            "Agent inbox delivery {} failed: {}\n{}",
            message_id,
            exc,
            "".join(traceback.format_exception(exc)),
        )

    async def _deliver_claimed_leased(self, batch: list[dict[str, Any]]) -> None:
        """Deliver leased rows for one target, all of them in a single turn."""
        waiting: list[dict[str, Any]] = []
        for message in batch:
            message_id = str(message["message_id"])
            try:
                if message.get(
                    "transport", "local"
                ) == "local" and await asyncio.to_thread(
                    self._was_already_persisted, message
                ):
                    # The turn ran but this row was never acknowledged, perhaps
                    # because queueing the reply failed. Routing is idempotent,
                    # so send whatever answer the turn wrote.
                    reply = await asyncio.to_thread(self._persisted_reply, message)
                    if reply is not None:
                        await asyncio.to_thread(_route_reply, message, reply)
                    await asyncio.to_thread(
                        get_database().acknowledge_agent_message,
                        message_id,
                        worker_id=self.worker_id,
                    )
                elif self._wakeup_suppressed(message):
                    await asyncio.to_thread(
                        get_database().acknowledge_agent_message,
                        message_id,
                        worker_id=self.worker_id,
                    )
                else:
                    waiting.append(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await asyncio.to_thread(self._release_for_retry, message, exc)
        if not waiting:
            return

        try:
            await self._deliver(
                waiting[0] if len(waiting) == 1 else _combine_task_results(waiting)
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            for message in waiting:
                await asyncio.to_thread(self._release_for_retry, message, exc)
            return
        for message in waiting:
            if not await asyncio.to_thread(
                get_database().acknowledge_agent_message,
                str(message["message_id"]),
                worker_id=self.worker_id,
            ):
                logger.warning(
                    "Agent inbox delivery {} completed after its lease changed",
                    message["message_id"],
                )

    async def _deliver(self, message: dict[str, Any]) -> None:
        """Dispatch a leased row through its configured transport."""
        transport = str(message.get("transport") or "local")
        if transport == "local":
            reply = await self._run_target_turn(message)
            if reply is not None:
                await asyncio.to_thread(_route_reply, message, reply)
                from suzent.core.focal_agent import announce_focal_reply

                await asyncio.to_thread(announce_focal_reply, message, reply.text)
            return
        if transport == "suzent_peer":
            from suzent.nodes.agent_transport import get_peer_agent_transport

            await get_peer_agent_transport().deliver(message)
            return
        raise RuntimeError(f"Unsupported agent message transport '{transport}'")

    @staticmethod
    async def _race_with_run_end(control: Any, event: asyncio.Event) -> bool:
        """Wait for `event`, giving up if the run ends first. True if it fired."""
        if event.is_set():
            return True
        waiters = [
            asyncio.ensure_future(event.wait()),
            asyncio.ensure_future(control.completed_event.wait()),
        ]
        try:
            await asyncio.wait(waiters, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for waiter in waiters:
                waiter.cancel()
        return event.is_set()

    async def _inject_into_live_run(
        self,
        control: Any,
        message: dict[str, Any],
        content: str,
        citation_sources: list[dict[str, Any]],
    ) -> bool:
        """Deliver `content` into the target's in-flight turn.

        Unlike a steer, this tears nothing down: the run picks the message up at
        its next model request (or as a redirect if it would otherwise end), so
        the work already done in that turn is kept. Returns True only once the
        message is durably stored -- an unconfirmed injection falls back to
        running a fresh turn, which is slower but loses nothing.
        """
        inject = getattr(control, "inject", None)
        if inject is None:
            return False

        from suzent.core.system_reminder import wrap_in_system_reminder

        payload = wrap_in_system_reminder(content, display_trigger=content)

        # Adopt the sender's sources before the text citing them lands: the run
        # imported its own at setup and will not look again.
        import_citations = getattr(control, "import_citations", None)
        if import_citations is not None and citation_sources:
            try:
                import_citations(list(citation_sources))
            except Exception as exc:
                logger.warning("Could not import citation sources mid-run: {}", exc)

        enqueue_id = inject(payload)
        if not enqueue_id:
            return False

        if not await self._race_with_run_end(
            control, control.injection_delivered(enqueue_id)
        ):
            return False

        # Delivery is an in-memory fact. Acking the durable inbox row on it alone
        # would lose the message for good if the process died before the run
        # wrote that history out, so wait for the checkpoint that stores it --
        # or, if the turn ended first, confirm against the database directly.
        if await self._race_with_run_end(
            control, control.injection_persisted(enqueue_id)
        ):
            return True
        return await asyncio.to_thread(self._was_already_persisted, message)

    @staticmethod
    def _persisted_reply(message: dict[str, Any]) -> Optional[AgentReply]:
        """The answer the target already wrote to ``message``, if any."""
        from suzent.database.search import sanitize_messages

        chat = get_database().get_chat(str(message["target_chat_id"]))
        messages = (chat.messages or []) if chat is not None else []
        marker = _delivery_marker(str(message["message_id"]))
        start = next(
            (
                index
                for index, stored in enumerate(messages)
                if marker in json.dumps(stored, ensure_ascii=False)
            ),
            None,
        )
        if start is None:
            return None
        answer = None
        for record in sanitize_messages(messages):
            if record["index"] <= start:
                continue
            if record["role"] != "assistant":
                break
            answer = record["text"]
        return AgentReply(text=answer) if answer is not None else None

    def _was_already_persisted(self, message: dict[str, Any]) -> bool:
        chat = get_database().get_chat(str(message["target_chat_id"]))
        if chat is None:
            raise RuntimeError(
                f"Target agent '{message['target_chat_id']}' no longer exists"
            )
        marker = _delivery_marker(str(message["message_id"]))
        return marker in json.dumps(chat.messages or [], ensure_ascii=False)

    async def _run_target_turn(self, message: dict[str, Any]) -> Optional[AgentReply]:
        """Deliver ``message`` to its target and return the turn's reply.

        None means the message joined a turn already in flight, whose answer is
        that turn's to give.
        """
        from suzent.agent_manager import build_agent_config
        from suzent.core.chat_processor import ChatProcessor
        from suzent.core.stream_registry import (
            get_background_turn_lock,
            producing_run,
            register_background_stream,
            stream_controls,
            unregister_background_stream,
        )

        target_chat_id = str(message["target_chat_id"])
        target_chat = await asyncio.to_thread(get_database().get_chat, target_chat_id)
        if target_chat is None:
            raise RuntimeError(f"Target agent '{target_chat_id}' no longer exists")

        sender = None
        sender_chat_id = message.get("sender_chat_id")
        if sender_chat_id:
            sender = await asyncio.to_thread(
                get_database().get_chat, str(sender_chat_id)
            )
        payload = message.get("payload") or {}
        sender_label = str(
            payload.get("sender_label")
            or (sender.title if sender is not None else sender_chat_id or "system")
        )
        sender_reference = str(
            payload.get("sender_agent_id") or sender_chat_id or "system"
        )
        marker = _delivery_marker(str(message["message_id"]))
        is_task_result = message.get("kind") in {
            "subagent_result",
            "background_task_result",
        }
        if is_task_result:
            # Background task completion is an autonomous trigger, like cron and
            # heartbeat, rather than a new utterance from the user. Keep the
            # durable marker inside the reminder so retries remain idempotent,
            # and ahead of the result, since the reminder budget cuts the tail.
            delivered_content = f"{marker}\n{message['content']}"
        else:
            delivered_content = (
                f"[Agent message from {sender_label} ({sender_reference})]\n"
                f"{marker}\n{message['content']}"
            )

        base_config = dict(target_chat.config or {})
        runtime = base_config.get("runtime", "native")
        subagent_runtime = base_config.get("subagent_runtime", "native")
        base_config["interaction_profile"] = "headless"
        if message.get("kind") == "remote_agent_message":
            base_config["permission_mode"] = "auto"
        config_override = build_agent_config(
            base_config, require_social_tool=False, from_client=True
        )

        attachments = list(payload.get("attachments") or [])

        async with get_background_turn_lock(target_chat_id):
            control = stream_controls.get(target_chat_id)
            if control is not None and not control.completed_event.is_set():
                # The target is mid-turn. Hand text-only messages to that turn rather
                # than waiting it out: a parent busy for longer than the old 120s cap
                # is working, not stuck. Messages carrying file/image attachments wait
                # for a fresh turn so binary content & uploads are properly delivered.
                if not attachments and await self._inject_into_live_run(
                    control,
                    message,
                    delivered_content,
                    list(payload.get("citation_sources") or []),
                ):
                    return None
                await asyncio.wait_for(
                    control.completed_event.wait(),
                    timeout=_BUSY_TARGET_WAIT_SECONDS,
                )
                # The turn may have ended because the user stopped it, which
                # silences its commands' results: starting a turn for one now
                # would undo the stop.
                if self._wakeup_suppressed(message):
                    return None

            if runtime == "acp" or subagent_runtime == "acp":
                from suzent.acp.runtime import run_acp_turn_text

                acp_file_mentions = [
                    {"path": str(item["source_path"]), "type": "file"}
                    for item in attachments
                    if isinstance(item, dict) and item.get("source_path")
                ] or None

                # A background stream lets the desktop attach to this turn, the
                # only place an Ask-mode permission request can be answered.
                stream_queue = register_background_stream(target_chat_id)
                errors: list[str] = []
                try:
                    with producing_run(stream_queue.replay):
                        text = await run_acp_turn_text(
                            target_chat_id,
                            "",
                            config_override,
                            stream_queue,
                            file_mentions=acp_file_mentions,
                            system_reminders=[delivered_content],
                            errors_out=errors,
                        )
                finally:
                    unregister_background_stream(target_chat_id, stream_queue)
                text = text or ""
                # An empty reply is acknowledged and dropped, so a turn that
                # never ran would leave the sender waiting with no word back.
                if not text.strip() and errors:
                    text = f"[The ACP agent could not run this: {errors[-1]}]"
                return AgentReply(text=text)

            reply_sources: list[dict[str, Any]] = []
            text = await ChatProcessor().process_background_turn(
                chat_id=target_chat_id,
                user_id=CONFIG.user_id,
                message_content="",
                files=attachments or None,
                config_override=config_override,
                system_reminders=[delivered_content],
                incoming_citation_sources=list(payload.get("citation_sources") or []),
                citation_sources_out=reply_sources,
            )
            return AgentReply(text=text or "", citation_sources=reply_sources)


_dispatcher: Optional[AgentInboxDispatcher] = None


def get_agent_inbox_dispatcher() -> AgentInboxDispatcher:
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = AgentInboxDispatcher()
    return _dispatcher


# Strong references to turns whose waiting sender gave up, so the event loop
# does not collect them before they finish and route their reply.
_detached_turns: set[asyncio.Task] = set()


def _finish_detached_turn(message: dict[str, Any], turn: asyncio.Task) -> None:
    _detached_turns.discard(turn)
    if turn.cancelled():
        return
    if (error := turn.exception()) is not None:
        logger.warning(
            "Agent message {} failed after its sender stopped waiting: {}",
            message["message_id"],
            error,
        )
        return
    if (reply := turn.result()) is None:
        return
    try:
        _route_reply(message, reply)
    except Exception as exc:
        logger.warning(
            "Could not route reply to agent message {}: {}", message["message_id"], exc
        )


async def deliver_and_wait(
    *, sender_chat_id: str, target_chat_id: str, content: str
) -> Optional[AgentReply]:
    """Run the target's turn now and return its reply, skipping the queue.

    A sender waiting on the dispatcher from inside a turn the dispatcher is
    running would hold one of its delivery slots for the whole wait, and with
    every slot held that way it would wait on itself.
    A cancelled wait leaves the turn running, and a sub-agent's reply then
    reaches its parent the way a queued message's would.
    """
    message = {
        "message_id": f"msg_{uuid.uuid4().hex}",
        "sender_chat_id": sender_chat_id,
        "target_chat_id": target_chat_id,
        "content": content,
        "kind": "agent_message",
        "payload": {},
    }
    turn = asyncio.create_task(
        get_agent_inbox_dispatcher()._run_target_turn(message),
        name=f"agent_message_{message['message_id']}",
    )
    try:
        return await asyncio.shield(turn)
    except asyncio.CancelledError:
        _detached_turns.add(turn)
        turn.add_done_callback(partial(_finish_detached_turn, message))
        raise


def enqueue_agent_message(
    *,
    target_chat_id: str,
    content: str,
    sender_chat_id: Optional[str],
    message_id: Optional[str] = None,
    transport: str = "local",
    destination_peer_id: Optional[str] = None,
    kind: str = "agent_message",
    payload: Optional[dict[str, Any]] = None,
    max_attempts: int = 5,
) -> tuple[dict[str, Any], bool]:
    """Persist one message and wake the local dispatcher when it is running."""
    resolved_id = message_id or f"msg_{uuid.uuid4().hex}"
    record, created = get_database().enqueue_agent_message(
        message_id=resolved_id,
        sender_chat_id=sender_chat_id,
        target_chat_id=target_chat_id,
        content=content,
        transport=transport,
        destination_peer_id=destination_peer_id,
        kind=kind,
        payload=payload,
        max_attempts=max_attempts,
    )
    if created:
        get_agent_inbox_dispatcher().notify()
        try:
            from suzent.core.mailbox import record_agent_message

            record_agent_message(record)
        except Exception as exc:
            logger.warning(
                "Could not record agent message {} in the Mailbox: {}", resolved_id, exc
            )
    return record, created
