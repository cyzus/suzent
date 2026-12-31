"""
Streaming module for handling pydantic-ai agent response streaming with SSE.

This module provides functionality for streaming agent responses to clients
using Server-Sent Events (SSE), including:
- Async streaming via pydantic-ai's run_stream_events()
- Tool call and result events streamed in real time
- Text deltas assembled from PartStartEvent / PartDeltaEvent
- Human-in-the-loop (HITL) tool approval via pydantic-ai deferred tools
- Event formatting compatible with the AG-UI protocol
- Plan watching and updates
- Cooperative cancellation
"""

import asyncio
from copy import deepcopy
from datetime import datetime
import json
import math
import os
import time
import traceback
import uuid
from typing import Optional, Dict, Any, AsyncGenerator, Sequence

from pydantic_ai import (
    Agent,
)
from pydantic_ai.messages import (
    FunctionToolResultEvent,
    PartEndEvent,
    RetryPromptPart,
    ToolReturnPart,
)
from pydantic_ai.run import AgentRunResultEvent
from pydantic_ai.usage import RunUsage, UsageLimits
from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults, ToolDenied
from pydantic_ai.ui.ag_ui._event_stream import AGUIEventStream
from ag_ui.core import (
    RunAgentInput,
    CustomEvent,
    RunErrorEvent,
)
from ag_ui.encoder import EventEncoder

from suzent.core.agent_serializer import dump_state
from suzent.core.agent_deps import AgentDeps
from suzent.core.live_turn import LiveTurns, get_live_turns, message_content
from suzent.core.citation_manager import CitationManager
from suzent.core.model_recovery import (
    RETRY_DELAYS_SECONDS,
    classify_model_failure,
    failure_detail,
    retry_delay,
)
from suzent.core.prefill_probe import make_prefill_probe
from suzent.core.message_history import (
    is_tool_history_protocol_error,
    strip_tool_interactions,
    without_workspace_refs,
)
from suzent.core.stream_registry import (
    StreamControl,
    claim_stream_control,
    stream_controls,
    stop_stream,  # noqa: F401 — re-export for backwards compat
    merge_pending_auto_approvals,
    pop_pending_auto_approvals,
    register_active_stream,
    unregister_active_stream,
)
from suzent.database import get_database
from suzent.permissions import (
    PermissionContext,
    PermissionEngine,
    ToolPermissionRequest,
)
from suzent.permissions.models import CommandDecision, PermissionDecision
from suzent.permissions.audit import record_permission_audit
from suzent.logger import get_logger

logger = get_logger(__name__)


# Module-level encoder for custom events
_encoder = EventEncoder()


def tool_call_outcome(part: Any) -> str | None:
    """The failure a tool result carries, or None for an ordinary success.

    A rejected call (bad arguments, or the tool asking for a retry) comes back
    as a return marked ``retried`` (a retry prompt in older histories); a call
    that raised is a return marked ``failed``. Denials are reported through the
    approval events instead.
    """
    if isinstance(part, RetryPromptPart):
        return "failed" if part.tool_name else None
    if isinstance(part, ToolReturnPart):
        if part.outcome == "retried":
            return "failed"
        if part.outcome in ("failed", "interrupted"):
            return part.outcome
    return None


class _SuzentAGUIEventStream(AGUIEventStream):
    """Preserve Suzent custom events while converting pydantic-ai events."""

    async def handle_event(self, event: Any) -> AsyncGenerator[Any, None]:
        if isinstance(event, CustomEvent):
            if event.name == MODEL_RECOVERY_EVENT:
                async for closing_event in self._close_broken_part():
                    yield closing_event
            yield event
            return
        async for converted_event in super().handle_event(event):
            yield converted_event

    async def _close_broken_part(self) -> AsyncGenerator[Any, None]:
        """End the part a failed request left open, before its retry starts."""
        part = self._open_part
        if part is None:
            return
        for delta in self._open_part_deltas:
            try:
                part = delta.apply(part)
            except Exception:
                pass
        self._open_part = None
        self._open_part_deltas.clear()
        async for closing_event in self.handle_part_end(
            PartEndEvent(index=self._open_part_index, part=part)
        ):
            yield closing_event

    async def handle_function_tool_result(
        self, event: FunctionToolResultEvent
    ) -> AsyncGenerator[Any, None]:
        async for converted_event in super().handle_function_tool_result(event):
            yield converted_event
        # A tool result event carries only text, so a failed call would read
        # as an ordinary success; say how it ended alongside it.
        outcome = tool_call_outcome(event.part)
        if outcome:
            yield CustomEvent(
                name="tool_call_outcome",
                value={"toolCallId": event.part.tool_call_id, "outcome": outcome},
            )


class _ToolResultTimeout(TimeoutError):
    """Raised when a tool runs long enough that the LLM stream never delivers
    its result.

    Unlike the other stream timeouts (first event / idle), a tool-result
    timeout does not mean the provider connection is dead — it means a single
    tool call hung. The run loop catches this, synthesizes a failed tool result
    for the in-flight call(s), and resumes the agent so it can continue working
    instead of aborting the whole turn.
    """

    def __init__(self, timeout: float):
        super().__init__(
            f"Timed out waiting for LLM stream tool result after {timeout:.0f}s"
        )
        self.timeout = timeout


class _FirstEventTimeout(TimeoutError):
    """Raised when the provider never delivers the first event of a run.

    Distinct from the idle timeout so the run loop can retry it once: nothing
    has streamed yet, so the history is untouched and re-issuing the same
    request is safe. On a self-hosted server this usually means "still
    prefilling" or "queued behind another request", not "connection dead".
    """


# Per-chat lock serialising reads+writes to _pending_approvals in chat.config.
_pending_approval_locks: dict[str, asyncio.Lock] = {}


def _strip_incompatible_tool_state(
    history: list[Any],
    deferred_results: Optional[DeferredToolResults],
) -> tuple[list[Any], Optional[DeferredToolResults], int]:
    """Remove tool protocol state together so a retry cannot orphan results."""

    repaired_history, removed = strip_tool_interactions(history)
    if removed:
        deferred_results = None
    return repaired_history, deferred_results, removed


def _get_approval_lock(chat_id: str) -> asyncio.Lock:
    if chat_id not in _pending_approval_locks:
        _pending_approval_locks[chat_id] = asyncio.Lock()
    return _pending_approval_locks[chat_id]


async def remove_pending_approvals(
    chat_id: str,
    tool_call_ids: set[str] | None = None,
) -> None:
    """Remove resolved approvals, or clear all approvals when IDs are omitted."""

    from suzent.core.chat_status import notify_chat_status_changed

    def _remove() -> bool:
        db = get_database()
        config = db.get_chat_config(chat_id)
        if config is None:
            return False
        existing = config.get("_pending_approvals") or []
        if not isinstance(existing, list) or not existing:
            return False
        remaining = (
            []
            if tool_call_ids is None
            else [
                item
                for item in existing
                if not isinstance(item, dict)
                or str(item.get("toolCallId") or item.get("approvalId") or "")
                not in tool_call_ids
            ]
        )
        if remaining != existing:
            db.merge_chat_config(chat_id, {"_pending_approvals": remaining})
            return True
        return False

    async with _get_approval_lock(chat_id):
        if await asyncio.to_thread(_remove):
            notify_chat_status_changed(chat_id)


# Base wait for the provider's first stream event. This is a floor, not the
# whole budget: `_first_event_timeout` adds prefill time on top, because
# time-to-first-token grows with the prompt while a constant does not. A fixed
# 45s silently encoded "the provider prefills faster than 3.6k tok/s" -- true of
# hosted APIs, false of most self-hosted servers once a chat gets long.
_FIRST_STREAM_EVENT_TIMEOUT_SECONDS = 45.0
# Conservative prefill floor for a self-hosted server, as tokens/second at a
# short prompt. Override per deployment with SUZENT_PREFILL_TOKENS_PER_SECOND.
_DEFAULT_PREFILL_TOKENS_PER_SECOND = 1500.0
# Prefill is not linear in prompt length: attention is quadratic, so the
# effective tokens/second falls as the prompt grows. Measured on a 27B served by
# SGLang, cold: 1765 tok/s at 17k tokens, 1330 at 67k, 996 at 135k, 790 at 202k.
# Those four points fit `t = k * (n + 0.75 * n**2)`, n in units of 100k tokens,
# within 1%. Treating the rate as a single constant is what makes a deadline
# calibrated on short prompts fail on long ones -- exactly the case that hurts.
_PREFILL_CURVATURE = 0.75
_PREFILL_TOKEN_SCALE = 100_000.0
# Past this, a slow prefill is indistinguishable from a dead connection, and
# waiting longer only delays an error the user has to see anyway.
_MAX_FIRST_STREAM_EVENT_TIMEOUT_SECONDS = 600.0
# Below this, time-to-first-token is dominated by queueing and network latency
# rather than prefill, so dividing it into a tokens/second rate measures noise.
_MIN_PREFILL_SAMPLE_TOKENS = 2_000
# How often to ask a local server whether it is still doing prefill work.
_PREFILL_PROBE_INTERVAL_SECONDS = 5.0
# Progress is bursty -- a server prefilling in 8k-token chunks shows no movement
# across several consecutive polls -- so a stall has to be measured in tens of
# seconds. Below that this reports healthy servers as dead.
_PREFILL_STALL_LIMIT_SECONDS = 60.0
# Backstop for a server that is demonstrably working but will not finish. Only
# reachable while the counter keeps advancing; the deadline is otherwise the
# stall limit above.
_MAX_PREFILL_PROGRESS_WAIT_SECONDS = 1800.0
# How fast a model is allowed to forget that it was once slow. A cold prefill is
# rare -- most turns hit the server's prefix cache and look instant -- so the
# rate has to be learned from the worst case, not the average, or the deadline
# collapses to cache-hit speed and every genuine cold prefill fails.
_PREFILL_RATE_RECOVERY = 0.05
# model id -> slowest `k` (seconds per 100k tokens) observed for it this process.
_observed_prefill_k: Dict[str, float] = {}
_DEFAULT_TOOL_STREAM_EVENT_TIMEOUT_SECONDS = 60.0
_DRAFT_PERSIST_INTERVAL_SECONDS = 0.75
# How long a finished tool batch waits for the next model request, which
# brings pydantic-ai's own response and tool-result messages, before it is
# checkpointed from the stream's reconstruction instead.
_BATCH_CHECKPOINT_GRACE_SECONDS = 2.0


# A model call that went quiet or lost its connection mid-stream. The provider
# may have been working the whole time, so a fresh request can pick it up again.
MODEL_STALLED_CODE = "model_stalled"
# A failed model request is being retried; the client drops the broken response.
MODEL_RECOVERY_EVENT = "model_recovery"


def model_failure_code(error: object) -> Optional[str]:
    """Name a model failure so the client can explain it in the user's language."""
    from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError

    if not isinstance(error, BaseException):
        return None
    failure = classify_model_failure(error)
    if failure is None:
        return None
    if failure.run_error_code:
        return failure.run_error_code
    # An HTTP status means the provider answered; anything else here is a
    # dropped or unfinished response.
    if isinstance(error, ModelAPIError) and not isinstance(error, ModelHTTPError):
        return MODEL_STALLED_CODE
    return None


