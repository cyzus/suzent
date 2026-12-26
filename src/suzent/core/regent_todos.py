"""What the user should do next, for Regent's to-do panel.

A chat that ends a turn waiting on the user, or with finished work to look at,
leaves one to-do. The Decision model writes it while judging the turn, so it
costs no extra call; whatever the agent rendered with render_ui in that turn
becomes the card's body. A tool approval or an open question keeps its own form
in the chat and has no to-do here.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

from suzent.a2ui.models import A2UIKeyValue, A2UIKeyValueItem
from suzent.database import get_database
from suzent.database.models import TodoItemModel
from suzent.logger import get_logger

logger = get_logger(__name__)

TITLE_MAX_CHARS = 80
OPTION_MAX_CHARS = 40
FACT_LABEL_MAX_CHARS = 32
FACT_VALUE_MAX_CHARS = 60
OUTCOME_MAX_CHARS = 120
MAX_OPTIONS = 3
MAX_FACTS = 5
# A body is stored with its card and sent with every board refresh.
MAX_BODY_CHARS = 24_000
# Forms and buttons answer into the conversation they were rendered in, and an
# embedded page has no height the panel can plan for.
_INTERACTIVE_TYPES = frozenset({"button", "form", "html"})


class TodoFact(BaseModel):
    label: str
    value: str


class TodoDraft(BaseModel):
    """The Decision model's to-do for a turn. Malformed parts are dropped, not refused."""

    title: str = ""
    outcome: str = ""
    options: list[str] = Field(default_factory=list)
    facts: list[TodoFact] = Field(default_factory=list)

    @field_validator("title", "outcome", mode="before")
    @classmethod
    def _text(cls, value: Any) -> str:
        return value if isinstance(value, str) else ""

    @field_validator("options", mode="before")
    @classmethod
    def _options(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        labels = [_clip(item, OPTION_MAX_CHARS + 1) for item in value]
        # A cut-off label would send words the user never saw in full.
        kept = [label for label in labels if 0 < len(label) <= OPTION_MAX_CHARS]
        return list(dict.fromkeys(kept))[:MAX_OPTIONS]

    @field_validator("facts", mode="before")
    @classmethod
    def _facts(cls, value: Any) -> list[dict[str, str]]:
        if not isinstance(value, list):
            return []
        facts = [
            {
                "label": _clip(item.get("label"), FACT_LABEL_MAX_CHARS),
                "value": _clip(item.get("value"), FACT_VALUE_MAX_CHARS),
            }
            for item in value
            if isinstance(item, dict)
        ]
        return [fact for fact in facts if fact["label"] and fact["value"]][:MAX_FACTS]


def _clip(value: Any, limit: int) -> str:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# The last display-only surface each chat rendered in its current turn.
_turn_surfaces: dict[str, dict[str, Any]] = {}


def note_surface(chat_id: Optional[str], component: dict[str, Any]) -> None:
    """Remember what the agent just showed, in case the turn ends on the user."""
    if chat_id and _is_display_only(component):
        _turn_surfaces[chat_id] = component


def take_surface(chat_id: str) -> Optional[dict[str, Any]]:
    return _turn_surfaces.pop(chat_id, None)


def _is_display_only(component: Any) -> bool:
    def quiet(node: Any) -> bool:
        if isinstance(node, dict):
            if node.get("type") in _INTERACTIVE_TYPES:
                return False
            return all(quiet(child) for child in node.values())
        if isinstance(node, list):
            return all(quiet(child) for child in node)
        return True

    return quiet(component) and len(json.dumps(component)) <= MAX_BODY_CHARS


def record_turn(
    chat_id: str,
    *,
    kind: Optional[str],
    draft: TodoDraft,
    fallback_title: Optional[str],
    surface: Optional[dict[str, Any]],
) -> None:
    """Replace the chat's to-do with what this turn left for the user.

    A turn that leaves nothing new keeps an older one: only the user's own
    message, or resolving the chat, says it has been dealt with.
    """
    title = _clip(draft.title, TITLE_MAX_CHARS) or _clip(
        fallback_title, TITLE_MAX_CHARS
    )
    if kind is None or not title:
        return
    body = surface
    if body is None and draft.facts:
        body = A2UIKeyValue(
            entries=[
                A2UIKeyValueItem(label=fact.label, value=fact.value)
                for fact in draft.facts
            ],
            layout="list",
        ).model_dump(exclude_none=True)
    get_database().replace_chat_todo(
        TodoItemModel(
            chat_id=chat_id,
            kind=kind,
            title=title,
            outcome=_clip(draft.outcome, OUTCOME_MAX_CHARS) or None,
            options=draft.options,
            body=body,
        )
    )


def attach_todos(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add each board row's open to-do as ``todo``, where it still applies.

    A running chat has moved on, a resolved one is the user's word that it is
    done, and an approval or question outranks what an earlier turn left.
    """
    items = get_database().open_todos([row["chatId"] for row in rows])
    for row in rows:
        item = items.get(row["chatId"])
        if item is None:
            continue
        applies = (
            row["state"] == "waiting" and row["waitingKind"] in ("reply", "task")
            if item.kind == "decide"
            else row["state"] == "idle"
        )
        if applies:
            row["todo"] = {
                "id": item.id,
                "kind": item.kind,
                "title": item.title,
                "outcome": item.outcome,
                "options": item.options,
                "body": item.body,
                "createdAt": _utc(item.created_at).isoformat(),
            }
    return rows


def reviews_left_since(before: datetime) -> list[int]:
    """Finished work still on the panel that was left for the user before *before*."""
    from suzent.core.chat_status import list_chat_states

    rows = attach_todos(list_chat_states())
    return [
        row["todo"]["id"]
        for row in rows
        if row.get("todo", {}).get("kind") == "review"
        and datetime.fromisoformat(row["todo"]["createdAt"]) <= before
    ]


def answer_message(item: TodoItemModel, option: str) -> str:
    """The message an answer sends: only words the user saw on the card."""
    return f"> {item.title}\n\n{option}"
