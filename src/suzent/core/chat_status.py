"""Where each chat stands for the user: waiting on them, running, idle or resolved.

The user owns one thing, resolving a chat. Everything else is read from what
the chat is doing: a question or approval it holds open, a task stuck on the
user, and, after each turn, the Decision model's read of whether the reply
leaves the next move to the user. Tasks stay the agent's own bookkeeping.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
    model_validator,
)

from suzent.core.regent_todos import (
    TodoDraft,
    record_turn,
    take_surface,
)
from suzent.database import get_database
from suzent.logger import get_logger

logger = get_logger(__name__)

type ChatState = Literal["waiting", "running", "idle", "resolved"]
type WaitingKind = Literal["question", "approval", "task", "reply"]
type TurnOutcome = Literal[
    "blocked_on_user", "optional_followup", "completed", "in_progress"
]

STATES: tuple[ChatState, ...] = ("waiting", "running", "idle", "resolved")
# Idle and resolved chats drop off the board once they have been quiet this long.
RECENT_WINDOW = timedelta(days=7)
# Soft reply-inferred waits decay automatically so unanswered polite follow-ups
# or superseded sessions do not pile up forever; hard waits (approval, question,
# blocked task) stay explicit until resolved.
REPLY_WAIT_TTL = timedelta(hours=48)
SUMMARY_MAX_CHARS = 160
REASON_MAX_CHARS = 120
# Generous headroom for 4-field multibyte/CJK JSON and reasoning models whose
# provider either maps reasoning_effort="none" to minimal thinking or drops the
# parameter on retry, charging thinking tokens against max_tokens (e.g. Gemini 3/4).
JUDGE_MAX_TOKENS = 2048
# Minimum margin required from a dedicated Decision model before flagging a
# chat as waiting on the user.
DECISION_MODEL_MIN_CONFIDENCE = 0.70

_INBOX_MARKER_RE = re.compile(r"<!--\s*suzent-agent-inbox:[^>]+-->\s*")

JUDGE_SYSTEM_PROMPT = (
    "You read the end of an AI agent's turn and classify where the work stands "
    "for the user.\n"
    "Classify turn_outcome as exactly one of:\n"
    '- "blocked_on_user": ONLY when ongoing work is genuinely paused and '
    "cannot proceed without the user — for example, the agent presented a "
    "plan or options for an assigned task and explicitly stopped to wait for "
    "the user's choice or sign-off (e.g. Option A vs B), needs missing "
    "credentials or facts only the user can provide, or asks approval before "
    "an irreversible action.\n"
    '- "optional_followup": the agent already answered or completed what was '
    "asked, and merely ended with a polite closing offer, optional next step, "
    "or open-ended brainstorming/discussion question (e.g. 'want me to push "
    "this?', 'should I paste the file here?', 'which direction would you like "
    "to explore next?', 'say the word and I will do X'). This is NOT waiting.\n"
    '- "completed": the agent finished the request with no pending blocker.\n'
    '- "in_progress": the agent reported interim progress and will carry on '
    "by itself (e.g. waiting on CI, sub-agents, or background commands).\n"
    "When TURN CONTEXT shows a Regent-dispatched task or an open bound task "
    "where the agent finished investigation/options and explicitly asked the "
    "user to choose or confirm before proceeding, classify as blocked_on_user.\n"
    "reason: when turn_outcome is blocked_on_user, a short phrase naming what "
    "the user must decide or provide; otherwise an empty string.\n"
    "summary: one plain sentence, at most 120 characters, on where the work "
    "stands now, written in the language the conversation uses.\n"
    "for_regent: Regent is the user's coordinator across all their chats and "
    "projects. When the USER'S LAST MESSAGE (written directly by the user, "
    "never a Regent dispatch) asks for something beyond this conversation "
    "(stop, change or check on other work, hand something to another chat or "
    "project, a standing rule for all their work), a short phrase saying what; "
    "otherwise an empty string. Work inside this conversation is never for "
    "Regent.\n"
    "to_review: true only when this turn finished concrete work the user should "
    "check or act on (a code change, a document, a report, a fix not yet merged). "
    "False for answers, explanations, small talk and interim progress.\n"
    "todo: fill it when turn_outcome is blocked_on_user or to_review is true, "
    "otherwise null. It becomes a card the user reads without opening the chat, "
    "in the language the conversation uses:\n"
    "- title: the decision as one short question, or what is ready to look at, "
    "at most 40 characters. Name the subject; never write 'this' or 'it' alone.\n"
    "- options: up to 3 short answers the user could give to move the work on, "
    "the one the agent recommends first, each a complete instruction on its own "
    "such as 'Open the PR'. Only choices the agent actually offered; empty when "
    "it offered none. Never add 'other' or 'open the chat'.\n"
    "- outcome: one sentence on what happens after the first option, only if the "
    "agent said so; otherwise an empty string.\n"
    "- facts: up to 5 {label, value} pairs the user needs to decide, such as "
    "test results, cost, or what was not checked. Copy them from the reply; never "
    "infer one. Include what is missing or failed, not only what went well.\n"
    'Respond with JSON only: {"turn_outcome": "blocked_on_user"|"optional_followup"|'
    '"completed"|"in_progress", "reason": str, "summary": str, "for_regent": str, '
    '"to_review": bool, "todo": {"title": str, "options": [str], "outcome": str, '
    '"facts": [{"label": str, "value": str}]} | null}'
)
# The user's own words kept per chat for Regent's view.
USER_WORDS_MAX_CHARS = 300


def is_tracked(chat_id: str, project_id: Optional[str], config: dict) -> bool:
    """Ordinary project conversations, not Regent, sub-agents, chat apps or dreams."""
    from suzent.core.focal_agent import is_focal_config

    return (
        bool(project_id)
        and not is_focal_config(chat_id, config)
        and not config.get("platform")
    )


def is_tracked_chat(chat: Any) -> bool:
    return chat is not None and is_tracked(chat.id, chat.project_id, chat.config or {})


def _as_utc(moment: Optional[datetime]) -> Optional[datetime]:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _clip(text: Any, limit: int) -> Optional[str]:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + "…"


def notify_chat_status_changed(chat_id: str) -> None:
    try:
        from suzent.core.stream_registry import emit_bus_event

        emit_bus_event({"event": "chat_status_changed", "chat_id": chat_id})
    except Exception as exc:
        logger.debug(f"Failed to emit chat status change: {exc}")


# ─── User actions and turn hooks ─────────────────────────────────────────────


def set_resolved(chat_id: str, resolved: bool) -> bool:
    """Resolve the chat for the user, or reopen it. False when the chat is gone."""
    fields: dict[str, Any] = {
        "resolved_at": datetime.now(timezone.utc) if resolved else None
    }
    if resolved:
        fields["waiting_on_user"] = False
        fields["waiting_reason"] = None
        fields["regent_told"] = None
    db = get_database()
    row = db.update_chat_status(chat_id, **fields)
    if row is None:
        return False
    if resolved:
        db.close_chat_todos(chat_id, "dismissed")
    notify_chat_status_changed(chat_id)
    return True


# Turns started per chat in this process, so a judgement of an earlier turn
# that finishes after a newer turn began is dropped instead of overwriting it.
_turns: dict[str, int] = {}


def begin_turn(chat_id: str, typed_message: str = "") -> int:
    """Mark a new turn: reopen the chat and return the turn's number.

    ``typed_message`` is what the user typed to start it. It answers whatever
    the chat had left for them, even if the turn then fails or is stopped.
    """
    _turns[chat_id] = _turns.get(chat_id, 0) + 1
    take_surface(chat_id)
    if typed_message.strip():
        get_database().close_chat_todos(chat_id, "answered")
    reopen_on_turn_start(chat_id)
    return _turns[chat_id]


def reopen_on_turn_start(chat_id: str) -> None:
    """A new turn makes the chat active again and the last read of it stale."""
    db = get_database()
    row = db.get_chat_status(chat_id)
    if row is None or (row.resolved_at is None and not row.waiting_on_user):
        return
    db.update_chat_status(
        chat_id, resolved_at=None, waiting_on_user=False, waiting_reason=None
    )
    notify_chat_status_changed(chat_id)


class TurnJudgement(BaseModel):
    """The Decision model's answer; a string where a boolean belongs is refused."""

    turn_outcome: Optional[TurnOutcome] = None
    waiting_on_user: Optional[StrictBool] = None
    reason: str = ""
    summary: str = ""
    for_regent: str = ""
    to_review: bool = False
    todo: TodoDraft = Field(default_factory=TodoDraft)

    @field_validator("to_review", mode="before")
    @classmethod
    def _review_flag(cls, value: Any) -> bool:
        return value is True

    @field_validator("todo", mode="before")
    @classmethod
    def _todo_or_empty(cls, value: Any) -> Any:
        # The card is extra: a bad one must not cost the chat its judgement.
        return value if isinstance(value, dict) else {}

    @model_validator(mode="after")
    def _resolve_outcome(self) -> "TurnJudgement":
        if self.turn_outcome is not None:
            self.waiting_on_user = self.turn_outcome == "blocked_on_user"
        elif self.waiting_on_user is None:
            raise ValueError("either turn_outcome or waiting_on_user is required")
        return self


