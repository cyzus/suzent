"""Images, video, audio and files the agent made or sent in a conversation, as the phone sees them.

The phone names a file by an opaque id derived from its path, never by the path
itself. Only attachments and files reported by media tools in that conversation are served.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import mimetypes
from pathlib import PurePath
from typing import Literal

from suzent.core.sent_snapshots import is_valid_digest

type MediaKind = Literal["image", "video", "audio", "file"]


@dataclass(frozen=True)
class MediaTarget:
    path: str
    content_type: str
    version: str | None = None
    snapshot_id: str | None = None


MEDIA_TYPES: dict[str, tuple[MediaKind, str]] = {
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".gif": ("image", "image/gif"),
    ".webp": ("image", "image/webp"),
    ".mp4": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
    ".m4v": ("video", "video/x-m4v"),
    ".webm": ("video", "video/webm"),
    ".mp3": ("audio", "audio/mpeg"),
    ".m4a": ("audio", "audio/mp4"),
    ".aac": ("audio", "audio/aac"),
    ".wav": ("audio", "audio/wav"),
    ".ogg": ("audio", "audio/ogg"),
    ".opus": ("audio", "audio/ogg"),
    ".flac": ("audio", "audio/flac"),
}

SAVED_PATH_TOOLS = {"generate_image", "edit_image", "check_video", "speak", "send_file"}
# Only send_file hands over arbitrary files; the others are media by construction.
ANY_FILE_TOOLS = {"send_file"}


def media_id(path: str, version: str | None = None) -> str:
    source = f"{path}\0{version}" if version else path
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:32]


def media_type(path: str, any_file: bool = False) -> tuple[MediaKind, str] | None:
    known = MEDIA_TYPES.get(PurePath(path).suffix.lower())
    if known is None and any_file:
        guessed = mimetypes.guess_type(PurePath(path).name)[0]
        return "file", guessed or "application/octet-stream"
    return known


def _envelope(output: object) -> dict | None:
    current = output
    for _ in range(3):
        if isinstance(current, dict):
            return current
        if not isinstance(current, str):
            return None
        try:
            current = json.loads(current)
        except ValueError:
            return None
    return current if isinstance(current, dict) else None


def tool_media_entries(part: dict) -> list[tuple[str, str | None, str | None]]:
    """``(path, version, snapshot_id)`` entries for a finished tool call."""
    name = part.get("toolName")
    if name not in SAVED_PATH_TOOLS and name != "analyze_visual":
        return []
    result = _envelope(part.get("output"))
    # A send_file whose chat-app upload failed still names files that exist here.
    if not result or (result.get("success") is not True and name not in ANY_FILE_TOOLS):
        return []
    metadata = result.get("metadata")
    if not isinstance(metadata, dict):
        return []
    raw = (
        metadata.get("saved_paths")
        if name in SAVED_PATH_TOOLS
        else [metadata.get("visual_path")]
    )
    if not isinstance(raw, list):
        return []
    raw_snapshots = metadata.get("snapshots")
    snapshots = raw_snapshots if isinstance(raw_snapshots, dict) else {}
    raw_versions = metadata.get("file_versions")
    file_versions = raw_versions if isinstance(raw_versions, dict) else {}

    any_file = name in ANY_FILE_TOOLS
    entries: list[tuple[str, str | None, str | None]] = []
    seen: set[tuple[str, str | None]] = set()
    for path in raw:
        if isinstance(path, str) and path.strip() and media_type(path, any_file):
            raw_snap = snapshots.get(path)
            snapshot_id = raw_snap if is_valid_digest(raw_snap) else None
            raw_ver = file_versions.get(path)
            file_version = (
                raw_ver.strip()
                if isinstance(raw_ver, str) and raw_ver.strip()
                else None
            )
            version = snapshot_id or file_version
            key = (path, version)
            if key not in seen:
                seen.add(key)
                entries.append((path, version, snapshot_id))
    return entries


def tool_media_paths(part: dict) -> list[str]:
    """Paths of the media a finished tool call produced or looked at."""
    paths: list[str] = []
    for path, _version, _snapshot_id in tool_media_entries(part):
        if path not in paths:
            paths.append(path)
    return paths


def _speech_playback(part: dict) -> dict[str, object]:
    if part.get("toolName") != "speak":
        return {}
    result = _envelope(part.get("output"))
    metadata = result.get("metadata") if isinstance(result, dict) else None
    if not isinstance(metadata, dict):
        return {}
    extras: dict[str, object] = {}
    autoplay = metadata.get("autoplay")
    if isinstance(autoplay, bool):
        extras["autoplay"] = autoplay
    volume = metadata.get("volume")
    if isinstance(volume, int | float) and not isinstance(volume, bool):
        extras["volume"] = max(0.0, min(1.0, float(volume)))
    return extras


def media_items(part: dict) -> list[dict[str, object]]:
    any_file = part.get("toolName") in ANY_FILE_TOOLS
    extras = _speech_playback(part)
    return [
        {
            "id": media_id(path, version),
            "kind": media_type(path, any_file)[0],
            "name": PurePath(path).name,
            **extras,
        }
        for path, version, _snapshot_id in tool_media_entries(part)
    ]


def attachment_media(file: object) -> dict[str, str] | None:
    if not isinstance(file, dict):
        return None
    path = file.get("path")
    if not isinstance(path, str) or not path.strip():
        return None
    kind = media_type(path)
    if kind is None or kind[0] != "image":
        return None
    return {"id": media_id(path), "kind": kind[0], "name": PurePath(path).name}


def with_media(messages: list) -> list:
    """Messages with previews for uploaded images and media tool results."""
    annotated = []
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "user":
            files = message.get("files")
            if isinstance(files, list):
                message = {
                    **message,
                    "files": [
                        {**file, "media": item}
                        if (item := attachment_media(file))
                        else file
                        for file in files
                    ],
                }
        parts = message.get("parts") if isinstance(message, dict) else None
        if not isinstance(parts, list):
            annotated.append(message)
            continue
        new_parts = []
        for part in parts:
            if isinstance(part, dict) and part.get("type") == "tool":
                if items := media_items(part):
                    part = {**part, "media": items}
            new_parts.append(part)
        annotated.append({**message, "parts": new_parts})
    return annotated


def find_media_target(messages: list, wanted: str) -> MediaTarget | None:
    """Resolve only files attached or reported by tools in these messages."""
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "user":
            files = message.get("files")
            for file in files if isinstance(files, list) else []:
                if (item := attachment_media(file)) and item["id"] == wanted:
                    return MediaTarget(
                        path=file["path"],
                        content_type=media_type(file["path"])[1],
                    )
        parts = message.get("parts") if isinstance(message, dict) else None
        for part in parts if isinstance(parts, list) else []:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            any_file = part.get("toolName") in ANY_FILE_TOOLS
            for path, version, snapshot_id in tool_media_entries(part):
                if media_id(path, version) == wanted:
                    return MediaTarget(
                        path=path,
                        content_type=media_type(path, any_file)[1],
                        version=version,
                        snapshot_id=snapshot_id,
                    )
    return None


def find_media(messages: list, wanted: str) -> tuple[str, str] | None:
    """Resolve only files attached or reported by tools in these messages."""
    found = find_media_target(messages, wanted)
    if found is None:
        return None
    return found.path, found.content_type
