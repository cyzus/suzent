/**
 * Self-contained HTML/CSS/SVG renderer for Suzent's click-through desktop CUA
 * overlay, served from `suzent://overlay/index.html`.
 *
 * Strictly follows Suzent's calm-pass neutral Black & White presentation
 * hierarchy (`packages/presentation/tokens.json` & `README.md`):
 *   - Neutral B&W palette (`#FFFFFF`, `#F5F5F5`, `#1A1A1A`, `#111111`, `#000000`)
 *     with crisp dual-keyline contrast (`1.5px` black + `1px` white counter-line)
 *     so elements stay calm and legible over both light and dark desktop windows
 *   - No bright yellow borders/fills, no gradients, no heavy offset shadows
 *   - 100% monochrome linear SVG icons (`stroke-width: 1.6`), zero emoji
 *   - Smooth eased SVG pointer glide, thin concentric click ripple (double-pulse
 *     for double-click), 3px out-expanded target frame + L0 corner tag, and
 *     compact bottom-right L1 (`2px` shadowOffset) Action HUD with `1px` rule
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
    --sz-black: #000000;
    --sz-ink: #111111;
    --sz-text: #1A1A1A;
    --sz-muted: #52525B;
    --sz-rule: #D4D4D8;
    --sz-code-bg: #F5F5F5;
    --sz-white: #FFFFFF;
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

  /* Monochrome drag trajectory layer */
  #drag-svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    opacity: 0;
    transition: opacity 180ms linear;
    z-index: 12;
  }
  #drag-svg.visible {
    opacity: 1;
  }

  /* L0 out-expanded neutral monochrome target highlight frame (high-contrast dual ring) */
  #target-box {
    position: absolute;
    left: 0;
    top: 0;
    width: 0;
    height: 0;
    border: 2.5px solid var(--sz-black);
    box-shadow:
      0 0 0 2px rgba(255, 255, 255, 0.96),
      inset 0 0 0 1.5px rgba(255, 255, 255, 0.88);
    background: rgba(255, 255, 255, 0.05);
    opacity: 0;
    transform: translate3d(0, 0, 0);
    transition: opacity 180ms linear;
    will-change: transform, width, height, opacity;
    z-index: 18;
  }
  #target-box.visible {
    opacity: 1;
  }

  /* L0 flush-docked monochrome corner tag (no offset drop shadow) */
  #target-badge {
    position: absolute;
    top: -18px;
    left: -1.5px;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 18px;
    padding: 0 6px;
    background: var(--sz-ink);
    color: var(--sz-white);
    border: 1px solid var(--sz-ink);
    box-shadow:
      0 -1px 0 0 rgba(255, 255, 255, 0.88),
      -1px 0 0 0 rgba(255, 255, 255, 0.88),
      1px 0 0 0 rgba(255, 255, 255, 0.88);
    font-family: var(--font-mono);
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.08em;
    line-height: 1;
    white-space: nowrap;
  }
  #target-box.flip-badge #target-badge {
    top: auto;
    bottom: -18px;
    box-shadow:
      0 1px 0 0 rgba(255, 255, 255, 0.88),
      -1px 0 0 0 rgba(255, 255, 255, 0.88),
      1px 0 0 0 rgba(255, 255, 255, 0.88);
  }

  #target-badge-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 10px;
    height: 10px;
    flex-shrink: 0;
  }

  /* Thin monochrome concentric click ripples from click origin */
  #ripple-layer {
    position: absolute;
    inset: 0;
    z-index: 16;
  }

  .sz-ripple {
    position: absolute;
    width: 22px;
    height: 22px;
    margin-left: -11px;
    margin-top: -11px;
    border-radius: 50%;
    border: 1.25px solid var(--sz-ink);
    box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.82);
    background: transparent;
    transform: scale(0.42);
    opacity: 0.78;
    animation: szRippleExpand 500ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
    will-change: transform, opacity;
  }

  @keyframes szRippleExpand {
    0% {
      transform: scale(0.42);
      opacity: 0.78;
    }
    45% {
      opacity: 0.58;
    }
    100% {
      transform: scale(2.45);
      opacity: 0;
    }
  }

  /* Simulated monochrome geometric SVG cursor (tip hotspot at 1,1) */
  #cursor {
    position: absolute;
    left: 0;
    top: 0;
    width: 26px;
    height: 26px;
    opacity: 0;
    transform: translate3d(-100px, -100px, 0);
    transition: opacity 200ms linear;
    will-change: transform, opacity;
    z-index: 20;
  }
  #cursor.visible {
    opacity: 1;
  }

  #cursor-inner {
    width: 26px;
    height: 26px;
    transform-origin: 1.5px 1.5px;
    transition: transform 90ms cubic-bezier(0.2, 0, 0, 1);
    filter: drop-shadow(0 1px 1.5px rgba(0, 0, 0, 0.22));
  }
  #cursor.pressed #cursor-inner {
    transform: translate(1px, 1px) scale(0.88);
  }

  #cursor-chip {
    position: absolute;
    left: 18px;
    top: 16px;
    display: none;
    align-items: center;
    gap: 3px;
    height: 18px;
    padding: 0 5px;
    background: var(--sz-white);
    color: var(--sz-ink);
    border: 1.5px solid var(--sz-ink);
    box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.82);
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.06em;
    white-space: nowrap;
  }
  #cursor-chip.visible {
    display: inline-flex;
  }

  /* L1 NeoBrutalist neutral B&W Action HUD floating above all apps */
  #hud {
    position: fixed;
    right: 24px;
    bottom: 28px;
    display: inline-flex;
    align-items: stretch;
    height: 36px;
    max-width: 520px;
    border: 2px solid var(--sz-black);
    box-shadow:
      0 0 0 2px rgba(255, 255, 255, 0.92),
      4px 4px 0 0 rgba(0, 0, 0, 0.95);
    background: var(--sz-white);
    opacity: 0;
    transform: translate3d(0, 4px, 0);
    transition: opacity 160ms linear, transform 160ms cubic-bezier(0.16, 1, 0.3, 1);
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
    padding: 0 10px;
    background: var(--sz-black);
    color: var(--sz-white);
    border-right: 2px solid var(--sz-black);
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.08em;
    white-space: nowrap;
  }

  #hud-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 13px;
    height: 13px;
    flex-shrink: 0;
  }

  #hud-summary {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 0 12px;
    color: var(--sz-black);
    background: var(--sz-white);
    font-size: 12.5px;
    font-weight: 700;
    letter-spacing: 0.01em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 380px;
  }

  .redacted-chip {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    height: 16px;
    padding: 0 5px;
    border: 1px solid var(--sz-rule);
    background: var(--sz-code-bg);
    color: var(--sz-muted);
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.06em;
  }
