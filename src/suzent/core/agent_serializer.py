"""
Agent serialization module for persisting and restoring conversation state.

This module handles:
- Serializing pydantic-ai message history to JSON bytes
- Dumping it to JSON values for the chat log, reusing the items of messages
  that were already dumped, so a save costs the new tail rather than the
  whole conversation
- Deserializing message history and restoring it for the next turn
- Legacy v2 (smolagents) format detection and graceful fallback
"""

import json
import pickle
import threading
from collections import OrderedDict
from typing import Optional, Dict, Any, List, Sequence

from suzent.database.chat_log import DumpedState
from suzent.logger import get_logger

logger = get_logger(__name__)

# Format version for migration detection
STATE_FORMAT_VERSION = 3

# Tool arguments dropped from the model-facing schema. History persisted before
# the removal can still carry them, and pydantic-ai validates tool call args
# with additionalProperties=False, so a replayed legacy call would fail with
# extra_forbidden before it ever runs. Strip them on restore.
_REMOVED_TOOL_ARGS: dict[str, tuple[str, ...]] = {
    "run_command": ("language",),
    "start_command": ("language",),
}


# The last dump of each recently saved or restored chat. A turn restores once,
# then saves at every tool batch and twice at its end; only those few chats
# need a base, and each entry keeps its messages alive.
_DUMP_CACHE_SIZE = 4
_dumps: OrderedDict[str, DumpedState] = OrderedDict()
_dumps_lock = threading.Lock()


# ─── Public API ────────────────────────────────────────────────────────


def serialize_state(
    messages: list,
    model_id: Optional[str] = None,
    tool_names: Optional[List[str]] = None,
) -> Optional[bytes]:
    """
    Serialize pydantic-ai conversation messages to JSON bytes.

    Args:
        messages: Result of ``response.all_messages()`` from a pydantic-ai run.
        model_id: The model identifier string.
        tool_names: List of tool names that were active.

    Returns:
        JSON-encoded bytes, or None on failure.
    """
    try:
        from pydantic_core import to_jsonable_python

        state = {
            "version": STATE_FORMAT_VERSION,
            "model_id": model_id,
            "tool_names": tool_names or [],
            "message_history": to_jsonable_python(messages),
        }
        serialized_data = json.dumps(state, ensure_ascii=False, default=str).encode(
            "utf-8"
        )
        logger.debug(
            f"Serialized agent state: {len(messages)} messages, {len(serialized_data)} bytes"
        )
        return serialized_data

    except Exception as e:
        logger.error(f"Failed to serialize agent state: {e}")
        return None


def dump_state(
    messages: Sequence[Any],
    model_id: Optional[str] = None,
    tool_names: Optional[List[str]] = None,
    *,
    chat_id: Optional[str] = None,
    reuse: bool = True,
) -> Optional[DumpedState]:
    """Dump messages to the JSON values :func:`serialize_state` would encode.

    With *chat_id*, a message object that was dumped (or restored) for that
    chat before keeps its earlier item, so only new messages are converted,
    and the chat log, which shares those items, compares them by identity.
    That trusts messages not to change in place once dumped. History
    processors can change one (the reminder sanitizer does), so the turn's
    last save passes ``reuse=False`` to dump everything and record any drift.

    Returns None on failure, like :func:`serialize_state`.
    """
    try:
        from pydantic_core import to_jsonable_python

        base = _remembered(chat_id) if chat_id and reuse else None
        known = (
            {id(source): item for source, item in zip(base.sources, base.history)}
            if base is not None
            else {}
        )
        history: list[Any] = [known.get(id(message)) for message in messages]
        fresh = [index for index, item in enumerate(history) if item is None]
        if fresh:
            dumped = to_jsonable_python([messages[index] for index in fresh])
            for index, item in zip(fresh, dumped):
                history[index] = item
        state = DumpedState(
            meta={
                "version": STATE_FORMAT_VERSION,
                "model_id": model_id,
                "tool_names": tool_names or [],
            },
            history=history,
            sources=tuple(messages),
        )
    except Exception as e:
        logger.error(f"Failed to dump agent state: {e}")
        return None
    if chat_id:
        _remember(chat_id, state)
    logger.debug(
        f"Dumped agent state: {len(fresh)} of {len(messages)} messages converted"
    )
    return state


def forget_dump(chat_id: str) -> None:
    """Drop the chat's remembered dump, e.g. once its history was replaced."""
    with _dumps_lock:
        _dumps.pop(chat_id, None)


