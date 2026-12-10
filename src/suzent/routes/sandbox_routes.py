"""
Sandbox-related API routes.
"""

import codecs
import hashlib
import re
import json
import shutil
import mimetypes
import time
import uuid
from collections import deque
from pathlib import Path
from datetime import datetime, timezone
from threading import Lock
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse, Response


from suzent.logger import get_logger
from suzent.config import get_effective_volumes, CONFIG
from suzent.core.sent_snapshots import is_valid_digest, resolve_snapshot
from suzent.tools.filesystem.path_resolver import PathResolver
from suzent.database import get_database

logger = get_logger(__name__)

MENTION_EXCLUDED_DIRS = {
    ".cache",
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".svn",
    ".tox",
    ".venv",
    "build",
    "dist",
    "node_modules",
    "target",
    "venv",
}

MENTION_MAX_VISITED = 5000


def sanitize_filename(filename: str, max_length: int = 255) -> str:
    """
    Comprehensive filename sanitization to prevent security issues.

    Args:
        filename: The original filename
        max_length: Maximum allowed filename length (default 255 for most filesystems)

    Returns:
        Sanitized filename safe for filesystem operations
    """
    if not filename:
        return "unnamed_file"

    # Remove null bytes (critical security issue)
    filename = filename.replace("\x00", "")

    # Get just the filename (no path components)

    filename = Path(filename).name

    # Remove or replace problematic characters
    # Keep: letters, numbers, dots, hyphens, underscores, spaces
    # Replace others with underscore
    filename = re.sub(r"[^\w\s.\-]", "_", filename)

    # Remove leading/trailing dots and spaces (can cause issues on Windows)
    filename = filename.strip(". ")

    # Prevent reserved names on Windows (CON, PRN, AUX, NUL, COM1-9, LPT1-9)
    reserved_names = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    }
    name_without_ext = filename.rsplit(".", 1)[0].upper()
    if name_without_ext in reserved_names:
        filename = f"_{filename}"

    # Enforce maximum length (leave room for extensions and timestamps)
    if len(filename) > max_length:
        # Try to preserve extension
        if "." in filename:
            name, ext = filename.rsplit(".", 1)
            max_name_length = max_length - len(ext) - 1
            filename = name[:max_name_length] + "." + ext
        else:
            filename = filename[:max_length]

    # Final check - if filename became empty, provide default
    if not filename or filename == ".":
        return "unnamed_file"

    return filename


_RESOLVER_CACHE_TTL_S = 5.0
_RESOLVER_CACHE_MAX = 64
_resolver_cache: dict[tuple[object, ...], tuple[float, PathResolver]] = {}
_resolver_cache_lock = Lock()


def _get_resolver_for_request(
    chat_id: str, override_volumes: list[str] | None = None
) -> PathResolver:
    """Helper to create a PathResolver instance for the request context."""
    db = None
    cache_key: tuple[object, ...] | None = None
    try:
        db = get_database()
        if getattr(db.__class__, "__module__", "").startswith("suzent.database"):
            cache_key = (
                id(db),
                str(CONFIG.sandbox_data_path),
                bool(CONFIG.sandbox_enabled),
                chat_id,
                tuple(override_volumes) if override_volumes is not None else None,
            )
            now = time.monotonic()
            with _resolver_cache_lock:
                cached_entry = _resolver_cache.get(cache_key)
                if (
                    cached_entry is not None
                    and (now - cached_entry[0]) < _RESOLVER_CACHE_TTL_S
                ):
                    return cached_entry[1]
    except Exception:
        db = None

    sandbox_enabled = CONFIG.sandbox_enabled
    cwd: str | None = None
    configured_volumes: list[str] = []
    project_slug: str | None = None
    chat = None
    try:
        if db is None:
            db = get_database()
        get_access = getattr(db, "get_chat_access_info", None)
        chat = get_access(chat_id) if callable(get_access) else db.get_chat(chat_id)
        if chat is not None:
            config = (
                chat.get("config") if isinstance(chat, dict) else chat.config
            ) or {}
            working_directory = (
                chat.get("working_directory")
                if isinstance(chat, dict)
                else chat.working_directory
            )
            if isinstance(chat, dict):
                project_slug = chat.get("project_slug")
            cwd = working_directory or config.get("cwd")
            sandbox_enabled = config.get("sandbox_enabled", CONFIG.sandbox_enabled)
            configured_volumes = config.get("sandbox_volumes", [])
            if not cwd:
                cwd = db.resolve_chat_working_directory(chat)
    except Exception as e:
        logger.warning(f"Failed to fetch chat config for file access: {e}")

    volumes = override_volumes if override_volumes is not None else configured_volumes
    try:
        if chat is not None and db is not None:
            volumes = db.with_project_folders(chat, volumes)
    except Exception as e:
        logger.warning(f"Failed to add project folders for file access: {e}")
    # Volume overrides must not discard the chat's persisted working-directory grant.
    custom_volumes = get_effective_volumes(volumes)

    custom_volumes = _with_discovered_skill_volumes(
        chat_id, custom_volumes, sandbox_enabled=sandbox_enabled
    )

    # Create resolver for virtual paths such as /workspace, /shared, and custom mounts.
    resolver = PathResolver(
        chat_id=chat_id,
        sandbox_enabled=sandbox_enabled,
        project_slug=project_slug,
        custom_volumes=custom_volumes,
        cwd=cwd,
    )
    if cache_key is not None:
        with _resolver_cache_lock:
            if len(_resolver_cache) >= _RESOLVER_CACHE_MAX:
                _resolver_cache.clear()
            _resolver_cache[cache_key] = (time.monotonic(), resolver)
    return resolver