</style>
</head>
<body>
  <div id="stage">
    <svg id="drag-svg" xmlns="http://www.w3.org/2000/svg">
      <line id="drag-line-bg" x1="0" y1="0" x2="0" y2="0" stroke="#FFFFFF" stroke-width="3" stroke-dasharray="5 4" />
      <line id="drag-line-fg" x1="0" y1="0" x2="0" y2="0" stroke="#111111" stroke-width="1.5" stroke-dasharray="5 4" />
      <rect id="drag-origin" x="-3.5" y="-3.5" width="7" height="7" fill="#FFFFFF" stroke="#111111" stroke-width="1.5" />
    </svg>

    <div id="target-box">
      <div id="target-badge">
        <span id="target-badge-icon"></span>
        <span id="target-badge-text">CLICK</span>
      </div>
    </div>

    <div id="ripple-layer"></div>

    <div id="cursor">
      <div id="cursor-inner">
        <svg width="26" height="26" viewBox="0 0 26 26" fill="none" xmlns="http://www.w3.org/2000/svg">
          <!-- Crisp white keyline for contrast on dark surfaces -->
          <path d="M1.5 1.5L8.6 21.4L11.8 14.2L19.4 11.4L1.5 1.5Z" stroke="#FFFFFF" stroke-width="2.6" stroke-linejoin="miter" />
          <!-- Neutral monochrome ink pointer body -->
          <path d="M1.5 1.5L8.6 21.4L11.8 14.2L19.4 11.4L1.5 1.5Z" fill="#111111" stroke="#000000" stroke-width="1.2" stroke-linejoin="miter" />
        </svg>
      </div>
      <div id="cursor-chip"></div>
    </div>

    <div id="hud">
      <div id="hud-tag-wrap">
        <span id="hud-icon"></span>
        <span id="hud-tag">CLICK</span>
      </div>
      <div id="hud-summary"></div>
    </div>
  </div>

