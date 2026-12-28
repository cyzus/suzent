"""Record what an agent run does, as it does it, for export as a trajectory.

A chat's stored history is not a record of a run: compaction replaces earlier
exchanges with a summary, and sub-agent chats store no agent state at all. So
the exchanges are taken from the model requests and responses themselves, and
only for chats someone asked to trace (``suzent run --atif``).

Traces are kept in memory until the process ends or newer ones push them out.
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelRequestPart,
    ModelResponse,
    SystemPromptPart,
)
from pydantic_ai.models import ModelRequestContext

from suzent.core.agent_deps import AgentDeps

MAX_TRACES = 64


@dataclass
class _ChatTrace:
    parent: str | None = None
    messages: list[ModelMessage] = field(default_factory=list)
    recorded: set[tuple[Any, ...]] = field(default_factory=set)


_traces: OrderedDict[str, _ChatTrace] = OrderedDict()
_lock = threading.Lock()


def _add(chat_id: str, parent: str | None) -> None:
    _traces[chat_id] = _ChatTrace(parent=parent)
    while len(_traces) > MAX_TRACES:
        _traces.popitem(last=False)


def start(chat_id: str) -> None:
    """Record the chat's runs from now on, and those of its sub-agents."""
    with _lock:
        _add(chat_id, None)


def link_subagent(chat_id: str, parent_chat_id: str) -> None:
    """Record a new sub-agent too when the chat that started it is traced."""
    with _lock:
        if parent_chat_id in _traces and chat_id not in _traces:
            _add(chat_id, parent_chat_id)


def export(chat_id: str) -> dict[str, list[dict[str, Any]]] | None:
    """The messages of the chat and of every sub-agent under it, by chat ID."""
    with _lock:
        if chat_id not in _traces:
            return None
        family = [chat_id]
        # A sub-agent is linked after its parent, so one pass finds them all.
        family += [
            key
            for key, trace in _traces.items()
            if key != chat_id and _descends_from(trace, chat_id)
        ]
        messages = {key: list(_traces[key].messages) for key in family}
    return {
        key: ModelMessagesTypeAdapter.dump_python(value, mode="json")
        for key, value in messages.items()
    }


def _descends_from(trace: _ChatTrace, chat_id: str) -> bool:
    while trace.parent is not None:
        if trace.parent == chat_id:
            return True
        if trace.parent not in _traces:
            return False
        trace = _traces[trace.parent]
    return False


def _new_parts(trace: _ChatTrace, messages: list[ModelMessage]) -> list:
    """What this request adds: the parts after the model's last response.

    Everything before it was recorded when it happened, and may since have
    been compacted. A request sent again, for instance after a provider error,
    adds nothing.
    """
    tail: list[ModelRequestPart] = []
    for message in reversed(messages):
        if isinstance(message, ModelResponse):
            break
        tail[:0] = message.parts
    parts = []
    for part in tail:
        if isinstance(part, SystemPromptPart):
            continue
        key = (part.part_kind, getattr(part, "tool_call_id", None), part.timestamp)
        if key not in trace.recorded:
            trace.recorded.add(key)
            parts.append(part)
    return parts


@dataclass
class RunTraceCapability(AbstractCapability[AgentDeps]):
    """Feeds traced chats; does nothing for any other."""

    async def before_model_request(
        self,
        ctx: RunContext[AgentDeps],
        request_context: ModelRequestContext,
    ) -> ModelRequestContext:
        if trace := _traces.get(getattr(ctx.deps, "chat_id", "") or ""):
            if parts := _new_parts(trace, request_context.messages):
                trace.messages.append(ModelRequest(parts=parts))
        return request_context

    async def after_model_request(
        self,
        ctx: RunContext[AgentDeps],
        *,
        request_context: ModelRequestContext,
        response: ModelResponse,
    ) -> ModelResponse:
        if trace := _traces.get(getattr(ctx.deps, "chat_id", "") or ""):
            trace.messages.append(response)
        return response
