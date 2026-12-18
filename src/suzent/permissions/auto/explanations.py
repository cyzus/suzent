"""Write a flagged call's full reason while its approval card is already shown.

The decision model answers in about a second; the explanation of why a call
needs review takes several more. The card goes out with the decision's short
reason, and the explanation streams into it over the event bus. Any new turn
in the chat, the user's answer included, cancels what is still being written:
by then nobody needs it, and the resume must not wait for it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable

from suzent.logger import get_logger
from suzent.permissions.auto.classifier import EXPLANATION_TIMEOUT_SECONDS

logger = get_logger(__name__)

EXPLANATION_EVENT = "permission_explanation"

_running: dict[str, set[asyncio.Task[None]]] = {}


def start_explanation(
    chat_id: str,
    tool_call_id: str,
    stream: Callable[[], AsyncIterator[str]],
) -> None:
    """Start streaming the reason for ``tool_call_id``'s card."""
    task = asyncio.create_task(
        _explain(chat_id, tool_call_id, stream),
        name=f"permission_explanation_{chat_id}_{tool_call_id}",
    )
    tasks = _running.setdefault(chat_id, set())
    tasks.add(task)

    def _forget(done: asyncio.Task[None]) -> None:
        tasks.discard(done)
        if not tasks and _running.get(chat_id) is tasks:
            del _running[chat_id]

    task.add_done_callback(_forget)


def cancel_explanations(chat_id: str) -> int:
    """Stop every explanation still being written in this chat."""
    tasks = list(_running.get(chat_id, ()))
    for task in tasks:
        task.cancel()
    if tasks:
        logger.debug(
            "Cancelled {} permission explanation(s) in {}", len(tasks), chat_id
        )
    return len(tasks)


async def _explain(
    chat_id: str,
    tool_call_id: str,
    stream: Callable[[], AsyncIterator[str]],
) -> None:
    from suzent.core.stream_registry import emit_bus_event

    def _emit(text: str, *, done: bool) -> None:
        emit_bus_event(
            {
                "event": EXPLANATION_EVENT,
                "chat_id": chat_id,
                "tool_call_id": tool_call_id,
                "text": text,
                "done": done,
            }
        )

    text = ""
    try:
        async with asyncio.timeout(EXPLANATION_TIMEOUT_SECONDS):
            async for chunk in stream():
                text += chunk
                _emit(text, done=False)
    except TimeoutError:
        logger.warning(
            "Permission explanation for {} timed out after {:.0f}s",
            tool_call_id,
            EXPLANATION_TIMEOUT_SECONDS,
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Permission explanation for {} failed: {}", tool_call_id, exc)

    reason = text.strip()
    if reason:
        try:
            await _save_reason(chat_id, tool_call_id, reason)
        except Exception as exc:
            logger.warning(
                "Could not save permission explanation for {}: {}", tool_call_id, exc
            )
    _emit(reason, done=True)


async def _save_reason(chat_id: str, tool_call_id: str, reason: str) -> None:
    """Put the reason on the saved approval, so a reloaded card shows it too."""
    from suzent.database import get_database
    from suzent.streaming import _get_approval_lock

    def _save() -> None:
        db = get_database()
        chat = db.get_chat_row_metadata(chat_id)
        pending = (chat.config or {}).get("_pending_approvals") if chat else None
        if not isinstance(pending, list):
            return
        changed = False
        for item in pending:
            if (
                isinstance(item, dict)
                and item.get("toolCallId") == tool_call_id
                and isinstance(item.get("decision"), dict)
            ):
                decision = item["decision"]
                decision["reason"] = reason
                decision["metadata"] = {
                    **(decision.get("metadata") or {}),
                    "explained": True,
                }
                changed = True
        if changed:
            db.merge_chat_config(chat_id, {"_pending_approvals": pending})

    async with _get_approval_lock(chat_id):
        await asyncio.to_thread(_save)
