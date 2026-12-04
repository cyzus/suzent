from pathlib import Path

import yaml

from suzent.config.shared import (
    MOVED_SUFFIX,
    shared_config_file,
    vault_dir,
)


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


def _read(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_vault_location_comes_from_local_yaml(tmp_path: Path) -> None:
    config = tmp_path / "config"
    _write(config / "local.yaml", {"notebook_dir": str(tmp_path / "Vault")})
    assert vault_dir(config) == tmp_path / "Vault"

    _write(
        config / "local.yaml",
        {"sandbox_volumes": [f"{tmp_path / 'Mounted'}:/mnt/notebook"]},
    )
    assert vault_dir(config) == tmp_path / "Mounted"


def test_without_a_vault_folder_settings_stay_local(tmp_path: Path) -> None:
    config = tmp_path / "config"
    _write(config / "local.yaml", {"notebook_dir": str(tmp_path / "missing")})

    assert shared_config_file("config.yaml", config) == config / "config.yaml"


def test_settings_move_into_the_vault_and_keep_computer_keys_local(
    tmp_path: Path,
) -> None:
    config = tmp_path / "config"
    vault = tmp_path / "Vault"
    vault.mkdir()
    _write(config / "local.yaml", {"notebook_dir": str(vault)})
    _write(
        config / "default.yaml",
        {"DEFAULT_TOOLS": ["ReadFileTool"], "sandbox_volumes": ["/data:/mnt/data"]},
    )

    path = shared_config_file("default.yaml", config)

    assert path == vault / "sovereign-brain" / "config" / "default.yaml"
    assert _read(path) == {"DEFAULT_TOOLS": ["ReadFileTool"]}
    assert _read(config / "local.yaml")["sandbox_volumes"] == ["/data:/mnt/data"]
    assert not (config / "default.yaml").exists()
    assert (config / ("default.yaml" + MOVED_SUFFIX)).is_file()


def test_joining_computer_keeps_the_vault_values_and_adds_its_own(
    tmp_path: Path,
) -> None:
    config = tmp_path / "config"
    vault = tmp_path / "Vault"
    _write(config / "local.yaml", {"notebook_dir": str(vault)})
    _write(
        vault / "sovereign-brain" / "config" / "config.yaml",
        {"user_preferences": {"model": "shared/model"}},
    )
    _write(
        config / "config.yaml",
        {
            "user_preferences": {"model": "mine/model", "thinking": "high"},
            "config_blobs": {"_PROVIDER_CONFIG_mine": "{}"},
        },
    )

    path = shared_config_file("config.yaml", config)

    assert _read(path) == {
        "user_preferences": {"model": "shared/model", "thinking": "high"},
        "config_blobs": {"_PROVIDER_CONFIG_mine": "{}"},
    }
    assert shared_config_file("config.yaml", config) == path


def test_custom_providers_move_into_the_vault(tmp_path: Path) -> None:
    config = tmp_path / "config"
    vault = tmp_path / "Vault"
    vault.mkdir()
    _write(config / "local.yaml", {"notebook_dir": str(vault)})
    (config / "providers.user.json").write_text('{"providers": []}', encoding="utf-8")

    path = shared_config_file("providers.user.json", config)

    assert path.read_text(encoding="utf-8") == '{"providers": []}'
    assert not (config / "providers.user.json").exists()


def test_default_vault_is_beside_the_config_folder(tmp_path: Path) -> None:
    config = tmp_path / "data" / "config"
    config.mkdir(parents=True)
    (tmp_path / "data" / "notebook").mkdir()

    assert shared_config_file("default.yaml", config) == (
        tmp_path / "data" / "notebook" / "sovereign-brain" / "config" / "default.yaml"
    )


def test_computer_specific_preferences_stay_local(tmp_path: Path) -> None:
    config = tmp_path / "config"
    vault = tmp_path / "Vault"
    vault.mkdir()
    _write(config / "local.yaml", {"notebook_dir": str(vault)})
    _write(
        config / "config.yaml",
        {"user_preferences": {"model": "a/b", "sandbox_volumes": ["/x:/mnt/x"]}},
    )

    path = shared_config_file("config.yaml", config)

    assert _read(path) == {"user_preferences": {"model": "a/b"}}
    assert _read(config / "local.yaml")["user_preferences"] == {
        "sandbox_volumes": ["/x:/mnt/x"]
    }
