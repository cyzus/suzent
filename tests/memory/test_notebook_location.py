"""Picking a notebook folder and bringing this computer's memory along."""

from pathlib import Path

import pytest

from suzent.memory import notebook_location, sync_conflicts
from suzent.memory.notebook_location import (
    FolderKind,
    LocationError,
    MergeMode,
    detect_provider,
    inspect_folder,
    list_devices,
    merge_into,
)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _this_computer(monkeypatch):
    monkeypatch.setattr(sync_conflicts, "device_name", lambda: "DESKTOP-ONE")
    monkeypatch.setattr(notebook_location, "device_name", lambda: "DESKTOP-ONE")


@pytest.fixture
def current(tmp_path):
    vault = tmp_path / "current"
    _write(vault / "sovereign-brain" / "MEMORY.md", "- [[tea]]\n")
    _write(vault / "2_Wiki" / "tea.md", "black, no milk\n")
    _write(
        vault / ".state" / "devices" / "DESKTOP-ONE" / "logs" / "2026-12-01.md", "- a\n"
    )
    return vault


def test_an_empty_or_missing_folder_is_empty(tmp_path, current):
    (tmp_path / "empty").mkdir()

    assert inspect_folder(tmp_path / "empty", current).kind is FolderKind.EMPTY
    assert inspect_folder(tmp_path / "new", current).kind is FolderKind.EMPTY


def test_a_suzent_notebook_names_the_computer_that_last_tidied_it(tmp_path, current):
    other = tmp_path / "other"
    _write(other / "Suzent" / "MEMORY.md", "map\n")
    _write(
        other / ".state" / "devices" / "LAPTOP-TWO" / "dream_state.json",
        '{"tidied_at": "2026-11-30T03:05:00+00:00"}',
    )

    found = inspect_folder(other, current)

    assert found.kind is FolderKind.SUZENT
    assert found.last_device == "LAPTOP-TWO"


def test_obsidian_and_other_folders(tmp_path, current):
    _write(tmp_path / "vault" / ".obsidian" / "app.json", "{}")
    _write(tmp_path / "vault" / "note.md", "mine\n")
    _write(tmp_path / "docs" / "report.md", "x\n")

    obsidian = inspect_folder(tmp_path / "vault", current)

    assert obsidian.kind is FolderKind.OBSIDIAN
    assert obsidian.pages == 1
    assert inspect_folder(tmp_path / "docs", current).kind is FolderKind.OTHER


def test_nesting_is_refused(current):
    with pytest.raises(LocationError) as raised:
        inspect_folder(current / "2_Wiki", current)
    assert raised.value.code == "nested"
    with pytest.raises(LocationError):
        inspect_folder(current.parent, current)


def test_the_current_folder_is_recognised(current):
    assert inspect_folder(current, current).kind is FolderKind.CURRENT


def test_merge_copies_skips_and_never_overwrites(tmp_path, current):
    target = tmp_path / "shared"
    _write(target / "2_Wiki" / "tea.md", "green tea\n")
    _write(target / "sovereign-brain" / "MEMORY.md", "- [[tea]]\n")
    _write(target / "my-own-note.md", "untouched\n")
    _write(current / "log.md", "## a\n## b\n")
    _write(target / "log.md", "## a\n## c\n")

    report = merge_into(current, target, MergeMode.MERGE)

    assert (target / "2_Wiki" / "tea.md").read_text(encoding="utf-8") == "green tea\n"
    [copy] = report.conflict_copies
    assert copy == "2_Wiki/tea (DESKTOP-ONE conflicted copy " + copy.split("copy ")[1]
    copy_path = target / copy
    assert copy_path.read_text(encoding="utf-8") == "black, no milk\n"
    # The dream will find it as a copy of tea.md.
    assert (
        sync_conflicts.conflict_original(copy_path, set())
        == target / "2_Wiki" / "tea.md"
    )
    assert report.unchanged == 1
    assert (target / "log.md").read_text(encoding="utf-8") == "## a\n## c\n## b\n"
    assert (target / "my-own-note.md").read_text(encoding="utf-8") == "untouched\n"
    assert (
        target / ".state" / "devices" / "DESKTOP-ONE" / "logs" / "2026-12-01.md"
    ).is_file()


def test_use_theirs_copies_nothing(tmp_path, current):
    target = tmp_path / "shared"
    _write(target / "sovereign-brain" / "MEMORY.md", "theirs\n")

    report = merge_into(current, target, MergeMode.USE_THEIRS)

    assert report.copied == 0
    assert not (target / "2_Wiki").exists()


