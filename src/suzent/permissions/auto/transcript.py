from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from suzent.core.system_reminder import iter_reminder_fragments, strip_system_reminders
from suzent.permissions.auto.precedents import format_approval_precedents


MAX_TRANSCRIPT_CHARS = 12_000
MAX_LINE_CHARS = 2_000
MAX_REQUEST_CHARS = 4_000

#: Tools whose arguments are instructions the agent writes for another agent.
#: The reviewer read "do not edit source files" in a verifier's brief as the
#: user's rule for the agent itself and blocked the agent's own edits.
DELEGATION_TOOLS = frozenset({"agent"})


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def _prompt_text(part: UserPromptPart) -> str:
    content = part.content
    if isinstance(content, str):
        text = content
    else:
        text = "".join(item for item in content if isinstance(item, str))
    return text


def _user_text(part: UserPromptPart) -> str:
    return strip_system_reminders(_prompt_text(part)).strip()


def _runtime_text(part: UserPromptPart) -> str:
    return "\n\n".join(
        fragment.strip()
        for block in iter_reminder_fragments(
            _prompt_text(part), authenticated_only=True
        )
        for fragment in block
    )


def _is_summary(text: str) -> bool:
    from suzent.core.context_compressor import is_compaction_summary_text

    return is_compaction_summary_text(text)


def _args_text(part: ToolCallPart) -> str:
    args = part.args
    if isinstance(args, str):
        return args
    return json.dumps(args, ensure_ascii=False, default=str)


def _render_part(part: Any) -> str:
    match part:
        case UserPromptPart():
            text = _user_text(part)
            if _is_summary(text):
                return f"EARLIER CONTEXT SUMMARY: {text}"
            return f"USER: {text}" if text else ""
        case TextPart():
            return f"AGENT: {part.content}" if part.content.strip() else ""
        case ToolCallPart() if part.tool_name in DELEGATION_TOOLS:
            return (
                "AGENT DELEGATED TO A SUB-AGENT (the agent's brief for that "
                "sub-agent; it constrains the sub-agent only, not the agent or "
                f"the user's request): {_args_text(part)}"
            )
        case ToolCallPart():
            return f"AGENT CALLED {part.tool_name}: {_args_text(part)}"
        case ToolReturnPart():
            return f"TOOL RESULT {part.tool_name}: {part.model_response_str()}"
        case RetryPromptPart():
            return f"TOOL ERROR {part.tool_name or ''}: {part.model_response()}"
        case _:
            return ""


def _inline(text: str) -> str:
    # Source content must not create a new line impersonating another author.
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def _render_message(message: Any) -> str:
    if not isinstance(message, (ModelRequest, ModelResponse)):
        return "UNATTRIBUTED CONTEXT: " + _inline(str(message))
    lines = []
    for part in message.parts:
        lines.append(_render_part(part))
        if isinstance(part, UserPromptPart) and (runtime := _runtime_text(part)):
            lines.append(f"RUNTIME CONTEXT: {runtime}")
    return "\n".join(_clip(_inline(line), MAX_LINE_CHARS) for line in lines if line)


def _latest_user_part(messages: list[Any]) -> UserPromptPart | None:
    for message in reversed(messages):
        if not isinstance(message, ModelRequest):
            continue
        for part in reversed(message.parts):
            if isinstance(part, UserPromptPart):
                text = _user_text(part)
                if text and not _is_summary(text):
                    return part
    return None


def latest_user_request(messages: list[Any]) -> str:
    """The user's most recent words, however far back the tool calls push them."""
    part = _latest_user_part(messages)
    return _user_text(part) if part else ""


def _as_utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _delegated_after_user(
    user_part: UserPromptPart | None, delegated_at: datetime | None
) -> bool:
    """Whether the delegator's brief arrived after the user last spoke here.

    A session the user once talked to and Regent later sent new work kept
    reading the old words as the current request, and every step of the new
    task was blocked as out of scope.
    """
    if user_part is None or delegated_at is None:
        return False
    return _as_utc(delegated_at) > _as_utc(user_part.timestamp)


def _user_after_delegated(
    user_part: UserPromptPart | None, delegated_at: datetime | None
) -> bool:
    if user_part is None or delegated_at is None:
        return False
    return _as_utc(user_part.timestamp) > _as_utc(delegated_at)


def _latest_runtime_context(messages: list[Any]) -> str:
    for message in reversed(messages):
        if not isinstance(message, ModelRequest):
            continue
        for part in reversed(message.parts):
            if not isinstance(part, UserPromptPart):
                continue
            user = _user_text(part)
            if _is_summary(user):
                continue
            runtime = _runtime_text(part)
            if user or runtime:
                return runtime
    return ""


def compact_transcript(
    messages: list[Any],
    *,
    delegated_task: str = "",
    delegated_at: datetime | None = None,
    approval_precedents: list[dict[str, Any]] | None = None,
) -> str:
    """Project recent conversation context into a bounded classifier transcript.

    Every line names who wrote it, and the user's current request leads even
    when a long tool run has pushed it out of the recent window: without it the
    only instructions the reviewer could see were ones the agent wrote itself.
    ``delegated_task`` is the brief the session's delegator handed it, which
    the caller reads from where the runtime recorded its sender, and
    ``delegated_at`` is when it was sent: a brief newer than the user's last
    words leads, and those words are labelled as earlier.
    ``approval_precedents`` carries recent explicit user approval/rejection
    decisions from this session (or a read-only parent snapshot for sub-agents).
    """
    user_part = _latest_user_part(messages)
    user_request = _user_text(user_part) if user_part else ""
    requests = [
        ("CURRENT USER REQUEST", user_request),
        ("CURRENT DELEGATED TASK", delegated_task),
    ]
    if delegated_task.strip() and _delegated_after_user(user_part, delegated_at):
        requests = [
            ("CURRENT DELEGATED TASK", delegated_task),
            ("EARLIER USER REQUEST", user_request),
        ]
    elif delegated_task.strip() and _user_after_delegated(user_part, delegated_at):
        # A day-old Regent brief to check gcloud stayed "current" through
        # dozens of later turns, and every figure edit the user asked for was
        # blocked as out of its scope.
        requests = [
            ("CURRENT USER REQUEST", user_request),
            ("EARLIER DELEGATED TASK", delegated_task),
        ]
    headers = [
        f"{label}: {_clip(_inline(text.strip()), MAX_REQUEST_CHARS)}"
        for label, text in (
            *requests,
            ("CURRENT RUNTIME CONTEXT", _latest_runtime_context(messages)),
        )
        if text.strip()
    ]
    formatted_precedents = format_approval_precedents(approval_precedents)
    if formatted_precedents:
        headers.append(f"RECENT USER APPROVAL DECISIONS:\n{formatted_precedents}")
    header = _clip("\n\n".join(headers), MAX_TRANSCRIPT_CHARS)
    remaining = MAX_TRANSCRIPT_CHARS - len(header)
    parts: list[str] = []
    for message in reversed(messages[-20:]):
        text = _render_message(message)
        separator_size = 2 if header or parts else 0
        available = max(0, remaining - separator_size)
        text = _clip(text, available) if available else ""
        if text:
            parts.append(text)
            remaining -= len(text) + separator_size
        if remaining <= 0:
            break
    return "\n\n".join([header, *reversed(parts)] if header else reversed(parts))
