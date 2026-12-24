"""Export a finished run as an ATIF trajectory (Harbor's Agent Trajectory Format).

The trajectory is rebuilt from the chat log, which records every model response
with its parts and token usage, and every tool result with the ID of the call it
answers. Benchmarks read it to see what the agent did.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

from suzent.database.chat_log import ChatEventLog, ChatLogError
from suzent.logger import get_logger

logger = get_logger(__name__)

SCHEMA_VERSION = "ATIF-v1.8"

_TOTALS = {
    "total_prompt_tokens": "prompt_tokens",
    "total_completion_tokens": "completion_tokens",
    "total_cached_tokens": "cached_tokens",
}


def read_run_chats(log: ChatEventLog, chat_id: str, since: float) -> dict[str, dict]:
    """The run's chat and the sub-agent chats under it, by chat ID.

    ``since`` is when the run started: only logs written after it can belong to
    a sub-agent of this run, so a long chat history is not read.
    """
    main, _ = log.fold(chat_id)
    if main is None:
        return {}
    recent: dict[str, dict] = {}
    for key in log.chat_ids():
        if key == chat_id or log.path(key).stat().st_mtime < since:
            continue
        try:
            chat, _ = log.fold(key)
        except ChatLogError as exc:
            logger.warning("Leaving a chat out of the trajectory: {}", exc)
            continue
        if chat is not None:
            recent[key] = chat

    chats = {chat_id: main}
    grew = True
    while grew:
        children = {
            key: chat
            for key, chat in recent.items()
            if key not in chats and chat["config"].get("parent_chat_id") in chats
        }
        chats.update(children)
        grew = bool(children)
    return chats


def build_trajectory(
    chats: Mapping[str, dict],
    chat_id: str,
    instruction: str,
    version: str,
    model: str | None,
) -> dict[str, Any]:
    """The run's chat as one trajectory, its sub-agents' chats nested in it."""
    warnings: list[str] = []
    main = _trajectory(
        chat_id, chats.get(chat_id), version, model, warnings, instruction
    )
    children = [
        _trajectory(key, chat, version, model, warnings)
        for key, chat in chats.items()
        if key != chat_id
    ]
    if children:
        main["subagent_trajectories"] = children
    main["notes"] = (
        "Per-step metrics come from each recorded model response. Model calls "
        "made outside the conversation, such as summaries, are not included."
    )
    if warnings:
        main["extra"] = {"warnings": warnings}
    return main


def write_trajectory(path: Path, trajectory: dict[str, Any]) -> None:
    """Write atomically, so a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(
        json.dumps(trajectory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _trajectory(
    chat_id: str,
    chat: dict | None,
    version: str,
    model: str | None,
    warnings: list[str],
    instruction: str | None = None,
) -> dict[str, Any]:
    history = chat["state"]["history"] if chat else []
    if chat is None:
        warnings.append(f"{chat_id}: no conversation log was found")
    steps = _steps(history, chat_id, warnings)
    if not any(step["source"] == "user" for step in steps):
        if instruction is not None:
            steps.insert(0, {"source": "user", "message": instruction})
        elif not steps:
            steps.append({"source": "system", "message": "No messages recorded."})
    for number, step in enumerate(steps, 1):
        step["step_id"] = number

    final: dict[str, Any] = {"total_steps": len(steps)}
    for total, key in _TOTALS.items():
        values = [
            step["metrics"][key]
            for step in steps
            if step.get("metrics", {}).get(key) is not None
        ]
        if values:
            final[total] = sum(values)
    return {
        "schema_version": SCHEMA_VERSION,
        "session_id": chat_id,
        "trajectory_id": chat_id,
        "agent": {"name": "suzent", "version": version, "model_name": model},
        "steps": steps,
        "final_metrics": final,
    }


def _steps(history: list[dict], chat_id: str, warnings: list[str]) -> list[dict]:
    """One step per user prompt and per model response, results on their calls."""
    steps: list[dict] = []
    calls: dict[str, dict] = {}
    for message in history:
        parts = message.get("parts") or []
        if message.get("kind") == "response":
            step = _agent_step(message, parts)
            for call in step.get("tool_calls", []):
                calls[call["tool_call_id"]] = step
            steps.append(step)
            continue
        for part in parts:
            kind = part.get("part_kind")
            if kind == "user-prompt":
                step = {"source": "user", "message": _text(part.get("content"))}
                if part.get("timestamp"):
                    step["timestamp"] = part["timestamp"]
                steps.append(step)
            elif kind in ("tool-return", "retry-prompt"):
                _add_result(part, calls, steps, chat_id, warnings)
    return steps


def _agent_step(message: dict, parts: list[dict]) -> dict[str, Any]:
    def joined(kind: str, separator: str) -> str:
        texts = [p.get("content") for p in parts if p.get("part_kind") == kind]
        return separator.join(text for text in texts if text)

    step: dict[str, Any] = {"source": "agent", "message": joined("text", "")}
    if reasoning := joined("thinking", "\n"):
        step["reasoning_content"] = reasoning
    for key in ("model_name", "timestamp"):
        if message.get(key):
            step[key] = message[key]
    tool_calls = [_call(p) for p in parts if p.get("part_kind") == "tool-call"]
    if tool_calls:
        step["tool_calls"] = tool_calls
    if usage := message.get("usage"):
        step["metrics"] = {
            "prompt_tokens": usage.get("input_tokens"),
            "completion_tokens": usage.get("output_tokens"),
            "cached_tokens": usage.get("cache_read_tokens"),
        }
    if message.get("finish_reason"):
        step["extra"] = {"finish_reason": message["finish_reason"]}
    return step


def _call(part: dict) -> dict[str, Any]:
    raw = part.get("args")
    arguments = raw
    if not isinstance(raw, dict):
        try:
            arguments = json.loads(raw or "{}")
        except (TypeError, ValueError):
            arguments = None
    if not isinstance(arguments, dict):
        arguments = {"raw_arguments": _text(raw)}
    return {
        "tool_call_id": part.get("tool_call_id") or f"call-{uuid4().hex[:12]}",
        "function_name": part.get("tool_name") or "unknown",
        "arguments": arguments,
    }


def _add_result(
    part: dict,
    calls: dict[str, dict],
    steps: list[dict],
    chat_id: str,
    warnings: list[str],
) -> None:
    """Attach a tool result to the step whose call it answers."""
    call_id = part.get("tool_call_id")
    result: dict[str, Any] = {"content": _text(part.get("content"))}
    owner = calls.get(call_id) if call_id else None
    if owner is None:
        warnings.append(f"{chat_id}: tool result without a recorded call ({call_id})")
        owner = {"source": "system", "message": "Result of an unrecorded tool call"}
        steps.append(owner)
    else:
        result["source_call_id"] = call_id
    owner.setdefault("observation", {"results": []})["results"].append(result)


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)
