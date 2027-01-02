"""Conversation history trimmed to what the phone shows.

Tool inputs and results can run to megabytes (file contents, command logs, page
dumps), and the phone fetches full tool input/output on demand via
``/chats/{id}/tools/{tool_call_id}`` when a user expands a shortened call.
Keeping initial transcript tool text small dramatically cuts first-screen
payload size while keeping JSON parseable so the phone still reads `success`,
`error`, `message`, `metadata`, and file paths/commands for activity labels.
"""

from __future__ import annotations

import json

COMPACT_VERSION = 2
MAX_TOOL_TEXT = 1_200
MAX_STRING = 300
# Regent bubbles are rendered from these results' metadata, so they stay whole.
UNTRIMMED_TOOLS = {"send_message", "react_to_message"}
# The phone renders attachments from `filename`, `mime_type` and `media` alone.
DROPPED_FILE_KEYS = {"preview_data"}
DROPPED_MESSAGE_KEYS = {"file_changes"}
# Assistant messages with non-empty `parts` duplicate their full text in `content`,
# except compaction summaries which mobile identifies via markers in `content`.
COMPACTION_SUMMARY_MARKERS = (
    "[CONTEXT SUMMARY \u2014 READ BEFORE RESPONDING]",
    "--- ARCHIVED CONTEXT SUMMARY ---",
)
# Keys mobile reads for activity labels, summaries, and failure badges.
_PRIORITY_KEYS = (
    "success",
    "error",
    "error_code",
    "message",
    "path",
    "file_path",
    "filePath",
    "filename",
    "command",
    "cmd",
    "query",
    "pattern",
    "description",
    "url",
    "agent_id",
)


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n\u2026 [{len(text) - limit} more characters]"


def _trim(value: object) -> object:
    if isinstance(value, str):
        return _shorten(value, MAX_STRING)
    if isinstance(value, dict):
        return {key: _trim(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_trim(item) for item in value]
    return value


def compact_tool_text(raw: object) -> object:
    if not isinstance(raw, str) or len(raw) <= MAX_TOOL_TEXT:
        return raw
    try:
        value = json.loads(raw)
    except ValueError:
        return _shorten(raw, MAX_TOOL_TEXT)
    if isinstance(value, str):
        return json.dumps(compact_tool_text(value), ensure_ascii=False)
    if not isinstance(value, dict | list):
        return _shorten(raw, MAX_TOOL_TEXT)
    trimmed_value = _trim(value)
    trimmed = json.dumps(trimmed_value, ensure_ascii=False)
    if len(trimmed) <= MAX_TOOL_TEXT:
        return trimmed
    if not isinstance(trimmed_value, dict):
        return _shorten(raw, MAX_TOOL_TEXT)
    # Many keys or large nested values: keep priority summary keys first, then
    # small scalar/short keys that fit within MAX_TOOL_TEXT.
    kept: dict[str, object] = {}
    for key in _PRIORITY_KEYS:
        if key in trimmed_value:
            item = trimmed_value[key]
            if len(json.dumps(item, ensure_ascii=False)) <= MAX_STRING + 64:
                kept[key] = item
    for key, item in trimmed_value.items():
        if key in kept:
            continue
        if len(json.dumps(item, ensure_ascii=False)) <= MAX_STRING:
            candidate = {**kept, key: item}
            if len(json.dumps(candidate, ensure_ascii=False)) <= MAX_TOOL_TEXT:
                kept[key] = item
    return json.dumps(kept, ensure_ascii=False)


def _compact_part(part: object) -> object:
    if not isinstance(part, dict) or part.get("type") != "tool":
        return part
    if part.get("toolName") in UNTRIMMED_TOOLS:
        return part
    shortened = {
        key: compact_tool_text(part[key]) for key in ("args", "output") if key in part
    }
    # The phone fetches the whole call by id when someone opens a shortened one.
    truncated = any(shortened[key] is not part[key] for key in shortened)
    return {**part, **shortened, **({"truncated": True} if truncated else {})}


def _drop_duplicate_content(message: dict) -> bool:
    if message.get("role") != "assistant":
        return False
    parts = message.get("parts")
    if not isinstance(parts, list) or not parts:
        return False
    content = message.get("content")
    if not isinstance(content, str) or not content:
        return False
    return not any(marker in content for marker in COMPACTION_SUMMARY_MARKERS)


def find_tool_part(messages: list, tool_call_id: str) -> dict | None:
    """The latest record of a tool call; approval resumes can repeat its id."""
    found = None
    for message in messages:
        parts = message.get("parts") if isinstance(message, dict) else None
        for part in parts if isinstance(parts, list) else []:
            if (
                isinstance(part, dict)
                and part.get("type") == "tool"
                and part.get("toolCallId") == tool_call_id
            ):
                found = part
    return found


MAX_TURN_ALIGN = 20


def slice_messages_window(
    messages: list,
    *,
    limit: int | None = None,
    before: int | None = None,
    max_turn_align: int = MAX_TURN_ALIGN,
) -> tuple[list, int, int, bool]:
    """Return ``(window, offset, total, has_more)`` for mobile message paging.

    When neither ``limit`` nor ``before`` is given, returns the entire list
    (preserving legacy client behavior). Otherwise slices up to ``limit``
    messages ending at ``before`` (or the tail), aligning ``offset`` backward
    to a user/trigger turn boundary when nearby so multi-step assistant turns
    are never split across page boundaries.
    """
    total = len(messages)
    if limit is None and before is None:
        return messages, 0, total, False
    end = total if before is None else min(before, total)
    count = limit if limit is not None else 40
    start = max(0, end - count)
    if 0 < start < end:
        floor = max(0, start - max_turn_align)
        aligned = start
        while aligned > floor and _is_continuation(messages[aligned]):
            aligned -= 1
        start = aligned
    return messages[start:end], start, total, start > 0


def _is_continuation(message: object) -> bool:
    if not isinstance(message, dict):
        return False
    return message.get("role") not in ("user", "system_triggered", "trigger")


def compact_for_phone(messages: list) -> list:
    """Messages with oversized tool text shortened and desktop-only fields removed."""
    compacted = []
    for message in messages:
        if not isinstance(message, dict):
            compacted.append(message)
            continue
        drop_content = _drop_duplicate_content(message)
        message = {
            key: value
            for key, value in message.items()
            if key not in DROPPED_MESSAGE_KEYS
            and not (drop_content and key == "content")
        }
        if isinstance(files := message.get("files"), list):
            message["files"] = [
                {
                    key: value
                    for key, value in file.items()
                    if key not in DROPPED_FILE_KEYS
                }
                if isinstance(file, dict)
                else file
                for file in files
            ]
        if isinstance(parts := message.get("parts"), list):
            message["parts"] = [_compact_part(part) for part in parts]
        compacted.append(message)
    return compacted
