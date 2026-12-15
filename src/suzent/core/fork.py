from __future__ import annotations

import json
from typing import Any

_NOT_V3 = object()


def _dict_display_run_id(message: dict[str, Any]) -> Any:
    meta = message.get("metadata")
    return meta.get("suzent_display_run_id") if isinstance(meta, dict) else None


def _dict_message_has_compaction_marker(message: dict[str, Any]) -> bool:
    from suzent.core.context_compressor import is_compaction_summary_text

    for part in message.get("parts") or ():
        if isinstance(part, dict) and is_compaction_summary_text(part.get("content")):
            return True
    return False


def _encode_v3_slice(
    raw: dict[str, Any], sliced_history: list[dict[str, Any]]
) -> bytes:
    sliced_raw = {
        **raw,
        "tool_names": raw.get("tool_names") or [],
        "message_history": sliced_history,
    }
    return json.dumps(sliced_raw, ensure_ascii=False).encode("utf-8")


def _slice_v3_agent_state(
    agent_state: bytes,
    selected_messages: list[dict[str, Any]],
    selected_assistant_count: int,
) -> Any:
    """Fast-path v3 JSON dict slicing that skips Pydantic model validation.

    Returns ``_NOT_V3`` when ``agent_state`` is not a well-formed v3 JSON payload
    so callers can fall back to ``deserialize_state``.
    """
    from suzent.core.agent_serializer import STATE_FORMAT_VERSION

    try:
        raw = json.loads(agent_state.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return _NOT_V3

    if not isinstance(raw, dict) or raw.get("version") != STATE_FORMAT_VERSION:
        return _NOT_V3

    history = raw.get("message_history")
    if not isinstance(history, list):
        return _NOT_V3

    if not all(
        isinstance(m, dict)
        and m.get("kind") in ("request", "response")
        and isinstance(m.get("parts"), list)
        for m in history
    ):
        return _NOT_V3

    selected = next(
        row for row in reversed(selected_messages) if row.get("role") == "assistant"
    )
    run_id = selected.get("_streaming_run_id")
    if run_id:
        matches = [
            index
            for index, message in enumerate(history)
            if _dict_display_run_id(message) == run_id
        ]
        if matches:
            return _encode_v3_slice(raw, history[: matches[-1] + 1])

        tool_ids = {
            part.get("toolCallId")
            for part in (selected.get("parts") or [])
            if isinstance(part, dict)
            and part.get("type") == "tool"
            and part.get("toolCallId")
        }
        starts = [
            index
            for index, message in enumerate(history)
            if message.get("kind") == "response"
            and any(
                isinstance(part, dict)
                and part.get("part_kind") == "tool-call"
                and part.get("tool_call_id") in tool_ids
                for part in (message.get("parts") or ())
            )
        ]
        if starts and not any(_dict_message_has_compaction_marker(m) for m in history):
            end = len(history)
            for index in range(max(starts) + 1, len(history)):
                message = history[index]
                if message.get("kind") == "request" and any(
                    isinstance(part, dict) and part.get("part_kind") == "user-prompt"
                    for part in (message.get("parts") or ())
                ):
                    end = index
                    break
            return _encode_v3_slice(raw, history[:end])

        return _state_from_display_messages(selected_messages)

    if any(row.get("_streaming_run_id") for row in selected_messages) or any(
        _dict_message_has_compaction_marker(message) for message in history
    ):
        return _state_from_display_messages(selected_messages)

    assistant_count = 0
    for index, message in enumerate(history):
        if message.get("kind") != "response":
            continue
        assistant_count += 1
        if assistant_count == selected_assistant_count:
            return _encode_v3_slice(raw, history[: index + 1])

    return _state_from_display_messages(selected_messages)


def _display_message_text(message: dict[str, Any]) -> str:
    """Return the agent-visible text from a persisted display message."""
    parts = message.get("parts")
    if isinstance(parts, list):
        segments: list[str] = []
        for part in parts:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text":
                txt = str(part.get("text") or "")
                if txt:
                    segments.append(txt)
            elif ptype == "tool":
                tname = str(part.get("toolName") or "tool")
                targs = str(part.get("args") or "").strip()
                tout = str(part.get("output") or "").strip()
                summary = f"\n[Tool: {tname}]"
                if targs:
                    summary += f" {targs[:240]}"
                if tout:
                    summary += f"\nResult: {tout[:600]}"
                segments.append(summary)
        if any(s.strip() for s in segments):
            return "\n".join(s for s in segments if s.strip())

    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(item) for item in content if isinstance(item, str))
    return ""


