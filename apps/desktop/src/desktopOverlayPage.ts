/**
 * Self-contained HTML/CSS/SVG renderer for Suzent's click-through desktop CUA
 * overlay, served from `suzent://overlay/index.html`.
 *
 * Follows Suzent's restrained black-and-yellow NeoBrutalist visual language:
 *   - Geometric SVG pointer with smooth eased travel, press micro-scale,
 *     expanding geometric click ripple (double-pulse for double-click), and
 *     ~1.5s idle auto-fade
 *   - 3px out-expanded dual-color target highlight box + CLICK/TYPE/KEY badge
 *   - Compact single-line monospace bottom-right Action HUD
 */

export const OVERLAY_ORIGIN = 'suzent://overlay';

export const OVERLAY_CSP = [
  "default-src 'none'",
  "style-src 'unsafe-inline'",
  "script-src 'unsafe-inline'",
  'img-src data:',
  "connect-src 'none'",
].join('; ');

export function buildOverlayHtml(): string {
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Suzent Desktop Overlay</title>
<style>
  :root {
    --brutal-yellow: #FFE666;
    --brutal-black: #000000;
    --brutal-white: #FFFFFF;
    --brutal-ink: #111111;
    --font-mono: Consolas, "JetBrains Mono", "Fira Code", "SFMono-Regular", Menlo, Monaco, "Liberation Mono", monospace;
  }

  * {
    box-sizing: border-box;
    user-select: none;
    -webkit-user-select: none;
    pointer-events: none !important;
  }

  html, body {
    margin: 0;
    padding: 0;
    width: 100vw;
    height: 100vh;
    overflow: hidden;
    background: transparent !important;
    font-family: var(--font-mono);
    -webkit-font-smoothing: antialiased;
  }

  #stage {
    position: fixed;
    inset: 0;
    overflow: hidden;
  }

  /* Drag trajectory layer */
  #drag-svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    opacity: 0;
    transition: opacity 180ms linear;
  }
  #drag-svg.visible {
    opacity: 1;
  }

  /* 3px out-expanded dual-color target highlight box */
  #target-box {
    position: absolute;
    left: 0;
    top: 0;
    width: 0;
    height: 0;
    border: 2px solid var(--brutal-yellow);
    box-shadow:
      0 0 0 2px var(--brutal-black),
      inset 0 0 0 1.5px var(--brutal-black);
    background: rgba(255, 230, 102, 0.05);
    opacity: 0;
    transform: translate3d(0, 0, 0);
    transition: opacity 200ms linear;
    will-change: transform, width, height, opacity;
    z-index: 18;
  }
  #target-box.visible {
    opacity: 1;
  }

  #target-badge {
    position: absolute;
    top: -19px;
    left: -4px;
    display: inline-flex;
    align-items: center;
    height: 19px;
    padding: 0 6px;
    background: var(--brutal-yellow);
    color: var(--brutal-black);
    border: 2px solid var(--brutal-black);
    box-shadow: 2px 0 0 0 var(--brutal-black);
    font-family: var(--font-mono);
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.08em;
    line-height: 1;
    white-space: nowrap;
  }
  #target-box.flip-badge #target-badge {
    top: auto;
    bottom: -19px;
  }

  /* Geometric NeoBrutalist expanding click ripples */
  #ripple-layer {
    position: absolute;
    inset: 0;
    z-index: 16;
  }

  .brutal-ripple {
    position: absolute;
    width: 22px;
    height: 22px;
    margin-left: -11px;
    margin-top: -11px;
    border: 2px solid var(--brutal-yellow);
    box-shadow:
      0 0 0 1.5px var(--brutal-black),
      inset 0 0 0 1px var(--brutal-black);
    background: transparent;
    transform: scale(0.45);
    opacity: 1;
    animation: brutalRippleExpand 540ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
    will-change: transform, opacity;
  }

  @keyframes brutalRippleExpand {
    0% {
      transform: scale(0.45);
      opacity: 0.95;
    }
    45% {
      opacity: 0.88;
    }
    75% {
      opacity: 0.55;
    }
    100% {
      transform: scale(2.75);
      opacity: 0;
    }
  }

  /* Simulated NeoBrutalist SVG cursor (tip hotspot at 0,0) */
  #cursor {
    position: absolute;
    left: 0;
    top: 0;
    width: 32px;
    height: 32px;
    opacity: 0;
    transform: translate3d(-100px, -100px, 0);
    transition: opacity 220ms linear;
    will-change: transform, opacity;
    z-index: 20;
  }
  #cursor.visible {
    opacity: 1;
  }

  #cursor-inner {
    width: 32px;
    height: 32px;
    transform-origin: 2px 2px;
    transition: transform 95ms cubic-bezier(0.2, 0, 0, 1);
  }
  #cursor.pressed #cursor-inner {
    transform: translate(2px, 2px) scale(0.84);
  }

  #cursor-chip {
    position: absolute;
    left: 20px;
    top: 18px;
    display: none;
    align-items: center;
    height: 18px;
    padding: 0 5px;
    background: var(--brutal-black);
    color: var(--brutal-yellow);
    border: 1.5px solid var(--brutal-yellow);
    box-shadow: 2px 2px 0 0 var(--brutal-black);
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.05em;
    white-space: nowrap;
  }
  #cursor-chip.visible {
    display: inline-flex;
  }

  /* Bottom-right compact single-line NeoBrutalist Action HUD */
  #hud {
    position: fixed;
    right: 20px;
    bottom: 20px;
    display: inline-flex;
    align-items: stretch;
    height: 30px;
    max-width: 460px;
    border: 2px solid var(--brutal-black);
    box-shadow: 3px 3px 0 0 var(--brutal-black);
    background: var(--brutal-ink);
    opacity: 0;
    transform: translate3d(0, 6px, 0);
    transition: opacity 180ms linear, transform 180ms cubic-bezier(0.16, 1, 0.3, 1);
    z-index: 30;
  }
  #hud.visible {
    opacity: 1;
    transform: translate3d(0, 0, 0);
  }

  #hud-tag-wrap {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 0 9px;
    background: var(--brutal-yellow);
    color: var(--brutal-black);
    border-right: 2px solid var(--brutal-black);
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.08em;
    white-space: nowrap;
  }

  #hud-dot {
    width: 6px;
    height: 6px;
    background: var(--brutal-black);
    flex-shrink: 0;
  }

  #hud-summary {
    display: inline-flex;
    align-items: center;
    padding: 0 10px;
    color: var(--brutal-white);
    background: var(--brutal-ink);
    font-size: 11.5px;
    font-weight: 600;
    letter-spacing: 0.01em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 340px;
  }

  #hud-summary .redacted-pill {
    color: var(--brutal-yellow);
    font-weight: 800;
    letter-spacing: 0.04em;
  }
