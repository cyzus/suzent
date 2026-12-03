import json
from pathlib import Path

import pytest

import suzent.skills.manager as manager_module
import suzent.skills.models as models_module
from suzent.skills.loader import SkillLoader
from suzent.skills.manager import SkillManager
from suzent.skills.vault import move_local_skills_to_vault


def _write_skill(root: Path, name: str, extra: str = "", body: str = "body") -> Path:
    skill_dir = root / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {name}: does things\n{extra}---\n{body}\n",
        encoding="utf-8",
    )
    return skill_dir


@pytest.fixture
def default_sources(tmp_path: Path, monkeypatch) -> dict[str, Path]:
    dirs = {
        "official": tmp_path / "official",
        "local": tmp_path / "local",
        "vault": tmp_path / "vault" / ".suzent" / "skills",
        "config": tmp_path / "config",
    }
    for path in dirs.values():
        path.mkdir(parents=True)
    monkeypatch.setattr(manager_module, "OFFICIAL_SKILLS_DIR", dirs["official"])
    monkeypatch.setattr(manager_module, "USER_SKILLS_DIR", dirs["local"])
    monkeypatch.setattr(manager_module, "LEGACY_USER_SKILLS_DIR", tmp_path / "none")
    monkeypatch.setattr(manager_module, "USER_CONFIG_DIR", dirs["config"])
    monkeypatch.setattr(manager_module, "sync_managed_skills_dirs", lambda: None)
    monkeypatch.setattr(manager_module, "get_external_skill_sources", list)
    monkeypatch.setattr(manager_module, "_plugin_skill_dirs", list)
    monkeypatch.setattr(manager_module, "vault_skills_dir", lambda: dirs["vault"])
    return dirs


def test_skill_for_another_os_is_unavailable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(models_module, "current_os", lambda: "windows")
    _write_skill(tmp_path, "mac-only", "requires:\n  os: [macOS]\n")

    skill = SkillLoader(tmp_path).get_skill("mac-only")

    assert skill.metadata.description == "mac-only: does things"
    assert skill.unavailable is not None
    assert skill.unavailable.os == ["mac"]


def test_skill_missing_a_program_names_it(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        models_module.shutil, "which", lambda name: "/bin/x" if name == "git" else None
    )
    _write_skill(tmp_path, "mail", "requires: {bins: [git, himalaya]}\n")
    _write_skill(tmp_path, "plain")

    loader = SkillLoader(tmp_path)

    assert loader.get_skill("mail").unavailable.bins == ["himalaya"]
    assert loader.get_skill("plain").unavailable is None


def test_requirements_met_leave_skill_available(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(models_module, "current_os", lambda: "linux")
    monkeypatch.setattr(models_module.shutil, "which", lambda name: f"/bin/{name}")
    _write_skill(tmp_path, "tool", "requires:\n  os: linux\n  bins: [rg]\n")

    skill = SkillLoader(tmp_path).get_skill("tool")

    assert skill.metadata.requires.os == ["linux"]
    assert skill.unavailable is None


def test_local_skills_move_into_the_vault(tmp_path: Path) -> None:
    local = tmp_path / "local"
    vault = tmp_path / "vault"
    _write_skill(local, "new")
    _write_skill(local, "same", body="shared")
    _write_skill(vault, "same", body="shared")
    _write_skill(local, "clash", body="mine")
    _write_skill(vault, "clash", body="theirs")
    (local / "external").mkdir()
    linked = tmp_path / "elsewhere"
    _write_skill(linked, "linked")
    (local / "linked").symlink_to(linked / "linked", target_is_directory=True)

    moved = move_local_skills_to_vault(vault, local)

    assert moved == ["new"]
    assert (vault / "new" / "SKILL.md").is_file()
    assert not (local / "new").exists()
    assert not (local / "same").exists()
    assert "mine" in (local / "clash" / "SKILL.md").read_text(encoding="utf-8")
    assert "theirs" in (vault / "clash" / "SKILL.md").read_text(encoding="utf-8")
    assert (local / "linked").is_symlink()
    assert (local / "external").is_dir()


def test_manager_loads_vault_skills_and_keeps_on_off_choices(
    default_sources: dict[str, Path],
) -> None:
    _write_skill(default_sources["local"], "mine")
    (default_sources["config"] / "skills.json").write_text(
        json.dumps({"enabled": ["user:mine"], "disabled": []}), encoding="utf-8"
    )

    manager = SkillManager()

    skill = manager.loader.get_skill("mine")
    assert skill.dir == default_sources["vault"] / "mine"
    assert skill.id == "user:mine"
    assert manager.is_skill_enabled("mine")
    assert "/mnt/skills/user/mine/SKILL.md" in manager.get_skills_listing()


def test_unavailable_skill_is_never_enabled(
    default_sources: dict[str, Path], monkeypatch
) -> None:
    monkeypatch.setattr(models_module, "current_os", lambda: "linux")
    _write_skill(default_sources["official"], "mac-only", "requires:\n  os: [mac]\n")

    manager = SkillManager()

    assert not manager.is_skill_enabled("mac-only")
    assert "mac-only" not in manager.get_skill_descriptions()


def test_kept_local_skill_wins_on_this_computer(
    default_sources: dict[str, Path],
) -> None:
    _write_skill(default_sources["vault"], "clash", body="theirs")
    _write_skill(default_sources["local"], "clash", body="mine")

    manager = SkillManager()

    assert manager.loader.get_skill("clash").body == "mine"
    assert manager.loader.get_skill("user:clash").body == "theirs"
    assert manager.loader.get_skill("user:local:clash").body == "mine"


def test_instance_follows_the_vault(
    default_sources: dict[str, Path], monkeypatch
) -> None:
    monkeypatch.setattr(SkillManager, "_instance", None)
    first = SkillManager.get_instance()
    assert SkillManager.get_instance() is first

    moved = (
        default_sources["vault"].parent.parent.parent / "other" / ".suzent" / "skills"
    )
    moved.mkdir(parents=True)
    monkeypatch.setattr(manager_module, "vault_skills_dir", lambda: moved)

    assert SkillManager.get_instance() is not first
    assert SkillManager.get_instance().vault_dir == moved


def test_skill_kept_local_keeps_its_earlier_on_choice(
    default_sources: dict[str, Path],
) -> None:
    linked = default_sources["official"].parent / "elsewhere"
    _write_skill(linked, "linked")
    (default_sources["local"] / "linked").symlink_to(
        linked / "linked", target_is_directory=True
    )
    (default_sources["config"] / "skills.json").write_text(
        json.dumps({"enabled": ["user:linked"], "disabled": []}), encoding="utf-8"
    )

    manager = SkillManager()

    assert manager.loader.get_skill("linked").id == "user:local:linked"
    assert manager.is_skill_enabled("linked")
    manager.disable_skill("linked")
    assert not manager.is_skill_enabled("linked")
