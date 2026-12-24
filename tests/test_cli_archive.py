"""Tests for the Linux command-line archive."""

import importlib.util
import subprocess
import sys
import tarfile
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def packer() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "pack_cli_archive", ROOT / "scripts" / "pack_cli_archive.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_archive_name_stays_out_of_the_reused_and_npm_assets(packer) -> None:
    name = packer.archive_name("1.2.3", "x86_64")

    assert name == "Suzent-CLI-1.2.3-linux-x64"
    # build-desktop.yml copies `suzent-*` files from the previous release.
    assert not name.startswith("suzent-")
    assert packer.archive_name("1.2.3", "aarch64") == "Suzent-CLI-1.2.3-linux-arm64"


@pytest.mark.skipif(sys.platform == "win32", reason="the launcher is a shell script")
def test_unpacked_command_runs_the_bundled_python(packer, tmp_path: Path) -> None:
    python = tmp_path / "build" / "runtime" / "python" / "bin" / "python3"
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\necho "$0 $*"\n')
    python.chmod(0o755)
    resources = tmp_path / "build" / "suzent"
    resources.mkdir()
    (resources / "bundle.json").write_text("{}")
    layout = {
        **packer.LAYOUT,
        "runtime": tmp_path / "build" / "runtime",
        "suzent": resources,
    }

    target = packer.pack("Suzent-CLI-1-linux-x64", tmp_path / "out", layout)

    with tarfile.open(target) as archive:
        members = archive.getmembers()
        archive.extractall(tmp_path / "unpacked", filter="data")
    assert {m.name.split("/")[0] for m in members} == {"Suzent-CLI-1-linux-x64"}
    assert {(m.uid, m.uname) for m in members} == {(0, "root")}
    root = tmp_path / "unpacked" / "Suzent-CLI-1-linux-x64"
    assert (root / "suzent" / "bundle.json").is_file()
    assert (root / "LICENSE").is_file()
    out = subprocess.run(
        [root / "bin" / "suzent", "run", "--help"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out.strip().endswith("runtime/python/bin/python3 -m suzent.cli run --help")


def test_packing_without_a_built_runtime_says_what_to_run(packer, tmp_path) -> None:
    layout = {**packer.LAYOUT, "runtime": tmp_path / "missing"}

    with pytest.raises(SystemExit, match="build_desktop_runtime"):
        packer.pack("x", tmp_path, layout)
