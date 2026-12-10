"""Regent's own notes: L1 context.md plus on-demand L2 topic playbooks in notes/*.md.

L1 (`context.md`) loads into Regent's core memory as the Context block on every
turn, so it stays compact: standing rules, project aliases/boundaries, and one-line
pointers to L2 playbooks. Detailed playbooks (e.g. morning brief format, Mailbox
triage rules, optional upload records) live under `notes/*.md` and are read on
demand via `read_file`.
"""

import re
from pathlib import Path
from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolResult

logger = get_logger(__name__)

# Past this the core-memory section truncates the Context block (L1).
MAX_NOTES_CHARS = 8000
# Generous cap for on-demand L2 playbooks under notes/*.md.
MAX_PLAYBOOK_CHARS = 20_000

_NOTE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def _normalize_note_filename(note: str) -> str | None:
    """Validate and normalize an L2 note filename (flat under notes/, ending in .md)."""
    raw = note.strip()
    if not raw or "/" in raw or "\\" in raw or ".." in raw:
        return None
    if not _NOTE_NAME_RE.match(raw):
        return None
    if not raw.lower().endswith(".md"):
        raw = f"{raw}.md"
    if len(raw) > 83:
        return None
    return raw


class FocalNotesTool(Tool):
    """Edit Regent's L1 notes (context.md) or an on-demand L2 playbook (notes/<note>.md).

    Only Regent is equipped with it, and it refuses any other chat.
    """

    name = "FocalNotesTool"
    tool_name = "update_notes"
    display_name = "Keep notes"
    # Not user-configurable and not discoverable through ToolSearch: Focal only.
    group = ""
    deferrable = False
    session_guidance = (
        "Keep your notes layered (L1/L2) so your permanent prompt stays lean:\n"
        "- **L1 (`context.md`, default — omit `note`)**: high-frequency standing rules "
        "(what to bring to the user vs handle, quiet hours, project aliases/boundaries) "
        "plus one-line pointers under `Playbooks` to any L2 notes.\n"
        "- **L2 (`notes/<name>.md`, pass `note='<name>'`)**: detailed topic playbooks "
        "(such as morning brief format, Mailbox triage rules, or `uploads-index` if an "
        "upload genuinely needs a lasting record). Load L2 notes on demand with "
        "`read_file` when that scenario triggers.\n"
        "Never record live project/task status or routine per-upload descriptions in L1 "
        "`context.md`. A lasting fact about one user project goes in that project's "
        "notes instead: pass `project` (optionally with `note`)."
    )

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        new_text: Annotated[
            str,
            Field(
                description=(
                    "Text to add, or to put in place of old_text. Empty with "
                    "old_text deletes it."
                )
            ),
        ],
        section: Annotated[
            str,
            Field(
                description=(
                    'Heading to add new_text under, e.g. "Don\'t disturb" or "Playbooks". '
                    "A missing section is created at the end."
                )
            ),
        ] = "",
        old_text: Annotated[
            str,
            Field(
                description=(
                    "Exact text in the target note to replace instead of adding. "
                    "With neither section nor old_text, new_text is appended."
                )
            ),
        ] = "",
        project: Annotated[
            str,
            Field(
                description=(
                    "Project id or slug: edit that project's notes instead of yours."
                )
            ),
        ] = "",
        note: Annotated[
            str,
            Field(
                description=(
                    "Optional L2 note filename (e.g. 'morning-brief', 'mailbox-triage', "
                    "'uploads-index') stored under notes/<name>.md and read on demand via "
                    "read_file. Omit to edit L1 context.md."
                )
            ),
        ] = "",
    ) -> ToolResult:
        from suzent.core.focal_agent import FOCAL_CHAT_ID, notes_path

        # The notes belong to the singleton, so only it may edit them: another
        # chat flagged as focal would write notes it never reads.
        if ctx.deps.chat_id != FOCAL_CHAT_ID:
            return ToolResult.error_result(
                ToolErrorCode.PERMISSION_DENIED,
                "update_notes belongs to Regent; project notes live in context.md.",
            )
        if not old_text and not new_text.strip():
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT, "Give new_text, old_text, or both."
            )

        note_filename: str | None = None
        if note.strip():
            note_filename = _normalize_note_filename(note)
            if note_filename is None:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "note must be a simple filename like 'morning-brief' or "
                    "'mailbox-triage.md' (letters, digits, '.', '_' or '-', no path separators).",
                )

        if project.strip():
            base_dir = _project_dir(project.strip())
            if base_dir is None:
                return ToolResult.error_result(
                    ToolErrorCode.NOT_FOUND, f"Project '{project}' not found."
                )
        else:
            base_dir = notes_path().parent

        if note_filename is not None:
            path = base_dir / "notes" / note_filename
            char_limit = MAX_PLAYBOOK_CHARS
            layer = "L2"
        else:
            path = base_dir / "context.md"
            char_limit = MAX_NOTES_CHARS
            layer = "L1"

        notes = path.read_text(encoding="utf-8") if path.exists() else ""
        if old_text:
            matches = notes.count(old_text)
            if matches != 1:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"old_text must match your notes exactly once; it matched {matches} times.",
                )
            updated = notes.replace(old_text, new_text)
        elif section:
            updated = _add_to_section(notes, section, new_text.strip())
        else:
            updated = f"{notes.rstrip()}\n{new_text.strip()}\n".lstrip()

        if len(updated) > char_limit:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                f"Notes are limited to {char_limit:,} characters; condense "
                "or remove entries first.",
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(updated, encoding="utf-8")
        logger.info(
            "Regent updated {} notes at {} ({} chars)", layer, path, len(updated)
        )
        display_path = (
            f"/workspace/notes/{note_filename}"
            if (
                note_filename is not None
                and not project.strip()
                and getattr(ctx.deps, "sandbox_enabled", False)
            )
            else str(path)
        )
        header = (
            f"L2 note updated at `{display_path}` (load on demand with `read_file`). "
            "Add a one-line pointer under `Playbooks` in L1 if you want to keep it indexed."
            if note_filename is not None
            else "Notes updated."
        )
        return ToolResult.success_result(
            f"{header} They now read:\n\n{updated}",
            metadata={
                "path": display_path,
                "layer": layer,
                "note": note_filename,
            },
        )