def deserialize_state(
    data: bytes | DumpedState | None, *, chat_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Deserialize agent state bytes back to a dict containing message_history.

    *data* may also be a :class:`DumpedState` read from the chat log, which
    skips encoding and decoding the history. With *chat_id*, the restored
    messages become the base of the chat's next :func:`dump_state`.

    Returns:
        Dict with keys:
        - ``message_history``: list of pydantic-ai ModelMessage objects
        - ``version``: int
        - ``model_id``: str | None
        - ``tool_names``: list[str]
        Or None if deserialization fails.
    """
    if isinstance(data, DumpedState):
        return _restore_dumped(data, chat_id)
    if not data:
        return None

    # --- Try JSON v3 (pydantic-ai messages) ---
    try:
        raw = json.loads(data.decode("utf-8"))
        if isinstance(raw, dict) and raw.get("version") == STATE_FORMAT_VERSION:
            return _restore_v3(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass

    # --- Try JSON v2 (legacy smolagents steps) ---
    try:
        raw = json.loads(data.decode("utf-8"))
        if isinstance(raw, dict) and raw.get("version") == 2:
            logger.info("Detected legacy v2 state — starting fresh conversation")
            return None  # Cannot meaningfully restore smolagents steps
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass

    # --- Try pickle (very old legacy) ---
    try:
        import pickle

        pickle.loads(data)
        logger.info("Detected legacy pickle state — starting fresh conversation")
        return None
    except Exception:
        pass

    logger.warning("Could not deserialize agent state in any format")
    return None


# ─── Internal helpers ──────────────────────────────────────────────────


def _remembered(chat_id: str) -> Optional[DumpedState]:
    with _dumps_lock:
        return _dumps.get(chat_id)


def _remember(chat_id: str, state: DumpedState) -> None:
    with _dumps_lock:
        _dumps[chat_id] = state
        _dumps.move_to_end(chat_id)
        while len(_dumps) > _DUMP_CACHE_SIZE:
            _dumps.popitem(last=False)


def _restore_dumped(
    state: DumpedState, chat_id: Optional[str]
) -> Optional[Dict[str, Any]]:
    """Restore a :class:`DumpedState` without encoding its history.

    Validation shares nested values with its input, and the input here is the
    chat log's cache, so it validates a copy. Pickling copies JSON values in
    a fraction of a JSON round trip.
    """
    version = state.meta.get("version")
    if version != STATE_FORMAT_VERSION:
        if version == 2:
            logger.info("Detected legacy v2 state — starting fresh conversation")
        else:
            logger.warning(f"Could not restore agent state of version {version!r}")
        return None
    history = pickle.loads(
        pickle.dumps(state.history, protocol=pickle.HIGHEST_PROTOCOL)
    )
    stripped = _strip_removed_tool_args(history)
    restored = _restore_v3({**state.meta, "message_history": history})
    if restored is not None and chat_id and not stripped:
        messages = restored["message_history"]
        if len(messages) == len(state.history):
            _remember(
                chat_id,
                DumpedState(
                    meta=dict(state.meta),
                    history=list(state.history),
                    sources=tuple(messages),
                ),
            )
    return restored


def _strip_removed_tool_args(history_data: Any) -> bool:
    """Drop arguments that are no longer part of a tool's schema, in place.

    Tool call args are stored either as a dict or as a JSON-encoded string,
    so both shapes are handled. Returns whether anything was dropped.
    """
    if not isinstance(history_data, list):
        return False
    changed = False

    for message in history_data:
        if not isinstance(message, dict):
            continue
        for part in message.get("parts") or []:
            if not isinstance(part, dict):
                continue
            removed = _REMOVED_TOOL_ARGS.get(str(part.get("tool_name") or ""))
            if not removed:
                continue

            args = part.get("args")
            if isinstance(args, str):
                try:
                    decoded = json.loads(args)
                except Exception:
                    continue
                if not isinstance(decoded, dict):
                    continue
                if any(key in decoded for key in removed):
                    for key in removed:
                        decoded.pop(key, None)
                    part["args"] = json.dumps(decoded)
                    changed = True
                    logger.debug(
                        f"Stripped legacy args {removed} from {part.get('tool_name')}"
                    )
            elif isinstance(args, dict):
                if any(key in args for key in removed):
                    for key in removed:
                        args.pop(key, None)
                    changed = True
                    logger.debug(
                        f"Stripped legacy args {removed} from {part.get('tool_name')}"
                    )
    return changed


def _restore_v3(raw: dict) -> Optional[Dict[str, Any]]:
    """Restore v3 format (pydantic-ai message history)."""
    try:
        from pydantic_ai.messages import ModelMessagesTypeAdapter

        history_data = raw.get("message_history")
        if history_data is None:
            return None

        _strip_removed_tool_args(history_data)

        messages = ModelMessagesTypeAdapter.validate_python(history_data)

        logger.debug(f"Restored v3 history: {len(messages)} messages")
        return {
            "version": STATE_FORMAT_VERSION,
            "message_history": messages,
            "model_id": raw.get("model_id"),
            "tool_names": raw.get("tool_names", []),
        }

    except Exception as e:
        logger.warning(f"Failed to restore v3 message history: {e}")
        # Log a snippet of history_data for debugging if it's not too large
        try:
            sample = str(history_data)[:500]
            logger.debug(f"History data sample that failed validation: {sample}")
        except Exception:
            pass
        return None
