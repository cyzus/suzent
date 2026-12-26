#!/usr/bin/env python3
"""Mirror GitHub desktop Electron release assets to Cloudflare R2.

Uploads immutable versioned installers and blockmaps first, then overwrites the
mutable updater feeds (``latest*.yml``), ``SHA256SUMS``, and ``latest.json`` so
clients never observe a feed pointing at an asset that is not yet uploaded.
Finally prunes versioned installers beyond the latest ``--keep-versions`` tags
so the bucket stays comfortably within R2's 10 GB free tier. Blockmaps are never
pruned: they are tiny, and electron-updater needs the installed version's one to
download only the changed parts of an update.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
VERSIONED_ASSET_RE = re.compile(
    r"^Suzent-(?:Setup-)?(\d+\.\d+\.\d+)-.*\.(?:exe|dmg|zip|AppImage|deb|blockmap)$"
)

IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
MUTABLE_CACHE_CONTROL = "no-cache, no-store, must-revalidate, max-age=0"

MUTABLE_FEED_NAMES = (
    "latest.yml",
    "latest-mac.yml",
    "latest-linux.yml",
    "SHA256SUMS",
)

CONTENT_TYPES = {
    ".yml": "text/yaml; charset=utf-8",
    ".yaml": "text/yaml; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".blockmap": "application/octet-stream",
    ".exe": "application/vnd.microsoft.portable-executable",
    ".dmg": "application/x-apple-diskimage",
    ".zip": "application/zip",
    ".AppImage": "application/octet-stream",
    ".deb": "application/vnd.debian.binary-package",
}


def parse_semver(tag: str) -> tuple[int, int, int]:
    match = TAG_RE.match(tag.strip())
    if not match:
        raise ValueError(f"Expected release tag vX.Y.Z, got {tag!r}")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def content_type_for(filename: str) -> str:
    if filename == "SHA256SUMS":
        return "text/plain; charset=utf-8"
    for suffix, ctype in CONTENT_TYPES.items():
        if filename.endswith(suffix):
            return ctype
    return "application/octet-stream"


def verify_checksums(assets_dir: Path, files: list[Path]) -> None:
    sums_path = assets_dir / "SHA256SUMS"
    if not sums_path.is_file():
        return
    expected: dict[str, str] = {}
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            expected[parts[1].lstrip("*")] = parts[0].lower()
    for path in files:
        want = expected.get(path.name)
        if not want:
            continue
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        got = digest.hexdigest().lower()
        if got != want:
            raise ValueError(
                f"SHA-256 mismatch for {path.name}: expected {want}, got {got}"
            )


def collect_release_files(assets_dir: Path, tag: str) -> tuple[list[Path], list[Path]]:
    """Return ``(immutable_files, mutable_feed_files)`` to upload for ``tag``."""
    parse_semver(tag)
    version = tag[1:]
    immutable: list[Path] = []
    mutable: list[Path] = []
    for entry in sorted(assets_dir.iterdir()):
        if not entry.is_file():
            continue
        match = VERSIONED_ASSET_RE.match(entry.name)
        if match and match.group(1) == version:
            immutable.append(entry)
        elif entry.name in MUTABLE_FEED_NAMES:
            mutable.append(entry)
    if not immutable:
        raise FileNotFoundError(
            f"No Electron installer assets for {tag} found in {assets_dir}"
        )
    return immutable, mutable


def build_latest_manifest(tag: str, immutable_files: list[Path]) -> dict[str, Any]:
    """Build the ``latest.json`` manifest consumed by the website and setup scripts."""
    parse_semver(tag)
    installers = sorted(
        path.name for path in immutable_files if not path.name.endswith(".blockmap")
    )
    return {
        "tag": tag,
        "version": tag[1:],
        "assets": installers,
    }


def extract_version_from_key(key: str, prefix: str) -> tuple[int, int, int] | None:
    norm_prefix = prefix.strip("/")
    if norm_prefix:
        if not key.startswith(f"{norm_prefix}/"):
            return None
        rel = key[len(norm_prefix) + 1 :]
    else:
        rel = key
    if "/" in rel:
        return None
    match = VERSIONED_ASSET_RE.match(rel)
    if not match:
        return None
    return parse_semver(f"v{match.group(1)}")


def select_keys_to_prune(
    existing_keys: list[str],
    prefix: str,
    keep_versions: int,
    pinned_tag: str | None = None,
) -> list[str]:
    """Return installer keys of versions older than the newest ``keep_versions``."""
    if keep_versions <= 0:
        return []
    versions_to_keys: dict[tuple[int, int, int], list[str]] = {}
    for key in existing_keys:
        if key.endswith(".blockmap"):
            continue
        ver = extract_version_from_key(key, prefix)
        if ver is not None:
            versions_to_keys.setdefault(ver, []).append(key)

    ordered = sorted(versions_to_keys.keys(), reverse=True)
    keep = set(ordered[:keep_versions])
    if pinned_tag:
        keep.add(parse_semver(pinned_tag))

    to_delete: list[str] = []
    for ver, keys in versions_to_keys.items():
        if ver not in keep:
            to_delete.extend(keys)
    return sorted(to_delete)


def _list_objects(client: Any, bucket: str, prefix: str) -> dict[str, int]:
    objects: dict[str, int] = {}
    token: str | None = None
    norm_prefix = f"{prefix.strip('/')}/" if prefix.strip("/") else ""
    while True:
        kwargs: dict[str, Any] = {"Bucket": bucket, "Prefix": norm_prefix}
        if token:
            kwargs["ContinuationToken"] = token
        resp = client.list_objects_v2(**kwargs)
        for item in resp.get("Contents", []):
            objects[item["Key"]] = int(item.get("Size", -1))
        if not resp.get("IsTruncated"):
            break
        token = resp.get("NextContinuationToken")
    return objects


def _read_remote_latest_tag(client: Any, bucket: str, key: str) -> str | None:
    try:
        resp = client.get_object(Bucket=bucket, Key=key)
        data = json.loads(resp["Body"].read().decode("utf-8"))
        tag = data.get("tag")
        if isinstance(tag, str) and TAG_RE.match(tag):
            return tag
    except Exception:
        return None
    return None


def filter_checksums_for_mirrored(sums_path: Path, mirrored_names: set[str]) -> bytes:
    """Keep only checksum lines for files actually uploaded to R2."""
    kept: list[str] = []
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[1].lstrip("*") in mirrored_names:
            kept.append(line.strip())
    return ("\n".join(kept) + ("\n" if kept else "")).encode("utf-8")


def sync_release_to_r2(
    client: Any,
    bucket: str,
    prefix: str,
    assets_dir: Path,
    tag: str,
    keep_versions: int = 2,
    force_latest: bool = False,
) -> dict[str, Any]:
    """Upload release assets and mutable feeds to R2 and prune old versions."""
    norm_prefix = prefix.strip("/")

    def key_for(name: str) -> str:
        return f"{norm_prefix}/{name}" if norm_prefix else name

    immutable, mutable = collect_release_files(assets_dir, tag)
    verify_checksums(assets_dir, immutable)

    existing = _list_objects(client, bucket, norm_prefix)
    uploaded: list[str] = []
    skipped: list[str] = []

    # 1. Upload immutable binaries and blockmaps first so feeds never dangle.
    for path in immutable:
        key = key_for(path.name)
        size = path.stat().st_size
        if existing.get(key) == size:
            skipped.append(key)
            continue
        client.upload_file(
            str(path),
            bucket,
            key,
            ExtraArgs={
                "CacheControl": IMMUTABLE_CACHE_CONTROL,
                "ContentType": content_type_for(path.name),
            },
        )
        uploaded.append(key)
        existing[key] = size

    # 2. Update mutable pointers only when tag >= currently published latest.json.
    manifest_key = key_for("latest.json")
    remote_tag = _read_remote_latest_tag(client, bucket, manifest_key)
    should_update_latest = (
        force_latest
        or remote_tag is None
        or parse_semver(tag) >= parse_semver(remote_tag)
    )

    updated_feeds: list[str] = []
    mirrored_names = {path.name for path in immutable}
    if should_update_latest:
        for path in mutable:
            key = key_for(path.name)
            if path.name == "SHA256SUMS":
                filtered_sums = filter_checksums_for_mirrored(path, mirrored_names)
                client.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=filtered_sums,
                    CacheControl=MUTABLE_CACHE_CONTROL,
                    ContentType=content_type_for(path.name),
                )
            else:
                client.upload_file(
                    str(path),
                    bucket,
                    key,
                    ExtraArgs={
                        "CacheControl": MUTABLE_CACHE_CONTROL,
                        "ContentType": content_type_for(path.name),
                    },
                )
            updated_feeds.append(key)

        manifest = build_latest_manifest(tag, immutable)
        manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        client.put_object(
            Bucket=bucket,
            Key=manifest_key,
            Body=manifest_bytes,
            CacheControl=MUTABLE_CACHE_CONTROL,
            ContentType="application/json; charset=utf-8",
        )
        updated_feeds.append(manifest_key)

    # 3. Prune old versioned artifacts beyond keep_versions.
    pruned = select_keys_to_prune(
        list(existing.keys()),
        norm_prefix,
        keep_versions=keep_versions,
        pinned_tag=tag,
    )
    if pruned:
        client.delete_objects(
            Bucket=bucket,
            Delete={"Objects": [{"Key": k} for k in pruned], "Quiet": True},
        )

    return {
        "tag": tag,
        "uploaded": uploaded,
        "skipped": skipped,
        "updated_feeds": updated_feeds,
        "skipped_latest_downgrade": not should_update_latest,
        "pruned": pruned,
    }


def make_r2_client(account_id: str, access_key_id: str, secret_access_key: str) -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name="auto",
        config=Config(signature_version="s3v4", retries={"max_attempts": 5}),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets-dir", required=True, type=Path)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--bucket", default=os.environ.get("R2_BUCKET", ""))
    parser.add_argument("--account-id", default=os.environ.get("R2_ACCOUNT_ID", ""))
    parser.add_argument("--prefix", default="desktop")
    parser.add_argument("--keep-versions", type=int, default=2)
    parser.add_argument("--force-latest", action="store_true")
    args = parser.parse_args(argv)

    access_key = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    secret_key = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    if not args.account_id or not args.bucket or not access_key or not secret_key:
        print(
            "Missing R2 configuration (R2_ACCOUNT_ID, R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY)",
            file=sys.stderr,
        )
        return 1

    client = make_r2_client(args.account_id, access_key, secret_key)
    summary = sync_release_to_r2(
        client=client,
        bucket=args.bucket,
        prefix=args.prefix,
        assets_dir=args.assets_dir,
        tag=args.tag,
        keep_versions=args.keep_versions,
        force_latest=args.force_latest,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
