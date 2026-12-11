"""Pace a run that was given a time budget (``suzent run --time-budget``).

The model cannot see a clock, so a run with a hard deadline is told how much
time it has as the run goes on: once at the start, then when it crosses half,
three quarters and the final stretch of its budget. Each note is appended to
the request the model is about to read, which is also the tail of the stored
history, so every earlier message stays byte-identical for the prompt cache
and the note is still there on later requests.
"""

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.tools import ToolDefinition

from suzent.core.agent_deps import AgentDeps
from suzent.logger import get_logger
from suzent.prompts import (
    RUN_BUDGET_FINAL,
    RUN_BUDGET_HALF_SAVED,
    RUN_BUDGET_HALF_UNSAVED,
    RUN_BUDGET_START,
    RUN_BUDGET_THREE_QUARTERS,
)
from suzent.utils import format_elapsed

logger = get_logger(__name__)

# The final note comes with this much left, or a tenth of the budget if longer.
FINAL_STRETCH_SEC = 120.0
# A foreground command is cut this long before the deadline, leaving the agent
# time to read its output and answer.
COMMAND_DEADLINE_MARGIN_SEC = 30.0
MIN_COMMAND_TIMEOUT_SEC = 5

_SAVING_TOOLS = frozenset({"write_file", "edit_file"})


class BudgetLevel(IntEnum):
    START = 0
    HALF = 1
    THREE_QUARTERS = 2
    FINAL = 3


_TEMPLATES: dict[BudgetLevel, tuple[str, ...]] = {
    BudgetLevel.START: (RUN_BUDGET_START,),
    BudgetLevel.HALF: (RUN_BUDGET_HALF_UNSAVED, RUN_BUDGET_HALF_SAVED),
    BudgetLevel.THREE_QUARTERS: (RUN_BUDGET_THREE_QUARTERS,),
    BudgetLevel.FINAL: (RUN_BUDGET_FINAL,),
}


def _template_pattern(template: str) -> re.Pattern[str]:
    literal = re.split(r"\{\w+\}", template)
    return re.compile(".+?".join(re.escape(piece) for piece in literal))


_PATTERNS: dict[BudgetLevel, tuple[re.Pattern[str], ...]] = {
    level: tuple(_template_pattern(template) for template in templates)
    for level, templates in _TEMPLATES.items()
}


def budget_level(total: float, remaining: float) -> BudgetLevel:
    """The furthest point of the budget a run with ``remaining`` left has reached."""
    if remaining <= max(0.1 * total, FINAL_STRETCH_SEC):
        return BudgetLevel.FINAL
    used = (total - remaining) / total
    if used >= 0.75:
        return BudgetLevel.THREE_QUARTERS
    if used >= 0.5:
        return BudgetLevel.HALF
    return BudgetLevel.START


def budget_note(
    level: BudgetLevel, total: float, remaining: float, wrote_files: bool
) -> str:
    """The pacing note for ``level``."""
    remaining = max(0.0, remaining)
    if level is BudgetLevel.HALF:
        template = RUN_BUDGET_HALF_SAVED if wrote_files else RUN_BUDGET_HALF_UNSAVED
    else:
        template = _TEMPLATES[level][0]
    return template.format(
        total=format_elapsed(total),
        elapsed=format_elapsed(total - remaining),
        remaining=format_elapsed(remaining),
    )


def clamp_command_timeout(timeout: int, deadline: float | None) -> int:
    """Keep a foreground command from running past the run's deadline."""
    if deadline is None:
        return timeout
    left = int(deadline - time.monotonic() - COMMAND_DEADLINE_MARGIN_SEC)
    return min(timeout, max(MIN_COMMAND_TIMEOUT_SEC, left))


def _succeeded(result: Any) -> bool:
    if isinstance(result, dict):
        return result.get("success") is not False
    return getattr(result, "success", True) is not False


def _restore(deps: AgentDeps, history: Sequence[ModelMessage]) -> None:
    """Read back what earlier streams of this run already did.

    A run resumed after an approval is a new stream with fresh deps, and the
    notes it sent and the files it saved are only in the history.
    """
    level = -1
    for message in history:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if isinstance(part, ToolReturnPart):
                if part.tool_name in _SAVING_TOOLS and _succeeded(part.content):
                    deps.run_budget_wrote_files = True
            elif isinstance(part, UserPromptPart) and isinstance(part.content, str):
                for candidate, patterns in _PATTERNS.items():
                    if any(p.search(part.content) for p in patterns):
                        level = max(level, candidate)
    deps.run_budget_level = level


def _recording_targets(
    outgoing: Sequence[ModelMessage], history: Sequence[ModelMessage]
) -> list[ModelRequest]:
    """The requests a note goes on so it is both sent now and kept in history.

    A request-side capability may have sent copies of the stored messages, so
    the note goes on the outgoing tail and, when it is a different object, on
    the stored tail too.
    """
    tail = outgoing[-1] if outgoing else None
    if not isinstance(tail, ModelRequest):
        return []
    stored = history[-1] if history else None
    if not isinstance(stored, ModelRequest) or stored is tail:
        return [tail]
    if any(message is stored for message in outgoing):
        return [stored]
    return [tail, stored]


@dataclass
class RunBudgetCapability(AbstractCapability[AgentDeps]):
    """Tell a run with a deadline how much time it has left."""

    async def before_model_request(
        self,
        ctx: RunContext[AgentDeps],
        request_context: ModelRequestContext,
    ) -> ModelRequestContext:
        deps = ctx.deps
        if deps.run_deadline is None or not deps.run_budget_total:
            return request_context
        if deps.run_budget_level is None:
            _restore(deps, ctx.messages)
        total = deps.run_budget_total
        remaining = deps.run_deadline - time.monotonic()
        level = budget_level(total, remaining)
        if deps.run_budget_level is not None and level <= deps.run_budget_level:
            return request_context
        targets = _recording_targets(request_context.messages, ctx.messages)
        if not targets:
            return request_context

        from suzent.core.system_reminder import (
            make_user_prompt_part,
            wrap_in_system_reminder,
        )

        note = make_user_prompt_part(
            wrap_in_system_reminder(
                budget_note(level, total, remaining, deps.run_budget_wrote_files)
            ),
            runtime_authored=True,
        )
        for target in targets:
            target.parts = [*target.parts, note]
        deps.run_budget_level = level
        logger.debug("Run budget note {} sent with {:.0f}s left", level.name, remaining)
        return request_context

    async def after_tool_execute(
        self,
        ctx: RunContext[AgentDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: Any,
        result: Any,
    ) -> Any:
        if call.tool_name in _SAVING_TOOLS and _succeeded(result):
            ctx.deps.run_budget_wrote_files = True
        return result