class _TurnOutcomeDecision(BaseModel):
    """Typed classification for a dedicated Decision model (with confidence)."""

    turn_outcome: TurnOutcome = Field(
        description=(
            "'blocked_on_user' ONLY when ongoing work is genuinely paused and "
            "cannot proceed without a user decision, sign-off, or missing "
            "information (including a Regent-dispatched or task-bound session "
            "presenting options/plan for user approval). "
            "'optional_followup' when the agent already completed/answered what "
            "was asked and merely added a polite offer, optional next step, or "
            "open-ended brainstorming question. "
            "'completed' when finished with no follow-up needed. "
            "'in_progress' when interim progress was reported and work will "
            "continue autonomously."
        )
    )


_DECISION_MODEL_INSTRUCTIONS = (
    "You classify the end of an AI agent's turn for a user attention queue. "
    "Treat polite closing offers ('want me to push?', 'should I paste the "
    "file?') and open-ended discussion questions after answering a prompt as "
    "'optional_followup', NOT 'blocked_on_user'. Only pick 'blocked_on_user' "
    "when execution or an assigned/Regent-dispatched task is genuinely paused "
    "waiting for the user's choice, approval, or missing input."
)


def _parse_judgement(raw: Optional[str]) -> Optional[TurnJudgement]:
    match = re.search(r"\{.*\}", raw or "", re.DOTALL)
    if not match:
        return None
    try:
        return TurnJudgement.model_validate_json(match.group(0))
    except ValidationError:
        return None


