"""Work Regent suggests the user start next, for its to-do panel.

Nothing here has begun: a suggestion is a title and a reason, and becomes work
only when the user presses Start, which sends Regent that text as their message.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from suzent.database import get_database
from suzent.database.models import NextStepModel
from suzent.database.next_steps import OPEN

MAX_NEXT_STEPS = 3
# A suggestion rests on what the board looked like, which soon moves on.
SHOWN_FOR = timedelta(days=2)
# However much gets done, Regent looks for next steps no more often than this.
SUGGEST_GAP = timedelta(hours=3)
# A next step the user turned down is not brought back for this long.
DISMISSED_FOR = timedelta(days=14)


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def open_next_steps() -> list[dict[str, Any]]:
    """The suggestions on the panel, leaving out projects that are gone."""
    db = get_database()
    since = datetime.now(timezone.utc) - SHOWN_FOR
    steps = [step for step in db.next_steps_since(since) if step.status == OPEN]
    if not steps:
        return []
    projects = {
        project.id: project.name for project in db.list_projects(include_archived=False)
    }
    return [
        {
            "id": step.id,
            "title": step.title,
            "why": step.why,
            "projectId": step.project_id,
            "projectName": projects.get(step.project_id),
        }
        for step in steps
        if step.project_id is None or step.project_id in projects
    ]


def dismissed_titles() -> list[str]:
    """Next steps the user turned down lately, newest first."""
    since = datetime.now(timezone.utc) - DISMISSED_FOR
    return [step.title for step in get_database().next_steps_dismissed_since(since)]


def suggestions_due(
    now: datetime, chats: list[dict[str, Any]], looked_at: datetime | None
) -> bool:
    """Whether to look for next steps: the panel is empty and work has moved on.

    *chats* are the board's rows and *looked_at* is when a check-in last looked,
    whether or not it found anything to suggest.
    """
    if open_next_steps():
        return False
    looks = [
        _utc(step.created_at)
        for step in get_database().next_steps_since(now - SHOWN_FOR)
    ]
    if looked_at:
        looks.append(_utc(looked_at))
    # A chat still running has not settled on what comes next.
    settled = [
        _utc(datetime.fromisoformat(chat["lastActiveAt"]))
        for chat in chats
        if chat["state"] != "running" and chat["lastActiveAt"]
    ]
    if not looks:
        return bool(settled)
    last = max(looks)
    return now - last >= SUGGEST_GAP and any(moment > last for moment in settled)


def start_message(step: NextStepModel, project_name: str | None) -> str:
    """The message Start sends Regent: only words the user saw on the card."""
    reason = f"{project_name}: {step.why}" if project_name else step.why
    return f"{step.title}\n\n> {reason}"