def _with_discovered_skill_volumes(
    chat_id: str | None,
    volumes: list[str],
    *,
    sandbox_enabled: bool = True,
) -> list[str]:
    """Add canonical skill mounts needed by this chat's effective context."""
    if not chat_id or not sandbox_enabled:
        return list(volumes)

    from suzent.skills.manager import get_skill_manager_for_chat

    effective = list(volumes)
    manager = get_skill_manager_for_chat(
        chat_id,
        custom_volumes=effective,
        sandbox_enabled=sandbox_enabled,
    )
    for volume in manager.required_mounts:
        if volume not in effective:
            effective.append(volume)
    return effective


async def get_sandbox_volumes(request: Request) -> JSONResponse:
    """Return the effective sandbox volumes for a chat.

    The frontend needs the *effective* mounts (server defaults like /mnt/notebook
    plus global, per-chat, and dynamically discovered skill volumes) so it can map an
    absolute host path from a file:// link to its virtual mount path before
    calling /sandbox/serve.
    """
    chat_id = request.query_params.get("chat_id")

    custom_volumes: list[str] = []
    if chat_id:
        try:
            db = get_database()
            get_access = getattr(db, "get_chat_access_info", None)
            chat = get_access(chat_id) if callable(get_access) else db.get_chat(chat_id)
            config = (
                (
                    chat.get("config")
                    if isinstance(chat, dict)
                    else getattr(chat, "config", None)
                )
                or {}
                if chat
                else {}
            )
            cv = config.get("sandbox_volumes", [])
            custom_volumes = cv if isinstance(cv, list) else []
        except Exception as e:
            logger.warning(f"Failed to fetch chat config for volumes: {e}")

    effective_volumes = get_effective_volumes(custom_volumes)
    effective_volumes = _with_discovered_skill_volumes(chat_id, effective_volumes)
    return JSONResponse({"volumes": effective_volumes})