def _drop_unfinished_response(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove the trailing parts of a model response that broke off.

    A response only hands its tool calls over once it is complete, so a broken
    one ends in text, reasoning and calls that never ran. The retry streams
    that response again from scratch; keeping the fragment would show it twice.
    """
    dropped: list[dict[str, Any]] = []
    while parts:
        last = parts[-1]
        kind = last.get("type")
        unfinished_call = (
            kind == "tool" and last.get("state") == "running" and not last.get("output")
        )
        if kind not in ("text", "reasoning") and not unfinished_call:
            break
        dropped.append(parts.pop())
    return dropped


async def _wait_unless_cancelled(control: StreamControl, seconds: float) -> None:
    try:
        await asyncio.wait_for(control.cancel_event.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


def _stream_idle_timeout(model_id: str | None) -> float:
    from suzent.config import CONFIG
    from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID

    overrides = CONFIG.stream_idle_timeout_overrides
    if model_id and model_id in overrides:
        return overrides[model_id]
    provider_id = (model_id or "").partition("/")[0]
    provider = PROVIDER_REGISTRY_BY_ID.get(provider_id)
    canonical_id = provider.id if provider else provider_id
    default = (
        provider.stream_idle_timeout_seconds
        if provider and provider.stream_idle_timeout_seconds is not None
        else CONFIG.stream_idle_timeout_seconds
    )
    return overrides.get(
        provider_id,
        overrides.get(canonical_id, default),
    )


def _env_float(name: str) -> Optional[float]:
    """Read a positive float from the environment, ignoring unusable values."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        logger.warning("[Streaming] Ignoring non-numeric {}={!r}", name, raw)
        return None
    # `float()` accepts "nan" and "inf", and both survive a `<= 0` check: nan
    # compares false against everything, so it would sail through and then make
    # every wait expire instantly, and inf would disable the timeout outright.
    if not math.isfinite(value) or value <= 0:
        logger.warning("[Streaming] Ignoring out-of-range {}={!r}", name, raw)
        return None
    return value


def _prefill_shape(tokens: int) -> float:
    """Return the prompt's prefill cost in `k`-units (see _PREFILL_CURVATURE).

    Multiply by a model's learned `k` to predict its time-to-first-token.
    """
    n = tokens / _PREFILL_TOKEN_SCALE
    return n + _PREFILL_CURVATURE * n * n


def _record_prefill_rate(model_id: Optional[str], tokens: int, elapsed: float) -> None:
    """Learn how fast this model prefills, from how long its first event took.

    Deliberately asymmetric: a slower observation is believed at once, a faster
    one only nudges the estimate back down. The deadline has to cover the *worst*
    case, and with server-side prefix caching the common case is a cache hit that
    says nothing about how long a cold prefill takes -- the same server measured
    at 135s cold for a 134k-token prompt served it in 0.6s on the repeat.
    Averaging those together would shrink the window until the next cold prefill
    tripped it.
    """
    if not model_id or tokens < _MIN_PREFILL_SAMPLE_TOKENS or elapsed <= 0:
        return
    shape = _prefill_shape(tokens)
    if shape <= 0:
        return
    # Charging the whole wait to prefill overstates k, which lengthens the
    # deadline. That is the safe direction to be wrong in.
    k = elapsed / shape
    previous = _observed_prefill_k.get(model_id)
    if previous is None or k > previous:
        _observed_prefill_k[model_id] = k
    else:
        _observed_prefill_k[model_id] = previous + (
            (k - previous) * _PREFILL_RATE_RECOVERY
        )


def _first_event_timeout(
    run_kwargs: Dict[str, Any], model_id: Optional[str] = None
) -> float:
    """Return how long to wait for the first stream event of this run.

    Time-to-first-token is dominated by prefill, which grows super-linearly with
    the prompt, so the deadline follows the same curve. Only history is measured
    -- the system prompt and tool schemas add a roughly constant amount that the
    base term already covers.

    The cost coefficient is per model and learned from what that model has
    actually done (`_record_prefill_rate`), because a session mixing a hosted API
    with a local server has no single right value. Learning can only ever make
    the estimate *slower* than the configured floor, so a fast provider keeps the
    default behaviour and a slow one earns a longer leash unconfigured.

    SUZENT_FIRST_EVENT_TIMEOUT_S pins a fixed value and skips all of this;
    SUZENT_PREFILL_TOKENS_PER_SECOND moves the floor.
    """
    override = _env_float("SUZENT_FIRST_EVENT_TIMEOUT_S")
    if override is not None:
        return override

    from suzent.core.context_compressor import estimate_history_tokens

    try:
        tokens = estimate_history_tokens(run_kwargs.get("message_history") or [])
    except Exception:
        # An estimate is a nicety; never fail a run over one.
        tokens = 0

    rate = _env_float("SUZENT_PREFILL_TOKENS_PER_SECOND") or (
        _DEFAULT_PREFILL_TOKENS_PER_SECOND
    )
    k = _PREFILL_TOKEN_SCALE / rate
    learned = _observed_prefill_k.get(model_id or "")
    if learned is not None:
        k = max(k, learned)
    # A provider's silence budget also covers thinking before its first event.
    timeout = min(
        _FIRST_STREAM_EVENT_TIMEOUT_SECONDS + k * _prefill_shape(tokens),
        _MAX_FIRST_STREAM_EVENT_TIMEOUT_SECONDS,
    )
    return max(timeout, _stream_idle_timeout(model_id)) if model_id else timeout


def _serialize_tool_output(output: Any) -> str:
    """Render a tool result for persistence.

    The frontend reads structured fields back out of this (a sub-agent block
    recovers its task id and status from `metadata`), so every escape hatch
    here has to stay valid JSON. Falling back to `str()` produced a Python
    repr -- single-quoted, `True` rather than `true` -- which parses as
    nothing and silently cost the caller those fields.
    """
    if isinstance(output, dict):
        return json.dumps(output, ensure_ascii=False, default=str)
    if hasattr(output, "model_dump"):
        try:
            return json.dumps(output.model_dump(mode="json"), ensure_ascii=False)
        except Exception:
            # A value that JSON mode refuses; keep the shape and stringify the
            # offending leaves rather than dropping the whole envelope.
            try:
                return json.dumps(output.model_dump(), ensure_ascii=False, default=str)
            except Exception:
                return json.dumps({"message": str(output)}, ensure_ascii=False)
    return str(output) if output else ""


def _timed_out_agent_payload(task_id: str, timed_out_msg: str) -> str:
    """Envelope for an `agent` call the tool timeout cancelled.

    Carries a non-terminal status on purpose. Cancelling the call does not stop
    the sub-agent, and the frontend infers 'completed' from the mere presence of
    output when no status is given -- which would mark a run that may yet fail
    as a success and, being terminal, exclude it from the poll that would have
    found out. 'running' says "go and check", which is the truth here.
    """
    return json.dumps(
        {
            "success": False,
            "message": (
                f"{timed_out_msg} The sub-agent {task_id} it started "
                "may still be running."
            ),
            "metadata": {"task_id": task_id, "status": "running"},
        },
        ensure_ascii=False,
    )


def _deferred_approval_status(result: Any) -> str:
    """Map deferred approval results without relying on object truthiness."""
    return "denied" if result is False or isinstance(result, ToolDenied) else "executed"


def _event_type_value(event: Any) -> str:
    event_type = getattr(event, "type", "")
    return str(getattr(event_type, "value", event_type))


def _stringify_part_content(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    try:
        return json.dumps(raw, ensure_ascii=False)
    except Exception:
        return str(raw)


class _DraftDisplayAccumulator:
    """Accumulates AG-UI events into the frontend's persisted parts shape."""

    def __init__(
        self,
        chat_id: Optional[str],
        run_id: str,
        *,
        model_id: Optional[str] = None,
        live: Optional[LiveTurns] = None,
    ):
        self.chat_id = chat_id
        self.run_id = run_id
        self.model_id = model_id
        self._live = live
        self.parts: list[dict[str, Any]] = []
        self._tool_index: dict[str, dict[str, Any]] = {}
        self.last_persisted_at = 0.0
        self.dirty = False
        self.timestamp = datetime.now().astimezone().isoformat()
        # The journal write runs off the token loop, one at a time. Kept here
        # so the final forced persist can wait for it instead of racing it.
        self._persist_task: Optional["asyncio.Task[None]"] = None

    def snapshot(
        self, model_id: Optional[str] = None, *, finished_at: Optional[str] = None
    ) -> Optional[dict[str, Any]]:
        if not self.parts:
            return None
        return {
            "role": "assistant",
            "content": "\n\n".join(
                str(part.get("text") or "")
                for part in self.parts
                if part.get("type") == "text" and part.get("text")
            ),
            "parts": deepcopy(self.parts),
            "_streaming_run_id": self.run_id,
            "id": self.run_id,
            "timestamp": self.timestamp,
            "run_started_at": self.timestamp,
            **({"run_finished_at": finished_at} if finished_at else {}),
            "model": model_id,
        }

    def apply(self, event: Any) -> None:
        event_type = _event_type_value(event)

        if event_type == "TEXT_MESSAGE_START":
            self.parts.append(
                {
                    "type": "text",
                    "text": "",
                    "messageId": getattr(event, "message_id", ""),
                }
            )
            self.dirty = True
            return

        if event_type == "TEXT_MESSAGE_CONTENT":
            msg_id = getattr(event, "message_id", "")
            delta = getattr(event, "delta", "") or ""
            for index in range(len(self.parts) - 1, -1, -1):
                part = self.parts[index]
                if part.get("type") == "text" and part.get("messageId") == msg_id:
                    part["text"] = str(part.get("text") or "") + delta
                    self.dirty = True
                    return
            self.parts.append({"type": "text", "text": delta, "messageId": msg_id})
            self.dirty = True
            return

        # ag-ui-protocol 0.1.13 renamed the thinking family to REASONING_*, and
        # pydantic-ai emits whichever family the negotiated version calls for.
        # Accumulating only the legacy names dropped reasoning from the draft,
        # so a refresh mid-turn lost the thought the user was watching.
        if event_type in {
            "THINKING_START",
            "THINKING_TEXT_MESSAGE_START",
            "REASONING_START",
            "REASONING_MESSAGE_START",
        }:
            last = self.parts[-1] if self.parts else None
            if not last or last.get("type") != "reasoning" or last.get("text"):
                self.parts.append({"type": "reasoning", "text": ""})
                self.dirty = True
            return

        if event_type in {
            "THINKING_TEXT_MESSAGE_CONTENT",
            "REASONING_MESSAGE_CONTENT",
            # The new family's combined start+content event.
            "REASONING_MESSAGE_CHUNK",
        }:
            delta = getattr(event, "delta", "") or ""
            for index in range(len(self.parts) - 1, -1, -1):
                part = self.parts[index]
                if part.get("type") == "reasoning":
                    part["text"] = str(part.get("text") or "") + delta
                    self.dirty = True
                    return
            self.parts.append({"type": "reasoning", "text": delta})
            self.dirty = True
            return

        if event_type == "TOOL_CALL_START":
            tool_call_id = getattr(event, "tool_call_id", "")
            existing = self._tool_index.get(tool_call_id)
            if existing is None:
                part: dict[str, Any] = {
                    "type": "tool",
                    "toolCallId": tool_call_id,
                    "toolName": getattr(event, "tool_call_name", ""),
                    "args": "",
                    "state": "running",
                }
                self.parts.append(part)
                self._tool_index[tool_call_id] = part
            else:
                existing["toolName"] = getattr(
                    event, "tool_call_name", ""
                ) or existing.get("toolName")
                existing["state"] = "running"
                existing["approvalId"] = None
                existing.setdefault("args", "")
            self.dirty = True
            return

        if event_type == "TOOL_CALL_ARGS":
            tool_call_id = getattr(event, "tool_call_id", "")
            delta = getattr(event, "delta", "") or ""
            tool = self._ensure_tool(tool_call_id)
            tool["args"] = str(tool.get("args") or "") + delta
            self.dirty = True
            return

        if event_type == "TOOL_CALL_RESULT":
            tool_call_id = getattr(event, "tool_call_id", "")
            tool = self._ensure_tool(tool_call_id)
            tool["output"] = _stringify_part_content(getattr(event, "content", ""))
            tool["state"] = "completed"
            tool["approvalId"] = None
            self.dirty = True
            return

        if event_type == "CUSTOM":
            self._apply_custom(event)

    def apply_citation_sources(self, sources: list[dict[str, Any]]) -> None:
        self._merge_citation_sources(sources)

    async def maybe_persist(self, *, force: bool = False) -> None:
        if not self.chat_id or not self.parts:
            return

        if force:
            # A background write can still be in flight with the newest state
            # already in it — scheduling one clears ``dirty``, so a clean draft
            # is not the same as "nothing left to write". The turn is not
            # finished until that write lands: returning here would let the
            # encoder emit ``done`` while the draft is still going to disk,
            # where a reload could read stale content and the late write could
            # race the finalizer and restore a draft over the finished
            # response.
            await self._await_persist_task()
            if not self.dirty:
                return
        elif not self.dirty:
            return

        now = time.monotonic()
        if not force and now - self.last_persisted_at < _DRAFT_PERSIST_INTERVAL_SECONDS:
            return

        # A write already in flight is reason enough to skip this round: the
        # draft stays dirty and a later event persists the newer state. Waiting
        # would put the disk back in front of the token stream, which is the
        # whole thing this avoids. (The forced path waited for it above.)
        if (
            not force
            and self._persist_task is not None
            and not self._persist_task.done()
        ):
            return

        snapshot = [dict(part) for part in self.parts]
        self.last_persisted_at = now
        self.dirty = False
        live = self.live
        # A reload mid-turn reads this overlay; the journal is only for a crash.
        self._publish_snapshot(snapshot)
        coro = asyncio.wrap_future(
            live.record(
                self.chat_id,
                self.run_id,
                snapshot,
                started_at=self.timestamp,
                model=self.model_id,
            )
        )
        if force:
            # The last write of a turn has to land before the stream reports
            # itself finished, so this one is waited on.
            try:
                await coro
            except Exception:
                self.dirty = True
                raise
            return
        self._persist_task = asyncio.create_task(self._persist_quietly(coro))

    def _publish_snapshot(self, snapshot: list[dict[str, Any]]) -> None:
        self.live.publish(
            self.chat_id,
            {
                "role": "assistant",
                "content": message_content(snapshot),
                "parts": snapshot,
                "_streaming_draft": True,
                "_streaming_run_id": self.run_id,
                "run_started_at": self.timestamp,
            },
        )

    def publish_overlay(self) -> None:
        """Expose the latest parts in the live overlay without waiting for the journal interval."""
        if not self.chat_id or not self.parts:
            return
        self._publish_snapshot([dict(part) for part in self.parts])

    def tool_media_payload(self, tool_call_id: str) -> dict[str, Any] | None:
        """Opaque mobile media descriptors for a completed tool call, if any."""
        tool = self._find_tool(tool_call_id)
        if tool is None:
            return None
        from suzent.mobile.media import media_items

        items = media_items(tool)
        if not items:
            return None
        return {"toolCallId": tool_call_id, "media": items}

    @property
    def live(self) -> LiveTurns:
        if self._live is None:
            self._live = get_live_turns()
        return self._live

    async def finish(self, finished_at: str) -> None:
        """Mark the journal finished and fsync it."""
        if not self.chat_id or not self.parts:
            return
        await asyncio.wrap_future(
            self.live.finish(self.chat_id, self.run_id, finished_at)
        )

    async def _await_persist_task(self) -> None:
        """Wait for a background draft write to finish, if one is running."""
        task = self._persist_task
        if task is not None and not task.done():
            await task

    async def _persist_quietly(self, coro: Any) -> None:
        """Run a draft write, logging rather than raising: a draft that fails
        to save must not take the stream down with it."""
        try:
            await coro
        except Exception as exc:
            self.dirty = True
            logger.debug(f"[Streaming] Draft persist failed: {exc}")

    def _find_tool(self, tool_call_id: str) -> Optional[dict[str, Any]]:
        return self._tool_index.get(tool_call_id)

    def _ensure_tool(self, tool_call_id: str) -> dict[str, Any]:
        tool = self._tool_index.get(tool_call_id)
        if tool is not None:
            return tool
        tool = {
            "type": "tool",
            "toolCallId": tool_call_id,
            "toolName": "unknown",
            "args": "",
            "state": "running",
        }
        self.parts.append(tool)
        self._tool_index[tool_call_id] = tool
        return tool

    def _apply_custom(self, event: Any) -> None:
        name = getattr(event, "name", "")
        value = getattr(event, "value", None)
        if name == MODEL_RECOVERY_EVENT and isinstance(value, dict):
            for dropped in _drop_unfinished_response(self.parts):
                self._tool_index.pop(str(dropped.get("toolCallId") or ""), None)
            self.parts.append({"type": "model-notice", "modelNotice": dict(value)})
            self.dirty = True
        elif name == "tool_approval_request" and isinstance(value, dict):
            tool_call_id = str(value.get("toolCallId") or value.get("approvalId") or "")
            tool = self._ensure_tool(tool_call_id)
            tool["state"] = "approval-requested"
            tool["approvalId"] = value.get("approvalId")
            tool["permission"] = value.get("decision")
            tool["toolName"] = (
                value.get("toolName") or tool.get("toolName") or "unknown"
            )
            if not tool.get("args") and value.get("args") is not None:
                tool["args"] = _stringify_part_content(value.get("args"))
            self.dirty = True
        elif name == "tool_permission_decision" and isinstance(value, dict):
            tool_call_id = str(value.get("toolCallId") or "")
            tool = self._ensure_tool(tool_call_id)
            tool["permissionDecision"] = dict(value)
            if value.get("toolName"):
                tool["toolName"] = value["toolName"]
            self.dirty = True
        elif name == "tool_permission_resolution" and isinstance(value, dict):
            tool_call_id = str(value.get("toolCallId") or "")
            tool = self._ensure_tool(tool_call_id)
            tool["permissionResolution"] = dict(value)
            if value.get("toolName"):
                tool["toolName"] = value["toolName"]
            if tool.get("state") == "approval-requested" and not tool.get("output"):
                tool["state"] = (
                    "error" if value.get("behavior") == "deny" else "running"
                )
                tool["approvalId"] = None
            self.dirty = True
        elif name == "tool_approval_result" and isinstance(value, dict):
            tool_call_id = str(value.get("toolCallId") or "")
            tool = self._ensure_tool(tool_call_id)
            if value.get("toolName"):
                tool["toolName"] = value["toolName"]
            tool["state"] = (
                "completed" if value.get("status") == "executed" else "error"
            )
            tool["output"] = _stringify_part_content(value.get("output"))
            tool["approvalId"] = None
            self.dirty = True
        elif (
            name == "incoming_message"
            and isinstance(value, dict)
            and not value.get("persisted")
        ):
            # Kept in order among the reply's parts, so a reload mid-turn still
            # shows the message where the run took it in.
            self.parts.append(
                {"type": "incoming-message", "text": str(value.get("content") or "")}
            )
            self.dirty = True
        elif name == "code_mode_call" and isinstance(value, dict):
            tool = self._ensure_tool(str(value.get("toolCallId") or ""))
            tool["parentToolCallId"] = value.get("parentToolCallId")
            self.dirty = True
        elif name == "tool_display" and isinstance(value, dict):
            tool_call_id = str(value.get("toolCallId") or "")
            tool = self._ensure_tool(tool_call_id)
            tool["displayData"] = value
            self.dirty = True
        elif name == "shell_output_delta" and isinstance(value, dict):
            tool_call_id = str(value.get("toolCallId") or "")
            delta = value.get("delta")
            tool = self._find_tool(tool_call_id)
            if (
                tool is not None
                and tool.get("state") != "completed"
                and isinstance(delta, str)
            ):
                prefix = "[stderr]\n" if value.get("stream") == "stderr" else ""
                tool["output"] = (str(tool.get("output") or "") + prefix + delta)[
                    -128 * 1024 :
                ]
                self.dirty = True
        elif name == "tool_call_outcome" and isinstance(value, dict):
            tool = self._ensure_tool(str(value.get("toolCallId") or ""))
            tool["outcome"] = value.get("outcome")
            self.dirty = True
        elif name == "a2ui.render" and isinstance(value, dict):
            # Deferred surfaces (ask_question) are transient: the agent is blocked
            # on them and the frontend drops them the moment the user answers.
            # Persisting one into the draft makes the answered question render a
            # second time when the finished turn is reloaded from the backend.
            if value.get("target", "inline") in {"inline", "canvas"} and not value.get(
                "deferred"
            ):
                existing = next(
                    (
                        part
                        for part in self.parts
                        if part.get("type") == "a2ui"
                        and part.get("surface", {}).get("id") == value.get("id")
                    ),
                    None,
                )
                if existing is not None:
                    existing["surface"] = deepcopy(value)
                else:
                    self.parts.append({"type": "a2ui", "surface": deepcopy(value)})
                self.dirty = True
        elif name == "citation_sources" and isinstance(value, dict):
            self._merge_citation_sources(value.get("sources"))

    def _merge_citation_sources(self, incoming: Any) -> None:
        if not isinstance(incoming, list) or not incoming:
            return
        for part in self.parts:
            if part.get("type") != "citation-sources":
                continue
            existing = part.get("citationSources")
            if not isinstance(existing, list):
                existing = []
            by_id = {
                str(source.get("id")): dict(source)
                for source in existing
                if isinstance(source, dict) and source.get("id")
            }
            for source in incoming:
                if isinstance(source, dict) and source.get("id"):
                    by_id[str(source["id"])] = dict(source)
            part["citationSources"] = list(by_id.values())
            self.dirty = True
            return
        self.parts.append(
            {
                "type": "citation-sources",
                "citationSources": [
                    dict(source)
                    for source in incoming
                    if isinstance(source, dict) and source.get("id")
                ],
            }
        )
        self.dirty = True


def _encode_custom(name: str, value: Any) -> str:
    """Encode a custom AG-UI event as an SSE string."""
    return _encoder.encode(CustomEvent(name=name, value=value))


def _tool_timeout_from_event(event: Any) -> float:
    """Return a stream wait timeout while pydantic-ai is executing a tool.

    ``math.inf`` means "do not time this tool out"; the caller turns that into a
    bare ``await`` with no deadline.
    """
    timeout = _DEFAULT_TOOL_STREAM_EVENT_TIMEOUT_SECONDS
    part = getattr(event, "part", None)
    tool_name = getattr(part, "tool_name", "")
    if tool_name == "agent":
        # A blocking sub-agent call is not a tool that might hang -- it is another
        # agent doing real work, for as long as the work takes. It runs the same
        # stream loop with the same first-event/idle/tool windows, so a genuinely
        # wedged child is already bounded from the inside; a deadline out here
        # only ever fires on a child that is working fine, and cancelling the
        # call does not stop it. That leaves the parent holding a synthesized
        # failure for a run that is still going.
        return math.inf
    if tool_name == "ask_question":
        # The call is waiting on a person, who may take as long as they like.
        return math.inf
    if tool_name == "run_code":
        from suzent.core.code_mode import RUN_CODE_STREAM_TIMEOUT_SECONDS

        return RUN_CODE_STREAM_TIMEOUT_SECONDS
    if tool_name not in ("run_command", "agent_send"):
        return timeout

    args = getattr(part, "args", None)
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = None
    if not isinstance(args, dict):
        args = {}
    if tool_name == "agent_send":
        # Waiting for a reply is waiting on another agent's whole turn, the
        # same case as a blocking sub-agent above.
        return math.inf if args.get("wait") is True else timeout
    from suzent.tools.shell.shell_tools import RunCommandTool

    return RunCommandTool.stream_wait_timeout_seconds(args.get("timeout"))


def _tool_search_class_names(event: Any) -> list[str]:
    """Return Suzent class names discovered by a native or fallback tool search."""
    part = getattr(event, "part", None) or getattr(event, "result", None)
    if getattr(part, "tool_kind", None) != "tool-search":
        return []
    discovered = getattr(part, "discovered_tools", None)
    if not isinstance(discovered, list):
        return []

    from suzent.tools.registry import get_tool_class_name

    names: list[str] = []
    for match in discovered:
        runtime_name = match.get("name") if isinstance(match, dict) else None
        class_name = get_tool_class_name(runtime_name) if runtime_name else None
        if class_name:
            names.append(class_name)
    return names


def _function_tool_result_part(event: Any) -> Any:
    """Read a tool result across pydantic-ai event schema versions."""
    return getattr(event, "part", None) or getattr(event, "result", None)


def _run_result_usage(result: Any) -> Any:
    """Read run usage (a property since pydantic-ai 2.64)."""
    return result.usage


def _incoming_message_texts(event: Any) -> list[str]:
    """What to show for messages a live run took in mid-turn.

    Another agent's message reaches a busy chat by injection rather than a new
    turn; without this the chat showed nothing of it until the turn ended.
    """
    from pydantic_ai.messages import ModelRequest, UserPromptPart
    from suzent.core.system_reminder import extract_system_reminder_display_trigger

    texts: list[str] = []
    for message in getattr(event, "messages", ()) or ():
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                shown = extract_system_reminder_display_trigger(part.content)
                if shown:
                    texts.append(shown)
    return texts


def _make_run_injector(stream: Any) -> Any:
    """Return ``inject(content) -> enqueue_id | None`` for a live pydantic-ai run.

    Injected content is delivered at the run's next model request (or as a
    redirect if the agent would otherwise end), so nothing in flight is torn
    down -- unlike a steer, which cancels the run and replays from the last
    checkpoint. `run_stream_events` does not expose the run handle, hence the
    private accessor; every failure mode degrades to "not injectable" so the
    caller falls back to running a fresh turn.
    """

    def inject(content: str) -> Optional[str]:
        try:
            # Already finished: a queued message would never be drained.
            if getattr(stream, "result", None) is not None:
                return None
            agent_run = stream._agent_run()
        except Exception:
            return None  # run not started yet, or a handle that binds no run
        enqueue = getattr(agent_run, "enqueue", None)
        if enqueue is None:
            return None
        try:
            return enqueue(content, priority="asap")
        except Exception as exc:
            logger.warning("[Streaming] Could not inject into live run: {}", exc)
            return None

    return inject


async def _await_model_event(
    stream: Any,
    deadline: float,
    probe: Any,
    chat_id: str | None = None,
    control: StreamControl | None = None,
) -> Any:
    """Await an event the model owes us, extending the wait while it works.

    Used for both waits that sit behind a model request: the run's first event,
    and the first event after a tool result -- which is also a prefill, because
    the tool output has to be read back in. A flat idle window treats that
    second one as if the model were merely slow.

    With no probe this is exactly a `deadline`-second wait. With one, the server
    is asked every few seconds whether it is still working, and the wait is
    extended for as long as it says yes -- which is how a slow prefill survives
    a deadline that a stopwatch would have enforced against it.

    The probe can only ever *extend* the wait, never shorten it. A stall is not
    grounds to give up until the deadline has passed anyway, because the signals
    are indirect: the prefill counter is server-wide and does not move while a
    request waits its turn behind a long decode, and `busy` is a gauge that has
    been observed reading zero mid-prefill. Either could say "idle" about a
    perfectly healthy request, and paying for that mistake means losing the
    user's turn.

    A probe returning None means "cannot tell", not "stalled": on an unreachable
    or metrics-less server this degrades to the plain deadline.
    """
    task = asyncio.ensure_future(anext(stream))
    from suzent.config import CONFIG
    from suzent.core.stream_registry import push_custom_event

    from suzent.core.stream_registry import ModelWait

    wait = ModelWait(deadline, CONFIG.stream_wait_extension_seconds)
    extension_task = asyncio.create_task(wait.extended.wait())
    if control is not None:
        control.model_wait = wait
    stage: str | None = None
    started = time.monotonic()
    from suzent.core.context_compressor import compaction_seconds

    compacted_before = compaction_seconds(chat_id)

    def elapsed() -> float:
        # Compaction runs before the model request this wait is for, and
        # reports its own progress, so its time is not the model being silent.
        compacting = compaction_seconds(chat_id) - compacted_before
        return time.monotonic() - started - compacting

    async def publish(new_stage: str) -> None:
        nonlocal stage
        stage = new_stage
        if chat_id:
            await push_custom_event(
                chat_id,
                "model_response_wait",
                {
                    "active": True,
                    "stage": stage,
                    "wait_id": wait.wait_id,
                    "can_extend": control is not None and wait.can_extend,
                    "timeout_seconds": wait.timeout_seconds,
                },
            )

    try:
        stalled = 0.0
        previous = await probe() if probe is not None else None
        probing = previous is not None
        while True:
            waited = elapsed()
            if wait.extended.is_set() and stage != "extended":
                deadline = wait.timeout_seconds
                await publish("extended")
            if chat_id and stage != "extended":
                if waited >= CONFIG.stream_wait_slow_seconds and stage != "slow":
                    await publish("slow")
                elif waited >= CONFIG.stream_wait_notice_seconds and stage is None:
                    await publish("waiting")
            slice_seconds = (
                _PREFILL_PROBE_INTERVAL_SECONDS
                if probing
                else max(deadline - waited, 0.0)
            )
            if chat_id and stage != "extended":
                notice_at = (
                    min(
                        CONFIG.stream_wait_notice_seconds,
                        CONFIG.stream_wait_slow_seconds,
                    )
                    if stage is None
                    else CONFIG.stream_wait_slow_seconds
                )
                if notice_at > waited:
                    slice_seconds = min(slice_seconds, notice_at - waited)
            pending = {task}
            if not extension_task.done():
                pending.add(extension_task)
            done, _ = await asyncio.wait(
                pending, timeout=slice_seconds, return_when=asyncio.FIRST_COMPLETED
            )
            if task in done:
                return task.result()
            if extension_task in done:
                continue
            waited = elapsed()
            if not probing:
                if waited >= deadline:
                    raise asyncio.TimeoutError
                continue
            current = await probe()
            if current is None:
                probing = False
                if waited >= deadline:
                    raise asyncio.TimeoutError
                continue
            if current.progress > previous.progress or current.busy:
                stalled = 0.0
            else:
                stalled += slice_seconds
            previous = current
            if (
                stalled >= _PREFILL_STALL_LIMIT_SECONDS and waited >= deadline
            ) or waited >= _MAX_PREFILL_PROGRESS_WAIT_SECONDS:
                raise asyncio.TimeoutError
    finally:
        for pending_task in (task, extension_task):
            if not pending_task.done():
                pending_task.cancel()
        await asyncio.gather(task, extension_task, return_exceptions=True)
        if control is not None and control.model_wait is wait:
            control.model_wait = None
        if stage is not None and chat_id:
            await push_custom_event(chat_id, "model_response_wait", {"active": False})


async def _iter_stream_events_with_timeout(
    agent: Any,
    prompt: Any,
    run_kwargs: Dict[str, Any],
    control: Any = None,
    chat_id: Optional[str] = None,
) -> AsyncGenerator[Any, None]:
    """Yield stream events, failing fast if the provider never produces one."""
    async with agent.run_stream_events(prompt, **run_kwargs) as stream:
        if control is not None:
            control.inject = _make_run_injector(stream)
        try:
            first_event = True
            last_event_type: str | None = None
            _model_id = getattr(agent, "_model_id", None)
            _started = time.monotonic()
            _probe = make_prefill_probe(_model_id)
            # tool_call_id -> that call's own wait window. Kept per call rather
            # than as a batch-wide maximum: a batch mixing an unbounded `agent`
            # call with an ordinary tool would otherwise inherit the agent's
            # window for the whole batch and keep it after the agent returned,
            # so a peer that hung afterwards would wait forever instead of
            # raising _ToolResultTimeout for the run loop to recover from.
            in_flight: Dict[Any, float] = {}
            anon_calls = 0
            while True:
                if first_event:
                    timeout = _first_event_timeout(run_kwargs, _model_id)
                    phase = "first event"
                elif in_flight:
                    timeout = max(in_flight.values())
                    phase = "tool result"
                else:
                    timeout = _stream_idle_timeout(_model_id)
                    phase = "next event"
                try:
                    if phase != "tool result":
                        # Both model-side waits are prefills, so both can be
                        # answered by asking whether the server is still working.
                        # A tool-result wait is not: the model is idle by
                        # definition while our own tool runs.
                        event = await _await_model_event(
                            stream, timeout, _probe, chat_id, control
                        )
                    elif timeout == math.inf:
                        event = await anext(stream)
                    else:
                        event = await asyncio.wait_for(anext(stream), timeout=timeout)
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError as exc:
                    logger.warning(
                        "[Streaming] Event wait timed out: chat={} model={} phase={} "
                        "timeout_s={} last_event={}",
                        chat_id,
                        _model_id,
                        phase,
                        timeout,
                        last_event_type,
                    )
                    if phase == "tool result":
                        # A single tool hung; let the run loop recover by feeding a
                        # failed tool result back to the agent rather than aborting.
                        raise _ToolResultTimeout(timeout) from exc
                    if first_event:
                        # Nothing streamed yet, so the run loop can safely reissue
                        # the identical request once before giving up.
                        raise _FirstEventTimeout(
                            f"Timed out waiting for LLM stream {phase} "
                            f"after {timeout:.0f}s"
                        ) from exc
                    raise TimeoutError(
                        f"Timed out waiting for LLM stream {phase} after {timeout:.0f}s"
                    ) from exc
                if first_event:
                    from suzent.core.context_compressor import estimate_history_tokens

                    try:
                        _prefill_tokens = estimate_history_tokens(
                            run_kwargs.get("message_history") or []
                        )
                    except Exception:
                        _prefill_tokens = 0
                    _record_prefill_rate(
                        _model_id, _prefill_tokens, time.monotonic() - _started
                    )
                first_event = False
                last_event_type = type(event).__name__
                event_kind = getattr(event, "event_kind", "")
                if event_kind == "function_tool_call":
                    call_part = getattr(event, "part", None)
                    call_id = getattr(call_part, "tool_call_id", None)
                    if call_id is None:
                        anon_calls += 1
                        call_id = f"_unidentified-{anon_calls}"
                    in_flight[call_id] = _tool_timeout_from_event(event)
                elif event_kind == "function_tool_result":
                    result_part = _function_tool_result_part(event)
                    result_id = getattr(result_part, "tool_call_id", None)
                    if result_id in in_flight:
                        in_flight.pop(result_id)
                    elif in_flight:
                        # No id to match on; retire the oldest so the set drains.
                        in_flight.pop(next(iter(in_flight)))
                elif event_kind == "enqueued_messages":
                    # The run drained an injected message into its history.
                    # Confirming it is what lets the sender ack rather than
                    # redeliver, and what tells a watching UI that the message
                    # was picked up rather than merely sent.
                    enqueue_id = getattr(event, "enqueue_id", None)
                    if enqueue_id and control is not None:
                        control.mark_injected(enqueue_id)
                    if enqueue_id and chat_id:
                        from suzent.core.stream_registry import push_custom_event

                        await push_custom_event(
                            chat_id,
                            "agent_absorbed_message",
                            {"enqueue_id": enqueue_id},
                        )
                yield event
        finally:
            # The hook is only meaningful while this run is live. A stale one is
            # already inert (it refuses a finished run, and an undelivered
            # injection falls back to a fresh turn), but clearing it keeps the
            # "is a run accepting messages?" answer honest.
            if control is not None:
                control.inject = None


def _safe_args_preview(args: Any, max_len: int = 500) -> dict:
    """Truncate large arg values for the approval dialog."""
    if not isinstance(args, dict):
        return {}
    preview = {}
    for k, v in args.items():
        if v is None:
            continue
        s = str(v)
        preview[k] = (s[:max_len] + "\u2026") if len(s) > max_len else s
    return preview


def _tool_call_args_dict(tool_call: Any) -> dict[str, Any]:
    """Decode provider-specific tool-call argument representations."""
    args_as_dict = getattr(tool_call, "args_as_dict", None)
    if callable(args_as_dict):
        try:
            parsed = args_as_dict()
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass

    raw = getattr(tool_call, "args", None)
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


async def _evaluate_deferred_approvals(
    approvals: list[Any],
    permission_engine: PermissionEngine,
    permission_context: PermissionContext,
) -> list[tuple[Any, dict[str, Any], PermissionDecision]]:
    """Evaluate all deferred tool calls in one turn concurrently.

    Preserves the original tool-call order so audit logs, SSE decisions, and
    approval cards stay deterministic while reducing batch review latency from
    ``N * review_time`` to ``1 * review_time``.
    """
    items = [(tc, _tool_call_args_dict(tc)) for tc in approvals]
    if not items:
        return []
    decisions = await asyncio.gather(
        *(
            permission_engine.evaluate(
                ToolPermissionRequest(
                    tool_name=tc.tool_name,
                    args=args_dict,
                    tool_call_id=tc.tool_call_id,
                ),
                permission_context,
            )
            for tc, args_dict in items
        )
    )
    return [
        (tc, args_dict, decision)
        for (tc, args_dict), decision in zip(items, decisions, strict=True)
    ]


def _permission_decision_payload(
    *,
    tool_call_id: str,
    tool_name: str,
    decision: PermissionDecision,
) -> dict[str, Any]:
    """Build the stable, user-visible permission decision event payload."""
    metadata = decision.metadata
    categories = metadata.get("risk_categories")
    if not isinstance(categories, list):
        categories = []
    reviewer_model = metadata.get("reviewer_model")
    if not isinstance(reviewer_model, str):
        reviewer_model = None
    confidence = metadata.get("confidence")
    if not isinstance(confidence, (str, int, float)):
        confidence = None
    return {
        "toolCallId": tool_call_id,
        "toolName": tool_name,
        "behavior": decision.behavior.value,
        "source": decision.source.value,
        "reason": decision.reason[:1000],
        "reasonCode": decision.reason_code,
        "risk": decision.risk.value,
        "confidence": confidence,
        "riskCategories": [str(value)[:80] for value in categories[:8]],
        "reviewerModel": reviewer_model[:200] if reviewer_model else None,
    }


def _find_tool_return_parts(
    msg: Any,
    current_deferred: Optional[DeferredToolResults],
    seen_tool_call_ids: Optional[set[str]] = None,
) -> list[tuple[str, str, str, str]]:
    """
    Extract tool return parts from a message for HITL recovery events.

    In pydantic-ai, ToolReturnPart is found inside ModelRequest messages
    (not ModelResponse, which only holds model-generated text/tool-calls).

    Returns list of tuples: (tool_call_id, tool_name, approval_status, output)
    """
    if not current_deferred or not hasattr(msg, "parts"):
        return []
    if msg.__class__.__name__ != "ModelRequest":
        return []

    results = []
    for part in msg.parts:
        if part.__class__.__name__ == "ToolReturnPart":
            tool_call_id = getattr(part, "tool_call_id", None)
            if tool_call_id and tool_call_id in current_deferred.approvals:
                if (
                    seen_tool_call_ids is not None
                    and tool_call_id in seen_tool_call_ids
                ):
                    continue
                tool_name = getattr(part, "tool_name", "unknown")
                status = _deferred_approval_status(
                    current_deferred.approvals[tool_call_id]
                )
                output = (
                    getattr(part, "output", None)
                    or getattr(part, "content", None)
                    or getattr(part, "text", None)
                    or ""
                )
                output = _serialize_tool_output(output)
                logger.debug(
                    f"[Streaming] Found tool return part: {tool_call_id} -> {tool_name}, "
                    f"output_len={len(output)}"
                )
                results.append((tool_call_id, tool_name, status, output))
                if seen_tool_call_ids is not None:
                    seen_tool_call_ids.add(tool_call_id)
    return results


async def _queue_custom_event(
    out_queue: asyncio.Queue,
    event_name: str,
    data: Any,
) -> None:
    """Encode and queue a custom AG-UI event."""
    await out_queue.put(("chunk", _encode_custom(event_name, data)))


def roll_back_heartbeat(history: list, original_count: int, deps: Any) -> list:
    """Drop a quiet heartbeat's whole exchange, its own prompt included.

    The history handed to the stream already ends with the heartbeat prompt,
    so its starting length is one past where the conversation stood. Rolling
    back to that length kept the prompt, and the processor then re-attached
    the HEARTBEAT_OK reply to it -- both resurfaced on the next turn.
    """
    turn_start = getattr(deps, "turn_start_index", None)
    kept = list(history)[: original_count if turn_start is None else turn_start]
    deps.last_messages = kept
    deps.heartbeat_rolled_back = True
    if chat_id := getattr(deps, "chat_id", None):
        from suzent.memory.core_memory_pin import rewind_pins_after_rollback

        rewind_pins_after_rollback(chat_id)
    return kept


async def stream_agent_responses(
    agent: Agent,
    message: str | list | None,
    deps: AgentDeps,
    message_history: list | None = None,
    chat_id: Optional[str] = None,
    deferred_tool_results: Optional[DeferredToolResults] = None,
    permission_resolutions: Optional[list[dict[str, Any]]] = None,
    is_heartbeat: bool = False,
    run_id: Optional[str] = None,
    presaved_triggers: Sequence[str] = (),
) -> AsyncGenerator[str, None]:
    """
    Runs the pydantic-ai agent with streaming and yields AG-UI formatted events.

    Uses a queue-based architecture: the agent runs in a background task so
    the generator can yield both regular events and HITL approval requests.
    HITL is handled seamlessly via deferred tools – if approvals are needed,
    the generator gracefully ends the stream, saving the agent state.
    """
    control = StreamControl()
    # Callers may supply this so they can recognise the draft row this run
    # wrote; see the trigger-row placement in chat_processor.
    run_id = run_id or str(uuid.uuid4())
    from suzent.core.run_clock import RunClock

    deps.run_clock = RunClock()
    if chat_id:
        claim_stream_control(chat_id, control)
    # Indicates whether the stream paused waiting for user approvals.
    # When True, keep cached auto-approvals for the next resume request.
    deps.is_suspended = False

    sse_queue: asyncio.Queue = asyncio.Queue()
    deps.cancel_event = control.cancel_event
    shell_output_loop = asyncio.get_running_loop()

    def publish_shell_output(tool_call_id: str, stream: str, chunk: str) -> None:
        shell_output_loop.call_soon_threadsafe(
            sse_queue.put_nowait,
            (
                "shell_output_delta",
                {"toolCallId": tool_call_id, "stream": stream, "delta": chunk},
            ),
        )

    deps.shell_output_callback = publish_shell_output

    # --- Inline citations ---
    # One manager per run. Tools register citable sources on the manager via
    # deps and embed [[cite:t{turn}_src_n]] markers in their output; the model
    # echoes those markers in its answer. The markers are emitted to the client
    # as-is (the frontend renders them as badges). We re-emit citation_sources
    # whenever new sources are registered so the frontend can resolve every cited
    # id — tracked by the count last sent.
    #
    # The turn index makes ids globally unique across the conversation, so a
    # citation that references an earlier turn's source resolves correctly. It is
    # the count of prior model responses in the history.
    _turn_index = sum(
        1
        for _m in (message_history or [])
        if getattr(_m, "kind", None) == "response"
        or (isinstance(_m, dict) and _m.get("role") == "assistant")
    )
    citation_mgr = CitationManager(turn=_turn_index)
    citation_mgr.import_sources(deps.incoming_citation_sources)
    deps.citation_manager = citation_mgr
    # A message injected mid-run brings its own sources; without this they would
    # never reach this run's manager and its markers would resolve to nothing.
    control.import_citations = citation_mgr.import_sources
    citation_sources_last_sent = 0

    # Auto-title: kick off in parallel for the first turn using only the user message
    # Extract text content for title generation
    _title_text: str | None = None
    if message and isinstance(message, str):
        _title_text = message.strip() or None
    elif message and isinstance(message, list):
        for _part in message:
            if isinstance(_part, dict) and _part.get("type") == "text":
                _title_text = (_part.get("text") or "").strip() or None
                break
            elif isinstance(_part, str):
                _title_text = _part.strip() or None
                break
    elif not _title_text and message_history:
        # message=None means the user text is already in message_history
        try:
            from pydantic_ai.messages import ModelRequest, UserPromptPart

            for _msg in reversed(message_history):
                if isinstance(_msg, ModelRequest):
                    for _part in _msg.parts:
                        if isinstance(_part, UserPromptPart) and isinstance(
                            _part.content, str
                        ):
                            _title_text = _part.content.strip() or None
                            break
                    if _title_text:
                        break
        except Exception:
            pass

    title_task = None
    if chat_id and not is_heartbeat and _title_text:
        try:
            from suzent.database import get_database as _get_db

            # Row metadata only: this runs on the event loop at the start of
            # every turn, and the title check needs no messages or state.
            _chat = _get_db().get_chat_row_metadata(chat_id)
            _turn_count = getattr(_chat, "turn_count", 0) or 0
            logger.info(f"[AutoTitle] chat={chat_id} turn_count={_turn_count}")
            from suzent.core.auto_title import (
                generate_auto_title,
                should_generate_auto_title,
            )

            if should_generate_auto_title(_chat):
                _agent_model = getattr(agent, "_model_id", None) or getattr(
                    agent, "model", None
                )
                logger.info(f"[AutoTitle] creating task, model={_agent_model}")
                from suzent.core.task_registry import register_background_task

                title_coro = generate_auto_title(
                    chat_id, _title_text, fallback_model=_agent_model
                )
                try:
                    title_task = await register_background_task(
                        title_coro, description=f"Auto-title for chat {chat_id}"
                    )
                except Exception:
                    title_coro.close()
                    raise
        except Exception as e:
            logger.warning(f"[AutoTitle] setup failed: {e}")

    # History tracker for cancellation recovery
    partial_history = list(message_history) if message_history else []
    deps.model_request_history = None
    last_request_history: Optional[list] = None

    def capture_request_history() -> bool:
        nonlocal partial_history, last_request_history
        request_history = getattr(deps, "model_request_history", None)
        if request_history is None or request_history is last_request_history:
            return False
        last_request_history = request_history
        partial_history = list(request_history)
        return True

    out_queue: asyncio.Queue = asyncio.Queue()
    if chat_id:
        register_active_stream(chat_id, out_queue)

    # --- Mid-run checkpoint helper ---
    checkpoint_tasks: set[asyncio.Task[None]] = set()
    checkpoint_lock = asyncio.Lock()

    def schedule_checkpoint(messages: list) -> None:
        task = asyncio.create_task(_save_mid_run_checkpoint(messages))
        checkpoint_tasks.add(task)
        task.add_done_callback(checkpoint_tasks.discard)

    # A finished tool batch is not saved from the stream's reconstruction at
    # once: its response and tool-result messages are stand-ins that differ
    # from pydantic-ai's own (usage, model, timestamps, run ids), so the next
    # save rewrote both, tool output included. The next model request starts
    # within moments with the real ones in history, and is saved instead.
    pending_batch: Optional[list] = None
    pending_batch_timer: Optional[asyncio.TimerHandle] = None
    latest_request_history: Optional[list] = None

    def defer_batch_checkpoint(messages: list) -> None:
        nonlocal pending_batch, pending_batch_timer
        if pending_batch_timer is not None:
            pending_batch_timer.cancel()
            pending_batch_timer = None
        # The run may already have started the next request before this
        # consumer saw the batch's last result: its history then holds the
        # very tool-result parts, and is the one to save.
        returned = list(getattr(messages[-1], "parts", ()))
        if latest_request_history is not None and returned:
            seen = {
                id(part)
                for message in latest_request_history[-2:]
                for part in getattr(message, "parts", ())
            }
            if all(id(part) in seen for part in returned):
                pending_batch = None
                schedule_checkpoint(list(latest_request_history))
                return
        pending_batch = messages
        pending_batch_timer = asyncio.get_running_loop().call_later(
            _BATCH_CHECKPOINT_GRACE_SECONDS, flush_batch_checkpoint
        )

    def on_request_history(messages: list) -> None:
        nonlocal latest_request_history
        latest_request_history = messages
        flush_batch_checkpoint(messages)

    def flush_batch_checkpoint(messages: Optional[list] = None) -> None:
        """Save the pending batch, from *messages* when the real ones arrived."""
        nonlocal pending_batch, pending_batch_timer
        if pending_batch_timer is not None:
            pending_batch_timer.cancel()
            pending_batch_timer = None
        if pending_batch is None:
            return
        fallback, pending_batch = pending_batch, None
        schedule_checkpoint(list(messages) if messages is not None else fallback)

    deps.on_request_history = on_request_history

    async def _save_mid_run_checkpoint(messages: list) -> None:
        """Persist a partial agent state snapshot after each completed tool batch.

        Called as a fire-and-forget task so it never blocks the stream. On
        disconnect the DB will have the last completed tool batch saved, letting
        the next turn resume from there instead of from the start of the run.
        """
        if not chat_id or not messages:
            return
        # Stateless chats (dream, sub-agents) reset before each run; persisting a
        # mid-run snapshot would let this run's history survive into the next.
        if getattr(deps, "stateless", False):
            return
        try:
            _model_id = getattr(agent, "_model_id", None)
            _tool_names = getattr(agent, "_tool_names", [])

            def _sync_save() -> None:
                # Only messages not saved before are converted; the rest
                # reuse their earlier dump and compare by identity.
                _st = dump_state(
                    messages,
                    model_id=_model_id,
                    tool_names=_tool_names,
                    chat_id=chat_id,
                )
                get_database().update_chat(chat_id, agent_state=_st)

            async with checkpoint_lock:
                await asyncio.to_thread(_sync_save)
            # Anything already delivered into this history is now on disk, so a
            # sender waiting to ack its inbox row can safely stop waiting.
            control.mark_history_persisted()
            logger.debug(
                f"[Streaming] Mid-run checkpoint saved ({len(messages)} messages)"
            )
        except Exception as _ckpt_err:
            logger.debug(f"[Streaming] Mid-run checkpoint failed: {_ckpt_err}")

    # Save the turn's prompt before any work: a backend killed before the first
    # tool batch finished would otherwise leave nothing to continue from.
    if (
        not is_heartbeat
        and message is None
        and message_history
        and getattr(message_history[-1], "kind", None) == "request"
    ):
        schedule_checkpoint(list(message_history))

    # --- Background agent runner (stateless resume) ---
    async def _agent_runner() -> None:
        """Run the agent in a background task.

        Loops automatically when all pending tool approvals are satisfied by the
        session-level ``tool_approval_policy`` (always_allow / always_deny), so
        the user is never prompted for a tool they already approved this session.
        Terminates gracefully when human input is genuinely required or the agent
        finishes normally.
        """
        nonlocal partial_history
        final_response_text = ""
        original_count = len(message_history) if message_history else 0
        prompt = message
        history = without_workspace_refs(message_history) if message_history else None
        current_deferred = deferred_tool_results
        # tool_call_ids whose recovery we already emitted immediately at
        # function_tool_result time, so the AgentRunResultEvent fallback path
        # doesn't emit a second (duplicate) recovery for the same tool.
        _emitted_recovery_ids: set[str] = set()
        _history_repair_retries = 0
        _first_event_retries = 0
        # Failed model requests retried since the run last made progress.
        _model_retries = 0
        # The latest finished tool batch, for agents whose history processors
        # do not record the request they sent.
        _last_tool_checkpoint: Optional[list] = None
        _retry_usage: Optional[RunUsage] = None
        from pydantic_ai.messages import (
            ToolReturnPart as _TRP,
            ModelResponse as _MResp,
            ModelRequest as _MReq,
        )

        try:
            for trigger in presaved_triggers:
                # Already a row of its own in the display log, so the draft
                # must not copy it into the reply as well.
                await sse_queue.put(
                    ("incoming_message", {"content": trigger, "persisted": True})
                )
            for resolution in permission_resolutions or []:
                await sse_queue.put(("permission_resolution", resolution))

            logger.debug("[Streaming] Entering agent context (MCP init)...")
            async with agent:  # MCP server context management
                logger.debug("[Streaming] Agent context ready. Starting run loop.")
                while not control.cancel_event.is_set():
                    # pydantic-ai caps a run at 50 model requests by default,
                    # which ends long tasks partway; the time budget and Stop
                    # bound a turn instead.
                    run_kwargs: Dict[str, Any] = {
                        "deps": deps,
                        "usage_limits": UsageLimits(request_limit=None),
                    }
                    # A retried run carries on the failed run's usage, so the
                    # requests that finished before the failure are still
                    # counted in the turn's usage and cost.
                    if _retry_usage is None:
                        _retry_usage = RunUsage()
                    run_kwargs["usage"] = _retry_usage
                    if history:
                        run_kwargs["message_history"] = history
                    if current_deferred:
                        run_kwargs["deferred_tool_results"] = current_deferred

                    # Per-run accumulators for mid-run checkpointing.
                    # _chk_resp_parts: index → complete ModelResponsePart (from PartEndEvent)
                    # _chk_tool_returns: ToolReturnParts collected this batch
                    # _chk_in_flight: tool calls awaiting their result event
                    # _chk_inflight_calls: tool_call_id → ToolCallPart still running,
                    #     used to synthesize failed results on a tool-result timeout
                    # _chk_base: the message history baseline for this run iteration
                    _chk_resp_parts: Dict[int, Any] = {}
                    _chk_tool_returns: list = []
                    _chk_in_flight: int = 0
                    _chk_inflight_calls: Dict[str, Any] = {}
                    _chk_base: list = list(history or [])
                    _activated_tool_names: set[str] = set()

                    last_run_result = None
                    _tool_timeout: Optional[_ToolResultTimeout] = None
                    _retry_repaired_history = False
                    _model_recovery: Optional[tuple[Any, float]] = None
                    logger.debug("[Streaming] Calling agent.run_stream_events()...")
                    _events = _iter_stream_events_with_timeout(
                        agent, prompt, run_kwargs, control, chat_id
                    )
                    while True:
                        try:
                            event = await anext(_events)
                        except StopAsyncIteration:
                            break
                        except _ToolResultTimeout as exc:
                            _tool_timeout = exc
                            break
                        except Exception as exc:
                            if (
                                _history_repair_retries < 1
                                and is_tool_history_protocol_error(exc)
                            ):
                                (
                                    retry_history,
                                    retry_deferred,
                                    removed_for_compatibility,
                                ) = _strip_incompatible_tool_state(
                                    history or [],
                                    current_deferred,
                                )
                                if removed_for_compatibility:
                                    _history_repair_retries += 1
                                    history = retry_history
                                    current_deferred = retry_deferred
                                    partial_history = retry_history
                                    deps.last_messages = retry_history
                                    _retry_repaired_history = True
                                    await _save_mid_run_checkpoint(retry_history)
                                    logger.warning(
                                        "[Streaming] Provider rejected tool history; "
                                        "retrying once without tool protocol parts: "
                                        "compatibility_stripped={}",
                                        removed_for_compatibility,
                                    )
                                    break
                            _failure = classify_model_failure(exc)
                            # A prefill that overran its budget, a queued request,
                            # or a genuinely dead connection -- indistinguishable
                            # from here, and each wait already took minutes, so
                            # a first-event timeout gets one retry, not three.
                            _slow_first_event = isinstance(exc, _FirstEventTimeout)
                            _delay = (
                                retry_delay(_failure, _model_retries + 1)
                                if _failure is not None
                                and not control.cancel_event.is_set()
                                and not (_slow_first_event and _first_event_retries)
                                else None
                            )
                            if _delay is not None:
                                if _slow_first_event:
                                    _first_event_retries += 1
                                _model_recovery = (_failure, _delay)
                                break
                            raise
                        if control.cancel_event.is_set():
                            break
                        try:
                            logger.debug(
                                f"[Streaming] Received event from agent: {type(event).__name__}"
                            )

                            # ── Mid-run checkpoint tracking ──────────────────
                            if capture_request_history():
                                _chk_base = list(partial_history)
                                _chk_resp_parts = {}
                                _chk_tool_returns = []
                            _event_kind = getattr(event, "event_kind", "")
                            if _event_kind == "enqueued_messages":
                                for _incoming in _incoming_message_texts(event):
                                    await sse_queue.put(
                                        ("incoming_message", {"content": _incoming})
                                    )
                            _new_tool_names = [
                                name
                                for name in _tool_search_class_names(event)
                                if name not in _activated_tool_names
                            ]
                            if _new_tool_names:
                                _activated_tool_names.update(_new_tool_names)
                                await sse_queue.put(
                                    (
                                        "tool_activated",
                                        {
                                            "toolNames": _new_tool_names,
                                            "chatId": chat_id,
                                        },
                                    )
                                )
                            if _event_kind == "part_end":
                                # Collect the complete part (not a delta) so we
                                # can reconstruct a valid ModelResponse later.
                                _chk_resp_parts[event.index] = event.part
                            elif _event_kind == "function_tool_call":
                                _chk_in_flight += 1
                                _call_part = getattr(event, "part", None)
                                _call_id = getattr(_call_part, "tool_call_id", None)
                                if _call_id:
                                    _chk_inflight_calls[_call_id] = _call_part
                            elif _event_kind == "function_tool_result":
                                _result_part = _function_tool_result_part(event)
                                _res_id = getattr(
                                    _result_part,
                                    "tool_call_id",
                                    None,
                                )
                                if _res_id:
                                    _chk_inflight_calls.pop(_res_id, None)
                                if isinstance(_result_part, _TRP):
                                    _chk_tool_returns.append(_result_part)
                                    # For deferred (auto-approved) tools, the result
                                    # only otherwise reaches the frontend at
                                    # AgentRunResultEvent — too late, leaving the tool
                                    # stuck in "running" while the run continues. Emit
                                    # the recovery immediately so it shows completed.
                                    if current_deferred:
                                        _trp = _result_part
                                        _tcid = getattr(_trp, "tool_call_id", None)
                                        if (
                                            _tcid
                                            and _tcid in current_deferred.approvals
                                        ):
                                            _emitted_recovery_ids.add(_tcid)
                                            await sse_queue.put(
                                                (
                                                    "tool_recovery",
                                                    {
                                                        "tool_call_id": _tcid,
                                                        "tool_name": getattr(
                                                            _trp, "tool_name", ""
                                                        ),
                                                        "status": _deferred_approval_status(
                                                            current_deferred.approvals[
                                                                _tcid
                                                            ]
                                                        ),
                                                        "output": _serialize_tool_output(
                                                            getattr(
                                                                _trp, "output", None
                                                            )
                                                            or getattr(
                                                                _trp, "content", None
                                                            )
                                                            or ""
                                                        ),
                                                    },
                                                )
                                            )
                                _chk_in_flight = max(0, _chk_in_flight - 1)
                                if _chk_in_flight == 0 and _chk_tool_returns:
                                    # The run moved on, so a later failure
                                    # gets a full set of retries again.
                                    _model_retries = 0
                                    # All tools in this batch have completed.
                                    # Build a proper checkpoint from accumulated parts.
                                    _resp_parts = [
                                        _chk_resp_parts[i]
                                        for i in sorted(_chk_resp_parts)
                                    ]
                                    _checkpoint = _chk_base + [
                                        _MResp(parts=_resp_parts),
                                        _MReq(parts=list(_chk_tool_returns)),
                                    ]
                                    defer_batch_checkpoint(_checkpoint)
                                    _last_tool_checkpoint = _checkpoint
                                    # Also update partial_history so the finally
                                    # block has the latest state on crash/cancel.
                                    partial_history = _checkpoint
                                    # Advance base and reset per-batch state
                                    # so the next tool batch starts clean.
                                    _chk_base = list(_checkpoint)
                                    _chk_resp_parts = {}
                                    _chk_tool_returns = []
                            # ────────────────────────────────────────────────

                            if isinstance(event, AgentRunResultEvent):
                                last_run_result = event.result
                                # The AG-UI consumer may finish before consuming
                                # this event. Capture history at its source.
                                partial_history = event.result.all_messages()
                                deps.last_messages = partial_history
                                agent._last_messages = partial_history
                                final_response_text = str(event.result.output)

                                # HITL BUG FIX: Emit deferred tool recovery events with output.
                                # Seed the dedup set with ids we already emitted
                                # immediately at function_tool_result time so each
                                # deferred tool's recovery is sent exactly once.
                                if current_deferred:
                                    seen_recovery_ids: set[str] = set(
                                        _emitted_recovery_ids
                                    )
                                    for msg in event.result.all_messages():
                                        for (
                                            tool_call_id,
                                            tool_name,
                                            status,
                                            output,
                                        ) in _find_tool_return_parts(
                                            msg,
                                            current_deferred,
                                            seen_tool_call_ids=seen_recovery_ids,
                                        ):
                                            logger.debug(
                                                f"[Streaming] Emitting recovered tool event for {tool_call_id}"
                                            )
                                            await sse_queue.put(
                                                (
                                                    "tool_recovery",
                                                    {
                                                        "tool_call_id": tool_call_id,
                                                        "tool_name": tool_name,
                                                        "status": status,
                                                        "output": output,
                                                    },
                                                )
                                            )

                            await sse_queue.put(("event", event))
                        except Exception as e:
                            logger.error(
                                f"[Streaming] Error processing event {type(event).__name__}: {e}\n"
                                f"{traceback.format_exc()}"
                            )
                            # Emit error event to client instead of crashing stream
                            await sse_queue.put(
                                (
                                    "error",
                                    f"Error processing {type(event).__name__}: {str(e)}",
                                )
                            )
                            # Continue processing other events
                            continue

                    if _retry_repaired_history:
                        continue

                    if _model_recovery is None:
                        _retry_usage = None
                    else:
                        _failure, _delay = _model_recovery
                        _model_retries += 1
                        logger.warning(
                            "[Streaming] Model request failed ({}): {}; retry {}/{} in {:.0f}s",
                            _failure.kind.value,
                            _failure.detail,
                            _model_retries,
                            len(RETRY_DELAYS_SECONDS),
                            _delay,
                        )
                        # Resume from the request that failed: it already holds
                        # every finished tool result, so nothing reruns and only
                        # the broken reply is asked for again.
                        capture_request_history()
                        _resume_from = (
                            getattr(deps, "model_request_history", None)
                            or _last_tool_checkpoint
                        )
                        if _resume_from:
                            history = list(_resume_from)
                            partial_history = history
                            deps.last_messages = history
                            prompt = None
                            current_deferred = None
                        await sse_queue.put(
                            (
                                "model_recovery",
                                {
                                    "attempt": _model_retries,
                                    "maxAttempts": len(RETRY_DELAYS_SECONDS),
                                    "reason": _failure.kind.value,
                                    "detail": _failure.detail[:300],
                                    "delaySeconds": _delay,
                                },
                            )
                        )
                        await _wait_unless_cancelled(control, _delay)
                        continue

                    # A tool ran long enough that its result never arrived on the
                    # stream. Rather than aborting the turn, synthesize a failed
                    # tool result for each in-flight call and resume the agent so
                    # it can react to the failure and keep working.
                    if _tool_timeout is not None and _chk_inflight_calls:
                        timed_out_msg = (
                            f"Tool execution timed out after "
                            f"{_tool_timeout.timeout:.0f}s and was cancelled. "
                            "The result is unavailable; treat this tool call as "
                            "failed and decide how to proceed."
                        )
                        _resp_parts = [
                            _chk_resp_parts[i] for i in sorted(_chk_resp_parts)
                        ]
                        _resp_call_ids = {
                            getattr(p, "tool_call_id", None) for p in _resp_parts
                        }
                        from suzent.core.subagent_runner import (
                            task_id_for_tool_call as _task_id_for_tool_call,
                        )

                        _failed_returns: list = []
                        for _tcid, _call_part in _chk_inflight_calls.items():
                            _tname = getattr(_call_part, "tool_name", "") or ""
                            # Cancelling the call does not stop what it started:
                            # a sub-agent spawned by this call is still running,
                            # and this synthesized result is the only record the
                            # transcript will keep. Name the task so the block
                            # can still be opened in the sidebar.
                            _msg = timed_out_msg
                            if _tname == "agent":
                                _sub_task_id = _task_id_for_tool_call(_tcid)
                                if _sub_task_id:
                                    _msg = _timed_out_agent_payload(
                                        _sub_task_id, timed_out_msg
                                    )
                            # The model response must contain the ToolCallPart that
                            # each failed result answers, or the continuation is
                            # invalid. Add it if the part_end never arrived.
                            if _tcid not in _resp_call_ids and _call_part is not None:
                                _resp_parts.append(_call_part)
                                _resp_call_ids.add(_tcid)
                            _failed_returns.append(
                                _TRP(
                                    tool_name=_tname,
                                    content=_msg,
                                    tool_call_id=_tcid,
                                    outcome="failed",
                                )
                            )
                            # Surface the failure on the frontend so the tool
                            # stops showing as "running".
                            await sse_queue.put(
                                (
                                    "tool_recovery",
                                    {
                                        "tool_call_id": _tcid,
                                        "tool_name": _tname,
                                        "status": "error",
                                        "output": _msg,
                                    },
                                )
                            )
                        # Reconstruct a valid run state: the model's (partial)
                        # response plus a request answering *every* call it made.
                        # A batch can be part done and part hung -- carrying only
                        # the synthesized failures would both throw away tool work
                        # that actually completed and leave the calls in
                        # `_resp_parts` without a matching result, which providers
                        # reject as malformed history.
                        continuation = _chk_base + [
                            _MResp(parts=_resp_parts),
                            _MReq(parts=[*_chk_tool_returns, *_failed_returns]),
                        ]
                        partial_history = continuation
                        deps.last_messages = continuation
                        schedule_checkpoint(continuation)
                        logger.warning(
                            "[Streaming] {} in-flight tool call(s) timed out; "
                            "resuming agent with failed tool result(s).",
                            len(_failed_returns),
                        )
                        history = continuation
                        # None, not "": pydantic-ai sends any non-None prompt,
                        # so "" added an empty user message to every resume.
                        prompt = None
                        current_deferred = None
                        continue  # restart loop so the agent reacts

                    # Check if deferred tools need approval before terminating
                    if last_run_result and isinstance(
                        last_run_result.output, DeferredToolRequests
                    ):
                        current_history = last_run_result.all_messages()
                        partial_history = current_history
                        deps.last_messages = current_history

                        deferred = last_run_result.output
                        if deferred.approvals:
                            # Evaluate all deferred calls concurrently through
                            # the centralized permission engine. Calls that
                            # resolve to allow/deny can resume immediately;
                            # only ASK decisions suspend.
                            auto_approvals: Dict[str, bool | ToolDenied] = {}
                            pending_approvals: list[
                                tuple[Any, dict[str, Any], PermissionDecision]
                            ] = []
                            permission_engine = PermissionEngine()
                            permission_context = PermissionContext.from_deps(deps)
                            evaluated = await _evaluate_deferred_approvals(
                                deferred.approvals,
                                permission_engine,
                                permission_context,
                            )
                            for tc, args_dict, decision in evaluated:
                                await record_permission_audit(
                                    chat_id=chat_id or "",
                                    tool_call_id=tc.tool_call_id,
                                    tool_name=tc.tool_name,
                                    args=args_dict,
                                    decision=decision.behavior.value,
                                    reason=decision.reason,
                                    reason_code=decision.reason_code,
                                    mode=permission_context.mode.value,
                                    run_id=run_id,
                                    metadata={
                                        **decision.metadata,
                                        "source": decision.source.value,
                                    },
                                )
                                await sse_queue.put(
                                    (
                                        "permission_decision",
                                        _permission_decision_payload(
                                            tool_call_id=tc.tool_call_id,
                                            tool_name=tc.tool_name,
                                            decision=decision,
                                        ),
                                    )
                                )
                                if decision.behavior == CommandDecision.ALLOW:
                                    auto_approvals[tc.tool_call_id] = True
                                    logger.debug(
                                        "[Streaming] Permission engine allowed '{}': {}",
                                        tc.tool_name,
                                        decision.reason,
                                    )
                                elif decision.behavior == CommandDecision.DENY:
                                    auto_approvals[tc.tool_call_id] = ToolDenied(
                                        message=(
                                            "The tool call was denied: "
                                            f"{decision.reason}"
                                        )
                                    )
                                    logger.debug(
                                        "[Streaming] Permission engine denied '{}': {}",
                                        tc.tool_name,
                                        decision.reason,
                                    )
                                else:
                                    pending_approvals.append((tc, args_dict, decision))

                            if not pending_approvals:
                                # All tool approvals decided by policy — loop back
                                # immediately without pausing for user input.
                                current_deferred = DeferredToolResults(
                                    approvals=auto_approvals
                                )
                                history = current_history
                                prompt = None  # no new user message on resume
                                continue  # restart loop

                            # Some tools still need the user's decision.
                            # Persist policy-decided approvals so resume can merge
                            # explicit user choices with these auto decisions.
                            if chat_id and auto_approvals:
                                merge_pending_auto_approvals(chat_id, auto_approvals)
                            deps.is_suspended = True  # Signal stream is pausing
                            for tc, args_dict, decision in pending_approvals:
                                await sse_queue.put(
                                    (
                                        "approval",
                                        {
                                            "request_id": tc.tool_call_id,
                                            "tool_name": tc.tool_name,
                                            "tool_call_id": tc.tool_call_id,
                                            "args": _safe_args_preview(args_dict),
                                            "permission_decision": decision.model_dump(
                                                mode="json",
                                                by_alias=True,
                                            ),
                                            "explanation": decision.explanation,
                                        },
                                    )
                                )

                    # Agent finished (or was cancelled) — exit loop
                    break

            # A heartbeat that reported nothing is rolled back, unless it acted:
            # dropping that turn would make the agent forget what it did.
            if not control.cancel_event.is_set() and is_heartbeat and chat_id:
                from suzent.core.focal_agent import record_focal_heartbeat_done

                record_focal_heartbeat_done(chat_id)
                from suzent.core.heartbeat import (
                    get_active_heartbeat,
                    is_quiet_reply,
                    turn_acted,
                )

                turn_start = getattr(deps, "turn_start_index", None)
                this_turn = list(partial_history)[
                    original_count if turn_start is None else turn_start :
                ]
                if (
                    get_active_heartbeat()
                    and (not final_response_text or is_quiet_reply(final_response_text))
                    and not turn_acted(this_turn)
                ):
                    logger.info(f"Heartbeat HEARTBEAT_OK for {chat_id}, rolling back.")
                    partial_history = roll_back_heartbeat(
                        partial_history, original_count, deps
                    )
                    # Signal the frontend to discard the streamed heartbeat content.
                    await sse_queue.put(("heartbeat_ok", None))

        except Exception as e:
            capture_request_history()
            logger.error(f"[Streaming] LLM call failed: {type(e).__name__}: {e}")
            # A check-in that failed reported nothing either. Without this its
            # internal prompt stayed in the saved history and later showed up
            # in the transcript as if the user had typed it.
            if is_heartbeat and chat_id:
                partial_history = roll_back_heartbeat(
                    partial_history, original_count, deps
                )
            await sse_queue.put(("error", e))
        finally:
            if not getattr(deps, "heartbeat_rolled_back", False):
                capture_request_history()
            await sse_queue.put(("done", None))

    agent_task = asyncio.create_task(_agent_runner())
    draft_accumulator: Optional[_DraftDisplayAccumulator] = None

    async def _emit_tool_media(tool_call_id: str) -> None:
        if draft_accumulator is None or not tool_call_id:
            return
        media_payload = draft_accumulator.tool_media_payload(tool_call_id)
        if media_payload is None:
            return
        draft_accumulator.publish_overlay()
        await _queue_custom_event(out_queue, "tool_media", media_payload)

    # --- Native stream generator that feeds AGUIEventStream ---
    async def native_stream_generator() -> AsyncGenerator[Any, None]:
        nonlocal citation_sources_last_sent

        async def _drain_a2ui_events() -> None:
            a2ui_queue = getattr(deps, "a2ui_queue", None)
            while a2ui_queue and not a2ui_queue.empty():
                try:
                    ev = a2ui_queue.get_nowait()
                    if (
                        ev.get("event") == "a2ui.render"
                        # Canvas surfaces are cached too: the chat keeps a
                        # pointer to each one it can reopen it from.
                        and ev.get("target") in ("inline", "canvas")
                        and ev.get("id")
                        # Deferred (ask_question) surfaces must not be cached:
                        # the cache is replayed into the persisted display log,
                        # which would re-render the already-answered question.
                        and not ev.get("deferred")
                    ):
                        try:
                            deps.inline_a2ui_surfaces[ev["id"]] = dict(ev)
                        except Exception:
                            logger.debug(
                                "[Streaming] Failed to cache inline A2UI surface"
                            )
                    value = {
                        "id": ev["id"],
                        "title": ev.get("title", ""),
                        "component": ev["component"],
                        "target": ev.get("target", "inline"),
                        "deferred": ev.get("deferred", False),
                        "chatId": chat_id,
                        **({"rev": ev["rev"]} if "rev" in ev else {}),
                    }
                    event = CustomEvent(name=ev["event"], value=value)
                    if draft_accumulator is not None:
                        draft_accumulator.apply(event)
                        await draft_accumulator.maybe_persist()
                    await out_queue.put(("chunk", _encoder.encode(event)))
                except asyncio.QueueEmpty:
                    break

        async def _drain_ui_events() -> None:
            ui_event_queue = getattr(deps, "ui_event_queue", None)
            while ui_event_queue and not ui_event_queue.empty():
                event = ui_event_queue.get_nowait()
                if draft_accumulator is not None:
                    draft_accumulator.apply(event)
                    await draft_accumulator.maybe_persist()
                await out_queue.put(("chunk", _encoder.encode(event)))

        async def _emit_display_custom(name: str, value: dict[str, Any]) -> None:
            # Approval events change a tool part's state, so the saved reply has
            # to see them too: a turn that paused on an approval was otherwise
            # saved with the call still "running" and no sign it was waiting.
            event = CustomEvent(name=name, value=value)
            if draft_accumulator is not None:
                draft_accumulator.apply(event)
                await draft_accumulator.maybe_persist()
            await out_queue.put(("chunk", _encoder.encode(event)))
            if name == "tool_approval_result":
                await _emit_tool_media(str(value.get("toolCallId") or ""))

        async def _flush_citation_sources() -> None:
            nonlocal citation_sources_last_sent
            _all_sources = citation_mgr.get_all()
            if len(_all_sources) > citation_sources_last_sent:
                logger.debug(
                    f"[citation] emitting citation_sources event with "
                    f"{len(_all_sources)} sources"
                )
                await out_queue.put(
                    (
                        "chunk",
                        _encode_custom(
                            "citation_sources",
                            {"sources": citation_mgr.to_event_payload()},
                        ),
                    )
                )
                citation_sources_last_sent = len(_all_sources)

        while True:
            # Drain canvas/a2ui updates before waiting for stream events.
            await _drain_a2ui_events()
            await _drain_ui_events()

            try:
                msg = await asyncio.wait_for(sse_queue.get(), timeout=0.1)
                # Anything queued before this message was produced goes first:
                # a code mode snippet's calls come before its run_code result.
                await _drain_ui_events()
                msg_type, payload = msg

                if msg_type == "event":
                    if isinstance(payload, AgentRunResultEvent):
                        # Save message history — must not be gated on usage extraction
                        result_messages = None
                        try:
                            result_messages = payload.result.all_messages()
                            agent._last_messages = result_messages  # type: ignore[attr-defined]
                            deps.last_messages = result_messages
                        except Exception as e:
                            logger.warning(
                                f"[Streaming] Failed to extract message history: {e}"
                            )

                        # Extract usage data (independent — failure doesn't affect history)
                        try:
                            usage = _run_result_usage(payload.result)
                            context_tokens = None
                            context_limit = None
                            if result_messages is not None:
                                try:
                                    from suzent.core.context_compressor import (
                                        estimate_tokens,
                                        resolve_context_limit,
                                    )

                                    context_limit = resolve_context_limit(
                                        getattr(agent, "_model_id", None)
                                    )
                                    context_tokens = estimate_tokens(
                                        result_messages,
                                        context_limit,
                                    ).estimated_tokens
                                except Exception as e:
                                    logger.debug(
                                        f"[Streaming] Failed to estimate context usage: {e}"
                                    )

                            usage_data = {
                                "input_tokens": usage.input_tokens,
                                "output_tokens": usage.output_tokens,
                                "total_tokens": usage.total_tokens,
                                "context_tokens": context_tokens,
                                # Model-resolved, so the panel keeps drawing the
                                # right percentage when a chat changes model.
                                "context_limit": context_limit,
                                "cache_write_tokens": usage.cache_write_tokens,
                                "cache_read_tokens": usage.cache_read_tokens,
                                "requests": usage.requests,
                                "details": usage.details,
                            }
                            if deps.context_breakdown is not None:
                                usage_data["context_breakdown"] = deps.context_breakdown
                                usage_data["context_tokens"] = deps.context_breakdown[
                                    "estimated_tokens"
                                ]
                            await out_queue.put(
                                ("chunk", _encode_custom("usage_update", usage_data))
                            )
                            if chat_id:
                                try:
                                    from suzent.database import get_database

                                    await asyncio.to_thread(
                                        get_database().update_chat,
                                        chat_id,
                                        context_usage=usage_data,
                                    )
                                except Exception as e:
                                    logger.debug(
                                        f"[Streaming] Failed to persist context usage: {e}"
                                    )
                            # Persist usage to the cost ledger
                            if usage.input_tokens or usage.output_tokens:
                                from suzent.core.cost_tracker import get_cost_tracker

                                _model_id = getattr(
                                    agent, "_model_id", None
                                ) or getattr(agent, "model", None)
                                _cost_role = "heartbeat" if is_heartbeat else "primary"
                                if _cost_role == "primary" and chat_id:
                                    if chat_id == "system-dream-lint":
                                        _cost_role = "dream"
                                    else:
                                        try:
                                            from suzent.database import get_database

                                            _chat_cfg = await asyncio.to_thread(
                                                get_database().get_chat_config, chat_id
                                            )
                                            _plat = (
                                                _chat_cfg.get("platform")
                                                if isinstance(_chat_cfg, dict)
                                                else None
                                            )
                                            if _plat in ("subagent", "dream", "cron"):
                                                _cost_role = _plat
                                        except Exception:
                                            pass
                                await get_cost_tracker().log_cost(
                                    chat_id=chat_id,
                                    model=str(_model_id or "unknown"),
                                    role=_cost_role,
                                    input_tokens=usage.input_tokens or 0,
                                    output_tokens=usage.output_tokens or 0,
                                    cache_write_tokens=usage.cache_write_tokens or 0,
                                    cache_read_tokens=usage.cache_read_tokens or 0,
                                )
                        except Exception as e:
                            logger.warning(
                                f"[Streaming] Failed to extract usage data: {e}"
                            )

                    # Re-emit citation sources before yielding the event so
                    # downstream streaming renderers (ACP, social channels)
                    # already know every registered or imported source before
                    # any TEXT_MESSAGE_CONTENT chunk can reference it.
                    await _flush_citation_sources()

                    try:
                        yield payload
                    except Exception as e:
                        logger.error(
                            f"[Streaming] Error yielding event: {e}\n"
                            f"{traceback.format_exc()}"
                        )
                        # Continue to next event instead of crashing

                    await _flush_citation_sources()

                elif msg_type == "approval":
                    # HITL: emit as AG-UI CustomEvent with all approval info
                    approval_info = {
                        "approvalId": payload["request_id"],
                        "toolCallId": payload.get("tool_call_id")
                        or payload["request_id"],
                        "toolName": payload.get("tool_name", ""),
                        "args": payload.get("args", {}),
                        "chatId": chat_id,
                        "decision": payload.get("permission_decision", {}),
                    }
                    # Persist pending approval to DB so the frontend can
                    # reconstruct the approval dialog after a page refresh.
                    if chat_id:
                        try:

                            def _save_pending_approval():
                                _db = get_database()
                                _chat = _db.get_chat(chat_id)
                                if _chat is not None:
                                    existing = (_chat.config or {}).get(
                                        "_pending_approvals"
                                    ) or []
                                    if isinstance(existing, list):
                                        existing = [
                                            a
                                            for a in existing
                                            if a.get("toolCallId")
                                            != approval_info["toolCallId"]
                                        ]
                                    else:
                                        existing = []
                                    existing.append(
                                        {
                                            "approvalId": approval_info["approvalId"],
                                            "toolCallId": approval_info["toolCallId"],
                                            "toolName": approval_info["toolName"],
                                            "args": approval_info["args"],
                                            "decision": approval_info["decision"],
                                            "savedAt": datetime.utcnow().isoformat(),
                                        }
                                    )
                                    # merge_chat_config so a concurrent write to a
                                    # different config key isn't clobbered.
                                    _db.merge_chat_config(
                                        chat_id, {"_pending_approvals": existing}
                                    )

                            async with _get_approval_lock(chat_id):
                                await asyncio.to_thread(_save_pending_approval)
                            from suzent.core.chat_status import (
                                notify_chat_status_changed,
                            )

                            notify_chat_status_changed(chat_id)
                            from suzent.core import phone_alerts

                            phone_alerts.alert(
                                "approval",
                                chat_id,
                                approval_info["toolCallId"],
                                phone_alerts.approval_still_pending(
                                    chat_id, approval_info["toolCallId"]
                                ),
                            )
                        except Exception as _pa_err:
                            logger.debug(
                                f"[Streaming] Failed to save pending_approval: {_pa_err}"
                            )

                    await _emit_display_custom("tool_approval_request", approval_info)
                    explanation = payload.get("explanation")
                    if chat_id and explanation is not None:
                        from suzent.permissions.auto.explanations import (
                            start_explanation,
                        )

                        start_explanation(
                            chat_id, approval_info["toolCallId"], explanation
                        )

                elif msg_type == "permission_decision":
                    yield CustomEvent(name="tool_permission_decision", value=payload)

                elif msg_type == "shell_output_delta":
                    yield CustomEvent(name="shell_output_delta", value=payload)

                elif msg_type == "permission_resolution":
                    yield CustomEvent(name="tool_permission_resolution", value=payload)

                elif msg_type == "incoming_message":
                    yield CustomEvent(name="incoming_message", value=payload)

                elif msg_type == "model_recovery":
                    yield CustomEvent(name=MODEL_RECOVERY_EVENT, value=payload)

                elif msg_type == "tool_recovery":
                    # HITL: emit recovered tool result with output
                    await _emit_display_custom(
                        "tool_approval_result",
                        {
                            "toolCallId": payload["tool_call_id"],
                            "toolName": payload.get("tool_name", ""),
                            "status": payload.get("status", "executed"),
                            "output": payload.get("output", ""),
                        },
                    )

                elif msg_type == "tool_activated":
                    await _queue_custom_event(
                        out_queue,
                        "tool_activated",
                        payload,
                    )

                elif msg_type == "heartbeat_ok":
                    # Tell the frontend to discard streamed heartbeat content.
                    await _queue_custom_event(out_queue, "heartbeat_ok", {})

                elif msg_type == "done":
                    # Final flush to avoid dropping last-moment canvas/a2ui or
                    # citation source updates.
                    await _drain_a2ui_events()
                    await _drain_ui_events()
                    await _flush_citation_sources()
                    break

                elif msg_type == "error":
                    _code = model_failure_code(payload)
                    err = RunErrorEvent(
                        message=failure_detail(payload)
                        if _code and isinstance(payload, BaseException)
                        else str(payload),
                        code=_code,
                    )
                    await out_queue.put(("chunk", _encoder.encode(err)))
                    break

            except asyncio.TimeoutError:
                if control.cancel_event.is_set():
                    break

    # --- Background worker to encode stream using AGUIEventStream ---
    async def encode_worker() -> None:
        nonlocal draft_accumulator
        try:
            if not is_heartbeat:
                draft_accumulator = _DraftDisplayAccumulator(
                    chat_id, run_id, model_id=getattr(agent, "_model_id", None)
                )
            run_input = RunAgentInput(
                thread_id=chat_id or "default",
                run_id=run_id,
                messages=[],
                state=None,
                tools=[],
                context=[],
                forwarded_props=None,
            )
            event_stream = _SuzentAGUIEventStream(run_input)
            agui_events = event_stream.transform_stream(native_stream_generator())
            async for agui_event in agui_events:
                if control.cancel_event.is_set():
                    break

                # Inline citation markers ([[cite:src_1]]) are intentionally left
                # in the assistant text: the frontend MarkdownRenderer transforms
                # them into citation badges and looks up titles via the
                # citation_sources custom event. Keeping them in the text (and
                # therefore in the persisted draft) means reloaded chats render
                # identical badges.
                if draft_accumulator is not None:
                    draft_accumulator.apply(agui_event)
                    await draft_accumulator.maybe_persist()
                encoded = event_stream.encode_event(agui_event)
                await out_queue.put(("chunk", encoded))
                if _event_type_value(agui_event) == "TOOL_CALL_RESULT":
                    await _emit_tool_media(
                        str(getattr(agui_event, "tool_call_id", "") or "")
                    )
        except Exception as e:
            err = RunErrorEvent(message=str(e))
            await out_queue.put(("chunk", _encoder.encode(err)))
        finally:
            if draft_accumulator is not None:
                finished_at = datetime.now().astimezone().isoformat()
                active_seconds = deps.run_clock.elapsed()
                try:
                    final_sources = citation_mgr.to_event_payload()
                    if final_sources:
                        draft_accumulator.apply_citation_sources(final_sources)
                    await draft_accumulator.maybe_persist(force=True)
                    await draft_accumulator.finish(finished_at)
                except Exception as exc:
                    logger.debug(f"[Streaming] Failed to persist final draft: {exc}")
                # The fast snapshot commits this even if a draft write failed.
                # Model history may have been compacted several times by now.
                deps.streamed_message = draft_accumulator.snapshot(
                    getattr(agent, "_model_id", None),
                    finished_at=finished_at,
                )
                if deps.streamed_message is not None:
                    deps.streamed_message["run_active_seconds"] = active_seconds
                if deps.streamed_message is not None and deferred_tool_results:
                    deps.streamed_message["_resumed_tool_call_ids"] = list(
                        deferred_tool_results.approvals
                    )
            await out_queue.put(("done", None))

    encode_task = asyncio.create_task(encode_worker())

    try:
        while True:
            try:
                msg = await asyncio.wait_for(out_queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                if control.cancel_event.is_set():
                    # Tagged, because a stop is not a failure: the turn drains,
                    # keeps its partial reply and persists it like any other.
                    # A client that reads this as an error tears the stream
                    # down before the confirmed STREAM_END it is waiting for.
                    err = RunErrorEvent(
                        message="Stream stopped by user", code="stream_stopped"
                    )
                    yield _encoder.encode(err)
                    break
                continue

            msg_type, payload = msg
            if msg_type == "chunk":
                yield payload
            elif msg_type == "done":
                break

        # --- After stream completes ---

        # Signal frontend to refresh goal/task sidebar.
        if not control.cancel_event.is_set() and chat_id:
            yield _encode_custom("plan_refresh", {})

        # A pending title must never hold the reply stream open.
        if (
            title_task is not None
            and title_task.done()
            and not title_task.cancelled()
            and not control.cancel_event.is_set()
        ):
            try:
                title = title_task.result()
                if title:
                    yield _encode_custom(
                        "chat_title_updated", {"chat_id": chat_id, "title": title}
                    )
            except Exception:
                pass

    except Exception as e:
        if not control.cancel_event.is_set():
            logger.error(f"Streaming error: {e}\n{traceback.format_exc()}")
            err = RunErrorEvent(message=str(e))
            yield _encoder.encode(err)

    finally:
        # Cancel background tasks
        for task in (agent_task, encode_task):
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

        # A batch the run ended on never sees another model request.
        flush_batch_checkpoint()
        deps.on_request_history = None
        # Old background checkpoints must land before the caller commits its
        # final snapshot. Otherwise an older, larger context can undo compaction.
        if checkpoint_tasks:
            await asyncio.gather(*checkpoint_tasks, return_exceptions=True)

        # The latest checkpoint/result is authoritative even when compaction
        # made it shorter than the history with which this run started.
        try:
            if (
                partial_history
                and getattr(deps, "streamed_message", None)
                and partial_history != (message_history or [])
            ):
                from dataclasses import replace

                # Forking needs an exact model-history boundary: a display row
                # can contain many model responses and tool results.
                last = partial_history[-1]
                partial_history = partial_history[:-1] + [
                    replace(
                        last,
                        metadata={
                            **(last.metadata or {}),
                            "suzent_display_run_id": run_id,
                        },
                    )
                ]
            agent._last_messages = partial_history
            deps.last_messages = partial_history
        except Exception as e:
            logger.error(f"Failed to reconstruct partial history: {e}")

        if chat_id:
            if not getattr(deps, "is_suspended", False):
                # Stream ended (not paused for approvals), drop any stale cache.
                pop_pending_auto_approvals(chat_id)

                # Clear persisted pending approvals so the frontend doesn't
                # show a stale dialog on next load.
                try:
                    await remove_pending_approvals(chat_id)
                except Exception as exc:
                    logger.debug(
                        f"[Streaming] Failed to clear pending approvals: {exc}"
                    )

            existing = stream_controls.get(chat_id)
            if existing is control:
                stream_controls.pop(chat_id, None)
            unregister_active_stream(chat_id)
            # Deliberately do NOT pop _pending_approval_locks here: an
            # overlapping stream or a permission-state writer may still hold or
            # be about to acquire this chat's lock. Popping it would let
            # _get_approval_lock mint a fresh Lock, so two writers would
            # serialise on different objects and interleave their
            # read-modify-write of _pending_approvals. The lock is a tiny,
            # bounded per-chat object, so keeping it is cheap.

        # Signal that all cleanup (including post-processing trigger) is done
        control.completed_event.set()
