"""Conversation history trimmed to what the phone shows.

Tool inputs and results can run to megabytes (file contents, command logs, page
dumps) and the phone downloads the whole history at once, so long values are
shortened. JSON stays parseable, because the phone reads `success`, `error`,
`message` and `metadata` from results and file paths from inputs.
"""

from __future__ import annotations

import json

MAX_TOOL_TEXT = 6_000
MAX_STRING = 2_000
# Regent bubbles are rendered from these results' metadata, so they stay whole.
UNTRIMMED_TOOLS = {"send_message", "react_to_message"}
# The phone renders attachments from `filename`, `mime_type` and `media` alone.
DROPPED_FILE_KEYS = {"preview_data"}
DROPPED_MESSAGE_KEYS = {"file_changes"}


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n… [{len(text) - limit} more characters]"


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
    trimmed = json.dumps(_trim(value), ensure_ascii=False)
    if len(trimmed) <= MAX_TOOL_TEXT or not isinstance(value, dict):
        return (
            trimmed if len(trimmed) <= MAX_TOOL_TEXT else _shorten(raw, MAX_TOOL_TEXT)
        )
    # Many small values: keep the keys the phone reads results by, drop the rest.
    kept = {
        key: item
        for key, item in _trim(value).items()
        if len(json.dumps(item, ensure_ascii=False)) <= MAX_STRING
    }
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


def compact_for_phone(messages: list) -> list:
    """Messages with oversized tool text shortened and desktop-only fields removed."""
    compacted = []
    for message in messages:
        if not isinstance(message, dict):
            compacted.append(message)
            continue
        message = {
            key: value
            for key, value in message.items()
            if key not in DROPPED_MESSAGE_KEYS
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