async def list_sandbox_files(request: Request) -> JSONResponse:
    """List files in sandbox directory."""
    chat_id = request.query_params.get("chat_id")
    raw_path = request.query_params.get("path", "/").strip()
    volumes_json = request.query_params.get("volumes")

    override_volumes = None
    if volumes_json:
        try:
            override_volumes = json.loads(volumes_json)
        except Exception:
            return JSONResponse(
                {"error": "volumes must be valid JSON"}, status_code=400
            )
        if not isinstance(override_volumes, list) or not all(
            isinstance(volume, str) for volume in override_volumes
        ):
            return JSONResponse(
                {"error": "volumes must be a JSON array of strings"}, status_code=400
            )

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)

    try:
        resolver = _get_resolver_for_request(chat_id, override_volumes=override_volumes)

        # Normalize request path
        request_path = raw_path.replace("\\", "/")
        if not request_path.startswith("/"):
            request_path = "/" + request_path
        if request_path != "/" and request_path.endswith("/"):
            request_path = request_path[:-1]

        items = []
        virtual_children = set()

        # 1. Virtual directory listing logic (parents of mounts)
        # SandboxFileView expects us to list "mnt" if we have "/mnt/data" and we are at "/"

        # Get all virtual roots
        roots = resolver.get_virtual_roots()  # List[Tuple[virtual_path, host_path]]

        # Collect virtual directories that are children of current path
        # e.g. if path="/", and we have "/mnt/data", we need to list "mnt"
        # e.g. if path="/mnt", and we have "/mnt/data", we need to list "data"

        parent_check_path = request_path if request_path == "/" else request_path + "/"

        for v_path, _ in roots:
            if v_path.startswith(parent_check_path):
                # It is a child (or grandchild) of current view
                suffix = v_path[len(parent_check_path) :]
                if "/" in suffix:
                    child = suffix.split("/")[0]
                else:
                    child = suffix

                if child:
                    virtual_children.add(child)

        for child in virtual_children:
            items.append({"name": child, "is_dir": True, "size": 0, "mtime": 0})

        # 2. Actual file listing
        # Try to resolve to a real path.
        # Note: If we are at "/" or "/mnt" which are purely virtual (no mapped host path yet),
        # resolver.resolve() might fail or default to the project workspace.
        # We only want to list REAL files if the path corresponds to a valid mount or inside one.

        try:
            # We use a slightly different check here.
            # We want to know if there is a real directory backing this path.
            # resolver.resolve() raises ValueError if path is invalid/traversal
            # It maps unknown absolute paths into the project workspace.

            # Let's see if we are inside a mount.
            # PathResolver.resolve maps unknown paths relative to the project workspace.
            # But if request_path is just a virtual parent (like "/mnt"), it shouldn't map to workspace.

            # Check if this path IS a mount point or INSIDE one
            best_match = None
            best_match_len = 0
            selected_host_root = None

            # Re-implementing simplified logic from SandboxRoutes because PathResolver
            # doesn't expose "is this a purely virtual directory?" directly yet,
            # though get_virtual_roots gives us the map.

            for v_path, h_path in roots:
                if request_path == v_path or request_path.startswith(v_path + "/"):
                    if len(v_path) > best_match_len:
                        best_match = v_path
                        best_match_len = len(v_path)
                        selected_host_root = h_path

            if selected_host_root:
                # We are inside a mount
                if request_path == best_match:
                    target_host_path = selected_host_root
                else:
                    rel_path = request_path[len(best_match) :].lstrip("/")
                    target_host_path = (selected_host_root / rel_path).resolve()

                if target_host_path.exists() and target_host_path.is_dir():
                    for entry in target_host_path.iterdir():
                        try:
                            # Don't duplicate if it's already listed as a virtual child (unlikely but possible)
                            if entry.name not in virtual_children:
                                stat = entry.stat()
                                items.append(
                                    {
                                        "name": entry.name,
                                        "is_dir": entry.is_dir(),
                                        "size": stat.st_size,
                                        "mtime": stat.st_mtime,
                                    }
                                )
                        except Exception:
                            pass
            else:
                # If we are NOT in a mount (e.g. "/mnt" where only "/mnt/data" exists),
                # then we only show virtual children (which we already did).
                # Unless... "/" defaults to workspace?
                # PathResolver defaults "/" to the project workspace.
                # But if we treat "/" as purely virtual root for mounts, we might hide workspace if not explicit.
                # get_virtual_roots includes /workspace, so if we are at "/", /workspace is a child.
                # roots.append(("/shared", ...))

                # So if I am at "/", "workspace" and "shared" will be in virtual_children.
                # Accessing "/" directly doesn't list contents of workspace unless mapped to "/".

                # SandboxFiles.tsx default path is "/".
                # Old logic:
                # if request_path == "/": virtual_children adds "workspace", "shared".

                # So yes, at "/" we just show the folders "workspace", "shared", "mnt" etc.
                # We do NOT list files inside workspace at root.
                pass

        except Exception:
            # If resolution fails, we just return what we have (virtual items)
            pass

        items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
        return JSONResponse({"path": request_path, "items": items})

    except Exception as e:
        logger.error(f"Error listing files: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


def _is_hidden_or_excluded(path: Path) -> bool:
    return path.name.startswith(".") or path.name in MENTION_EXCLUDED_DIRS


def _score_mention_match(
    query: str, virtual_path: str, filename: str
) -> tuple[int, str]:
    lowered_query = query.lower()
    lowered_name = filename.lower()
    lowered_path = virtual_path.lower()

    if not lowered_query:
        return (4, lowered_path)
    if lowered_name == lowered_query:
        return (0, lowered_path)
    if lowered_name.startswith(lowered_query):
        return (1, lowered_path)
    if lowered_query in lowered_name:
        return (2, lowered_path)
    return (3, lowered_path)


def _prioritize_requested_roots(
    roots: list[tuple[str, Path]], requested_volumes: list[str] | None
) -> list[tuple[str, Path]]:
    if not requested_volumes:
        return roots

    requested_mounts: set[str] = set()
    for volume in requested_volumes:
        parsed = PathResolver.parse_volume_string(volume)
        if not parsed:
            continue
        _, container_path = parsed
        normalized_mount = container_path.replace("\\", "/").strip()
        if not normalized_mount.startswith("/"):
            normalized_mount = f"/{normalized_mount}"
        requested_mounts.add(normalized_mount.rstrip("/") or "/")

    if not requested_mounts:
        return roots

    return sorted(
        roots,
        key=lambda item: (
            item[0].rstrip("/") not in requested_mounts,
            item[0].lower(),
        ),
    )


async def search_file_mentions(request: Request) -> JSONResponse:
    """Search mounted sandbox files for chat input @ mentions."""

    chat_id = request.query_params.get("chat_id")
    query = request.query_params.get("query", "").strip().lstrip("@")
    volumes_json = request.query_params.get("volumes")

    try:
        limit = max(1, min(int(request.query_params.get("limit", "30")), 50))
    except ValueError:
        limit = 30

    override_volumes = None
    if volumes_json:
        try:
            override_volumes = json.loads(volumes_json)
        except Exception:
            pass

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)

    try:
        resolver = _get_resolver_for_request(chat_id, override_volumes=override_volumes)
        roots = _prioritize_requested_roots(
            resolver.get_virtual_roots(), override_volumes
        )
        # In host mode the agent is instructed to use real host paths (not the
        # virtual /workspace, /mnt aliases), so a mention must carry the host
        # path. In sandbox mode host paths are inaccessible, so we keep virtual.
        use_host_paths = not resolver.sandbox_enabled
        results: list[dict] = []
        seen_virtual_paths: set[str] = set()
        visited = 0
        lowered_query = query.lower()

        for virtual_root, host_root in roots:
            if visited >= MENTION_MAX_VISITED:
                break
            if not host_root.exists() or not host_root.is_dir():
                continue

            queue: deque[tuple[Path, str]] = deque([(host_root, virtual_root)])
            while queue and visited < MENTION_MAX_VISITED:
                current_host, current_virtual = queue.popleft()
                try:
                    entries = sorted(
                        current_host.iterdir(),
                        key=lambda item: item.name.lower(),
                    )
                except OSError:
                    continue

                for entry in entries:
                    visited += 1
                    if visited >= MENTION_MAX_VISITED:
                        break
                    if _is_hidden_or_excluded(entry):
                        continue
                    if entry.is_symlink():
                        continue

                    entry_virtual = (
                        f"{current_virtual.rstrip('/')}/{entry.name}".replace("\\", "/")
                    )

                    if entry_virtual in seen_virtual_paths:
                        continue

                    if entry.is_dir():
                        queue.append((entry, entry_virtual))
                        entry_type = "directory"
                        mime_type = "inode/directory"
                    elif entry.is_file():
                        entry_type = "file"
                        mime_type = (
                            mimetypes.guess_type(entry.name)[0]
                            or "application/octet-stream"
                        )
                    else:
                        continue

                    haystack = f"{entry.name}\n{entry_virtual}".lower()
                    if lowered_query and lowered_query not in haystack:
                        continue
                    seen_virtual_paths.add(entry_virtual)

                    try:
                        stat = entry.stat()
                    except OSError:
                        continue

                    # `path` is what the mention resolves to for the agent; in
                    # host mode that's the real host path. Keep the virtual path
                    # separately so the UI/host-path map can still reference it.
                    display_path = (
                        str(entry).replace("\\", "/")
                        if use_host_paths
                        else entry_virtual
                    )

                    results.append(
                        {
                            "name": entry.name,
                            "path": display_path,
                            "virtual_path": entry_virtual,
                            "root": virtual_root,
                            "type": entry_type,
                            "is_dir": entry_type == "directory",
                            "size": stat.st_size,
                            "mtime": stat.st_mtime,
                            "mime_type": mime_type,
                        }
                    )

        results.sort(
            key=lambda item: _score_mention_match(query, item["path"], item["name"])
        )
        return JSONResponse(
            {
                "items": results[:limit],
                "query": query,
                "limit": limit,
                "truncated": visited >= MENTION_MAX_VISITED,
            }
        )

    except Exception as e:
        logger.error(f"Error searching file mentions: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


def _editor_encoding(raw: bytes) -> tuple[bytes, str]:
    # UTF-32 LE shares its first two bytes with UTF-16 LE.
    for bom, encoding in (
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
        (codecs.BOM_UTF8, "utf-8"),
    ):
        if raw.startswith(bom):
            return bom, encoding
    return b"", "utf-8"


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    target = etag.strip().removeprefix("W/")
    for candidate in if_none_match.split(","):
        token = candidate.strip()
        if token == "*" or token.removeprefix("W/") == target:
            return True
    return False


def _resolve_chat_snapshot(chat_id: str, snapshot: str) -> Path | None:
    if not is_valid_digest(snapshot):
        return None
    blob_path = resolve_snapshot(chat_id, snapshot)
    if blob_path is not None:
        return blob_path
    try:
        chat = get_database().get_chat(chat_id)
    except Exception:
        chat = None
    if chat is None:
        return None
    messages = (
        chat.get("messages")
        if isinstance(chat, dict)
        else getattr(chat, "messages", None)
    )
    return resolve_snapshot(chat_id, snapshot, messages=messages or [])


def _file_response_with_cache(
    request: Request,
    file_path: Path,
    *,
    media_type: str | None = None,
    filename: str | None = None,
    content_disposition_type: str = "inline",
    immutable: bool = False,
    etag_override: str | None = None,
) -> Response:
    stat_result = file_path.stat()
    etag = (
        etag_override
        or f'"{hashlib.md5(f"{stat_result.st_mtime}-{stat_result.st_size}".encode(), usedforsecurity=False).hexdigest()}"'
    )
    cache_control = "private, max-age=31536000, immutable" if immutable else "no-cache"
    req_headers = getattr(request, "headers", None)
    if_none_match = (
        req_headers.get("if-none-match") if req_headers is not None else None
    )
    if _etag_matches(if_none_match, etag):
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": cache_control},
        )
    return FileResponse(
        file_path,
        media_type=media_type,
        filename=filename,
        content_disposition_type=content_disposition_type,
        stat_result=stat_result,
        headers={"Cache-Control": cache_control, "ETag": etag},
    )