</style>
</head>
<body>
  <div id="stage">
    <svg id="drag-svg" xmlns="http://www.w3.org/2000/svg">
      <line id="drag-line-bg" x1="0" y1="0" x2="0" y2="0" stroke="#000000" stroke-width="5" stroke-dasharray="7 5" />
      <line id="drag-line-fg" x1="0" y1="0" x2="0" y2="0" stroke="#FFE666" stroke-width="2.5" stroke-dasharray="7 5" />
      <rect id="drag-origin" x="-5" y="-5" width="10" height="10" fill="#FFE666" stroke="#000000" stroke-width="2" />
    </svg>

    <div id="target-box">
      <div id="target-badge">CLICK</div>
    </div>

    <div id="ripple-layer"></div>

    <div id="cursor">
      <div id="cursor-inner">
        <svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
          <!-- Hard NeoBrutalist geometric offset shadow -->
          <path d="M4.5 4.5L13.5 27.5L17.3 19.3L26.5 16.2L4.5 4.5Z" fill="#000000" />
          <!-- Crisp white outer keyline for dark-surface contrast -->
          <path d="M1.5 1.5L10.5 24.5L14.3 16.3L23.5 13.2L1.5 1.5Z" stroke="#FFFFFF" stroke-width="3.2" stroke-linejoin="miter" />
          <!-- NeoBrutalist yellow body + bold black stroke -->
          <path d="M2 2L10.8 24.2L14.5 16.1L23.2 13.1L2 2Z" fill="#FFE666" stroke="#000000" stroke-width="2" stroke-linejoin="miter" />
          <!-- Hotspot precision tick -->
          <rect x="1" y="1" width="2.5" height="2.5" fill="#000000" />
        </svg>
      </div>
      <div id="cursor-chip"></div>
    </div>

    <div id="hud">
      <div id="hud-tag-wrap">
        <span id="hud-dot"></span>
        <span id="hud-tag">CLICK</span>
      </div>
      <div id="hud-summary"></div>
    </div>
  </div>