def _clean_judge_input(
    user_message: str, typed_message: Optional[str]
) -> tuple[str, str]:
    """Return ``(origin, clean_text)`` stripped of reminder wrappers and inbox markers."""
    from suzent.core.system_reminder import (
        extract_system_reminder_display_trigger,
        strip_system_reminders,
    )

    if typed_message is not None and typed_message.strip():
        return "user_chat", _INBOX_MARKER_RE.sub("", typed_message).strip()
    if typed_message is None:
        stripped = strip_system_reminders(user_message or "").strip()
        if stripped:
            return "user_chat", _INBOX_MARKER_RE.sub("", stripped).strip()

    trigger = extract_system_reminder_display_trigger(user_message or "").strip()
    if not trigger:
        trigger = (
            strip_system_reminders(user_message or "").strip()
            or (user_message or "").strip()
        )
    cleaned = _INBOX_MARKER_RE.sub("", trigger).strip()
    is_regent = (
        "[Agent message from Regent" in cleaned
        or "[The user's own words to Regent]" in cleaned
    )
    return ("regent_dispatch" if is_regent else "background_trigger"), cleaned


def _session_judge_context(chat_id: str, origin: str) -> tuple[str, str]:
    """Build a compact TURN CONTEXT block describing dispatch origin and bound tasks."""
    from suzent.core.focal_agent import FOCAL_CHAT_ID

    effective_origin = origin
    bound_lines: list[str] = []
    try:
        db = get_database()
        chat = db.get_chat_row_metadata(chat_id)
        if chat is not None:
            config = chat.config or {}
            if effective_origin == "background_trigger" and (
                config.get("spawned_by_focal")
                or config.get("parent_chat_id") == FOCAL_CHAT_ID
            ):
                effective_origin = "regent_dispatch"
            if chat.project_id:
                tasks = db.list_tasks(project_id=chat.project_id, chat_id=chat_id)
                for task in tasks[:3]:
                    bound_lines.append(f"#{task.id} [{task.status}] {task.title}")
    except Exception:
        pass

    tasks_summary = "; ".join(bound_lines) if bound_lines else "none"
    context = (
        f"TURN CONTEXT:\n"
        f"- Origin: {effective_origin}\n"
        f"- Open bound tasks: {tasks_summary}"
    )
    return effective_origin, context


