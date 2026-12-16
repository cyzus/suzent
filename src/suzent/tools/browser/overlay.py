"""In-page visual feedback overlay and action telemetry for browser sessions.

The injected overlay mounts on ``document.documentElement`` (outside
``document.body``) inside a closed Shadow Root with ``pointer-events: none`` and
``aria-hidden="true"``. It uses pure DOM creation + CSSOM + Web Animations API
(zero ``innerHTML``, no required ``<style>`` elements) so it works under strict
Content-Security-Policy and Trusted Types without polluting ``SNAPSHOT_SCRIPT``,
the accessibility tree, or ``document.elementFromPoint`` hit-testing.
"""

from __future__ import annotations

import time
from typing import Any

CURSOR_GLIDE_DELAY = 0.12
BATCH_STEP_DELAY = 0.12

ACTION_TAGS: dict[str, str] = {
    "open": "OPEN",
    "snapshot": "OBSERVE",
    "click": "CLICK",
    "dblclick": "DBLCLICK",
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
    "select_tab": "TAB",
    "new_tab": "NEW TAB",
    "close_tab": "CLOSE TAB",
    "run_js": "SCRIPT",
}

SENSITIVE_TOKENS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "api-key",
    "otp",
    "totp",
    "2fa",
    "mfa",
    "passcode",
    "pin",
    "cvv",
    "cvc",
    "csc",
    "cc-",
    "cardnumber",
    "card-number",
    "card_number",
    "creditcard",
    "credit-card",
    "one-time-code",
    "verification code",
    "security code",
    "密码",
    "口令",
    "验证码",
    "校验码",
    "安全码",
    "卡号",
)


def _compact(text: str, limit: int = 44) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1] + "…"


def is_sensitive_field(item: dict[str, Any] | None) -> bool:
    """Return whether *item* looks like a password, payment, or OTP field."""
    if not item:
        return False
    field_type = str(item.get("type") or "").strip().lower()
    dom_type = str(item.get("dom_type") or "").strip().lower()
    if field_type == "password" or dom_type == "password":
        return True
    haystack = " ".join(
        str(item.get(key) or "")
        for key in (
            "type",
            "dom_type",
            "name",
            "label",
            "autocomplete",
            "id",
            "placeholder",
        )
    ).lower()
    return any(token in haystack for token in SENSITIVE_TOKENS)


