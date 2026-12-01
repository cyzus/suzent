import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/pack_npm_release.py"
spec = importlib.util.spec_from_file_location("suzent_pack_npm_release", SCRIPT)
pack_npm_release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pack_npm_release
spec.loader.exec_module(pack_npm_release)

MACOS_RELEASE_ASSETS = [
    "suzent-macos-aarch64",
    "suzent-installer-macos-aarch64",
    "suzent-installer-macos-aarch64.dmg",
    "suzent-installer-macos.dmg",
]


def test_supported_platforms_exclude_intel_mac():
    assert set(pack_npm_release.PLATFORMS) == {
        "win32-x64",
        "darwin-arm64",
        "linux-x64",
    }


def test_mac_package_carries_only_the_canonical_disk_image():
    assert pack_npm_release.platform_assets(MACOS_RELEASE_ASSETS, "macos-aarch64") == [
        "suzent-installer-macos-aarch64",
        "suzent-installer-macos.dmg",
        "suzent-macos-aarch64",
    ]


def test_pack_succeeds_for_three_platform_release_without_intel_mac(tmp_path: Path):
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    for name in (
        "SHA256SUMS",
        "suzent-webui.zip",
        "suzent-windows-x86_64.exe",
        "suzent-installer-windows-x86_64.exe",
        "suzent-macos-aarch64",
        "suzent-installer-macos-aarch64",
        "suzent-installer-macos.dmg",
        "suzent-installer-macos-aarch64.dmg",
        "suzent-linux-x86_64",
        "suzent-installer-linux-x86_64",
    ):
        (assets_dir / name).write_bytes(b"payload")

    out_dir = tmp_path / "npm-packages"
    packages = pack_npm_release.pack(assets_dir, "v0.29.0", out_dir)

    assert sorted(p.name for p in packages) == [
        "desktop-darwin-arm64",
        "desktop-linux-x64",
        "desktop-win32-x64",
    ]
    mac_files = {p.name for p in (out_dir / "desktop-darwin-arm64").iterdir()}
    assert mac_files == {
        "package.json",
        "README.md",
        "SHA256SUMS",
        "suzent-webui.zip",
        "suzent-macos-aarch64",
        "suzent-installer-macos-aarch64",
        "suzent-installer-macos.dmg",
    }


def test_releases_without_the_universal_image_keep_their_arch_disk_image():
    assets = ["suzent-macos-aarch64", "suzent-installer-macos-aarch64.dmg"]
    assert pack_npm_release.platform_assets(assets, "macos-aarch64") == [
        "suzent-installer-macos-aarch64.dmg",
        "suzent-macos-aarch64",
    ]


def test_other_platforms_ignore_the_universal_mac_image():
    assets = [
        "suzent-installer-macos.dmg",
        "suzent-windows-x86_64.exe",
        "suzent-installer-windows-x86_64.exe",
    ]
    assert pack_npm_release.platform_assets(assets, "windows-x86_64") == [
        "suzent-installer-windows-x86_64.exe",
        "suzent-windows-x86_64.exe",
    ]
