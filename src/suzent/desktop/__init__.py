"""Unified Desktop CUA engine: same-origin capture, element projection, and 3-tier grounding."""

from suzent.desktop.driver import (
    CuaDesktopDriver,
    DesktopUnavailableError,
    FocusedControlInfo,
    InstalledAppSpec,
    WindowSummary,
    resolve_installed_app,
)
from suzent.desktop.elements import (
    CaptureRegion,
    DesktopFrame,
    ElementStore,
    ElementTable,
    TrackedElement,
    frame_change_mad,
    frame_has_visual_change,
)
from suzent.desktop.resolver import DesktopResolver, ResolvedTarget
from suzent.desktop.session import DesktopCommand, DesktopSession, parse_command_line

__all__ = [
    "CaptureRegion",
    "CuaDesktopDriver",
    "DesktopCommand",
    "DesktopFrame",
    "DesktopResolver",
    "DesktopSession",
    "DesktopUnavailableError",
    "ElementStore",
    "ElementTable",
    "FocusedControlInfo",
    "InstalledAppSpec",
    "ResolvedTarget",
    "TrackedElement",
    "WindowSummary",
    "frame_change_mad",
    "frame_has_visual_change",
    "parse_command_line",
    "resolve_installed_app",
]