async def _classify_turn_outcome(state_text: str) -> Optional[bool]:
    """Use the dedicated Decision model (when configured) with a confidence gate."""
    from suzent.core.decisions import configured_decision_model, decide

    if not configured_decision_model():
        return None
    decided = await decide(
        _TurnOutcomeDecision,
        state_text,
        instructions=_DECISION_MODEL_INSTRUCTIONS,
    )
    if decided is None:
        return None
    if decided.output.turn_outcome != "blocked_on_user":
        return False
    confidence = decided.confidence_of("turn_outcome")
    if confidence < DECISION_MODEL_MIN_CONFIDENCE:
        logger.debug(
            "[chat_status] decision model {} below confidence gate ({:.2f} < {:.2f})",
            decided.model_id,
            confidence,
            DECISION_MODEL_MIN_CONFIDENCE,
        )
        return False
    return True


async def schedule_judgement(
    chat_id: str,
    user_message: str,
    reply: str,
    turn: int,
    typed_message: Optional[str] = None,
) -> None:
    """Judge a finished turn in the background, for chats the board tracks.

    The user's own words are kept first, whatever the reply: Regent shows the
    last thing the user said in every chat. ``typed_message`` is what the
    user typed, when ``user_message`` also carries injected context; a
    background turn has none.
    """
    typed = user_message if typed_message is None else typed_message
    # Synchronous, so the next turn cannot start between this turn ending and
    # its words being stored. The row read leaves out messages and state.
    db = get_database()
    if not is_tracked_chat(db.get_chat_row_metadata(chat_id)):
        return
    if words := _clip(typed, USER_WORDS_MAX_CHARS):
        db.update_chat_status(
            chat_id, user_words=words, user_words_at=datetime.now(timezone.utc)
        )
    if not reply.strip():
        return
    from suzent.core.task_registry import register_background_task

    await register_background_task(
        judge_turn(chat_id, user_message, reply, turn=turn, typed_message=typed),
        task_id=f"chat_status_{chat_id}_{uuid.uuid4().hex}",
        description=f"Chat status for {chat_id}",
    )


