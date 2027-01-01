"""In-process CuaDriver runtime adapter, cross-platform app resolver, and same-origin capture."""

from __future__ import annotations

import asyncio
import base64
import ctypes
import importlib
import inspect
import io
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import weakref
import webbrowser
from collections.abc import AsyncIterator, Collection, Iterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from suzent.desktop.elements import (
    MAX_TABLE_ELEMENTS,
    THUMB_HEIGHT,
    THUMB_WIDTH,
    CaptureRegion,
    DesktopFrame,
    ElementStore,
    ElementTable,
    TrackedElement,
    clean_ui_text,
    is_browser_app_name,
    normalize_role,
)
from suzent.logger import get_logger
from suzent.tools.desktop_overlay import emit_desktop_overlay

logger = get_logger(__name__)

_APP_CATALOG_TTL_SECONDS = 120.0
# After waiting for a window's accessibility tree to fill in changed nothing, how
# long to go without waiting again. Later observations still read the tree.
_WAKEUP_RETRY_SECONDS = 5.0
_UNINSTALL_WORDS = ("uninstall", "uninst", "卸载", "移除")
_HELPER_EXE_WORDS = (
    "crashhandler",
    "crashreport",
    "crashsender",
    "prereq",
    "vcredist",
    "dxsetup",
    "dotnet",
    "redist",
    "updater",
    "easyanticheat",
    "battleye",
)


def _pick_install_location_exe(display_name: str, install_dir_raw: str) -> str | None:
    """Resolve the primary application ``.exe`` inside a Registry ``InstallLocation`` folder.

    Steam, GOG, Epic, and many standalone Windows installers set ``DisplayIcon`` to an ``.ico``
    asset while pointing ``InstallLocation`` at the directory containing ``<App>.exe``.
    """
    raw_dir = (install_dir_raw or "").strip().strip('"')
    if not raw_dir:
        return None
    folder = Path(raw_dir)
    if not folder.is_dir():
        return None
    try:
        candidates = [p for p in folder.glob("*.exe") if p.is_file()]
    except OSError:
        return None
    if not candidates:
        return None

    disp_norm = _norm_key(display_name)
    scored: list[tuple[int, str]] = []
    for exe in candidates:
        exe_str = str(exe)
        stem_low = exe.stem.lower()
        if _is_uninstaller(display_name, exe_str) or any(
            w in stem_low for w in _HELPER_EXE_WORDS
        ):
            continue
        stem_norm = _norm_key(exe.stem)
        if disp_norm and stem_norm == disp_norm:
            rank = 0
        elif disp_norm and (disp_norm in stem_norm or stem_norm in disp_norm):
            rank = 10 + abs(len(stem_norm) - len(disp_norm))
        else:
            rank = 100 + len(stem_norm)
        scored.append((rank, exe_str))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0])
    return scored[0][1]


# Process-wide per-event-loop mutex serializing physical OS focus/mouse/keyboard
# operations across sessions (including focus-changing observations of minimized windows).
# Re-entrant within the same asyncio Task context via `_PHYSICAL_LOCK_HELD`.
_PHYSICAL_INPUT_LOCKS: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, asyncio.Lock
] = weakref.WeakKeyDictionary()
_FALLBACK_PHYSICAL_INPUT_LOCK = asyncio.Lock()
_PHYSICAL_LOCK_HELD: ContextVar[bool] = ContextVar(
    "_suzent_physical_input_lock_held", default=False
)


def get_physical_input_lock() -> asyncio.Lock:
    """Return the shared lock guarding physical OS focus/mouse/keyboard operations on the running loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return _FALLBACK_PHYSICAL_INPUT_LOCK
    lock = _PHYSICAL_INPUT_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _PHYSICAL_INPUT_LOCKS[loop] = lock
    return lock


@asynccontextmanager
async def acquire_physical_input_lock() -> AsyncIterator[None]:
    """Acquire the process-wide physical input lock (re-entrant within the current task)."""
    if _PHYSICAL_LOCK_HELD.get():
        yield
        return
    async with get_physical_input_lock():
        tok = _PHYSICAL_LOCK_HELD.set(True)
        try:
            yield
        finally:
            _PHYSICAL_LOCK_HELD.reset(tok)


_BLOCKED_SHELL_STEMS: frozenset[str] = frozenset(
    {
        "cmd",
        "powershell",
        "pwsh",
        "powershell_ise",
        "wt",
        "windowsterminal",
        "openconsole",
        "conhost",
        "wsl",
        "wslhost",
        "bash",
        "sh",
        "zsh",
        "fish",
        "ksh",
        "csh",
        "tcsh",
        "dash",
        "regedit",
        "regedt32",
        "mshta",
        "wscript",
        "cscript",
        "rundll32",
        "mmc",
        "terminal",
        "iterm",
        "iterm2",
        "alacritty",
        "kitty",
        "wezterm",
        "wezterm-gui",
        "hyper",
        "warp",
        "ghostty",
        "rio",
        "tabby",
        "mintty",
        "putty",
        "konsole",
        "gnome-terminal",
        "gnome-terminal-server",
        "xfce4-terminal",
        "lxterminal",
        "mate-terminal",
        "tilix",
        "terminator",
        "xterm",
        "urxvt",
        "foot",
    }
)

_BLOCKED_SHELL_DISPLAY_RE = re.compile(
    r"(?:"
    r"\b(?:"
    r"command\s+prompt|windows\s+powershell|powershell(?:\s+\d[\w.-]*)?|pwsh|"
    r"windows\s+terminal|git\s+bash|git\s+cmd|registry\s+editor|"
    r"com\.apple\.terminal|com\.googlecode\.iterm2|microsoft\.windowsterminal|"
    r"dev\.warp\.warp|org\.alacritty|net\.kovidgoyal\.kitty|"
    r"com\.github\.wez\.wezterm|com\.mitchellh\.ghostty"
    r")\b|"
    r"^(?:命令提示符|终端|注册表编辑器)$"
    r")",
    re.IGNORECASE,
)


def is_blocked_shell_identity(*values: str | None) -> bool:
    """Return True when any process/executable/display/AUMID/bundle string identifies a terminal or interpreter."""
    for val in values:
        if not val:
            continue
        raw = val.strip().strip('"').strip("'")
        if not raw:
            continue
        low = raw.lower()
        stem = Path(raw).stem.lower()
        if stem.endswith(".exe"):
            stem = stem[:-4]
        if stem in _BLOCKED_SHELL_STEMS or low in _BLOCKED_SHELL_STEMS:
            return True
        if _BLOCKED_SHELL_DISPLAY_RE.search(raw):
            return True
    return False


def is_blocked_shell_spec(spec: InstalledAppSpec | None) -> bool:
    if spec is None:
        return False
    arg_tails = [a.rsplit(".", 1)[-1] for a in spec.args if "." in a]
    return is_blocked_shell_identity(
        spec.process_stem,
        spec.path,
        spec.display_name,
        spec.bundle_id,
        *spec.args,
        *arg_tails,
    )


def is_blocked_shell_window(win: WindowSummary | None) -> bool:
    if win is None:
        return False
    return is_blocked_shell_identity(win.app_name)


# Background OS overlay/helper windows that cover the full screen with transparent
# layers and must never be mistaken for the user's active application window.
_IGNORED_OVERLAY_APPS: frozenset[str] = frozenset(
    {
        "nvidia overlay.exe",
        "textinputhost.exe",
        "asmonitorcontrol.exe",
        "ashotplugctrl.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "lockapp.exe",
        "widgets.exe",
        "gamebar.exe",
        "gamebarftserver.exe",
    }
)


class DesktopUnavailableError(RuntimeError):
    """Raised when ``cua-driver`` is not installed or no GUI session is available."""


class DesktopToolError(RuntimeError):
    """A ``cua_driver`` tool call that failed or was refused, with its structured code."""

    def __init__(self, message: str, *, tool: str, error_code: str | None) -> None:
        super().__init__(message)
        self.tool = tool
        self.error_code = error_code


@dataclass(frozen=True)
class InstalledAppSpec:
    """An installed or running app as ``cua_driver`` ``list_apps`` reports it."""

    display_name: str
    process_stem: str
    launch_path: str | None = None
    bundle_id: str | None = None
    pid: int | None = None
    path: str | None = None
    args: tuple[str, ...] = ()


_DRIVER_PASSWORD_LABEL_RE = re.compile(
    r"(?:\b(?:password|passcode|passphrase|pin|cvv|cvc|otp|2fa|totp|secret|api[_\s-]*key|private[_\s-]*key|seed\s*phrase)\b|"
    r"密码|口令|验证码|安全码|私钥|助记词)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FocusedControlInfo:
    """OS-reported keyboard-focused accessibility control for targetless typing validation."""

    role: str
    label: str
    is_password: bool = False


def _inspect_win32_focused_control(
    expected_window_id: int | None = None,
) -> FocusedControlInfo | None:
    """Query Win32 UI Automation ``GetFocusedElement`` + ``ES_PASSWORD`` style bit."""
    if os.name != "nt":
        return None
    try:
        user32 = ctypes.windll.user32
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        if expected_window_id and fg_hwnd and fg_hwnd != int(expected_window_id):
            return None

        # Check Win32 GUIThreadInfo `hwndFocus` `ES_PASSWORD` (`0x0020`) bit as a baseline defense.
        es_password = False
        if fg_hwnd:

            class _RECT(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            class _GUITHREADINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_uint32),
                    ("flags", ctypes.c_uint32),
                    ("hwndActive", ctypes.c_void_p),
                    ("hwndFocus", ctypes.c_void_p),
                    ("hwndCapture", ctypes.c_void_p),
                    ("hwndMenuOwner", ctypes.c_void_p),
                    ("hwndMoveSize", ctypes.c_void_p),
                    ("hwndCaret", ctypes.c_void_p),
                    ("rcCaret", _RECT),
                ]

            tid = int(user32.GetWindowThreadProcessId(ctypes.c_void_p(fg_hwnd), None))
            gti = _GUITHREADINFO()
            gti.cbSize = ctypes.sizeof(_GUITHREADINFO)
            if (
                tid
                and user32.GetGUIThreadInfo(tid, ctypes.byref(gti))
                and gti.hwndFocus
            ):
                cls_buf = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(ctypes.c_void_p(gti.hwndFocus), cls_buf, 64)
                if "edit" in cls_buf.value.lower():
                    style = int(
                        user32.GetWindowLongW(ctypes.c_void_p(gti.hwndFocus), -16)
                    )
                    if style & 0x0020:
                        es_password = True

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class _VARIANT(ctypes.Structure):
            _fields_ = [
                ("vt", ctypes.c_ushort),
                ("r1", ctypes.c_ushort),
                ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort),
                ("val", ctypes.c_longlong),
                ("pad", ctypes.c_longlong),
            ]

        clsid_uia = _GUID(
            0xFF48DBA4,
            0x60EF,
            0x4201,
            (ctypes.c_ubyte * 8)(0xAA, 0x87, 0x54, 0x10, 0x3E, 0xEF, 0x59, 0x4E),
        )
        iid_uia = _GUID(
            0x30CBE57D,
            0xD9D0,
            0x452A,
            (ctypes.c_ubyte * 8)(0xAB, 0x13, 0x7A, 0xC5, 0xAC, 0x48, 0x25, 0xEE),
        )
        ole32 = ctypes.windll.ole32
        oleaut32 = ctypes.windll.oleaut32
        hr_init = int(ole32.CoInitializeEx(None, 2))
        uia = ctypes.c_void_p()
        try:
            hr = int(
                ole32.CoCreateInstance(
                    ctypes.byref(clsid_uia),
                    None,
                    1,
                    ctypes.byref(iid_uia),
                    ctypes.byref(uia),
                )
            )
            if hr != 0 or not uia.value:
                return None
            vt = ctypes.cast(
                ctypes.cast(uia, ctypes.POINTER(ctypes.c_void_p))[0],
                ctypes.POINTER(ctypes.c_void_p),
            )
            release_uia = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
            get_focused = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
            )(vt[8])
            focused = ctypes.c_void_p()
            try:
                if (
                    int(get_focused(uia, ctypes.byref(focused))) != 0
                    or not focused.value
                ):
                    return None
                ev = ctypes.cast(
                    ctypes.cast(focused, ctypes.POINTER(ctypes.c_void_p))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                release_el = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(ev[2])
                get_prop = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.c_int,
                    ctypes.POINTER(_VARIANT),
                )(ev[10])
                try:

                    def _read_bstr(prop_id: int) -> str:
                        v = _VARIANT()
                        try:
                            if (
                                int(get_prop(focused, prop_id, ctypes.byref(v))) == 0
                                and v.vt == 8
                                and v.val
                            ):
                                return ctypes.wstring_at(v.val).strip()
                            return ""
                        finally:
                            oleaut32.VariantClear(ctypes.byref(v))

                    v_pw = _VARIANT()
                    uia_pw = False
                    try:
                        if (
                            int(get_prop(focused, 30019, ctypes.byref(v_pw))) == 0
                            and v_pw.vt == 11
                        ):
                            uia_pw = bool(v_pw.val & 0xFFFF)
                    finally:
                        oleaut32.VariantClear(ctypes.byref(v_pw))

                    v_ct = _VARIANT()
                    ctrl_type = 0
                    try:
                        if int(get_prop(focused, 30003, ctypes.byref(v_ct))) == 0:
                            ctrl_type = int(v_ct.val & 0xFFFFFFFF)
                    finally:
                        oleaut32.VariantClear(ctypes.byref(v_ct))

                    name = _read_bstr(30005)
                    auto_id = _read_bstr(30011)
                    help_txt = _read_bstr(30013)
                    loc_type = _read_bstr(30004)
                    label = " ".join(p for p in (name, auto_id, help_txt) if p).strip()
                    is_pw = es_password or uia_pw
                    role = (
                        "securetextfield"
                        if is_pw
                        else (
                            "textfield"
                            if ctrl_type == 50004
                            else (loc_type or "control")
                        )
                    )
                    return FocusedControlInfo(
                        role=normalize_role(role),
                        label=label,
                        is_password=is_pw,
                    )
                finally:
                    release_el(focused)
            finally:
                release_uia(uia)
        finally:
            if hr_init in (0, 1):
                ole32.CoUninitialize()
    except Exception:
        return None


def _macos_focused_window_frame(pid: int) -> tuple[float, float, float, float] | None:
    """Frame of the window that receives ``pid``'s keystrokes, in screen points."""
    if sys.platform != "darwin":
        return None
    ax = ctypes.CDLL(
        "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
    )
    cf = ctypes.CDLL(
        "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
    )
    ref = ctypes.c_void_p
    cf.CFStringCreateWithCString.restype = ref
    cf.CFStringCreateWithCString.argtypes = [ref, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFRelease.argtypes = [ref]
    ax.AXUIElementCreateApplication.restype = ref
    ax.AXUIElementCreateApplication.argtypes = [ctypes.c_int32]
    ax.AXUIElementSetMessagingTimeout.argtypes = [ref, ctypes.c_float]
    ax.AXUIElementCopyAttributeValue.argtypes = [ref, ref, ctypes.POINTER(ref)]
    ax.AXValueGetValue.restype = ctypes.c_bool
    ax.AXValueGetValue.argtypes = [ref, ctypes.c_uint32, ref]

    owned: list[int] = []

    def _copy(element: int, name: bytes) -> int | None:
        key = cf.CFStringCreateWithCString(None, name, 0x08000100)  # UTF-8
        owned.append(key)
        out = ref()
        if ax.AXUIElementCopyAttributeValue(element, key, ctypes.byref(out)) != 0:
            return None
        if out.value:
            owned.append(out.value)
        return out.value

    def _pair(value: int | None, kind: int) -> tuple[float, float] | None:
        pair = (ctypes.c_double * 2)()
        if not value or not ax.AXValueGetValue(value, kind, pair):
            return None
        return pair[0], pair[1]

    try:
        app = ax.AXUIElementCreateApplication(pid)
        if not app:
            return None
        owned.append(app)
        ax.AXUIElementSetMessagingTimeout(app, 0.5)
        window = _copy(app, b"AXFocusedWindow")
        if not window:
            return None
        ax.AXUIElementSetMessagingTimeout(window, 0.5)
        origin = _pair(_copy(window, b"AXPosition"), 1)
        size = _pair(_copy(window, b"AXSize"), 2)
        return (*origin, *size) if origin and size else None
    finally:
        for item in reversed(owned):
            cf.CFRelease(item)


def _win32_active_window_of_thread(window_id: int) -> int | None:
    """The active window on the UI thread that owns ``window_id``."""
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class _GuiThreadInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("hwndActive", wintypes.HWND),
            ("hwndOthers", wintypes.HWND * 5),
            ("rcCaret", wintypes.RECT),
        ]

    user32 = ctypes.WinDLL("user32")
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    thread = user32.GetWindowThreadProcessId(window_id, None)
    info = _GuiThreadInfo(cbSize=ctypes.sizeof(_GuiThreadInfo))
    if not thread or not user32.GetGUIThreadInfo(thread, ctypes.byref(info)):
        return None
    return info.hwndActive


def _inspect_macos_focused_control() -> FocusedControlInfo | None:
    if sys.platform != "darwin":
        return None
    script = (
        'tell application "System Events"\n'
        "  set fp to first application process whose frontmost is true\n"
        '  set fe to value of attribute "AXFocusedUIElement" of fp\n'
        '  set r to ""\n'
        '  set sr to ""\n'
        '  set t to ""\n'
        '  set d to ""\n'
        '  try\n    set r to value of attribute "AXRole" of fe\n  end try\n'
        '  try\n    set sr to value of attribute "AXSubrole" of fe\n  end try\n'
        '  try\n    set t to value of attribute "AXTitle" of fe\n  end try\n'
        '  try\n    set d to value of attribute "AXDescription" of fe\n  end try\n'
        '  return r & "\\t" & sr & "\\t" & t & "\\t" & d\n'
        "end tell"
    )
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        parts = proc.stdout.rstrip("\r\n").split("\t")
        role_raw = parts[0] if len(parts) > 0 else ""
        subrole_raw = parts[1] if len(parts) > 1 else ""
        title_raw = parts[2] if len(parts) > 2 else ""
        desc_raw = parts[3] if len(parts) > 3 else ""
        is_pw = "securetextfield" in f"{role_raw} {subrole_raw}".lower()
        label = " ".join(p.strip() for p in (title_raw, desc_raw) if p.strip())
        return FocusedControlInfo(
            role="securetextfield" if is_pw else normalize_role(role_raw),
            label=label,
            is_password=is_pw,
        )
    except Exception:
        return None


