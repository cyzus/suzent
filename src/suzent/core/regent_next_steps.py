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
# Regent looks for next steps about once a day, not at every check-in.
SUGGEST_EVERY = timedelta(hours=20)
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
    steps = get_database().next_steps_since(since)
    return [step.title for step in reversed(steps) if step.status == "dismissed"]


def suggestions_due(now: datetime) -> bool:
    """Whether it is time to look for next steps again."""
    if open_next_steps():
        return False
    return not any(
        now - _utc(step.created_at) < SUGGEST_EVERY
        for step in get_database().next_steps_since(now - SUGGEST_EVERY)
    )


def start_message(step: NextStepModel, project_name: str | None) -> str:
    """The message Start sends Regent: only words the user saw on the card."""
    reason = f"{project_name}: {step.why}" if project_name else step.why
    return f"{step.title}\n\n> {reason}"
