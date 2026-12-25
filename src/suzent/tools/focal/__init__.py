"""Regent's own tools: equipped only for the Focal Agent, and refused elsewhere.

Each has an empty ``group`` and is not deferrable, so no other chat can equip
or discover it. Which of them Regent gets is ``FOCAL_TOOL_NAMES`` in
:mod:`suzent.core.focal_agent`. Dispatch and wake-ups subclass ``AgentSendTool``
and ``ScheduleTool`` and call their internals (``_deliver``, ``_create`` and
the like), so check here when those change.

Re-exports resolve on first attribute access, matching :mod:`suzent.tools.agents`.
"""

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from suzent.tools.focal.board import FocalBoardTool as FocalBoardTool
    from suzent.tools.focal.conversation import FocalMessageTool as FocalMessageTool
    from suzent.tools.focal.conversation import FocalReactionTool as FocalReactionTool
    from suzent.tools.focal.dispatch import FocalDispatchTool as FocalDispatchTool
    from suzent.tools.focal.mailbox import FocalMailboxTool as FocalMailboxTool
    from suzent.tools.focal.next_steps import FocalNextStepsTool as FocalNextStepsTool
    from suzent.tools.focal.notes import FocalNotesTool as FocalNotesTool
    from suzent.tools.focal.schedule import FocalScheduleTool as FocalScheduleTool

_EXPORTS = {
    "FocalBoardTool": "suzent.tools.focal.board",
    "FocalMessageTool": "suzent.tools.focal.conversation",
    "FocalReactionTool": "suzent.tools.focal.conversation",
    "FocalDispatchTool": "suzent.tools.focal.dispatch",
    "FocalMailboxTool": "suzent.tools.focal.mailbox",
    "FocalNextStepsTool": "suzent.tools.focal.next_steps",
    "FocalNotesTool": "suzent.tools.focal.notes",
    "FocalScheduleTool": "suzent.tools.focal.schedule",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(__all__)
