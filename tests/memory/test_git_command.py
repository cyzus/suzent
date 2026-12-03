import os
import shutil
import sys
from pathlib import Path

import pytest

from suzent.memory import git_command


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch):
    git_command._system_git_usable.cache_clear()
    monkeypatch.delenv(git_command.BUNDLED_GIT_ENV, raising=False)
    yield
    git_command._system_git_usable.cache_clear()


def _fake_bundle(root: Path) -> Path:
    binary = git_command._git_binary(root)
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    return root


def test_bundled_git_is_preferred_and_only_on_the_shell_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    root = _fake_bundle(tmp_path / "git")
    monkeypatch.setenv(git_command.BUNDLED_GIT_ENV, str(root))
    monkeypatch.setenv("PATH", "/usr/bin")

    env = git_command.git_env()

    assert env is not None
    first = env["PATH"].split(os.pathsep)[0]
    assert Path(first) == git_command._git_binary(root).parent
    assert env["PATH"].endswith("/usr/bin")
    assert "git-core" in env["GIT_EXEC_PATH"]
    # Nothing leaks into the app's own environment.
    assert os.environ["PATH"] == "/usr/bin"
    assert os.environ.get("GIT_EXEC_PATH") != env["GIT_EXEC_PATH"]


def test_bundle_sits_beside_the_bundled_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _fake_bundle(tmp_path / "runtime" / "git")
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "runtime" / "python"))

    assert git_command.bundled_git_dir() == tmp_path / "runtime" / "git"


def test_falls_back_to_the_computers_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "python"))
    monkeypatch.setattr(git_command.shutil, "which", lambda name: "/opt/bin/git")

    assert git_command.git_env() == {}


def test_no_git_at_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "python"))
    monkeypatch.setattr(git_command.shutil, "which", lambda name: None)

    assert git_command.git_env() is None


def test_mac_stub_without_developer_tools_is_not_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "python"))
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(git_command.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(
        git_command.Path, "resolve", lambda self, strict=False: Path(str(self))
    )

    class Missing:
        returncode = 2

    monkeypatch.setattr(git_command.subprocess, "run", lambda *a, **k: Missing())

    assert git_command.git_env() is None


@pytest.mark.skipif(shutil.which("git") is None, reason="needs the git command")
def test_self_check_commits_with_the_chosen_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "python"))

    git_command.main()

    out = capsys.readouterr().out
    assert "bundled git: none" in out
    assert "check" in out
