"""Regent's suggestions for what the user could start next."""

from typing import Annotated

from pydantic import BaseModel, Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.core.regent_next_steps import MAX_NEXT_STEPS, dismissed_titles
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolResult

logger = get_logger(__name__)


class NextStep(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=80,
        description=(
            "The work, as an instruction the user would give you, in their "
            "language: 'Run the full iOS build for the approval fix'."
        ),
    )
    why: str = Field(
        min_length=1,
        max_length=160,
        description="One sentence on why now, naming what it is based on.",
    )
    project: str = Field(default="", description="Id or slug of its project, if any.")


class FocalNextStepsTool(Tool):
    """Suggest up to three pieces of work the user could start next.

    They appear on the user's to-do panel with a Start button; nothing begins
    until the user presses it. Each call replaces the suggestions still open, and
    an empty list clears them.
    """

    name = "FocalNextStepsTool"
    display_name = "Suggest next steps"
    tool_name = "suggest_next_steps"
    # Not user-configurable and not discoverable through ToolSearch: Focal only.
    group = ""
    deferrable = False
    session_guidance = (
        "Use suggest_next_steps for work nobody has started that clearly follows "
        "from what is on the board or in the user's own words: a check that was "
        "skipped, a follow-up a finished session left, something the user said "
        "they would do. Look before suggesting: read the session when its summary "
        "is not enough. Suggest nothing rather than something generic, never what "
        "a session is already doing or already asks the user, and do not announce "
        "suggestions in chat: the panel shows them. When the user starts one, its "
        "text arrives as their message; dispatch it like any other request."
    )

    def forward(
        self,
        ctx: RunContext[AgentDeps],
        steps: Annotated[
            list[NextStep],
            Field(max_length=MAX_NEXT_STEPS, description="Most useful first."),
        ],
    ) -> ToolResult:
        from suzent.core.chat_status import notify_chat_status_changed
        from suzent.core.focal_agent import FOCAL_CHAT_ID
        from suzent.database import get_database
        from suzent.database.models import NextStepModel

        if ctx.deps.chat_id != FOCAL_CHAT_ID:
            return ToolResult.error_result(
                ToolErrorCode.PERMISSION_DENIED,
                "suggest_next_steps belongs to Regent.",
            )
        db = get_database()
        dismissed = {title.casefold() for title in dismissed_titles()}
        rows: list[NextStepModel] = []
        for step in steps:
            title = " ".join(step.title.split())
            if title.casefold() in dismissed:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"The user already turned down '{title}'. Leave it out.",
                )
            project_id = None
            if ref := step.project.strip():
                project = db.get_project(ref) or db.get_project_by_slug(ref)
                if (
                    project is None
                    or project.archived
                    or project.slug in db.HIDDEN_PROJECT_SLUGS
                ):
                    return ToolResult.error_result(
                        ToolErrorCode.NOT_FOUND, f"Project '{ref}' not found."
                    )
                project_id = project.id
            rows.append(
                NextStepModel(
                    title=title, why=" ".join(step.why.split()), project_id=project_id
                )
            )
        db.replace_next_steps(rows)
        notify_chat_status_changed(FOCAL_CHAT_ID)
        logger.info("Regent suggested {} next steps", len(rows))
        return ToolResult.success_result(
            f"{len(rows)} next steps are on the user's to-do panel."
            if rows
            else "The user's to-do panel has no suggestions now."
        )