def format_target_label(
    command: str,
    *,
    ref: str | None = None,
    item: dict[str, Any] | None = None,
    url: str | None = None,
    x: float | None = None,
    y: float | None = None,
) -> str:
    if item:
        raw_label = str(item.get("label") or item.get("name") or "").strip()
        if raw_label:
            return _compact(raw_label, 38)
        tag = str(item.get("tag") or "").strip()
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
    sensitive = command in {"fill", "type"} and is_sensitive_field(item)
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
        shown_value = _compact(value, 24)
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
        parts.append(f'"{target}"' if item and item.get("label") else target)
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

  const SENSITIVE_RE = /password|passwd|pwd|secret|token|otp|totp|2fa|mfa|passcode|cvv|cvc|csc|cc-|card.?number|one-time-code|verification.?code|security.?code|密码|口令|验证码|安全码|卡号/i;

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

  // Inside the closed Shadow Root, external page CSS cannot reach elements, and
  // avoiding !important lets Web Animations API smoothly animate transform/opacity.
  const setStyles = (node, styles) => {
    for (const [k, v] of Object.entries(styles)) {
      node.style.setProperty(k, v);
    }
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
    const FONT = 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace';
    const svgNS = 'http://www.w3.org/2000/svg';

    const frame = document.createElement('div');
    setStyles(frame, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '100vw',
      'height': '100vh',
      'border': '3px solid #111111',
      'box-shadow': 'inset 0 0 0 2px #FFE666',
      'pointer-events': 'none',
      'box-sizing': 'border-box',
      'opacity': '0',
      'transition': 'opacity 180ms ease-out',
    });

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
      'transition': 'opacity 220ms ease-out',
    });
    const trailOuter = document.createElementNS(svgNS, 'path');
    trailOuter.setAttribute('fill', 'none');
    trailOuter.setAttribute('stroke', '#111111');
    trailOuter.setAttribute('stroke-width', '3.5');
    trailOuter.setAttribute('stroke-dasharray', '6 5');
    trailOuter.setAttribute('stroke-linecap', 'square');
    const trailInner = document.createElementNS(svgNS, 'path');
    trailInner.setAttribute('fill', 'none');
    trailInner.setAttribute('stroke', '#FFE666');
    trailInner.setAttribute('stroke-width', '1.8');
    trailInner.setAttribute('stroke-dasharray', '6 5');
    trailInner.setAttribute('stroke-linecap', 'square');
    const trailOrigin = document.createElementNS(svgNS, 'rect');
    trailOrigin.setAttribute('width', '6');
    trailOrigin.setAttribute('height', '6');
    trailOrigin.setAttribute('fill', '#FFE666');
    trailOrigin.setAttribute('stroke', '#111111');
    trailOrigin.setAttribute('stroke-width', '1.5');
    trailSvg.appendChild(trailOuter);
    trailSvg.appendChild(trailInner);
    trailSvg.appendChild(trailOrigin);

    const box = document.createElement('div');
    setStyles(box, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '0px',
      'height': '0px',
      'border': '2px solid #111111',
      'box-shadow': '0 0 0 2px #FFE666, 3px 3px 0 rgba(17, 17, 17, 0.42)',
      'background': 'rgba(255, 230, 102, 0.10)',
      'pointer-events': 'none',
      'box-sizing': 'border-box',
      'opacity': '0',
      'transition': 'opacity 150ms ease-out',
    });

    const boxBadge = document.createElement('div');
    setStyles(boxBadge, {
      'position': 'absolute',
      'right': '-2px',
      'top': '-22px',
      'background': '#111111',
      'color': '#FFE666',
      'border': '1.5px solid #FFE666',
      'outline': '1px solid #111111',
      'padding': '1px 5px',
      'font-family': FONT,
      'font-size': '10px',
      'font-weight': '800',
      'line-height': '14px',
      'letter-spacing': '0.04em',
      'white-space': 'nowrap',
      'pointer-events': 'none',
      'box-shadow': '2px 2px 0 rgba(17, 17, 17, 0.55)',
    });
    box.appendChild(boxBadge);

    const rippleLayer = document.createElement('div');
    setStyles(rippleLayer, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '0px',
      'height': '0px',
      'overflow': 'visible',
      'pointer-events': 'none',
    });

    const cursor = document.createElement('div');
    setStyles(cursor, {
      'position': 'fixed',
      'top': '0px',
      'left': '0px',
      'width': '24px',
      'height': '24px',
      'pointer-events': 'none',
      'opacity': '0',
      'will-change': 'transform, opacity',
      'transform-origin': '2px 2px',
    });

    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '24');
    svg.setAttribute('height', '24');
    setStyles(svg, {
      'display': 'block',
      'overflow': 'visible',
      'filter': 'drop-shadow(2px 2px 0 rgba(17, 17, 17, 0.55))',
    });
    const path = document.createElementNS(svgNS, 'path');
    path.setAttribute('d', 'M2 2 L2 19 L6.8 14.6 L10.2 21.5 L13.4 20 L10 13.2 L16.8 13.2 Z');
    path.setAttribute('fill', '#111111');
    path.setAttribute('stroke', '#FFE666');
    path.setAttribute('stroke-width', '1.8');
    path.setAttribute('stroke-linejoin', 'miter');
    svg.appendChild(path);
    cursor.appendChild(svg);

    const cursorTag = document.createElement('div');
    cursorTag.textContent = 'SUZENT';
    setStyles(cursorTag, {
      'position': 'absolute',
      'left': '14px',
      'top': '14px',
      'background': '#FFE666',
      'color': '#111111',
      'border': '1.5px solid #111111',
      'box-shadow': '2px 2px 0 #111111',
      'padding': '0px 4px',
      'font-family': FONT,
      'font-size': '9px',
      'font-weight': '900',
      'line-height': '13px',
      'letter-spacing': '0.06em',
      'white-space': 'nowrap',
      'pointer-events': 'none',
    });
    cursor.appendChild(cursorTag);

    const scrollPill = document.createElement('div');
    setStyles(scrollPill, {
      'position': 'fixed',
      'right': '18px',
      'top': '50%',
      'transform': 'translateY(-50%)',
      'background': '#111111',
      'color': '#FFE666',
      'border': '2px solid #FFE666',
      'outline': '2px solid #111111',
      'box-shadow': '3px 3px 0 #111111',
      'padding': '4px 9px',
      'font-family': FONT,
      'font-size': '11px',
      'font-weight': '800',
      'letter-spacing': '0.05em',
      'white-space': 'nowrap',
      'pointer-events': 'none',
      'opacity': '0',
    });

    const hud = document.createElement('div');
    setStyles(hud, {
      'position': 'fixed',
      'right': '16px',
      'bottom': '16px',
      'display': 'flex',
      'align-items': 'center',
      'gap': '7px',
      'max-width': 'min(440px, calc(100vw - 32px))',
      'background': '#111111',
      'color': '#FFFFFF',
      'border': '2px solid #FFE666',
      'outline': '2px solid #111111',
      'box-shadow': '3px 3px 0 #111111',
      'padding': '5px 10px',
      'font-family': FONT,
      'font-size': '11px',
      'font-weight': '700',
      'line-height': '15px',
      'pointer-events': 'none',
      'opacity': '0',
      'transition': 'opacity 150ms ease-out',
    });

    const hudBrand = document.createElement('span');
    hudBrand.textContent = 'SUZENT';
    setStyles(hudBrand, {
      'background': '#FFE666',
      'color': '#111111',
      'padding': '1px 5px',
      'font-size': '9px',
      'font-weight': '900',
      'letter-spacing': '0.08em',
      'flex-shrink': '0',
    });

    const hudStep = document.createElement('span');
    setStyles(hudStep, {
      'border': '1px solid #FFE666',
      'color': '#FFE666',
      'padding': '0px 4px',
      'font-size': '9px',
      'font-weight': '800',
      'display': 'none',
      'flex-shrink': '0',
    });

    const hudText = document.createElement('span');
    setStyles(hudText, {
      'overflow': 'hidden',
      'text-overflow': 'ellipsis',
      'white-space': 'nowrap',
      'color': '#FFFFFF',
    });

    hud.appendChild(hudBrand);
    hud.appendChild(hudStep);
    hud.appendChild(hudText);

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
      rippleLayer,
      cursor,
      cursorSvg: svg,
      scrollPill,
      hud,
      hudStep,
      hudText,
      lastX: Math.round((window.innerWidth || 1024) * 0.52),
      lastY: Math.round((window.innerHeight || 768) * 0.36),
      agentWindowUntil: 0,
      later,
      clearTimers,
      hideAll,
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

  if ((cmd === 'fill' || cmd === 'type') && isDomSensitive(el) && !info.sensitive) {
    info.sensitive = true;
    info.value = '••••••';
    const parts = [info.tag || cmd.toUpperCase()];
    if (info.target) parts.push('"' + info.target + '"');
    parts.push('••••••');
    info.summary = parts.join(' · ');
  }

  // 1. Controlled viewport frame: active immediately during action, fades out after 1.5s idle.
  setStyles(state.frame, { 'transition': 'none', 'opacity': '1' });
  state.later(() => setStyles(state.frame, { 'transition': 'opacity 220ms ease-out', 'opacity': '0' }), 1500);

  // 2. Action HUD pill in bottom-right.
  if (info.step) {
    state.hudStep.textContent = String(info.step);
    setStyles(state.hudStep, { 'display': 'inline-block' });
  } else {
    setStyles(state.hudStep, { 'display': 'none' });
  }
  state.hudText.textContent = String(info.summary || info.tag || cmd.toUpperCase());
  setStyles(state.hud, { 'transition': 'none', 'opacity': '1' });
  state.later(() => setStyles(state.hud, { 'transition': 'opacity 200ms ease-out', 'opacity': '0' }), 1650);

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

  // 3. Target highlight box + corner tag (unified NeoBrutalist black + yellow high contrast).
  const isInput = cmd === 'fill' || cmd === 'type' || cmd === 'press';
  const accent = '#FFE666';
  const tint = 'rgba(255, 230, 102, 0.12)';

  if (rect && rect.width > 0 && rect.height > 0) {
    const pad = 3;
    const bx = Math.round(rect.x - pad);
    const by = Math.round(rect.y - pad);
    const bw = Math.round(rect.width + pad * 2);
    const bh = Math.round(rect.height + pad * 2);
    setStyles(state.box, {
      'transition': 'none',
      'left': bx + 'px',
      'top': by + 'px',
      'width': bw + 'px',
      'height': bh + 'px',
      'box-shadow': '0 0 0 2px ' + accent + ', 3px 3px 0 rgba(17, 17, 17, 0.45)',
      'background': tint,
      'opacity': '1',
    });
    const badgeParts = [info.tag || cmd.toUpperCase()];
    if (info.ref) badgeParts.push(info.ref);
    state.boxBadge.textContent = badgeParts.join(' · ');
    const flipBelow = by < 26;
    const alignRight = bw >= 160;
    setStyles(state.boxBadge, {
      'color': accent,
      'border': '1.5px solid ' + accent,
      'top': flipBelow ? (bh + 2) + 'px' : '-22px',
      'right': alignRight ? '-2px' : 'auto',
      'left': alignRight ? 'auto' : '-2px',
    });
    if (isInput && typeof state.box.animate === 'function') {
      try {
        state.box.animate(
          [{ transform: 'scale(1.02)' }, { transform: 'scale(1)' }],
          { duration: 220, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
      } catch {}
    }
    state.later(
      () => setStyles(state.box, { 'transition': 'opacity 200ms ease-out', 'opacity': '0' }),
      isInput ? 1100 : 950
    );
  } else {
    setStyles(state.box, { 'opacity': '0' });
  }

  // Helper to spawn a high-contrast dual-stroke geometric ripple ring (transparent center keeps text sharp).
  const spawnRipple = (rx, ry, delayMs = 0) => {
    const launch = () => {
      const ring = document.createElement('div');
      setStyles(ring, {
        'position': 'fixed',
        'left': Math.round(rx) + 'px',
        'top': Math.round(ry) + 'px',
        'width': '16px',
        'height': '16px',
        'margin-left': '-8px',
        'margin-top': '-8px',
        'border': '2.5px solid #FFE666',
        'outline': '2px solid #111111',
        'box-shadow': 'inset 0 0 0 1.5px #111111',
        'border-radius': '9999px',
        'background': 'transparent',
        'box-sizing': 'border-box',
        'pointer-events': 'none',
      });
      state.rippleLayer.appendChild(ring);
      if (typeof ring.animate === 'function') {
        try {
          const anim = ring.animate(
            [
              { transform: 'scale(0.55)', opacity: 1 },
              { transform: 'scale(2.8)', opacity: 0 },
            ],
            { duration: 460, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'forwards' }
          );
          anim.onfinish = () => ring.remove();
          setTimeout(() => ring.remove(), 520);
          return;
        } catch {}
      }
      setTimeout(() => ring.remove(), 400);
    };
    if (delayMs > 0) setTimeout(launch, delayMs);
    else launch();
  };

  // 4. Simulated mouse cursor trajectory + visible motion trail + press micro-animation + ripple.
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
    const glideMs = dist < 6 ? 0 : 115;
    const midX = Math.round((fromX + toX) / 2 + (toY - fromY) * 0.12);
    const midY = Math.round((fromY + toY) / 2 - (toX - fromX) * 0.12);

    if (dist >= 16) {
      const d = 'M ' + fromX + ' ' + fromY + ' Q ' + midX + ' ' + midY + ' ' + toX + ' ' + toY;
      state.trailOuter.setAttribute('d', d);
      state.trailInner.setAttribute('d', d);
      state.trailOrigin.setAttribute('x', String(fromX - 3));
      state.trailOrigin.setAttribute('y', String(fromY - 3));
      setStyles(state.trailSvg, { 'opacity': '0.92' });
      state.later(() => setStyles(state.trailSvg, { 'opacity': '0' }), 700);
    } else {
      setStyles(state.trailSvg, { 'opacity': '0' });
    }

    if (typeof state.cursor.getAnimations === 'function') {
      for (const anim of state.cursor.getAnimations()) {
        try { anim.cancel(); } catch {}
      }
    }

    setStyles(state.cursor, {
      'opacity': '1',
      'transform': 'translate3d(' + toX + 'px, ' + toY + 'px, 0)',
    });

    if (glideMs > 0 && typeof state.cursor.animate === 'function') {
      try {
        state.cursor.animate(
          [
            { transform: 'translate3d(' + fromX + 'px, ' + fromY + 'px, 0) scale(1)' },
            { transform: 'translate3d(' + midX + 'px, ' + midY + 'px, 0) scale(1)', offset: 0.55 },
            { transform: 'translate3d(' + toX + 'px, ' + toY + 'px, 0) scale(1)' },
          ],
          { duration: glideMs, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
      } catch {}
    }

    state.lastX = toX;
    state.lastY = toY;

    if (cmd === 'click' || cmd === 'dblclick' || cmd === 'click_coords') {
      const impact = () => {
        state.agentWindowUntil = Date.now() + 450;
        if (typeof state.cursorSvg.animate === 'function') {
          try {
            state.cursorSvg.animate(
              [
                { transform: 'scale(1)' },
                { transform: 'scale(0.80)' },
                { transform: 'scale(1)' },
              ],
              { duration: 140, easing: 'ease-out' }
            );
          } catch {}
        }
        spawnRipple(toX, toY, 0);
        if (cmd === 'dblclick') {
          spawnRipple(toX, toY, 120);
        }
      };
      if (glideMs > 0) state.later(impact, glideMs);
      else impact();
    }

    state.later(() => setStyles(state.cursor, { 'opacity': '0' }), 1550);
  } else {
    setStyles(state.cursor, { 'opacity': '0' });
    setStyles(state.trailSvg, { 'opacity': '0' });
  }

  // 5. Scroll direction capsule.
  if (cmd === 'scroll') {
    const dy = Number(info.dy || 0);
    const dx = Number(info.dx || 0);
    const label = info.value || (dy >= 0 ? '↓ ' + Math.abs(dy) + 'px' : '↑ ' + Math.abs(dy) + 'px');
    state.scrollPill.textContent = 'SCROLL ' + label;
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
            { transform: 'translate(' + shiftX + 'px, calc(-50% + ' + shiftY + 'px))', opacity: 1, offset: 0.7 },
            { transform: 'translate(' + shiftX + 'px, calc(-50% + ' + shiftY + 'px))', opacity: 0 },
          ],
          { duration: 520, easing: 'ease-out' }
        );
      } catch {}
    }
    state.later(() => setStyles(state.scrollPill, { 'opacity': '0' }), 520);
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
