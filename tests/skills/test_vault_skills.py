import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import suzent.skills.manager as manager_module
import suzent.skills.models as models_module
from suzent.skills.loader import SkillLoader
from suzent.skills.manager import SkillManager
from suzent.tools.recall import skill_draft_tool
from suzent.tools.recall.skill_draft_tool import SkillDraftTool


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
        "vault": tmp_path / "vault" / "sovereign-brain" / "skills",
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


def test_manager_loads_vault_skills_and_keeps_on_off_choices(
    default_sources: dict[str, Path],
) -> None:
    _write_skill(default_sources["vault"], "shared")
    (default_sources["config"] / "skills.json").write_text(
        json.dumps({"enabled": ["user:shared"], "disabled": []}), encoding="utf-8"
    )

    manager = SkillManager()

    skill = manager.loader.get_skill("shared")
    assert skill.id == "user:shared"
    assert skill.source == "user"
    assert manager.is_skill_enabled("shared")
    assert "/mnt/skills/user/shared/SKILL.md" in manager.get_skills_listing()


def test_local_skills_stay_on_this_computer(
    default_sources: dict[str, Path],
) -> None:
    _write_skill(default_sources["local"], "mine")
    (default_sources["config"] / "skills.json").write_text(
        json.dumps({"enabled": ["user:mine"], "disabled": []}), encoding="utf-8"
    )

    manager = SkillManager()

    skill = manager.loader.get_skill("mine")
    assert skill.dir == default_sources["local"] / "mine"
    assert not (default_sources["vault"] / "mine").exists()
    assert skill.id == "user:local:mine"
    assert skill.source == "local"
    assert manager.is_skill_enabled("mine")
    manager.reload()
    assert manager.is_skill_enabled("mine")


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

    moved = default_sources["config"].parent / "other" / "sovereign-brain" / "skills"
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


@pytest.fixture
def draft(default_sources, monkeypatch):
    """Write a draft the way the tidy-up does, against the test's skill folders."""
    monkeypatch.setattr(
        skill_draft_tool, "vault_skills_dir", lambda: default_sources["vault"]
    )
    manager = SkillManager()
    monkeypatch.setattr(skill_draft_tool, "get_skill_manager", lambda: manager)

    async def _draft(name="gh-releases", **overrides):
        values = {
            "description": "Publish a release with gh. Use when releasing: any repo.",
            "body": "1. Run `gh release create`.",
            "source_page": "2_Wiki/Experience/gh.md",
        } | overrides
        return await SkillDraftTool().forward(None, name, **values)

    _draft.manager = manager
    return _draft


async def test_a_draft_is_a_vault_skill_that_stays_off_until_turned_on(
    draft, default_sources
):
    result = await draft()

    skill = draft.manager.loader.get_skill("gh-releases")
    assert result.success
    assert skill.path.parent.parent == default_sources["vault"]
    assert skill.metadata.draft
    assert "any repo" in skill.metadata.description
    assert "2_Wiki/Experience/gh.md" in skill.body
    assert not draft.manager.is_skill_enabled("gh-releases")
    assert not SkillManager().is_skill_enabled("gh-releases")

    draft.manager.enable_skill("gh-releases")

    assert SkillManager().is_skill_enabled("gh-releases")


@pytest.mark.parametrize("source", ["official", "local", "vault"])
async def test_a_draft_never_replaces_a_skill(draft, default_sources, source):
    skill_dir = _write_skill(default_sources[source], "gh-releases", body="mine")

    result = await draft()

    assert not result.success
    assert "mine" in (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    assert (default_sources["vault"] / "gh-releases").exists() is (source == "vault")


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "../escape"},
        {"name": "Has Spaces"},
        {"description": " "},
        {"body": "---\nname: other\n---\nhi"},
    ],
)
async def test_a_malformed_draft_writes_nothing(draft, default_sources, overrides):
    result = await draft(**overrides)

    assert not result.success
    assert list(default_sources["vault"].iterdir()) == []


async def test_a_description_cannot_add_header_fields(draft):
    await draft(description="Release things\nname: notebook")

    assert draft.manager.loader.get_skill("gh-releases") is not None
    assert draft.manager.loader.get_skill("notebook") is None


@pytest.fixture
def delete_draft(draft, default_sources, monkeypatch):
    from suzent.routes import skill_routes

    monkeypatch.setattr(skill_routes, "get_skill_manager", lambda: draft.manager)
    monkeypatch.setattr(
        skill_routes, "vault_skills_dir", lambda: default_sources["vault"]
    )
    monkeypatch.setattr(skill_routes, "get_history", lambda: None)

    async def _delete(skill_id: str) -> int:
        request = SimpleNamespace(query_params={"id": skill_id})
        return (await skill_routes.delete_skill_draft(request)).status_code

    return _delete


async def test_a_waiting_draft_can_be_deleted(draft, delete_draft, default_sources):
    await draft()

    assert await delete_draft("user:gh-releases") == 200
    assert not (default_sources["vault"] / "gh-releases").exists()
    assert draft.manager.loader.get_skill("gh-releases") is None


async def test_only_a_draft_that_is_off_can_be_deleted(
    draft, delete_draft, default_sources
):
    await draft()
    draft.manager.enable_skill("gh-releases")
    _write_skill(default_sources["vault"], "mine")
    _write_skill(default_sources["local"], "here", extra="draft: true\n")
    draft.manager.reload()

    assert await delete_draft("user:gh-releases") == 409
    assert await delete_draft("user:mine") == 409
    assert await delete_draft("user:local:here") == 404
    assert await delete_draft("nope") == 404
    assert (default_sources["vault"] / "gh-releases" / "SKILL.md").exists()
