"""Lightweight helper for dispatching visual CUA feedback to the desktop shell.

Reuses the authenticated local ``/ws/browser-desktop`` channel owned by
``suzent.tools.browser.desktop.desktop_bridge``. When the Electron desktop shell
is not running, in headless/CLI/container mode, or if the bridge is unreachable,
every call silently degrades to an immediate no-op without blocking desktop
tool execution.
"""

from __future__ import annotations

import asyncio
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from suzent.tools.browser import desktop as browser_desktop

LUMA_GRID_COLS = 12
LUMA_GRID_ROWS = 8
LUMA_GRID_CELLS = LUMA_GRID_COLS * LUMA_GRID_ROWS

OVERLAY_CONTROL_ACTIONS: frozenset[str] = frozenset(
    {"stop", "close", "mute", "unmute", "toggle_mute", "hangup"}
)

OverlayKind = Literal[
    "click",
    "double_click",
    "right_click",
    "move",
    "type",
    "key",
    "scroll",
    "drag",
    "status",
    "clear",
]

OverlayPhase = Literal[
    "idle",
    "connecting",
    "listening",
    "user_speaking",
    "thinking",
    "speaking",
    "observing",
    "locating",
    "acting",
    "working",
    "error",
]

_VALID_PHASES: frozenset[str] = frozenset(
    {
        "idle",
        "connecting",
        "listening",
        "user_speaking",
        "thinking",
        "speaking",
        "observing",
        "locating",
        "acting",
        "working",
        "error",
    }
)

CoordinateSpace = Literal["auto", "physical", "dip"]
ScrollDirection = Literal["up", "down", "left", "right"]

_COORD_LIMIT = 25_000.0
_MAX_SPAN = 20_000.0

_SECRET_HINT_RE = re.compile(
    r"(?:pass(?:word|wd|code|phrase)?|\bpwd\b|secret|token|api[-_ ]?key|"
    r"credential|private[-_ ]?key|\bpin\b|\bcvv\b|\bcvc\b|\botp\b|\b2fa\b|"
    r"auth[-_ ]?code|secure|密码|口令|密钥)",
    re.IGNORECASE,
)

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{28,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(
        r"(?:password|passwd|pwd|secret|token|api[_-]?key|authorization)\s*[:=]\s*\S+",
        re.IGNORECASE,
    ),
)


def desktop_overlay_connected() -> bool:
    """True when the Electron desktop shell is connected over the local bridge."""
    bridge = getattr(browser_desktop, "desktop_bridge", None)
    return bool(bridge is not None and getattr(bridge, "socket", None) is not None)