def test_other_tools_folders_stay_behind(tmp_path, current):
    _write(current / ".obsidian" / "workspace.json", "{}")

    merge_into(current, tmp_path / "new", MergeMode.MERGE)

    assert not (tmp_path / "new" / ".obsidian").exists()


def test_devices_list_puts_this_computer_first(current):
    _write(
        current / ".state" / "devices" / "LAPTOP-TWO" / "dream_state.json",
        '{"tidied_at": "2026-11-30T03:05:00+00:00"}',
    )

    devices = list_devices(current)

    assert [(d.name, d.this_device) for d in devices] == [
        ("DESKTOP-ONE", True),
        ("LAPTOP-TWO", False),
    ]
    assert devices[0].last_log == "2026-12-01"
    assert devices[1].tidied_at == "2026-11-30T03:05:00+00:00"


@pytest.mark.parametrize(
    ("path", "provider"),
    [
        ("/Users/s/Library/Mobile Documents/com~apple~CloudDocs/Notes", "icloud"),
        ("/home/s/Dropbox/vault", "dropbox"),
        ("/c/Users/s/OneDrive - Contoso/vault", "onedrive"),
        ("/home/s/Nutstore Files/vault", "nutstore"),
        ("/home/s/notes", None),
    ],
)
def test_sync_services_are_told_from_the_path(path, provider, monkeypatch):
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(var, raising=False)

    assert detect_provider(Path(path)) == provider


def test_syncthing_is_found_by_its_marker(tmp_path):
    (tmp_path / ".stfolder").mkdir()

    assert detect_provider(tmp_path / "vault") == "syncthing"


async def test_switching_moves_the_default_aside_and_points_config_at_the_new_folder(
    tmp_path, monkeypatch
):
    import yaml

    from suzent import config as config_module
    from suzent.config import CONFIG
    from suzent.core import user_config
    from suzent.memory import lifecycle

    data_dir = tmp_path / "data"
    default = data_dir / "notebook"
    _write(default / "2_Wiki" / "tea.md", "black\n")
    local_yaml = tmp_path / "local.yaml"
    local_yaml.write_text(yaml.safe_dump({"theme": "dark"}), encoding="utf-8")
    target = tmp_path / "OneDrive" / "Notebook"
    calls = []

    async def _stop():
        calls.append("stop")

    async def _start():
        calls.append("start")
        return True

    async def _no_reindex():
        return None

    monkeypatch.setattr(config_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(lifecycle, "resolve_notebook_dir", lambda: str(default))
    monkeypatch.setattr(lifecycle, "shutdown_memory_system", _stop)
    monkeypatch.setattr(lifecycle, "init_memory_system", _start)
    monkeypatch.setattr(notebook_location, "_rebuild_index", _no_reindex)
    monkeypatch.setattr(user_config, "get_local_config_path", lambda: local_yaml)
    monkeypatch.setattr(CONFIG, "notebook_dir", str(default))
    monkeypatch.setattr(
        CONFIG, "sandbox_volumes", ["/old/vault:/mnt/notebook", "/data:/mnt/data"]
    )

    report = await notebook_location.switch_notebook(target, MergeMode.MERGE)

    assert calls == ["stop", "start"]
    assert (target / "2_Wiki" / "tea.md").read_text(encoding="utf-8") == "black\n"
    assert not default.exists()
    assert (Path(report.backup) / "2_Wiki" / "tea.md").is_file()
    saved = yaml.safe_load(local_yaml.read_text(encoding="utf-8"))
    assert saved == {
        "theme": "dark",
        "notebook_dir": str(target.resolve()),
        "sandbox_volumes": ["/data:/mnt/data"],
    }
    assert CONFIG.notebook_dir == str(target.resolve())


async def test_a_failed_config_write_leaves_the_default_notebook_in_place(
    tmp_path, monkeypatch
):
    from suzent import config as config_module
    from suzent.memory import lifecycle

    data_dir = tmp_path / "data"
    default = data_dir / "notebook"
    _write(default / "2_Wiki" / "tea.md", "black\n")

    async def _noop():
        return True

    def _fail(_target):
        raise OSError("disk full")

    monkeypatch.setattr(config_module, "DATA_DIR", data_dir)
    monkeypatch.setattr(lifecycle, "resolve_notebook_dir", lambda: str(default))
    monkeypatch.setattr(lifecycle, "shutdown_memory_system", _noop)
    monkeypatch.setattr(lifecycle, "init_memory_system", _noop)
    monkeypatch.setattr(notebook_location, "_persist_location", _fail)

    with pytest.raises(OSError):
        await notebook_location.switch_notebook(tmp_path / "new", MergeMode.MERGE)

    assert (default / "2_Wiki" / "tea.md").read_text(encoding="utf-8") == "black\n"
    assert not (data_dir / "notebook-backups").exists()