<script>
(() => {
  const IDLE_FADE_MS = 2400;
  const IDLE_NOTIFY_BUFFER_MS = 280;

  const targetBox = document.getElementById('target-box');
  const targetBadgeIcon = document.getElementById('target-badge-icon');
  const targetBadgeText = document.getElementById('target-badge-text');
  const rippleLayer = document.getElementById('ripple-layer');
  const cursorEl = document.getElementById('cursor');
  const cursorChip = document.getElementById('cursor-chip');
  const hudEl = document.getElementById('hud');
  const hudIcon = document.getElementById('hud-icon');
  const hudTag = document.getElementById('hud-tag');
  const hudSummary = document.getElementById('hud-summary');
  const dragSvg = document.getElementById('drag-svg');
  const dragLineBg = document.getElementById('drag-line-bg');
  const dragLineFg = document.getElementById('drag-line-fg');
  const dragOrigin = document.getElementById('drag-origin');

  // Monochrome linear SVG icons (stroke=currentColor, zero emoji)
  const ACTION_SVGS = {
    click:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 1.8L5.3 10.2L6.8 6.9L10.2 5.5L2 1.8Z"/></svg>',
    double_click:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M2 2L5.1 9.8L6.5 6.8L9.6 5.5L2 2Z"/><path d="M7.2 1.5H10.5V4.8"/></svg>',
    right_click:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2.5" y="1.5" width="7" height="9"/><line x1="6" y1="1.5" x2="6" y2="5.5"/><line x1="2.5" y1="5.5" x2="9.5" y2="5.5"/></svg>',
    type:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><line x1="3.5" y1="2" x2="8.5" y2="2"/><line x1="6" y1="2" x2="6" y2="10"/><line x1="3.5" y1="10" x2="8.5" y2="10"/></svg>',
    key:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="1.5" y="2.5" width="9" height="7"/><path d="M4 6.5H8V5"/></svg>',
    scroll:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 4L6 2L8 4"/><path d="M4 8L6 10L8 8"/><line x1="6" y1="2.2" x2="6" y2="9.8"/></svg>',
    drag:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2.5 9.5L9.5 2.5"/><path d="M5.5 2.5H9.5V6.5"/><rect x="1.5" y="8.5" width="2" height="2"/></svg>',
    move:
      '<svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><line x1="6" y1="1.5" x2="6" y2="10.5"/><line x1="1.5" y1="6" x2="10.5" y2="6"/></svg>',
  };

  const DIR_SVGS = {
    up: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 6.5L5 3.5L8 6.5"/></svg>',
    down: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 3.5L5 6.5L8 3.5"/></svg>',
    left: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M6.5 2L3.5 5L6.5 8"/></svg>',
    right: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3.5 2L6.5 5L3.5 8"/></svg>',
  };

  const LOCK_SVG =
    '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.4"><rect x="2" y="4.5" width="6" height="4.2"/><path d="M3.3 4.5V3.1C3.3 2.1 4 1.5 5 1.5C6 1.5 6.7 2.1 6.7 3.1V4.5"/></svg>';

  let cursorX = null;
  let cursorY = null;
  let cursorVisible = false;
  let activeSeq = 0;
  let animRaf = 0;
  let idleTimer = 0;
  let notifyTimer = 0;
  let pressTimer = 0;
  let pulseTimer = 0;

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
    el.className = 'sz-ripple';
    el.style.left = x.toFixed(1) + 'px';
    el.style.top = y.toFixed(1) + 'px';
    rippleLayer.appendChild(el);
    setTimeout(() => {
      if (el.parentNode) el.parentNode.removeChild(el);
    }, 540);
  }

  function triggerPress(x, y, pulseCount) {
    cursorEl.classList.add('pressed');
    spawnRipple(x, y);
    if (pulseCount === 2) {
      pressTimer = setTimeout(() => {
        cursorEl.classList.remove('pressed');
      }, 85);
      pulseTimer = setTimeout(() => {
        cursorEl.classList.add('pressed');
        spawnRipple(x, y);
        pressTimer = setTimeout(() => {
          cursorEl.classList.remove('pressed');
        }, 100);
      }, 130);
    } else {
      pressTimer = setTimeout(() => {
        cursorEl.classList.remove('pressed');
      }, 110);
    }
  }

  function setChipContent(svgMarkup, labelText) {
    cursorChip.innerHTML = svgMarkup;
    const textNode = document.createElement('span');
    textNode.textContent = labelText;
    cursorChip.appendChild(textNode);
    cursorChip.classList.add('visible');
  }

  function renderHudSummary(text) {
    hudSummary.textContent = '';
    const marker = '[REDACTED]';
    const idx = typeof text === 'string' ? text.indexOf(marker) : -1;
    if (idx === -1) {
      hudSummary.textContent = text || '';
      return;
    }
    const prefix = text.slice(0, idx).replace(/\\s*[·/]?\\s*$/, '');
    if (prefix) {
      const preSpan = document.createElement('span');
      preSpan.textContent = prefix;
      hudSummary.appendChild(preSpan);
    }
    const chip = document.createElement('span');
    chip.className = 'redacted-chip';
    chip.innerHTML = LOCK_SVG + '<span>REDACTED</span>';
    hudSummary.appendChild(chip);
    const rest = text.slice(idx + marker.length).trim();
    if (rest) {
      const postSpan = document.createElement('span');
      postSpan.textContent = rest;
      hudSummary.appendChild(postSpan);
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
    dragOrigin.setAttribute('x', String(fromX - 3.5));
    dragOrigin.setAttribute('y', String(fromY - 3.5));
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

  function applyTargetBounds(bounds, badge, kind) {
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
    targetBadgeIcon.innerHTML = (ACTION_SVGS[kind] || ACTION_SVGS.click).replace(/width="12" height="12"/, 'width="10" height="10"');
    targetBadgeText.textContent = badge || 'CLICK';
    if (by < 24) targetBox.classList.add('flip-badge');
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
    hudIcon.innerHTML = ACTION_SVGS[cmd.kind] || ACTION_SVGS.click;
    const actionLabel = cmd.hudTag || cmd.badge || 'ACTION';
    hudTag.textContent = actionLabel;
    renderHudSummary(cmd.hudSummary || '');
    hudEl.classList.add('visible');

    applyTargetBounds(cmd.bounds, actionLabel, cmd.kind);

    if (cmd.kind === 'scroll' && cmd.direction) {
      const dirKey = String(cmd.direction).toLowerCase();
      setChipContent(DIR_SVGS[dirKey] || DIR_SVGS.down, dirKey.toUpperCase());
    } else if (cmd.kind === 'right_click') {
      setChipContent(ACTION_SVGS.right_click.replace(/width="12" height="12"/, 'width="10" height="10"'), 'RIGHT');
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
      const elapsed = Math.max(0, now - t0);
      const progress = Math.min(1, elapsed / travelMs);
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