def _finite_coord(value: int | float | None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or abs(num) > _COORD_LIMIT:
        return None
    return num


def normalize_bounds(bounds: Mapping[str, Any] | None) -> dict[str, float] | None:
    """Validate an ``{x, y, width, height}`` rectangle, rejecting off-screen sentinels."""
    if not isinstance(bounds, Mapping):
        return None
    x = _finite_coord(bounds.get("x"))
    y = _finite_coord(bounds.get("y"))
    raw_w = bounds.get("width")
    raw_h = bounds.get("height")
    if x is None or y is None or isinstance(raw_w, bool) or isinstance(raw_h, bool):
        return None
    try:
        width = float(raw_w)
        height = float(raw_h)
    except (TypeError, ValueError):
        return None
    if (
        not math.isfinite(width)
        or not math.isfinite(height)
        or width <= 0
        or height <= 0
        or width > _MAX_SPAN
        or height > _MAX_SPAN
    ):
        return None
    return {"x": x, "y": y, "width": width, "height": height}


def is_sensitive_overlay_text(
    text: str | None,
    *,
    field_hint: str | None = None,
    secure: bool = False,
) -> bool:
    """Detect password fields, secret hints, or token-shaped typed values."""
    if secure:
        return True
    if field_hint and _SECRET_HINT_RE.search(field_hint):
        return True
    if not text:
        return False
    return any(pattern.search(text) for pattern in _SECRET_VALUE_PATTERNS)


def redact_overlay_text(
    text: str | None,
    *,
    field_hint: str | None = None,
    secure: bool = False,
    max_length: int = 120,
) -> tuple[str | None, bool]:
    """Return ``(safe_text, redacted)`` suitable for HUD presentation."""
    if is_sensitive_overlay_text(text, field_hint=field_hint, secure=secure):
        return "[REDACTED]", True
    if text is None:
        return None, False
    cleaned = re.sub(r"[\r\n\t]+", " ", text).strip()
    if len(cleaned) > max_length:
        cleaned = f"{cleaned[: max(1, max_length - 1)]}…"
    return cleaned, False


def _clean_label(value: str | None, max_length: int = 80) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip()
    if not cleaned:
        return None
    return cleaned[:max_length]


def downsample_luma_grid(
    thumb_luma: bytes | bytearray | memoryview | None,
    *,
    src_width: int = 96,
    src_height: int = 60,
    cols: int = LUMA_GRID_COLS,
    rows: int = LUMA_GRID_ROWS,
) -> list[int] | None:
    """Downsample a ``96x60`` grayscale luma buffer into a compact ``12x8`` (96-byte) screen brightness grid."""
    if not thumb_luma or src_width <= 0 or src_height <= 0 or cols <= 0 or rows <= 0:
        return None
    buf = memoryview(thumb_luma)
    if len(buf) != src_width * src_height:
        return None
    grid: list[int] = []
    for r in range(rows):
        y0 = (r * src_height) // rows
        y1 = max(y0 + 1, ((r + 1) * src_height) // rows)
        for c in range(cols):
            x0 = (c * src_width) // cols
            x1 = max(x0 + 1, ((c + 1) * src_width) // cols)
            total = 0
            count = 0
            for y in range(y0, y1):
                row_off = y * src_width
                for x in range(x0, x1):
                    total += buf[row_off + x]
                    count += 1
            grid.append(round(total / count) if count else 128)
    return grid


def _sanitize_luma_grid(raw: Sequence[int] | None) -> list[int] | None:
    if raw is None or isinstance(raw, (str, bytes, bytearray)):
        return None
    if len(raw) != LUMA_GRID_CELLS:
        return None
    out: list[int] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        val = int(round(item))
        out.append(max(0, min(255, val)))
    return out


def build_overlay_event(
    kind: OverlayKind,
    *,
    x: float | None = None,
    y: float | None = None,
    from_x: float | None = None,
    from_y: float | None = None,
    bounds: Mapping[str, Any] | None = None,
    from_bounds: Mapping[str, Any] | None = None,
    label: str | None = None,
    text: str | None = None,
    field_hint: str | None = None,
    secure: bool = False,
    combo: str | None = None,
    direction: ScrollDirection | str | None = None,
    button: Literal["left", "right", "middle"] | str | None = None,
    count: int | None = None,
    duration_ms: int | None = None,
    space: CoordinateSpace = "auto",
    phase: OverlayPhase | str | None = None,
    session_active: bool | None = None,
    watching_screen: bool | None = None,
    watch_tick: bool | None = None,
    working: bool | None = None,
    muted: bool | None = None,
    luma_grid: Sequence[int] | None = None,
    speaker: Literal["user", "assistant"] | str | None = None,
    transcript: str | None = None,
    transcript_final: bool | None = None,
    step: str | None = None,
) -> dict[str, Any]:
    """Construct a sanitized JSON-serializable desktop overlay payload."""
    if kind == "clear":
        return {"kind": "clear"}

    effective_kind: OverlayKind = kind
    if effective_kind == "click":
        if button == "right":
            effective_kind = "right_click"
        elif isinstance(count, int) and count >= 2:
            effective_kind = "double_click"

    event: dict[str, Any] = {"kind": effective_kind, "space": space}

    norm_bounds = normalize_bounds(bounds)
    norm_from_bounds = normalize_bounds(from_bounds)
    px = _finite_coord(x)
    py = _finite_coord(y)
    if (px is None or py is None) and norm_bounds is not None:
        px = norm_bounds["x"] + norm_bounds["width"] / 2.0
        py = norm_bounds["y"] + norm_bounds["height"] / 2.0

    fx = _finite_coord(from_x)
    fy = _finite_coord(from_y)
    if (fx is None or fy is None) and norm_from_bounds is not None:
        fx = norm_from_bounds["x"] + norm_from_bounds["width"] / 2.0
        fy = norm_from_bounds["y"] + norm_from_bounds["height"] / 2.0

    if px is not None and py is not None:
        event["x"] = px
        event["y"] = py
    if fx is not None and fy is not None:
        event["fromX"] = fx
        event["fromY"] = fy
    if norm_bounds is not None:
        event["bounds"] = norm_bounds
    if norm_from_bounds is not None:
        event["fromBounds"] = norm_from_bounds

    clean_lbl = _clean_label(label)
    if clean_lbl is not None:
        event["label"] = clean_lbl

    combined_hint = " ".join(part for part in (field_hint, clean_lbl) if part) or None
    if text is not None or secure or effective_kind == "type":
        safe_text, was_redacted = redact_overlay_text(
            text, field_hint=combined_hint, secure=secure
        )
        if safe_text is not None:
            event["text"] = safe_text
        if was_redacted:
            event["redacted"] = True

    clean_combo = _clean_label(combo, max_length=64)
    if clean_combo is not None:
        event["combo"] = clean_combo

    if direction in ("up", "down", "left", "right"):
        event["direction"] = direction
    if button in ("left", "right", "middle"):
        event["button"] = button
    if isinstance(count, int) and not isinstance(count, bool) and count >= 1:
        event["count"] = min(count, 10)
    if (
        isinstance(duration_ms, int)
        and not isinstance(duration_ms, bool)
        and duration_ms > 0
    ):
        event["durationMs"] = max(80, min(2500, duration_ms))

    if isinstance(phase, str) and phase in _VALID_PHASES:
        event["phase"] = phase
    if isinstance(session_active, bool):
        event["sessionActive"] = session_active
    if isinstance(watching_screen, bool):
        event["watchingScreen"] = watching_screen
    if isinstance(watch_tick, bool) and watch_tick:
        event["watchTick"] = True
    if isinstance(working, bool):
        event["working"] = working
    if isinstance(muted, bool):
        event["muted"] = muted
    clean_grid = _sanitize_luma_grid(luma_grid)
    if clean_grid is not None:
        event["lumaGrid"] = clean_grid
    if speaker in ("user", "assistant"):
        event["speaker"] = speaker
    if transcript is not None:
        safe_tr, _ = redact_overlay_text(transcript, max_length=160)
        if safe_tr is not None:
            event["transcript"] = safe_tr
    if isinstance(transcript_final, bool):
        event["transcriptFinal"] = transcript_final
    if step is not None:
        safe_step, _ = redact_overlay_text(step, max_length=96)
        if safe_step is not None:
            event["step"] = safe_step

    return event


async def emit_desktop_overlay(
    kind: OverlayKind,
    *,
    x: float | None = None,
    y: float | None = None,
    from_x: float | None = None,
    from_y: float | None = None,
    bounds: Mapping[str, Any] | None = None,
    from_bounds: Mapping[str, Any] | None = None,
    label: str | None = None,
    text: str | None = None,
    field_hint: str | None = None,
    secure: bool = False,
    combo: str | None = None,
    direction: ScrollDirection | str | None = None,
    button: Literal["left", "right", "middle"] | str | None = None,
    count: int | None = None,
    duration_ms: int | None = None,
    space: CoordinateSpace = "auto",
    phase: OverlayPhase | str | None = None,
    session_active: bool | None = None,
    watching_screen: bool | None = None,
    watch_tick: bool | None = None,
    working: bool | None = None,
    muted: bool | None = None,
    luma_grid: Sequence[int] | None = None,
    speaker: Literal["user", "assistant"] | str | None = None,
    transcript: str | None = None,
    transcript_final: bool | None = None,
    step: str | None = None,
    timeout: float = 0.15,
) -> bool:
    """Emit one desktop CUA overlay event if the Electron shell is connected.

    Returns ``False`` immediately (0 ms no-op) when no desktop shell is
    connected or if sending fails. Never raises.
    """
    if not desktop_overlay_connected():
        return False
    bridge = getattr(browser_desktop, "desktop_bridge", None)
    if bridge is None:
        return False
    try:
        payload = build_overlay_event(
            kind,
            x=x,
            y=y,
            from_x=from_x,
            from_y=from_y,
            bounds=bounds,
            from_bounds=from_bounds,
            label=label,
            text=text,
            field_hint=field_hint,
            secure=secure,
            combo=combo,
            direction=direction,
            button=button,
            count=count,
            duration_ms=duration_ms,
            space=space,
            phase=phase,
            session_active=session_active,
            watching_screen=watching_screen,
            watch_tick=watch_tick,
            working=working,
            muted=muted,
            luma_grid=luma_grid,
            speaker=speaker,
            transcript=transcript,
            transcript_final=transcript_final,
            step=step,
        )
        return await bridge.notify_overlay(payload, timeout=timeout)
    except Exception:
        return False


def fire_desktop_overlay(
    kind: OverlayKind,
    **kwargs: Any,
) -> bool:
    """Non-awaiting 1-line helper for synchronous or streaming desktop tools."""
    if not desktop_overlay_connected():
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False
    task = loop.create_task(emit_desktop_overlay(kind, **kwargs))
    task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
    return True


async def handle_overlay_control(params: Mapping[str, Any] | None) -> dict[str, Any]:
    """Handle user-initiated voice & CUA micro-controls from the Electron overlay."""
    action = str((params or {}).get("action") or "").strip().lower()
    if action not in OVERLAY_CONTROL_ACTIONS:
        return {"ok": False, "error": f"unsupported overlay action: {action}"}

    stopped_sessions = 0
    controlled_bridges = 0
    if action in {"stop", "close", "hangup"}:
        try:
            from suzent.desktop.session import abort_all_active_desktop_sessions

            stopped_sessions = abort_all_active_desktop_sessions(
                reason="Stopped by user from overlay"
            )
        except Exception:
            pass

    try:
        from suzent.voice.realtime import control_active_voice_overlays

        controlled_bridges = await control_active_voice_overlays(action)
    except Exception:
        pass

    if action in {"close", "hangup"}:
        await emit_desktop_overlay("clear")
    elif action == "stop" and controlled_bridges == 0:
        await emit_desktop_overlay(
            "status",
            phase="idle",
            session_active=False,
            step="Stopped by user",
        )
    return {
        "ok": True,
        "action": action,
        "stopped_sessions": stopped_sessions,
        "controlled_bridges": controlled_bridges,
    }
