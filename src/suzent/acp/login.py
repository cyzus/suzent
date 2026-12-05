"""Interactive terminal pairing and per-client local credential storage."""

import asyncio
import base64
import contextlib
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from suzent.acp.pairing import private_write
from suzent.client.base import AsyncBaseClient, ClientError, _is_loopback_url


def _windows_protect(data: bytes, *, decrypt: bool = False) -> bytes:
    """Bind a credential to the current Windows user using DPAPI."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    target = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    ]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not function(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)
    ):
        raise OSError("Windows credential protection failed")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        kernel.LocalFree(target.data)


def _credential_file(target: str, client_name: str) -> Path:
    from suzent.config import USER_CONFIG_DIR

    key = hashlib.sha256(f"{target}\n{client_name}".encode()).hexdigest()
    return USER_CONFIG_DIR / "acp_credentials" / f"{key}.json"


def credential_path(base_url: str, client_name: str) -> Path:
    # Every local backend shares one grant store, and the loopback port changes
    # between launches, so a local credential is keyed to "this machine".
    target = "loopback" if _is_loopback_url(base_url) else base_url.rstrip("/")
    return _credential_file(target, client_name)


def _legacy_credential_path(base_url: str, client_name: str) -> Path:
    return _credential_file(base_url.rstrip("/"), client_name)


def approval_url(base_url: str, request_id: str) -> str:
    return f"{base_url.rstrip('/')}/acp/approve/{request_id}"


def open_in_browser(url: str) -> bool:
    """Open *url* in the default browser; False when there is no desktop to show it."""
    # Not `webbrowser`: its launchers inherit stdout, and under `suzent acp`
    # stdout is the JSON-RPC stream the editor is parsing.
    if sys.platform == "win32":
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return True
        except OSError:
            return False
    if sys.platform == "darwin":
        command = ["open", url]
    elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        if not (opener := shutil.which("xdg-open")):
            return False
        command = [opener, url]
    else:
        return False
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False
    try:
        return process.wait(timeout=5) == 0
    except subprocess.TimeoutExpired:
        return True


def save_credential(path: Path, token: str) -> None:
    if os.name == "nt":
        private_write(
            path, {"dpapi": base64.b64encode(_windows_protect(token.encode())).decode()}
        )
    else:
        private_write(path, {"token": token})


def load_credential(base_url: str, client_name: str) -> str:
    return _read_credential(credential_path(base_url, client_name)) or (
        _read_credential(_legacy_credential_path(base_url, client_name))
    )


def _read_credential(path: Path) -> str:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if os.name == "nt":
            return _windows_protect(
                base64.b64decode(value["dpapi"]), decrypt=True
            ).decode()
        return str(value.get("token") or "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


async def terminal_login(
    base_url: str | None,
    client_name: str,
    *,
    report: Callable[[str], None],
    open_url: Callable[[str], bool] | None = open_in_browser,
    timeout: float = 300.0,
) -> int:
    client = AsyncBaseClient(base_url)
    request_id = ""
    completed = False
    secret = secrets.token_urlsafe(32)
    headers = {"Authorization": f"Bearer {secret}"}
    try:
        if not _is_loopback_url(client.base_url):
            report("ACP pairing requires a local Suzent backend.")
            return 1
        if (
            not client_name.strip()
            or len(client_name) > 100
            or any(ord(c) < 32 or ord(c) == 127 for c in client_name)
        ):
            report("Invalid ACP client name.")
            return 1
        pending = await client.post(
            "/acp/auth/pair", json={"client_name": client_name}, headers=headers
        )
        request_id = pending["request_id"]
        url = approval_url(client.base_url, request_id)
        opened = False
        if open_url is not None:
            with contextlib.suppress(Exception):
                opened = await asyncio.to_thread(open_url, url)
        where = (
            "Opened the approval page in your browser"
            if opened
            else "Open this page in a browser on this computer to approve"
        )
        report(
            f"{where}: {url}\n"
            f"Approve {client_name!r} only if the page shows the code {pending['code']}\n"
            "You can also approve it in Suzent → Settings → External Agents → Editor connections.\n"
            "This grants access to conversations created by this authorization and their workspace tools.\n"
            "Waiting for approval; press Ctrl+C to cancel."
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = await client.post(
                f"/acp/auth/requests/{request_id}/collect", headers=headers
            )
            if result["status"] == "approved":
                save_credential(credential_path(client.base_url, client_name), secret)
                completed = True
                report(
                    "Suzent authorization saved. Return to your editor and reconnect."
                )
                return 0
            if result["status"] == "denied":
                report("Authorization was declined in Suzent.")
                return 1
            await asyncio.sleep(1)
        report("Authorization expired. Run login again to request approval.")
        return 1
    except (ClientError, httpx.HTTPError):
        report(
            "Cannot complete pairing. Start Suzent (or run `suzent serve`), open Settings → External Agents, and try again."
        )
        return 1
    except (OSError, ValueError, KeyError):
        report("Could not save or validate the ACP authorization. Please try again.")
        return 1
    finally:
        if request_id and not completed:
            with contextlib.suppress(ClientError, httpx.HTTPError):
                await client.post(
                    f"/acp/auth/requests/{request_id}/cancel", headers=headers
                )
        await client.aclose()