async def judge_turn(
    chat_id: str,
    user_message: str,
    reply: str,
    *,
    turn: Optional[int] = None,
    typed_message: Optional[str] = None,
) -> None:
    """Record whether the turn left the next move to the user, with a one-line summary.

    Runs on the Decision model after the turn. Any failure keeps the previous
    record, so the chat simply reads as idle rather than blocking anything, and
    a judgement that a newer turn has overtaken is dropped.
    """
    from suzent.core.decisions import configured_decision_model
    from suzent.core.role_router import get_role_router
    from suzent.llm import LLMClient, llm_usage_context

    if not reply.strip():
        return
    model = get_role_router().get_model_id("decision")
    try:
        has_decision_model = bool(configured_decision_model())
    except Exception:
        has_decision_model = False
    if not model and not has_decision_model:
        return

    raw_origin, clean_input = _clean_judge_input(user_message, typed_message)
    origin, turn_context = await asyncio.to_thread(
        _session_judge_context, chat_id, raw_origin
    )
    input_label = (
        "USER'S LAST MESSAGE" if origin == "user_chat" else "DISPATCH / TRIGGER MESSAGE"
    )
    prompt = (
        f"{turn_context}\n\n"
        f"{input_label}:\n{clean_input[:2000]}\n\n"
        f"AGENT'S REPLY:\n{reply[-4000:]}\n\n"
        "Respond with JSON only."
    )

    async def _run_chat_judge() -> Optional[TurnJudgement]:
        if not model:
            return None
        try:
            with llm_usage_context(role="decision", chat_id=chat_id):
                raw = await LLMClient(model=model).complete(
                    prompt=prompt,
                    system=JUDGE_SYSTEM_PROMPT,
                    max_tokens=JUDGE_MAX_TOKENS,
                    reasoning_effort="none",
                )
        except Exception as exc:
            logger.warning(f"[chat_status] judge call failed for {chat_id}: {exc}")
            return None
        parsed = _parse_judgement(raw)
        if parsed is None:
            logger.warning(
                f"[chat_status] unparseable judgement for {chat_id}: {raw!r}"
            )
        return parsed

    async def _run_decision_model() -> Optional[bool]:
        if not has_decision_model:
            return None
        try:
            return await _classify_turn_outcome(prompt)
        except Exception as exc:
            logger.warning(
                f"[chat_status] decision model classification failed for {chat_id}: {exc}"
            )
            return None

    judgement, decided_waiting = await asyncio.gather(
        _run_chat_judge(), _run_decision_model()
    )
    if judgement is None and decided_waiting is None:
        return
    if turn is not None and _turns.get(chat_id) != turn:
        logger.debug(f"[chat_status] dropped a stale judgement for {chat_id}")
        return

    waiting = (
        decided_waiting
        if decided_waiting is not None
        else bool(judgement.waiting_on_user)
    )
    fields: dict[str, Any] = {
        "waiting_on_user": waiting,
        "waiting_reason": (
            _clip(judgement.reason, REASON_MAX_CHARS)
            if waiting and judgement is not None
            else None
        ),
        "judged_at": datetime.now(timezone.utc),
    }
    if judgement is not None:
        fields["summary"] = _clip(judgement.summary, SUMMARY_MAX_CHARS)
    if waiting:
        fields["resolved_at"] = None
    else:
        # The wait is over, so the next one is news to Regent even if it
        # names the same reason.
        fields["regent_told"] = None
    # No await between the freshness check above and this write: a turn that
    # starts in between would otherwise get the previous turn's judgement.
    if get_database().update_chat_status(chat_id, **fields) is None:
        return
    try:
        record_turn(
            chat_id,
            kind=_todo_kind(waiting, judgement),
            draft=judgement.todo if judgement is not None else TodoDraft(),
            fallback_title=fields["waiting_reason"] or fields.get("summary"),
            surface=take_surface(chat_id),
        )
    except Exception as exc:
        logger.warning(f"[chat_status] could not record a to-do for {chat_id}: {exc}")
    notify_chat_status_changed(chat_id)
    _tell_regent(
        chat_id,
        user_message if typed_message is None else typed_message,
        judgement,
        fields,
    )


def _todo_kind(waiting: bool, judgement: Optional[TurnJudgement]) -> Optional[str]:
    if waiting:
        return "decide"
    if (
        judgement is not None
        and judgement.to_review
        and judgement.turn_outcome != "in_progress"
    ):
        return "review"
    return None


