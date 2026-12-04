"""Skills shared through the memory vault.

Shared user skills live in the vault's `sovereign-brain/skills/` folder, beside
the agent's core files and settings, so every computer that shares the vault (a
Git remote or a synced folder) gets them, and the user can see and edit them.
Memory leaves skill folders alone: see `is_skill_path`.
`~/.suzent/skills/` holds skills for this computer only. Suzent never moves
them; one with the same name as a vault skill wins on this computer.
"""

from __future__ import annotations

from pathlib import Path

from suzent.logger import get_logger

logger = get_logger(__name__)

VAULT_SKILLS_REL = Path("sovereign-brain") / "skills"


def vault_skills_dir() -> Path | None:
    """The vault's skills folder, or None while there is no vault folder yet."""
    from suzent.memory.lifecycle import resolve_notebook_dir

    try:
        vault = Path(resolve_notebook_dir())
    except Exception as exc:
        logger.debug("No memory vault for skills: {}", exc)
        return None
    return vault / VAULT_SKILLS_REL if vault.is_dir() else None


def is_skill_path(vault: Path, rel: Path) -> bool:
    """Whether a vault-relative path is inside a skill folder
    (`sovereign-brain/skills/<name>/` with a SKILL.md). Other notes there are
    ordinary pages."""
    depth = len(VAULT_SKILLS_REL.parts)
    parts = rel.parts
    return (
        len(parts) > depth + 1
        and Path(*parts[:depth]) == VAULT_SKILLS_REL
        and (vault / VAULT_SKILLS_REL / parts[depth] / "SKILL.md").is_file()
    )
