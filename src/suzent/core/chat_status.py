"""Where each chat stands for the user: waiting on them, running, idle or resolved.

The user owns one thing, resolving a chat. Everything else is read from what
the chat is doing: a question or approval it holds open, a task stuck on the
user, and, after each turn, the Decision model's read of whether the reply
leaves the next move to the user. Tasks stay the agent's own bookkeeping.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, StrictBool, ValidationError

from suzent.database import get_database
from suzent.logger import get_logger

logger = get_logger(__name__)

type ChatState = Literal["waiting", "running", "idle", "resolved"]
type WaitingKind = Literal["question", "approval", "task", "reply"]

STATES: tuple[ChatState, ...] = ("waiting", "running", "idle", "resolved")
# Idle and resolved chats drop off the board once they have been quiet this long.
RECENT_WINDOW = timedelta(days=7)
SUMMARY_MAX_CHARS = 160
REASON_MAX_CHARS = 120
# Generous headroom for 4-field multibyte/CJK JSON and reasoning models whose
# provider either maps reasoning_effort="none" to minimal thinking or drops the
# parameter on retry, charging thinking tokens against max_tokens.
JUDGE_MAX_TOKENS = 800

JUDGE_SYSTEM_PROMPT = (
    "You read the end of an AI agent's turn in a conversation with its user and "
    "report where things stand.\n"
    "waiting_on_user: true only when the agent cannot go on without the user: it "
    "asked a question, wants a decision or approval, or needs something only the "
    "user can provide. false when it finished, reported progress, or will carry "
    "on by itself. A closing offer such as 'let me know if you want more' is not "
    "waiting.\n"
    "reason: when waiting, a short phrase naming what the agent needs from the "
    "user; otherwise an empty string.\n"
    "summary: one plain sentence, at most 120 characters, on where the work "
    "stands now, written in the language the conversation uses.\n"
    "for_regent: Regent is the user's coordinator across all their chats and "
    "projects. When the USER'S LAST MESSAGE asks for something beyond this "
    "conversation (stop, change or check on other work, hand something to "
    "another chat or project, a standing rule for all their work), a short "
    "phrase saying what; otherwise an empty string. Work inside this "
    "conversation is never for Regent.\n"
    'Respond with JSON only: {"waiting_on_user": bool, "reason": str, '
    '"summary": str, "for_regent": str}'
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
    row = get_database().update_chat_status(chat_id, **fields)
    if row is None:
        return False
    notify_chat_status_changed(chat_id)
    return True


# Turns started per chat in this process, so a judgement of an earlier turn
# that finishes after a newer turn began is dropped instead of overwriting it.
_turns: dict[str, int] = {}


def begin_turn(chat_id: str) -> int:
    """Mark a new turn: reopen the chat and return the turn's number."""
    _turns[chat_id] = _turns.get(chat_id, 0) + 1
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

    waiting_on_user: StrictBool
    reason: str = ""
    summary: str = ""
    for_regent: str = ""


def _parse_judgement(raw: str) -> Optional[TurnJudgement]:
    match = re.search(r"\{.*\}", raw or "", re.DOTALL)
    if not match:
        return None
    try:
        return TurnJudgement.model_validate_json(match.group(0))
    except ValidationError:
        return None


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
    if not is_tracked_chat(get_database().get_chat(chat_id)):
        return
    if words := _clip(typed, USER_WORDS_MAX_CHARS):
        get_database().update_chat_status(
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
    from suzent.core.role_router import get_role_router
    from suzent.llm import LLMClient, llm_usage_context

    model = get_role_router().get_model_id("decision")
    if not model or not reply.strip():
        return
    prompt = (
        f"USER'S LAST MESSAGE:\n{(user_message or '')[:2000]}\n\n"
        f"AGENT'S REPLY:\n{reply[-4000:]}\n\n"
        "Respond with JSON only."
    )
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
        return
    judgement = _parse_judgement(raw)
    if judgement is None:
        logger.warning(f"[chat_status] unparseable judgement for {chat_id}: {raw!r}")
        return
    if turn is not None and _turns.get(chat_id) != turn:
        logger.debug(f"[chat_status] dropped a stale judgement for {chat_id}")
        return
    waiting = judgement.waiting_on_user
    fields: dict[str, Any] = {
        "waiting_on_user": waiting,
        "waiting_reason": _clip(judgement.reason, REASON_MAX_CHARS)
        if waiting
        else None,
        "summary": _clip(judgement.summary, SUMMARY_MAX_CHARS),
        "judged_at": datetime.now(timezone.utc),
    }
    if waiting:
        fields["resolved_at"] = None
    else:
        # The wait is over, so the next one is news to Regent even if it
        # names the same reason.
        fields["regent_told"] = None
    if get_database().update_chat_status(chat_id, **fields) is None:
        return
    notify_chat_status_changed(chat_id)
    _tell_regent(
        chat_id,
        user_message if typed_message is None else typed_message,
        judgement,
        fields,
    )


def _tell_regent(
    chat_id: str, user_message: str, judgement: TurnJudgement, fields: dict
) -> None:
    """Pass Regent what it should hear from this turn, at no extra model call."""
    from suzent.core.focal_agent import (
        notify_focal_of_user_words,
        notify_focal_of_waiting_session,
    )

    try:
        if user_message.strip():
            why = _clip(judgement.for_regent, REASON_MAX_CHARS)
            if why:
                notify_focal_of_user_words(chat_id, user_message, why)
        elif judgement.waiting_on_user:
            notify_focal_of_waiting_session(
                chat_id, fields["waiting_reason"], fields["summary"]
            )
    except Exception as exc:
        logger.warning(f"[chat_status] could not tell Regent about {chat_id}: {exc}")


# ─── Reading states ──────────────────────────────────────────────────────────


def _pending_question_chats() -> set[str]:
    from suzent.a2ui import pending as pending_questions

    return pending_questions.chats_waiting()


def chat_state(
    *,
    running: bool,
    holds_question: bool,
    holds_approval: bool,
    blocked_task: Optional[Any],
    status: Optional[Any],
) -> tuple[ChatState, Optional[WaitingKind], Optional[str]]:
    """The chat's state, and when waiting, what kind of wait and a short reason.

    A question or approval held open beats running, since the run is parked on
    the user. Resolving is the user's word on everything after that, until a
    new turn or a fresh wait reopens the chat.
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
    if status is not None and status.waiting_on_user:
        return "waiting", "reply", status.waiting_reason
    return "idle", None, None


def list_chat_states(
    project_id: Optional[str] = None, chat_id: Optional[str] = None
) -> list[dict[str, Any]]:
    """Every tracked chat worth a row on the board, newest activity first.

    Waiting and running chats always show; idle and resolved ones only while
    they have been active within ``RECENT_WINDOW``. Asking for one *chat_id*
    returns just that chat, however quiet, so its own header can show it.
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
    # A chat holding a wait stays on the board however old its last write is.
    holding = set(tasks_by_chat) | running | questions | db.waiting_chat_ids()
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
        )
        updated = _as_utc(chat["updated_at"])
        if (
            chat_id is None
            and state in ("idle", "resolved")
            and (updated is None or now - updated > RECENT_WINDOW)
        ):
            continue
        project = projects[chat["project_id"]]
        rows.append(
            {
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
        )
    rows.sort(key=lambda row: row["lastActiveAt"] or "", reverse=True)
    return rows


def count_states(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {state: 0 for state in STATES}
    for row in rows:
        counts[row["state"]] += 1
    return counts
