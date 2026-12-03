"""Skills shared through the memory vault.

User skills live in the vault's `sovereign-brain/skills/` folder, beside the
agent's core files and settings, so every computer that shares the vault (a
Git remote or a synced folder) gets them, and the user can see and edit them. Memory leaves skill folders alone:
see `is_skill_path`.
`~/.suzent/skills/` stays as an inbox: a skill dropped there moves into the
vault on the next load, unless the vault already has a different one by that
name, in which case it stays and is loaded on this computer only.
"""

from __future__ import annotations

import filecmp
import shutil
from pathlib import Path

from suzent.config import SKILLS_ROOT_DIR
from suzent.logger import get_logger

logger = get_logger(__name__)

VAULT_SKILLS_REL = Path("sovereign-brain") / "skills"
# Folders under ~/.suzent/skills that are not skills.
_RESERVED = {"external", "user"}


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


def _same_tree(left: Path, right: Path) -> bool:
    compared = filecmp.dircmp(left, right)
    if compared.left_only or compared.right_only or compared.funny_files:
        return False
    _, mismatch, errors = filecmp.cmpfiles(
        left, right, compared.common_files, shallow=False
    )
    if mismatch or errors:
        return False
    return all(_same_tree(left / name, right / name) for name in compared.common_dirs)


def move_local_skills_to_vault(
    vault_dir: Path, local_root: Path = SKILLS_ROOT_DIR
) -> list[str]:
    """Move skills from this computer's skills folder into the vault.

    Returns the names moved. A skill the vault already has identically is
    removed locally; a different one with the same name stays where it is.
    Symlinked skills stay too: a link means nothing on another computer.
    """
    if not local_root.is_dir():
        return []
    moved: list[str] = []
    for child in sorted(local_root.iterdir()):
        if (
            child.name in _RESERVED
            or child.name.startswith(".")
            or child.is_symlink()
            or not child.is_dir()
            or not (child / "SKILL.md").is_file()
        ):
            continue
        target = vault_dir / child.name
        try:
            if target.exists():
                if target.is_dir() and _same_tree(child, target):
                    shutil.rmtree(child)
                else:
                    logger.warning(
                        "Skill {} differs from the one in the memory vault; "
                        "keeping it on this computer only",
                        child.name,
                    )
                continue
            vault_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(child), str(target))
            moved.append(child.name)
        except OSError as exc:
            logger.warning(
                "Could not move skill {} into the vault: {}", child.name, exc
            )
    if moved:
        logger.info("Moved skills into the memory vault: {}", ", ".join(moved))
    return moved