def _inspect_linux_focused_control_ctypes() -> FocusedControlInfo | None:
    """Inspect Linux AT-SPI2 focus directly via ``libatspi.so.0`` C ABI without PyGObject."""
    from collections import deque

    try:
        atspi = ctypes.CDLL("libatspi.so.0")
        gobject = ctypes.CDLL("libgobject-2.0.so.0")
        glib = ctypes.CDLL("libglib-2.0.so.0")
    except OSError:
        return None

    class _GEnumValue(ctypes.Structure):
        _fields_ = [
            ("value", ctypes.c_int),
            ("value_name", ctypes.c_char_p),
            ("value_nick", ctypes.c_char_p),
        ]

    gobject.g_type_class_ref.argtypes = [ctypes.c_size_t]
    gobject.g_type_class_ref.restype = ctypes.c_void_p
    gobject.g_type_class_unref.argtypes = [ctypes.c_void_p]
    gobject.g_type_class_unref.restype = None
    gobject.g_enum_get_value_by_nick.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    gobject.g_enum_get_value_by_nick.restype = ctypes.POINTER(_GEnumValue)
    gobject.g_object_unref.argtypes = [ctypes.c_void_p]
    gobject.g_object_unref.restype = None
    glib.g_free.argtypes = [ctypes.c_void_p]
    glib.g_free.restype = None
    glib.g_error_free.argtypes = [ctypes.c_void_p]
    glib.g_error_free.restype = None

    atspi.atspi_init.argtypes = []
    atspi.atspi_init.restype = ctypes.c_int
    atspi.atspi_state_type_get_type.argtypes = []
    atspi.atspi_state_type_get_type.restype = ctypes.c_size_t
    atspi.atspi_get_desktop.argtypes = [ctypes.c_int]
    atspi.atspi_get_desktop.restype = ctypes.c_void_p
    atspi.atspi_accessible_get_child_count.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    atspi.atspi_accessible_get_child_count.restype = ctypes.c_int
    atspi.atspi_accessible_get_child_at_index.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    atspi.atspi_accessible_get_child_at_index.restype = ctypes.c_void_p
    atspi.atspi_accessible_get_state_set.argtypes = [ctypes.c_void_p]
    atspi.atspi_accessible_get_state_set.restype = ctypes.c_void_p
    atspi.atspi_state_set_contains.argtypes = [ctypes.c_void_p, ctypes.c_int]
    atspi.atspi_state_set_contains.restype = ctypes.c_int
    atspi.atspi_accessible_get_role_name.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    atspi.atspi_accessible_get_role_name.restype = ctypes.c_void_p
    atspi.atspi_accessible_get_name.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    atspi.atspi_accessible_get_name.restype = ctypes.c_void_p
    atspi.atspi_accessible_get_description.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    atspi.atspi_accessible_get_description.restype = ctypes.c_void_p

    if int(atspi.atspi_init()) > 1:
        return None

    enum_cls = gobject.g_type_class_ref(atspi.atspi_state_type_get_type())
    if not enum_cls:
        return None
    try:
        ev_active = gobject.g_enum_get_value_by_nick(enum_cls, b"active")
        ev_focused = gobject.g_enum_get_value_by_nick(enum_cls, b"focused")
        if not ev_active or not ev_focused:
            return None
        st_active = int(ev_active.contents.value)
        st_focused = int(ev_focused.contents.value)
    finally:
        gobject.g_type_class_unref(enum_cls)

    owned_gobjects: list[int] = []

    def _clear_err(err: ctypes.c_void_p) -> None:
        if err.value:
            glib.g_error_free(err)

    def _child_count(node_ptr: int) -> int:
        err = ctypes.c_void_p()
        cnt = int(atspi.atspi_accessible_get_child_count(node_ptr, ctypes.byref(err)))
        _clear_err(err)
        return max(0, cnt)

    def _child_at(node_ptr: int, idx: int) -> int:
        err = ctypes.c_void_p()
        ch = atspi.atspi_accessible_get_child_at_index(node_ptr, idx, ctypes.byref(err))
        _clear_err(err)
        if ch:
            owned_gobjects.append(int(ch))
            return int(ch)
        return 0

    def _has_state(node_ptr: int, state_val: int) -> bool:
        ss = atspi.atspi_accessible_get_state_set(node_ptr)
        if not ss:
            return False
        try:
            return bool(atspi.atspi_state_set_contains(ss, state_val))
        finally:
            gobject.g_object_unref(ss)

    def _read_gstr(fn: Any, node_ptr: int) -> str:
        err = ctypes.c_void_p()
        s_ptr = fn(node_ptr, ctypes.byref(err))
        _clear_err(err)
        if not s_ptr:
            return ""
        try:
            return ctypes.string_at(s_ptr).decode("utf-8", errors="ignore").strip()
        finally:
            glib.g_free(s_ptr)

    try:
        desktop = atspi.atspi_get_desktop(0)
        if not desktop:
            return None
        owned_gobjects.append(int(desktop))
        active_windows: list[int] = []
        for i in range(_child_count(int(desktop))):
            app = _child_at(int(desktop), i)
            if not app:
                continue
            for wi in range(_child_count(app)):
                win_node = _child_at(app, wi)
                if win_node and (
                    _has_state(win_node, st_active) or _has_state(win_node, st_focused)
                ):
                    active_windows.append(win_node)

        for root in active_windows:
            queue: deque[int] = deque([root])
            visited = 0
            while queue and visited < 2000:
                node = queue.popleft()
                visited += 1
                if _has_state(node, st_focused):
                    role_name = _read_gstr(
                        atspi.atspi_accessible_get_role_name, node
                    ).lower()
                    name = _read_gstr(atspi.atspi_accessible_get_name, node)
                    desc = _read_gstr(atspi.atspi_accessible_get_description, node)
                    is_pw = "password" in role_name
                    return FocusedControlInfo(
                        role="securetextfield" if is_pw else normalize_role(role_name),
                        label=" ".join(p for p in (name, desc) if p),
                        is_password=is_pw,
                    )
                for ci in range(_child_count(node)):
                    ch = _child_at(node, ci)
                    if ch:
                        queue.append(ch)
        return None
    finally:
        for ptr in reversed(owned_gobjects):
            gobject.g_object_unref(ptr)


_LINUX_SYS_PYTHON_ATSPI_PROBE = (
    "import json\n"
    "from collections import deque\n"
    "import gi\n"
    "gi.require_version('Atspi', '2.0')\n"
    "from gi.repository import Atspi\n"
    "d = Atspi.get_desktop(0)\n"
    "roots = []\n"
    "for i in range(d.get_child_count()):\n"
    "    a = d.get_child_at_index(i)\n"
    "    if not a:\n"
    "        continue\n"
    "    for wi in range(a.get_child_count()):\n"
    "        w = a.get_child_at_index(wi)\n"
    "        st = w.get_state_set() if w else None\n"
    "        if st and (st.contains(Atspi.StateType.ACTIVE) or st.contains(Atspi.StateType.FOCUSED)):\n"
    "            roots.append(w)\n"
    "for r in roots:\n"
    "    q = deque([r])\n"
    "    v = 0\n"
    "    while q and v < 2000:\n"
    "        n = q.popleft()\n"
    "        v += 1\n"
    "        st = n.get_state_set()\n"
    "        if st and st.contains(Atspi.StateType.FOCUSED):\n"
    "            rn = (n.get_role_name() or '').lower()\n"
    "            nm = (n.get_name() or '').strip()\n"
    "            ds = (n.get_description() or '').strip()\n"
    "            print(json.dumps({'role': rn, 'label': ' '.join(p for p in (nm, ds) if p)}))\n"
    "            raise SystemExit(0)\n"
    "        for ci in range(n.get_child_count()):\n"
    "            ch = n.get_child_at_index(ci)\n"
    "            if ch:\n"
    "                q.append(ch)\n"
)


def _inspect_linux_focused_control_sys_python() -> FocusedControlInfo | None:
    """Fallback probe via system ``/usr/bin/python3`` ``python3-gi`` outside an isolated uv venv."""
    cur_exe = Path(sys.executable).resolve() if sys.executable else None
    for cand in ("/usr/bin/python3", "/bin/python3"):
        p = Path(cand)
        if not p.is_file():
            continue
        try:
            if cur_exe is not None and p.resolve() == cur_exe:
                continue
            proc = subprocess.run(
                [str(p), "-c", _LINUX_SYS_PYTHON_ATSPI_PROBE],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                obj = json.loads(proc.stdout.strip().splitlines()[-1])
                role_name = str(obj.get("role") or "").lower()
                label = str(obj.get("label") or "").strip()
                is_pw = "password" in role_name
                return FocusedControlInfo(
                    role="securetextfield" if is_pw else normalize_role(role_name),
                    label=label,
                    is_password=is_pw,
                )
        except Exception:
            continue
    return None


def _inspect_linux_focused_control() -> FocusedControlInfo | None:
    if not sys.platform.startswith("linux"):
        return None
    try:
        from collections import deque

        gi = importlib.import_module("gi")
        gi.require_version("Atspi", "2.0")
        gi_repo = importlib.import_module("gi.repository")
        Atspi = gi_repo.Atspi

        desktop = Atspi.get_desktop(0)
        active_windows: list[Any] = []
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if app is None:
                continue
            for wi in range(app.get_child_count()):
                win_node = app.get_child_at_index(wi)
                if win_node is None:
                    continue
                w_state = win_node.get_state_set()
                if w_state and (
                    w_state.contains(Atspi.StateType.ACTIVE)
                    or w_state.contains(Atspi.StateType.FOCUSED)
                ):
                    active_windows.append(win_node)

        for root in active_windows:
            queue: deque[Any] = deque([root])
            visited = 0
            while queue and visited < 2000:
                node = queue.popleft()
                visited += 1
                state = node.get_state_set()
                if state and state.contains(Atspi.StateType.FOCUSED):
                    role_name = (node.get_role_name() or "").lower()
                    name = (node.get_name() or "").strip()
                    desc = (node.get_description() or "").strip()
                    is_pw = "password" in role_name
                    return FocusedControlInfo(
                        role="securetextfield" if is_pw else normalize_role(role_name),
                        label=" ".join(p for p in (name, desc) if p),
                        is_password=is_pw,
                    )
                for ci in range(node.get_child_count()):
                    ch = node.get_child_at_index(ci)
                    if ch is not None:
                        queue.append(ch)
        return None
    except ImportError:
        pass
    except Exception:
        return None

    res = _inspect_linux_focused_control_ctypes()
    if res is not None:
        return res
    return _inspect_linux_focused_control_sys_python()


@dataclass(frozen=True)
class WindowSummary:
    """Normalized live window entry from ``cua_driver.list_windows``."""

    pid: int
    window_id: int
    app_name: str
    title: str
    x: float
    y: float
    width: float
    height: float
    minimized: bool = False

    @property
    def is_visible_geometry(self) -> bool:
        return not self.minimized and self.width > 40.0 and self.height > 40.0


def _strip_app_ext(text: str) -> str:
    s = (text or "").strip()
    low = s.lower()
    for ext in (".exe", ".app", ".lnk"):
        if low.endswith(ext) and len(s) > len(ext):
            return s[: -len(ext)]
    return s


def _norm_key(text: str) -> str:
    return re.sub(r"[\s\-_.()（）【】\[\]]+", "", (text or "").strip().lower())


_WEB_SHORTCUT_URLS: dict[str, str] = {
    "googledocs": "https://docs.google.com",
    "googledoc": "https://docs.google.com",
    "谷歌文档": "https://docs.google.com",
    "googlesheets": "https://sheets.google.com",
    "googleslides": "https://slides.google.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "youtube": "https://www.youtube.com",
    "bilibili": "https://www.bilibili.com",
    "b站": "https://www.bilibili.com",
    "overleaf": "https://www.overleaf.com",
    "arxiv": "https://arxiv.org",
}
_BARE_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z]{2,16})+(?:[/?#].*)?$",
    re.IGNORECASE,
)
_LOCAL_EXEC_SUFFIXES = (".exe", ".lnk", ".app", ".bat", ".cmd", ".msi", ".py", ".ps1")


def _resolve_web_url(query: str) -> str | None:
    q = (query or "").strip()
    if not q:
        return None
    low = q.lower()
    if low.startswith(("https://", "http://")):
        return q
    key = _norm_key(q)
    if key in _WEB_SHORTCUT_URLS:
        return _WEB_SHORTCUT_URLS[key]
    if (
        not low.endswith(_LOCAL_EXEC_SUFFIXES)
        and " " not in q
        and "\\" not in q
        and not os.path.exists(q)
        and _BARE_DOMAIN_RE.match(q)
    ):
        return f"https://{q}"
    return None


def _is_suzent_webui_window_title(title: str) -> bool:
    t = (title or "").strip()
    return (
        t == "Suzent"
        or t.startswith("Suzent -")
        or t.startswith("Suzent 和另外")
        or t.startswith("Suzent and ")
    )


def _window_hosts_suzent_active_tab(raw_elements: Any) -> bool:
    """Detect when a browser window's active web Document IS Suzent's own WebUI.

    When true, ``in_web_content=True`` nodes belong to Suzent's own chat/VoiceBar DOM
    (which echoes the user's voice command and must NEVER be clicked by CUA), whereas
    ``in_web_content != True`` nodes are the browser's native tabs, address bar, and
    toolbar controls — which remain 100% accessible so CUA can switch tabs or navigate.
    """
    has_suzent_doc = False
    suzent_markers = 0
    for e in raw_elements or ():
        role = normalize_role(getattr(e, "role", None))
        lbl = (getattr(e, "label", None) or "").strip()
        if role == "document" and lbl == "Suzent":
            has_suzent_doc = True
        elif getattr(e, "in_web_content", None) is True and lbl in {
            "Open Regent",
            "Close Sidebar",
            "Toggle right sidebar",
            "Start voice mode",
            "Stop voice mode",
            "Stop voice session",
            "SERVICE ONLINE",
            "SUZENT",
        }:
            suzent_markers += 1
        if has_suzent_doc and suzent_markers >= 2:
            return True
    return False


def _is_uninstaller(display: str, target: str) -> bool:
    combined = f"{display} {target}".lower()
    return any(word in combined for word in _UNINSTALL_WORDS)


def _scan_windows_registry_install_location_apps() -> list[InstalledAppSpec]:
    """Supplement ``cua_driver.list_apps`` on Windows with Registry ``InstallLocation`` executables.

    Steam, GOG, Epic, and standalone installers often set ``DisplayIcon`` to an ``.ico`` asset
    and omit Start Menu ``.lnk`` files (using ``steam://`` ``.url`` files instead), leaving
    ``InstallLocation`` as the sole pointer to ``<App>.exe``.
    """
    if os.name != "nt":
        return []
    items: list[InstalledAppSpec] = []
    seen: set[tuple[str, str]] = set()
    try:
        import winreg

        reg_locations = (
            (
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
            ),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
            ),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
            ),
        )
        for hive, subkey in reg_locations:
            try:
                with winreg.OpenKey(hive, subkey) as parent:
                    count = winreg.QueryInfoKey(parent)[0]
                    for idx in range(min(count, 500)):
                        try:
                            child_name = winreg.EnumKey(parent, idx)
                            with winreg.OpenKey(parent, child_name) as child:
                                disp, _ = winreg.QueryValueEx(child, "DisplayName")
                                install_loc, _ = winreg.QueryValueEx(
                                    child, "InstallLocation"
                                )
                        except OSError:
                            continue
                        disp_s = str(disp or "").strip()
                        if not disp_s:
                            continue
                        exe_path = _pick_install_location_exe(
                            disp_s, str(install_loc or "")
                        )
                        if not exe_path:
                            continue
                        stem = PureWindowsPath(exe_path).stem
                        key = (_norm_key(disp_s), exe_path.lower())
                        if key not in seen:
                            seen.add(key)
                            items.append(
                                InstalledAppSpec(
                                    display_name=disp_s,
                                    process_stem=stem or disp_s,
                                    launch_path=f'"{exe_path}"',
                                    path=exe_path,
                                )
                            )
            except OSError:
                continue
    except ImportError:
        pass
    return items


_DESKTOP_EXEC_FIELD_CODES: frozenset[str] = frozenset(
    {
        "%f",
        "%F",
        "%u",
        "%U",
        "%d",
        "%D",
        "%n",
        "%N",
        "%i",
        "%c",
        "%k",
        "%v",
        "%m",
        "@@",
        "@@u",
    }
)


def _parse_linux_desktop_exec_argv(
    exec_line: str,
) -> tuple[str, tuple[str, ...]] | None:
    """Extract ``(executable, required_args)`` from a freedesktop ``Exec=`` value."""
    raw = exec_line.strip()
    if not raw:
        return None
    try:
        tokens = shlex.split(raw, posix=True)
    except ValueError:
        if raw.startswith('"') and '"' in raw[1:]:
            q_end = raw.index('"', 1)
            tokens = [raw[1:q_end], *raw[q_end + 1 :].split()]
        elif raw.startswith("'") and "'" in raw[1:]:
            q_end = raw.index("'", 1)
            tokens = [raw[1:q_end], *raw[q_end + 1 :].split()]
        else:
            tokens = raw.split()
    idx = 0
    if idx < len(tokens) and PurePosixPath(tokens[idx]).name == "env":
        idx += 1
        while idx < len(tokens) and (
            tokens[idx].startswith("-")
            or ("=" in tokens[idx] and not tokens[idx].startswith("/"))
        ):
            idx += 1
    cleaned: list[str] = []
    had_forwarding_marker = False
    for tok in tokens[idx:]:
        if tok in _DESKTOP_EXEC_FIELD_CODES or (
            tok.startswith("%") and len(tok) == 2 and tok != "%%"
        ):
            if tok in {"@@", "@@u"}:
                had_forwarding_marker = True
            continue
        cleaned.append(tok.replace("%%", "%"))
    if had_forwarding_marker:
        cleaned = [t for t in cleaned if t != "--file-forwarding"]
    if not cleaned or not cleaned[0]:
        return None
    return cleaned[0], tuple(cleaned[1:])


