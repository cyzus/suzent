"""Whole-file snapshots that edit_file and write_file keep for the diff view.

Each result can carry the file as it was and as it became, up to 200 KB apiece,
and a chat that keeps editing one large file repeats both on every call. Loading
a conversation leaves them out; the desktop fetches a call's full result from
``/chats/{id}/tools/{tool_call_id}`` when someone opens its diff.
"""

from __future__ import annotations

import json
from typing import Any

FILE_CONTENT_KEYS = ("old_content", "new_content")
OMITTED_FLAG = "contents_omitted"
_MARKERS = tuple(f'"{key}"' for key in FILE_CONTENT_KEYS)


def _without_contents(output: Any) -> Any:
    """The result without its file snapshots, or ``output`` itself when it has none."""
    if isinstance(output, str):
        if not any(marker in output for marker in _MARKERS):
            return output
        try:
            envelope = json.loads(output)
        except ValueError:
            return output
        slimmed = _without_contents(envelope)
        if slimmed is envelope:
            return output
        return json.dumps(slimmed, ensure_ascii=False)
    if not isinstance(output, dict):
        return output
    metadata = output.get("metadata")
    if not isinstance(metadata, dict) or not any(
        key in metadata for key in FILE_CONTENT_KEYS
    ):
        return output
    kept = {
        key: value for key, value in metadata.items() if key not in FILE_CONTENT_KEYS
    }
    return {**output, "metadata": {**kept, OMITTED_FLAG: True}}


def omit_file_contents(messages: list[Any]) -> list[Any]:
    """``messages`` with file snapshots left out of every tool result.

    Messages and parts that change are copied; the rest are shared with the
    input, which may be a cached transcript and must not be modified.
    """
    result: list[Any] = []
    for message in messages:
        parts = message.get("parts") if isinstance(message, dict) else None
        if not isinstance(parts, list):
            result.append(message)
            continue
        new_parts: list[Any] | None = None
        for index, part in enumerate(parts):
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            output = part.get("output")
            slimmed = _without_contents(output)
            if slimmed is output:
                continue
            if new_parts is None:
                new_parts = list(parts)
            new_parts[index] = {**part, "output": slimmed}
        result.append(message if new_parts is None else {**message, "parts": new_parts})
    return result
