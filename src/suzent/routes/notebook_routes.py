"""Where the notebook lives (status, picking a new folder, moving there), and
the vault browser on the Memory page."""

import asyncio
import platform
import subprocess
import traceback
from dataclasses import asdict
from pathlib import Path

from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.logger import get_logger
from suzent.memory import vault_browser
from suzent.memory.lifecycle import resolve_notebook_dir
from suzent.memory.notebook_location import (
    LocationError,
    MergeMode,
    default_notebook_dir,
    detect_provider,
    inspect_folder,
    list_devices,
    notebook_health,
    switch_notebook,
)
from suzent.memory.sync_conflicts import atomic_write_text
from suzent.memory.vault_history import (
    Commit,
    HistoryError,
    VaultHistory,
    get_history,
    history_git_dir,
)
from suzent.memory.vault_remote import has_remote

logger = get_logger(__name__)

_switch_lock = asyncio.Lock()


def _status() -> dict:
    vault = Path(resolve_notebook_dir())
    health = notebook_health(vault) if vault.is_dir() else None
    return {
        "path": str(vault),
        "exists": vault.is_dir(),
        "isDefault": vault.resolve() == default_notebook_dir(),
        "provider": detect_provider(vault),
        "obsidian": (vault / ".obsidian").is_dir(),
        "gitRemote": has_remote(history_git_dir()),
        "conflicts": health.conflicts if health else 0,
        "onlineOnly": health.online_only if health else 0,
        "devices": [
            {
                "name": d.name,
                "thisDevice": d.this_device,
                "tidiedAt": d.tidied_at,
                "lastLog": d.last_log,
            }
            for d in list_devices(vault)
        ],
        "switching": _switch_lock.locked(),
    }


async def get_notebook_status(request: Request) -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_status))


def _path_from(data: object) -> Path | None:
    raw = data.get("path") if isinstance(data, dict) else None
    return Path(raw.strip()) if isinstance(raw, str) and raw.strip() else None


def _location_error(e: LocationError) -> JSONResponse:
    return JSONResponse({"error": str(e), "code": e.code}, status_code=400)


async def inspect_notebook_folder(request: Request) -> JSONResponse:
    target = _path_from(await request.json())
    if target is None:
        return JSONResponse({"error": "Path is required"}, status_code=400)
    try:
        inspection = await asyncio.to_thread(
            inspect_folder, target, Path(resolve_notebook_dir())
        )
    except LocationError as e:
        return _location_error(e)
    return JSONResponse(asdict(inspection))


async def set_notebook_location(request: Request) -> JSONResponse:
    data = await request.json()
    target = _path_from(data)
    if target is None:
        return JSONResponse({"error": "Path is required"}, status_code=400)
    try:
        mode = MergeMode(data.get("mode") or MergeMode.MERGE)
    except ValueError:
        return JSONResponse({"error": "Unknown mode"}, status_code=400)
    if _switch_lock.locked():
        return JSONResponse(
            {"error": "The notebook is already moving", "code": "busy"},
            status_code=409,
        )
    async with _switch_lock:
        try:
            report = await switch_notebook(target, mode)
        except LocationError as e:
            return _location_error(e)
        except OSError as e:
            logger.error(f"Moving the notebook failed: {traceback.format_exc()}")
            return JSONResponse({"error": str(e), "code": "io_error"}, status_code=500)
    logger.info(f"Notebook now at {target}")
    return JSONResponse({"report": report.to_dict(), "status": _status()})


async def open_notebook_folder(request: Request) -> JSONResponse:
    vault = Path(resolve_notebook_dir())
    if not vault.is_dir():
        return JSONResponse({"error": "Notebook folder not found"}, status_code=404)
    match platform.system():
        case "Windows":
            command = ["explorer", str(vault)]
        case "Darwin":
            command = ["open", str(vault)]
        case _:
            command = ["xdg-open", str(vault)]
    try:
        subprocess.Popen(command)
    except OSError as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return JSONResponse({"status": "success"})


# The vault browser: read-only views, plus restoring an earlier version.


def _vault() -> Path:
    return Path(resolve_notebook_dir()).resolve()


def _browser_error(e: Exception) -> JSONResponse:
    return JSONResponse({"error": str(e)}, status_code=400)


def _commit_json(commit: Commit) -> dict:
    return {
        "sha": commit.sha,
        "subject": commit.subject,
        "author": commit.author,
        "date": commit.date,
        "device": commit.device,
        "chat": next(
            (
                line[len("Chat: ") :].strip()
                for line in commit.body.splitlines()
                if line.startswith("Chat: ")
            ),
            None,
        ),
    }


async def list_vault_files(request: Request) -> JSONResponse:
    vault = _vault()
    if not vault.is_dir():
        return JSONResponse({"files": [], "truncated": False})
    files, truncated = await asyncio.to_thread(vault_browser.list_files, vault)
    return JSONResponse(
        {
            "files": [
                {
                    "path": f.path,
                    "size": f.size,
                    "modified": f.modified,
                    "conflict": f.conflict,
                    "onlineOnly": f.online_only,
                }
                for f in files
            ],
            "truncated": truncated,
        }
    )


