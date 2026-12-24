"""Build the self-contained runtime the desktop installers ship.

Produces, for the platform this runs on:

    apps/desktop/resources/runtime/python/   relocatable CPython 3.12 (python-build-standalone,
                                             what uv installs) with Suzent and its locked
                                             dependencies installed, bytecode precompiled
    apps/desktop/resources/runtime/git/      portable git (dugite-native) for the memory
                                             tidy-up's shell; see suzent/memory/git_command.py
    apps/desktop/resources/suzent/           tracked config/, skills/, plugins/ and
                                             extensions/browser/, plus bundle.json

electron-builder copies both next to the app (see apps/desktop/electron-builder.yml),
and the Electron shell runs `runtime/python -m suzent.server` with
SUZENT_PROJECT_DIR pointing at `suzent/`. Nothing is cloned or synced on the
user's machine.

Usage:
    python scripts/build_desktop_runtime.py              # full build
    python scripts/build_desktop_runtime.py --resources-only
    python scripts/build_desktop_runtime.py --extras social,camera
    python scripts/build_desktop_runtime.py --git-only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "apps" / "desktop" / "resources"
PYTHON_VERSION = "3.12"
# Built-in plugins' extras: an installed app has no uv.lock to resolve them
# against later, so they ship with the runtime, as in the MSIX package.
DEFAULT_EXTRAS = ("social", "camera", "wake", "security-key")
RESOURCE_PATHS = ("config", "skills", "plugins", "extensions/browser")
# Never imported by Suzent; tkinter also drags in Tcl/Tk.
STRIP = (
    "tcl",
    "Lib/tkinter",
    "Lib/idlelib",
    "Lib/turtledemo",
    "Lib/test",
    "Lib/unittest/test",
    "Lib/lib2to3/tests",
    "DLLs/_tkinter.pyd",
    "DLLs/tcl86t.dll",
    "DLLs/tk86t.dll",
    "lib/tcl8.6",
    "lib/tk8.6",
    "lib/itcl4.2.4",
    "lib/thread2.8.9",
    f"lib/python{PYTHON_VERSION}/tkinter",
    f"lib/python{PYTHON_VERSION}/idlelib",
    f"lib/python{PYTHON_VERSION}/turtledemo",
    f"lib/python{PYTHON_VERSION}/test",
    f"lib/python{PYTHON_VERSION}/unittest/test",
    f"lib/python{PYTHON_VERSION}/lib2to3/tests",
    f"lib/python{PYTHON_VERSION}/lib-dynload/_tkinter.cpython-312-darwin.so",
    f"lib/python{PYTHON_VERSION}/lib-dynload/_tkinter.cpython-312-x86_64-linux-gnu.so",
    f"lib/python{PYTHON_VERSION}/lib-dynload/_tkinter.cpython-312-aarch64-linux-gnu.so",
)


# Portable git from dugite-native, the build GitHub Desktop ships. URLs and
# sha256 sums are copied from the dugite npm package's script/embedded-git.json
# (dugite 3.3.3); bump them together.
GIT_VERSION = "v2.56.1"
GIT_BUILD = "238326e"
GIT_ARCHIVES = {
    ("win32", "x64"): (
        "windows-x64",
        "e9fa2c78952aa2c2154c26dbd4999f93269896e9fc902fa9fe840412d4ffdb04",
    ),
    ("win32", "arm64"): (
        "windows-arm64",
        "c30eef9fc273f4f56f795b4be713726f8a2fd35832633f4e4b9f51a6f0cf8198",
    ),
    ("darwin", "x64"): (
        "macOS-x64",
        "3fdb0c2f102fe0273d64b5d5fb77315c19f2b4648a154593723cb9ed98f2bc7d",
    ),
    ("darwin", "arm64"): (
        "macOS-arm64",
        "a882ec6882416b57d212a22bac845ae27944f96cf73453a864f6a12c17863a79",
    ),
    ("linux", "x64"): (
        "ubuntu-x64",
        "e5bc3e8e80b57a5bcd8da18d59b23f5b39533d19019ac1d50b0bd34f051d111d",
    ),
    ("linux", "arm64"): (
        "ubuntu-arm64",
        "8626f036e1235f5b209d8331c368d85a9790988fb21a443e5f61662a178abcb6",
    ),
}


# uv picks wheels for the machine it runs on, so a recent build runner would ship
# some that do not load on older distributions. This covers RHEL 8, Debian 10
# and Ubuntu 20.04 onwards.
LINUX_WHEELS = "manylinux_2_28"

# Every installed file costs a Windows Defender scan at install and first start,
# so pure-Python packages (tens of thousands of files) ship as one zip that
# zipimport reads. Only packages whose files are all code qualify: anything
# reading a data file next to its __file__ would break inside a zip.
PACKED_ZIP = "pure-packages.zip"
CODE_SUFFIXES = {".py", ".pyc", ".pyi"}
# Pure packages whose only non-code files are docs nobody opens at runtime.
PACK_DESPITE_DOCS = {"anthropic", "openai"}
# Our own package ships data files and stays unpacked for readable tracebacks.
NEVER_PACK = {"suzent", "pip", "setuptools", "_distutils_hack"}


def run(*args: str | Path, capture: bool = False) -> str:
    print("+", " ".join(str(a) for a in args), flush=True)
    result = subprocess.run(
        [str(a) for a in args],
        cwd=ROOT,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else ""


def python_in(runtime: Path) -> Path:
    if sys.platform == "win32":
        return runtime / "python.exe"
    return runtime / "bin" / "python3"


def managed_python_root() -> Path:
    """The uv-managed python-build-standalone install, as a directory to copy."""
    run("uv", "python", "install", PYTHON_VERSION)
    executable = Path(
        run("uv", "python", "find", PYTHON_VERSION, "--managed-python", capture=True)
    ).resolve()
    # python.exe sits at the root on Windows; bin/python3.x elsewhere.
    return executable.parent if sys.platform == "win32" else executable.parent.parent


def copy_runtime(target: Path) -> Path:
    source = managed_python_root()
    print(f"Copying CPython from {source}")
    # Install into a copy: never into uv's own managed interpreter.
    shutil.copytree(source, target, symlinks=True)
    marker = target / "lib" / f"python{PYTHON_VERSION}" / "EXTERNALLY-MANAGED"
    marker.unlink(missing_ok=True)
    (target / "Lib" / "EXTERNALLY-MANAGED").unlink(missing_ok=True)
    return python_in(target)


def wheel_platform() -> list[str]:
    """uv's option for the wheels to install; empty means this machine's own."""
    if not sys.platform.startswith("linux"):
        return []
    machine = platform.machine().lower()
    arch = "aarch64" if machine in ("arm64", "aarch64") else "x86_64"
    return ["--python-platform", f"{arch}-{LINUX_WHEELS}"]


def install_suzent(python: Path, extras: tuple[str, ...]) -> None:
    requirements = OUT / "requirements.txt"
    args = ["uv", "export", "--frozen", "--no-dev", "--no-editable", "--no-hashes"]
    args += ["--no-emit-project", "-o", str(requirements)]
    for extra in extras:
        args += ["--extra", extra]
    run(*args)
    install = ["uv", "pip", "install", "--python", python, *wheel_platform()]
    run(*install, "-r", requirements)
    run("uv", "pip", "install", "--python", python, "--no-deps", ".")
    requirements.unlink()


def strip(runtime: Path) -> None:
    for relative in STRIP:
        path = runtime / relative
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
        else:
            continue
        print(f"removed {relative}")
    for helper in (runtime / "DLLs").glob("_test*.pyd"):
        helper.unlink()
    for cache in runtime.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)


def precompile(python: Path, runtime: Path) -> None:
    # The install dir may be read-only (macOS app bundle, Store package), so
    # every .pyc must exist up front. Unchecked hashes keep them valid after
    # an installer resets file times, which would otherwise make Python
    # recompile every module in memory on each start. -f rewrites the
    # timestamp .pyc files the build's own Python runs already left: compileall
    # keeps any it finds current, and once an installer resets file times
    # Python rewrites them inside the signed app, which breaks its macOS seal.
    # A few third-party files are Python 2 and fail to compile; that is expected.
    subprocess.run(
        [
            str(python),
            "-m",
            "compileall",
            "-q",
            "-f",
            "-j",
            "0",
            "--invalidation-mode",
            "unchecked-hash",
            str(runtime),
        ],
        cwd=ROOT,
        check=False,
        stdout=subprocess.DEVNULL,
    )


def site_packages(python: Path) -> Path:
    code = "import sysconfig; print(sysconfig.get_paths()['purelib'])"
    return Path(run(python, "-c", code, capture=True))


def strip_site(site: Path) -> None:
    """Drop what no import ever reads: packages' own test suites and type stubs."""
    removed = 0
    for tests in [p for p in site.glob("*/**/tests") if p.is_dir()]:
        if tests.parts[len(site.parts)] in NEVER_PACK or not tests.exists():
            continue
        removed += sum(1 for f in tests.rglob("*") if f.is_file())
        shutil.rmtree(tests)
    for stub in site.rglob("*.pyi"):
        stub.unlink()
        removed += 1
    print(f"Removed {removed} test and stub files")


