"""
Heartbeat Runner: agent check-ins that run inside a live conversation.

Timing lives in :mod:`suzent.core.scheduler` -- a heartbeat is a scheduled task
row like any other. What stays here is *execution*: how to take a background
turn in a chat someone may be using, tell an answer worth showing from a
routine all-clear, and roll a quiet check back out of the transcript.

That executor is generic (:meth:`HeartbeatRunner.run_bound_turn`), so any
chat-bound scheduled task reuses it. Heartbeats themselves keep one extra step:
they are announced as *pending* first, giving an attached frontend the chance
to claim and stream the turn before the server runs it headlessly.
"""

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Sequence

from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolSearchCallPart

from suzent.config import CONFIG
from suzent.core.base_brain import BaseBrain, get_active
from suzent.database import get_database
from suzent.logger import get_logger
from suzent.core.stream_registry import emit_bus_event, stream_controls

logger = get_logger(__name__)

HEARTBEAT_OK = "HEARTBEAT_OK"
# A quiet reply may wrap the token in a short aside; anything longer is a report.
_QUIET_ASIDE_CHARS = 300

# Tools that only look things up. A quiet turn that called nothing else can be
# dropped without the agent forgetting anything it did.
_OBSERVING_TOOL_NAMES = frozenset(
    {
        "read_file",
        "glob_search",
        "grep_search",
        "web_search",
        "webpage_fetch",
        "memory_search",
        "session_search",
        "agent_list",
        "agent_read",
        "skill_execute",
    }
)


def is_quiet_reply(text: str) -> bool:
    """Whether an answer is the agreed "nothing to report" token.

    Heartbeats, quiet scheduled tasks and Regent's wake-ups all answer with the
    same token, so one rule decides for every one of them that a reply needs
    no notification and no unread badge.
    """
    text = (text or "").strip()
    if text.startswith(HEARTBEAT_OK):
        aside = text[len(HEARTBEAT_OK) :]
    elif text.endswith(HEARTBEAT_OK):
        aside = text[: -len(HEARTBEAT_OK)]
    else:
        return False
    return len(aside.strip()) <= _QUIET_ASIDE_CHARS


def turn_acted(messages: Sequence[Any]) -> bool:
    """Whether a turn called a tool that does more than look something up.

    Rolling such a turn back would erase what the agent did from its own
    history: a check-in that nudged a session and then reported nothing would
    nudge it again next time, with no memory of the first.
    """
    return any(
        isinstance(part, ToolCallPart)
        and not isinstance(part, ToolSearchCallPart)
        and part.tool_name not in _OBSERVING_TOOL_NAMES
        for message in messages
        if isinstance(message, ModelResponse)
        for part in message.parts
    )


class ChatBusyError(RuntimeError):
    """The chat a background turn is bound to already has a run in progress."""


def get_active_heartbeat() -> Optional["HeartbeatRunner"]:
    """Return the active HeartbeatRunner instance, or None."""
    return get_active(HeartbeatRunner)


