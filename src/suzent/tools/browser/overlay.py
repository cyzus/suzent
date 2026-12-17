"""Shared browser visual feedback helpers and Closed Shadow DOM overlay script.

Aligned 1-to-1 with Suzent's calm monochrome Desktop CUA / Skydive overlay
(`apps/desktop/src/desktopOverlayPage.ts`):
- Calm 1.5px monochrome dual-keyline target highlight + linear SVG action badge
- Symmetrical geometric delta SVG pointer + thin monochrome concentric ripples
- Frameless 24^3 WebGL2 Bayer-8 6-tone dithered 3D voxel companion with
  action-locked M2 / M3 / M4 physical fields (isometric wireframe SVG fallback)
- Whisper-quiet 1px frosted translucent HUD card with LOCK + REDACTED masking
- Mounted on `document.documentElement` (`<html>`, outside `<body>`) inside a
  `closed` Shadow Root with `pointer-events: none` and zero `innerHTML` so
  strict CSP / Trusted Types, hit-testing, and DOM snapshots stay pristine.
"""

from __future__ import annotations

import re
import time
from typing import Any

# Visual pacing constants (applied only when a human observer can see the page)
CURSOR_GLIDE_DELAY = 0.14
BATCH_STEP_DELAY = 0.14

_SENSITIVE_PATTERN = re.compile(
    r"(password|passwd|pwd|secret|token|api[-_ ]?key|otp|totp|2fa|mfa|pin\b|"
    r"passcode|cvv|cvc|csc|cc[-_ ]|card[-_ ]?number|verification[-_ ]?code|"
    r"one[-_ ]?time[-_ ]?code|security[-_ ]?code|密码|口令|验证码|安全码|卡号|密钥)",
    re.IGNORECASE,
)

ACTION_TAGS: dict[str, str] = {
    "open": "OPEN",
    "new_tab": "NEW TAB",
    "select_tab": "TAB",
    "close_tab": "CLOSE TAB",
    "click": "CLICK",
    "dblclick": "DBL-CLICK",
    "hover": "HOVER",
    "fill": "FILL",
    "type": "TYPE",
    "press": "KEY",
    "click_coords": "CLICK",
    "scroll": "SCROLL",
    "back": "BACK",
    "forward": "FORWARD",
    "reload": "RELOAD",
    "refresh": "RELOAD",
    "run_js": "RUN JS",
}


def _compact(text: str | None, limit: int = 40) -> str:
    if not text:
        return ""
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def is_sensitive_field(item: dict[str, Any] | None) -> bool:
    """Return True when a snapshot/element descriptor looks like a secret field."""
    if not item:
        return False
    input_type = str(item.get("type") or item.get("dom_type") or "").strip().lower()
    if input_type == "password":
        return True
    haystack = " ".join(
        str(item.get(key) or "")
        for key in (
            "type",
            "dom_type",
            "name",
            "id",
            "label",
            "autocomplete",
            "placeholder",
        )
    )
    return bool(_SENSITIVE_PATTERN.search(haystack))


def format_target_label(
    command: str,
    *,
    ref: str | None = None,
    item: dict[str, Any] | None = None,
    url: str | None = None,
    x: float | None = None,
    y: float | None = None,
) -> str:
    """Human-friendly concise target label for status bars and in-page HUD."""
    if item:
        label = _compact(
            item.get("label") or item.get("name") or item.get("placeholder"), 34
        )
        tag = str(item.get("tag") or item.get("role") or "").lower()
        if label:
            return label
        if tag and ref:
            return f"<{tag}> {ref}"
        if tag:
            return f"<{tag}>"
    if url:
        return _compact(url, 48)
    if command == "click_coords" and x is not None and y is not None:
        return f"({int(round(x))}, {int(round(y))})"
    if ref:
        return ref
    return ""


_NON_PRINTABLE_KEYS = frozenset(
    {
        "enter",
        "return",
        "tab",
        "escape",
        "esc",
        "backspace",
        "delete",
        "arrowup",
        "arrowdown",
        "arrowleft",
        "arrowright",
        "home",
        "end",
        "pageup",
        "pagedown",
    }
)


def _is_printable_keypress(value: str | None) -> bool:
    if not value:
        return False
    key = value.strip()
    if len(key) == 1:
        return True
    low = key.lower()
    if low in _NON_PRINTABLE_KEYS or (low.startswith("f") and low[1:].isdigit()):
        return False
    # Shift+X produces a printable character, whereas Ctrl/Alt/Meta chords are shortcuts.
    parts = [p.strip().lower() for p in key.split("+") if p.strip()]
    if any(
        mod in {"control", "ctrl", "alt", "meta", "command", "cmd"}
        for mod in parts[:-1]
    ):
        return False
    if parts and parts[-1] not in _NON_PRINTABLE_KEYS and len(parts[-1]) == 1:
        return True
    return low == "space"


def build_action_event(
    command: str,
    *,
    ref: str | None = None,
    item: dict[str, Any] | None = None,
    value: str | None = None,
    url: str | None = None,
    x: float | None = None,
    y: float | None = None,
    dx: int | None = None,
    dy: int | None = None,
    rect: dict[str, float] | None = None,
    step_index: int | None = None,
    step_total: int | None = None,
) -> dict[str, Any]:
    """Build a normalized action payload for both in-page HUD and WebSocket UI."""
    tag = ACTION_TAGS.get(command, command.upper())
    sensitive = is_sensitive_field(item) and (
        command in {"fill", "type"}
        or (command == "press" and _is_printable_keypress(value))
    )
    target = format_target_label(command, ref=ref, item=item, url=url, x=x, y=y)

    shown_value: str | None = None
    if command in {"fill", "type"} and value is not None:
        if sensitive:
            shown_value = "••••••"
        elif value == "":
            shown_value = "(clear)"
        else:
            shown_value = f'"{_compact(value, 28)}"'
    elif command == "press" and value:
        shown_value = "••••••" if sensitive else _compact(value, 24)
    elif command == "scroll":
        delta_y = dy or 0
        delta_x = dx or 0
        if abs(delta_y) >= abs(delta_x):
            arrow = "↓" if delta_y >= 0 else "↑"
            shown_value = f"{arrow} {abs(delta_y)}px"
        else:
            arrow = "→" if delta_x >= 0 else "←"
            shown_value = f"{arrow} {abs(delta_x)}px"

    parts: list[str] = [tag]
    if target:
        quoted = bool(item and (item.get("label") or item.get("name")))
        parts.append(f'"{target}"' if quoted else target)
    if shown_value:
        parts.append(shown_value)
    summary = " · ".join(parts)

    step = (
        f"{step_index}/{step_total}"
        if step_index is not None and step_total is not None and step_total > 1
        else None
    )

    return {
        "type": "action",
        "command": command,
        "tag": tag,
        "ref": ref,
        "target": target,
        "value": shown_value,
        "sensitive": sensitive,
        "summary": summary,
        "step": step,
        "x": round(float(x), 1) if x is not None else None,
        "y": round(float(y), 1) if y is not None else None,
        "dx": dx,
        "dy": dy,
        "rect": rect,
        "timestamp": int(time.time() * 1000),
    }