def _page(vault: Path, rel: str, include_backlinks: bool) -> dict:
    full = vault_browser.page_path(vault, rel)
    if not full.is_file():
        raise FileNotFoundError(rel)
    text = vault_browser.read_text(full)
    files, _ = vault_browser.list_files(vault)
    index = vault_browser.LinkIndex([f.path for f in files])
    path = full.relative_to(vault).as_posix()
    return {
        "path": path,
        "content": text,
        "size": full.stat().st_size,
        "modified": full.stat().st_mtime,
        "links": vault_browser.page_links(text, path, index) if text else {},
        "backlinks": vault_browser.backlinks(vault, path, index)
        if include_backlinks
        else None,
    }


async def get_vault_page(request: Request) -> JSONResponse:
    rel = request.query_params.get("path", "")
    try:
        include_backlinks = request.query_params.get("backlinks") != "0"
        return JSONResponse(
            await asyncio.to_thread(_page, _vault(), rel, include_backlinks)
        )
    except vault_browser.BrowserError as e:
        return _browser_error(e)
    except FileNotFoundError:
        return JSONResponse({"error": "Page not found"}, status_code=404)


class VaultEdit(BaseModel):
    path: str
    original: str
    content: str


_edit_lock = asyncio.Lock()


def _save_note(vault: Path, edit: VaultEdit) -> tuple[int, dict[str, object]]:
    full = vault_browser.page_path(vault, edit.path)
    if full.suffix.lower() != ".md" or not full.is_file():
        return 400, {"saved": False}
    if (
        len(edit.content.encode("utf-8")) > vault_browser.MAX_PAGE_BYTES
        or "\x00" in edit.content
    ):
        return 422, {"saved": False}
    if full.stat().st_size > vault_browser.MAX_PAGE_BYTES:
        return 409, {"saved": False}
    raw = full.read_bytes()
    if b"\x00" in raw or raw != edit.original.encode("utf-8"):
        return 409, {"saved": False}
    atomic_write_text(full, edit.content)
    payload: dict[str, object] = {"saved": True}
    try:
        files, _ = vault_browser.list_files(vault)
        index = vault_browser.LinkIndex([f.path for f in files])
        path = full.relative_to(vault).as_posix()
        payload["links"] = (
            vault_browser.page_links(edit.content, path, index) if edit.content else {}
        )
        payload["modified"] = full.stat().st_mtime
    except OSError:
        pass
    return 200, payload


async def save_vault_page(request: Request) -> JSONResponse:
    try:
        edit = VaultEdit.model_validate_json(await request.body())
        async with _edit_lock:
            status, payload = await asyncio.to_thread(_save_note, _vault(), edit)
    except (ValidationError, UnicodeError, vault_browser.BrowserError):
        status, payload = 400, {"saved": False}
    except OSError:
        status, payload = 503, {"saved": False}
    return JSONResponse(payload, status_code=status)


async def search_vault(request: Request) -> JSONResponse:
    query = request.query_params.get("q", "")
    vault = _vault()
    if not vault.is_dir():
        return JSONResponse({"results": []})
    results = await asyncio.to_thread(vault_browser.search, vault, query)
    return JSONResponse({"results": results})


def _history_or_none() -> VaultHistory | None:
    history = get_history()
    if history is None or history.vault != _vault():
        return None
    return history


async def get_vault_page_history(request: Request) -> JSONResponse:
    history = _history_or_none()
    if history is None:
        return JSONResponse({"available": False, "changes": []})
    try:
        rel = history.rel_path(request.query_params.get("path", ""))
        changes = await history.page_history(rel, limit=50)
    except HistoryError as e:
        return _browser_error(e)
    return JSONResponse(
        {
            "available": True,
            "changes": [
                {**_commit_json(c.commit), "added": c.added, "deleted": c.deleted}
                for c in changes
            ],
        }
    )


async def get_vault_page_change(request: Request) -> JSONResponse:
    history = _history_or_none()
    if history is None:
        return JSONResponse({"error": "No vault history"}, status_code=404)
    try:
        rel = history.rel_path(request.query_params.get("path", ""))
        commit, patch = await history.show(request.query_params.get("rev", ""), rel)
    except HistoryError as e:
        return _browser_error(e)
    return JSONResponse({"commit": _commit_json(commit), "patch": patch})


async def restore_vault_page(request: Request) -> JSONResponse:
    history = _history_or_none()
    if history is None:
        return JSONResponse({"error": "No vault history"}, status_code=404)
    data = await request.json()
    rev = str(data.get("rev") or "").strip() if isinstance(data, dict) else ""
    raw = str(data.get("path") or "") if isinstance(data, dict) else ""
    if not rev:
        return JSONResponse({"error": "rev is required"}, status_code=400)
    try:
        vault_browser.page_path(history.vault, raw)
        rel = history.rel_path(raw)
        # The version on disk now is kept as its own commit before it is replaced.
        await history.record_outside_changes()
        commit, _ = await history.show(rev, rel)
        outcome = await history.restore(rev, rel)
    except (HistoryError, vault_browser.BrowserError) as e:
        return _browser_error(e)
    sha = await history.commit(f"Restore {rel} as it was at {commit.sha}", by_user=True)
    logger.info(f"Vault browser restored {rel} from {commit.sha}")
    return JSONResponse({"outcome": outcome, "commit": sha})


