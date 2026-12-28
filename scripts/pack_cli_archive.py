"""Pack the bundled runtime as a command-line archive for Linux.

Run after ``scripts/build_desktop_runtime.py``, on the same platform. The
archive holds what the desktop installers carry, without the desktop app:

    Suzent-CLI-<version>-linux-<x64|arm64>/
        bin/suzent    the command; finds everything else relative to itself
        runtime/      Python with Suzent's dependencies, and git
        suzent/       config, skills, plugins

It needs no install step, Python, or network: unpack it and run bin/suzent.

The name starts with ``Suzent-`` like the installers: the release workflow
copies ``suzent-*`` files from the previous release when it reuses binaries,
and packs them for npm, and this file belongs in neither.
"""

import argparse
import platform
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "apps" / "desktop"
# Archive folder -> where the desktop build leaves it.
LAYOUT = {
    "bin/suzent": DESKTOP / "installer" / "bin" / "suzent",
    "runtime": DESKTOP / "resources" / "runtime",
    "suzent": DESKTOP / "resources" / "suzent",
    "LICENSE": ROOT / "LICENSE",
}
ARCHES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}


def project_version() -> str:
    import tomllib

    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["project"]["version"]


def archive_name(version: str, machine: str) -> str:
    return f"Suzent-CLI-{version}-linux-{ARCHES[machine.lower()]}"


def _anonymous(info: tarfile.TarInfo) -> tarfile.TarInfo:
    """Leave the build machine's user out: root unpacks with these owners."""
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    return info


def pack(name: str, out_dir: Path, layout: dict[str, Path] | None = None) -> Path:
    layout = layout or LAYOUT
    missing = [str(source) for source in layout.values() if not source.exists()]
    if missing:
        raise SystemExit(
            f"Missing {', '.join(missing)}; run scripts/build_desktop_runtime.py first"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{name}.tar.gz"
    with tarfile.open(target, "w:gz", compresslevel=6) as archive:
        for relative, source in layout.items():
            archive.add(source, f"{name}/{relative}", filter=_anonymous)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DESKTOP / "release")
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        raise SystemExit("The command-line archive is built on Linux only")
    target = pack(archive_name(project_version(), platform.machine()), args.out)
    print(f"{target} ({target.stat().st_size / 1_048_576:.0f} MB)")


if __name__ == "__main__":
    main()
