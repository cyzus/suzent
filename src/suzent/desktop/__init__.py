"""Unified Desktop CUA engine: same-origin capture, element projection, and 3-tier grounding."""

from suzent.desktop.driver import (
    CuaDesktopDriver,
    DesktopUnavailableError,
    FocusedControlInfo,
    InstalledAppSpec,
    WindowSummary,
    match_installed_app,
)
from suzent.desktop.elements import (
    CaptureRegion,
    DesktopFrame,
    ElementStore,
    ElementTable,
    FrameRing,
    TrackedElement,
    element_table_signature,
    frame_change_mad,
    frame_change_region,
    frame_has_major_layout_shift,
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
    "FrameRing",
    "InstalledAppSpec",
    "ResolvedTarget",
    "TrackedElement",
    "WindowSummary",
    "element_table_signature",
    "frame_change_mad",
    "frame_change_region",
    "frame_has_major_layout_shift",
    "frame_has_visual_change",
    "parse_command_line",
    "match_installed_app",
]