def _tell_regent(
    chat_id: str,
    user_message: str,
    judgement: Optional[TurnJudgement],
    fields: dict,
) -> None:
    """Pass Regent what it should hear from this turn, at no extra model call."""
    from suzent.core.focal_agent import (
        notify_focal_of_user_words,
        notify_focal_of_waiting_session,
    )

    try:
        if user_message.strip():
            why = _clip(judgement.for_regent if judgement else "", REASON_MAX_CHARS)
            if why:
                notify_focal_of_user_words(chat_id, user_message, why)
        elif fields.get("waiting_on_user"):
            notify_focal_of_waiting_session(
                chat_id, fields.get("waiting_reason"), fields.get("summary")
            )
    except Exception as exc:
        logger.warning(f"[chat_status] could not tell Regent about {chat_id}: {exc}")


# ─── Reading states ──────────────────────────────────────────────────────────


def _pending_question_chats() -> set[str]:
    from suzent.a2ui import pending as pending_questions

    return pending_questions.chats_waiting()


def _is_reply_wait_active(
    status: Optional[Any], now: Optional[datetime] = None
) -> bool:
    """Whether a soft reply-inferred wait is still within ``REPLY_WAIT_TTL``."""
    if status is None or not getattr(status, "waiting_on_user", False):
        return False
    stamp = _as_utc(
        getattr(status, "judged_at", None) or getattr(status, "updated_at", None)
    )
    if stamp is None:
        return True
    ref = _as_utc(now) or datetime.now(timezone.utc)
    return ref - stamp <= REPLY_WAIT_TTL


def chat_state(
    *,
    running: bool,
    holds_question: bool,
    holds_approval: bool,
    blocked_task: Optional[Any],
    status: Optional[Any],
    now: Optional[datetime] = None,
) -> tuple[ChatState, Optional[WaitingKind], Optional[str]]:
    """The chat's state, and when waiting, what kind of wait and a short reason.

    A question or approval held open beats running, since the run is parked on
    the user. Resolving is the user's word on everything after that, until a
    new turn or a fresh wait reopens the chat. Soft reply waits decay after
    ``REPLY_WAIT_TTL``; explicit approvals, questions, and blocked tasks stay.
    """
    if holds_approval:
        return "waiting", "approval", None
    if holds_question:
        return "waiting", "question", None
    if running:
        return "running", None, None
    if status is not None and status.resolved_at is not None:
        return "resolved", None, None
    if blocked_task is not None:
        return "waiting", "task", blocked_task.waiting_reason
    if _is_reply_wait_active(status, now=now):
        return "waiting", "reply", status.waiting_reason
    return "idle", None, None