class HeartbeatRunner(BaseBrain):
    """
    Executes agent turns inside persistent chats, for heartbeats and for any
    other chat-bound scheduled task. Reads the per-session heartbeat.md as a
    checklist. Suppresses HEARTBEAT_OK responses.
    """

    _brain_name = "HeartbeatRunner"

    def __init__(self, interval_minutes: int = 1):
        super().__init__()
        # Kept for status reporting only: the scheduler's tick is the real
        # resolution now that it owns heartbeat timing.
        self.polling_interval_minutes = interval_minutes
        self._enabled = False
        self._last_run_at: Optional[datetime] = None
        self._last_result: Optional[str] = None
        self._last_error: Optional[str] = None
        # Retained as an empty dict for legacy chat_routes compatibility.
        self._pending_heartbeats: Dict[str, float] = {}
        # Chats currently executing a heartbeat turn.
        self._running_heartbeats: set[str] = set()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _emit_status(self, chat_id: Optional[str] = None) -> None:
        """Broadcast live heartbeat status changes on the owning event-loop thread."""
        try:
            payload: dict[str, Any] = {
                "event": "heartbeat_status",
                "chat_id": chat_id,
                "status": self.get_status(chat_id),
            }
            emit_bus_event(payload)
        except Exception as e:
            logger.debug(f"Could not broadcast heartbeat status for {chat_id}: {e}")

    async def emit_status(self, chat_id: Optional[str] = None) -> None:
        """Fetch status off-loop, then broadcast on the owning event-loop thread."""
        try:
            status = await asyncio.to_thread(self.get_status, chat_id)
            payload: dict[str, Any] = {
                "event": "heartbeat_status",
                "chat_id": chat_id,
                "status": status,
            }
            emit_bus_event(payload)
        except Exception as e:
            logger.debug(f"Could not broadcast heartbeat status for {chat_id}: {e}")

    async def start(self):
        """Register as the active runner. The scheduler drives the clock."""
        from suzent.core.base_brain import _registry

        _registry[type(self)] = self

        self._enabled = True
        self._running = True
        logger.info("HeartbeatRunner started (scheduler-driven).")

    async def enable(self):
        """Allow due heartbeats to run."""
        self._enabled = True
        self._running = True
        logger.info("HeartbeatRunner enabled.")
        from suzent.core.focal_agent import FOCAL_CHAT_ID

        await self.emit_status(FOCAL_CHAT_ID)

    async def disable(self):
        """Stop running heartbeats; scheduled rows stay armed but are skipped."""
        self._enabled = False
        self._running = False
        self._pending_heartbeats.clear()
        logger.info("HeartbeatRunner disabled.")
        from suzent.core.focal_agent import FOCAL_CHAT_ID

        await self.emit_status(FOCAL_CHAT_ID)

    @staticmethod
    def _next_run_iso(db, chat_id: str) -> Optional[str]:
        """Return the scheduler's next fire time for this chat's heartbeat, if armed."""
        finder = getattr(db, "find_cron_job_by_source", None)
        if finder is None:
            return None
        try:
            row = finder("heartbeat", chat_id)
        except Exception:
            return None
        if row is None or not getattr(row, "active", False):
            return None
        nxt = getattr(row, "next_run_at", None)
        if nxt is None:
            return None
        if isinstance(nxt, datetime):
            if nxt.tzinfo is None:
                return nxt.astimezone().isoformat()
            return nxt.isoformat()
        return str(nxt)

    def get_status(self, chat_id: Optional[str] = None) -> dict:
        """Return system status or specific chat status if requested."""
        if chat_id:
            db = get_database()
            chat = db.get_chat(chat_id)
            if not chat:
                return {
                    "enabled": False,
                    "running": self._running,
                    "runner_enabled": self._enabled,
                    "is_running": False,
                    "chat_busy": False,
                    "interval_minutes": 30,
                    "heartbeat_instructions": "",
                    "last_run_at": None,
                    "next_run_at": None,
                    "last_result": None,
                    "last_error": None,
                    "last_outcome": None,
                    "last_outcome_reason": None,
                }
            cfg = chat.config or {}

            instructions = self.read_instructions(chat_id)
            is_hb_running = chat_id in self._running_heartbeats
            enabled = bool(cfg.get("heartbeat_enabled", False))

            return {
                "enabled": enabled,
                "running": self._running,
                "runner_enabled": self._enabled,
                "is_running": is_hb_running,
                "chat_busy": chat_id in stream_controls and not is_hb_running,
                "interval_minutes": cfg.get("heartbeat_interval_minutes", 30),
                "heartbeat_instructions": instructions,
                "last_run_at": cfg.get("heartbeat_last_run_at"),
                "next_run_at": self._next_run_iso(db, chat_id) if enabled else None,
                "last_result": cfg.get("heartbeat_last_result"),
                # Per chat and persisted: the runner-wide error named whichever
                # chat failed last and was gone after a restart.
                "last_error": cfg.get("heartbeat_last_error"),
                "last_outcome": cfg.get("heartbeat_last_outcome"),
                "last_outcome_reason": cfg.get("heartbeat_last_outcome_reason"),
                "heartbeat_due": chat_id in self._pending_heartbeats,
            }

        db = get_database()
        active_chats = db.get_active_heartbeats()
        sessions = []
        for chat in active_chats:
            cfg = chat.config or {}
            sessions.append(
                {
                    "chat_id": chat.id,
                    "title": chat.title,
                    "interval_minutes": cfg.get("heartbeat_interval_minutes", 30),
                    "last_run_at": cfg.get("heartbeat_last_run_at"),
                    "next_run_at": self._next_run_iso(db, chat.id),
                    "last_outcome": cfg.get("heartbeat_last_outcome"),
                    "last_error": cfg.get("heartbeat_last_error"),
                    "is_running": (
                        chat.id in self._running_heartbeats
                        or chat.id in stream_controls
                    ),
                    "unread_count": cfg.get("unread_count", 0),
                }
            )

        return {
            "enabled": self._enabled,
            "running": self._running,
            "polling_interval": self.polling_interval_minutes,
            "active_sessions": sessions,
            "last_run_at": self._last_run_at.isoformat() if self._last_run_at else None,
            "last_error": self._last_error,
        }

    def read_instructions(self, chat_id: str) -> str:
        """Read a chat's heartbeat.md checklist, or '' when it has none."""
        hb_path = get_database().get_project_dir(chat_id) / "heartbeat.md"
        if not hb_path.exists():
            return ""
        try:
            return hb_path.read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"Error reading heartbeat.md for chat {chat_id}: {e}")
            return ""

    def mark_heartbeat_pending(self, chat_id: str) -> None:
        """Dispatch a due heartbeat immediately on the backend.

        Called by the scheduler when a heartbeat row comes due. Live state
        changes are pushed to attached frontends over the event bus rather than
        waiting for a frontend pickup window.
        """
        if not self._enabled:
            return
        if chat_id in self._running_heartbeats or chat_id in stream_controls:
            return

        instructions = self.read_instructions(chat_id)
        from suzent.core.focal_agent import (
            focal_heartbeat_decision,
            is_focal_chat_id,
            record_skipped_heartbeat,
        )

        if is_focal_chat_id(chat_id):
            should_run, skip_reason = focal_heartbeat_decision(instructions)
            if not should_run:
                self._last_run_at = datetime.now(timezone.utc)
                record_skipped_heartbeat(reason=skip_reason or "no_new_findings")
                self._emit_status(chat_id)
                return

        asyncio.create_task(
            self._run_chat_heartbeat(chat_id, instructions, get_database())
        )

    async def trigger_now(self, chat_id: str) -> str:
        """Run a heartbeat for a chat right now, bypassing its schedule.

        Returns one of ``"started"``, ``"already_running"``, ``"busy"``, or
        ``"not_found"``.
        """
        db = get_database()
        if not db.get_chat(chat_id):
            return "not_found"
        if chat_id in self._running_heartbeats:
            return "already_running"
        if chat_id in stream_controls:
            return "busy"
        asyncio.create_task(
            self._run_chat_heartbeat(chat_id, self.read_instructions(chat_id), db)
        )
        return "started"

    async def _run_chat_heartbeat(self, chat_id: str, instructions: str, db):
        """Run a heartbeat check and publish anything it found."""
        if chat_id in self._running_heartbeats or chat_id in stream_controls:
            logger.debug(f"Heartbeat skipped for {chat_id}: stream already active")
            return

        self._running_heartbeats.add(chat_id)
        now_utc = datetime.now(timezone.utc)
        self._last_run_at = now_utc

        # Update last_run_at early to avoid duplicate rapid ticks (single-session write)
        try:
            from sqlmodel import Session
            from sqlalchemy.orm.attributes import flag_modified
            from suzent.database import ChatModel

            with Session(db.engine) as session:
                chat = session.get(ChatModel, chat_id)
                if chat:
                    chat.config["heartbeat_last_run_at"] = now_utc.isoformat()
                    chat.config.pop("heartbeat_last_result", None)  # clear stale result
                    chat.updated_at = datetime.now()
                    flag_modified(chat, "config")
                    db.commit_chat_changes(session, [chat_id])
        except Exception as e:
            logger.error(f"Failed to update heartbeat_last_run_at: {e}")

        self._emit_status(chat_id)

        try:
            response_text = await self.run_bound_turn(
                chat_id,
                self.build_heartbeat_reminder(chat_id, instructions),
                suppress_ok=True,
                heartbeat_approvals=True,
            )
            self._last_error = None
            from suzent.core.focal_agent import record_focal_heartbeat_done

            record_focal_heartbeat_done(chat_id)

            if not response_text:
                logger.debug(f"Heartbeat OK ({chat_id}) -- nothing needs attention")
                self._last_result = HEARTBEAT_OK
                db.merge_chat_config(
                    chat_id,
                    {
                        "heartbeat_last_error": None,
                        "heartbeat_last_outcome": "ok",
                        "heartbeat_last_outcome_reason": None,
                    },
                )
                return

            self._last_result = response_text
            logger.info(f"Heartbeat alert ({chat_id}): {response_text[:100]}")

            # Persist result per-session so the frontend can inspect it.
            try:
                db.merge_chat_config(
                    chat_id,
                    {
                        "heartbeat_last_error": None,
                        "heartbeat_last_result": response_text,
                        "heartbeat_last_outcome": "alert",
                        "heartbeat_last_outcome_reason": response_text.strip()[:200],
                    },
                )
            except Exception as _e:
                logger.warning(f"Failed to persist heartbeat_last_result: {_e}")

            db.set_last_result_at(chat_id)

            self._announce(chat_id, response_text, db)

        except ChatBusyError:
            logger.debug(f"Heartbeat skipped for {chat_id}: chat became busy")
            try:
                db.merge_chat_config(
                    chat_id,
                    {
                        "heartbeat_last_outcome": "busy",
                        "heartbeat_last_outcome_reason": "chat_busy",
                    },
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Heartbeat execution failed for {chat_id}: {e}")
            self._last_error = str(e)
            try:
                db.merge_chat_config(
                    chat_id,
                    {
                        "heartbeat_last_error": str(e)[:500],
                        "heartbeat_last_outcome": "error",
                        "heartbeat_last_outcome_reason": str(e)[:200],
                    },
                )
            except Exception as record_error:
                logger.warning(f"Could not record heartbeat failure: {record_error}")
        finally:
            self._running_heartbeats.discard(chat_id)
            self._emit_status(chat_id)

    @staticmethod
    def _announce(chat_id: str, response_text: str, db) -> None:
        """Queue the alert for the desktop app, which may be closed or in the background."""
        from suzent.core.scheduler import get_active_scheduler

        scheduler = get_active_scheduler()
        if scheduler is None:
            return
        chat = db.get_chat(chat_id)
        title = chat.title if chat and chat.title else chat_id[:8]
        scheduler.add_notification(
            "heartbeat", response_text, title=title, chat_id=chat_id
        )

    @staticmethod
    def build_heartbeat_reminder(chat_id: str, instructions: str) -> str:
        """The check-in prompt: shared rules, Regent's guidance, the chat's checklist."""
        from suzent.core.focal_agent import focal_check_in_guidance, is_focal_chat_id
        from suzent.prompts import (
            HEARTBEAT_BASE_INSTRUCTIONS,
            HEARTBEAT_PROMPT_TEMPLATE,
        )

        guidance = focal_check_in_guidance() if is_focal_chat_id(chat_id) else ""
        extra_inst = "".join(
            f"\n\n{part}" for part in (guidance, instructions.strip()) if part
        )
        return HEARTBEAT_PROMPT_TEMPLATE.format(
            base_instructions=HEARTBEAT_BASE_INSTRUCTIONS, extra_instructions=extra_inst
        )

    async def run_bound_turn(
        self,
        chat_id: str,
        reminder: str,
        *,
        suppress_ok: bool = False,
        model_override: Optional[str] = None,
        heartbeat_approvals: bool = False,
        persist_to_chat: bool = False,
        answer_label: Optional[str] = None,
    ) -> str:
        """Run one background turn inside an existing chat.

        This is the executor behind every chat-bound scheduled task, heartbeats
        included. Returns the agent's answer, or "" when ``suppress_ok`` is set
        and the turn reported nothing worth surfacing -- in that case its
        messages are rolled back, so a quiet check leaves the conversation
        exactly as it found it.

        ``answer_label`` names the task an answer belongs to. A suppressible
        turn is never rebuilt into the transcript, so when nobody was streaming
        it there is nothing in the chat to show for it -- pass a label and an
        answer that is not a no-op gets written in under it. Heartbeats leave
        it unset: they have their own result channel in the chat's config.

        ``persist_to_chat`` decides whether the turn joins the conversation's
        visible transcript. A suppressible check must not: rollback owns its
        message state, and a persisted internal prompt would survive every
        failure path. A task that speaks for itself must, or its answer would
        be recorded as a successful run that nobody can see -- which is the
        whole point of binding it to a chat.

        ``heartbeat_approvals`` opts into the global heartbeat allow-list. It
        is off by default and only heartbeats pass it: those tools were
        approved for a check-in the user configured, and handing the same
        blanket approval to an arbitrary scheduled prompt -- including one the
        agent wrote for itself -- would widen it well past what was agreed to.

        Raises whatever the turn raises: the scheduler needs a failed run to
        look like a failure so it can retry.
        """
        if chat_id in stream_controls:
            # Raised, not an empty answer: "" means "ran and had nothing to say",
            # and a scheduled task that hears that is recorded as done -- a
            # one-shot reminder would be retired without ever firing.
            raise ChatBusyError(f"Chat {chat_id} has a run in progress")

        db = get_database()
        chat = db.get_chat(chat_id)
        # Note the message count so a suppressed turn can be rolled back to it.
        initial_message_count = len(chat.messages) if chat else 0

        response_text = await self._run_chat_turn(
            chat_id,
            reminder,
            model_override=model_override,
            heartbeat_approvals=heartbeat_approvals,
            persist_to_chat=persist_to_chat,
        )

        if suppress_ok:
            if not response_text or is_quiet_reply(response_text):
                self._rollback_heartbeat_messages(chat_id, initial_message_count, db)
                return ""
            if answer_label:
                self._record_bound_answer(
                    chat_id, response_text, initial_message_count, db, answer_label
                )

        return response_text

    def _record_bound_answer(
        self, chat_id: str, text: str, original_count: int, db, label: str
    ) -> None:
        """Write a suppressible turn's answer into the chat it was bound to.

        Ordering is the point: the answer is classified first and written
        second, so there is never a moment where the transcript holds a turn
        that a rollback still has to take back out. That window is what makes
        persist-then-roll-back fragile -- a failure in between strands the row.

        A turn someone was streaming already left a draft row behind, which is
        why this checks the message count instead of appending unconditionally.
        """
        try:
            chat = db.get_chat(chat_id)
            if chat and len(chat.messages) > original_count:
                return
            # A bare answer with no lead-in reads as the agent talking to
            # itself; the header says which task woke it, and matches the
            # wording cron triggers use so the two coalesce the same way.
            db.append_chat_message(
                chat_id,
                {"role": "system_triggered", "content": f"**Scheduled Task: {label}**"},
            )
            db.append_chat_message(chat_id, {"role": "assistant", "content": text})
        except Exception as e:
            logger.error(f"Failed to record scheduled task answer in {chat_id}: {e}")

    async def _run_chat_turn(
        self,
        chat_id: str,
        reminder: str,
        *,
        model_override: Optional[str] = None,
        heartbeat_approvals: bool = False,
        persist_to_chat: bool = False,
    ) -> str:
        from suzent.core.chat_processor import ChatProcessor

        processor = ChatProcessor()

        # Read global heartbeat_allowed_tools to determine approval policy.
        # Only a heartbeat gets them; see run_bound_turn.
        heartbeat_allowed_tools: list = []
        if heartbeat_approvals:
            try:
                from suzent.routes.heartbeat_routes import _load_heartbeat_config

                heartbeat_allowed_tools = (
                    _load_heartbeat_config().get("allowed_tools") or []
                )
            except Exception:
                pass

        config_override = self._build_config_override(
            heartbeat_allowed_tools, model_override=model_override
        )

        return await processor.process_background_turn(
            chat_id=chat_id,
            user_id=CONFIG.user_id,
            message_content="",
            config_override=config_override,
            # is_heartbeat gates message persistence (skip_messages) as well as
            # goal counting and trigger rows, so a turn meant to be seen has to
            # go through the ordinary path.
            is_heartbeat=not persist_to_chat,
            system_reminders=[reminder],
        )

    def _rollback_heartbeat_messages(self, chat_id: str, original_count: int, db):
        """Remove the heartbeat prompt and Ok response if no action was needed."""
        try:
            chat = db.get_chat(chat_id)
            if chat and len(chat.messages) > original_count:
                extra = len(chat.messages) - original_count
                # rewrite_chat_messages refreshes the sidebar summary + FTS index so
                # the rolled-back state doesn't leave a stale message count/preview.
                db.rewrite_chat_messages(
                    chat_id,
                    chat.messages[:original_count],
                    turn_count_delta=-1,
                )
                logger.debug(
                    f"Rolled back {extra} heartbeat messages from chat {chat_id}"
                )
            from suzent.memory.core_memory_pin import rewind_pins_after_rollback

            rewind_pins_after_rollback(chat_id)
        except Exception as e:
            logger.error(f"Failed to rollback heartbeat messages for {chat_id}: {e}")

    def _build_config_override(
        self,
        heartbeat_allowed_tools: list = None,
        *,
        model_override: Optional[str] = None,
    ) -> dict:
        from suzent.agent_manager import build_agent_config

        base: dict = {
            "memory_enabled": True,
            "permission_mode": "auto",
            "interaction_profile": "headless",
        }
        if model_override:
            base["model"] = model_override
        if heartbeat_allowed_tools:
            # Only auto-approve the explicitly allowed tools.
            base["tool_approval_policy"] = {
                tool: "always_allow" for tool in heartbeat_allowed_tools
            }
        return build_agent_config(base, require_social_tool=False)
