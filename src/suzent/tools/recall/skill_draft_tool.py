"""Skill drafts written by the memory tidy-up, for the user to turn on.

The tidy-up can only add a new skill that is switched off. It cannot replace a skill or
switch one on, so nothing it writes steers the agent until the user has agreed to it.
"""

import asyncio
import re
from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.memory.sync_conflicts import atomic_write_text
from suzent.skills import get_skill_manager
from suzent.skills.vault import vault_skills_dir
from suzent.tools.base import Tool, ToolErrorCode, ToolResult

MAX_DESCRIPTION_CHARS = 500
MAX_BODY_CHARS = 12000
_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


class SkillDraftTool(Tool):
    """Draft a skill from lessons in the notebook."""

    name = "SkillDraftTool"
    display_name = "Draft skill"
    tool_name = "skill_draft"
    # Equipped by name only (the tidy-up's tool list), never picked or searched.
    group = ""
    deferrable = False

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        name: Annotated[
            str,
            Field(
                max_length=60,
                description="Short lowercase name with hyphens, such as `gh-releases`.",
            ),
        ],
        description: Annotated[
            str,
            Field(
                max_length=MAX_DESCRIPTION_CHARS,
                description=(
                    "One line: what it helps with and when to use it, naming the "
                    "situations. The agent picks a skill by this line alone."
                ),
            ),
        ],
        body: Annotated[
            str,
            Field(
                max_length=MAX_BODY_CHARS,
                description="The instructions, in Markdown, without a header block.",
            ),
        ],
        source_page: Annotated[
            str,
            Field(description="Vault path of the page whose lessons it is made from."),
        ],
    ) -> ToolResult:
        """Write a new skill as a draft. It stays switched off until the user turns it on.

        An existing skill is never changed: a name already in use is refused.
        """
        return await asyncio.to_thread(
            self._write, name.strip(), description, body, source_page
        )

    @staticmethod
    def _write(name: str, description: str, body: str, source_page: str) -> ToolResult:
        description, source_page = (
            " ".join(text.split()) for text in (description, source_page)
        )
        body = body.strip()
        if not _NAME.fullmatch(name):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"'{name}' is not a valid name: use lowercase letters, digits and "
                "single hyphens.",
            )
        if not description or not body or not source_page:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "A draft needs a description, a body and its source page.",
            )
        if body.startswith("---"):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "Leave the header block out of the body; it is written for you.",
            )
        root = vault_skills_dir()
        if root is None:
            return ToolResult.error_result(
                ToolErrorCode.NOT_FOUND, "There is no memory vault to write to."
            )
        manager = get_skill_manager()
        manager.reload()
        folder = root / name
        if folder.exists() or manager.loader.get_skill(name):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"A skill called '{name}' already exists. It is not yours to change.",
            )
        folder.mkdir(parents=True)
        atomic_write_text(
            folder / "SKILL.md",
            f"---\nname: {name}\ndescription: {description}\ndraft: true\n---\n\n"
            f"{body}\n\n## Source\n\nDrafted from the lessons in `{source_page}`.\n",
        )
        manager.reload()
        manager.disable_skill(f"user:{name}")
        return ToolResult.success_result(
            f"Drafted sovereign-brain/skills/{name}/SKILL.md, switched off. The user "
            "can read it and turn it on under Plugins > Skills."
        )