<script>
(() => {
  const IDLE_FADE_MS = 1500;
  const IDLE_NOTIFY_BUFFER_MS = 280;

  const targetBox = document.getElementById('target-box');
  const targetBadge = document.getElementById('target-badge');
  const rippleLayer = document.getElementById('ripple-layer');
  const cursorEl = document.getElementById('cursor');
  const cursorChip = document.getElementById('cursor-chip');
  const hudEl = document.getElementById('hud');
  const hudTag = document.getElementById('hud-tag');
  const hudSummary = document.getElementById('hud-summary');
  const dragSvg = document.getElementById('drag-svg');
  const dragLineBg = document.getElementById('drag-line-bg');
  const dragLineFg = document.getElementById('drag-line-fg');
  const dragOrigin = document.getElementById('drag-origin');

  let cursorX = null;
  let cursorY = null;
  let cursorVisible = false;
  let activeSeq = 0;
  let animRaf = 0;
  let idleTimer = 0;
  let notifyTimer = 0;
  let pressTimer = 0;
  let pulseTimer = 0;

  const DIRECTION_ARROW = {
    up: '▲ UP',
    down: '▼ DOWN',
    left: '◀ LEFT',
    right: '▶ RIGHT',
  };

  function clearTimers() {
    if (animRaf) cancelAnimationFrame(animRaf);
    animRaf = 0;
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = 0;
    if (notifyTimer) clearTimeout(notifyTimer);
    notifyTimer = 0;
    if (pressTimer) clearTimeout(pressTimer);
    pressTimer = 0;
    if (pulseTimer) clearTimeout(pulseTimer);
    pulseTimer = 0;
  }

  function setCursorPos(x, y) {
    cursorX = x;
    cursorY = y;
    cursorEl.style.transform = 'translate3d(' + x.toFixed(1) + 'px, ' + y.toFixed(1) + 'px, 0)';
  }

  function spawnRipple(x, y) {
    const el = document.createElement('div');
    el.className = 'brutal-ripple';
    el.style.left = x.toFixed(1) + 'px';
    el.style.top = y.toFixed(1) + 'px';
    rippleLayer.appendChild(el);
    setTimeout(() => {
      if (el.parentNode) el.parentNode.removeChild(el);
    }, 600);
  }

  function triggerPress(x, y, pulseCount) {
    cursorEl.classList.add('pressed');
    spawnRipple(x, y);
    if (pulseCount === 2) {
      pressTimer = setTimeout(() => {
        cursorEl.classList.remove('pressed');
      }, 90);
      pulseTimer = setTimeout(() => {
        cursorEl.classList.add('pressed');
        spawnRipple(x, y);
        pressTimer = setTimeout(() => {
          cursorEl.classList.remove('pressed');
        }, 105);
      }, 135);
    } else {
      pressTimer = setTimeout(() => {
        cursorEl.classList.remove('pressed');
      }, 115);
    }
  }

  function renderHudSummary(text) {
    hudSummary.textContent = '';
    const marker = '[REDACTED]';
    const idx = typeof text === 'string' ? text.indexOf(marker) : -1;
    if (idx === -1) {
      hudSummary.textContent = text || '';
      return;
    }
    if (idx > 0) {
      hudSummary.appendChild(document.createTextNode(text.slice(0, idx)));
    }
    const span = document.createElement('span');
    span.className = 'redacted-pill';
    span.textContent = '•••••• ' + marker;
    hudSummary.appendChild(span);
    const rest = text.slice(idx + marker.length);
    if (rest) {
      hudSummary.appendChild(document.createTextNode(rest));
    }
  }

  function updateDragLine(fromX, fromY, toX, toY) {
    dragLineBg.setAttribute('x1', String(fromX));
    dragLineBg.setAttribute('y1', String(fromY));
    dragLineBg.setAttribute('x2', String(toX));
    dragLineBg.setAttribute('y2', String(toY));
    dragLineFg.setAttribute('x1', String(fromX));
    dragLineFg.setAttribute('y1', String(fromY));
    dragLineFg.setAttribute('x2', String(toX));
    dragLineFg.setAttribute('y2', String(toY));
    dragOrigin.setAttribute('x', String(fromX - 5));
    dragOrigin.setAttribute('y', String(fromY - 5));
  }

  function scheduleIdleFade(forSeq) {
    if (idleTimer) clearTimeout(idleTimer);
    if (notifyTimer) clearTimeout(notifyTimer);
    idleTimer = setTimeout(() => {
      if (forSeq !== activeSeq) return;
      cursorEl.classList.remove('visible', 'pressed');
      cursorChip.classList.remove('visible');
      targetBox.classList.remove('visible');
      dragSvg.classList.remove('visible');
      hudEl.classList.remove('visible');
      cursorVisible = false;
      notifyTimer = setTimeout(() => {
        if (
          forSeq === activeSeq &&
          window.suzentOverlay &&
          typeof window.suzentOverlay.notifyIdle === 'function'
        ) {
          window.suzentOverlay.notifyIdle(forSeq);
        }
      }, IDLE_NOTIFY_BUFFER_MS);
    }, IDLE_FADE_MS);
  }

  function hideAllImmediate() {
    clearTimers();
    cursorEl.classList.remove('visible', 'pressed');
    cursorChip.classList.remove('visible');
    targetBox.classList.remove('visible');
    dragSvg.classList.remove('visible');
    hudEl.classList.remove('visible');
    cursorVisible = false;
  }

  function applyTargetBounds(bounds, badge) {
    if (!bounds) {
      targetBox.classList.remove('visible');
      return;
    }
    const pad = 3;
    const bx = bounds.x - pad;
    const by = bounds.y - pad;
    const bw = Math.max(8, bounds.width + pad * 2);
    const bh = Math.max(8, bounds.height + pad * 2);
    targetBox.style.transform = 'translate3d(' + bx.toFixed(1) + 'px, ' + by.toFixed(1) + 'px, 0)';
    targetBox.style.width = bw.toFixed(1) + 'px';
    targetBox.style.height = bh.toFixed(1) + 'px';
    targetBadge.textContent = badge || 'CLICK';
    if (by < 26) targetBox.classList.add('flip-badge');
    else targetBox.classList.remove('flip-badge');
    targetBox.classList.add('visible');
  }

  function dispatchCommand(cmd) {
    if (!cmd || typeof cmd !== 'object') return;
    if (typeof cmd.seq === 'number') {
      activeSeq = cmd.seq;
    } else {
      activeSeq += 1;
    }
    const currentSeq = activeSeq;
    if (cmd.type === 'clear') {
      hideAllImmediate();
      return;
    }
    clearTimers();

    if (cmd.hudInset) {
      hudEl.style.right = Math.max(12, Number(cmd.hudInset.right) || 20) + 'px';
      hudEl.style.bottom = Math.max(12, Number(cmd.hudInset.bottom) || 20) + 'px';
    }
    hudTag.textContent = cmd.hudTag || cmd.badge || 'ACTION';
    renderHudSummary(cmd.hudSummary || '');
    hudEl.classList.add('visible');

    applyTargetBounds(cmd.bounds, cmd.badge);

    if (cmd.kind === 'scroll' && cmd.direction) {
      cursorChip.textContent = DIRECTION_ARROW[cmd.direction] || String(cmd.direction).toUpperCase();
      cursorChip.classList.add('visible');
    } else if (cmd.kind === 'right_click') {
      cursorChip.textContent = 'RIGHT';
      cursorChip.classList.add('visible');
    } else {
      cursorChip.classList.remove('visible');
    }

    if (!cmd.point) {
      dragSvg.classList.remove('visible');
      scheduleIdleFade(currentSeq);
      return;
    }

    const destX = Number(cmd.point.x);
    const destY = Number(cmd.point.y);
    let startX;
    let startY;

    if (cmd.fromPoint) {
      startX = Number(cmd.fromPoint.x);
      startY = Number(cmd.fromPoint.y);
    } else if (cursorVisible && cursorX !== null && cursorY !== null) {
      startX = cursorX;
      startY = cursorY;
    } else {
      startX = Math.max(12, destX - 84);
      startY = Math.max(12, destY - 56);
    }

    const dist = Math.hypot(destX - startX, destY - startY);
    const travelMs =
      typeof cmd.durationMs === 'number'
        ? cmd.durationMs
        : dist < 4
          ? 0
          : Math.min(360, Math.max(150, Math.round(130 + dist * 0.34)));

    cursorEl.classList.remove('pressed');
    cursorEl.classList.add('visible');
    cursorVisible = true;
    setCursorPos(startX, startY);

    const isDrag = cmd.kind === 'drag' && cmd.fromPoint;
    if (isDrag) {
      cursorEl.classList.add('pressed');
      updateDragLine(startX, startY, startX, startY);
      dragSvg.classList.add('visible');
    } else {
      dragSvg.classList.remove('visible');
    }

    const finishArrival = () => {
      setCursorPos(destX, destY);
      if (isDrag) {
        updateDragLine(startX, startY, destX, destY);
        cursorEl.classList.remove('pressed');
        spawnRipple(destX, destY);
      } else if (
        cmd.kind === 'click' ||
        cmd.kind === 'double_click' ||
        cmd.kind === 'right_click' ||
        cmd.kind === 'type'
      ) {
        triggerPress(destX, destY, cmd.pulseCount === 2 ? 2 : 1);
      }
      scheduleIdleFade(currentSeq);
    };

    if (travelMs <= 0) {
      finishArrival();
      return;
    }

    const t0 = performance.now();
    const step = (now) => {
      const elapsed = now - t0;
      const progress = Math.min(1, elapsed / travelMs);
      // Quintic ease-out for crisp mechanical deceleration
      const eased = 1 - Math.pow(1 - progress, 3.5);
      const curX = startX + (destX - startX) * eased;
      const curY = startY + (destY - startY) * eased;
      setCursorPos(curX, curY);
      if (isDrag) {
        updateDragLine(startX, startY, curX, curY);
      }
      if (progress < 1) {
        animRaf = requestAnimationFrame(step);
      } else {
        animRaf = 0;
        finishArrival();
      }
    };
    animRaf = requestAnimationFrame(step);
  }

  window.__suzentOverlayDispatch = dispatchCommand;
  if (window.suzentOverlay && typeof window.suzentOverlay.onCommand === 'function') {
    window.suzentOverlay.onCommand(dispatchCommand);
  }
})();
</script>
</body>
</html>`;
}
