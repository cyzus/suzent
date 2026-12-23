import base64
import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

from suzent.service import portable_update

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="portable app is Linux only"
)

FEED = """version: 1.2.0
files:
  - url: Suzent-1.2.0-linux-x86_64.AppImage
    sha512: {sha}
    size: 3
  - url: Suzent-1.2.0-linux-amd64.deb
    sha512: other
path: Suzent-1.2.0-linux-x86_64.AppImage
"""

# A stand-in AppImage: `--appimage-extract` lays out what the real one does.
FAKE_APPIMAGE = b"""#!/bin/sh
[ "$1" = "--appimage-extract" ] || exit 2
mkdir -p squashfs-root/resources/bin
printf '#!/bin/sh\\necho new\\n' > squashfs-root/resources/bin/suzent
chmod +x squashfs-root/resources/bin/suzent
echo 1.2.0 > squashfs-root/version
"""


def _sha512(data: bytes) -> str:
    return base64.b64encode(hashlib.sha512(data).digest()).decode()


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    app = portable_update.portable_dir()
    (app / "resources" / "bin").mkdir(parents=True)
    (app / "version").write_text("1.0.0\n")
    return tmp_path


def _serve(monkeypatch: pytest.MonkeyPatch, payload: bytes, sha: str) -> list[str]:
    requested: list[str] = []

    def urlopen(url: str, timeout: float):
        requested.append(url)
        if url.endswith(portable_update.FEED_FILE):
            return _Response(FEED.format(sha=sha).encode())
        return _Response(payload)

    monkeypatch.setattr(portable_update.urllib.request, "urlopen", urlopen)
    return requested


def test_feed_picks_the_appimage() -> None:
    release = portable_update.parse_feed(FEED.format(sha="abc"), "https://x")
    assert release == portable_update.Release(
        "1.2.0", "Suzent-1.2.0-linux-x86_64.AppImage", "abc", "https://x"
    )


def test_feed_without_appimage_is_rejected() -> None:
    with pytest.raises(ValueError):
        portable_update.parse_feed("version: 1.0.0\nfiles: []\n", "https://x")


def test_versions_compare_numerically() -> None:
    assert portable_update.is_newer("0.10.0", "0.9.9")
    assert not portable_update.is_newer("v1.2.0", "1.2.0")


def test_mirror_follows_the_desktop_app_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SUZENT_UPDATE_MIRROR", raising=False)
    assert portable_update.feed_bases(tmp_path) == [
        portable_update.GITHUB_FEED,
        portable_update.DEFAULT_MIRROR,
    ]
    saved = tmp_path / "desktop" / "update-mirror"
    saved.parent.mkdir()
    saved.write_text("off")
    assert portable_update.feed_bases(tmp_path) == [portable_update.GITHUB_FEED]
    monkeypatch.setenv("SUZENT_UPDATE_MIRROR", "https://mirror.example/desktop/")
    assert portable_update.feed_bases(tmp_path)[1] == "https://mirror.example/desktop"


def test_prefetch_stages_then_apply_swaps_folders(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _serve(monkeypatch, FAKE_APPIMAGE, _sha512(FAKE_APPIMAGE))

    assert portable_update.prefetch(home, "1.0.0") == "Suzent 1.2.0 is staged"
    app = portable_update.portable_dir()
    assert (app / "version").read_text() == "1.0.0\n"
    assert portable_update.staged_version() == "1.2.0"

    assert portable_update.apply_staged() == "1.2.0"
    assert (app / "version").read_text() == "1.2.0\n"
    assert portable_update.staged_version() is None
    assert sorted(p.name for p in app.parent.iterdir()) == [".update.lock", "app"]


def test_prefetch_skips_when_up_to_date(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requested = _serve(monkeypatch, FAKE_APPIMAGE, _sha512(FAKE_APPIMAGE))
    assert portable_update.prefetch(home, "1.2.0") == "Suzent 1.2.0 is up to date"
    assert all(url.endswith(portable_update.FEED_FILE) for url in requested)
    assert portable_update.apply_staged() is None


def test_checksum_mismatch_leaves_nothing_staged(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _serve(monkeypatch, FAKE_APPIMAGE, _sha512(b"something else"))
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        portable_update.prefetch(home, "1.0.0")
    assert portable_update.staged_version() is None
    assert (portable_update.portable_dir() / "version").read_text() == "1.0.0\n"


def test_only_the_portable_folder_runtime_counts(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import suzent.config.paths as paths

    resources = portable_update.portable_dir() / "resources" / "suzent"
    monkeypatch.setattr(paths, "bundled_resources_dir", lambda: resources)
    assert portable_update.running_portable_app() == portable_update.portable_dir()
    monkeypatch.setattr(
        paths, "bundled_resources_dir", lambda: Path("/opt/SUZENT/resources/suzent")
    )
    assert portable_update.running_portable_app() is None


def test_staged_record_needs_the_unpacked_app(home: Path) -> None:
    staging = portable_update.portable_dir().parent / ".update"
    staging.mkdir()
    (staging / "staged.json").write_text(json.dumps({"version": "9.9.9"}))
    assert portable_update.staged_version() is None
