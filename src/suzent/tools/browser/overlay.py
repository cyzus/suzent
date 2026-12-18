"""Shared browser visual feedback helpers and Closed Shadow DOM overlay script.

Aligned 1-to-1 with Suzent's calm monochrome Desktop CUA / Skydive overlay
(`apps/desktop/src/desktopOverlayPage.ts`), without the voice-only 3D voxel cube:
- Calm 1.5px monochrome dual-keyline target highlight + linear SVG action badge
- Symmetrical geometric delta SVG pointer + thin monochrome concentric ripples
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

    // Bottom-right HUD: Whisper-Quiet 1px Frosted Translucent Slate Card
    const hud = document.createElement('div');
    setStyles(hud, {
      'position': 'fixed',
      'right': '18px',
      'bottom': '18px',
      'display': 'flex',
      'align-items': 'center',
      'pointer-events': 'none',
      'opacity': '0',
      'transition': 'opacity 200ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1)',
    });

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
    hud.appendChild(hudCard);

    shadow.appendChild(frame);
    shadow.appendChild(trailSvg);
    shadow.appendChild(box);
    shadow.appendChild(rippleLayer);
    shadow.appendChild(scrollPill);
    shadow.appendChild(hud);
    shadow.appendChild(cursor);
    root.appendChild(host);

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

  // 2. Whisper-quiet 1px frosted HUD card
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
  state.later(() => {
    setStyles(state.hud, { 'transition': 'opacity 220ms ease', 'opacity': '0' });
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

  // 5. Scroll direction frosted capsule
  if (cmd === 'scroll') {
    const dy = Number(info.dy || 0);
    const dx = Number(info.dx || 0);
    const dir = Math.abs(dy) >= Math.abs(dx) ? (dy >= 0 ? 'down' : 'up') : (dx >= 0 ? 'right' : 'left');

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
