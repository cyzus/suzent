import hashlib
import importlib.util
import io
import json
from pathlib import Path
from typing import Any

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "sync_r2_release.py"
_SPEC = importlib.util.spec_from_file_location("sync_r2_release", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

IMMUTABLE_CACHE_CONTROL = _MOD.IMMUTABLE_CACHE_CONTROL
MUTABLE_CACHE_CONTROL = _MOD.MUTABLE_CACHE_CONTROL
build_latest_manifest = _MOD.build_latest_manifest
collect_release_files = _MOD.collect_release_files
select_keys_to_prune = _MOD.select_keys_to_prune
sync_release_to_r2 = _MOD.sync_release_to_r2


class FakeR2Client:
    def __init__(self, initial: dict[str, bytes] | None = None) -> None:
        self.objects: dict[str, bytes] = dict(initial or {})
        self.extra_args: dict[str, dict[str, Any]] = {}
        self.operations: list[tuple[str, str]] = []

    def list_objects_v2(
        self, Bucket: str, Prefix: str = "", **_kwargs: Any
    ) -> dict[str, Any]:
        contents = [
            {"Key": key, "Size": len(body)}
            for key, body in sorted(self.objects.items())
            if key.startswith(Prefix)
        ]
        return {"Contents": contents, "IsTruncated": False}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise KeyError(Key)
        return {"Body": io.BytesIO(self.objects[Key])}

    def upload_file(
        self,
        Filename: str,
        Bucket: str,
        Key: str,
        ExtraArgs: dict[str, Any] | None = None,
    ) -> None:
        self.objects[Key] = Path(Filename).read_bytes()
        self.extra_args[Key] = dict(ExtraArgs or {})
        self.operations.append(("upload", Key))

    def put_object(
        self,
        Bucket: str,
        Key: str,
        Body: bytes,
        CacheControl: str = "",
        ContentType: str = "",
    ) -> None:
        self.objects[Key] = Body
        self.extra_args[Key] = {
            "CacheControl": CacheControl,
            "ContentType": ContentType,
        }
        self.operations.append(("put", Key))

    def delete_objects(self, Bucket: str, Delete: dict[str, Any]) -> None:
        for obj in Delete["Objects"]:
            key = obj["Key"]
            self.objects.pop(key, None)
            self.operations.append(("delete", key))


def _write_release_dir(directory: Path, version: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    binaries = {
        f"Suzent-Setup-{version}-win-x64.exe": f"win-setup-{version}".encode(),
        f"Suzent-{version}-win-x64.exe": f"win-nsis-{version}".encode(),
        f"Suzent-{version}-win-x64.exe.blockmap": b"blockmap-win",
        f"Suzent-{version}-mac-arm64.dmg": f"mac-dmg-{version}".encode(),
        f"Suzent-{version}-mac-arm64.zip": f"mac-zip-{version}".encode(),
        f"Suzent-{version}-linux-x86_64.AppImage": f"linux-appimage-{version}".encode(),
        f"Suzent-{version}-linux-amd64.deb": f"linux-deb-{version}".encode(),
    }
    sums = []
    for name, body in binaries.items():
        (directory / name).write_bytes(body)
        if not name.endswith(".blockmap"):
            sums.append(f"{hashlib.sha256(body).hexdigest()}  {name}")
    # Include a non-Electron entry in SHA256SUMS to verify R2 filters it out.
    sums.append(f"{hashlib.sha256(b'raw-cli').hexdigest()}  suzent-windows-x86_64.exe")
    (directory / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    (directory / "latest.yml").write_text(f"version: {version}\n", encoding="utf-8")
    (directory / "latest-mac.yml").write_text(f"version: {version}\n", encoding="utf-8")
    (directory / "latest-linux.yml").write_text(
        f"version: {version}\n", encoding="utf-8"
    )
    # Unrelated non-Electron artifact should be ignored.
    (directory / "suzent-windows-x86_64.exe").write_bytes(b"raw-cli")
    return directory


def test_sync_uploads_binaries_before_mutable_feeds_with_cache_headers(tmp_path: Path):
    assets_dir = _write_release_dir(tmp_path / "v0.29.1", "0.29.1")
    client = FakeR2Client()

    summary = sync_release_to_r2(
        client=client,
        bucket="suzent-releases",
        prefix="desktop",
        assets_dir=assets_dir,
        tag="v0.29.1",
        keep_versions=3,
    )

    assert len(summary["uploaded"]) == 7
    assert summary["skipped"] == []
    assert "desktop/latest.yml" in summary["updated_feeds"]
    assert "desktop/latest.json" in summary["updated_feeds"]
    assert "desktop/suzent-windows-x86_64.exe" not in client.objects

    # All immutable binaries must finish uploading before any mutable feed is written.
    op_keys = [key for _, key in client.operations]
    last_binary_idx = max(
        i for i, k in enumerate(op_keys) if k.startswith("desktop/Suzent-")
    )
    first_feed_idx = min(
        i for i, k in enumerate(op_keys) if k.endswith((".yml", ".json", "/SHA256SUMS"))
    )
    assert last_binary_idx < first_feed_idx

    assert (
        client.extra_args["desktop/Suzent-Setup-0.29.1-win-x64.exe"]["CacheControl"]
        == IMMUTABLE_CACHE_CONTROL
    )
    assert (
        client.extra_args["desktop/latest.yml"]["CacheControl"] == MUTABLE_CACHE_CONTROL
    )
    assert (
        client.extra_args["desktop/latest.json"]["CacheControl"]
        == MUTABLE_CACHE_CONTROL
    )

    manifest = json.loads(client.objects["desktop/latest.json"].decode("utf-8"))
    assert manifest["tag"] == "v0.29.1"
    assert manifest["version"] == "0.29.1"
    assert "Suzent-Setup-0.29.1-win-x64.exe" in manifest["assets"]
    assert all(not name.endswith(".blockmap") for name in manifest["assets"])

    mirrored_sums = client.objects["desktop/SHA256SUMS"].decode("utf-8")
    assert "Suzent-Setup-0.29.1-win-x64.exe" in mirrored_sums
    assert "suzent-windows-x86_64.exe" not in mirrored_sums


def test_sync_skips_unchanged_binaries_and_prunes_oldest_versions(tmp_path: Path):
    initial = {
        "desktop/Suzent-Setup-0.26.0-win-x64.exe": b"old-26",
        "desktop/Suzent-0.27.0-mac-arm64.dmg": b"old-27",
        "desktop/Suzent-0.28.0-mac-arm64.dmg": b"old-28",
        "desktop/latest.yml": b"version: 0.28.0\n",
        "desktop/latest.json": json.dumps(
            {"tag": "v0.28.0", "version": "0.28.0", "assets": []}
        ).encode(),
    }
    client = FakeR2Client(initial)
    assets_dir = _write_release_dir(tmp_path / "v0.29.1", "0.29.1")

    # Pre-seed one matching binary to verify idempotent skip.
    preseeded = (assets_dir / "Suzent-Setup-0.29.1-win-x64.exe").read_bytes()
    client.objects["desktop/Suzent-Setup-0.29.1-win-x64.exe"] = preseeded

    summary = sync_release_to_r2(
        client=client,
        bucket="suzent-releases",
        prefix="desktop",
        assets_dir=assets_dir,
        tag="v0.29.1",
        keep_versions=3,
    )

    assert "desktop/Suzent-Setup-0.29.1-win-x64.exe" in summary["skipped"]
    assert summary["pruned"] == ["desktop/Suzent-Setup-0.26.0-win-x64.exe"]
    assert "desktop/Suzent-Setup-0.26.0-win-x64.exe" not in client.objects
    assert "desktop/Suzent-0.27.0-mac-arm64.dmg" in client.objects
    assert "desktop/Suzent-0.28.0-mac-arm64.dmg" in client.objects


def test_sync_does_not_downgrade_latest_feeds_when_backfilling_older_tag(
    tmp_path: Path,
):
    client = FakeR2Client(
        {
            "desktop/latest.yml": b"version: 0.30.0\n",
            "desktop/latest.json": json.dumps(
                {"tag": "v0.30.0", "version": "0.30.0", "assets": []}
            ).encode(),
        }
    )
    assets_dir = _write_release_dir(tmp_path / "v0.29.1", "0.29.1")

    summary = sync_release_to_r2(
        client=client,
        bucket="suzent-releases",
        prefix="desktop",
        assets_dir=assets_dir,
        tag="v0.29.1",
        keep_versions=3,
    )

    assert summary["skipped_latest_downgrade"] is True
    assert summary["updated_feeds"] == []
    assert client.objects["desktop/latest.yml"] == b"version: 0.30.0\n"


def test_sync_rejects_checksum_mismatch(tmp_path: Path):
    assets_dir = _write_release_dir(tmp_path / "v0.29.1", "0.29.1")
    (assets_dir / "Suzent-Setup-0.29.1-win-x64.exe").write_bytes(b"corrupted")
    client = FakeR2Client()

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        sync_release_to_r2(
            client=client,
            bucket="suzent-releases",
            prefix="desktop",
            assets_dir=assets_dir,
            tag="v0.29.1",
        )
    assert client.objects == {}


def test_collect_and_prune_helpers(tmp_path: Path):
    assets_dir = _write_release_dir(tmp_path / "v0.29.1", "0.29.1")
    immutable, mutable = collect_release_files(assets_dir, "v0.29.1")
    manifest = build_latest_manifest("v0.29.1", immutable)
    assert manifest["tag"] == "v0.29.1"
    assert len(mutable) == 4

    pruned = select_keys_to_prune(
        [
            "desktop/latest.yml",
            "desktop/latest.json",
            "desktop/SHA256SUMS",
            "Suzent-0.26.0-mac-arm64.dmg",
            "other/Suzent-0.26.0-mac-arm64.dmg",
            "desktop/Suzent-0.26.0-mac-arm64.zip.blockmap",
            "desktop/Suzent-0.27.0-mac-arm64.dmg",
            "desktop/Suzent-0.27.0-mac-arm64.dmg.blockmap",
            "desktop/Suzent-0.28.0-mac-arm64.dmg",
            "desktop/Suzent-0.29.0-mac-arm64.dmg",
            "desktop/Suzent-0.29.1-mac-arm64.dmg",
        ],
        prefix="desktop",
        keep_versions=2,
    )
    assert pruned == [
        "desktop/Suzent-0.27.0-mac-arm64.dmg",
        "desktop/Suzent-0.28.0-mac-arm64.dmg",
    ]


def test_blockmap_only_versions_do_not_use_up_a_kept_version():
    pruned = select_keys_to_prune(
        [
            "desktop/Suzent-0.28.0-win-x64.exe",
            "desktop/Suzent-0.29.0-win-x64.exe",
            "desktop/Suzent-0.30.0-win-x64.exe.blockmap",
            "desktop/Suzent-0.31.0-win-x64.exe",
        ],
        prefix="desktop",
        keep_versions=2,
    )
    assert pruned == ["desktop/Suzent-0.28.0-win-x64.exe"]