def _infer_linux_process_stem(
    cmd_bin: str,
    cmd_args: tuple[str, ...],
    wm_class: str | None = None,
) -> str:
    """Derive the target application's process stem, unwrapping ``flatpak`` / ``snap`` launchers."""
    bin_stem = PurePosixPath(cmd_bin).stem
    low_stem = bin_stem.lower()
    if low_stem == "flatpak" and cmd_args:
        # e.g. `flatpak run [--branch=...] [--command=signal-desktop] org.signal.Signal`
        pos_after_run: list[str] = []
        seen_run = False
        cmd_override: str | None = None
        skip_next = False
        for a in cmd_args:
            if skip_next:
                skip_next = False
                continue
            if not seen_run:
                if a == "run":
                    seen_run = True
                continue
            if a.startswith("--command="):
                cmd_override = PurePosixPath(a.split("=", 1)[1]).stem
            elif a in {"--branch", "--arch", "--command", "-p"}:
                skip_next = True
            elif not a.startswith("-"):
                pos_after_run.append(a)
        if pos_after_run:
            app_id = pos_after_run[0]
            tail = app_id.rsplit(".", 1)[-1] if "." in app_id else app_id
            if tail:
                return tail
        if cmd_override:
            return cmd_override
    elif low_stem == "snap" and cmd_args:
        # e.g. `snap run [--flags] spotify`
        seen_run = False
        for a in cmd_args:
            if not seen_run:
                if a == "run":
                    seen_run = True
                continue
            if not a.startswith("-"):
                return a.split(":", 1)[0]
    if wm_class and low_stem in {"flatpak", "snap", "env", "sh", "bash"}:
        return wm_class
    return bin_stem


def _host_platform() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _launch_path_argv(launch_path: str) -> tuple[str, tuple[str, ...]]:
    """Split a ``list_apps`` ``launch_path`` into ``(executable, args)`` for identity checks."""
    raw = launch_path.strip()
    plat = _host_platform()
    if plat == "windows":
        if raw.startswith('"') and '"' in raw[1:]:
            end = raw.index('"', 1)
            return raw[1:end], tuple(raw[end + 1 :].split())
        exe_m = re.match(r"(.+?\.exe)(?:\s+(.*))?$", raw, re.IGNORECASE)
        if exe_m:
            return exe_m.group(1), tuple((exe_m.group(2) or "").split())
        return raw, ()
    if plat == "macos":
        return raw, ()
    parsed = _parse_linux_desktop_exec_argv(raw)
    return parsed if parsed is not None else (raw, ())


def _installed_app_from_entry(entry: dict[str, Any]) -> InstalledAppSpec | None:
    """Build a launch spec from one ``cua_driver`` ``list_apps`` entry."""
    name = str(entry.get("name") or "").strip()
    if not name or name == "<unknown>":
        return None
    launch_path = str(entry.get("launch_path") or "").strip() or None
    if _is_uninstaller(name, launch_path or ""):
        return None
    bundle_id = str(entry.get("bundle_id") or "").strip() or None
    pid = int(entry.get("pid") or 0) or None
    exe: str | None = None
    args: tuple[str, ...] = ()
    if launch_path:
        exe, args = _launch_path_argv(launch_path)
    plat = _host_platform()
    if exe is None or plat == "macos" or exe.lower().startswith("shell:"):
        stem = _strip_app_ext(PurePosixPath(launch_path).name if launch_path else name)
    elif plat == "windows":
        stem = PureWindowsPath(exe).stem
    else:
        stem = _infer_linux_process_stem(exe, args)
    return InstalledAppSpec(
        display_name=name,
        process_stem=stem or name,
        launch_path=launch_path,
        bundle_id=bundle_id,
        pid=pid,
        path=exe,
        args=args,
    )


def _explicit_launch_spec(path: str) -> InstalledAppSpec:
    """Launch spec for an executable or app bundle the caller named by its filesystem path."""
    plat = _host_platform()
    stem = (PureWindowsPath if plat == "windows" else PurePosixPath)(path).stem
    if plat == "windows":
        launch_path = f'"{path}"'
    elif plat == "macos":
        launch_path = path
    else:
        launch_path = shlex.quote(path)
    return InstalledAppSpec(stem, stem, launch_path=launch_path, path=path)


def match_installed_app(
    query: str, catalog: list[InstalledAppSpec]
) -> InstalledAppSpec | None:
    """Pick the catalog app best matching a display name (e.g. '网易云音乐', 'VS Code', 'Safari')."""
    q_key = _norm_key(_strip_app_ext((query or "").strip()))
    if not q_key:
        return None
    best: tuple[int, InstalledAppSpec] | None = None
    for spec in catalog:
        d_key = _norm_key(spec.display_name)
        s_key = _norm_key(spec.process_stem)
        initials = "".join(
            w[0].lower() for w in re.findall(r"[A-Za-z0-9]+", spec.display_name)
        )
        launchable_bias = 0 if spec.launch_path else 1
        if q_key in {d_key, s_key} or (len(q_key) >= 3 and q_key == initials):
            rank = len(d_key) * 2 + launchable_bias
        elif len(q_key) >= 2 and (
            q_key in d_key or (len(d_key) >= 3 and d_key in q_key)
        ):
            rank = 10_000 + len(d_key) * 2 + launchable_bias
        else:
            continue
        if best is None or rank < best[0]:
            best = (rank, spec)
    return best[1] if best is not None else None


def launch_app_payload(spec: InstalledAppSpec) -> dict[str, Any]:
    """Arguments for ``cua_driver`` ``launch_app``, whose accepted fields differ per OS."""
    plat = _host_platform()
    if plat == "macos":
        if spec.bundle_id:
            return {"bundle_id": spec.bundle_id}
        return {"name": spec.launch_path or spec.display_name}
    if plat == "windows" and spec.bundle_id and "!" in spec.bundle_id:
        return {"aumid": spec.bundle_id}
    if spec.launch_path:
        return {"launch_path": spec.launch_path}
    return {"name": spec.display_name}


def _tool_failure_code(res: dict[str, Any]) -> str | None:
    data = res.get("data") or {}
    refusal = data.get("refusal") if isinstance(data, dict) else None
    if isinstance(refusal, dict) and refusal.get("code"):
        return str(refusal["code"])
    if isinstance(data, dict) and isinstance(data.get("error"), str):
        return data["error"]
    return res.get("error_code")


def encode_screenshot_jpeg_and_thumb(
    raw_image_bytes: bytes,
    *,
    quality: int = 70,
    max_dim: int = 1280,
    crop_phys_box: tuple[float, float, float, float, float, float] | None = None,
) -> tuple[bytes, int, int, bytes]:
    """Decode PNG/JPEG screenshot bytes into downscaled JPEG + 96x60 luma thumbnail.

    Downscaling is performed here in Python rather than passing ``max_image_dimension``
    to ``cua_driver``, so ``cua_driver`` never alters its internal coordinate scale
    away from 1:1 physical screen pixels. When ``crop_phys_box=(x0, y0, x1, y1, screen_w, screen_h)``
    is supplied, crops the full-desktop capture to that physical rectangle first.
    """
    from PIL import Image

    with Image.open(io.BytesIO(raw_image_bytes)) as im:
        rgb = im.convert("RGB")
        if crop_phys_box is not None:
            x0, y0, x1, y1, sw, sh = crop_phys_box
            if sw > 0 and sh > 0 and x1 > x0 and y1 > y0:
                sx = rgb.width / sw
                sy = rgb.height / sh
                px0 = max(0, min(rgb.width - 1, round(x0 * sx)))
                py0 = max(0, min(rgb.height - 1, round(y0 * sy)))
                px1 = max(px0 + 1, min(rgb.width, round(x1 * sx)))
                py1 = max(py0 + 1, min(rgb.height, round(y1 * sy)))
                rgb = rgb.crop((px0, py0, px1, py1))
        if max_dim > 0 and max(rgb.size) > max_dim:
            rgb.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
        width, height = rgb.size
        thumb = rgb.convert("L").resize((THUMB_WIDTH, THUMB_HEIGHT)).tobytes()
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=quality)
        return out.getvalue(), width, height, thumb


def _is_blank_swapchain_luma(thumb: bytes) -> bool:
    """Return True when Win32 PrintWindow returned a completely zeroed 0x000000 hardware buffer."""
    return bool(thumb) and max(thumb) == 0


def _restore_win32_hwnd_if_minimized(window_id: int) -> None:
    """Restore a minimized Win32 HWND so Windows UIA wakes its subtree."""
    if os.name != "nt" or window_id <= 0:
        return
    try:
        user32 = ctypes.windll.user32
        if user32.IsIconic(window_id):
            user32.ShowWindow(window_id, 9)  # SW_RESTORE
        user32.SetForegroundWindow(window_id)
    except Exception:
        pass


def _is_win32_hwnd_foreground(window_id: int) -> bool:
    """Return True when ``window_id`` already owns Win32 foreground focus."""
    if os.name != "nt" or window_id <= 0:
        return False
    try:
        return int(ctypes.windll.user32.GetForegroundWindow()) == int(window_id)
    except Exception:
        return False


def _is_win32_hwnd_dpi_virtualized(window_id: int, scale: float) -> bool:
    """Return True when a Win32 HWND runs under DPI_AWARENESS_UNAWARE (0) on a scaled display."""
    if os.name != "nt" or window_id <= 0 or scale <= 1.05:
        return False
    try:
        u32 = ctypes.windll.user32
        get_ctx = u32.GetWindowDpiAwarenessContext
        get_awareness = u32.GetAwarenessFromDpiAwarenessContext
        if hasattr(get_ctx, "argtypes"):
            get_ctx.argtypes = [ctypes.c_void_p]
            get_ctx.restype = ctypes.c_void_p
        if hasattr(get_awareness, "argtypes"):
            get_awareness.argtypes = [ctypes.c_void_p]
            get_awareness.restype = ctypes.c_int
        ctx = get_ctx(ctypes.c_void_p(int(window_id)))
        ctx_val = ctx if isinstance(ctx, int) else getattr(ctx, "value", None)
        if not ctx_val:
            return False
        awareness = int(get_awareness(ctypes.c_void_p(int(ctx_val))))
        return awareness == 0
    except Exception:
        return False


def _has_dpi_unscaled_black_padding(thumb: bytes, scale: float) -> bool:
    """Return True when PrintWindow rendered an unscaled 1/scale top-left quadrant with pure black padding."""
    if len(thumb) != THUMB_WIDTH * THUMB_HEIGHT or scale <= 1.08:
        return False
    qx = min(THUMB_WIDTH - 3, int(math.ceil(THUMB_WIDTH / scale)) + 2)
    qy = min(THUMB_HEIGHT - 3, int(math.ceil(THUMB_HEIGHT / scale)) + 2)
    ax_end = qx - 2
    ay_end = qy - 2
    if ax_end <= 0 or ay_end <= 0:
        return False
    active_max = max(
        max(thumb[y * THUMB_WIDTH : y * THUMB_WIDTH + ax_end]) for y in range(ay_end)
    )
    if active_max < 16:
        return False
    right_max = max(
        max(thumb[y * THUMB_WIDTH + qx : (y + 1) * THUMB_WIDTH])
        for y in range(THUMB_HEIGHT)
    )
    if right_max > 1:
        return False
    bottom_max = max(thumb[qy * THUMB_WIDTH :])
    return bottom_max <= 1


def _is_win32_overlay_hwnd(window_id: int) -> bool:
    """Return True when a Win32 HWND is a click-through or topmost-noactivate tool overlay."""
    if os.name != "nt" or window_id <= 0:
        return False
    try:
        get_wl = ctypes.windll.user32.GetWindowLongW
        if hasattr(get_wl, "argtypes"):
            get_wl.argtypes = [ctypes.c_void_p, ctypes.c_int]
            get_wl.restype = ctypes.c_long
        ex = int(get_wl(ctypes.c_void_p(int(window_id)), -20)) & 0xFFFFFFFF
        return (ex & 0x00080020) == 0x00080020 or (ex & 0x08000088) == 0x08000088
    except Exception:
        return False


def normalize_key_combo(combo: str) -> list[str]:
    """Normalize a key combo into the exact canonical key tokens delivered to ``cua_driver``.

    Shared by both ``DesktopSession`` safety gating and ``CuaDesktopDriver.press_combo`` so
    modifier aliases (e.g. ``cmd+r`` -> ``win+r`` on Windows) cannot bypass Tier 0 blocks.
    """
    parts = [p.strip().lower() for p in (combo or "").split("+") if p.strip()]
    if not parts:
        return []
    os_super = "meta" if sys.platform == "darwin" else "win"
    key_aliases = {
        "return": "enter",
        "esc": "escape",
        "del": "delete",
        "pgdn": "pagedown",
        "pgup": "pageup",
        "cmd": os_super,
        "command": os_super,
        "windows": os_super,
        "win": os_super,
        "super": os_super,
        "meta": os_super,
        "control": "ctrl",
        "ctl": "ctrl",
        "option": "alt",
        "opt": "alt",
    }
    return [key_aliases.get(p, p) for p in parts]


def _detect_default_browser_hint() -> str | None:
    """Best-effort detection of the OS default HTTPS browser stem (e.g. 'chrome', 'msedge', 'firefox')."""
    token_map = (
        ("chrome", "chrome"),
        ("msedge", "msedge"),
        ("edge", "msedge"),
        ("firefox", "firefox"),
        ("safari", "safari"),
        ("brave", "brave"),
        ("vivaldi", "vivaldi"),
        ("opera", "opera"),
        ("thebrowser", "arc"),
        ("arc", "arc"),
        ("chromium", "chromium"),
    )

    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
            ) as key:
                prog_id, _ = winreg.QueryValueEx(key, "ProgId")
                low = str(prog_id or "").lower()
                for needle, stem in token_map:
                    if needle in low:
                        return stem
        except Exception:
            pass
    elif sys.platform == "darwin":
        try:
            import plistlib

            ls_plist = (
                Path.home()
                / "Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"
            )
            if ls_plist.is_file():
                data = plistlib.loads(ls_plist.read_bytes())
                for entry in data.get("LSHandlers") or []:
                    if (
                        isinstance(entry, dict)
                        and str(entry.get("LSHandlerURLScheme") or "").lower()
                        == "https"
                    ):
                        role_all = str(entry.get("LSHandlerRoleAll") or "").lower()
                        for needle, stem in token_map:
                            if needle in role_all:
                                return stem
        except Exception:
            pass
    else:
        raw_env = (os.environ.get("BROWSER") or "").lower()
        for needle, stem in token_map:
            if needle in raw_env:
                return stem
        try:
            mimeapps = Path.home() / ".config/mimeapps.list"
            if mimeapps.is_file():
                for ln in mimeapps.read_text(
                    encoding="utf-8", errors="ignore"
                ).splitlines():
                    if "x-scheme-handler/https" in ln.lower():
                        low = ln.lower()
                        for needle, stem in token_map:
                            if needle in low:
                                return stem
        except Exception:
            pass
    return None


@contextmanager
def _win32_per_monitor_dpi_context() -> Iterator[None]:
    """Temporarily promote the calling Python thread to Per-Monitor DPI Aware v2 (-4).

    ``python.exe`` / ``suzent.exe`` threads default to ``DPI_AWARENESS_UNAWARE (0)`` on Windows,
    whereas ``cua_driver`` coordinates are physical pixels. Without promoting the calling thread,
    direct ``user32`` calls (``SetCursorPos``, ``GetCursorPos``, ``GetWindowRect``, ``GetSystemMetrics``)
    are virtualized by ``scale_factor`` (e.g. multiplying a 2880x1800 physical point by 2x to 5760x3600).
    """
    if os.name != "nt":
        yield
        return
    set_ctx = None
    prev_ctx = None
    try:
        u32 = ctypes.windll.user32
        set_ctx = getattr(u32, "SetThreadDpiAwarenessContext", None)
        if set_ctx is not None:
            if hasattr(set_ctx, "argtypes"):
                set_ctx.argtypes = [ctypes.c_void_p]
                set_ctx.restype = ctypes.c_void_p
            for dpi_ctx in (
                -4,
                -3,
            ):  # PER_MONITOR_AWARE_V2 (-4), fallback PER_MONITOR_AWARE (-3)
                res = set_ctx(ctypes.c_void_p(dpi_ctx))
                val = res if isinstance(res, int) else getattr(res, "value", None)
                if val:
                    prev_ctx = int(val)
                    break
    except Exception:
        prev_ctx = None
    try:
        yield
    finally:
        if set_ctx is not None and prev_ctx:
            try:
                set_ctx(ctypes.c_void_p(prev_ctx))
            except Exception:
                pass


class _Win32Rect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def _get_win32_hwnd_physical_bounds(
    window_id: int,
) -> tuple[float, float, float, float] | None:
    """Return exact physical ``(x, y, width, height)`` of ``window_id`` via DWM extended frame / Per-Monitor DPI v2."""
    if os.name != "nt" or window_id <= 0:
        return None
    try:
        with _win32_per_monitor_dpi_context():
            rc = _Win32Rect()
            dwm = getattr(ctypes.windll, "dwmapi", None)
            dwm_attr = getattr(dwm, "DwmGetWindowAttribute", None) if dwm else None
            got_dwm = False
            if dwm_attr is not None:
                if hasattr(dwm_attr, "argtypes"):
                    dwm_attr.argtypes = [
                        ctypes.c_void_p,
                        ctypes.c_uint32,
                        ctypes.c_void_p,
                        ctypes.c_uint32,
                    ]
                    dwm_attr.restype = ctypes.c_long
                hr = int(
                    dwm_attr(
                        ctypes.c_void_p(int(window_id)),
                        9,  # DWMWA_EXTENDED_FRAME_BOUNDS
                        ctypes.byref(rc),
                        ctypes.sizeof(rc),
                    )
                )
                got_dwm = (
                    hr == 0 and (rc.right - rc.left) > 0 and (rc.bottom - rc.top) > 0
                )
            if not got_dwm:
                get_rect = getattr(ctypes.windll.user32, "GetWindowRect", None)
                if get_rect is None:
                    return None
                if hasattr(get_rect, "argtypes"):
                    get_rect.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Win32Rect)]
                    get_rect.restype = ctypes.c_int
                if not get_rect(ctypes.c_void_p(int(window_id)), ctypes.byref(rc)):
                    return None
            w = float(rc.right - rc.left)
            h = float(rc.bottom - rc.top)
            if w <= 1.0 or h <= 1.0 or rc.left <= -25000:
                return None
            return (float(rc.left), float(rc.top), w, h)
    except Exception:
        return None