def _project_dir(ref: str) -> Path | None:
    """A visible project's directory; never Regent's own or another hidden one."""
    from suzent.config import CONFIG
    from suzent.database import get_database

    db = get_database()
    found = db.get_project(ref) or db.get_project_by_slug(ref)
    if found is None or found.archived or found.slug in db.HIDDEN_PROJECT_SLUGS:
        return None
    return Path(CONFIG.sandbox_data_path) / "projects" / found.slug


def _project_notes_path(ref: str) -> Path | None:
    """A visible project's context.md; never Regent's own or another hidden one."""
    base_dir = _project_dir(ref)
    return base_dir / "context.md" if base_dir is not None else None


def _add_to_section(notes: str, section: str, entry: str) -> str:
    """Put *entry* at the end of the ``##`` section titled *section*."""
    lines = notes.rstrip("\n").split("\n") if notes.strip() else []
    title = section.strip().lstrip("#").strip().lower()
    start = next(
        (
            index
            for index, line in enumerate(lines)
            if line.startswith("## ") and line[3:].strip().lower() == title
        ),
        None,
    )
    if start is None:
        lines += ["", f"## {section.strip().lstrip('#').strip()}", entry]
        return "\n".join(lines).lstrip("\n") + "\n"
    end = next(
        (
            index
            for index in range(start + 1, len(lines))
            if lines[index].startswith("#")
        ),
        len(lines),
    )
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    lines[end:end] = [entry]
    return "\n".join(lines) + "\n"