def packable(package: Path) -> bool:
    if package.name in NEVER_PACK or not package.name.isidentifier():
        return False
    if not (package / "__init__.py").is_file() and not any(
        child.is_dir() and (child / "__init__.py").is_file()
        for child in package.iterdir()
    ):
        # Neither a package nor a namespace holding packages (e.g. ``google``).
        return False
    for path in package.rglob("*"):
        if path.is_symlink():
            return False
        if not path.is_file() or path.name == "py.typed":
            continue
        if path.suffix not in CODE_SUFFIXES and package.name not in PACK_DESPITE_DOCS:
            return False
        if path.suffix in {".so", ".pyd", ".dll", ".dylib"}:
            return False
    return True


def pack_pure_packages(site: Path) -> None:
    """Move pure-Python packages into one zip on sys.path (via a .pth file).

    zipimport only looks for bytecode beside the source (``mod.pyc``), not in
    ``__pycache__``, so each precompiled file is stored next to its ``.py``,
    and finds namespace subpackages only by an explicit directory entry.
    """
    packages = sorted(p for p in site.iterdir() if p.is_dir() and packable(p))
    tag = "cpython-" + PYTHON_VERSION.replace(".", "")
    files = 0
    with zipfile.ZipFile(site / PACKED_ZIP, "w", zipfile.ZIP_STORED) as archive:
        for package in packages:
            archive.writestr(package.name + "/", b"")
            for path in sorted(package.rglob("*")):
                if "__pycache__" in path.parts:
                    continue
                relative = path.relative_to(site).as_posix()
                if path.is_dir():
                    # zipimport finds namespace subpackages by their directory entry.
                    archive.writestr(relative + "/", b"")
                    continue
                archive.write(path, relative)
                files += 1
                if path.suffix == ".py":
                    compiled = path.parent / "__pycache__" / f"{path.stem}.{tag}.pyc"
                    if compiled.is_file():
                        archive.write(compiled, relative[:-3] + ".pyc")
            shutil.rmtree(package)
    (site / "pure-packages.pth").write_text(PACKED_ZIP + "\n", encoding="utf-8")
    print(
        f"Packed {len(packages)} pure-Python packages ({files} files) into {PACKED_ZIP}"
    )