OVERLAY_SHOW_SCRIPT = r"""
(el, payload) => {
  const root = document.documentElement;
  if (!root) return false;

  const SENSITIVE_RE = /password|passwd|pwd|secret|token|api[-_ ]?key|\bpin\b|otp|totp|2fa|mfa|passcode|cvv|cvc|csc|cc[-_ ]|card.?number|one[-_ ]?time[-_ ]?code|verification.?code|security.?code|密码|口令|验证码|安全码|卡号|密钥/i;

  const isDomSensitive = (node) => {
    if (!node || node.nodeType !== 1) return false;
    const type = (node.getAttribute('type') || node.type || '').toLowerCase();
    if (type === 'password') return true;
    const bag = [
      type,
      node.getAttribute('autocomplete') || '',
      node.getAttribute('name') || '',
      node.getAttribute('id') || '',
      node.getAttribute('aria-label') || '',
      node.getAttribute('placeholder') || '',
    ].join(' ');
    return SENSITIVE_RE.test(bag);
  };

  const setHostStyles = (node, styles) => {
    for (const [k, v] of Object.entries(styles)) {
      node.style.setProperty(k, v, 'important');
    }
  };

  const setStyles = (node, styles) => {
    for (const [k, v] of Object.entries(styles)) {
      node.style.setProperty(k, v);
    }
  };

  const svgNS = 'http://www.w3.org/2000/svg';
  const makeSvg = (w, h, vb, strokeW = '1.5') => {
    const s = document.createElementNS(svgNS, 'svg');
    s.setAttribute('width', String(w));
    s.setAttribute('height', String(h));
    s.setAttribute('viewBox', vb);
    s.setAttribute('fill', 'none');
    s.setAttribute('stroke', 'currentColor');
    s.setAttribute('stroke-width', strokeW);
    setStyles(s, { 'display': 'block', 'flex-shrink': '0' });
    return s;
  };
  const svgEl = (parent, tag, attrs) => {
    const n = document.createElementNS(svgNS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    parent.appendChild(n);
    return n;
  };

  const buildActionIcon = (kind, size = 11) => {
    const s = makeSvg(size, size, '0 0 12 12', kind === 'dblclick' ? '1.4' : '1.5');
    if (kind === 'dblclick') {
      svgEl(s, 'path', { d: 'M2 2L5.1 9.8L6.5 6.8L9.6 5.5L2 2Z' });
      svgEl(s, 'path', { d: 'M7.2 1.5H10.5V4.8' });
    } else if (kind === 'fill' || kind === 'type') {
      svgEl(s, 'line', { x1: 3.5, y1: 2, x2: 8.5, y2: 2 });
      svgEl(s, 'line', { x1: 6, y1: 2, x2: 6, y2: 10 });
      svgEl(s, 'line', { x1: 3.5, y1: 10, x2: 8.5, y2: 10 });
    } else if (kind === 'press') {
      svgEl(s, 'rect', { x: 1.5, y: 2.5, width: 9, height: 7 });
      svgEl(s, 'path', { d: 'M4 6.5H8V5' });
    } else if (kind === 'scroll') {
      svgEl(s, 'path', { d: 'M4 4L6 2L8 4' });
      svgEl(s, 'path', { d: 'M4 8L6 10L8 8' });
      svgEl(s, 'line', { x1: 6, y1: 2.2, x2: 6, y2: 9.8 });
    } else if (kind === 'hover') {
      svgEl(s, 'line', { x1: 6, y1: 1.5, x2: 6, y2: 10.5 });
      svgEl(s, 'line', { x1: 1.5, y1: 6, x2: 10.5, y2: 6 });
    } else if (kind === 'open' || kind === 'new_tab' || kind === 'reload' || kind === 'refresh' || kind === 'back' || kind === 'forward') {
      svgEl(s, 'circle', { cx: 6, cy: 6, r: 4.2 });
      svgEl(s, 'line', { x1: 1.9, y1: 6, x2: 10.1, y2: 6 });
    } else {
      svgEl(s, 'path', { d: 'M2 1.8L5.3 10.2L6.8 6.9L10.2 5.5L2 1.8Z' });
    }
    return s;
  };

  const buildDirIcon = (dir) => {
    const s = makeSvg(10, 10, '0 0 10 10', '1.6');
    const dMap = {
      up: 'M2 6.5L5 3.5L8 6.5',
      down: 'M2 3.5L5 6.5L8 3.5',
      left: 'M6.5 2L3.5 5L6.5 8',
      right: 'M3.5 2L6.5 5L3.5 8',
    };
    svgEl(s, 'path', { d: dMap[dir] || dMap.down });
    return s;
  };

  const buildLockIcon = () => {
    const s = makeSvg(9, 9, '0 0 10 10', '1.4');
    svgEl(s, 'rect', { x: 2, y: 4.5, width: 6, height: 4.2 });
    svgEl(s, 'path', { d: 'M3.3 4.5V3.1C3.3 2.1 4 1.5 5 1.5C6 1.5 6.7 2.1 6.7 3.1V4.5' });
    return s;
  };

  let state = globalThis.__suzentOverlay;
  if (!state || !state.host || !state.host.isConnected || state.host.parentNode !== root) {
    if (state && typeof state.destroy === 'function') {
      try { state.destroy(); } catch {}
    }

    const host = document.createElement('div');
    host.setAttribute('data-suzent-overlay', '1');
    host.setAttribute('aria-hidden', 'true');
    host.setAttribute('role', 'presentation');
    setHostStyles(host, {
      'all': 'initial',
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '0px',
      'height': '0px',
      'overflow': 'visible',
      'pointer-events': 'none',
      'z-index': '2147483647',
    });

    const shadow = host.attachShadow({ mode: 'closed' });
    const SANS = '-apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';
    const MONO = '"JetBrains Mono", "SFMono-Regular", Consolas, Menlo, Monaco, "Liberation Mono", monospace';
    const INK = '#141417';

    // Whisper-quiet 1px monochrome edge + 2px top tension hairline (Scheme D Edge Whisper)
    const frame = document.createElement('div');
    setStyles(frame, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '100vw',
      'height': '100vh',
      'box-shadow': 'inset 0 2px 0 0 rgba(20, 20, 23, 0.78), inset 0 3px 0 0 rgba(255, 255, 255, 0.85), inset 0 0 0 1px rgba(20, 20, 23, 0.14)',
      'pointer-events': 'none',
      'box-sizing': 'border-box',
      'opacity': '0',
      'transition': 'opacity 180ms ease',
    });

    // Monochrome dual-keyline trajectory layer
    const trailSvg = document.createElementNS(svgNS, 'svg');
    setStyles(trailSvg, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '100vw',
      'height': '100vh',
      'overflow': 'visible',
      'pointer-events': 'none',
      'opacity': '0',
      'transition': 'opacity 180ms ease',
    });
    const trailOuter = svgEl(trailSvg, 'path', {
      fill: 'none',
      stroke: 'rgba(255, 255, 255, 0.88)',
      'stroke-width': '2.4',
      'stroke-dasharray': '5 4',
    });
    const trailInner = svgEl(trailSvg, 'path', {
      fill: 'none',
      stroke: INK,
      'stroke-width': '1.2',
      'stroke-dasharray': '5 4',
      'stroke-opacity': '0.58',
    });
    const trailOrigin = svgEl(trailSvg, 'rect', {
      width: '5',
      height: '5',
      fill: '#FFFFFF',
      stroke: INK,
      'stroke-width': '1.2',
    });

    // Calm 1.5px high-contrast monochrome dual-keyline target highlight frame
    const box = document.createElement('div');
    setStyles(box, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '0px',
      'height': '0px',
      'border': '1.5px solid ' + INK,
      'border-radius': '3px',
      'box-shadow': '0 0 0 1px rgba(255, 255, 255, 0.92), inset 0 0 0 1px rgba(255, 255, 255, 0.72)',
      'background': 'rgba(255, 255, 255, 0.03)',
      'pointer-events': 'none',
      'box-sizing': 'border-box',
      'opacity': '0',
      'transition': 'opacity 160ms ease',
    });

    const boxBadge = document.createElement('div');
    setStyles(boxBadge, {
      'position': 'absolute',
      'top': '-18px',
      'right': '-1px',
      'display': 'inline-flex',
      'align-items': 'center',
      'gap': '4px',
      'height': '16px',
      'padding': '0 5px',
      'border-radius': '2px',
      'background': '#141417',
      'color': '#FFFFFF',
      'box-shadow': '0 0 0 1px rgba(255, 255, 255, 0.86)',
      'font-family': MONO,
      'font-size': '9px',
      'font-weight': '600',
      'letter-spacing': '0.06em',
      'line-height': '1',
      'white-space': 'nowrap',
      'pointer-events': 'none',
    });
    const boxBadgeIcon = document.createElement('span');
    setStyles(boxBadgeIcon, {
      'display': 'inline-flex',
      'align-items': 'center',
      'justify-content': 'center',
      'width': '10px',
      'height': '10px',
    });
    const boxBadgeText = document.createElement('span');
    boxBadge.appendChild(boxBadgeIcon);
    boxBadge.appendChild(boxBadgeText);
    box.appendChild(boxBadge);

    const rippleLayer = document.createElement('div');
    setStyles(rippleLayer, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '100vw',
      'height': '100vh',
      'overflow': 'visible',
      'pointer-events': 'none',
    });

    // Symmetrical geometric delta SVG cursor (tip hotspot at 1.5, 1.5 — matches desktopOverlayPage.ts)
    const cursor = document.createElement('div');
    setStyles(cursor, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '24px',
      'height': '24px',
      'pointer-events': 'none',
      'opacity': '0',
      'transform-origin': '1.5px 1.5px',
    });

    const cursorInner = document.createElement('div');
    setStyles(cursorInner, {
      'width': '24px',
      'height': '24px',
      'transform-origin': '1.5px 1.5px',
      'filter': 'drop-shadow(0 1px 2px rgba(0, 0, 0, 0.20))',
    });

    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('width', '24');
    svg.setAttribute('height', '24');
    svg.setAttribute('viewBox', '0 0 26 26');
    svg.setAttribute('fill', 'none');
    setStyles(svg, { 'display': 'block', 'overflow': 'visible' });
    svgEl(svg, 'path', {
      d: 'M1.5 1.5L8.6 21.4L11.8 14.2L19.4 11.4L1.5 1.5Z',
      stroke: '#FFFFFF',
      'stroke-width': '2.5',
      'stroke-linejoin': 'miter',
    });
    svgEl(svg, 'path', {
      d: 'M1.5 1.5L8.6 21.4L11.8 14.2L19.4 11.4L1.5 1.5Z',
      fill: INK,
      stroke: '#000000',
      'stroke-width': '1.1',
      'stroke-linejoin': 'miter',
    });
    cursorInner.appendChild(svg);
    cursor.appendChild(cursorInner);

    // Whisper-quiet frosted scroll capsule
    const scrollPill = document.createElement('div');
    setStyles(scrollPill, {
      'position': 'fixed',
      'right': '18px',
      'top': '50%',
      'transform': 'translateY(-50%)',
      'display': 'inline-flex',
      'align-items': 'center',
      'gap': '4px',
      'height': '22px',
      'padding': '0 8px',
      'border-radius': '5px',
      'background': 'rgba(255, 255, 255, 0.88)',
      'backdrop-filter': 'blur(14px)',
      '-webkit-backdrop-filter': 'blur(14px)',
      'color': '#18181B',
      'border': '1px solid rgba(0, 0, 0, 0.10)',
      'box-shadow': '0 4px 14px rgba(0, 0, 0, 0.10)',
      'font-family': MONO,
      'font-size': '10px',
      'font-weight': '600',
      'letter-spacing': '0.05em',
      'white-space': 'nowrap',
      'pointer-events': 'none',
      'opacity': '0',
    });

    // Bottom-right HUD: Frameless 24^3 Bayer-8 3D Voxel Companion + Whisper-Quiet 1px Frosted Slate Card
    const hud = document.createElement('div');
    setStyles(hud, {
      'position': 'fixed',
      'right': '18px',
      'bottom': '18px',
      'display': 'flex',
      'flex-direction': 'row-reverse',
      'align-items': 'center',
      'gap': '8px',
      'pointer-events': 'none',
      'opacity': '0',
      'transition': 'opacity 200ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1)',
    });

    const voxelWrap = document.createElement('div');
    setStyles(voxelWrap, {
      'width': '72px',
      'height': '72px',
      'flex-shrink': '0',
      'display': 'flex',
      'align-items': 'center',
      'justify-content': 'center',
      'pointer-events': 'none',
    });
    const voxelCanvas = document.createElement('canvas');
    setStyles(voxelCanvas, { 'width': '72px', 'height': '72px', 'display': 'block' });
    const voxelFallback = makeSvg(34, 34, '0 0 24 24', '1.4');
    svgEl(voxelFallback, 'path', { d: 'M12 2L20.5 7V17L12 22L3.5 17V7L12 2Z' });
    svgEl(voxelFallback, 'path', { d: 'M12 22V12M12 12L20.5 7M12 12L3.5 7' });
    setStyles(voxelFallback, { 'display': 'none', 'color': '#18181B', 'opacity': '0.78' });
    voxelWrap.appendChild(voxelCanvas);
    voxelWrap.appendChild(voxelFallback);

    const hudCard = document.createElement('div');
    setStyles(hudCard, {
      'max-width': '308px',
      'min-width': '146px',
      'border-radius': '8px',
      'background': 'rgba(255, 255, 255, 0.88)',
      'backdrop-filter': 'blur(14px)',
      '-webkit-backdrop-filter': 'blur(14px)',
      'border': '1px solid rgba(0, 0, 0, 0.10)',
      'box-shadow': '0 6px 24px rgba(0, 0, 0, 0.12)',
      'color': '#18181B',
      'font-family': SANS,
      'overflow': 'hidden',
      'pointer-events': 'none',
    });

    const hudTagWrap = document.createElement('div');
    setStyles(hudTagWrap, {
      'display': 'flex',
      'align-items': 'center',
      'gap': '6px',
      'padding': '5px 10px 4px',
      'font-family': MONO,
      'font-size': '9.5px',
      'font-weight': '600',
      'letter-spacing': '0.05em',
      'color': '#71717A',
    });
    const hudIcon = document.createElement('span');
    setStyles(hudIcon, {
      'display': 'inline-flex',
      'align-items': 'center',
      'justify-content': 'center',
      'width': '11px',
      'height': '11px',
    });
    const hudTag = document.createElement('span');
    const hudStep = document.createElement('span');
    setStyles(hudStep, {
      'margin-left': 'auto',
      'padding': '1px 4px',
      'border-radius': '3px',
      'border': '1px solid rgba(0, 0, 0, 0.12)',
      'font-size': '8.5px',
      'letter-spacing': '0.04em',
      'display': 'none',
    });
    hudTagWrap.appendChild(hudIcon);
    hudTagWrap.appendChild(hudTag);
    hudTagWrap.appendChild(hudStep);

    const hudText = document.createElement('div');
    setStyles(hudText, {
      'display': 'flex',
      'align-items': 'center',
      'gap': '5px',
      'padding': '4px 10px 6px',
      'border-top': '1px solid rgba(0, 0, 0, 0.08)',
      'background': 'rgba(0, 0, 0, 0.03)',
      'color': '#18181B',
      'font-family': MONO,
      'font-size': '10.5px',
      'font-weight': '500',
      'white-space': 'nowrap',
      'overflow': 'hidden',
      'text-overflow': 'ellipsis',
    });

    hudCard.appendChild(hudTagWrap);
    hudCard.appendChild(hudText);
    hud.appendChild(voxelWrap);
    hud.appendChild(hudCard);

    shadow.appendChild(frame);
    shadow.appendChild(trailSvg);
    shadow.appendChild(box);
    shadow.appendChild(rippleLayer);
    shadow.appendChild(scrollPill);
    shadow.appendChild(hud);
    shadow.appendChild(cursor);
    root.appendChild(host);

    // Action-choreographed 24^3 Bayer-8 Dithered WebGL2 Voxel Engine (synced with desktopOverlayPage.ts)
    const choreo = {
      dirX: -0.6,
      dirY: -0.5,
      observeAt: -99,
      actionKind: null,
      actionStartAt: -99,
      snaps: [],
      scrollTicks: [],
      scrollAxisX: 0,
      scrollAxisY: -1,
      typeTaps: [],
      keyThudAt: -99,
      active: false,
    };

    let startVoxelLoop = () => {};
    let stopVoxelGl = () => {};
    (() => {
      // Pure 2D Canvas Bayer-8 6-tone dithered 3D Voxel Engine:
      // Zero WebGL context consumption on third-party sites (never evicts page WebGL contexts)
      // and immune to headless Chromium WebGL context loss during CDP screencast/screenshots.
      let ctx = null;
      try {
        ctx = voxelCanvas.getContext('2d');
      } catch {
        ctx = null;
      }
      if (!ctx) {
        setStyles(voxelCanvas, { 'display': 'none' });
        setStyles(voxelFallback, { 'display': 'block' });
        return;
      }

      const CUBE_GRID = 16;
      const VOXEL_UNIT = 1 / CUBE_GRID;
      const DEG = Math.PI / 180;
      const CAM_Z = 410 / 82;
      const VIEW_H = 2.40;
      const PX_SIZE = 128;
      voxelCanvas.width = PX_SIZE;
      voxelCanvas.height = PX_SIZE;

      const imgData = ctx.createImageData(PX_SIZE, PX_SIZE);
      const u32 = new Uint32Array(imgData.data.buffer);
      const zBuf = new Float32Array(PX_SIZE * PX_SIZE);
      const lBuf = new Float32Array(PX_SIZE * PX_SIZE);

      const BAYER8 = new Float32Array(64);
      const glB2 = (ax, ay) => {
        const fx = Math.floor(ax), fy = Math.floor(ay);
        const v = fx * 0.5 + fy * fy * 0.75;
        return v - Math.floor(v);
      };
      const glB4 = (ax, ay) => glB2(0.5 * ax, 0.5 * ay) * 0.25 + glB2(ax, ay);
      const glB8 = (ax, ay) => glB4(0.5 * ax, 0.5 * ay) * 0.25 + glB2(ax, ay);
      for (let y = 0; y < 8; y++) {
        for (let x = 0; x < 8; x++) {
          BAYER8[y * 8 + x] = glB8(x, y) + 0.5 / 64.0;
        }
      }

      const IDLE_KF = [
        [0, 0, 0, -1],
        [0.32, -4, 14, 1],
        [0.66, 4, 6, 0],
        [1, 0, 0, -1],
      ];
      const easeInOut = (x) => {
        const c = Math.max(0, Math.min(1, x));
        return c * c * (3 - 2 * c);
      };
      const easeOutCubic = (x) => 1 - Math.pow(1 - Math.max(0, Math.min(1, x)), 3);
      const springSnap = (x) => {
        if (x <= 0) return 0;
        if (x >= 1) return 1;
        return 1 - Math.exp(-7.5 * x) * Math.cos(12.0 * x);
      };
      const idlePose = (t) => {
        const p = (t % 8) / 8;
        let a = IDLE_KF[0], b = IDLE_KF[1];
        for (let i = 0; i < 3; i++) {
          if (p >= IDLE_KF[i][0] && p <= IDLE_KF[i + 1][0]) {
            a = IDLE_KF[i];
            b = IDLE_KF[i + 1];
          }
        }
        const f = easeInOut((p - a[0]) / (b[0] - a[0]));
        return [a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f];
      };

      const vox = [];
      const midSplit = CUBE_GRID * 0.5 - 0.5;
      const maxIdx = CUBE_GRID - 1;
      for (let i = 0; i < CUBE_GRID; i++) {
        for (let j = 0; j < CUBE_GRID; j++) {
          for (let k = 0; k < CUBE_GRID; k++) {
            const front = k === maxIdx, back = k === 0, top = j === maxIdx, bot = j === 0, right = i === maxIdx, left = i === 0;
            if (!(front || back || top || bot || right || left)) continue;
            const px = (i + 0.5) * VOXEL_UNIT - 0.5;
            const py = (j + 0.5) * VOXEL_UNIT - 0.5;
            const pz = (k + 0.5) * VOXEL_UNIT - 0.5;
            const r0 = Math.hypot(px, py, pz);
            let baseL = 0.05;
            if (top) baseL = 0.29 + 0.21 * (k / maxIdx) + 0.12 * (i / maxIdx);
            else if (right) baseL = 0.15 + 0.17 * (j / maxIdx) + 0.08 * (k / maxIdx);
            else if (left) baseL = 0.08 + 0.12 * (j / maxIdx) + 0.05 * (k / maxIdx);
            else if (front) baseL = 0.11 + 0.14 * (j / maxIdx) + 0.06 * (i / maxIdx);
            const octX = i < CUBE_GRID * 0.5 ? -1 : 1;
            const octY = j < CUBE_GRID * 0.5 ? -1 : 1;
            const octZ = k < CUBE_GRID * 0.5 ? -1 : 1;
            const octIdx = (octX > 0 ? 1 : 0) + (octY > 0 ? 2 : 0) + (octZ > 0 ? 4 : 0);
            const onSeam = Math.abs(i - midSplit) < 0.85 || Math.abs(j - midSplit) < 0.85 || Math.abs(k - midSplit) < 0.85;
            vox.push({ i, j, k, front, back, top, bot, right, left, px, py, pz, r0, baseL, octX, octY, octZ, octIdx, onSeam, d: 0, glow: baseL });
          }
        }
      }

      const FACES = [
        { nx: 0, ny: 1, nz: 0, c: [[-1,1,-1],[-1,1,1],[1,1,1],[1,1,-1]], kind: 0 },
        { nx: 0, ny: -1, nz: 0, c: [[-1,-1,-1],[1,-1,-1],[1,-1,1],[-1,-1,1]], kind: 1 },
        { nx: 0, ny: 0, nz: 1, c: [[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]], kind: 2 },
        { nx: 0, ny: 0, nz: -1, c: [[1,-1,-1],[-1,-1,-1],[-1,1,-1],[1,1,-1]], kind: 3 },
        { nx: 1, ny: 0, nz: 0, c: [[1,-1,-1],[1,1,-1],[1,1,1],[1,-1,1]], kind: 4 },
        { nx: -1, ny: 0, nz: 0, c: [[-1,-1,1],[-1,1,1],[-1,1,-1],[-1,-1,-1]], kind: 5 },
      ];

      const darkMedia = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null;
      const reduceMedia = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
      const fScale = (PX_SIZE * 0.5) / (VIEW_H * 0.5) * CAM_Z;

      let voxelRaf = 0;
      let smoothPitch = 0, smoothYaw = 0, smoothLungeX = 0, smoothLungeY = 0;
      const sxArr = new Float32Array(4);
      const syArr = new Float32Array(4);

      const drawVoxelFrame = (nowMs) => {
        if (!choreo.active) {
          voxelRaf = 0;
          return;
        }
        const reduced = Boolean(reduceMedia && reduceMedia.matches);
        const t = reduced ? 0 : nowMs / 1000;
        const realT = nowMs / 1000;
        const dark = Boolean(darkMedia && darkMedia.matches);

        let octSep = 0, coreActive = false, targetYaw = 0, targetPitch = 0, lungeX = 0, lungeY = 0, shadowBump = 0;
        const impX = choreo.dirX * 0.85, impY = -choreo.dirY * 0.85, impZ = 0.55;
        const impLen = Math.hypot(impX, impY, impZ);
        const ux = impX / impLen, uy = impY / impLen, uz = impZ / impLen;

        if (choreo.actionKind === 'click' || choreo.actionKind === 'dblclick') {
          const isDouble = choreo.actionKind === 'dblclick';
          const tSnap1 = choreo.snaps[0] ?? (choreo.actionStartAt + 0.12);
          const tSnap2 = choreo.snaps[1] ?? (tSnap1 + 0.13);
          const ageAfterEnd = realT - (isDouble ? tSnap2 : tSnap1);
          if (ageAfterEnd < 0.65) {
            targetYaw = choreo.dirX * 15;
            targetPitch = choreo.dirY * 9;
            if (realT < tSnap1) {
              const dur = Math.max(0.04, tSnap1 - choreo.actionStartAt);
              octSep = easeOutCubic((realT - choreo.actionStartAt) / dur) * 0.088;
              coreActive = octSep > 0.02;
            } else if (!isDouble) {
              const dt1 = realT - tSnap1;
              octSep = 0.088 * Math.max(0, 1 - springSnap(dt1 / 0.11));
              const kick = dt1 < 0.45 ? Math.exp(-dt1 * 9) * Math.sin(dt1 * 26) : 0;
              lungeX = choreo.dirX * kick * 0.11;
              lungeY = -choreo.dirY * kick * 0.11;
              shadowBump = Math.max(0, kick * 0.9);
            } else if (realT < tSnap2) {
              const mid = (realT - tSnap1) / Math.max(0.05, tSnap2 - tSnap1);
              octSep = mid < 0.38 ? 0.088 * (1 - mid / 0.38) : 0.052 * easeOutCubic((mid - 0.38) / 0.62);
              coreActive = octSep > 0.02;
            } else {
              const dt2 = realT - tSnap2;
              octSep = 0.052 * Math.max(0, 1 - springSnap(dt2 / 0.10));
              const kick2 = dt2 < 0.45 ? Math.exp(-dt2 * 8.5) * Math.sin(dt2 * 28) : 0;
              lungeX = choreo.dirX * kick2 * 0.13;
              lungeY = -choreo.dirY * kick2 * 0.13;
              shadowBump = Math.max(0, kick2 * 1.1);
            }
          }
        }

        for (let s = 0; s < choreo.scrollTicks.length; s++) {
          const ds = realT - choreo.scrollTicks[s];
          if (ds >= 0 && ds < 0.34) {
            const nod = Math.exp(-ds * 10) * Math.sin(ds * 22) * 10;
            targetPitch += -choreo.scrollAxisY * nod;
            targetYaw += choreo.scrollAxisX * nod;
          }
        }

        const dKey = realT - choreo.keyThudAt;
        if (dKey >= 0 && dKey < 0.48) {
          const thud = Math.exp(-dKey * 8.5) * Math.sin(dKey * 24);
          lungeY -= Math.max(0, thud) * 0.14;
          shadowBump = Math.max(shadowBump, Math.max(0, thud * 1.2));
        }

        smoothPitch += (targetPitch - smoothPitch) * 0.22;
        smoothYaw += (targetYaw - smoothYaw) * 0.22;
        smoothLungeX += (lungeX - smoothLungeX) * 0.38;
        smoothLungeY += (lungeY - smoothLungeY) * 0.38;

        const fl = 0.5 - 0.5 * Math.cos((t * 2 * Math.PI) / 5.4);
        const floatY = (-2 + 7 * fl) / 82 + 2 / 82 + smoothLungeY;
        const [ix, iy] = idlePose(t);
        const rx = (22 + smoothPitch - ix) * DEG;
        const ry = (30 + smoothYaw + iy) * DEG;
        const cx = Math.cos(rx), sx = Math.sin(rx), cy = Math.cos(ry), sy = Math.sin(ry);

        // Precompute 3x3 rotation matrix rows for ultra-fast inner loop
        const m00 = cy, m01 = 0, m02 = sy;
        const m10 = sx * sy, m11 = cx, m12 = -sx * cy;
        const m20 = -cx * sy, m21 = sx, m22 = cx * cy;

        const activeFaces = [];
        for (let fi = 0; fi < 6; fi++) {
          const f = FACES[fi];
          if (m20 * f.nx + m21 * f.ny + m22 * f.nz > 0.02) activeFaces.push(f);
        }

        zBuf.fill(-1e9);
        lBuf.fill(-1);

        const drawBox = (bx, by, bz, hx, hy, hz, boost) => {
          const u0 = Math.max(0, Math.min(1, bx + 0.5));
          const u1 = Math.max(0, Math.min(1, by + 0.5));
          const u2 = Math.max(0, Math.min(1, bz + 0.5));
          for (let fi = 0; fi < activeFaces.length; fi++) {
            const f = activeFaces[fi];
            let base = 0.04;
            if (f.kind === 0) base = 0.29 + 0.20 * u2 + 0.12 * u0;
            else if (f.kind === 2) base = 0.14 + 0.16 * u1 + 0.07 * u0;
            else if (f.kind === 4) base = 0.18 + 0.15 * u1 + 0.06 * u2;
            else if (f.kind === 5) base = 0.04 + 0.07 * u1 + 0.04 * u2;
            if (dark) base = 0.12 + base * 0.88;
            const lum = Math.max(0, Math.min(0.95, base + boost));

            let minX = PX_SIZE, maxX = 0, minY = PX_SIZE, maxY = 0, zSum = 0;
            for (let c = 0; c < 4; c++) {
              const cc = f.c[c];
              const px3 = bx + cc[0] * hx;
              const py3 = by + cc[1] * hy;
              const pz3 = bz + cc[2] * hz;
              const vx = m00 * px3 + m01 * py3 + m02 * pz3 + smoothLungeX;
              const vy = m10 * px3 + m11 * py3 + m12 * pz3 + floatY;
              const vz = m20 * px3 + m21 * py3 + m22 * pz3;
              const inv = fScale / (CAM_Z - vz);
              const px2 = PX_SIZE * 0.5 + vx * inv;
              const py2 = PX_SIZE * 0.46 - vy * inv;
              sxArr[c] = px2;
              syArr[c] = py2;
              zSum += vz;
              if (px2 < minX) minX = px2;
              if (px2 > maxX) maxX = px2;
              if (py2 < minY) minY = py2;
              if (py2 > maxY) maxY = py2;
            }
            const x0 = Math.max(0, minX | 0);
            const x1 = Math.min(PX_SIZE - 1, (maxX + 0.999) | 0);
            const y0 = Math.max(0, minY | 0);
            const y1 = Math.min(PX_SIZE - 1, (maxY + 0.999) | 0);
            const zAvg = zSum * 0.25;
            for (let py = y0; py <= y1; py++) {
              const cyP = py + 0.5;
              const row = py * PX_SIZE;
              for (let px = x0; px <= x1; px++) {
                const idx = row + px;
                if (zAvg <= zBuf[idx]) continue;
                const cxP = px + 0.5;
                const c0 = (sxArr[1] - sxArr[0]) * (cyP - syArr[0]) - (syArr[1] - syArr[0]) * (cxP - sxArr[0]);
                const c1 = (sxArr[2] - sxArr[1]) * (cyP - syArr[1]) - (syArr[2] - syArr[1]) * (cxP - sxArr[1]);
                const c2 = (sxArr[3] - sxArr[2]) * (cyP - syArr[2]) - (syArr[3] - syArr[2]) * (cxP - sxArr[2]);
                const c3 = (sxArr[0] - sxArr[3]) * (cyP - syArr[3]) - (syArr[0] - syArr[3]) * (cxP - sxArr[3]);
                if ((c0 >= -0.01 && c1 >= -0.01 && c2 >= -0.01 && c3 >= -0.01) || (c0 <= 0.01 && c1 <= 0.01 && c2 <= 0.01 && c3 <= 0.01)) {
                  zBuf[idx] = zAvg;
                  lBuf[idx] = lum;
                }
              }
            }
          }
        };

        if (coreActive || octSep > 0.012) {
          const hCore = (0.34 + octSep * 1.8) * 0.5;
          drawBox(0, 0, 0, hCore, hCore, hCore, 0.76);
        } else {
          drawBox(0, 0, 0, 0.47, 0.47, 0.47, 0.0);
        }

        const obsAge = realT - choreo.observeAt;
        for (let n = 0; n < vox.length; n++) {
          const v = vox[n];
          let d = 0;
          let lum = dark ? 0.12 + v.baseL * 0.88 : v.baseL;
          let ox = 0, oy = 0, oz = 0;

          if (obsAge >= 0 && obsAge < 0.58) {
            const sweepPos = (obsAge / 0.52) * 1.9 - 0.95;
            const proj = -v.py * 1.35 + (v.px + v.pz) * 0.25;
            const dist = sweepPos - proj;
            if (dist > -0.08 && dist < 0.36) {
              const w = dist < 0 ? Math.exp(-(dist * dist) / 0.0025) : Math.exp(-dist * 7.5);
              d += w * 1.65;
              lum = Math.min(0.92, lum + w * 0.54);
            }
          }

          if (octSep > 0.001) {
            ox += v.octX * octSep;
            oy += v.octY * octSep;
            oz += v.octZ * octSep;
            if (v.onSeam) lum = Math.min(0.92, lum + octSep * 3.2);
          }

          if (choreo.snaps.length > 0) {
            const projImpact = -(v.px * ux + v.py * uy + v.pz * uz);
            for (let s = 0; s < choreo.snaps.length; s++) {
              const ds = realT - choreo.snaps[s];
              if (ds >= 0 && ds < 0.44) {
                const frontPos = -0.65 + (ds / 0.34) * 1.45;
                const diff = Math.abs(projImpact - frontPos);
                const ring = Math.exp(-(diff * diff) / 0.018) * (1 - ds / 0.44);
                d += ring * 1.55;
                lum = Math.min(0.94, lum + ring * 0.60);
              }
            }
          }

          if (choreo.scrollTicks.length > 0) {
            const projScroll = v.px * choreo.scrollAxisX + v.py * choreo.scrollAxisY;
            for (let s = 0; s < choreo.scrollTicks.length; s++) {
              const ds = realT - choreo.scrollTicks[s];
              if (ds >= 0 && ds < 0.42) {
                const front = -0.56 + (ds / 0.34) * 1.22;
                const diff = front - projScroll;
                if (diff > -0.10 && diff < 0.28) {
                  const w = diff < 0 ? Math.exp(-(diff * diff) / 0.002) : Math.exp(-diff * 9.0);
                  const fade = 1 - ds / 0.42;
                  d += w * fade * 1.65;
                  lum = Math.min(0.93, lum + w * fade * 0.55);
                }
              }
            }
          }

          for (let k = 0; k < choreo.typeTaps.length; k++) {
            const dk = realT - choreo.typeTaps[k];
            if (dk >= 0 && dk < 0.15 && (v.octIdx === (k * 3 + 1) % 8 || v.octIdx === (k * 5 + 2) % 8)) {
              const tap = Math.sin((dk / 0.15) * Math.PI);
              ox += v.octX * tap * 0.035;
              oy += v.octY * tap * 0.035;
              oz += v.octZ * tap * 0.035;
              lum = Math.min(0.9, lum + tap * 0.32);
            }
          }

          if (dKey >= 0 && dKey < 0.42) {
            const comp = Math.exp(-dKey * 8.5) * Math.sin(dKey * 22);
            const eqBulge = Math.exp(-(v.py * v.py) / 0.08);
            d += Math.max(0, comp) * eqBulge * 1.45;
            lum = Math.min(0.93, lum + Math.max(0, comp) * eqBulge * 0.50);
          }

          v.d += (d - v.d) * 0.32;
          v.glow += (lum - v.glow) * 0.38;

          const dPos = Math.max(0, v.d);
          const activity = Math.min(1, Math.abs(v.d) * 1.5);
          const fillRatio = 1.008 * (1 - activity) + 0.95 * activity;
          const tipFactor = 1 + (v.d * VOXEL_UNIT) / v.r0;
          const centerFactor = 1 + ((v.d - dPos * 0.38) * VOXEL_UNIT) / v.r0;
          const hTan = 0.5 * fillRatio * Math.max(0.86, tipFactor) * VOXEL_UNIT;
          const hCol = 0.5 * (fillRatio * Math.max(0.86, tipFactor) + dPos * 0.78) * VOXEL_UNIT;
          const baseRef = dark ? 0.12 + v.baseL * 0.88 : v.baseL;
          const boost = Math.min(0.92, Math.max(0, v.glow - baseRef));

          const bx = v.px * centerFactor + ox;
          const by = v.py * centerFactor + oy;
          const bz = v.pz * centerFactor + oz;
          if (v.top || v.bot) drawBox(bx, by, bz, hTan, hCol, hTan, boost);
          else if (v.right || v.left) drawBox(bx, by, bz, hCol, hTan, hTan, boost);
          else drawBox(bx, by, bz, hTan, hTan, hCol, boost);
        }

        const shScale = (1 - 0.18 * fl) * (1 + shadowBump * 0.28);
        const shAlpha = 0.22 + shadowBump * 0.20;
        const shadeVal = dark ? 242 : 0;
        for (let y = 0; y < PX_SIZE; y++) {
          const by = (7 - (y & 7)) * 8;
          const uvY = 1.0 - (y + 0.5) / PX_SIZE;
          const row = y * PX_SIZE;
          for (let x = 0; x < PX_SIZE; x++) {
            const idx = row + x;
            const th = BAYER8[by + (x & 7)];
            const l = lBuf[idx];
            if (l >= 0) {
              const g = l > 0.95 ? 255 : Math.round(Math.max(0, Math.min(1, Math.floor(l * 6.0 + th) / 6.0)) * 255);
              u32[idx] = (255 << 24) | (g << 16) | (g << 8) | g;
            } else {
              const dx = ((x + 0.5) / PX_SIZE - 0.5) / (0.22 * shScale);
              const dy = (uvY - 0.10) / 0.032;
              const r2 = dx * dx + dy * dy;
              if (r2 < 1.0) {
                const sh = Math.exp(-r2 * 2.2) * shAlpha;
                const qsh = Math.max(0, Math.min(1, Math.floor(sh * 1.2 * 6.0 + th) / 6.0)) * 0.85;
                if (qsh > 0.02) {
                  const a = Math.round(qsh * 255);
                  u32[idx] = (a << 24) | (shadeVal << 16) | (shadeVal << 8) | shadeVal;
                  continue;
                }
              }
              u32[idx] = 0;
            }
          }
        }
        ctx.putImageData(imgData, 0, 0);
        voxelRaf = requestAnimationFrame(drawVoxelFrame);
      };

      startVoxelLoop = () => {
        choreo.active = true;
        if (!voxelRaf) {
          drawVoxelFrame(performance.now());
        }
      };
      stopVoxelGl = () => {
        choreo.active = false;
        if (voxelRaf) { cancelAnimationFrame(voxelRaf); voxelRaf = 0; }
      };
    })();

    const timers = new Set();
    const later = (fn, ms) => {
      const id = setTimeout(() => {
        timers.delete(id);
        fn();
      }, ms);
      timers.add(id);
      return id;
    };
    const clearTimers = () => {
      for (const id of timers) clearTimeout(id);
      timers.clear();
    };

    const hideAll = () => {
      clearTimers();
      choreo.active = false;
      setStyles(frame, { 'opacity': '0' });
      setStyles(trailSvg, { 'opacity': '0' });
      setStyles(box, { 'opacity': '0' });
      setStyles(cursor, { 'opacity': '0' });
      setStyles(scrollPill, { 'opacity': '0' });
      setStyles(hud, { 'opacity': '0' });
    };

    const onUserEvent = (ev) => {
      if (!ev.isTrusted) return;
      if (Date.now() <= state.agentWindowUntil) return;
      hideAll();
    };
    window.addEventListener('pointerdown', onUserEvent, { capture: true, passive: true });
    window.addEventListener('keydown', onUserEvent, { capture: true, passive: true });
    window.addEventListener('wheel', onUserEvent, { capture: true, passive: true });

    state = {
      host,
      frame,
      trailSvg,
      trailOuter,
      trailInner,
      trailOrigin,
      box,
      boxBadge,
      boxBadgeIcon,
      boxBadgeText,
      rippleLayer,
      cursor,
      cursorInner,
      cursorSvg: svg,
      scrollPill,
      hud,
      hudCard,
      hudIcon,
      hudTag,
      hudStep,
      hudText,
      choreo,
      startVoxelLoop,
      lastX: Math.round((window.innerWidth || 1024) * 0.52),
      lastY: Math.round((window.innerHeight || 768) * 0.36),
      agentWindowUntil: 0,
      later,
      clearTimers,
      hideAll,
      buildActionIcon,
      buildDirIcon,
      buildLockIcon,
      destroy() {
        clearTimers();
        stopVoxelGl();
        window.removeEventListener('pointerdown', onUserEvent, { capture: true });
        window.removeEventListener('keydown', onUserEvent, { capture: true });
        window.removeEventListener('wheel', onUserEvent, { capture: true });
        host.remove();
        if (globalThis.__suzentOverlay === state) {
          globalThis.__suzentOverlay = undefined;
        }
      },
    };
    globalThis.__suzentOverlay = state;
  }

  const info = Object.assign({}, payload || {});
  const cmd = String(info.command || '');
  state.clearTimers();
  state.agentWindowUntil = Date.now() + 550;

  const isPrintableKey = (val) => {
    if (!val) return false;
    const k = String(val).trim();
    if (k.length === 1) return true;
    const low = k.toLowerCase();
    if (low === 'space') return true;
    const parts = low.split('+').map((s) => s.trim()).filter(Boolean);
    if (parts.slice(0, -1).some((m) => m === 'control' || m === 'ctrl' || m === 'alt' || m === 'meta' || m === 'command' || m === 'cmd')) {
      return false;
    }
    return parts.length > 1 && parts[parts.length - 1].length === 1;
  };

  if (
    (cmd === 'fill' || cmd === 'type' || (cmd === 'press' && isPrintableKey(info.value))) &&
    isDomSensitive(el) &&
    !info.sensitive
  ) {
    info.sensitive = true;
    info.value = '••••••';
    const parts = [info.tag || cmd.toUpperCase()];
    if (info.target) parts.push('"' + info.target + '"');
    parts.push('••••••');
    info.summary = parts.join(' · ');
  }

  const dark = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
  setStyles(state.hudCard, dark ? {
    'background': 'rgba(20, 20, 24, 0.84)',
    'border': '1px solid rgba(255, 255, 255, 0.12)',
    'color': '#F4F4F5',
  } : {
    'background': 'rgba(255, 255, 255, 0.88)',
    'border': '1px solid rgba(0, 0, 0, 0.10)',
    'color': '#18181B',
  });
  setStyles(state.hudText, dark ? {
    'border-top': '1px solid rgba(255, 255, 255, 0.10)',
    'background': 'rgba(255, 255, 255, 0.05)',
    'color': '#F4F4F5',
  } : {
    'border-top': '1px solid rgba(0, 0, 0, 0.08)',
    'background': 'rgba(0, 0, 0, 0.03)',
    'color': '#18181B',
  });

  // 1. Controlled viewport whisper edge: fades out after 2.2s idle.
  setStyles(state.frame, { 'transition': 'none', 'opacity': '1' });
  state.later(() => setStyles(state.frame, { 'transition': 'opacity 220ms ease', 'opacity': '0' }), 2200);

  // Resolve target geometry if an element or rect was supplied.
  let rect = info.rect || null;
  if (el && typeof el.getBoundingClientRect === 'function') {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) {
      rect = { x: r.left, y: r.top, width: r.width, height: r.height };
    }
  }

  let targetX = typeof info.x === 'number' ? info.x : (rect ? rect.x + rect.width / 2 : null);
  let targetY = typeof info.y === 'number' ? info.y : (rect ? rect.y + rect.height / 2 : null);

  const vw = window.innerWidth || 1024;
  const vh = window.innerHeight || 768;

  // 2. Whisper-quiet 1px frosted HUD card + 24^3 Bayer-8 3D Voxel Companion
  state.hudIcon.replaceChildren(state.buildActionIcon(cmd, 11));
  state.hudTag.textContent = String(info.tag || cmd.toUpperCase());
  if (info.step) {
    state.hudStep.textContent = String(info.step);
    setStyles(state.hudStep, { 'display': 'inline-block' });
  } else {
    setStyles(state.hudStep, { 'display': 'none' });
  }

  state.hudText.replaceChildren();
  if (info.sensitive) {
    if (info.target) {
      const tSpan = document.createElement('span');
      tSpan.textContent = '"' + String(info.target) + '"';
      state.hudText.appendChild(tSpan);
    }
    const chip = document.createElement('span');
    setStyles(chip, {
      'display': 'inline-flex',
      'align-items': 'center',
      'gap': '3px',
      'height': '15px',
      'padding': '0 4px',
      'border-radius': '2px',
      'border': dark ? '1px solid rgba(255, 255, 255, 0.16)' : '1px solid rgba(0, 0, 0, 0.12)',
      'color': dark ? '#A1A1AA' : '#71717A',
      'font-size': '9px',
      'font-weight': '600',
      'letter-spacing': '0.05em',
    });
    chip.appendChild(state.buildLockIcon());
    const lockTxt = document.createElement('span');
    lockTxt.textContent = 'REDACTED';
    chip.appendChild(lockTxt);
    state.hudText.appendChild(chip);
  } else {
    const detail = [];
    if (info.target) detail.push(info.ref ? info.ref + ' ' + info.target : String(info.target));
    else if (info.ref) detail.push(String(info.ref));
    if (info.value) detail.push(String(info.value));
    const line = detail.join(' · ') || String(info.summary || info.tag || cmd.toUpperCase());
    state.hudText.textContent = line;
  }

  // Measure real HUD bounds so auto-dodge only activates on genuine target intersection
  setStyles(state.hud, { 'transition': 'none', 'transform': 'translate3d(0, 0, 0)' });
  const hudRect = state.hud.getBoundingClientRect();
  const overlapsHud = Boolean(
    hudRect &&
      hudRect.width > 0 &&
      ((rect &&
        rect.x + rect.width > hudRect.left - 6 &&
        rect.x < hudRect.right + 6 &&
        rect.y + rect.height > hudRect.top - 6 &&
        rect.y < hudRect.bottom + 6) ||
        (targetX !== null &&
          targetY !== null &&
          targetX >= hudRect.left - 8 &&
          targetX <= hudRect.right + 8 &&
          targetY >= hudRect.top - 8 &&
          targetY <= hudRect.bottom + 8))
  );
  setStyles(state.hud, {
    'transition': 'none',
    'opacity': overlapsHud ? '0.22' : '1',
    'transform': overlapsHud ? 'translate3d(0, -8px, 0)' : 'translate3d(0, 0, 0)',
  });
  state.startVoxelLoop();
  state.later(() => {
    setStyles(state.hud, { 'transition': 'opacity 220ms ease', 'opacity': '0' });
    state.later(() => { state.choreo.active = false; }, 240);
  }, 2400);

  // 3. Calm 1.5px monochrome dual-keyline target highlight box + linear SVG badge
  const isInput = cmd === 'fill' || cmd === 'type' || cmd === 'press';
  if (rect && rect.width > 0 && rect.height > 0) {
    const pad = 2.5;
    const bx = Math.round(rect.x - pad);
    const by = Math.round(rect.y - pad);
    const bw = Math.max(8, Math.round(rect.width + pad * 2));
    const bh = Math.max(8, Math.round(rect.height + pad * 2));
    setStyles(state.box, {
      'transition': 'none',
      'left': bx + 'px',
      'top': by + 'px',
      'width': bw + 'px',
      'height': bh + 'px',
      'opacity': '1',
    });
    state.boxBadgeIcon.replaceChildren(state.buildActionIcon(cmd, 9));
    const badgeParts = [info.tag || cmd.toUpperCase()];
    if (info.ref) badgeParts.push(info.ref);
    state.boxBadgeText.textContent = badgeParts.join(' · ');
    const flipBelow = by < 22;
    const alignRight = bw >= 120;
    setStyles(state.boxBadge, {
      'top': flipBelow ? 'auto' : '-18px',
      'bottom': flipBelow ? '-18px' : 'auto',
      'right': alignRight ? '-1px' : 'auto',
      'left': alignRight ? 'auto' : '-1px',
    });
    state.later(
      () => setStyles(state.box, { 'transition': 'opacity 180ms ease', 'opacity': '0' }),
      isInput ? 1600 : 1450
    );
  } else {
    setStyles(state.box, { 'opacity': '0' });
  }

  // Thin monochrome concentric click ripples (exact match to .sz-ripple in desktopOverlayPage.ts)
  const spawnRipple = (rx, ry, delayMs = 0, maxScale = 2.4) => {
    const launch = () => {
      const ring = document.createElement('div');
      setStyles(ring, {
        'position': 'fixed',
        'left': Math.round(rx) + 'px',
        'top': Math.round(ry) + 'px',
        'width': '22px',
        'height': '22px',
        'margin-left': '-11px',
        'margin-top': '-11px',
        'border-radius': '50%',
        'border': '1.4px solid #141417',
        'box-shadow': '0 0 0 1.2px rgba(255, 255, 255, 0.94), inset 0 0 0 1px rgba(255, 255, 255, 0.86)',
        'background': 'transparent',
        'box-sizing': 'border-box',
        'pointer-events': 'none',
      });
      state.rippleLayer.appendChild(ring);
      if (typeof ring.animate === 'function') {
        try {
          const anim = ring.animate(
            [
              { transform: 'scale(0.36)', opacity: 0.86 },
              { transform: 'scale(' + maxScale + ')', opacity: 0 },
            ],
            { duration: 480, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'forwards' }
          );
          anim.onfinish = () => ring.remove();
          setTimeout(() => {
            if (anim.playState !== 'paused') ring.remove();
          }, 540);
          return;
        } catch {}
      }
      setTimeout(() => ring.remove(), 420);
    };
    if (delayMs > 0) setTimeout(launch, delayMs);
    else launch();
  };

  // Synchronize 3D Voxel M2/M3/M4 choreography with browser action
  const nowSec = performance.now() / 1000;
  if (targetX !== null && targetY !== null) {
    const hudCx = vw - 54;
    const hudCy = vh - 54;
    const dx = targetX - hudCx;
    const dy = targetY - hudCy;
    const len = Math.max(1, Math.hypot(dx, dy));
    state.choreo.dirX = dx / len;
    state.choreo.dirY = dy / len;
  }
  if (cmd === 'open' || cmd === 'reload' || cmd === 'refresh' || cmd === 'back' || cmd === 'forward') {
    state.choreo.observeAt = nowSec;
  } else if (cmd === 'press') {
    state.choreo.actionKind = 'key';
    state.choreo.keyThudAt = nowSec;
  }

  // 4. Simulated delta SVG pointer glide + press micro-animation + monochrome ripple
  const usesPointer =
    targetX !== null &&
    targetY !== null &&
    (cmd === 'click' ||
      cmd === 'dblclick' ||
      cmd === 'hover' ||
      cmd === 'click_coords' ||
      cmd === 'fill' ||
      cmd === 'type');

  if (usesPointer) {
    const fromX = state.lastX;
    const fromY = state.lastY;
    const toX = Math.round(targetX);
    const toY = Math.round(targetY);
    const dist = Math.hypot(toX - fromX, toY - fromY);
    const glideMs = dist < 6 ? 0 : 130;
    const midX = Math.round((fromX + toX) / 2 + (toY - fromY) * 0.08);
    const midY = Math.round((fromY + toY) / 2 - (toX - fromX) * 0.08);
    const arrivalSec = nowSec + glideMs / 1000;

    if (cmd === 'click' || cmd === 'dblclick' || cmd === 'click_coords') {
      state.choreo.actionKind = cmd === 'dblclick' ? 'dblclick' : 'click';
      state.choreo.actionStartAt = nowSec;
      state.choreo.snaps = cmd === 'dblclick' ? [arrivalSec, arrivalSec + 0.13] : [arrivalSec];
    } else if (cmd === 'fill' || cmd === 'type') {
      state.choreo.actionKind = 'click';
      state.choreo.actionStartAt = nowSec;
      state.choreo.snaps = [arrivalSec];
      state.choreo.typeTaps = [];
      for (let i = 0; i < 6; i++) state.choreo.typeTaps.push(arrivalSec + 0.08 + i * 0.075);
    }

    if (dist >= 20) {
      const d = 'M ' + fromX + ' ' + fromY + ' Q ' + midX + ' ' + midY + ' ' + toX + ' ' + toY;
      state.trailOuter.setAttribute('d', d);
      state.trailInner.setAttribute('d', d);
      state.trailOrigin.setAttribute('x', String(fromX - 2.5));
      state.trailOrigin.setAttribute('y', String(fromY - 2.5));
      setStyles(state.trailSvg, { 'transition': 'none', 'opacity': '1' });
      state.later(() => setStyles(state.trailSvg, { 'transition': 'opacity 200ms ease', 'opacity': '0' }), 850);
    } else {
      setStyles(state.trailSvg, { 'transition': 'none', 'opacity': '0' });
    }

    if (typeof state.cursor.getAnimations === 'function') {
      for (const anim of state.cursor.getAnimations()) {
        try { anim.cancel(); } catch {}
      }
    }

    setStyles(state.cursor, {
      'opacity': '1',
      'transform': 'translate3d(' + (toX - 1.5) + 'px, ' + (toY - 1.5) + 'px, 0)',
    });

    if (glideMs > 0 && typeof state.cursor.animate === 'function') {
      try {
        state.cursor.animate(
          [
            { transform: 'translate3d(' + (fromX - 1.5) + 'px, ' + (fromY - 1.5) + 'px, 0)' },
            { transform: 'translate3d(' + (midX - 1.5) + 'px, ' + (midY - 1.5) + 'px, 0)', offset: 0.55 },
            { transform: 'translate3d(' + (toX - 1.5) + 'px, ' + (toY - 1.5) + 'px, 0)' },
          ],
          { duration: glideMs, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
      } catch {}
    }

    state.lastX = toX;
    state.lastY = toY;

    if (cmd === 'click' || cmd === 'dblclick' || cmd === 'click_coords' || cmd === 'fill' || cmd === 'type') {
      const impact = () => {
        state.agentWindowUntil = Date.now() + 450;
        if (typeof state.cursorInner.animate === 'function') {
          try {
            state.cursorInner.animate(
              [
                { transform: 'scale(1)' },
                { transform: 'translate(1px, 1px) scale(0.87)' },
                { transform: 'scale(1)' },
              ],
              { duration: 130, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
            );
          } catch {}
        }
        spawnRipple(toX, toY, 0, 2.45);
        spawnRipple(toX, toY, 65, 1.65);
        if (cmd === 'dblclick') {
          spawnRipple(toX, toY, 140, 2.45);
        }
      };
      if (glideMs > 0) state.later(impact, glideMs);
      else impact();
    }

    state.later(() => setStyles(state.cursor, { 'opacity': '0' }), 2100);
  } else {
    setStyles(state.cursor, { 'opacity': '0' });
    setStyles(state.trailSvg, { 'opacity': '0' });
  }

  // 5. Scroll direction frosted capsule + M4 axis-aligned 3D voxel scroll waves
  if (cmd === 'scroll') {
    const dy = Number(info.dy || 0);
    const dx = Number(info.dx || 0);
    const dir = Math.abs(dy) >= Math.abs(dx) ? (dy >= 0 ? 'down' : 'up') : (dx >= 0 ? 'right' : 'left');
    state.choreo.actionKind = 'scroll';
    state.choreo.scrollAxisX = dir === 'right' ? 1 : dir === 'left' ? -1 : 0;
    state.choreo.scrollAxisY = dir === 'up' ? 1 : dir === 'down' ? -1 : 0;
    state.choreo.scrollTicks = [nowSec, nowSec + 0.16];

    state.scrollPill.replaceChildren(state.buildDirIcon(dir));
    const spTxt = document.createElement('span');
    spTxt.textContent = String(info.value || (Math.abs(dy || dx) + 'px'));
    state.scrollPill.appendChild(spTxt);

    if (typeof state.scrollPill.getAnimations === 'function') {
      for (const anim of state.scrollPill.getAnimations()) {
        try { anim.cancel(); } catch {}
      }
    }
    setStyles(state.scrollPill, { 'opacity': '1' });
    if (typeof state.scrollPill.animate === 'function') {
      const shiftY = dy === 0 ? 0 : (dy > 0 ? 10 : -10);
      const shiftX = dx === 0 ? 0 : (dx > 0 ? 8 : -8);
      try {
        state.scrollPill.animate(
          [
            { transform: 'translate(0px, -50%)', opacity: 1 },
            { transform: 'translate(' + shiftX + 'px, calc(-50% + ' + shiftY + 'px))', opacity: 1, offset: 0.72 },
            { transform: 'translate(' + shiftX + 'px, calc(-50% + ' + shiftY + 'px))', opacity: 0 },
          ],
          { duration: 560, easing: 'ease-out' }
        );
      } catch {}
    }
    state.later(() => setStyles(state.scrollPill, { 'opacity': '0' }), 560);
  } else {
    setStyles(state.scrollPill, { 'opacity': '0' });
  }

  return true;
}
"""

OVERLAY_DESTROY_SCRIPT = """
() => {
  if (globalThis.__suzentOverlay && typeof globalThis.__suzentOverlay.destroy === 'function') {
    globalThis.__suzentOverlay.destroy();
  }
  for (const node of document.querySelectorAll('[data-suzent-overlay]')) {
    node.remove();
  }
  return true;
}
"""
