import shutil
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

_OS_ALIASES = {
    "mac": "mac",
    "macos": "mac",
    "darwin": "mac",
    "osx": "mac",
    "windows": "windows",
    "win": "windows",
    "win32": "windows",
    "linux": "linux",
}


def current_os() -> str:
    if sys.platform == "darwin":
        return "mac"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


class SkillUnavailable(BaseModel):
    """Why this computer can't use a skill: the systems it runs on, or missing programs."""

    os: list[str] = Field(default_factory=list)
    bins: list[str] = Field(default_factory=list)


class SkillRequirements(BaseModel):
    """What a skill needs from the computer, from `requires:` in its frontmatter."""

    os: list[str] = Field(default_factory=list)
    bins: list[str] = Field(default_factory=list)

    @classmethod
    def parse(cls, raw: object) -> "SkillRequirements | None":
        if not isinstance(raw, dict):
            return None

        def names(value: object) -> list[str]:
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, list):
                return []
            return [str(item).strip() for item in value if str(item).strip()]

        systems = [
            _OS_ALIASES.get(name.lower(), name.lower()) for name in names(raw.get("os"))
        ]
        bins = names(raw.get("bins"))
        if not systems and not bins:
            return None
        return cls(os=list(dict.fromkeys(systems)), bins=bins)

    def check(self) -> SkillUnavailable | None:
        if self.os and current_os() not in self.os:
            return SkillUnavailable(os=self.os)
        missing = [name for name in self.bins if shutil.which(name) is None]
        return SkillUnavailable(bins=missing) if missing else None


class SkillMetadata(BaseModel):
    """Metadata for a skill, parsed from frontmatter."""

    name: str
    description: str
    requires: SkillRequirements | None = None
    # Written by the memory tidy-up and not yet reviewed by the user.
    draft: bool = False


class Skill(BaseModel):
    """
    Represents a loaded skill.

    Attributes:
        metadata: The skill's metadata (name, description, requirements).
        body: The main instruction content of the skill (markdown).
        path: Absolute path to the SKILL.md file.
        dir: Absolute path to the skill directory containing SKILL.md and resources.
        source: Source bucket for the skill (official, user, local, external, or custom).
        virtual_path: Effective sandbox path to SKILL.md.
        unavailable: Set when this computer doesn't meet the skill's requirements.
    """

    metadata: SkillMetadata
    id: str = ""
    body: str
    path: Path
    dir: Path
    source: str = "custom"
    source_id: str = "custom"
    default_enabled: bool = False
    virtual_path: str | None = None
    unavailable: SkillUnavailable | None = None

    model_config = ConfigDict(arbitrary_types_allowed=True)