def list_chat_states(
    project_id: Optional[str] = None, chat_id: Optional[str] = None
) -> list[dict[str, Any]]:
    """Every tracked chat worth a row on the board, newest activity first.

    Waiting and running chats always show; soft reply waits decay after
    ``REPLY_WAIT_TTL`` and idle/resolved chats drop off after ``RECENT_WINDOW``.
    Asking for one *chat_id* returns just that chat, however quiet, so its own
    header can show it.
    """
    from suzent.core.focal_agent import ATTENTION_WAITING_KINDS, running_chat_ids
    from suzent.database.chats import SUMMARY_LAST_MESSAGE_KEY

    db = get_database()
    projects = {
        project.id: project
        for project in db.list_projects(include_archived=False)
        if project.slug != "social" and (project_id is None or project.id == project_id)
    }
    running = running_chat_ids()
    questions = _pending_question_chats()

    tasks_by_chat: dict[str, list[Any]] = {}
    for pid in projects:
        for task in db.list_tasks(project_id=pid):
            if task.chat_id:
                tasks_by_chat.setdefault(task.chat_id, []).append(task)

    now = datetime.now(timezone.utc)
    # Hard waits (tasks, approvals, questions) stay on the board indefinitely;
    # soft reply waits stay only while fresh within REPLY_WAIT_TTL.
    holding = (
        set(tasks_by_chat)
        | running
        | questions
        | db.waiting_chat_ids(since=now - REPLY_WAIT_TTL)
    )
    if chat_id is not None:
        holding.add(chat_id)
    chats = db.list_board_chats(
        list(projects),
        active_since=now - RECENT_WINDOW,
        include_ids=holding,
        include_archived=chat_id is not None,
    )
    if chat_id is not None:
        chats = [chat for chat in chats if chat["id"] == chat_id]
    statuses = db.list_chat_statuses([chat["id"] for chat in chats])
    rows: list[dict[str, Any]] = []
    for chat in chats:
        row_id, config = chat["id"], chat["config"]
        if not is_tracked(row_id, chat["project_id"], config):
            continue
        tasks = tasks_by_chat.get(row_id, [])
        blocked = next(
            (
                task
                for task in tasks
                if task.status == "blocked"
                and task.waiting_kind in ATTENTION_WAITING_KINDS
            ),
            None,
        )
        status = statuses.get(row_id)
        state, waiting_kind, waiting_reason = chat_state(
            running=row_id in running,
            holds_question=row_id in questions,
            holds_approval=bool(config.get("_pending_approvals")),
            blocked_task=blocked,
            status=status,
            now=now,
        )
        updated = _as_utc(chat["updated_at"])
        if (
            chat_id is None
            and state in ("idle", "resolved")
            and (updated is None or now - updated > RECENT_WINDOW)
        ):
            continue
        project = projects[chat["project_id"]]
        linked_pr_payload: Optional[dict[str, Any]] = None
        linked_prs = config.get("linked_prs")
        if isinstance(linked_prs, list) and linked_prs:
            first_pr = linked_prs[0]
            if isinstance(first_pr, dict):
                owner = str(first_pr.get("owner") or "").strip()
                repo_name = str(first_pr.get("repo") or "").strip()
                number = first_pr.get("number")
                if owner and repo_name and isinstance(number, int) and number > 0:
                    from suzent.core.git_pr_status import peek_pr_status_cache

                    cached_pr = peek_pr_status_cache(owner, repo_name, number)
                    if cached_pr is not None:
                        linked_pr_payload = {
                            "number": cached_pr["number"],
                            "title": cached_pr.get("title") or "",
                            "state": cached_pr.get("state") or "",
                            "isDraft": bool(cached_pr.get("is_draft", False)),
                            "url": cached_pr.get("url")
                            or first_pr.get("url")
                            or f"https://github.com/{owner}/{repo_name}/pull/{number}",
                        }
                    else:
                        linked_pr_payload = {
                            "number": number,
                            "state": "",
                            "url": str(
                                first_pr.get("url")
                                or f"https://github.com/{owner}/{repo_name}/pull/{number}"
                            ),
                        }
        row_payload: dict[str, Any] = {
            "chatId": row_id,
            "title": chat["title"],
            "projectId": project.id,
            "projectName": project.name,
            "state": state,
            "waitingKind": waiting_kind,
            "waitingReason": waiting_reason,
            "summary": (status.summary if status else None)
            or _clip(config.get(SUMMARY_LAST_MESSAGE_KEY), SUMMARY_MAX_CHARS),
            "lastActiveAt": updated.isoformat() if updated else None,
            "resolvedAt": status.resolved_at.isoformat()
            if status and status.resolved_at
            else None,
            "openTasks": sum(
                1 for task in tasks if task.status not in ("completed", "cancelled")
            ),
            "doneTasks": sum(1 for task in tasks if task.status == "completed"),
        }
        if linked_pr_payload is not None:
            row_payload["pr"] = linked_pr_payload
        rows.append(row_payload)
    rows.sort(key=lambda row: row["lastActiveAt"] or "", reverse=True)
    return rows


def count_states(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {state: 0 for state in STATES}
    for row in rows:
        counts[row["state"]] += 1
    return counts