async def read_sandbox_file(request: Request) -> Response:
    """Read file content from sandbox."""
    chat_id = request.query_params.get("chat_id")
    raw_path = request.query_params.get("path", "").strip()
    snapshot = request.query_params.get("snapshot", "").strip()
    volumes_json = request.query_params.get("volumes")

    override_volumes = None
    if volumes_json:
        try:
            override_volumes = json.loads(volumes_json)
        except Exception:
            pass

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not raw_path:
        return JSONResponse({"error": "path is required"}, status_code=400)

    try:
        is_snapshot = bool(snapshot)
        if snapshot:
            target_host_path = _resolve_chat_snapshot(chat_id, snapshot)
            if target_host_path is None:
                return JSONResponse({"error": "Snapshot not found"}, status_code=404)
        else:
            resolver = _get_resolver_for_request(
                chat_id, override_volumes=override_volumes
            )
            target_host_path = resolver.resolve(raw_path)

            if not target_host_path.exists():
                return JSONResponse({"error": "File not found"}, status_code=404)

            if not target_host_path.is_file():
                return JSONResponse({"error": "Not a file"}, status_code=400)

        if request.query_params.get("editor") == "1":
            raw = target_host_path.read_bytes()
            revision = snapshot if is_snapshot else hashlib.sha256(raw).hexdigest()
            req_headers = getattr(request, "headers", None)
            if_none_match = (
                req_headers.get("if-none-match") if req_headers is not None else None
            )
            if _etag_matches(if_none_match, f'"{revision}"'):
                return Response(status_code=304)
            try:
                bom, encoding = _editor_encoding(raw)
                text = raw[len(bom) :].decode(encoding)
            except UnicodeDecodeError:
                return JSONResponse({"unsupported_encoding": True})
            if "\x00" in text:
                return JSONResponse({"is_binary": True})
            payload: dict[str, object] = {"content": text, "revision": revision}
            if is_snapshot:
                payload["is_snapshot"] = True
            return JSONResponse(payload)

        # Read content (text or base64)
        try:
            content = target_host_path.read_text(encoding="utf-8")
            return JSONResponse(
                {"path": raw_path, "content": content, "is_binary": False}
            )
        except UnicodeDecodeError:
            import base64

            binary_content = target_host_path.read_bytes()
            encoded_content = base64.b64encode(binary_content).decode("ascii")
            return JSONResponse(
                {"path": raw_path, "content": encoded_content, "is_binary": True}
            )
        except Exception as e:
            return JSONResponse({"error": f"Failed to read file: {e}"}, status_code=500)

    except ValueError as ve:
        return JSONResponse({"error": str(ve)}, status_code=403)
    except Exception as e:
        logger.error(f"Error reading file: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def write_sandbox_file(request: Request) -> JSONResponse:
    """Write content to a sandbox file."""
    try:
        body = await request.json()
        chat_id = request.query_params.get("chat_id")
        raw_path = body.get("path", "").strip()
        content = body.get("content", "")

        if not chat_id:
            return JSONResponse({"error": "chat_id is required"}, status_code=400)
        if not raw_path:
            return JSONResponse({"error": "path is required"}, status_code=400)

        volumes_json = request.query_params.get("volumes")
        override_volumes = None
        if volumes_json:
            try:
                override_volumes = json.loads(volumes_json)
            except Exception:
                pass

        resolver = _get_resolver_for_request(chat_id, override_volumes=override_volumes)
        try:
            target_host_path = resolver.resolve(raw_path)
        except ValueError as ve:
            return JSONResponse({"error": str(ve)}, status_code=403)

        if "expected_revision" in body:
            if not isinstance(content, str) or not isinstance(
                body["expected_revision"], str
            ):
                return JSONResponse(
                    {"error": "Invalid text or revision"}, status_code=400
                )
            try:
                with target_host_path.open("r+b") as stream:
                    original = stream.read()
                    if (
                        hashlib.sha256(original).hexdigest()
                        != body["expected_revision"]
                    ):
                        return JSONResponse({"error": "File changed"}, status_code=409)
                    bom, encoding = _editor_encoding(original)
                    updated = bom + content.encode(encoding)
                    stream.seek(0)
                    stream.write(updated)
                    stream.truncate()
            except FileNotFoundError:
                return JSONResponse({"error": "File removed"}, status_code=409)
            return JSONResponse({"revision": hashlib.sha256(updated).hexdigest()})

        # Ensure parent directory exists
        target_host_path.parent.mkdir(parents=True, exist_ok=True)

        # Write content
        target_host_path.write_text(content, encoding="utf-8")

        size = len(content)
        return JSONResponse({"path": raw_path, "size": size, "status": "written"})

    except Exception as e:
        logger.error(f"Error writing file: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def delete_sandbox_file(request: Request) -> JSONResponse:
    """Delete a file or directory in sandbox."""
    chat_id = request.query_params.get("chat_id")
    raw_path = request.query_params.get("path", "").strip()

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not raw_path:
        return JSONResponse({"error": "path is required"}, status_code=400)

    volumes_json = request.query_params.get("volumes")
    override_volumes = None
    if volumes_json:
        try:
            override_volumes = json.loads(volumes_json)
        except Exception:
            pass

    try:
        resolver = _get_resolver_for_request(chat_id, override_volumes=override_volumes)
        target_host_path = resolver.resolve(raw_path)

        if not target_host_path.exists():
            return JSONResponse({"error": "File not found"}, status_code=404)

        if target_host_path.is_dir():
            # Only allow deleting empty directories for now, or use shutil.rmtree for recursive
            # Let's use rmtree for convenience but be careful

            shutil.rmtree(target_host_path)
            return JSONResponse({"path": raw_path, "status": "directory deleted"})
        else:
            target_host_path.unlink()
            return JSONResponse({"path": raw_path, "status": "file deleted"})

    except ValueError as ve:
        return JSONResponse({"error": str(ve)}, status_code=403)
    except Exception as e:
        logger.error(f"Error deleting file: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def serve_sandbox_file(request: Request):
    """Serve a file raw from sandbox (for browser rendering of html, pdf, etc)."""

    chat_id = request.query_params.get("chat_id")
    raw_path = request.query_params.get("path", "").strip()
    snapshot = request.query_params.get("snapshot", "").strip()
    download = request.query_params.get("download") == "1"

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not raw_path:
        return JSONResponse({"error": "path is required"}, status_code=400)

    volumes_json = request.query_params.get("volumes")
    override_volumes = None
    if volumes_json:
        try:
            override_volumes = json.loads(volumes_json)
        except Exception:
            pass

    try:
        if snapshot:
            blob_path = _resolve_chat_snapshot(chat_id, snapshot)
            if blob_path is None:
                return JSONResponse({"error": "Snapshot not found"}, status_code=404)
            display_name = Path(raw_path).name or "file"
            media_type = (
                mimetypes.guess_type(display_name)[0] or "application/octet-stream"
            )
            return _file_response_with_cache(
                request,
                blob_path,
                media_type=media_type,
                filename=display_name if download else None,
                content_disposition_type="attachment" if download else "inline",
                immutable=True,
                etag_override=f'"{snapshot}"',
            )

        resolver = _get_resolver_for_request(chat_id, override_volumes=override_volumes)
        target_host_path = resolver.resolve(raw_path)

        if not target_host_path.exists():
            return JSONResponse({"error": "File not found"}, status_code=404)

        if not target_host_path.is_file():
            return JSONResponse({"error": "Not a file"}, status_code=400)

        return _file_response_with_cache(
            request,
            target_host_path,
            filename=target_host_path.name if download else None,
            content_disposition_type="attachment" if download else "inline",
            immutable=False,
        )

    except ValueError as ve:
        return JSONResponse({"error": str(ve)}, status_code=403)
    except Exception as e:
        logger.error(f"Error serving file: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def serve_sandbox_file_wildcard(request: Request):
    """
    Serve a file from sandbox using path parameters.
    Route: /sandbox/serve/{chat_id}/{file_path:path}
    This allows relative links (e.g. <img src="image.png">) in HTML files to work correctly.
    """

    chat_id = request.path_params.get("chat_id")
    # 'file_path' captures the rest of the URL, including slashes
    raw_path = request.path_params.get("file_path", "").strip()
    snapshot = request.query_params.get("snapshot", "").strip()
    download = request.query_params.get("download") == "1"

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not raw_path:
        return JSONResponse({"error": "path is required"}, status_code=400)

    # volumes from query param (even for wildcard route)
    volumes_json = request.query_params.get("volumes")
    override_volumes = None
    if volumes_json:
        try:
            override_volumes = json.loads(volumes_json)
        except Exception:
            pass

    try:
        if snapshot:
            blob_path = _resolve_chat_snapshot(chat_id, snapshot)
            if blob_path is None:
                return JSONResponse({"error": "Snapshot not found"}, status_code=404)
            display_name = Path(raw_path).name or "file"
            media_type = (
                mimetypes.guess_type(display_name)[0] or "application/octet-stream"
            )
            return _file_response_with_cache(
                request,
                blob_path,
                media_type=media_type,
                filename=display_name if download else None,
                content_disposition_type="attachment" if download else "inline",
                immutable=True,
                etag_override=f'"{snapshot}"',
            )

        resolver = _get_resolver_for_request(chat_id, override_volumes=override_volumes)

        # FIX: Ensure path is treated as absolute virtual path (relative to sandbox root)
        # The frontend strips the leading slash to avoid double-slashes in the URL,
        # but the resolver needs it to differentiate "/workspace" (virtual root) from "workspace" (folder in project).
        # Exception: a Windows drive-letter host path ("C:/Users/...") must NOT get a
        # leading slash (that yields the invalid "/C:/..." which the resolver rejects).
        is_windows_drive = len(raw_path) >= 2 and raw_path[1] == ":"
        if not raw_path.startswith("/") and not is_windows_drive:
            raw_path = "/" + raw_path

        target_host_path = resolver.resolve(raw_path)

        if not target_host_path.exists():
            return JSONResponse(
                {"error": f"File not found: {raw_path}"}, status_code=404
            )

        if not target_host_path.is_file():
            return JSONResponse({"error": "Not a file"}, status_code=400)

        return _file_response_with_cache(
            request,
            target_host_path,
            filename=target_host_path.name if download else None,
            content_disposition_type="attachment" if download else "inline",
            immutable=False,
        )

    except ValueError as ve:
        return JSONResponse({"error": str(ve)}, status_code=403)
    except Exception as e:
        logger.error(f"Error serving file wildcard: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def save_uploads(chat_id: str, uploaded_files: list) -> list[dict]:
    """Write multipart uploads into the chat's /workspace/uploads directory.

    Returns the metadata a chat turn accepts in its ``files`` list.
    """
    resolver = _get_resolver_for_request(chat_id)

    # Resolve uploads under the project workspace. The resolver still accepts
    # /uploads as a legacy alias, but new metadata should use /workspace.
    uploads_virtual_path = "/workspace/uploads"
    uploads_host_path = resolver.resolve(uploads_virtual_path)
    uploads_host_path.mkdir(parents=True, exist_ok=True)

    result_files = []

    for upload_file in uploaded_files:
        if not getattr(upload_file, "filename", None):
            continue

        # Comprehensive filename sanitization
        safe_filename = sanitize_filename(upload_file.filename)

        # Handle filename conflicts by appending a random token. A timestamp
        # is NOT unique here: a single multipart request carrying several
        # same-named files (e.g. pasted screenshots, all named "image.png")
        # is written in a tight loop within the same millisecond, so a
        # millisecond stamp collides and later files overwrite earlier ones.
        target_path = uploads_host_path / safe_filename
        if target_path.exists():
            stem = target_path.stem
            suffix = target_path.suffix
            while target_path.exists():
                token = uuid.uuid4().hex[:8]
                safe_filename = f"{stem}_{token}{suffix}"
                target_path = uploads_host_path / safe_filename

        # Copied in chunks: phone videos run to hundreds of megabytes.
        with target_path.open("wb") as out:
            while chunk := await upload_file.read(1 << 20):
                out.write(chunk)

        stat = target_path.stat()
        mime_type = mimetypes.guess_type(safe_filename)[0] or "application/octet-stream"
        virtual_path = f"{uploads_virtual_path}/{safe_filename}"

        result_files.append(
            {
                "id": str(uuid.uuid4()),
                "filename": safe_filename,
                "path": virtual_path,
                "size": stat.st_size,
                "mime_type": mime_type,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        logger.info(
            f"Uploaded file: {safe_filename} ({stat.st_size} bytes) to {virtual_path}"
        )

    return result_files


async def upload_files(request: Request) -> JSONResponse:
    """
    Upload files to sandbox /workspace/uploads/ directory.
    Route: POST /api/sandbox/upload?chat_id={chat_id}

    Accepts multipart form-data with 'files' field (multiple files).
    Returns array of file metadata for frontend to include in messages.
    """

    chat_id = request.query_params.get("chat_id")

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)

    try:
        # Parse multipart form data
        form = await request.form()
        uploaded_files = form.getlist("files")

        if not uploaded_files:
            return JSONResponse({"error": "No files provided"}, status_code=400)

        result_files = await save_uploads(chat_id, uploaded_files)

        return JSONResponse({"files": result_files})

    except Exception as e:
        logger.error(f"Error uploading files: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)