def _state_from_display_messages(messages: list[dict[str, Any]]) -> bytes | None:
    """Build a text-only agent history when no persisted model history is available."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
    )

    # Display rows from a chat that predates delimiter sanitizing can still hold
    # raw ones, and forking replays them into a fresh history.
    from suzent.core.system_reminder import make_user_prompt_part

    from suzent.core.agent_serializer import serialize_state

    history: list[Any] = []
    for message in messages:
        role = message.get("role")
        text = _display_message_text(message).strip()
        if not text:
            continue
        if role == "user":
            history.append(ModelRequest(parts=[make_user_prompt_part(text)]))
        elif role == "assistant":
            history.append(ModelResponse(parts=[TextPart(content=text)]))
    return serialize_state(history) if history else None


def _agent_state_at_display_point(
    agent_state: bytes | None,
    display_messages: list[dict[str, Any]],
    message_index: int,
) -> bytes | None:
    """Truncate persisted model history at the selected assistant display row."""
    selected_messages = display_messages[:message_index]
    selected_assistant_count = sum(
        message.get("role") == "assistant" for message in selected_messages
    )
    if agent_state and selected_assistant_count:
        fast_result = _slice_v3_agent_state(
            agent_state, selected_messages, selected_assistant_count
        )
        if fast_result is not _NOT_V3:
            return fast_result

    from pydantic_ai.messages import ModelResponse

    from suzent.core.agent_serializer import deserialize_state, serialize_state

    state = deserialize_state(agent_state) if agent_state else None
    if state and selected_assistant_count:
        history = state.get("message_history") or []
        selected = next(
            row for row in reversed(selected_messages) if row.get("role") == "assistant"
        )
        run_id = selected.get("_streaming_run_id")
        if run_id:
            matches = [
                index
                for index, message in enumerate(history)
                if (message.metadata or {}).get("suzent_display_run_id") == run_id
            ]
            if matches:
                return serialize_state(
                    history[: matches[-1] + 1],
                    model_id=state.get("model_id"),
                    tool_names=state.get("tool_names"),
                )
            # Older captured rows have no explicit boundary. Tool IDs identify
            # their model run without relying on display/model message counts.
            from pydantic_ai.messages import ModelRequest, ToolCallPart, UserPromptPart

            from suzent.core.context_compressor import _message_has_compaction_marker

            tool_ids = {
                part.get("toolCallId")
                for part in selected.get("parts", [])
                if part.get("type") == "tool" and part.get("toolCallId")
            }
            starts = [
                index
                for index, message in enumerate(history)
                if isinstance(message, ModelResponse)
                and any(
                    isinstance(part, ToolCallPart) and part.tool_call_id in tool_ids
                    for part in message.parts
                )
            ]
            if starts and not any(_message_has_compaction_marker(m) for m in history):
                end = len(history)
                for index in range(max(starts) + 1, len(history)):
                    message = history[index]
                    if isinstance(message, ModelRequest) and any(
                        isinstance(part, UserPromptPart) for part in message.parts
                    ):
                        end = index
                        break
                return serialize_state(
                    history[:end],
                    model_id=state.get("model_id"),
                    tool_names=state.get("tool_names"),
                )
            # Compaction may have removed this run entirely. A positional guess
            # can select a later turn or leave a dangling tool call.
            return _state_from_display_messages(selected_messages)

        from suzent.core.context_compressor import _message_has_compaction_marker

        if any(row.get("_streaming_run_id") for row in selected_messages) or any(
            _message_has_compaction_marker(message) for message in history
        ):
            return _state_from_display_messages(selected_messages)
        assistant_count = 0
        for index, message in enumerate(history):
            if not isinstance(message, ModelResponse):
                continue
            assistant_count += 1
            if assistant_count == selected_assistant_count:
                return serialize_state(
                    history[: index + 1],
                    model_id=state.get("model_id"),
                    tool_names=state.get("tool_names"),
                )

    return _state_from_display_messages(selected_messages)


def assistant_message_boundaries(messages: list[dict[str, Any]]) -> list[int]:
    """Return end-exclusive assistant boundaries, including tool continuations."""
    boundaries: list[tuple[str, int]] = []
    assistant_end: int | None = None
    awaiting_tool_continuation = False

    def flush_assistant() -> None:
        nonlocal assistant_end, awaiting_tool_continuation
        if assistant_end is not None:
            boundaries.append(("assistant", assistant_end))
        assistant_end = None
        awaiting_tool_continuation = False

    for index, message in enumerate(messages):
        role = message.get("role")
        raw_end = index + 1
        if role == "user":
            content = message.get("content")
            has_content = isinstance(content, str) and bool(content.strip())
            if (
                not has_content
                and not message.get("images")
                and not message.get("files")
            ):
                continue
            flush_assistant()
            boundaries.append(("user", raw_end))
        elif role in {"system_triggered", "trigger"}:
            flush_assistant()
            boundaries.append(("system_triggered", raw_end))
        elif role == "assistant":
            if assistant_end is None:
                assistant_end = raw_end
                awaiting_tool_continuation = False
            elif awaiting_tool_continuation:
                assistant_end = raw_end
                awaiting_tool_continuation = False
            else:
                flush_assistant()
                assistant_end = raw_end
            if message.get("tool_calls"):
                awaiting_tool_continuation = True
        elif role == "tool":
            if assistant_end is None:
                assistant_end = raw_end
            else:
                assistant_end = raw_end
            awaiting_tool_continuation = True
        else:
            flush_assistant()
            boundaries.append((str(role or "unknown"), raw_end))

    flush_assistant()
    return [end for role, end in boundaries if role == "assistant"]


def _validate_assistant_message_boundary(
    messages: list[dict[str, Any]], message_index: int
) -> None:
    """Ensure an end-exclusive raw index is an assistant bubble boundary."""
    if not 1 <= message_index <= len(messages):
        raise ValueError("message_index is outside the message history")
    if message_index not in assistant_message_boundaries(messages):
        raise ValueError("Conversation branches must start from an assistant message")


def fork_chat(
    source_chat_id: str,
    *,
    title: str | None = None,
    message_index: int | None = None,
    target_runtime: str | None = None,
    target_model: str | None = None,
    target_acp_agent_id: str | None = None,
    target_acp_agent_name: str | None = None,
) -> tuple[str, list[str]]:
    """Create an independent conversation branch without changing workspace files."""
    from suzent.database import get_database
    from suzent.database.chats import _reusable_chat_config

    db = get_database()
    source = db.get_chat(source_chat_id, copy_messages=False)
    if source is None:
        raise ValueError(f"Chat not found: {source_chat_id}")

    source_messages = list(source.messages or [])
    if message_index is not None:
        _validate_assistant_message_boundary(source_messages, message_index)
        branch_messages = source_messages[:message_index]
        if message_index == len(source_messages) and source.agent_state is not None:
            branch_agent_state = source.agent_state
        else:
            branch_agent_state = _agent_state_at_display_point(
                source.agent_state,
                source_messages,
                message_index,
            )
    else:
        branch_messages = source_messages
        branch_agent_state = source.agent_state
        if branch_agent_state is None and source_messages:
            branch_agent_state = _state_from_display_messages(source_messages)

    branch_config = _reusable_chat_config(source.config)
    branch_config.update(
        {
            "forked_from_chat_id": source_chat_id,
            "forked_from_chat_title": source.title,
            "forked_from_message_index": message_index
            if message_index is not None
            else len(source_messages),
        }
    )
    if target_runtime == "native":
        branch_config["runtime"] = "native"
        branch_config.pop("acp_agent_id", None)
        branch_config.pop("acp_agent_name", None)
        branch_config.pop("acp_session_id", None)
        if target_model:
            branch_config["model"] = target_model
    elif target_runtime == "acp":
        branch_config["runtime"] = "acp"
        if target_acp_agent_id:
            branch_config["acp_agent_id"] = target_acp_agent_id
            branch_config["acp_agent_name"] = (
                target_acp_agent_name or target_acp_agent_id
            )
        branch_config.pop("acp_session_id", None)
    elif target_model:
        branch_config["model"] = target_model

    new_chat_id = db.create_chat(
        title=title or f"{source.title} (fork)",
        config=branch_config,
        messages=branch_messages,
        agent_state=branch_agent_state,
        working_directory=source.working_directory,
        context_usage=dict(source.context_usage or {}),
        project_id=source.project_id,
    )

    return new_chat_id, []
