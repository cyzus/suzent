"""The memory vault's history, for the tidy-up agent.

Lets the agent see who changed what and when, undo a bad edit, and commit its
own work one change at a time with a message that says what and why. Commits
are only ever added: nothing here can rewrite or drop history.
"""

from typing import Annotated, Literal, Optional

from pydantic import Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.memory.memory_context import DREAM_NOTEBOOK_ROOT
from suzent.memory.vault_history import (
    Commit,
    HistoryError,
    VaultHistory,
    get_history,
)
from suzent.tools.base import Tool, ToolErrorCode, ToolResult

Action = Literal["log", "show", "diff", "file", "restore", "commit"]


def _line(commit: Commit) -> str:
    return f"{commit.sha}  {commit.date[:16]}  {commit.author}: {commit.subject}"


def _vault_rel(history: VaultHistory, path: Optional[str]) -> Optional[str]:
    if not path or not path.strip():
        return None
    path = path.strip()
    prefix = DREAM_NOTEBOOK_ROOT + "/"
    if path.startswith(prefix):
        path = path[len(prefix) :]
    return history.rel_path(path)


class VaultHistoryTool(Tool):
    """Read the memory vault's git history, restore files, and commit changes."""

    name = "VaultHistoryTool"
    display_name = "Vault history"
    tool_name = "vault_history"
    # Equipped by name only (the tidy-up's tool list), never picked or searched.
    group = ""
    deferrable = False

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        action: Annotated[
            Action,
            Field(
                description=(
                    "log: recent commits, newest first. show: one commit and its diff. "
                    "diff: what changed since a commit, including uncommitted edits. "
                    "file: a file as it was at a commit. restore: put a file back as it "
                    "was at a commit. commit: record the vault's current changes."
                )
            ),
        ],
        path: Annotated[
            Optional[str],
            Field(
                description=(
                    "A vault file, relative to the vault root. Narrows log, show and "
                    "diff; required for file and restore."
                )
            ),
        ] = None,
        rev: Annotated[
            Optional[str],
            Field(
                description=(
                    "A commit id from log, or HEAD, HEAD~1 and so on. For diff it is "
                    "the starting point (default HEAD, the last commit)."
                )
            ),
        ] = None,
        message: Annotated[
            Optional[str],
            Field(
                description=(
                    "For commit: the first line says what changed, under 72 characters; "
                    "after a blank line, why."
                )
            ),
        ] = None,
        limit: Annotated[
            int, Field(ge=1, le=100, description="How many commits log returns.")
        ] = 20,
    ) -> ToolResult:
        """Use the memory vault's history.

        Every change to the vault is a commit: Suzent's chats and tidy-ups, and
        edits made outside Suzent (in Obsidian, or synced from another computer).
        Commit each piece of your own work as you finish it.
        """
        history = get_history()
        if history is None:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                "The vault history is not available on this computer.",
            )
        try:
            rel = _vault_rel(history, path)
            match action:
                case "log":
                    commits = await history.log(limit, path=rel)
                    text = "\n".join(_line(c) for c in commits)
                    return ToolResult.success_result(text or "No commits yet.")
                case "show":
                    commit, patch = await history.show(rev or "HEAD", rel)
                    head = _line(commit)
                    if commit.body:
                        head += "\n\n" + commit.body
                    return ToolResult.success_result(
                        f"{head}\n\n{patch or '(no file changed)'}"
                    )
                case "diff":
                    patch = await history.diff(rev or "HEAD", rel)
                    return ToolResult.success_result(patch or "Nothing changed.")
                case "file" | "restore" if rel is None:
                    return ToolResult.error_result(
                        ToolErrorCode.MISSING_REQUIRED_PARAM,
                        f"{action} needs a path.",
                    )
                case "file":
                    text = await history.file_at(rev or "HEAD", rel)
                    if text is None:
                        return ToolResult.error_result(
                            ToolErrorCode.NOT_FOUND,
                            f"{rel} did not exist at {rev or 'HEAD'}.",
                        )
                    return ToolResult.success_result(text)
                case "restore":
                    if not rev:
                        return ToolResult.error_result(
                            ToolErrorCode.MISSING_REQUIRED_PARAM,
                            "restore needs the commit to restore from.",
                        )
                    outcome = await history.restore(rev, rel)
                    return ToolResult.success_result(
                        {
                            "restored": f"Restored {rel} as it was at {rev}.",
                            "removed": f"Removed {rel}: it did not exist at {rev}.",
                            "absent": f"{rel} did not exist at {rev}; nothing to do.",
                        }[outcome]
                    )
                case "commit":
                    if not message or not message.strip():
                        return ToolResult.error_result(
                            ToolErrorCode.MISSING_REQUIRED_PARAM,
                            "commit needs a message.",
                        )
                    sha = await history.commit(message, allow_empty=True)
                    if sha is None:
                        return ToolResult.error_result(
                            ToolErrorCode.EXECUTION_FAILED,
                            "Could not commit; the vault history is unavailable.",
                        )
                    return ToolResult.success_result(f"Committed {sha}.")
        except HistoryError as e:
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, str(e))
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT, f"Unknown action {action}."
        )
