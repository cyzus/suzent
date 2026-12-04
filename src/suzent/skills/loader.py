import re
from pathlib import Path
from typing import Dict, Optional, List

import yaml

from suzent.logger import get_logger
from .models import Skill, SkillMetadata, SkillRequirements

logger = get_logger(__name__)


class SkillLoader:
    def __init__(
        self,
        skills_dir: Path | List[Path],
        *,
        virtual_roots: dict[Path, str] | None = None,
        source_roots: dict[Path, str] | None = None,
        source_ids: dict[Path, str] | None = None,
        default_enabled_roots: set[Path] | None = None,
    ):
        self.skills_dirs = [skills_dir] if isinstance(skills_dir, Path) else skills_dir
        self.skills_dir = self.skills_dirs[-1] if self.skills_dirs else Path("skills")
        self.virtual_roots = {
            root.resolve(): prefix.rstrip("/")
            for root, prefix in (virtual_roots or {}).items()
        }
        self.source_roots = {
            root.resolve(): source for root, source in (source_roots or {}).items()
        }
        self.source_ids = {
            root.resolve(): source_id for root, source_id in (source_ids or {}).items()
        }
        self.default_enabled_roots = {
            root.resolve() for root in (default_enabled_roots or set())
        }
        self.skills: Dict[str, Skill] = {}
        self.skills_by_name: Dict[str, list[Skill]] = {}
        # We load skills immediately upon initialization
        self.load_skills()

    def parse_skill_md(
        self,
        path: Path,
        *,
        source: str = "custom",
        source_id: str = "custom",
        default_enabled: bool = False,
        virtual_path: str | None = None,
    ) -> Optional[Skill]:
        """Parse a SKILL.md file into a Skill object."""
        try:
            content = path.read_text(encoding="utf-8")

            # Match YAML frontmatter
            match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
            if not match:
                logger.warning(
                    f"Invalid SKILL.md format in {path}: Missing frontmatter"
                )
                return None

            frontmatter, body = match.groups()

            # Parse YAML frontmatter (supports multiline scalars like `description: >`),
            # falling back to simple flat key: value parsing for unquoted colons.
            metadata_dict: dict[str, str] = {}
            try:
                loaded = yaml.safe_load(frontmatter)
                if isinstance(loaded, dict):
                    for key, value in loaded.items():
                        if isinstance(key, str) and value is not None:
                            if isinstance(value, str):
                                metadata_dict[key.strip()] = " ".join(value.split())
                            elif isinstance(value, (int, float, bool)):
                                metadata_dict[key.strip()] = str(value)
            except yaml.YAMLError:
                pass
            if "name" not in metadata_dict or "description" not in metadata_dict:
                for line in frontmatter.strip().split("\n"):
                    if ":" in line and not line.startswith((" ", "\t")):
                        key, value = line.split(":", 1)
                        k = key.strip()
                        v = value.strip().strip("\"'")
                        if k and v and k not in metadata_dict:
                            metadata_dict[k] = v

            if "name" not in metadata_dict or "description" not in metadata_dict:
                logger.warning(
                    f"Invalid SKILL.md in {path}: Missing name or description"
                )
                return None

            metadata = SkillMetadata(
                name=metadata_dict["name"],
                description=metadata_dict["description"],
                requires=_requirements(frontmatter),
            )

            return Skill(
                metadata=metadata,
                id=f"{source_id}:{metadata.name}",
                body=body.strip(),
                path=path,
                dir=path.parent,
                source=source,
                source_id=source_id,
                default_enabled=default_enabled,
                virtual_path=virtual_path,
                unavailable=metadata.requires.check() if metadata.requires else None,
            )
        except Exception as e:
            logger.error(f"Error parsing SKILL.md at {path}: {e}")
            return None

    def _get_virtual_path(self, skills_dir: Path, skill_dir: Path) -> str:
        root = skills_dir.resolve()
        prefix = self.virtual_roots.get(root)
        if prefix is None:
            return f"/mnt/skills/{skill_dir.name}/SKILL.md"
        return f"{prefix}/{skill_dir.name}/SKILL.md"

    def _get_source(self, skills_dir: Path) -> str:
        return self.source_roots.get(skills_dir.resolve(), "custom")

    def _get_source_id(self, skills_dir: Path) -> str:
        return self.source_ids.get(skills_dir.resolve(), self._get_source(skills_dir))

    def load_skills(self):
        """Scan skills directories and load all valid SKILL.md files."""
        self.skills.clear()
        self.skills_by_name.clear()
        for skills_dir in self.skills_dirs:
            if not skills_dir.exists():
                logger.debug(
                    f"Skills directory {skills_dir} does not exist. No skills loaded from it."
                )
                continue

            for skill_dir in skills_dir.iterdir():
                if not skill_dir.is_dir():
                    continue

                skill_md = skill_dir / "SKILL.md"
                if not skill_md.exists():
                    continue

                skill = self.parse_skill_md(
                    skill_md,
                    source=self._get_source(skills_dir),
                    source_id=self._get_source_id(skills_dir),
                    default_enabled=skills_dir.resolve() in self.default_enabled_roots,
                    virtual_path=self._get_virtual_path(skills_dir, skill_dir),
                )
                if skill:
                    self.skills[skill.id] = skill
                    self.skills_by_name.setdefault(skill.metadata.name, []).append(
                        skill
                    )
                    logger.debug(f"Loaded skill: {skill.metadata.name}")

    def get_skill(self, identifier: str) -> Optional[Skill]:
        exact = self.skills.get(identifier)
        if exact is not None:
            return exact
        matches = self.skills_by_name.get(identifier, [])
        return matches[-1] if matches else None

    def list_skills(self) -> List[Skill]:
        return list(self.skills.values())


def _requirements(frontmatter: str) -> SkillRequirements | None:
    """`requires:` is nested YAML, which the line parser above can't read.

    Name and description stay with the line parser: plenty of skills have an
    unquoted colon in their description, which is not valid YAML.
    """
    if "requires" not in frontmatter:
        return None
    try:
        data = yaml.safe_load(frontmatter)
    except yaml.YAMLError:
        block = re.search(r"^requires:.*(?:\n[ \t]+.*)*", frontmatter, re.MULTILINE)
        if block is None:
            return None
        try:
            data = yaml.safe_load(block.group(0))
        except yaml.YAMLError:
            logger.warning("Skill frontmatter has an unreadable requires block")
            return None
    if not isinstance(data, dict):
        return None
    return SkillRequirements.parse(data.get("requires"))