# Sharing the vault history through a Git remote (Settings › Memory › Vault).

GITHUB_VAULT_REPO = "suzent-vault"


def _remote_or_error():
    from suzent.memory.vault_remote import get_remote

    remote = get_remote()
    if remote is None:
        return None, JSONResponse(
            {"error": "Memory is not running", "code": "no_memory"}, status_code=409
        )
    return remote, None


def _remote_error(e: Exception) -> JSONResponse:
    code = getattr(e, "code", "error")
    return JSONResponse({"error": str(e), "code": code}, status_code=400)


def _used_old_sync() -> bool:
    """Whether this computer had set up the GitHub sync that this one replaced."""
    from suzent.config import USER_CONFIG_DIR

    return (USER_CONFIG_DIR / "sync_profiles.json").is_file()


async def get_vault_remote(request: Request) -> JSONResponse:
    remote, error = _remote_or_error()
    if error:
        return JSONResponse(
            {"connected": False, "available": False, "usedOldSync": _used_old_sync()}
        )
    status = await asyncio.to_thread(remote.status)
    return JSONResponse({"available": True, "usedOldSync": _used_old_sync(), **status})


async def connect_vault_remote(request: Request) -> JSONResponse:
    from suzent.memory.vault_remote import RemoteError, run_merge_agent

    remote, error = _remote_or_error()
    if error:
        return error
    data = await request.json()
    url = data.get("url") if isinstance(data, dict) else None
    if not isinstance(url, str) or not url.strip():
        return JSONResponse({"error": "A Git address is needed"}, status_code=400)
    try:
        report = await remote.connect(url, merge_agent=run_merge_agent)
    except RemoteError as e:
        return _remote_error(e)
    return JSONResponse(
        {"report": report.to_dict(), "status": await asyncio.to_thread(remote.status)},
        status_code=400 if report.outcome == "error" else 200,
    )


def _github_vault_url(name: str) -> tuple[str | None, bool]:
    """The user's private vault repository on GitHub, created if missing.

    Returns (clone URL, whether the Suzent GitHub app must be installed first).
    """
    from suzent.sync.github_api import (
        GitHubApiError,
        create_private_repo,
        get_authenticated_user,
        repo_exists,
        resolve_github_token,
    )

    token = resolve_github_token()
    if not token:
        raise PermissionError("Sign in with GitHub first")
    user = get_authenticated_user(token)
    try:
        if not repo_exists(token, user, name):
            create_private_repo(token, name, description="Suzent memory vault")
    except GitHubApiError as e:
        if "403" in str(e):
            return None, True
        raise
    return f"https://github.com/{user}/{name}.git", False


async def connect_vault_github(request: Request) -> JSONResponse:
    from suzent.memory.vault_remote import RemoteError, run_merge_agent
    from suzent.sync.github_device_flow import GITHUB_APP_INSTALL_URL

    remote, error = _remote_or_error()
    if error:
        return error
    data = await request.json()
    name = (data.get("name") if isinstance(data, dict) else None) or GITHUB_VAULT_REPO
    try:
        url, install = await asyncio.to_thread(_github_vault_url, str(name).strip())
    except PermissionError as e:
        return JSONResponse({"error": str(e), "code": "signin"}, status_code=401)
    except Exception as e:
        return _remote_error(e)
    if install or not url:
        return JSONResponse(
            {
                "error": "Install the Suzent app on your GitHub account first",
                "code": "install_app",
                "installUrl": GITHUB_APP_INSTALL_URL,
            },
            status_code=409,
        )
    try:
        report = await remote.connect(url, merge_agent=run_merge_agent)
    except RemoteError as e:
        return _remote_error(e)
    return JSONResponse(
        {"report": report.to_dict(), "status": await asyncio.to_thread(remote.status)},
        status_code=400 if report.outcome == "error" else 200,
    )


async def disconnect_vault_remote(request: Request) -> JSONResponse:
    remote, error = _remote_or_error()
    if error:
        return error
    await remote.disconnect()
    return JSONResponse({"status": await asyncio.to_thread(remote.status)})


async def sync_vault_remote(request: Request) -> JSONResponse:
    from suzent.memory.vault_remote import sync_now

    remote, error = _remote_or_error()
    if error:
        return error
    data = await request.json() if await request.body() else {}
    push_secrets = bool(data.get("pushSecrets")) if isinstance(data, dict) else False
    report = await sync_now(push_secrets=push_secrets)
    return JSONResponse(
        {"report": report.to_dict(), "status": await asyncio.to_thread(remote.status)}
    )
