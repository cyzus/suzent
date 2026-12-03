from pathlib import Path

from suzent.config import PROJECT_DIR
from suzent.skills.manager import SkillManager


def _write_skill(
    root: Path, folder: str, name: str, description: str, body: str
) -> None:
    skill_dir = root / folder
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n{body}\n",
        encoding="utf-8",
    )


def test_user_skill_overrides_builtin_by_name(tmp_path: Path):
    builtin = tmp_path / "builtin"
    user = tmp_path / "user"
    _write_skill(builtin, "notebook", "notebook", "Built in", "builtin body")
    _write_skill(user, "notebook", "notebook", "User override", "user body")

    manager = SkillManager(skills_dir=builtin)
    manager.skills_dirs = [builtin, user]
    manager.loader.skills_dirs = manager.skills_dirs
    manager.persistence_file = tmp_path / "config" / "skills.json"
    manager.reload()

    skill = manager.loader.get_skill("notebook")

    assert skill is not None
    assert skill.metadata.description == "User override"
    assert skill.body == "user body"


def test_enabled_state_is_written_to_user_config_dir(tmp_path: Path):
    skills_dir = tmp_path / "skills"
    config_dir = tmp_path / "config"
    _write_skill(skills_dir, "writer", "writer", "Writer", "body")

    manager = SkillManager(skills_dir=skills_dir)
    manager.persistence_file = config_dir / "skills.json"
    manager.enable_skill("writer")

    assert (config_dir / "skills.json").exists()
    assert "writer" in (config_dir / "skills.json").read_text(encoding="utf-8")


def test_builtin_skill_names_match_directories_and_exclude_tool_only_guides():
    manager = SkillManager(skills_dir=PROJECT_DIR / "skills")
    skills = manager.loader.list_skills()
    names = {skill.metadata.name for skill in skills}

    assert all(skill.dir.name == skill.metadata.name for skill in skills)
    assert {
        "suzent-automation",
        "suzent-canvas",
        "suzent-devices",
        "suzent-skill-creator",
        "suzent-skill-installer",
    }.issubset(names)
    assert names.isdisjoint(
        {
            "automation",
            "canvas",
            "companion-devices",
            "skill-creator",
            "skill-installer",
            "filesystem-skill",
            "browser-skill",
            "speech",
            "nodes",
        }
    )


def test_social_skill_routes_to_each_channel_reference():
    social_dir = PROJECT_DIR / "skills" / "social"
    skill_body = (social_dir / "SKILL.md").read_text(encoding="utf-8")

    for channel in ("telegram", "slack", "discord", "feishu", "wechat"):
        reference = social_dir / "references" / f"{channel}.md"

        assert f"references/{channel}.md" in skill_body
        assert reference.is_file()

    assert "normal final response is the reply sent to the user" in skill_body
    assert "intermediate progress" in skill_body
    assert "do not use `SocialMessageTool` to deliver or duplicate it" in skill_body


def test_notebook_skill_exposes_optional_okf_profile():
    notebook_dir = PROJECT_DIR / "skills" / "notebook"
    skill_body = (notebook_dir / "SKILL.md").read_text(encoding="utf-8")
    schema = (notebook_dir / "schema_example.md").read_text(encoding="utf-8")

    assert "read `okf.md`" in skill_body
    assert (notebook_dir / "okf.md").is_file()
    assert "OKF-inspired profile" in schema
    assert "okf_version" not in schema


def test_official_skills_are_enabled_by_default(tmp_path: Path, monkeypatch):
    import suzent.skills.manager as manager_module

    official = tmp_path / "official"
    user = tmp_path / "user"
    _write_skill(official, "bundled", "bundled", "Bundled", "body")
    _write_skill(user, "mine", "mine", "Mine", "body")
    monkeypatch.setattr(manager_module, "OFFICIAL_SKILLS_DIR", official)
    monkeypatch.setattr(manager_module, "USER_SKILLS_DIR", user)
    monkeypatch.setattr(manager_module, "LEGACY_USER_SKILLS_DIR", tmp_path / "none")
    monkeypatch.setattr(manager_module, "USER_CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(manager_module, "sync_managed_skills_dirs", lambda: None)
    monkeypatch.setattr(manager_module, "get_external_skill_sources", list)
    monkeypatch.setattr(manager_module, "vault_skills_dir", lambda: None)

    manager = SkillManager()

    assert manager.is_skill_enabled("bundled")
    assert not manager.is_skill_enabled("mine")
    manager.disable_skill("bundled")
    assert not manager.is_skill_enabled("bundled")