def git_archive() -> tuple[str, str]:
    system = "win32" if sys.platform == "win32" else sys.platform
    if system.startswith("linux"):
        system = "linux"
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    try:
        name, checksum = GIT_ARCHIVES[(system, arch)]
    except KeyError:
        raise SystemExit(f"No bundled git for {system}/{arch}") from None
    filename = f"dugite-native-{GIT_VERSION}-{GIT_BUILD}-{name}.tar.gz"
    url = f"https://github.com/desktop/dugite-native/releases/download/{GIT_VERSION}/{filename}"
    return url, checksum


def fetch_git(target: Path) -> None:
    """Download the pinned dugite-native build, check its sha256, unpack it."""
    url, checksum = git_archive()
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "git.tar.gz"
        print(f"Downloading {url}", flush=True)
        with urllib.request.urlopen(url, timeout=120) as response:
            archive.write_bytes(response.read())
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != checksum:
            raise SystemExit(f"git archive sha256 {digest} != pinned {checksum}")
        with tarfile.open(archive) as tar:
            # The archive's own symlinks (bin/git -> ../libexec) point inside it.
            tar.extractall(target, filter="tar")
    print(f"Git {GIT_VERSION}: {size_of(target) / 1_048_576:.0f} MB at {target}")


def verify_git(python: Path) -> None:
    """The bundled Python finds the bundled git and can commit with it."""
    env = {**os.environ, "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run(
        [str(python), "-m", "suzent.memory.git_command", "--require-bundled"],
        cwd=OUT,
        env=env,
        check=True,
    )


