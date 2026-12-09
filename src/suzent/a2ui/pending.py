"""
Pending question registry for ask_question deferred tool.

Stores asyncio Futures keyed by (chat_id, surface_id) so that
ask_question_tool can block waiting for a user response, and the
/canvas/{chat_id}/answer route can resolve it when the user submits.
"""

import asyncio
import secrets

from suzent.core import phone_alerts
from suzent.core.chat_status import notify_chat_status_changed

# Module-level dict — intentionally shared across requests (one event loop)
_PENDING: dict[tuple[str, str], "asyncio.Future[dict]"] = {}


def create(chat_id: str, surface_id: str) -> "asyncio.Future[dict]":
    key = (chat_id, surface_id)
    future: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
    _PENDING[key] = future
    notify_chat_status_changed(chat_id)

    def discard_if_current(done: asyncio.Future[dict]) -> None:
        if _PENDING.get(key) is done:
            del _PENDING[key]
            notify_chat_status_changed(chat_id)

    future.add_done_callback(discard_if_current)
    # The same question can be asked again once answered; each asking is its
    # own alert, while this one id keeps retries of it from alerting twice.
    asking = f"{surface_id}\0{secrets.token_hex(8)}"
    phone_alerts.alert("question", chat_id, asking, lambda: _PENDING.get(key) is future)
    return future


def cancel_all() -> None:
    """Cancel all pending futures — called on server shutdown."""
    for key, future in list(_PENDING.items()):
        if not future.done():
            future.cancel()
    _PENDING.clear()


def resolve(chat_id: str, surface_id: str, answer: dict) -> bool:
    """Resolve the pending future. Returns True if one was found."""
    future = _PENDING.pop((chat_id, surface_id), None)
    if future and not future.done():
        future.set_result(answer)
        notify_chat_status_changed(chat_id)
        return True
    return False


def cancel(chat_id: str, surface_id: str) -> None:
    future = _PENDING.pop((chat_id, surface_id), None)
    if future and not future.done():
        future.cancel()
        notify_chat_status_changed(chat_id)


def chats_waiting() -> set[str]:
    """Chats with a question still open for the user."""
    return {
        chat_id for (chat_id, _), future in list(_PENDING.items()) if not future.done()
    }
