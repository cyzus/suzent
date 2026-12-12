"""Each rule is stated in exactly one prompt layer.

The layers are assembled independently — static instructions, per-tool session
guidance, tool schemas, reminders — so the same rule drifting into two of them
is easy to do and invisible once done. It also costs twice: tokens on every
turn, and two places to update when the rule changes.

Ownership, per the audit:

* global safety and authorization  → STATIC_INSTRUCTIONS
* how to call a tool               → the tool's schema
* when to reach for a tool         → that tool's session_guidance
* what is available right now      → reminders
"""

from suzent.prompts import (
    INLINE_MODELS_MAX,
    STATIC_INSTRUCTIONS,
    build_enabled_models_section,
)
from suzent.skills.hooks import CATALOG_HEADER
from suzent.tools.agents.agent_tool import AgentTool
from suzent.tools.filesystem.read_file_tool import ReadFileTool
from suzent.tools.shell.shell_tools import RunCommandTool
from suzent.tools.skill_tool import SkillTool


def _layers() -> dict[str, str]:
    return {
        "static": STATIC_INSTRUCTIONS,
        "shell_guidance": RunCommandTool.session_guidance or "",
        "read_file_guidance": ReadFileTool.session_guidance or "",
        "agent_guidance": AgentTool.session_guidance or "",
        "skill_guidance": SkillTool.session_guidance or "",
        "skill_catalog_header": CATALOG_HEADER,
    }


def _layers_mentioning(*needles: str) -> set[str]:
    return {
        name
        for name, text in _layers().items()
        if any(needle.lower() in text.lower() for needle in needles)
    }


def test_shell_is_not_told_twice_to_leave_files_alone():
    """A tool-usage rule, so it belongs to the tool that would break it — and it
    should only be in the prompt when that tool is equipped."""
    assert _layers_mentioning(
        "dedicated filesystem tools",
        "never use shell to read",
        "never use bash",
        "never** use bash",
    ) == {"shell_guidance"}
    assert ReadFileTool.session_guidance is None


def test_verification_policy_is_defined_in_static_instructions():
    """The global verification requirement belongs to the static prompt."""
    assert _layers_mentioning("Verify implementation changes") == {"static"}
    assert _layers_mentioning("3+ file edits", "3+ files") == set()
    assert "3+ files" not in (AgentTool.forward.__doc__ or "")
    assert "Available subagent_type profiles" not in (AgentTool.forward.__doc__ or "")


def test_when_to_use_a_skill_is_stated_once():
    """The catalog reminder fires only when the skill set changes, so a standing
    instruction placed there disappears after the first advertisement."""
    owners = _layers_mentioning(
        "skill_execute", "skilltool", "matches a skill", "matches an available skill"
    )
    owners.discard("agent_guidance")  # unrelated: lists subagent profiles

    assert owners == {"skill_guidance", "skill_catalog_header"}
    assert "before starting" in SkillTool.session_guidance
    assert "skill_execute" in SkillTool.session_guidance
    # The header names the resource; it does not instruct.
    assert "immediately" not in CATALOG_HEADER.lower()


def test_failure_handling_sop_is_not_in_static_instructions():
    """Prescriptive retry checklists add static tokens without helping modern models."""
    assert "# Failure Handling SOP" not in STATIC_INSTRUCTIONS
    assert STATIC_INSTRUCTIONS.lower().count("diagnose") == 0


def test_static_instructions_stay_within_budget():
    """A ceiling, so trimmed rules cannot quietly creep back.

    Lowered from 3500 -> 2300 after removing prescriptive Failure Handling SOP
    and consolidating redundant behavioral/output/authorization bullets.
    """
    assert len(STATIC_INSTRUCTIONS) < 2300, len(STATIC_INSTRUCTIONS)


def test_agent_guidance_stays_within_budget():
    """Prevent AgentTool.session_guidance from re-duplicating tool schemas."""
    guidance = AgentTool.session_guidance or ""
    assert len(guidance) < 900, len(guidance)


def test_large_model_catalogue_stays_compact():
    """Multi-provider setups with dozens/hundreds of models must not dump every
    ID into the system prompt on every turn."""
    many_models = [f"provider{i % 4}/model-{i}" for i in range(INLINE_MODELS_MAX + 50)]
    section = build_enabled_models_section(many_models, current_model_id=many_models[0])

    assert len(section) < 400, len(section)
    assert "agent_list(status='models'" in section
    assert f"{len(many_models)} enabled models" in section