def _os_virtual_screen_rect(
    primary_w: float, primary_h: float, scale: float
) -> tuple[float, float, float, float]:
    """Return ``(min_x, min_y, max_x, max_y)`` covering the multi-monitor virtual desktop."""
    min_x, min_y, max_x, max_y = 0.0, 0.0, float(primary_w), float(primary_h)
    if os.name == "nt":
        try:
            with _win32_per_monitor_dpi_context():
                u32 = ctypes.windll.user32
                vx = float(u32.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN
                vy = float(u32.GetSystemMetrics(77))  # SM_YVIRTUALSCREEN
                vw = float(u32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
                vh = float(u32.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
                if vw > 0 and vh > 0:
                    mult = (
                        float(scale) if (scale > 1.01 and vw < primary_w * 0.9) else 1.0
                    )
                    min_x = min(min_x, vx * mult)
                    min_y = min(min_y, vy * mult)
                    max_x = max(max_x, (vx + vw) * mult)
                    max_y = max(max_y, (vy + vh) * mult)
        except Exception:
            pass
    return (min_x, min_y, max_x, max_y)


_CHROME_ONLY_ELEMENT_LABELS: frozenset[str] = frozenset(
    {
        "",
        "close",
        "minimize",
        "minimise",
        "maximize",
        "maximise",
        "restore",
        "restoredown",
        "zoom",
        "fullscreen",
        "system",
        "application",
        "关闭",
        "最小化",
        "最大化",
        "还原",
        "向下还原",
        "系统",
    }
)


def _elements_have_no_client_controls(
    elements: dict[int, TrackedElement],
) -> bool:
    """Return True when ``elements`` contains 0 client UIA controls (empty or OS window-chrome only)."""
    enabled = [el for el in elements.values() if el.enabled]
    if not enabled:
        return True
    if len(enabled) > 6:
        return False
    for el in enabled:
        if el.in_web_content:
            return False
        compact = re.sub(
            r"[\s\-_.,:;!?'\"()（）【】\[\]《》「」『』、，。：；！？/\\|]+",
            "",
            (el.label or el.value or "").strip().lower(),
        )
        if compact not in _CHROME_ONLY_ELEMENT_LABELS:
            return False
    return True


class _Win32MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _Win32InputUnion(ctypes.Union):
    _fields_ = [("mi", _Win32MouseInput)]


class _Win32Input(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("u", _Win32InputUnion),
    ]


def _emit_win32_mouse_packet(
    user32: Any,
    flags: int,
    dx: int = 0,
    dy: int = 0,
) -> None:
    """Dispatch a hardware-level Win32 mouse packet via ``SendInput`` (falling back to ``mouse_event``)."""
    send_input = getattr(user32, "SendInput", None)
    if send_input is not None and hasattr(ctypes, "sizeof"):
        inp = _Win32Input()
        inp.type = 0  # INPUT_MOUSE
        inp.u.mi = _Win32MouseInput(int(dx), int(dy), 0, int(flags), 0, 0)
        sent = send_input(1, ctypes.byref(inp), ctypes.sizeof(_Win32Input))
        if sent:
            return
    mouse_ev = getattr(user32, "mouse_event", None)
    if mouse_ev is not None:
        mouse_ev(int(flags), int(dx), int(dy), 0, 0)


class _Win32Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _get_os_cursor_phys() -> tuple[int, int] | None:
    """Read the real OS hardware cursor position in physical pixels without touching cua-driver."""
    if os.name == "nt":
        try:
            with _win32_per_monitor_dpi_context():
                pt = _Win32Point()
                if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                    return (int(pt.x), int(pt.y))
        except Exception:
            pass
    return None


def _set_os_cursor_phys(x: int, y: int) -> bool:
    """Restore the real OS hardware cursor position in physical pixels after a foreground fallback."""
    if os.name == "nt":
        try:
            with _win32_per_monitor_dpi_context():
                return bool(ctypes.windll.user32.SetCursorPos(int(x), int(y)))
        except Exception:
            return False
    return False


def _extract_action_error_text(res: Any) -> str | None:
    """Return error text from either a cua-driver ``ToolResult`` or ``ActionResult``."""
    if res is None:
        return None
    if bool(getattr(res, "is_error", False)):
        return str(
            getattr(res, "text", None)
            or getattr(res, "error_code", None)
            or "action failed"
        )
    act_err = getattr(res, "error", None)
    if act_err is not None:
        code = str(getattr(act_err, "code", "") or "")
        hint = str(getattr(act_err, "hint", "") or "")
        msg = f"{code}: {hint}".strip(": ") if (code or hint) else str(act_err)
        return msg or "action failed"
    effect_name = str(getattr(getattr(res, "effect", None), "name", "") or "").upper()
    if effect_name == "REFUSED":
        summary = str(getattr(res, "summary", "") or getattr(res, "hint", "") or "")
        return summary or "action refused"
    return None


def _is_missing_window_screenshot_context(
    res: Any = None, exc: BaseException | None = None
) -> bool:
    """Return True when ``cua_driver`` refuses a window-coordinate action because the window lacks a live screenshot frame."""
    tokens = (
        "screenshot_context_missing",
        "zoom_context_missing",
        "no screenshot of ",
        "no screenshot frame",
        "belongs to another session",
        "without one shared screenshot frame",
    )
    if exc is not None:
        err_code = str(getattr(exc, "error_code", "") or "").lower()
        msg = str(exc).lower()
        if any(t in err_code or t in msg for t in tokens):
            return True
    if res is not None:
        err_code = str(getattr(res, "error_code", "") or "").lower()
        txt = str(getattr(res, "text", "") or "").lower()
        act_code = str(getattr(getattr(res, "error", None), "code", "") or "").lower()
        if any(t in err_code or t in txt or t in act_code for t in tokens):
            return True
    return False


def _is_benign_post_click_foreground_warning(
    res: Any = None, exc: BaseException | None = None
) -> bool:
    """Return True when post-click HWND verification transiently reports foreground_unavailable after delivering a click."""
    parts: list[str] = []
    if exc is not None:
        parts.append(str(exc))
        parts.append(str(getattr(exc, "error_code", "") or ""))
        parts.append(str(getattr(exc, "message", "") or ""))
    if res is not None:
        if isinstance(res, str):
            parts.append(res)
        else:
            err_txt = _extract_action_error_text(res)
            if err_txt:
                parts.append(err_txt)
            parts.append(str(getattr(res, "text", "") or ""))
            parts.append(str(getattr(res, "error_code", "") or ""))
    combined = " ".join(p for p in parts if p).lower()
    return "foreground_unavailable" in combined and "after the click" in combined


def _action_needs_foreground_escalation(
    res: Any = None, exc: BaseException | None = None
) -> bool:
    """Return True when a ``BACKGROUND`` action asks to escalate to ``FOREGROUND``."""
    if _is_missing_window_screenshot_context(res, exc):
        return True
    if exc is not None:
        err_code = str(getattr(exc, "error_code", "") or "").lower()
        msg = str(exc).lower()
        return any(
            tok in err_code or tok in msg
            for tok in (
                "background_unavailable",
                "foreground",
                "no on-screen window",
                "element_token",
                "stale",
                "has no current snapshot",
            )
        )
    if res is None:
        return False
    esc = getattr(res, "escalation", None)
    if esc is not None:
        target_name = str(
            getattr(getattr(esc, "target", None), "name", "") or ""
        ).upper()
        if target_name in ("FOREGROUND", "PIXEL"):
            return True
    effect_name = str(getattr(getattr(res, "effect", None), "name", "") or "").upper()
    if effect_name in ("REFUSED", "SUSPECTED_NOOP"):
        return True
    act_err = getattr(res, "error", None)
    if act_err is not None:
        code = str(getattr(act_err, "code", "") or "").lower()
        if "background" in code or "unavailable" in code or "stale" in code:
            return True
    if bool(getattr(res, "is_error", False)):
        err_code = str(getattr(res, "error_code", "") or "").lower()
        txt = str(getattr(res, "text", "") or "").lower()
        if "background_unavailable" in err_code or "background_unavailable" in txt:
            return True
    return False


class CuaDesktopDriver:
    """High-level async desktop driver backed by in-process ``cua_driver.CuaDriver``."""

    def __init__(
        self, *, raw_driver: Any = None, session_name: str | None = None
    ) -> None:
        self._driver = raw_driver
        self._owns_driver = raw_driver is None
        self._session_name = session_name
        self._screen_size_cache: tuple[float, float, float] | None = None
        # Maps (pid, window_id) -> (phys_x, phys_y, phys_w, phys_h, cua_shot_w, cua_shot_h)
        # so multi-monitor windows outside primary [0..sw, 0..sh] preserve physical coordinates
        # and can dispatch window-scoped ActionTarget.WINDOW clicks/drags accurately.
        self._cua_window_spaces: dict[
            tuple[int, int], tuple[float, float, float, float, int, int]
        ] = {}
        # Windows observed via UIA-only (`include_screenshot=False`) or where `PrintWindow`
        # returned `images=[]` have no per-window screenshot frame inside `cua-driver`, so
        # `ActionTarget.WINDOW` coordinate clicks/drags would throw `screenshot_context_missing`.
        self._cua_window_no_shot_context: set[tuple[int, int]] = set()
        self._zero_uia_windows: set[tuple[int, int]] = set()
        self._zero_uia_order: list[tuple[int, int]] = []
        # Maps (pid, window_id) -> (consecutive_empty_streak, next_uia_recheck_monotonic)
        # so transient splash/loading windows revalidate UIA once controls finish mounting.
        self._zero_uia_recheck_at: dict[tuple[int, int], tuple[int, float]] = {}
        # Maps (pid, window_id) -> (title, monotonic time until which not to wait again).
        self._fruitless_wakeups: dict[tuple[int, int], tuple[str, float]] = {}
        self._cursor_initialized = False
        # Screen Watch captures without DesktopSession._lock, so its first call can
        # race an action's; one lock keeps them from spawning two native drivers.
        self._driver_init_lock = asyncio.Lock()
        self._virtual_cursor_pos: tuple[float, float] | None = None
        self._last_click_foregrounded: bool = True
        self._launch_window_timeout_s = 8.0
        self._app_catalog: tuple[float, list[InstalledAppSpec]] | None = None
        self._skippable_wait_tools: frozenset[str] | None = None

    def _load_cua_module(self) -> Any:
        try:
            import cua_driver as cd

            return cd
        except ImportError as exc:
            raise DesktopUnavailableError(
                "Desktop driver (cua-driver) is not installed. "
                "Install it via Settings -> Plugins -> Desktop or `pip install cua-driver`."
            ) from exc

    async def ensure_driver(self) -> Any:
        if self._driver is not None and self._cursor_initialized:
            return self._driver
        async with self._driver_init_lock:
            if self._driver is None:
                cd = self._load_cua_module()
                self._driver = await asyncio.to_thread(cd.CuaDriver.create)
            if not self._cursor_initialized:
                # Set before the call: `_call_tool_json` re-enters `ensure_driver`,
                # which must take the fast path above instead of this held lock.
                self._cursor_initialized = True
                try:
                    # Suzent renders its own click-through DesktopOverlay pointer; keep
                    # cua-driver's native comet cursor off so two virtual arrows don't overlap.
                    await self._call_tool_json(
                        "set_agent_cursor_enabled",
                        {"enabled": False, "session": self._session_name},
                    )
                except Exception:
                    pass
            return self._driver

    async def close(self) -> None:
        drv = self._driver
        self._driver = None
        if drv is not None and self._owns_driver and hasattr(drv, "shutdown"):
            try:
                await drv.shutdown()
            except Exception:
                pass

    async def _call_tool_json(
        self, tool_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        clean_payload = {k: v for k, v in payload.items() if v is not None}
        drv = await self.ensure_driver()
        res = await drv.call_tool(
            tool_name, json.dumps(clean_payload, ensure_ascii=False)
        )
        is_err = bool(getattr(res, "is_error", False))
        raw_text = (
            getattr(res, "structured_json", None) or getattr(res, "text", "") or ""
        )
        parsed: dict[str, Any] = {}
        if isinstance(raw_text, str) and raw_text.strip().startswith("{"):
            try:
                obj = json.loads(raw_text)
                if isinstance(obj, dict):
                    parsed = obj
            except ValueError:
                pass
        return {
            "ok": not is_err,
            "text": str(getattr(res, "text", "") or ""),
            "error_code": getattr(res, "error_code", None),
            "data": parsed,
        }

    async def can_skip_action_wait(self, tool_name: str) -> bool:
        """Whether ``tool_name`` can return without waiting for a window change.

        macOS holds every action for up to 300 ms to see whether a window opens. The
        driver advertises the opt-out per tool, and only on macOS.
        """
        if self._skippable_wait_tools is None:
            found: frozenset[str] = frozenset()
            try:
                drv = await self.ensure_driver()
                raw = drv.list_tools_json()
                if inspect.isawaitable(raw):
                    raw = await raw
                found = frozenset(
                    str(tool["name"])
                    for tool in json.loads(raw)["tools"]
                    if "post_action_wait"
                    in ((tool.get("inputSchema") or {}).get("properties") or {})
                )
            except Exception as exc:
                logger.debug(
                    "Driver does not list post_action_wait support ({})",
                    type(exc).__name__,
                )
            self._skippable_wait_tools = found
        return tool_name in self._skippable_wait_tools

    async def _act_without_wait(self, tool_name: str, payload: dict[str, Any]) -> Any:
        """Run an action with the post-action wait off; the typed inputs lack that field."""
        drv = await self.ensure_driver()
        res = await drv.call_tool(
            tool_name,
            json.dumps(
                {
                    **payload,
                    "session": self._session_name,
                    "post_action_wait": "none",
                },
                ensure_ascii=False,
            ),
        )
        if getattr(res, "is_error", False):
            raise DesktopToolError(
                str(getattr(res, "text", "") or f"{tool_name} failed"),
                tool=tool_name,
                error_code=getattr(res, "error_code", None),
            )
        return getattr(res, "action", None) or res

    async def is_frontmost(self, win: WindowSummary) -> bool:
        """Whether ``win`` is the top window of the app that receives keystrokes.

        Both halves matter: the top window can belong to an app that is not active
        (for example after a click on the desktop), and keys go to the active app.
        """
        if win.minimized:
            return False
        try:
            top = await self.find_window(None, include_minimized=False)
            if top is None or (top.pid, top.window_id) != (win.pid, win.window_id):
                return False
            res = await self._call_tool_json("list_apps", {})
        except Exception:
            return False
        apps = res["data"].get("apps") if res["ok"] else None
        return any(
            isinstance(app, dict) and app.get("active") and app.get("pid") == win.pid
            for app in apps or []
        )

    async def installed_apps(self) -> list[InstalledAppSpec]:
        """Installed and running apps from ``list_apps``, cached for a short while."""
        now = time.monotonic()
        if (
            self._app_catalog is not None
            and now - self._app_catalog[0] <= _APP_CATALOG_TTL_SECONDS
        ):
            return self._app_catalog[1]
        res = await self._call_tool_json("list_apps", {"session": self._session_name})
        if not res["ok"]:
            logger.warning(
                "cua-driver list_apps failed (code={})",
                _tool_failure_code(res) or "-",
            )
            return self._app_catalog[1] if self._app_catalog is not None else []
        entries = res["data"].get("apps") or []
        catalog = [
            spec
            for entry in entries
            if isinstance(entry, dict)
            and (spec := _installed_app_from_entry(entry)) is not None
        ]
        self._app_catalog = (now, catalog)
        return catalog

    async def resolve_app(self, query: str) -> InstalledAppSpec | None:
        """Resolve an app name or filesystem path to something ``launch_app`` can start."""
        raw = (query or "").strip()
        if not raw:
            return None
        if os.path.exists(raw):
            return _explicit_launch_spec(raw)
        hit = match_installed_app(raw, await self.installed_apps())
        if hit is not None:
            return hit
        if _host_platform() == "windows" and self._owns_driver:
            reg_apps = await asyncio.to_thread(
                _scan_windows_registry_install_location_apps
            )
            reg_hit = match_installed_app(raw, reg_apps)
            if reg_hit is not None:
                return reg_hit
        which_path = await asyncio.to_thread(shutil.which, raw)
        return _explicit_launch_spec(which_path) if which_path else None

    async def screen_geometry(self) -> tuple[float, float, float]:
        """Return ``(physical_width, physical_height, scale_factor)`` of primary screen."""
        if self._screen_size_cache is not None:
            return self._screen_size_cache
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        res = await drv.get_screen_size(cd.GetScreenSizeInput(session=None))
        raw = getattr(res, "structured_json", None) or ""
        if raw:
            try:
                info = json.loads(raw)
                w = float(info["width"])
                h = float(info["height"])
                scale = float(info.get("scale_factor") or 1.0)
                if w > 0 and h > 0:
                    self._screen_size_cache = (w, h, scale)
                    return self._screen_size_cache
            except (KeyError, TypeError, ValueError):
                pass
        self._screen_size_cache = (1920.0, 1080.0, 1.0)
        return self._screen_size_cache

    async def list_windows(
        self, *, include_minimized: bool = False, exclude_suzent: bool = False
    ) -> list[WindowSummary]:
        """List live user windows in Z-order (topmost first), filtering OS overlay ghosts."""
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        out = await drv.list_windows(
            cd.ListWindowsInput(pid=None, on_screen_only=not include_minimized)
        )
        own_pid = os.getpid()
        parent_pid = os.getppid() if hasattr(os, "getppid") else 0
        summaries: list[WindowSummary] = []
        for w in getattr(out, "windows", None) or ():
            app_name = str(getattr(w, "app_name", "") or "").strip()
            title = clean_ui_text(
                getattr(w, "title", None) or getattr(w, "window_title", None) or "",
                max_chars=180,
            )
            title_low = title.lower()
            app_low = app_name.lower()
            w_pid = int(getattr(w, "pid", 0) or 0)
            wid = int(getattr(w, "window_id", 0) or 0)
            if title_low == "suzent desktop overlay":
                continue
            if app_low in _IGNORED_OVERLAY_APPS:
                continue
            if app_low == "explorer.exe" and title in {"Program Manager", ""}:
                continue
            if self._owns_driver and _is_win32_overlay_hwnd(wid):
                continue
            if exclude_suzent and (
                w_pid == own_pid
                or (
                    parent_pid > 0
                    and w_pid == parent_pid
                    and ("suzent" in title_low or "electron" in app_low)
                )
                or (app_low == "electron.exe" and title_low.startswith("suzent"))
            ):
                continue
            b = getattr(w, "bounds", None)
            bx = float(getattr(b, "x", 0.0) or 0.0) if b is not None else 0.0
            by = float(getattr(b, "y", 0.0) or 0.0) if b is not None else 0.0
            bw = float(getattr(b, "width", 0.0) or 0.0) if b is not None else 0.0
            bh = float(getattr(b, "height", 0.0) or 0.0) if b is not None else 0.0
            minimized = bool(
                getattr(w, "minimized", False)
                or bw <= 1.0
                or bh <= 1.0
                or bx <= -25000.0
            )
            if minimized and not include_minimized:
                continue
            if not app_name and not title:
                continue
            summaries.append(
                WindowSummary(
                    pid=int(w.pid),
                    window_id=int(w.window_id),
                    app_name=app_name,
                    title=title,
                    x=bx,
                    y=by,
                    width=bw,
                    height=bh,
                    minimized=minimized,
                )
            )
        return summaries

    async def find_window(
        self,
        query: str | None = None,
        *,
        window_id: int | None = None,
        include_minimized: bool = True,
        exclude_suzent: bool = False,
    ) -> WindowSummary | None:
        if include_minimized and (window_id is not None or (query and query.strip())):
            # Listing every window, on any Space or minimized, is slow, and the one
            # wanted is nearly always on screen.
            on_screen = await self.list_windows(exclude_suzent=exclude_suzent)
            if window_id is not None:
                hit = next((w for w in on_screen if w.window_id == window_id), None)
            else:
                key = _norm_key(_strip_app_ext((query or "").strip()))
                hit = next(
                    (
                        w
                        for w in on_screen
                        if key
                        and key == _norm_key(_strip_app_ext(w.app_name))
                        and not _is_suzent_webui_window_title(w.title)
                    ),
                    None,
                )
            if hit is not None:
                return hit
        windows = await self.list_windows(
            include_minimized=include_minimized, exclude_suzent=exclude_suzent
        )
        if window_id is not None:
            for w in windows:
                if w.window_id == window_id:
                    return w
            return None
        if not query or not query.strip():
            for w in windows:
                if w.is_visible_geometry:
                    return w
            return windows[0] if windows else None

        q_raw = query.strip()
        q_key = _norm_key(_strip_app_ext(q_raw))

        def _match_windows(stem_key: str) -> WindowSummary | None:
            best_hit: tuple[int, WindowSummary] | None = None
            for idx, w in enumerate(windows):
                app_stem = _norm_key(_strip_app_ext(w.app_name))
                title_key = _norm_key(w.title)
                if q_key and (q_key == app_stem or (stem_key and stem_key == app_stem)):
                    # When multiple windows of the same browser exist, prefer a non-Suzent window
                    # over Suzent's own WebUI window (+40 penalty, still beaten if it's the only one).
                    suzent_pen = 40 if _is_suzent_webui_window_title(w.title) else 0
                    rank = 0 + (100 if w.minimized else 0) + suzent_pen + idx
                elif q_key and q_key == title_key:
                    rank = 200 + idx
                elif (
                    q_key
                    and len(q_key) >= 2
                    and (q_key in app_stem or q_key in title_key)
                ) or (stem_key and len(stem_key) >= 3 and stem_key in app_stem):
                    rank = 500 + (100 if w.minimized else 0) + idx
                else:
                    continue
                if best_hit is None or rank < best_hit[0]:
                    best_hit = (rank, w)
            return best_hit[1] if best_hit else None

        direct = _match_windows("")
        if direct is not None:
            return direct

        resolved = await self.resolve_app(q_raw)
        if resolved is None:
            return None
        hit = _match_windows(_norm_key(resolved.process_stem))
        if hit is None and resolved.pid:
            owned = [w for w in windows if w.pid == resolved.pid]
            hit = next((w for w in owned if not w.minimized), None) or next(
                iter(owned), None
            )
        return hit

    async def find_opened_window(
        self,
        pid: int,
        known_ids: Collection[int],
        windows: list[WindowSummary] | None = None,
    ) -> WindowSummary | None:
        """The window ``pid`` opened since ``known_ids`` was read, if it took the keyboard.

        Suggestion lists, tooltips and menus are windows too. They leave the keyboard
        where it was, so they are not returned. ``windows`` is a list the caller has
        just read; without it a new one is read.
        """
        if windows is None:
            windows = await self.list_windows()
        opened = [
            w
            for w in windows
            if w.pid == pid and w.window_id not in known_ids and w.is_visible_geometry
        ]
        if not opened:
            return None
        if sys.platform == "darwin":
            frame = await asyncio.to_thread(_macos_focused_window_frame, pid)
            if frame is None:
                return None
            return next(
                (
                    w
                    for w in opened
                    if all(
                        abs(a - b) <= 2.0
                        for a, b in zip((w.x, w.y, w.width, w.height), frame)
                    )
                ),
                None,
            )
        if os.name == "nt":
            return next(
                (
                    w
                    for w in opened
                    if _win32_active_window_of_thread(w.window_id) == w.window_id
                ),
                None,
            )
        return next((w for w in opened if w.title), None)

    async def _focus_window_handle(
        self, pid: int, window_id: int, *, restore: bool = False
    ) -> None:
        """Bring ``(pid, window_id)`` to the foreground, raising if native focus fails."""
        async with acquire_physical_input_lock():
            if restore:
                await asyncio.to_thread(_restore_win32_hwnd_if_minimized, window_id)
            res = await self._call_tool_json(
                "bring_to_front",
                {
                    "pid": pid,
                    "window_id": window_id,
                    "session": self._session_name,
                },
            )
            if not res["ok"]:
                detail = res["text"] or res["error_code"] or f"window_id={window_id}"
                raise RuntimeError(f"Failed to bring target window to front: {detail}")

    async def bring_to_front(self, win: WindowSummary) -> WindowSummary:
        """Restore if minimized and bring ``win`` to the foreground."""
        async with acquire_physical_input_lock():
            await self._focus_window_handle(
                win.pid, win.window_id, restore=bool(win.minimized)
            )
            if win.minimized:
                await asyncio.sleep(0.18)
                refreshed = await self.find_window(
                    window_id=win.window_id, include_minimized=True
                )
                if refreshed is not None:
                    return refreshed
            return win

    async def launch_or_focus(self, app_query: str) -> WindowSummary:
        """Focus an already-running app window, open a web URL/service, or launch an installed app."""
        web_url = _resolve_web_url(app_query)
        if web_url is not None:
            from urllib.parse import urlparse

            await emit_desktop_overlay(
                "key",
                combo="OPEN",
                label=web_url,
                duration_ms=1600,
                space="physical",
            )
            before_wins = await self.list_windows(
                include_minimized=True, exclude_suzent=True
            )
            before_browsers = {
                w.window_id: w for w in before_wins if is_browser_app_name(w.app_name)
            }
            before_top_id = before_wins[0].window_id if before_wins else None
            default_browser = await asyncio.to_thread(_detect_default_browser_hint)
            host = (urlparse(web_url).hostname or "").lower()
            host_tokens = [
                tok
                for tok in host.replace("www.", "").split(".")
                if len(tok) >= 3
                and tok not in {"com", "org", "net", "edu", "gov", "io"}
            ]

            await asyncio.to_thread(webbrowser.open, web_url, 2)

            target_bwin: WindowSummary | None = None
            for attempt in range(8):
                await asyncio.sleep(0.22 if attempt > 0 else 0.30)
                after_wins = await self.list_windows(
                    include_minimized=False, exclude_suzent=True
                )
                after_browsers = [
                    w for w in after_wins if is_browser_app_name(w.app_name)
                ]
                if not after_browsers:
                    continue

                # 1. Newly spawned browser window not present before webbrowser.open.
                spawned = next(
                    (w for w in after_browsers if w.window_id not in before_browsers),
                    None,
                )
                if spawned is not None:
                    target_bwin = spawned
                    break

                # 2. Existing browser window whose title updated (new tab switched in).
                retitled = next(
                    (
                        w
                        for w in after_browsers
                        if before_browsers[w.window_id].title != w.title
                    ),
                    None,
                )
                if retitled is not None:
                    target_bwin = retitled
                    break

                # 3. Browser window promoted into OS foreground / top of Z-order by webbrowser.open.
                fg_browser = next(
                    (
                        w
                        for w in after_browsers
                        if _is_win32_hwnd_foreground(w.window_id)
                    ),
                    None,
                )
                if fg_browser is not None and (
                    fg_browser.window_id != before_top_id
                    or (
                        default_browser is not None
                        and default_browser in fg_browser.app_name.lower()
                    )
                ):
                    target_bwin = fg_browser
                    break
                if (
                    after_wins
                    and is_browser_app_name(after_wins[0].app_name)
                    and after_wins[0].window_id != before_top_id
                ):
                    target_bwin = after_wins[0]
                    break

                # 4. Browser window already showing a title matching the requested host.
                if host_tokens:
                    host_hit = next(
                        (
                            w
                            for w in after_browsers
                            if any(tok in w.title.lower() for tok in host_tokens)
                            and (
                                default_browser is None
                                or default_browser in w.app_name.lower()
                            )
                        ),
                        None,
                    )
                    if host_hit is not None and attempt >= 1:
                        target_bwin = host_hit
                        break

                # 5. After giving the OS ~0.75s to focus/retitle, prefer the OS default browser.
                if default_browser is not None and attempt >= 2:
                    def_hit = next(
                        (
                            w
                            for w in after_browsers
                            if default_browser in w.app_name.lower()
                        ),
                        None,
                    )
                    if def_hit is not None:
                        target_bwin = def_hit
                        break

            if target_bwin is None:
                fallback_wins = await self.list_windows(
                    include_minimized=False, exclude_suzent=True
                )
                if default_browser is not None:
                    target_bwin = next(
                        (
                            w
                            for w in fallback_wins
                            if is_browser_app_name(w.app_name)
                            and default_browser in w.app_name.lower()
                        ),
                        None,
                    )
                if target_bwin is None:
                    target_bwin = next(
                        (w for w in fallback_wins if is_browser_app_name(w.app_name)),
                        None,
                    )

            if target_bwin is not None:
                target_bwin = await self.bring_to_front(target_bwin)
                await self._wait_for_browser_web_dom(target_bwin, max_wait_s=2.2)
                refreshed = await self.find_window(
                    None, window_id=target_bwin.window_id, include_minimized=False
                )
                return refreshed if refreshed is not None else target_bwin
            raise RuntimeError(
                f"Opened '{web_url}', but no browser window became visible."
            )

        if is_blocked_shell_identity(app_query):
            raise PermissionError(
                f"Launching or focusing terminal or command interpreter '{app_query}' is blocked."
            )

        existing = await self.find_window(app_query, include_minimized=True)
        if existing is not None:
            if is_blocked_shell_window(existing):
                raise PermissionError(
                    f"Focusing terminal or command interpreter '{existing.app_name}' is blocked."
                )
            await emit_desktop_overlay(
                "key",
                combo="FOCUS",
                label=existing.title or existing.app_name,
                duration_ms=1200,
                space="physical",
            )
            return await self.bring_to_front(existing)

        spec = await self.resolve_app(app_query)
        if is_blocked_shell_spec(spec):
            raise PermissionError(
                f"Launching terminal or command interpreter '{app_query}' is blocked."
            )
        await emit_desktop_overlay(
            "key",
            combo="OPEN",
            label=app_query.strip(),
            duration_ms=1600,
            space="physical",
        )
        payload = (
            launch_app_payload(spec)
            if spec is not None
            else {"name": app_query.strip()}
        )
        payload["session"] = self._session_name
        launch_res = await self._call_tool_json("launch_app", payload)
        self._app_catalog = None
        if not launch_res["ok"]:
            code = _tool_failure_code(launch_res)
            raise DesktopToolError(
                f"Failed to launch '{app_query}': {launch_res['text'] or code}",
                tool="launch_app",
                error_code=code,
            )

        deadline = time.monotonic() + self._launch_window_timeout_s
        while time.monotonic() < deadline:
            # The new process may not be in list_apps yet; a cached entry without its
            # pid would hide a window named differently from the app until the TTL ends.
            self._app_catalog = None
            win = await self.find_window(app_query, include_minimized=True)
            if win is not None and is_blocked_shell_window(win):
                raise PermissionError(
                    f"Focusing terminal or command interpreter '{win.app_name}' is blocked."
                )
            if win is not None and win.is_visible_geometry:
                return await self.bring_to_front(win)
            if win is not None:
                win = await self.bring_to_front(win)
                if win.is_visible_geometry:
                    return win
            await asyncio.sleep(0.25)

        raise RuntimeError(
            f"Launched '{app_query}', but its window did not appear within 8s."
        )

    async def _wait_for_browser_web_dom(
        self, win: WindowSummary, *, max_wait_s: float = 2.2
    ) -> None:
        """Poll briefly after opening a URL so the new tab's web accessibility subtree wakes up."""
        if not win.is_visible_geometry:
            return
        try:
            drv = await self.ensure_driver()
            cd = self._load_cua_module()
        except Exception:
            return
        deadline = time.monotonic() + max_wait_s
        while time.monotonic() < deadline:
            try:
                ws = await drv.get_window_state(
                    cd.GetWindowStateInput(
                        pid=win.pid,
                        window_id=win.window_id,
                        session=self._session_name,
                        query=None,
                        include_accessibility_tree=True,
                        include_screenshot=False,
                        screenshot_out_file=None,
                        max_elements=180,
                        max_depth=24,
                        max_dimension=None,
                        max_image_dimension=None,
                    )
                )
                els = getattr(ws, "elements", None) or []
                web_cnt = sum(
                    1 for e in els if getattr(e, "in_web_content", None) is True
                )
                if web_cnt >= 3 and not _window_hosts_suzent_active_tab(els):
                    return
            except Exception:
                return
            await asyncio.sleep(0.38)

    async def _fetch_window_state_with_electron_wakeup(
        self,
        win: WindowSummary,
        *,
        include_screenshot: bool,
        max_elements: int = 800,
        max_depth: int = 32,
    ) -> Any:
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        ws = await drv.get_window_state(
            cd.GetWindowStateInput(
                pid=win.pid,
                window_id=win.window_id,
                session=self._session_name,
                query=None,
                include_accessibility_tree=True,
                include_screenshot=include_screenshot,
                screenshot_out_file=None,
                max_elements=max_elements,
                max_depth=max_depth,
                max_dimension=None,
                max_image_dimension=None,
            )
        )
        els = getattr(ws, "elements", None) or []
        is_browser = is_browser_app_name(win.app_name)
        has_web_dom = any(getattr(e, "in_web_content", None) is True for e in els)
        win_key = (win.pid, win.window_id)
        cur_scale = self._screen_size_cache[2] if self._screen_size_cache else 1.0
        known_canvas = win_key in self._zero_uia_windows or (
            self._owns_driver
            and _is_win32_hwnd_dpi_virtualized(win.window_id, cur_scale)
        )
        needs_wakeup = (not known_canvas and len(els) <= 5) or (
            is_browser and not has_web_dom and not _window_hosts_suzent_active_tab(els)
        )
        waited_title, no_wait_until = self._fruitless_wakeups.get(win_key, ("", 0.0))
        if waited_title == win.title and time.monotonic() < no_wait_until:
            needs_wakeup = False
        if needs_wakeup and win.is_visible_geometry:
            tree_grew = False
            # First UIA query wakes Chromium/Electron renderer accessibility asynchronously.
            # Desktop browsers have 20-40 native tab/toolbar controls even before the active
            # tab's web DOM tree populates, so check in_web_content rather than len(els)<=5 alone.
            for delay in (0.18, 0.30) if is_browser else (0.15,):
                await asyncio.sleep(delay)
                ws2 = await drv.get_window_state(
                    cd.GetWindowStateInput(
                        pid=win.pid,
                        window_id=win.window_id,
                        session=self._session_name,
                        query=None,
                        include_accessibility_tree=True,
                        include_screenshot=False,
                        screenshot_out_file=None,
                        max_elements=max_elements,
                        max_depth=max_depth,
                        max_dimension=None,
                        max_image_dimension=None,
                    )
                )
                els2 = getattr(ws2, "elements", None) or []
                has_web2 = any(getattr(e, "in_web_content", None) is True for e in els2)
                if len(els2) > len(els) or (has_web2 and not has_web_dom):
                    tree_grew = True
                    if include_screenshot and getattr(ws, "images", None):
                        ws2_images = getattr(ws, "images", [])
                        ws = _MergedWindowState(ws2, ws, ws2_images)
                    else:
                        ws = ws2
                    els = els2
                    has_web_dom = has_web2
                    if not is_browser or has_web_dom:
                        break
            self._fruitless_wakeups.pop(win_key, None)
            if not tree_grew:
                self._fruitless_wakeups[win_key] = (
                    win.title,
                    time.monotonic() + _WAKEUP_RETRY_SECONDS,
                )
                if len(self._fruitless_wakeups) > 32:
                    self._fruitless_wakeups.pop(next(iter(self._fruitless_wakeups)))
        return ws

    def _build_element_table(
        self,
        ws: Any,
        win: WindowSummary,
        region: CaptureRegion,
        *,
        frame_seq: int,
        from_cached_empty_uia: bool = False,
    ) -> ElementTable:
        raw_elements = getattr(ws, "elements", None) or []
        elements: dict[int, TrackedElement] = {}
        num = 0
        win_clip_region = CaptureRegion(
            x=win.x,
            y=win.y,
            width=win.width if win.width > 0 else region.width,
            height=win.height if win.height > 0 else region.height,
            image_width=region.image_width,
            image_height=region.image_height,
            scale_factor=region.scale_factor,
        )
        snap_id = str(getattr(ws, "snapshot_id", None) or f"snap-{frame_seq}")
        skip_suzent_web_dom = _window_hosts_suzent_active_tab(raw_elements)

        for e in raw_elements:
            if skip_suzent_web_dom and getattr(e, "in_web_content", None) is True:
                continue
            ef = getattr(e, "frame", None)
            if ef is None:
                continue
            rx = float(getattr(ef, "x", 0.0) or 0.0)
            ry = float(getattr(ef, "y", 0.0) or 0.0)
            rw = float(getattr(ef, "w", 0.0) or 0.0)
            rh = float(getattr(ef, "h", 0.0) or 0.0)

            # First clamp overflowing CSS boxes to their owning window, then to the captured frame.
            clamped_win = win_clip_region.clamp_phys_rect(rx, ry, rw, rh, inset=2.0)
            if clamped_win is None:
                continue
            clamped = region.clamp_phys_rect(*clamped_win, inset=0.0)
            if clamped is None:
                continue

            cx = clamped[0] + clamped[2] / 2.0
            cy = clamped[1] + clamped[3] / 2.0
            norm_pt = region.phys_to_norm1000(cx, cy)
            if norm_pt is None:
                continue

            role = normalize_role(getattr(e, "role", None))
            # Skip root full-window wrappers (e.g. Chromium <Document> covering the whole app)
            # so they never take #1 or swallow spatial hit-tests.
            if (
                role
                in {
                    "document",
                    "webarea",
                    "rootwebarea",
                    "window",
                    "application",
                    "pane",
                }
                and win.width > 0
                and win.height > 0
                and clamped[2] >= win.width * 0.75
                and clamped[3] >= win.height * 0.75
            ):
                continue

            label = clean_ui_text(getattr(e, "label", None))
            is_pwd = bool(getattr(e, "is_password", False))
            value = "" if is_pwd else clean_ui_text(getattr(e, "value", None))
            actions = tuple(str(a) for a in (getattr(e, "actions", None) or ()))
            if not label and not value and role in {"group", "element", "window"}:
                continue

            num += 1
            elements[num] = TrackedElement(
                num=num,
                token=getattr(e, "element_token", None),
                pid=win.pid,
                window_id=win.window_id,
                snapshot_id=snap_id,
                role=role,
                label=label,
                value=value,
                actions=actions,
                is_password=is_pwd,
                in_web_content=bool(getattr(e, "in_web_content", False)),
                enabled=getattr(e, "enabled", True) is not False,
                phys_rect=clamped,
                norm_center=norm_pt,
                depth=int(getattr(e, "depth", 0) or 0),
            )
            if num >= MAX_TABLE_ELEMENTS:
                break

        truncated = bool(getattr(ws, "truncated", False)) or (
            len(raw_elements) > len(elements) and num >= MAX_TABLE_ELEMENTS
        )
        table = ElementTable(
            snapshot_id=snap_id,
            frame_seq=frame_seq,
            pid=win.pid,
            window_id=win.window_id,
            app_name=str(getattr(ws, "app_name", None) or win.app_name),
            window_title=clean_ui_text(
                getattr(ws, "window_title", None) or win.title, max_chars=180
            ),
            region=region,
            elements=elements,
            truncated=truncated,
        )
        win_key = (win.pid, win.window_id)
        if _elements_have_no_client_controls(elements):
            if win_key not in self._zero_uia_windows:
                self._zero_uia_windows.add(win_key)
                self._zero_uia_order.append(win_key)
            if not from_cached_empty_uia:
                prev_streak = self._zero_uia_recheck_at.get(win_key, (0, 0.0))[0]
                streak = min(prev_streak + 1, 5)
                ttl_s = min(15.0, 2.0 * (2 ** (streak - 1)))
                self._zero_uia_recheck_at[win_key] = (
                    streak,
                    time.monotonic() + ttl_s,
                )
            while len(self._zero_uia_windows) > 32:
                oldest = (
                    self._zero_uia_order.pop(0)
                    if self._zero_uia_order
                    else next(iter(self._zero_uia_windows))
                )
                self._zero_uia_windows.discard(oldest)
                self._zero_uia_recheck_at.pop(oldest, None)
        else:
            self._zero_uia_windows.discard(win_key)
            self._zero_uia_recheck_at.pop(win_key, None)
            if win_key in self._zero_uia_order:
                self._zero_uia_order.remove(win_key)
        return table

    async def capture_frame_only(
        self,
        store: ElementStore,
        *,
        app: str | None = None,
        window_id: int | None = None,
        full_desktop_frame: bool = True,
        exclude_suzent_when_unscoped: bool = True,
    ) -> DesktopFrame | None:
        """Capture a screenshot frame into ``store.ring`` without querying UIA trees or mutating ``ElementTable``s."""
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        screen_w, screen_h, scale = await self.screen_geometry()

        target_win = await self.find_window(
            app,
            window_id=window_id,
            include_minimized=False,
            exclude_suzent=exclude_suzent_when_unscoped
            and not app
            and window_id is None,
        )
        # Encoding can finish after a later action; date the pixels before capture.
        capture_started = time.monotonic()
        ds = await drv.get_desktop_state(
            cd.GetDesktopStateInput(
                session=self._session_name,
                screenshot_out_file=None,
                max_image_dimension=None,
            )
        )
        imgs = getattr(ds, "images", None) or []
        if not imgs:
            return None

        crop_box: tuple[float, float, float, float, float, float] | None = None
        reg_x, reg_y, reg_w, reg_h = 0.0, 0.0, screen_w, screen_h
        if not full_desktop_frame and target_win is not None:
            phys_bounds = (
                _get_win32_hwnd_physical_bounds(target_win.window_id)
                if (self._owns_driver and os.name == "nt")
                else None
            )
            wx, wy, ww, wh = (
                phys_bounds
                if phys_bounds is not None
                else (target_win.x, target_win.y, target_win.width, target_win.height)
            )
            if (
                ww > 0
                and wh > 0
                and wx >= -4
                and wy >= -4
                and (wx + ww) <= screen_w + 4
                and (wy + wh) <= screen_h + 4
            ):
                cx0 = max(0.0, wx)
                cy0 = max(0.0, wy)
                cx1 = min(screen_w, wx + ww)
                cy1 = min(screen_h, wy + wh)
                if cx1 > cx0 and cy1 > cy0:
                    crop_box = (cx0, cy0, cx1, cy1, screen_w, screen_h)
                    reg_x, reg_y, reg_w, reg_h = cx0, cy0, cx1 - cx0, cy1 - cy0

        raw_bytes = base64.b64decode(imgs[0].data_base64)
        jpeg, iw, ih, thumb = await asyncio.to_thread(
            encode_screenshot_jpeg_and_thumb,
            raw_bytes,
            crop_phys_box=crop_box,
        )
        seq = store.next_seq()
        region = CaptureRegion(
            x=reg_x,
            y=reg_y,
            width=reg_w,
            height=reg_h,
            image_width=iw,
            image_height=ih,
            scale_factor=scale,
        )
        frame = DesktopFrame(
            seq=seq,
            jpeg=jpeg,
            region=region,
            captured_at=capture_started,
            thumb_luma=thumb,
            window_pid=target_win.pid if target_win else None,
            window_id=target_win.window_id if target_win else None,
            app_name=target_win.app_name if target_win else "desktop",
            window_title=target_win.title if target_win else "",
        )
        store.ring.push(frame)
        return frame

    async def observe(
        self,
        store: ElementStore,
        *,
        app: str | None = None,
        window_id: int | None = None,
        full_desktop_frame: bool = False,
        include_screenshot: bool = True,
        exclude_suzent_when_unscoped: bool = True,
    ) -> tuple[DesktopFrame | None, ElementTable | None]:
        """Co-capture a same-origin frame and projected ``ElementTable`` into ``store``."""
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        screen_w, screen_h, scale = await self.screen_geometry()

        target_win = await self.find_window(
            app,
            window_id=window_id,
            include_minimized=bool(app or window_id is not None),
            exclude_suzent=exclude_suzent_when_unscoped
            and not app
            and window_id is None,
        )
        if (
            target_win is not None
            and target_win.minimized
            and (app or window_id is not None)
        ):
            async with acquire_physical_input_lock():
                target_win = await self.bring_to_front(target_win)

        seq = store.next_seq()
        frame: DesktopFrame | None = None
        region: CaptureRegion

        if full_desktop_frame or target_win is None:
            region = CaptureRegion(
                x=0.0,
                y=0.0,
                width=screen_w,
                height=screen_h,
                image_width=1280,
                image_height=max(1, round(1280 * screen_h / max(1.0, screen_w))),
                scale_factor=scale,
            )
            if include_screenshot:
                ds = await drv.get_desktop_state(
                    cd.GetDesktopStateInput(
                        session=self._session_name,
                        screenshot_out_file=None,
                        max_image_dimension=None,
                    )
                )
                imgs = getattr(ds, "images", None) or []
                if imgs:
                    raw_bytes = base64.b64decode(imgs[0].data_base64)
                    jpeg, iw, ih, thumb = await asyncio.to_thread(
                        encode_screenshot_jpeg_and_thumb, raw_bytes
                    )
                    region = CaptureRegion(
                        x=0.0,
                        y=0.0,
                        width=screen_w,
                        height=screen_h,
                        image_width=iw,
                        image_height=ih,
                        scale_factor=scale,
                    )
                    frame = DesktopFrame(
                        seq=seq,
                        jpeg=jpeg,
                        region=region,
                        captured_at=time.monotonic(),
                        thumb_luma=thumb,
                        window_pid=target_win.pid if target_win else None,
                        window_id=target_win.window_id if target_win else None,
                        app_name=target_win.app_name if target_win else "desktop",
                        window_title=target_win.title if target_win else "",
                    )
            if frame is not None or target_win is None or not include_screenshot:
                table: ElementTable | None = None
                if target_win is not None and target_win.is_visible_geometry:
                    ws = await self._fetch_window_state_with_electron_wakeup(
                        target_win, include_screenshot=False
                    )
                    table = self._build_element_table(
                        ws, target_win, region, frame_seq=seq
                    )
                store.update(frame=frame, table=table)
                return frame, table
            # Desktop BitBlt unavailable (e.g. display power-save / DWM HDC); fall through
            # to per-window PrintWindow co-capture on target_win so frame + table still work!

        # Window-scoped co-capture: window screenshot + window accessibility tree in one coordinate frame.
        win_key = (target_win.pid, target_win.window_id)
        phys_bounds = (
            _get_win32_hwnd_physical_bounds(target_win.window_id)
            if (self._owns_driver and os.name == "nt")
            else None
        )
        cand_x, cand_y, cand_w, cand_h = (
            phys_bounds
            if phys_bounds is not None
            else (
                target_win.x,
                target_win.y,
                target_win.width,
                target_win.height,
            )
        )
        within_primary_desktop = bool(
            cand_w >= 32.0
            and cand_h >= 32.0
            and cand_x >= -2.0
            and cand_y >= -2.0
            and (cand_x + cand_w) <= (screen_w + 2.0)
            and (cand_y + cand_h) <= (screen_h + 2.0)
        )
        known_dpi_virt = bool(
            self._owns_driver
            and scale > 1.05
            and _is_win32_hwnd_dpi_virtualized(target_win.window_id, scale)
        )
        fg_direct_dwm = bool(
            include_screenshot
            and self._owns_driver
            and os.name == "nt"
            and within_primary_desktop
            and not target_win.minimized
            and hasattr(drv, "get_desktop_state")
            and _is_win32_hwnd_foreground(target_win.window_id)
            and (known_dpi_virt or win_key in self._zero_uia_windows)
        )
        recheck_entry = self._zero_uia_recheck_at.get(win_key)
        can_use_cached_empty_uia = bool(
            fg_direct_dwm
            and win_key in self._zero_uia_windows
            and recheck_entry is not None
            and time.monotonic() < recheck_entry[1]
        )
        if can_use_cached_empty_uia:
            from types import SimpleNamespace as _NS

            ws: Any = _NS(
                snapshot_id=f"snap-{seq}",
                app_name=target_win.app_name,
                window_title=target_win.title,
                window_bounds=None,
                screenshot_width=None,
                screenshot_height=None,
                screenshot_scale=scale,
                images=[],
                elements=[],
                truncated=False,
            )
        else:
            ws = await self._fetch_window_state_with_electron_wakeup(
                target_win,
                include_screenshot=include_screenshot and not fg_direct_dwm,
            )
        wb = getattr(ws, "window_bounds", None)
        if phys_bounds is not None:
            wx, wy, ww, wh = phys_bounds
            target_win = WindowSummary(
                pid=target_win.pid,
                window_id=target_win.window_id,
                app_name=target_win.app_name,
                title=target_win.title,
                x=wx,
                y=wy,
                width=ww,
                height=wh,
                minimized=target_win.minimized,
            )
        else:
            wx = float(
                getattr(wb, "x", target_win.x) if wb is not None else target_win.x
            )
            wy = float(
                getattr(wb, "y", target_win.y) if wb is not None else target_win.y
            )
            ww = float(
                getattr(wb, "width", target_win.width)
                if wb is not None
                else target_win.width
            )
            wh = float(
                getattr(wb, "height", target_win.height)
                if wb is not None
                else target_win.height
            )
        iw = int(getattr(ws, "screenshot_width", None) or max(1, round(ww)))
        ih = int(getattr(ws, "screenshot_height", None) or max(1, round(wh)))
        prev_space = self._cua_window_spaces.get(win_key)
        eff_ww = max(1.0, ww)
        eff_wh = max(1.0, wh)
        imgs = getattr(ws, "images", None) or []
        if include_screenshot and imgs:
            self._cua_window_no_shot_context.discard(win_key)
        elif (
            prev_space is None
            or win_key in self._cua_window_no_shot_context
            or abs(prev_space[2] - eff_ww) > 1.0
            or abs(prev_space[3] - eff_wh) > 1.0
        ):
            self._cua_window_no_shot_context.add(win_key)
        self._cua_window_spaces[win_key] = (
            wx,
            wy,
            eff_ww,
            eff_wh,
            max(1, iw),
            max(1, ih),
        )
        if len(self._cua_window_spaces) > 24:
            evicted = next(iter(self._cua_window_spaces))
            self._cua_window_spaces.pop(evicted, None)
            self._cua_window_no_shot_context.discard(evicted)
        region = CaptureRegion(
            x=wx,
            y=wy,
            width=eff_ww,
            height=eff_wh,
            image_width=iw,
            image_height=ih,
            scale_factor=float(getattr(ws, "screenshot_scale", None) or scale),
        )
        raw_bytes: bytes | None = None
        thumb: bytes = b""
        dpi_virtualized = False
        if include_screenshot and imgs:
            raw_bytes = base64.b64decode(imgs[0].data_base64)
            jpeg, iw2, ih2, thumb = await asyncio.to_thread(
                encode_screenshot_jpeg_and_thumb, raw_bytes
            )
            dpi_virtualized = (region.scale_factor > 1.05) and (
                (
                    self._owns_driver
                    and _is_win32_hwnd_dpi_virtualized(
                        target_win.window_id, region.scale_factor
                    )
                )
                or _has_dpi_unscaled_black_padding(thumb, region.scale_factor)
            )
            if dpi_virtualized:
                self._cua_window_no_shot_context.add(win_key)
                can_dwm_crop = (
                    os.name == "nt"
                    and within_primary_desktop
                    and _is_win32_hwnd_foreground(target_win.window_id)
                    and not target_win.minimized
                    and hasattr(drv, "get_desktop_state")
                )
                if not can_dwm_crop and not _is_blank_swapchain_luma(thumb):
                    jpeg_crop, iw_crop, ih_crop, thumb_crop = await asyncio.to_thread(
                        encode_screenshot_jpeg_and_thumb,
                        raw_bytes,
                        crop_phys_box=(
                            0.0,
                            0.0,
                            eff_ww / region.scale_factor,
                            eff_wh / region.scale_factor,
                            eff_ww,
                            eff_wh,
                        ),
                    )
                    region = CaptureRegion(
                        x=wx,
                        y=wy,
                        width=eff_ww,
                        height=eff_wh,
                        image_width=iw_crop,
                        image_height=ih_crop,
                        scale_factor=region.scale_factor,
                    )
                    frame = DesktopFrame(
                        seq=seq,
                        jpeg=jpeg_crop,
                        region=region,
                        captured_at=time.monotonic(),
                        thumb_luma=thumb_crop,
                        window_pid=target_win.pid,
                        window_id=target_win.window_id,
                        app_name=target_win.app_name,
                        window_title=target_win.title,
                        capture_id=getattr(ws, "snapshot_id", None),
                    )
            elif not _is_blank_swapchain_luma(thumb):
                region = CaptureRegion(
                    x=wx,
                    y=wy,
                    width=max(1.0, ww),
                    height=max(1.0, wh),
                    image_width=iw2,
                    image_height=ih2,
                    scale_factor=region.scale_factor,
                )
                frame = DesktopFrame(
                    seq=seq,
                    jpeg=jpeg,
                    region=region,
                    captured_at=time.monotonic(),
                    thumb_luma=thumb,
                    window_pid=target_win.pid,
                    window_id=target_win.window_id,
                    app_name=target_win.app_name,
                    window_title=target_win.title,
                    capture_id=getattr(ws, "snapshot_id", None),
                )

        # OpenGL / DirectX / Vulkan / SDL2 / LOVE2D windows often return `images=[]` or a
        # zeroed 0x000000 swapchain from Win32 PrintWindow (`get_window_state`), or DPI_AWARENESS_UNAWARE
        # windows draw into only the top-left 1/scale quadrant. When the target window currently owns
        # unoccluded foreground focus, fall back to DWM desktop capture cropped to the window's visible
        # primary-monitor bounds so L3 Vision and 0..1000 coordinates match 1:1.
        if (
            include_screenshot
            and frame is None
            and not target_win.minimized
            and hasattr(drv, "get_desktop_state")
            and (os.name != "nt" or _is_win32_hwnd_foreground(target_win.window_id))
        ):
            cx0 = max(0.0, wx)
            cy0 = max(0.0, wy)
            cx1 = min(screen_w, wx + max(1.0, ww))
            cy1 = min(screen_h, wy + max(1.0, wh))
            if (cx1 - cx0) >= 32.0 and (cy1 - cy0) >= 32.0:
                ds_imgs: list[Any] = []
                try:
                    ds_fb = await drv.get_desktop_state(
                        cd.GetDesktopStateInput(
                            session=self._session_name,
                            screenshot_out_file=None,
                            max_image_dimension=None,
                        )
                    )
                    ds_imgs = getattr(ds_fb, "images", None) or []
                except Exception:
                    ds_imgs = []
                if ds_imgs:
                    ds_raw = base64.b64decode(ds_imgs[0].data_base64)
                    jpeg_fb, iw_fb, ih_fb, thumb_fb = await asyncio.to_thread(
                        encode_screenshot_jpeg_and_thumb,
                        ds_raw,
                        crop_phys_box=(cx0, cy0, cx1, cy1, screen_w, screen_h),
                    )
                    region = CaptureRegion(
                        x=cx0,
                        y=cy0,
                        width=cx1 - cx0,
                        height=cy1 - cy0,
                        image_width=iw_fb,
                        image_height=ih_fb,
                        scale_factor=region.scale_factor,
                    )
                    frame = DesktopFrame(
                        seq=seq,
                        jpeg=jpeg_fb,
                        region=region,
                        captured_at=time.monotonic(),
                        thumb_luma=thumb_fb,
                        window_pid=target_win.pid,
                        window_id=target_win.window_id,
                        app_name=target_win.app_name,
                        window_title=target_win.title,
                        capture_id=getattr(ws, "snapshot_id", None),
                    )

        if (
            include_screenshot
            and frame is None
            and dpi_virtualized
            and raw_bytes is not None
            and not _is_blank_swapchain_luma(thumb)
        ):
            jpeg_crop, iw_crop, ih_crop, thumb_crop = await asyncio.to_thread(
                encode_screenshot_jpeg_and_thumb,
                raw_bytes,
                crop_phys_box=(
                    0.0,
                    0.0,
                    eff_ww / region.scale_factor,
                    eff_wh / region.scale_factor,
                    eff_ww,
                    eff_wh,
                ),
            )
            region = CaptureRegion(
                x=wx,
                y=wy,
                width=eff_ww,
                height=eff_wh,
                image_width=iw_crop,
                image_height=ih_crop,
                scale_factor=region.scale_factor,
            )
            frame = DesktopFrame(
                seq=seq,
                jpeg=jpeg_crop,
                region=region,
                captured_at=time.monotonic(),
                thumb_luma=thumb_crop,
                window_pid=target_win.pid,
                window_id=target_win.window_id,
                app_name=target_win.app_name,
                window_title=target_win.title,
                capture_id=getattr(ws, "snapshot_id", None),
            )

        # If fg_direct_dwm skipped PrintWindow expecting get_desktop_state to succeed,
        # but get_desktop_state returned no frame (e.g. locked/power-save HDC), recover via PrintWindow.
        if include_screenshot and frame is None and fg_direct_dwm:
            try:
                ws_pw = await drv.get_window_state(
                    cd.GetWindowStateInput(
                        pid=target_win.pid,
                        window_id=target_win.window_id,
                        session=self._session_name,
                        query=None,
                        include_accessibility_tree=False,
                        include_screenshot=True,
                        screenshot_out_file=None,
                        max_elements=1,
                        max_depth=1,
                        max_dimension=None,
                        max_image_dimension=None,
                    )
                )
                pw_imgs = getattr(ws_pw, "images", None) or []
                if pw_imgs:
                    pw_raw = base64.b64decode(pw_imgs[0].data_base64)
                    pw_crop = (
                        (
                            0.0,
                            0.0,
                            eff_ww / region.scale_factor,
                            eff_wh / region.scale_factor,
                            eff_ww,
                            eff_wh,
                        )
                        if known_dpi_virt and region.scale_factor > 1.05
                        else None
                    )
                    jpeg_pw, iw_pw, ih_pw, thumb_pw = await asyncio.to_thread(
                        encode_screenshot_jpeg_and_thumb,
                        pw_raw,
                        crop_phys_box=pw_crop,
                    )
                    if not _is_blank_swapchain_luma(thumb_pw):
                        region = CaptureRegion(
                            x=wx,
                            y=wy,
                            width=eff_ww,
                            height=eff_wh,
                            image_width=iw_pw,
                            image_height=ih_pw,
                            scale_factor=region.scale_factor,
                        )
                        frame = DesktopFrame(
                            seq=seq,
                            jpeg=jpeg_pw,
                            region=region,
                            captured_at=time.monotonic(),
                            thumb_luma=thumb_pw,
                            window_pid=target_win.pid,
                            window_id=target_win.window_id,
                            app_name=target_win.app_name,
                            window_title=target_win.title,
                            capture_id=getattr(ws_pw, "snapshot_id", None)
                            or getattr(ws, "snapshot_id", None),
                        )
            except Exception:
                pass

        table = self._build_element_table(
            ws,
            target_win,
            region,
            frame_seq=seq,
            from_cached_empty_uia=can_use_cached_empty_uia,
        )
        store.update(frame=frame, table=table)
        return frame, table

    async def inspect_focused_control(
        self, *, win: WindowSummary | None = None
    ) -> FocusedControlInfo | None:
        """Inspect the OS keyboard-focused accessibility element (returns None if unverifiable)."""
        if not self._owns_driver:
            return None
        expected_wid = win.window_id if win is not None else None
        if os.name == "nt":
            return await asyncio.to_thread(_inspect_win32_focused_control, expected_wid)
        if sys.platform == "darwin":
            return await asyncio.to_thread(_inspect_macos_focused_control)
        return await asyncio.to_thread(_inspect_linux_focused_control)

    async def _current_cursor_phys(self) -> tuple[float, float] | None:
        try:
            drv = await self.ensure_driver()
            cd = self._load_cua_module()
            if not hasattr(drv, "get_cursor_position"):
                return None
            res = await drv.get_cursor_position(
                cd.GetCursorPositionInput(session=self._session_name)
            )
            raw = getattr(res, "structured_json", None) or ""
            if raw:
                obj = json.loads(raw)
                return (float(obj["x"]), float(obj["y"]))
        except Exception:
            pass
        return None

    async def _clamp_virtual_point(
        self,
        px: int,
        py: int,
        *,
        bounds: dict[str, float] | None = None,
        window_target: tuple[int, int] | None = None,
    ) -> tuple[int, int, bool]:
        """Clamp ``(px, py)`` to the full multi-monitor virtual desktop (never forcing secondary monitors onto primary).

        Returns ``(clamped_x, clamped_y, is_on_primary_display)``.
        """
        sw, sh, scale = await self.screen_geometry()
        min_x, min_y, max_x, max_y = _os_virtual_screen_rect(sw, sh, scale)
        for wx, wy, ww, wh, _iw, _ih in self._cua_window_spaces.values():
            min_x = min(min_x, wx)
            min_y = min(min_y, wy)
            max_x = max(max_x, wx + ww)
            max_y = max(max_y, wy + wh)
        if bounds is not None:
            bx = float(bounds.get("x", px))
            by = float(bounds.get("y", py))
            bw = max(0.0, float(bounds.get("width", 0.0)))
            bh = max(0.0, float(bounds.get("height", 0.0)))
            min_x = min(min_x, bx)
            min_y = min(min_y, by)
            max_x = max(max_x, bx + bw)
            max_y = max(max_y, by + bh)
        if window_target is not None and window_target not in self._cua_window_spaces:
            # Lazily inspect live windows if an uncached secondary-monitor window was targeted
            try:
                for w in await self.list_windows(include_minimized=False):
                    min_x = min(min_x, w.x)
                    min_y = min(min_y, w.y)
                    max_x = max(max_x, w.x + w.width)
                    max_y = max(max_y, w.y + w.height)
                    if (
                        (w.pid, w.window_id) == window_target
                        and w.width > 0
                        and w.height > 0
                    ):
                        self._cua_window_spaces[window_target] = (
                            w.x,
                            w.y,
                            w.width,
                            w.height,
                            max(1, round(w.width)),
                            max(1, round(w.height)),
                        )
            except Exception:
                pass
        elif not (min_x <= px <= max_x and min_y <= py <= max_y):
            # Target point may lie on a secondary monitor whose windows haven't been queried yet
            try:
                for w in await self.list_windows(include_minimized=False):
                    min_x = min(min_x, w.x)
                    min_y = min(min_y, w.y)
                    max_x = max(max_x, w.x + w.width)
                    max_y = max(max_y, w.y + w.height)
            except Exception:
                pass

        lo_x = round(min_x) + 2
        hi_x = max(lo_x, round(max_x) - 2)
        lo_y = round(min_y) + 2
        hi_y = max(lo_y, round(max_y) - 2)
        cx = max(lo_x, min(hi_x, int(px)))
        cy = max(lo_y, min(hi_y, int(py)))
        on_primary = 0 <= cx < int(sw) and 0 <= cy < int(sh)
        return cx, cy, on_primary

    def _resolve_window_local_point(
        self,
        px: int,
        py: int,
        *,
        window_target: tuple[int, int] | None = None,
    ) -> tuple[int, int, float, float] | None:
        """Map physical ``(px, py)`` to ``(pid, window_id, win_local_x, win_local_y)`` for an explicit ``window_target``.

        Unscoped desktop coordinates (``window_target is None``) intentionally return ``None`` so
        desktop hit-testing respects live window Z-order rather than clicking an occluded cached window.
        """
        if window_target is None or window_target not in self._cua_window_spaces:
            return None
        pid, wid = window_target
        wx, wy, ww, wh, iw, ih = self._cua_window_spaces[window_target]
        if wx <= px <= wx + ww and wy <= py <= wy + wh and ww > 0 and wh > 0:
            lx = (float(px) - wx) * (float(iw) / ww)
            ly = (float(py) - wy) * (float(ih) / wh)
            return (
                pid,
                wid,
                max(1.0, min(float(iw) - 1.0, lx)),
                max(1.0, min(float(ih) - 1.0, ly)),
            )
        return None

    def _snapshot_real_cursor(
        self, *, force_os: bool = False
    ) -> tuple[int, int] | None:
        if not self._owns_driver and not force_os:
            return None
        return _get_os_cursor_phys()

    def _restore_real_cursor(
        self,
        saved: tuple[int, int] | None,
        *,
        target_xy: tuple[int, int] | None = None,
    ) -> None:
        """Snap the OS hardware cursor back to ``saved`` after a foreground injection.

        If the user actively moved their physical mouse away from ``target_xy`` during
        the action (> 24 px), leave the user's hand in control.
        """
        if saved is None:
            return
        cur = _get_os_cursor_phys()
        if cur is not None and target_xy is not None:
            dist_from_target = (
                (cur[0] - target_xy[0]) ** 2 + (cur[1] - target_xy[1]) ** 2
            ) ** 0.5
            if dist_from_target > 24.0:
                return
        _set_os_cursor_phys(saved[0], saved[1])

    async def _glide_pointer_to(
        self,
        px: int,
        py: int,
        *,
        on_primary: bool = True,
        window_target: tuple[int, int] | None = None,
        skip_driver_move: bool = False,
    ) -> tuple[float | None, float | None]:
        """Advance the independent virtual agent cursor to ``(px, py)`` without moving the real OS mouse."""
        _ = on_primary
        prev = self._virtual_cursor_pos
        if prev is None:
            prev = await self._current_cursor_phys()
            if prev is None and self._owns_driver:
                os_pt = _get_os_cursor_phys()
                if os_pt is not None:
                    prev = (float(os_pt[0]), float(os_pt[1]))
        fx = prev[0] if prev is not None else None
        fy = prev[1] if prev is not None else None
        self._virtual_cursor_pos = (float(px), float(py))
        if skip_driver_move:
            return fx, fy

        # Update cua-driver's window-scoped agent cursor state only (scope=None with
        # ActionTarget.WINDOW never moves the real OS pointer; desktop scope is avoided).
        win_local = self._resolve_window_local_point(
            px, py, window_target=window_target
        )
        if win_local is not None:
            w_pid, w_id, lx, ly = win_local
            try:
                drv = await self.ensure_driver()
                cd = self._load_cua_module()
                if hasattr(drv, "move_cursor"):
                    await drv.move_cursor(
                        cd.MoveCursorInput(
                            x=float(lx),
                            y=float(ly),
                            target=cd.ActionTarget.WINDOW(pid=w_pid, window_id=w_id),
                            scope=None,
                            session=self._session_name,
                        )
                    )
            except Exception:
                pass
        return fx, fy

    async def click_element(
        self,
        el: TrackedElement,
        *,
        count: int = 1,
        button: str = "left",
        for_typing: bool = False,
        skip_wait: bool = False,
    ) -> str:
        """Click/double-click/right-click ``el`` preferring independent background delivery."""
        px, py = el.click_phys_point()
        needs_caret = for_typing or (
            el.role
            in {
                "textfield",
                "searchfield",
                "searchbox",
                "textarea",
                "combobox",
                "edit",
                "document",
            }
        )
        token = (
            el.token
            if (
                el.token
                and button == "left"
                and count == 1
                and not needs_caret
                and not el.in_web_content
            )
            else None
        )
        return await self.click_phys_point(
            px,
            py,
            count=count,
            button=button,
            label=f"#{el.num} ({el.describe()})",
            bounds=el.bounds_dict(),
            window_target=(el.pid, el.window_id),
            element_token=token,
            force_foreground=needs_caret,
            skip_wait=skip_wait,
        )

    async def _deliver_win32_canvas_click(
        self, x: int, y: int, button: str, count: int
    ) -> bool:
        """Deliver a Per-Monitor-DPI-v2 hardware click with multi-frame hover/hold/settle for 60Hz game loops.

        Game engines such as SDL2 / LÖVE (e.g. Balatro ``Controller:update``) raycast ``hovering.target``
        on the frame *prior* to ``mousepressed`` and verify ``love.mouse.getPosition()`` distance on
        the frame *following* ``mousereleased``. Promoting the calling thread to Per-Monitor DPI v2
        prevents Windows from multiplying physical coordinates by ``scale_factor`` on unaware Python threads.
        """
        if os.name != "nt":
            return False
        flag_map = {
            "left": (0x0002, 0x0004),
            "right": (0x0008, 0x0010),
            "middle": (0x0020, 0x0040),
        }
        down_flag, up_flag = flag_map.get((button or "left").lower(), (0x0002, 0x0004))
        clicks = max(1, int(count))
        down_held = False
        user32: Any = None
        ix, iy = int(x), int(y)
        try:
            user32 = ctypes.windll.user32
            with _win32_per_monitor_dpi_context():
                # 1-px micro-nudge guarantees a non-zero WM_MOUSEMOVE / SDL_MOUSEMOTION delta
                # so game controllers switch HID focus to mouse mode even if already near (ix, iy).
                nudge_x = ix - 1 if ix > 2 else ix + 1
                user32.SetCursorPos(nudge_x, iy)
                _emit_win32_mouse_packet(user32, 0x0001, -1 if ix > 2 else 1, 0)
                pos_ok = user32.SetCursorPos(ix, iy)
                if pos_ok is not None and not bool(pos_ok):
                    return False
                _emit_win32_mouse_packet(user32, 0x0001, 1 if ix > 2 else -1, 0)
            # Wait >=3 frames at 60Hz (~55ms) so the game loop updates hover target before press.
            await asyncio.sleep(0.055)
            for idx in range(clicks):
                if idx > 0:
                    await asyncio.sleep(0.050)
                with _win32_per_monitor_dpi_context():
                    user32.SetCursorPos(ix, iy)
                    _emit_win32_mouse_packet(user32, down_flag)
                    down_held = True
                await asyncio.sleep(0.048)
                with _win32_per_monitor_dpi_context():
                    _emit_win32_mouse_packet(user32, up_flag)
                    down_held = False
            # Keep cursor stationary at (ix, iy) across >=2 post-release frames (~45ms) so
            # release-position distance checks (e.g. Vector_Dist < MIN_CLICK_DIST) succeed.
            await asyncio.sleep(0.045)
            return True
        except Exception:
            return False
        finally:
            if down_held and user32 is not None:
                try:
                    with _win32_per_monitor_dpi_context():
                        _emit_win32_mouse_packet(user32, up_flag)
                except Exception:
                    pass

    async def click_phys_point(
        self,
        px: int,
        py: int,
        *,
        count: int = 1,
        button: str = "left",
        label: str | None = None,
        bounds: dict[str, float] | None = None,
        window_target: tuple[int, int] | None = None,
        element_token: str | None = None,
        force_foreground: bool = False,
        skip_wait: bool = False,
    ) -> str:
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        clamped_x, clamped_y, on_primary = await self._clamp_virtual_point(
            px, py, bounds=bounds, window_target=window_target
        )

        is_win32_canvas_target = (
            os.name == "nt"
            and self._owns_driver
            and not element_token
            and window_target is not None
            and (
                window_target in self._zero_uia_windows
                or _is_win32_hwnd_dpi_virtualized(
                    window_target[1],
                    self._screen_size_cache[2] if self._screen_size_cache else 1.0,
                )
            )
        )

        fx, fy = await self._glide_pointer_to(
            clamped_x,
            clamped_y,
            on_primary=on_primary,
            window_target=window_target,
            skip_driver_move=is_win32_canvas_target,
        )
        await emit_desktop_overlay(
            "click",
            x=float(clamped_x),
            y=float(clamped_y),
            from_x=fx,
            from_y=fy,
            bounds=bounds,
            label=label,
            button=button,
            count=count,
            duration_ms=260,
            space="physical",
        )

        btn_enum = {
            "left": cd.ClickButton.LEFT,
            "right": cd.ClickButton.RIGHT,
            "middle": cd.ClickButton.MIDDLE,
        }.get(button, cd.ClickButton.LEFT)

        # Resolve window-local coordinates on BOTH primary and secondary monitors so
        # window-scoped BACKGROUND delivery (UIA Invoke / PostMessage, zero real mouse
        # movement and zero focus steal) is always tried first before FOREGROUND fallback.
        # Known 0-UIA / DPI-virtualized Win32 game canvases bypass background PostMessage
        # directly to hardware SendInput delivery so multi-card game batches pay zero dead RPC.
        win_local = self._resolve_window_local_point(
            clamped_x, clamped_y, window_target=window_target
        )
        delivery_enum = getattr(cd, "InputDeliveryMode", None)
        bg_mode = getattr(delivery_enum, "BACKGROUND", None)
        fg_mode = getattr(delivery_enum, "FOREGROUND", None)

        delivered_in_bg = False
        res: Any = None
        if (
            win_local is not None
            and bg_mode is not None
            and not force_foreground
            and not is_win32_canvas_target
        ):
            w_pid, w_id, lx, ly = win_local
            bg_positions: list[tuple[bool, Any]] = []
            if element_token and hasattr(cd.ClickPosition, "ELEMENT"):
                bg_positions.append((False, cd.ClickPosition.ELEMENT(element_token)))
            if (w_pid, w_id) not in self._cua_window_no_shot_context:
                bg_positions.append((True, cd.ClickPosition.COORDINATES(lx, ly)))

            for is_coord_pos, pos in bg_positions:
                try:
                    if (
                        skip_wait
                        and not is_coord_pos
                        and await self.can_skip_action_wait("click")
                    ):
                        bg_res = await self._act_without_wait(
                            "click",
                            {
                                "target": {
                                    "kind": "window",
                                    "pid": w_pid,
                                    "window_id": w_id,
                                },
                                "element_token": element_token,
                                "delivery_mode": "background",
                            },
                        )
                    else:
                        bg_res = await drv.click(
                            cd.ClickInput(
                                target=cd.ActionTarget.WINDOW(
                                    pid=w_pid, window_id=w_id
                                ),
                                position=pos,
                                delivery_mode=bg_mode,
                                session=self._session_name,
                                button=btn_enum,
                                count=count,
                            )
                        )
                except Exception as bg_exc:
                    if is_coord_pos and _is_missing_window_screenshot_context(
                        None, bg_exc
                    ):
                        self._cua_window_no_shot_context.add((w_pid, w_id))
                    if _action_needs_foreground_escalation(None, bg_exc):
                        continue
                    raise
                if is_coord_pos and _is_missing_window_screenshot_context(bg_res, None):
                    self._cua_window_no_shot_context.add((w_pid, w_id))
                    continue
                if _action_needs_foreground_escalation(bg_res, None):
                    continue
                err_txt = _extract_action_error_text(bg_res)
                if err_txt is not None:
                    raise RuntimeError(err_txt)
                res = bg_res
                delivered_in_bg = True
                self._last_click_foregrounded = False
                break

        if not delivered_in_bg:
            self._last_click_foregrounded = True
            saved_cursor = self._snapshot_real_cursor()
            delivered_canvas = False
            try:
                if (
                    os.name == "nt"
                    and self._owns_driver
                    and not element_token
                    and window_target is not None
                    and (
                        window_target in self._zero_uia_windows
                        or _is_win32_hwnd_dpi_virtualized(
                            window_target[1],
                            self._screen_size_cache[2]
                            if self._screen_size_cache
                            else 1.0,
                        )
                    )
                ):
                    if not _is_win32_hwnd_foreground(window_target[1]):
                        await self._focus_window_handle(
                            window_target[0], window_target[1], restore=True
                        )
                    if await self._deliver_win32_canvas_click(
                        clamped_x, clamped_y, button, count
                    ):
                        res = None
                        delivered_canvas = True

                if not delivered_canvas:
                    can_use_win_coords = (
                        win_local is not None
                        and (win_local[0], win_local[1])
                        not in self._cua_window_no_shot_context
                    )
                    delivered_fg_win = False
                    if can_use_win_coords and win_local is not None:
                        w_pid, w_id, lx, ly = win_local
                        if not _is_win32_hwnd_foreground(w_id):
                            await self._focus_window_handle(w_pid, w_id, restore=True)
                        try:
                            win_fg_res = await drv.click(
                                cd.ClickInput(
                                    target=cd.ActionTarget.WINDOW(
                                        pid=w_pid, window_id=w_id
                                    ),
                                    position=cd.ClickPosition.COORDINATES(lx, ly),
                                    delivery_mode=fg_mode,
                                    session=self._session_name,
                                    button=btn_enum,
                                    count=count,
                                )
                            )
                            if _is_missing_window_screenshot_context(win_fg_res, None):
                                self._cua_window_no_shot_context.add((w_pid, w_id))
                            elif _is_benign_post_click_foreground_warning(
                                win_fg_res, None
                            ):
                                res = None
                                delivered_fg_win = True
                            else:
                                res = win_fg_res
                                delivered_fg_win = True
                        except Exception as fg_exc:
                            if _is_missing_window_screenshot_context(None, fg_exc):
                                self._cua_window_no_shot_context.add((w_pid, w_id))
                            elif _is_benign_post_click_foreground_warning(None, fg_exc):
                                res = None
                                delivered_fg_win = True
                            else:
                                raise

                    if not delivered_fg_win:
                        if on_primary:
                            if (
                                window_target is not None
                                and not _is_win32_hwnd_foreground(window_target[1])
                            ):
                                await self._focus_window_handle(
                                    window_target[0], window_target[1], restore=True
                                )
                            try:
                                prim_res = await drv.click(
                                    cd.ClickInput(
                                        target=cd.ActionTarget.DESKTOP("primary"),
                                        position=cd.ClickPosition.COORDINATES(
                                            float(clamped_x), float(clamped_y)
                                        ),
                                        delivery_mode=fg_mode,
                                        session=self._session_name,
                                        button=btn_enum,
                                        count=count,
                                    )
                                )
                                res = (
                                    None
                                    if _is_benign_post_click_foreground_warning(
                                        prim_res, None
                                    )
                                    else prim_res
                                )
                            except Exception as prim_exc:
                                if _is_benign_post_click_foreground_warning(
                                    None, prim_exc
                                ):
                                    res = None
                                else:
                                    raise
                        else:
                            if (
                                window_target is not None
                                and not _is_win32_hwnd_foreground(window_target[1])
                            ):
                                await self._focus_window_handle(
                                    window_target[0], window_target[1], restore=True
                                )
                            tool_out = await self._call_tool_json(
                                "click",
                                {
                                    "scope": "desktop",
                                    "x": float(clamped_x),
                                    "y": float(clamped_y),
                                    "button": button,
                                    "count": count,
                                    "session": self._session_name,
                                },
                            )
                            if not tool_out["ok"]:
                                err_txt = tool_out["text"] or "click failed"
                                combined_err = (
                                    f"{tool_out.get('error_code') or ''} {err_txt}"
                                )
                                if not _is_benign_post_click_foreground_warning(
                                    combined_err, None
                                ):
                                    raise RuntimeError(err_txt)
                            res = None
            finally:
                if not delivered_canvas:
                    self._restore_real_cursor(
                        saved_cursor, target_xy=(clamped_x, clamped_y)
                    )

        err_txt = _extract_action_error_text(res)
        if err_txt is not None:
            # Clicking a taskbar button (explorer.exe Shell_TrayWnd) or fullscreen/borderless
            # canvas transfers or transiently clears Win32 foreground HWND (0x0) *after* the click;
            # cua-driver's post-click HWND assertion reports foreground_unavailable even though
            # the click succeeded.
            if not _is_benign_post_click_foreground_warning(res, None):
                raise RuntimeError(err_txt)
        verb = (
            "double-clicked"
            if count == 2
            else ("right-clicked" if button == "right" else "clicked")
        )
        shown = label or f"({clamped_x},{clamped_y})"
        return f"ok: {verb} {shown}"

    async def hover_element(self, el: TrackedElement) -> str:
        px, py = el.click_phys_point()
        return await self.hover_phys_point(
            px,
            py,
            label=f"#{el.num} ({el.describe()})",
            bounds=el.bounds_dict(),
            window_target=(el.pid, el.window_id),
        )

    async def hover_phys_point(
        self,
        px: int,
        py: int,
        *,
        label: str | None = None,
        bounds: dict[str, float] | None = None,
        window_target: tuple[int, int] | None = None,
    ) -> str:
        if window_target is not None and not _is_win32_hwnd_foreground(
            window_target[1]
        ):
            await self._focus_window_handle(
                window_target[0], window_target[1], restore=True
            )
        clamped_x, clamped_y, on_primary = await self._clamp_virtual_point(
            px, py, bounds=bounds, window_target=window_target
        )
        fx, fy = await self._glide_pointer_to(
            clamped_x,
            clamped_y,
            on_primary=on_primary,
            window_target=window_target,
        )
        await emit_desktop_overlay(
            "move",
            x=float(clamped_x),
            y=float(clamped_y),
            from_x=fx,
            from_y=fy,
            bounds=bounds,
            label=label,
            duration_ms=260,
            space="physical",
        )
        # Explicit hover commands are issued specifically to trigger mouseover
        # tooltips and :hover menus, which require real pointer delivery even
        # when no cached window rectangle owns the point.
        try:
            drv = await self.ensure_driver()
            cd = self._load_cua_module()
            if hasattr(drv, "move_cursor"):
                move_target = cd.ActionTarget.DESKTOP("primary") if on_primary else None
                move_scope = (
                    None
                    if on_primary
                    else getattr(getattr(cd, "DesktopScope", None), "DESKTOP", None)
                )
                await drv.move_cursor(
                    cd.MoveCursorInput(
                        x=float(clamped_x),
                        y=float(clamped_y),
                        target=move_target,
                        scope=move_scope,
                        session=self._session_name,
                    )
                )
        except Exception:
            pass
        shown = label or f"({clamped_x},{clamped_y})"
        return f"ok: hovered {shown}"

    async def drag_phys_points(
        self,
        from_x: int,
        from_y: int,
        to_x: int,
        to_y: int,
        *,
        label: str | None = None,
        window_target: tuple[int, int] | None = None,
    ) -> str:
        if window_target is not None and not _is_win32_hwnd_foreground(
            window_target[1]
        ):
            await self._focus_window_handle(
                window_target[0], window_target[1], restore=True
            )
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        fx, fy, from_primary = await self._clamp_virtual_point(
            from_x, from_y, window_target=window_target
        )
        tx, ty, to_primary = await self._clamp_virtual_point(
            to_x, to_y, window_target=window_target
        )
        both_primary = from_primary and to_primary

        await self._glide_pointer_to(
            tx, ty, on_primary=to_primary, window_target=window_target
        )
        await emit_desktop_overlay(
            "drag",
            x=float(tx),
            y=float(ty),
            from_x=float(fx),
            from_y=float(fy),
            label=label,
            duration_ms=360,
            space="physical",
        )

        win_from = self._resolve_window_local_point(fx, fy, window_target=window_target)
        win_to = self._resolve_window_local_point(tx, ty, window_target=window_target)
        saved_cursor = self._snapshot_real_cursor()
        try:
            dragged_win = False
            if (
                win_from is not None
                and win_to is not None
                and (win_from[0], win_from[1]) == (win_to[0], win_to[1])
                and (win_from[0], win_from[1]) not in self._cua_window_no_shot_context
            ):
                try:
                    win_drag_res = await drv.drag(
                        cd.DragInput(
                            from_x=win_from[2],
                            from_y=win_from[3],
                            to_x=win_to[2],
                            to_y=win_to[3],
                            target=cd.ActionTarget.WINDOW(
                                pid=win_from[0], window_id=win_from[1]
                            ),
                            scope=None,
                            session=self._session_name,
                            duration_ms=260,
                            steps=12,
                            button=cd.ClickButton.LEFT,
                            modifier=None,
                        )
                    )
                    if _is_missing_window_screenshot_context(win_drag_res, None):
                        self._cua_window_no_shot_context.add((win_from[0], win_from[1]))
                    else:
                        res = win_drag_res
                        dragged_win = True
                except Exception as drag_exc:
                    if _is_missing_window_screenshot_context(None, drag_exc):
                        self._cua_window_no_shot_context.add((win_from[0], win_from[1]))
                    else:
                        raise
            if not dragged_win:
                res = await drv.drag(
                    cd.DragInput(
                        from_x=float(fx),
                        from_y=float(fy),
                        to_x=float(tx),
                        to_y=float(ty),
                        target=cd.ActionTarget.DESKTOP("primary")
                        if both_primary
                        else None,
                        scope=None if both_primary else cd.DesktopScope.DESKTOP,
                        session=self._session_name,
                        duration_ms=260,
                        steps=12,
                        button=cd.ClickButton.LEFT,
                        modifier=None,
                    )
                )
        finally:
            self._restore_real_cursor(saved_cursor, target_xy=(tx, ty))
        if getattr(res, "is_error", False):
            raise RuntimeError(getattr(res, "text", "drag failed"))
        return f"ok: dragged ({fx},{fy}) -> ({tx},{ty})"

    async def _validate_live_typing_focus(self) -> None:
        """Verify the post-click focused destination is not a password field before clearing or typing."""
        has_custom_inspector = (
            type(self).inspect_focused_control
            is not CuaDesktopDriver.inspect_focused_control
        )
        if not self._owns_driver and not has_custom_inspector:
            return
        focused_ctrl = await self.inspect_focused_control()
        if focused_ctrl is None:
            raise PermissionError(
                "Refusing typing because the focused control cannot be verified."
            )
        f_role = str(getattr(focused_ctrl, "role", "") or "").lower()
        f_label = str(getattr(focused_ctrl, "label", "") or "")
        f_pw = bool(getattr(focused_ctrl, "is_password", False))
        if (
            f_pw
            or "securetextfield" in f_role
            or "password" in f_role
            or bool(_DRIVER_PASSWORD_LABEL_RE.search(f_label))
        ):
            raise PermissionError("Refusing to act on a password or secret field.")

    async def type_text(
        self,
        text: str,
        *,
        element: TrackedElement | None = None,
        clear_first: bool | None = None,
        already_focused: bool = False,
    ) -> str:
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        target_desktop = cd.ActionTarget.DESKTOP("primary")

        if element is not None:
            if element.is_password:
                return "denied: Refusing to type into a password field."
            if not already_focused:
                try:
                    await self.click_element(
                        element, count=1, button="left", for_typing=True
                    )
                except TypeError:
                    await self.click_element(element, count=1, button="left")
                await asyncio.sleep(0.05)

        await self._validate_live_typing_focus()

        should_clear = (element is not None) if clear_first is None else clear_first
        if should_clear:
            select_all_mod = "meta" if sys.platform == "darwin" else "ctrl"
            sel_res = await drv.hotkey(
                cd.HotkeyInput(
                    keys=[select_all_mod, "a"],
                    target=target_desktop,
                    scope=None,
                    session=self._session_name,
                )
            )
            if getattr(sel_res, "is_error", False):
                raise RuntimeError(
                    getattr(sel_res, "text", None) or "select-all hotkey failed"
                )
            await asyncio.sleep(0.025)
            bs_res = await drv.press_key(
                cd.PressKeyInput(
                    key="backspace",
                    target=target_desktop,
                    scope=None,
                    session=self._session_name,
                    modifiers=None,
                )
            )
            if getattr(bs_res, "is_error", False):
                raise RuntimeError(
                    getattr(bs_res, "text", None) or "clear backspace failed"
                )
            await asyncio.sleep(0.025)

        px, py = element.click_phys_point() if element is not None else (None, None)
        await emit_desktop_overlay(
            "type",
            x=float(px) if px is not None else None,
            y=float(py) if py is not None else None,
            bounds=element.bounds_dict() if element is not None else None,
            label=element.describe() if element is not None else None,
            text=text,
            secure=bool(element.is_password) if element is not None else False,
            space="physical",
        )

        res = await drv.type_text(
            cd.TypeTextInput(
                text=text,
                target=target_desktop,
                scope=None,
                session=self._session_name,
            )
        )
        if getattr(res, "is_error", False):
            raise RuntimeError(getattr(res, "text", "type_text failed"))
        if element is not None:
            return f"ok: typed into #{element.num} ({element.describe()})"
        return "ok: typed text"

    async def press_combo(
        self,
        combo: str,
        *,
        win: WindowSummary | None = None,
    ) -> str:
        # Only call bring_to_front when the target window does NOT already own foreground focus!
        # Calling SetForegroundWindow on an already-focused browser resets focus out of iframes
        # (such as PDF viewer inputs) and closes active dropdowns/popups.
        # macOS spends about a second on bring_to_front even when nothing has to move.
        if win is not None and not (
            _is_win32_hwnd_foreground(win.window_id)
            or (sys.platform == "darwin" and await self.is_frontmost(win))
        ):
            await self.bring_to_front(win)
        await emit_desktop_overlay(
            "key",
            combo=combo,
            label=win.title or win.app_name if win is not None else None,
            space="physical",
        )
        mapped = normalize_key_combo(combo)
        if not mapped:
            raise ValueError("Empty key combo")
        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        target_desktop = cd.ActionTarget.DESKTOP("primary")
        if len(mapped) == 1:
            res = await drv.press_key(
                cd.PressKeyInput(
                    key=mapped[0],
                    target=target_desktop,
                    scope=None,
                    session=self._session_name,
                    modifiers=None,
                )
            )
        else:
            res = await drv.hotkey(
                cd.HotkeyInput(
                    keys=mapped,
                    target=target_desktop,
                    scope=None,
                    session=self._session_name,
                )
            )
        if getattr(res, "is_error", False):
            raise RuntimeError(getattr(res, "text", f"press {combo} failed"))
        return f"ok: pressed {combo}"

    async def scroll(
        self,
        direction: str = "down",
        amount: int = 3,
        *,
        point: tuple[int, int] | None = None,
        win: WindowSummary | None = None,
        window_target: tuple[int, int] | None = None,
    ) -> str:
        if win is not None and win.minimized:
            win = await self.bring_to_front(win)

        drv = await self.ensure_driver()
        cd = self._load_cua_module()
        dir_map = {
            "up": cd.ScrollDirection.UP,
            "down": cd.ScrollDirection.DOWN,
            "left": cd.ScrollDirection.LEFT,
            "right": cd.ScrollDirection.RIGHT,
        }
        d_enum = dir_map.get(direction.lower(), cd.ScrollDirection.DOWN)
        clamped_amt = max(1, min(40, amount))
        if point is not None:
            sx, sy = float(point[0]), float(point[1])
        elif win is not None and win.is_visible_geometry:
            sx = win.x + win.width / 2.0
            sy = win.y + win.height / 2.0
        else:
            sw, sh, _ = await self.screen_geometry()
            sx, sy = sw / 2.0, sh / 2.0

        await emit_desktop_overlay(
            "scroll",
            x=sx,
            y=sy,
            direction=direction.lower(),
            count=clamped_amt,
            label=win.title or win.app_name if win is not None else None,
            space="physical",
        )

        # Prefer window-scoped BACKGROUND scroll (WM_VSCROLL / WM_HSCROLL / SLEventPostToPid,
        # zero real mouse movement and zero focus steal) before falling back to DESKTOP scroll.
        resolved_wt = window_target or (
            (win.pid, win.window_id) if win is not None else None
        )
        win_local = self._resolve_window_local_point(
            round(sx), round(sy), window_target=resolved_wt
        )
        if win_local is None and win is not None and win.is_visible_geometry:
            win_local = (
                win.pid,
                win.window_id,
                max(1.0, min(win.width - 1.0, sx - win.x)),
                max(1.0, min(win.height - 1.0, sy - win.y)),
            )

        delivery_enum = getattr(cd, "InputDeliveryMode", None)
        bg_mode = getattr(delivery_enum, "BACKGROUND", None)
        if (
            win_local is not None
            and bg_mode is not None
            and hasattr(cd, "ActionTarget")
        ):
            w_pid, w_id, lx, ly = win_local
            try:
                bg_res = await drv.scroll(
                    cd.ScrollInput(
                        x=lx,
                        y=ly,
                        direction=d_enum,
                        target=cd.ActionTarget.WINDOW(pid=w_pid, window_id=w_id),
                        scope=None,
                        session=self._session_name,
                        by=cd.ScrollBy.LINE,
                        amount=clamped_amt,
                        delivery_mode=bg_mode,
                    )
                )
                if (
                    not _action_needs_foreground_escalation(bg_res, None)
                    and _extract_action_error_text(bg_res) is None
                ):
                    return f"ok: scrolled {direction} ({amount})"
            except TypeError:
                # Older mock ScrollInput signature without delivery_mode
                pass
            except Exception as bg_exc:
                if not _action_needs_foreground_escalation(None, bg_exc):
                    raise

        if win is not None and not _is_win32_hwnd_foreground(win.window_id):
            win = await self.bring_to_front(win)
        elif resolved_wt is not None and not _is_win32_hwnd_foreground(resolved_wt[1]):
            await self._focus_window_handle(
                resolved_wt[0], resolved_wt[1], restore=True
            )

        saved_cursor = self._snapshot_real_cursor()
        try:
            res = await drv.scroll(
                cd.ScrollInput(
                    x=sx,
                    y=sy,
                    direction=d_enum,
                    target=None,
                    scope=cd.DesktopScope.DESKTOP,
                    session=self._session_name,
                    by=cd.ScrollBy.LINE,
                    amount=clamped_amt,
                )
            )
        finally:
            self._restore_real_cursor(saved_cursor, target_xy=(round(sx), round(sy)))
        err_txt = _extract_action_error_text(res)
        if err_txt is not None:
            raise RuntimeError(err_txt)
        return f"ok: scrolled {direction} ({amount})"


class _MergedWindowState:
    """Combines awakened Chromium tree metadata with the initial screenshot."""

    def __init__(self, tree_ws: Any, shot_ws: Any, images: Any) -> None:
        self._tree_ws = tree_ws
        self._shot_ws = shot_ws
        self.images = images
        self.screenshot_width = getattr(shot_ws, "screenshot_width", None)
        self.screenshot_height = getattr(shot_ws, "screenshot_height", None)
        self.screenshot_scale = getattr(shot_ws, "screenshot_scale", None)
        self.window_bounds = getattr(tree_ws, "window_bounds", None) or getattr(
            shot_ws, "window_bounds", None
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tree_ws, name)
