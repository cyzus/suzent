"""Updates for the portable Linux app.

The portable app is the AppImage unpacked into ``~/.local/share/suzent/app``:
setup.sh installs it there on servers and on distributions without the .deb,
and Git installs move there. electron-updater only updates an AppImage file or
a package, and a server runs the folder with no app at all, so the backend
updates it: it downloads the next AppImage beside the folder, checks it
against the release's ``latest-linux.yml``, unpacks it, and later swaps the
two folders. Linux keeps running the old files until each process restarts,
and every launcher names the folder by path, so a restart picks up the new
version.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import yaml

from suzent.logger import get_logger

logger = get_logger(__name__)

GITHUB_FEED = "https://github.com/cyzus/suzent/releases/latest/download"
DEFAULT_MIRROR = "https://dl.suzent.com/desktop"
FEED_FILE = "latest-linux.yml"
DISABLED_MIRROR_VALUES = {"0", "false", "off", "none"}
DOWNLOAD_TIMEOUT_SECONDS = 60
CHUNK_BYTES = 1 << 20


def portable_dir() -> Path:
    return Path.home() / ".local" / "share" / "suzent" / "app"


def _staging_dir() -> Path:
    return portable_dir().parent / ".update"


def _staged_record() -> Path:
    return _staging_dir() / "staged.json"


def _lock_path() -> Path:
    return portable_dir().parent / ".update.lock"


def running_portable_app() -> Path | None:
    """The portable folder, when this Python is its bundled runtime."""
    from suzent.config.paths import bundled_resources_dir

    if not sys.platform.startswith("linux"):
        return None
    resources = bundled_resources_dir()
    if resources is None:
        return None
    app = resources.parent.parent
    try:
        return app if app.resolve() == portable_dir().resolve() else None
    except OSError:
        return None


def _version_tuple(value: str) -> tuple[int, int, int]:
    parts = value.strip().lstrip("v").split("-")[0].split(".")
    numbers = [int(part) if part.isdigit() else 0 for part in parts[:3]]
    return tuple(numbers + [0] * (3 - len(numbers)))  # type: ignore[return-value]


def is_newer(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def _mirror(data_dir: Path) -> str | None:
    """Same rule as the desktop app: SUZENT_UPDATE_MIRROR, the saved mirror, else ours."""
    candidates = [os.environ.get("SUZENT_UPDATE_MIRROR")]
    try:
        candidates.append(
            (data_dir / "desktop" / "update-mirror").read_text(encoding="utf-8")
        )
    except OSError:
        pass
    for raw in candidates:
        value = (raw or "").strip()
        if not value:
            continue
        if value.lower() in DISABLED_MIRROR_VALUES:
            return None
        if value.startswith("https://"):
            return value.rstrip("/")
        return None
    return DEFAULT_MIRROR


def feed_bases(data_dir: Path) -> list[str]:
    mirror = _mirror(data_dir)
    return [GITHUB_FEED, *([mirror] if mirror else [])]


@dataclass(frozen=True)
class Release:
    version: str
    asset: str
    sha512: str
    base: str


def parse_feed(raw: str, base: str) -> Release:
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{FEED_FILE} is not a mapping")
    for entry in data.get("files") or []:
        url = str(entry.get("url", ""))
        if url.endswith(".AppImage") and "/" not in url and entry.get("sha512"):
            return Release(str(data["version"]), url, str(entry["sha512"]), base)
    raise ValueError(f"{FEED_FILE} lists no AppImage")


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
        return response.read()


def latest_release(data_dir: Path) -> Release:
    errors = []
    for base in feed_bases(data_dir):
        try:
            return parse_feed(_get(f"{base}/{FEED_FILE}").decode("utf-8"), base)
        except Exception as error:
            errors.append(f"{base}: {error}")
    raise RuntimeError("; ".join(errors))


def staged_version() -> str | None:
    try:
        record = json.loads(_staged_record().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    staged = _staging_dir() / "app"
    if (staged / "resources" / "bin" / "suzent").is_file():
        return str(record.get("version") or "") or None
    return None


@contextmanager
def _update_lock() -> Iterator[None]:
    import fcntl  # The portable app is Linux only; other platforms import this module too.

    path = _lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("another Suzent update is already running") from error
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _download(release: Release, target: Path) -> None:
    digest = hashlib.sha512()
    with (
        urllib.request.urlopen(
            f"{release.base}/{release.asset}", timeout=DOWNLOAD_TIMEOUT_SECONDS
        ) as response,
        open(target, "wb") as out,
    ):
        while chunk := response.read(CHUNK_BYTES):
            digest.update(chunk)
            out.write(chunk)
    actual = base64.b64encode(digest.digest()).decode("ascii")
    if actual != release.sha512:
        target.unlink(missing_ok=True)
        raise RuntimeError(f"checksum mismatch for {release.asset}")


def unpack_appimage(appimage: Path, into: Path) -> Path:
    """Unpack without FUSE; returns the folder holding ``suzent-desktop``."""
    appimage.chmod(0o755)
    subprocess.run(
        [str(appimage), "--appimage-extract"],
        cwd=into,
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env={**os.environ, "APPIMAGE_EXTRACT_AND_RUN": ""},
    )
    root = into / "squashfs-root"
    if not (root / "resources" / "bin" / "suzent").is_file():
        raise RuntimeError(f"{appimage.name} has no suzent command inside")
    return root


def prefetch(data_dir: Path, current: str) -> str:
    """Stage the latest release beside the app folder, if it is newer."""
    release = latest_release(data_dir)
    if not is_newer(release.version, current):
        return f"Suzent {current} is up to date"
    if staged_version() == release.version:
        return f"Suzent {release.version} is staged"
    with _update_lock():
        staging = _staging_dir()
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        appimage = staging / release.asset
        logger.info("Downloading Suzent {} from {}", release.version, release.base)
        _download(release, appimage)
        unpacked = unpack_appimage(appimage, staging)
        unpacked.rename(staging / "app")
        appimage.unlink()
        _staged_record().write_text(
            json.dumps({"version": release.version}), encoding="utf-8"
        )
    return f"Suzent {release.version} is staged"


def apply_staged() -> str | None:
    """Swap the staged folder in. Returns the version, or None if none is staged."""
    version = staged_version()
    if version is None:
        return None
    with _update_lock():
        app = portable_dir()
        staged = _staging_dir() / "app"
        previous = Path(tempfile.mkdtemp(prefix=".previous-", dir=app.parent))
        previous.rmdir()
        app.rename(previous)
        try:
            staged.rename(app)
        except OSError:
            previous.rename(app)
            raise
        shutil.rmtree(previous, ignore_errors=True)
        shutil.rmtree(_staging_dir(), ignore_errors=True)
    logger.info("Suzent {} installed in {}", version, app)
    return version