def verify(python: Path) -> None:
    env = {**os.environ, "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    code = (
        "import suzent.server, lancedb, litellm, pydantic_ai, playwright, anthropic, openai; "
        f"assert {PACKED_ZIP!r} in anthropic.__file__, 'pure packages must load from the zip'; "
        "from suzent.version import get_backend_version, get_backend_source_root; "
        "assert get_backend_source_root() is None, 'runtime must not point at a checkout'; "
        "print('suzent', get_backend_version())"
    )
    subprocess.run([str(python), "-c", code], cwd=OUT, env=env, check=True)


def copy_resources(target: Path, version: str) -> None:
    files = run("git", "ls-files", *RESOURCE_PATHS, capture=True).splitlines()
    for relative in files:
        source = ROOT / relative
        if not source.is_file():
            continue
        dest = target / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    (target / "bundle.json").write_text(
        json.dumps({"version": version, "python": PYTHON_VERSION}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Copied {len(files)} resource files to {target}")


def project_version() -> str:
    import tomllib

    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def size_of(path: Path) -> int:
    return sum(
        p.stat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink()
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--extras",
        default=",".join(DEFAULT_EXTRAS),
        help="comma-separated pyproject extras to bundle",
    )
    parser.add_argument(
        "--git-only",
        action="store_true",
        help="only fetch the bundled git into an existing runtime",
    )
    parser.add_argument(
        "--resources-only",
        action="store_true",
        help="only copy the resource files (no Python runtime)",
    )
    args = parser.parse_args()
    version = project_version()
    extras = tuple(e for e in (x.strip() for x in args.extras.split(",")) if e)

    if args.git_only:
        fetch_git(OUT / "runtime" / "git")
        return

    resources = OUT / "suzent"
    if resources.exists():
        shutil.rmtree(resources)
    copy_resources(resources, version)
    if args.resources_only:
        return

    runtime = OUT / "runtime" / "python"
    if runtime.parent.exists():
        shutil.rmtree(runtime.parent)
    runtime.parent.mkdir(parents=True)
    python = copy_runtime(runtime)
    # `suzent web` serves src/suzent/webui/, which the wheel ships when present.
    if (ROOT / "frontend" / "dist" / "index.html").is_file():
        run(sys.executable, "scripts/build_webui.py", "--no-build")
    install_suzent(python, extras)
    strip(runtime)
    strip_site(site_packages(python))
    precompile(python, runtime)
    pack_pure_packages(site_packages(python))
    verify(python)
    fetch_git(runtime.parent / "git")
    verify_git(python)
    print(f"Runtime: {size_of(runtime) / 1_048_576:.0f} MB at {runtime}")


if __name__ == "__main__":
    main()
