"""Find a ``git`` command the tidy-up agent's shell can run.

The desktop installers ship a portable git (dugite-native, the build GitHub
Desktop uses) next to the bundled Python, at ``runtime/git``. It is preferred
over the computer's own git, so every computer runs the same version and a Mac
without developer tools never shows the "install command line developer tools"
dialog that ``/usr/bin/git`` opens there.

The bundled git is only put on the PATH of the shells that ask for it (see
``git_env``). Setting ``GIT_EXEC_PATH`` for the whole app would break the
user's own git wherever it ran first.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from suzent.logger import get_logger

logger = get_logger(__name__)

BUNDLED_GIT_ENV = "SUZENT_GIT_DIR"


def bundled_git_dir() -> Path | None:
    """The git shipped with the installer: ``runtime/git`` beside ``runtime/python``."""
    override = os.environ.get(BUNDLED_GIT_ENV, "").strip()
    root = Path(override) if override else Path(sys.base_prefix).parent / "git"
    return root if _git_binary(root).is_file() else None


def _git_binary(root: Path) -> Path:
    if sys.platform == "win32":
        return root / "cmd" / "git.exe"
    return root / "bin" / "git"


def _bundled_env(root: Path) -> dict[str, str]:
    """What dugite sets to run its git from wherever it was unpacked."""
    path = os.environ.get("PATH", "")
    if sys.platform == "win32":
        bins = [root / "cmd", root / "mingw64" / "bin", root / "usr" / "bin"]
        env = {"GIT_EXEC_PATH": str(root / "mingw64" / "libexec" / "git-core")}
    else:
        bins = [root / "bin"]
        env = {
            "GIT_EXEC_PATH": str(root / "libexec" / "git-core"),
            "GIT_TEMPLATE_DIR": str(root / "share" / "git-core" / "templates"),
            # The bundled gitconfig, not the system's /etc/gitconfig.
            "GIT_CONFIG_SYSTEM": str(root / "etc" / "gitconfig"),
        }
    if sys.platform.startswith("linux"):
        env["PREFIX"] = str(root)
        env["GIT_SSL_CAINFO"] = str(root / "ssl" / "cacert.pem")
    env["PATH"] = os.pathsep.join([*(str(b) for b in bins), path] if path else bins)
    return env


@lru_cache(maxsize=1)
def _system_git_usable() -> bool:
    git = shutil.which("git")
    if git is None:
        return False
    if sys.platform != "darwin" or Path(git).resolve() != Path("/usr/bin/git"):
        return True
    # /usr/bin/git on a Mac is a stub that opens an install dialog unless the
    # command line developer tools are there.
    try:
        found = subprocess.run(
            ["xcode-select", "-p"], capture_output=True, timeout=5, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return found.returncode == 0


def git_env() -> dict[str, str] | None:
    """Environment a shell needs to run ``git``: {} for the computer's own git,
    the bundled git's paths, or None when there is no git to run."""
    root = bundled_git_dir()
    if root is not None:
        return _bundled_env(root)
    if _system_git_usable():
        return {}
    return None


def git_binary() -> str:
    """The git to run: the bundled one's full path, else ``git`` from the PATH."""
    root = bundled_git_dir()
    return str(_git_binary(root)) if root else "git"


def run_git(
    *args: str,
    cwd: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """Run git with the same choice ``git_env`` makes, never waiting on a prompt.

    *extra_env* is laid over the process environment after the git paths, for
    ``GIT_DIR`` and credentials.
    """
    env = git_env()
    if env is None:
        raise FileNotFoundError("git")
    return subprocess.run(
        [git_binary(), *args],
        cwd=cwd,
        env={**os.environ, **env, "GIT_TERMINAL_PROMPT": "0", **(extra_env or {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )


def main() -> None:
    """``python -m suzent.memory.git_command``: prove the git a build ships works."""
    import tempfile

    root = bundled_git_dir()
    print(f"bundled git: {root or 'none'}")
    if root is None and "--require-bundled" in sys.argv[1:]:
        raise SystemExit("No bundled git beside this Python")
    version = run_git("--version")
    print(version.stdout.strip() or version.stderr.strip())
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for args in (
            ("init", "-q"),
            (
                "-c",
                "user.name=Suzent",
                "-c",
                "user.email=suzent@localhost",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "check",
            ),
            ("log", "--oneline"),
        ):
            done = run_git(*args, cwd=work)
            if done.returncode != 0:
                raise SystemExit(f"git {' '.join(args)} failed: {done.stderr}")
        print(done.stdout.strip())
    if version.returncode != 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
