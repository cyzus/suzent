/**
 * Self-contained HTML/CSS/SVG/WebGL2 renderer for Suzent's click-through
 * desktop CUA & live voice overlay, served from `suzent://overlay/index.html`.
 *
 * Combines:
 *   - Calm 1.5px monochrome dual-keyline target highlight, geometric pointer,
 *     and smooth concentric click ripples (zero bright colors, zero gradients,
 *     zero emoji).
 *   - Frameless 24^3 WebGL2 Bayer-8 6-tone dithered Kryptonian voxel companion
 *     whose continuum & mechanical physics (M2 8-octant magnetic snap, M3
 *     orbital/vector tidal ridge, M4 axis-aligned 3D tomographic wavefront, plus
 *     voice water-ripple / ferrofluid / spherical-harmonic fields) are locked
 *     1-to-1 in direction, interpolation progress, and impact timestamp to
 *     on-screen CUA actions and live voice states.
 *   - Whisper-quiet 1px translucent caption & step card that auto-rests after
 *     idle speech so only the floating 3D voxel monolith remains at rest, and
 *     auto-dodges to 20% opacity when the cursor or target enters its corner.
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
    --sz-ink: #141417;
    --sz-text: #18181B;
    --sz-muted: #71717A;
    --sz-rule: rgba(0, 0, 0, 0.10);
    --sz-card-bg: rgba(255, 255, 255, 0.86);
    --sz-step-bg: rgba(0, 0, 0, 0.035);
    --sz-white: #FFFFFF;
    --font-sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    --font-mono: "JetBrains Mono", "SFMono-Regular", Consolas, Menlo, Monaco, "Liberation Mono", monospace;
  }

  :root[data-theme="dark"] {
    --sz-text: #F4F4F5;
    --sz-muted: #A1A1AA;
    --sz-rule: rgba(255, 255, 255, 0.14);
    --sz-card-bg: rgba(20, 20, 24, 0.84);
    --sz-step-bg: rgba(255, 255, 255, 0.06);
  }

  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --sz-text: #F4F4F5;
      --sz-muted: #A1A1AA;
      --sz-rule: rgba(255, 255, 255, 0.14);
      --sz-card-bg: rgba(20, 20, 24, 0.84);
      --sz-step-bg: rgba(255, 255, 255, 0.06);
    }
  }

  * {
    box-sizing: border-box;
    user-select: none;
    -webkit-user-select: none;
    pointer-events: none;
  }

  html, body {
    margin: 0;
    padding: 0;
    width: 100vw;
    height: 100vh;
    overflow: hidden;
    background: transparent !important;
    font-family: var(--font-sans);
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
    transition: opacity 160ms ease;
    z-index: 12;
  }
  #drag-svg.visible {
    opacity: 1;
  }

  /* Calm 1.5px high-contrast dual-keyline target highlight frame */
  #target-box {
    position: absolute;
    left: 0;
    top: 0;
    width: 0;
    height: 0;
    border: 1.5px solid var(--sz-ink);
    border-radius: 3px;
    box-shadow:
      0 0 0 1px rgba(255, 255, 255, 0.92),
      inset 0 0 0 1px rgba(255, 255, 255, 0.72);
    background: rgba(255, 255, 255, 0.03);
    opacity: 0;
    transform: translate3d(0, 0, 0);
    transition: opacity 160ms ease;
    will-change: transform, width, height, opacity;
    z-index: 18;
  }
  #target-box.visible {
    opacity: 1;
  }
  #target-box.locating {
    border-style: dashed;
    opacity: 0.72;
  }

  #target-badge {
    position: absolute;
    top: -18px;
    left: -1px;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 16px;
    padding: 0 5px;
    border-radius: 2px;
    background: rgba(20, 20, 23, 0.88);
    color: var(--sz-white);
    box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.78);
    font-family: var(--font-mono);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.06em;
    line-height: 1;
    white-space: nowrap;
  }
  #target-box.flip-badge #target-badge {
    top: auto;
    bottom: -18px;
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
    border: 1.2px solid var(--sz-ink);
    box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.84);
    background: transparent;
    transform: scale(0.38);
    opacity: 0.82;
    animation: szRippleExpand 480ms cubic-bezier(0.22, 1, 0.36, 1) forwards;
    will-change: transform, opacity;
  }

  @keyframes szRippleExpand {
    0% {
      transform: scale(0.38);
      opacity: 0.82;
    }
    100% {
      transform: scale(2.4);
      opacity: 0;
    }
  }

  /* Simulated monochrome geometric SVG cursor (tip hotspot at 1.5, 1.5) */
  #cursor {
    position: absolute;
    left: 0;
    top: 0;
    width: 24px;
    height: 24px;
    opacity: 0;
    transform: translate3d(-100px, -100px, 0);
    transition: opacity 180ms ease;
    will-change: transform, opacity;
    z-index: 20;
  }
  #cursor.visible {
    opacity: 1;
  }

  #cursor-inner {
    width: 24px;
    height: 24px;
    transform-origin: 1.5px 1.5px;
    transition: transform 85ms cubic-bezier(0.22, 1, 0.36, 1);
    filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.20));
  }
  #cursor.pressed #cursor-inner {
    transform: translate(1px, 1px) scale(0.87);
  }

  #cursor-chip {
    position: absolute;
    left: 17px;
    top: 15px;
    display: none;
    align-items: center;
    gap: 3px;
    height: 17px;
    padding: 0 5px;
    border-radius: 3px;
    background: var(--sz-card-bg);
    color: var(--sz-text);
    border: 1px solid var(--sz-rule);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.10);
    font-family: var(--font-mono);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.05em;
    white-space: nowrap;
  }
  #cursor-chip.visible {
    display: inline-flex;
  }

  /* Frameless 3D Voxel Companion + Whisper-Quiet Translucent Caption Card */
  #hud {
    position: fixed;
    right: 20px;
    bottom: 20px;
    display: flex;
    flex-direction: row-reverse;
    align-items: center;
    gap: 8px;
    opacity: 0;
    transform: translate3d(0, 6px, 0);
    transition: opacity 200ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
    z-index: 30;
  }
  #hud.left-docked {
    flex-direction: row;
  }
  #hud.visible {
    opacity: 1;
    transform: translate3d(0, 0, 0);
  }
  #hud.visible.dodged #hud-card {
    opacity: 0.20;
  }
  #hud.visible.target-dodged {
    opacity: 0.20;
    transform: translate3d(0, -8px, 0);
  }
  #hud.no-companion #voxel-wrap,
  #hud.no-companion #btn-mute,
  #hud.no-companion #btn-hangup {
    display: none;
  }
  #hud:not(.no-companion) #btn-close {
    display: none;
  }
  #hud:not(.no-companion):not(.cua-busy) #btn-stop {
    display: none;
  }
  #hud.no-companion #hud-card {
    pointer-events: auto;
    cursor: grab;
  }
  #hud.no-companion #hud-card.dragging {
    cursor: grabbing;
  }

  #voxel-column {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    flex-shrink: 0;
    border-radius: 10px;
    /* Non-zero alpha (~2.4%) prevents Windows 11 DirectComposition / HDR per-pixel alpha
       hit-testing from treating Bayer-8 dither holes and control gaps as click-through. */
    background: rgba(128, 128, 128, 0.024);
    pointer-events: auto;
  }

  #voxel-wrap {
    width: 82px;
    height: 82px;
    flex-shrink: 0;
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 10px;
    background: rgba(128, 128, 128, 0.024);
    pointer-events: auto;
    touch-action: none;
    cursor: grab;
  }
  #voxel-wrap.dragging {
    cursor: grabbing;
  }

  #hud-controls {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    height: 26px;
    padding: 0 4px;
    border-radius: 6px;
    background: var(--sz-card-bg);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
    border: 1px solid var(--sz-rule);
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.12);
    opacity: 0.78;
    transform: translate3d(0, 0, 0);
    pointer-events: auto;
    transition: opacity 140ms ease, transform 150ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  #voxel-column.hovered #hud-controls,
  #voxel-column:hover #hud-controls,
  #hud.hovered #hud-controls {
    opacity: 1;
    transform: translate3d(0, 0, 0);
    pointer-events: auto;
  }

  .hud-btn {
    appearance: none;
    border: none;
    background: rgba(128, 128, 128, 0.03);
    color: var(--sz-muted);
    width: 26px;
    height: 22px;
    padding: 0;
    border-radius: 4px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    pointer-events: auto;
    touch-action: none;
    transition: color 120ms ease, background 120ms ease, transform 80ms ease;
  }
  .hud-btn:hover {
    color: var(--sz-text);
    background: var(--sz-step-bg);
  }
  .hud-btn:active {
    transform: scale(0.91);
  }
  .hud-btn.active-mute {
    background: var(--sz-text);
    color: var(--sz-card-bg);
  }
  .hud-btn.active-mute:hover {
    background: var(--sz-text);
    color: var(--sz-card-bg);
    opacity: 0.88;
  }
  .hud-btn.hangup-btn:hover {
    background: var(--sz-text);
    color: var(--sz-card-bg);
  }

  #mute-pill {
    position: absolute;
    right: 4px;
    bottom: 4px;
    height: 16px;
    padding: 0 4.5px;
    border-radius: 4px;
    background: var(--sz-card-bg);
    color: var(--sz-text);
    border: 1px solid var(--sz-rule);
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.14);
    font-family: var(--font-mono);
    font-size: 8.5px;
    font-weight: 700;
    letter-spacing: 0.05em;
    display: none;
    align-items: center;
    gap: 2.5px;
    z-index: 3;
  }
  #mute-pill.visible {
    display: inline-flex;
  }
  #voxel-column.hovered #mute-pill,
  #hud.hovered #mute-pill {
    opacity: 0;
  }

  #voxel-canvas {
    width: 82px;
    height: 82px;
    display: block;
  }

  #voxel-fallback {
    display: none;
    width: 36px;
    height: 36px;
    color: var(--sz-text);
    opacity: 0.78;
  }

  #hud-card {
    max-width: 304px;
    min-width: 148px;
    border-radius: 8px;
    background: var(--sz-card-bg);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
    border: 1px solid var(--sz-rule);
    box-shadow: 0 6px 24px rgba(0, 0, 0, 0.12);
    color: var(--sz-text);
    overflow: hidden;
    transition: opacity 220ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
  }
  #hud-card.quiet-rest {
    opacity: 0;
    transform: translate3d(6px, 0, 0) scale(0.98);
  }
  #hud.left-docked #hud-card.quiet-rest {
    transform: translate3d(-6px, 0, 0) scale(0.98);
  }

  #hud-tag-wrap {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 5px 10px 4px;
    font-family: var(--font-mono);
    font-size: 9.5px;
    font-weight: 500;
    letter-spacing: 0.05em;
    color: var(--sz-muted);
  }

  #hud-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 11px;
    height: 11px;
    flex-shrink: 0;
  }

  #hud-watch-pill {
    margin-left: auto;
    padding: 1px 4px;
    border-radius: 3px;
    border: 1px solid var(--sz-rule);
    font-size: 8.5px;
    letter-spacing: 0.04em;
    display: none;
  }
  #hud-watch-pill.visible {
    display: inline-block;
  }

  #hud-transcript {
    padding: 2px 10px 6px;
    font-family: var(--font-sans);
    font-size: 12px;
    line-height: 1.42;
    display: none;
  }
  #hud-transcript.visible {
    display: block;
  }

  .tr-row {
    display: none;
    align-items: baseline;
    gap: 6px;
    margin-top: 2px;
  }
  .tr-row.visible {
    display: flex;
  }

  .tr-who {
    font-family: var(--font-mono);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.05em;
    color: var(--sz-muted);
    width: 26px;
    flex-shrink: 0;
    text-transform: uppercase;
  }

  .tr-text {
    color: var(--sz-text);
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    word-break: break-word;
  }

  #hud-summary {
    display: none;
    align-items: center;
    gap: 5px;
    padding: 4px 10px 6px;
    border-top: 1px solid var(--sz-rule);
    background: var(--sz-step-bg);
    color: var(--sz-text);
    font-family: var(--font-mono);
    font-size: 10.5px;
    font-weight: 500;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  #hud-summary.visible {
    display: flex;
  }
  #hud-summary.no-divider {
    border-top: none;
    background: transparent;
    padding-top: 1px;
  }

  .redacted-chip {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    height: 15px;
    padding: 0 4px;
    border-radius: 2px;
    border: 1px solid var(--sz-rule);
    color: var(--sz-muted);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.05em;
  }
</style>
</head>
<body>
  <div id="stage">
    <svg id="drag-svg" xmlns="http://www.w3.org/2000/svg">
      <line id="drag-line-bg" x1="0" y1="0" x2="0" y2="0" stroke="#FFFFFF" stroke-width="2.6" stroke-dasharray="5 4" />
      <line id="drag-line-fg" x1="0" y1="0" x2="0" y2="0" stroke="#141417" stroke-width="1.3" stroke-dasharray="5 4" />
      <rect id="drag-origin" x="-3" y="-3" width="6" height="6" fill="#FFFFFF" stroke="#141417" stroke-width="1.3" />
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
        <svg width="24" height="24" viewBox="0 0 26 26" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path d="M1.5 1.5L8.6 21.4L11.8 14.2L19.4 11.4L1.5 1.5Z" stroke="#FFFFFF" stroke-width="2.5" stroke-linejoin="miter" />
          <path d="M1.5 1.5L8.6 21.4L11.8 14.2L19.4 11.4L1.5 1.5Z" fill="#141417" stroke="#000000" stroke-width="1.1" stroke-linejoin="miter" />
        </svg>
      </div>
      <div id="cursor-chip"></div>
    </div>

    <div id="hud">
      <div id="voxel-column">
        <div id="voxel-wrap" title="Drag to move · Double-click to reset corner">
          <canvas id="voxel-canvas"></canvas>
          <svg id="voxel-fallback" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" xmlns="http://www.w3.org/2000/svg">
            <path d="M12 2L20.5 7V17L12 22L3.5 17V7L12 2Z" />
            <path d="M12 22V12M12 12L20.5 7M12 12L3.5 7" />
          </svg>
          <div id="mute-pill" aria-hidden="true">
            <svg width="9" height="9" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5">
              <rect x="4.3" y="1.6" width="3.4" height="5.4" rx="1.7" />
              <path d="M2.6 5.6C2.6 7.5 4.1 8.9 6 8.9C7.9 8.9 9.4 7.5 9.4 5.6" />
              <line x1="1.8" y1="1.8" x2="10.2" y2="10.2" />
            </svg>
            <span>MUTED</span>
          </div>
        </div>
        <div id="hud-controls">
          <button id="btn-mute" class="hud-btn" type="button" title="Mute microphone" aria-label="Mute microphone" aria-pressed="false">
            <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round">
              <rect x="4.3" y="1.5" width="3.4" height="5.4" rx="1.7" />
              <path d="M2.6 5.5C2.6 7.4 4.1 8.8 6 8.8C7.9 8.8 9.4 7.4 9.4 5.5" />
              <line x1="6" y1="8.8" x2="6" y2="10.6" />
              <line id="mute-slash" x1="1.8" y1="1.8" x2="10.2" y2="10.2" style="display:none" />
            </svg>
          </button>
          <button id="btn-stop" class="hud-btn" type="button" title="Stop action (Ctrl+Shift+.)" aria-label="Stop action">
            <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4">
              <rect x="2.6" y="2.6" width="6.8" height="6.8" rx="1" />
            </svg>
          </button>
          <button id="btn-hangup" class="hud-btn hangup-btn" type="button" title="End voice call" aria-label="End voice call">
            <svg width="13" height="12" viewBox="0 0 14 12" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round">
              <path d="M1.6 7.6C3.5 5.4 10.5 5.4 12.4 7.6L11.2 9.4C10.8 9.9 10.1 10 9.6 9.6L8.7 8.8C8.4 8.5 8.2 8.1 8.2 7.6V6.8C7.4 6.6 6.6 6.6 5.8 6.8V7.6C5.8 8.1 5.6 8.5 5.3 8.8L4.4 9.6C3.9 10 3.2 9.9 2.8 9.4L1.6 7.6Z" />
            </svg>
          </button>
          <button id="btn-close" class="hud-btn" type="button" title="Hide overlay" aria-label="Hide overlay">
            <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4">
              <line x1="3" y1="3" x2="9" y2="9" />
              <line x1="9" y1="3" x2="3" y2="9" />
            </svg>
          </button>
        </div>
      </div>
      <div id="hud-card" class="quiet-rest">
        <div id="hud-tag-wrap">
          <span id="hud-icon"></span>
          <span id="hud-tag">LISTENING</span>
          <span id="hud-watch-pill">SCREEN 1FPS</span>
        </div>
        <div id="hud-transcript">
          <div id="tr-user-row" class="tr-row">
            <span class="tr-who">YOU</span>
            <span id="tr-user-text" class="tr-text"></span>
          </div>
          <div id="tr-agent-row" class="tr-row">
            <span class="tr-who">SUZ</span>
            <span id="tr-agent-text" class="tr-text"></span>
          </div>
        </div>
        <div id="hud-summary"></div>
      </div>
    </div>
  </div>

<script>
(() => {
  const IDLE_FADE_MS = 2400;
  const QUIET_REST_MS = 3600;
  const IDLE_NOTIFY_BUFFER_MS = 260;

  const targetBox = document.getElementById('target-box');
  const targetBadgeIcon = document.getElementById('target-badge-icon');
  const targetBadgeText = document.getElementById('target-badge-text');
  const rippleLayer = document.getElementById('ripple-layer');
  const cursorEl = document.getElementById('cursor');
  const cursorChip = document.getElementById('cursor-chip');
  const hudEl = document.getElementById('hud');
  const hudCard = document.getElementById('hud-card');
  const hudIcon = document.getElementById('hud-icon');
  const hudTag = document.getElementById('hud-tag');
  const hudWatchPill = document.getElementById('hud-watch-pill');
  const hudTranscript = document.getElementById('hud-transcript');
  const trUserRow = document.getElementById('tr-user-row');
  const trUserText = document.getElementById('tr-user-text');
  const trAgentRow = document.getElementById('tr-agent-row');
  const trAgentText = document.getElementById('tr-agent-text');
  const hudSummary = document.getElementById('hud-summary');
  const dragSvg = document.getElementById('drag-svg');
  const dragLineBg = document.getElementById('drag-line-bg');
  const dragLineFg = document.getElementById('drag-line-fg');
  const dragOrigin = document.getElementById('drag-origin');
  const voxelCanvas = document.getElementById('voxel-canvas');
  const voxelFallback = document.getElementById('voxel-fallback');
  const voxelColumn = document.getElementById('voxel-column');
  const voxelWrap = document.getElementById('voxel-wrap');
  const mutePill = document.getElementById('mute-pill');
  const muteSlash = document.getElementById('mute-slash');
  const btnMute = document.getElementById('btn-mute');
  const btnStop = document.getElementById('btn-stop');
  const btnHangup = document.getElementById('btn-hangup');
  const btnClose = document.getElementById('btn-close');

  const ACTION_SVGS = {
    click:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 1.8L5.3 10.2L6.8 6.9L10.2 5.5L2 1.8Z"/></svg>',
    double_click:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M2 2L5.1 9.8L6.5 6.8L9.6 5.5L2 2Z"/><path d="M7.2 1.5H10.5V4.8"/></svg>',
    right_click:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2.5" y="1.5" width="7" height="9"/><line x1="6" y1="1.5" x2="6" y2="5.5"/><line x1="2.5" y1="5.5" x2="9.5" y2="5.5"/></svg>',
    type:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><line x1="3.5" y1="2" x2="8.5" y2="2"/><line x1="6" y1="2" x2="6" y2="10"/><line x1="3.5" y1="10" x2="8.5" y2="10"/></svg>',
    key:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="1.5" y="2.5" width="9" height="7"/><path d="M4 6.5H8V5"/></svg>',
    scroll:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 4L6 2L8 4"/><path d="M4 8L6 10L8 8"/><line x1="6" y1="2.2" x2="6" y2="9.8"/></svg>',
    drag:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2.5 9.5L9.5 2.5"/><path d="M5.5 2.5H9.5V6.5"/><rect x="1.5" y="8.5" width="2" height="2"/></svg>',
    move:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5"><line x1="6" y1="1.5" x2="6" y2="10.5"/><line x1="1.5" y1="6" x2="10.5" y2="6"/></svg>',
    status:
      '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="6" cy="6" r="3.6"/></svg>',
  };

  const DIR_SVGS = {
    up: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 6.5L5 3.5L8 6.5"/></svg>',
    down: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 3.5L5 6.5L8 3.5"/></svg>',
    left: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M6.5 2L3.5 5L6.5 8"/></svg>',
    right: '<svg width="10" height="10" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3.5 2L6.5 5L3.5 8"/></svg>',
  };

  const LOCK_SVG =
    '<svg width="9" height="9" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.4"><rect x="2" y="4.5" width="6" height="4.2"/><path d="M3.3 4.5V3.1C3.3 2.1 4 1.5 5 1.5C6 1.5 6.7 2.1 6.7 3.1V4.5"/></svg>';

  let cursorX = null;
  let cursorY = null;
  let cursorVisible = false;
  let activeSeq = 0;
  let activeActionSeq = 0;
  let animRaf = 0;
  let idleTimer = 0;
  let quietCardTimer = 0;
  let transientClearTimer = 0;
  let notifyTimer = 0;
  let pressTimer = 0;
  let pulseTimer = 0;
  let hudVisible = false;
  let sessionPinned = false;
  let appForeground = false;
  let cursorDodged = false;
  let targetDodged = false;
  let captionsMuted = false;
  let micMuted = false;
  let explicitThemeDark = null;
  let latestLumaGrid = null;
  let voxelLightPolarity = null;
  let isDraggingHud = false;
  let isPointerCaptured = false;
  let customAnchor = null; // { rightRatio, bottomRatio } when user drags HUD
  let currentInset = { right: 20, bottom: 20 };

  // Synchronized Voxel Choreography State
  const choreo = {
    phase: 'listening',
    watchingScreen: false,
    working: false,
    watchTickAt: -99,
    observeAt: -99,
    locateAt: -99,
    locatingActive: false,
    dirX: -0.6,
    dirY: -0.5,
    actionKind: null,
    actionStartAt: -99,
    snaps: [],
    rightHinge: false,
    scrollTicks: [],
    scrollAxisX: 0,
    scrollAxisY: -1,
    dragActive: false,
    dragProgress: 0,
    dragUx: 1,
    dragUy: 0,
    dragEndAt: -99,
    typeTaps: [],
    keyThudAt: -99,
  };

  function updateDodgeClass() {
    if (cursorDodged && !isDraggingHud) hudEl.classList.add('dodged');
    else hudEl.classList.remove('dodged');
    if (targetDodged && !isDraggingHud) hudEl.classList.add('target-dodged');
    else hudEl.classList.remove('target-dodged');
  }

  function currentHudAnchorPx() {
    const vw = Math.max(240, window.innerWidth || 1440);
    const vh = Math.max(200, window.innerHeight || 900);
    if (customAnchor) {
      const rightPx = Math.min(vw - 96, Math.max(12, Math.round(customAnchor.rightRatio * vw)));
      const bottomPx = Math.min(vh - 110, Math.max(12, Math.round(customAnchor.bottomRatio * vh)));
      return { right: rightPx, bottom: bottomPx };
    }
    return {
      right: Math.max(12, currentInset.right || 20),
      bottom: Math.max(12, currentInset.bottom || 20),
    };
  }

  function applyHudPosition() {
    const vw = Math.max(240, window.innerWidth || 1440);
    const anchor = currentHudAnchorPx();
    const voxelCenterX = vw - anchor.right - 41;
    const dockLeft = voxelCenterX < vw * 0.46;
    hudEl.classList.toggle('left-docked', dockLeft);
    if (dockLeft) {
      const leftPx = Math.max(12, vw - anchor.right - 82);
      hudEl.style.left = leftPx + 'px';
      hudEl.style.right = 'auto';
    } else {
      hudEl.style.left = 'auto';
      hudEl.style.right = anchor.right + 'px';
    }
    hudEl.style.bottom = anchor.bottom + 'px';
  }

  function plainRect(el) {
    if (!el || typeof el.getBoundingClientRect !== 'function') return null;
    const r = el.getBoundingClientRect();
    if (!r || !(r.width > 0) || !(r.height > 0)) return null;
    return {
      x: Math.round(r.left),
      y: Math.round(r.top),
      width: Math.round(r.width),
      height: Math.round(r.height),
    };
  }

  function isCompanionAllowed() {
    return Boolean(sessionPinned && !appForeground);
  }

  function hasActivePhysicalCua() {
    return Boolean(
      cursorVisible ||
        transientClearTimer ||
        choreo.locatingActive ||
        choreo.dragActive ||
        animRaf
    );
  }

  const LUMA_COLS = 12;
  const LUMA_ROWS = 8;
  const sysDarkMedia =
    typeof window.matchMedia === 'function'
      ? window.matchMedia('(prefers-color-scheme: dark)')
      : null;

  function isUiThemeDark() {
    if (typeof explicitThemeDark === 'boolean') return explicitThemeDark;
    return Boolean(sysDarkMedia && sysDarkMedia.matches);
  }

  function applyUiTheme(darkVal) {
    if (typeof darkVal === 'boolean') {
      explicitThemeDark = darkVal;
    }
    const dark = isUiThemeDark();
    if (document.documentElement && typeof document.documentElement.setAttribute === 'function') {
      document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
    }
  }

  if (sysDarkMedia && typeof sysDarkMedia.addEventListener === 'function') {
    sysDarkMedia.addEventListener('change', () => {
      if (explicitThemeDark === null) applyUiTheme(null);
    });
  }

  function sampleLocalBackdropLuma() {
    if (!Array.isArray(latestLumaGrid) || latestLumaGrid.length !== LUMA_COLS * LUMA_ROWS) {
      return null;
    }
    const vw = Math.max(240, window.innerWidth || 1440);
    const vh = Math.max(200, window.innerHeight || 900);
    const anchor = currentHudAnchorPx();
    const cx = Math.min(vw, Math.max(0, vw - anchor.right - 41));
    const cy = Math.min(vh, Math.max(0, vh - anchor.bottom - 52));
    const gx = (cx / vw) * (LUMA_COLS - 1);
    const gy = (cy / vh) * (LUMA_ROWS - 1);
    const c0 = Math.max(0, Math.min(LUMA_COLS - 1, Math.floor(gx)));
    const c1 = Math.max(0, Math.min(LUMA_COLS - 1, Math.ceil(gx)));
    const r0 = Math.max(0, Math.min(LUMA_ROWS - 1, Math.floor(gy)));
    const r1 = Math.max(0, Math.min(LUMA_ROWS - 1, Math.ceil(gy)));
    const tx = gx - c0;
    const ty = gy - r0;
    const v00 = latestLumaGrid[r0 * LUMA_COLS + c0] ?? 128;
    const v10 = latestLumaGrid[r0 * LUMA_COLS + c1] ?? 128;
    const v01 = latestLumaGrid[r1 * LUMA_COLS + c0] ?? 128;
    const v11 = latestLumaGrid[r1 * LUMA_COLS + c1] ?? 128;
    const top = v00 + (v10 - v00) * tx;
    const bot = v01 + (v11 - v01) * tx;
    return Math.round(top + (bot - top) * ty);
  }

  function shouldUseLightVoxelMonolith() {
    const luma = sampleLocalBackdropLuma();
    if (luma === null) {
      voxelLightPolarity = isUiThemeDark();
      return voxelLightPolarity;
    }
    if (luma < 112) {
      voxelLightPolarity = true;
    } else if (luma > 144) {
      voxelLightPolarity = false;
    } else if (voxelLightPolarity === null) {
      voxelLightPolarity = isUiThemeDark();
    }
    return voxelLightPolarity;
  }

  function applyMuteVisual(nextMuted) {
    micMuted = Boolean(nextMuted);
    if (btnMute) {
      btnMute.classList.toggle('active-mute', micMuted);
      btnMute.setAttribute('aria-pressed', micMuted ? 'true' : 'false');
      const label = micMuted ? 'Unmute microphone' : 'Mute microphone';
      btnMute.setAttribute('title', label);
      btnMute.setAttribute('aria-label', label);
    }
    if (muteSlash && muteSlash.style) {
      muteSlash.style.display = micMuted ? '' : 'none';
    }
    if (mutePill) {
      mutePill.classList.toggle('visible', micMuted && isCompanionAllowed());
    }
  }

  function syncCuaBusyControls() {
    const busy = Boolean(
      choreo.working ||
        choreo.locatingActive ||
        choreo.phase === 'acting' ||
        choreo.phase === 'observing' ||
        hasActivePhysicalCua()
    );
    const changed = hudEl.classList.contains('cua-busy') !== busy;
    hudEl.classList.toggle('cua-busy', busy);
    if (changed && hudVisible) {
      reportInteractiveRects();
    }
  }

  function syncCompanionState() {
    const allowed = isCompanionAllowed();
    hudEl.classList.toggle('no-companion', !allowed);
    if (mutePill) {
      mutePill.classList.toggle('visible', micMuted && allowed);
    }
    syncCuaBusyControls();
    if (!allowed) {
      voxelWrap.classList.remove('dragging');
      // Keep voxelRaf stopped when 3D companion is hidden
    } else if (hudVisible) {
      startVoxelLoop();
    }
  }

  function unionRects(a, b) {
    if (!a) return b;
    if (!b) return a;
    const x0 = Math.min(a.x, b.x);
    const y0 = Math.min(a.y, b.y);
    const x1 = Math.max(a.x + a.width, b.x + b.width);
    const y1 = Math.max(a.y + a.height, b.y + b.height);
    return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
  }

  function reportInteractiveRects() {
    if (
      !window.suzentOverlay ||
      typeof window.suzentOverlay.reportInteractiveState !== 'function'
    ) {
      return;
    }
    if (!hudVisible) {
      window.suzentOverlay.reportInteractiveState({
        hitRect: null,
        cardRect: null,
        dragging: false,
      });
      return;
    }
    const cardHidden = hudCard.classList.contains('quiet-rest');
    const cardRect = cardHidden ? null : plainRect(hudCard);
    const colRect = plainRect(voxelColumn);
    const hitRect = isCompanionAllowed() ? colRect : unionRects(colRect, cardRect);
    window.suzentOverlay.reportInteractiveState({
      hitRect,
      cardRect: isCompanionAllowed() ? cardRect : null,
      dragging: isPointerCaptured || isDraggingHud,
    });
  }

  function updateTargetDir(tx, ty) {
    const anchor = currentHudAnchorPx();
    const hudCx = window.innerWidth - anchor.right - 41;
    const hudCy = window.innerHeight - anchor.bottom - 52;
    const dx = tx - hudCx;
    const dy = ty - hudCy;
    const len = Math.max(1, Math.hypot(dx, dy));
    choreo.dirX = dx / len;
    choreo.dirY = dy / len;
  }

  function pointOverlapsHud(px, py) {
    const hit = plainRect(hudEl);
    if (hit) {
      return (
        px >= hit.x - 10 &&
        px <= hit.x + hit.width + 10 &&
        py >= hit.y - 10 &&
        py <= hit.y + hit.height + 10
      );
    }
    const anchor = currentHudAnchorPx();
    const rightEdge = window.innerWidth - anchor.right + 12;
    const leftEdge = rightEdge - 384;
    const bottomEdge = window.innerHeight - anchor.bottom + 12;
    const topEdge = bottomEdge - 112;
    return px >= leftEdge && px <= rightEdge && py >= topEdge && py <= bottomEdge;
  }

  function clearActionTimers() {
    if (animRaf) cancelAnimationFrame(animRaf);
    animRaf = 0;
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = 0;
    if (quietCardTimer) clearTimeout(quietCardTimer);
    quietCardTimer = 0;
    if (transientClearTimer) clearTimeout(transientClearTimer);
    transientClearTimer = 0;
    if (notifyTimer) clearTimeout(notifyTimer);
    notifyTimer = 0;
    if (pressTimer) clearTimeout(pressTimer);
    pressTimer = 0;
    if (pulseTimer) clearTimeout(pulseTimer);
    pulseTimer = 0;
  }

  function scheduleQuietCardRest() {
    if (quietCardTimer) clearTimeout(quietCardTimer);
    quietCardTimer = setTimeout(() => {
      quietCardTimer = 0;
      if (
        sessionPinned &&
        choreo.phase === 'listening' &&
        !choreo.locatingActive &&
        !choreo.working &&
        !choreo.dragActive &&
        !transientClearTimer &&
        !animRaf
      ) {
        hudCard.classList.add('quiet-rest');
        reportInteractiveRects();
      }
    }, QUIET_REST_MS);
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
    }, 520);
  }

  function triggerPress(x, y, pulseCount) {
    cursorEl.classList.add('pressed');
    spawnRipple(x, y);
    if (pulseCount === 2) {
      pressTimer = setTimeout(() => {
        cursorEl.classList.remove('pressed');
      }, 80);
      pulseTimer = setTimeout(() => {
        cursorEl.classList.add('pressed');
        spawnRipple(x, y);
        pressTimer = setTimeout(() => {
          cursorEl.classList.remove('pressed');
        }, 95);
      }, 130);
    } else {
      pressTimer = setTimeout(() => {
        cursorEl.classList.remove('pressed');
      }, 105);
    }
  }

  function setChipContent(svgMarkup, labelText) {
    cursorChip.innerHTML = svgMarkup;
    const textNode = document.createElement('span');
    textNode.textContent = labelText;
    cursorChip.appendChild(textNode);
    cursorChip.classList.add('visible');
  }

  function renderRichRedacted(container, text) {
    container.textContent = '';
    if (!text) return;
    const marker = '[REDACTED]';
    const idx = typeof text === 'string' ? text.indexOf(marker) : -1;
    if (idx === -1) {
      container.textContent = text;
      return;
    }
    const prefix = text.slice(0, idx).replace(/\\s*[·/]?\\s*$/, '');
    if (prefix) {
      const preSpan = document.createElement('span');
      preSpan.textContent = prefix + ' ';
      container.appendChild(preSpan);
    }
    const chip = document.createElement('span');
    chip.className = 'redacted-chip';
    chip.innerHTML = LOCK_SVG + '<span>REDACTED</span>';
    container.appendChild(chip);
    const rest = text.slice(idx + marker.length).trim();
    if (rest) {
      const postSpan = document.createElement('span');
      postSpan.textContent = ' ' + rest;
      container.appendChild(postSpan);
    }
  }

  function syncCardVisibility(wakeCard) {
    const hasTr =
      trUserRow.classList.contains('visible') || trAgentRow.classList.contains('visible');
    if (hasTr) hudTranscript.classList.add('visible');
    else hudTranscript.classList.remove('visible');

    const hasSummary = Boolean(hudSummary.textContent || hudSummary.children.length > 0);
    if (hasSummary) {
      hudSummary.classList.add('visible');
      if (hasTr) hudSummary.classList.remove('no-divider');
      else hudSummary.classList.add('no-divider');
    } else {
      hudSummary.classList.remove('visible', 'no-divider');
    }

    if (captionsMuted) {
      hudCard.classList.add('quiet-rest');
    } else if (
      wakeCard &&
      (hasTr ||
        hasSummary ||
        choreo.phase !== 'listening' ||
        choreo.locatingActive ||
        choreo.working)
    ) {
      hudCard.classList.remove('quiet-rest');
    }
    reportInteractiveRects();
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
    dragOrigin.setAttribute('x', String(fromX - 3));
    dragOrigin.setAttribute('y', String(fromY - 3));
  }

  function clearTransientPointerVisuals() {
    cursorEl.classList.remove('visible', 'pressed');
    cursorChip.classList.remove('visible');
    targetBox.classList.remove('visible', 'locating');
    dragSvg.classList.remove('visible');
    cursorVisible = false;
    targetDodged = false;
    choreo.dragActive = false;
    choreo.locatingActive = false;
    updateDodgeClass();
  }

  function schedulePostActionSettle(forSeq, forActionSeq) {
    if (idleTimer) clearTimeout(idleTimer);
    if (transientClearTimer) clearTimeout(transientClearTimer);
    if (notifyTimer) clearTimeout(notifyTimer);

    if (sessionPinned) {
      transientClearTimer = setTimeout(() => {
        transientClearTimer = 0;
        if (forActionSeq !== activeActionSeq) return;
        clearTransientPointerVisuals();
        syncCuaBusyControls();
        if (!choreo.working && !choreo.locatingActive) {
          hudSummary.textContent = '';
        }
        if (appForeground) {
          hudEl.classList.remove('visible', 'dodged', 'target-dodged');
          hudVisible = false;
          reportInteractiveRects();
          return;
        }
        syncCardVisibility(false);
        scheduleQuietCardRest();
      }, IDLE_FADE_MS);
      return;
    }

    idleTimer = setTimeout(() => {
      if (forSeq !== activeSeq) return;
      cursorDodged = false;
      voxelColumn.classList.remove('hovered');
      clearTransientPointerVisuals();
      hudEl.classList.remove('visible', 'dodged', 'target-dodged');
      hudVisible = false;
      reportInteractiveRects();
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
    activeActionSeq += 1;
    clearActionTimers();
    if (quietCardTimer) clearTimeout(quietCardTimer);
    quietCardTimer = 0;
    sessionPinned = false;
    cursorDodged = false;
    targetDodged = false;
    choreo.watchingScreen = false;
    choreo.working = false;
    choreo.locatingActive = false;
    choreo.dragActive = false;
    choreo.phase = 'listening';
    trUserRow.classList.remove('visible');
    trAgentRow.classList.remove('visible');
    trUserText.textContent = '';
    trAgentText.textContent = '';
    hudSummary.textContent = '';
    hudTranscript.classList.remove('visible');
    hudSummary.classList.remove('visible');
    hudWatchPill.classList.remove('visible');
    hudCard.classList.add('quiet-rest');
    voxelColumn.classList.remove('hovered');
    voxelWrap.classList.remove('dragging');
    isDraggingHud = false;
    clearTransientPointerVisuals();
    hudEl.classList.remove('visible', 'dodged', 'target-dodged');
    hudVisible = false;
    reportInteractiveRects();
  }

  function applyTargetBounds(bounds, badge, kind, isLocating) {
    if (!bounds) {
      targetBox.classList.remove('visible', 'locating');
      return;
    }
    const pad = 2.5;
    const bx = bounds.x - pad;
    const by = bounds.y - pad;
    const bw = Math.max(8, bounds.width + pad * 2);
    const bh = Math.max(8, bounds.height + pad * 2);
    targetBox.style.transform = 'translate3d(' + bx.toFixed(1) + 'px, ' + by.toFixed(1) + 'px, 0)';
    targetBox.style.width = bw.toFixed(1) + 'px';
    targetBox.style.height = bh.toFixed(1) + 'px';
    targetBadgeIcon.innerHTML = (ACTION_SVGS[kind] || ACTION_SVGS.click).replace(
      /width="11" height="11"/,
      'width="9" height="9"'
    );
    targetBadgeText.textContent = badge || 'CLICK';
    if (by < 22) targetBox.classList.add('flip-badge');
    else targetBox.classList.remove('flip-badge');
    targetBox.classList.toggle('locating', Boolean(isLocating));
    targetBox.classList.add('visible');
  }

  // =========================================================================
  // 24^3 Kryptonian Liquid-Geo WebGL2 Bayer-8 Dithered Voxel Engine
  // + Action-Choreographed M2 / M3 / M4 Physical Fields
  // =========================================================================
  let startVoxelLoop = () => {};
  (() => {
    let gl = null;
    try {
      gl = voxelCanvas.getContext('webgl2', { alpha: true, antialias: false });
    } catch {
      gl = null;
    }
    if (!gl) {
      voxelCanvas.style.display = 'none';
      voxelFallback.style.display = 'block';
      return;
    }

    const CUBE_GRID = 24;
    const VOXEL_UNIT = 1 / CUBE_GRID;
    const DEG = Math.PI / 180;
    const CAM_Z = 410 / 82;
    const VIEW_H = 2.40;
    const PX_SIZE = 164;
    voxelCanvas.width = PX_SIZE;
    voxelCanvas.height = PX_SIZE;

    const DROPS = [
      { x: -0.18, y: -0.12, z: 0.5, rate: 0.78, phase: 0.08 },
      { x: 0.18, y: -0.18, z: 0.5, rate: 0.70, phase: 0.46 },
      { x: 0.02, y: 0.18, z: 0.5, rate: 0.84, phase: 0.78 },
      { x: -0.06, y: 0.5, z: 0.06, rate: 0.74, phase: 0.24 },
      { x: 0.5, y: 0.02, z: 0.08, rate: 0.68, phase: 0.62 },
      { x: -0.5, y: 0.04, z: 0.12, rate: 0.80, phase: 0.91 },
    ];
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
    function idlePose(t) {
      const p = (t % 8) / 8;
      let a = IDLE_KF[0];
      let b = IDLE_KF[1];
      for (let i = 0; i < 3; i++) {
        if (p >= IDLE_KF[i][0] && p <= IDLE_KF[i + 1][0]) {
          a = IDLE_KF[i];
          b = IDLE_KF[i + 1];
        }
      }
      const f = easeInOut((p - a[0]) / (b[0] - a[0]));
      return [a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f];
    }
    function syllableEnvelope(t, seed) {
      const a = 0.5 + 0.5 * Math.sin(t * 2 * Math.PI * (3.2 + seed * 0.7));
      const b = 0.5 + 0.5 * Math.sin(t * 2.0 + seed * 5);
      return Math.min(1, 0.45 + 0.55 * Math.pow(a, 1.25) * (0.55 + 0.45 * b));
    }
    function mat4Perspective(fovRad, aspect, near, far) {
      const f = 1 / Math.tan(fovRad / 2);
      const nf = 1 / (near - far);
      const m = new Float32Array(16);
      m[0] = f / aspect;
      m[5] = f;
      m[10] = (far + near) * nf;
      m[11] = -1;
      m[14] = 2 * far * near * nf;
      return m;
    }
    function mat4Mul(a, b) {
      const out = new Float32Array(16);
      for (let c = 0; c < 4; c++) {
        for (let r = 0; r < 4; r++) {
          out[c * 4 + r] =
            a[r] * b[c * 4] +
            a[4 + r] * b[c * 4 + 1] +
            a[8 + r] * b[c * 4 + 2] +
            a[12 + r] * b[c * 4 + 3];
        }
      }
      return out;
    }
    function mat4EulerXYZ(rx, ry, rz, tx = 0, ty = 0, tz = 0) {
      const cx = Math.cos(rx), sx = Math.sin(rx);
      const cy = Math.cos(ry), sy = Math.sin(ry);
      const cz = Math.cos(rz), sz = Math.sin(rz);
      const m = new Float32Array(16);
      m[0] = cy * cz;
      m[1] = sx * sy * cz + cx * sz;
      m[2] = -cx * sy * cz + sx * sz;
      m[4] = -cy * sz;
      m[5] = -sx * sy * sz + cx * cz;
      m[6] = cx * sy * sz + sx * cz;
      m[8] = sy;
      m[9] = -sx * cy;
      m[10] = cx * cy;
      m[12] = tx;
      m[13] = ty;
      m[14] = tz;
      m[15] = 1;
      return m;
    }

    const VOX_VS = \`#version 300 es
    layout(location = 0) in vec3 aPos;
    layout(location = 1) in vec3 aNorm;
    layout(location = 2) in vec3 iPos;
    layout(location = 3) in vec3 iScale;
    layout(location = 4) in float iBoost;
    uniform mat4 uMVP;
    uniform float uDark;
    out float vLum;
    void main() {
      vec3 bodyPos = iPos + aPos * iScale;
      gl_Position = uMVP * vec4(bodyPos, 1.0);
      vec3 u = clamp(bodyPos + 0.5, 0.0, 1.0);
      float darkBase = 0.04;
      if (aNorm.y > 0.5) darkBase = 0.29 + 0.20 * u.z + 0.12 * u.x;
      else if (aNorm.z > 0.5) darkBase = 0.14 + 0.16 * u.y + 0.07 * u.x;
      else if (aNorm.x > 0.5) darkBase = 0.18 + 0.15 * u.y + 0.06 * u.z;
      else if (aNorm.x < -0.5) darkBase = 0.04 + 0.07 * u.y + 0.04 * u.z;
      float lightBase = 0.46;
      if (aNorm.y > 0.5) lightBase = 0.80 + 0.11 * u.z + 0.06 * u.x;
      else if (aNorm.z > 0.5) lightBase = 0.63 + 0.12 * u.y + 0.05 * u.x;
      else if (aNorm.x > 0.5) lightBase = 0.68 + 0.11 * u.y + 0.05 * u.z;
      else if (aNorm.x < -0.5) lightBase = 0.46 + 0.08 * u.y + 0.04 * u.z;
      float darkLum = clamp(darkBase + iBoost, 0.0, 0.95);
      float lightLum = clamp(lightBase - iBoost * 0.56, 0.08, 0.97);
      vLum = mix(darkLum, lightLum, clamp(uDark, 0.0, 1.0));
    }\`;
    const VOX_FS = \`#version 300 es
    precision highp float;
    in float vLum;
    out vec4 outColor;
    void main() { outColor = vec4(vLum, vLum, vLum, 1.0); }\`;
    const POST_VS = \`#version 300 es
    layout(location = 0) in vec2 aQuad;
    out vec2 vUv;
    void main() { vUv = aQuad * 0.5 + 0.5; gl_Position = vec4(aQuad, 0.0, 1.0); }\`;
    const POST_FS = \`#version 300 es
    precision highp float;
    uniform sampler2D uTex;
    uniform vec2 uRes;
    uniform float uPs;
    uniform float uDark;
    uniform float uShadowScale;
    uniform float uShadowAlpha;
    in vec2 vUv;
    out vec4 outColor;
    float bayer2(vec2 a){ a = floor(a); return fract(dot(a, vec2(0.5, a.y * 0.75))); }
    float bayer4(vec2 a){ return bayer2(0.5 * a) * 0.25 + bayer2(a); }
    float bayer8(vec2 a){ return bayer4(0.5 * a) * 0.25 + bayer2(a); }
    float q(float v, float th){ float n = 6.0; return clamp(floor(v * n + th) / n, 0.0, 1.0); }
    void main() {
      vec2 cell = floor(gl_FragCoord.xy / uPs);
      vec2 uv = (cell * uPs + 0.5 * uPs) / uRes;
      vec4 s = texture(uTex, uv);
      float th = bayer8(cell) + 0.5 / 64.0;
      vec3 ink = vec3(0.0);
      vec3 paper = vec3(1.0);
      vec3 shade = uDark > 0.5 ? vec3(0.95) : vec3(0.0);
      if (s.a > 0.9) {
        float l = s.r;
        if (l > 0.95) { outColor = vec4(paper, 1.0); return; }
        outColor = vec4(mix(ink, paper, q(l, th)), 1.0);
        return;
      }
      vec2 aspect = vec2(uRes.x / max(1.0, uRes.y), 1.0);
      vec2 d = (uv - vec2(0.5, 0.10)) * aspect / vec2(0.22 * uShadowScale, 0.032);
      float r2 = dot(d, d);
      if (r2 < 1.0) {
        float sh = exp(-r2 * 2.2) * uShadowAlpha;
        float qsh = q(sh * 1.2, th) * 0.85;
        if (qsh > 0.02) { outColor = vec4(shade, qsh); return; }
      }
      outColor = vec4(0.0);
    }\`;

    function compileProgram(vsSrc, fsSrc) {
      const mk = (type, src) => {
        const sh = gl.createShader(type);
        if (!sh) return null;
        gl.shaderSource(sh, src);
        gl.compileShader(sh);
        if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
          gl.deleteShader(sh);
          return null;
        }
        return sh;
      };
      const vs = mk(gl.VERTEX_SHADER, vsSrc);
      const fs = mk(gl.FRAGMENT_SHADER, fsSrc);
      if (!vs || !fs) return null;
      const p = gl.createProgram();
      gl.attachShader(p, vs);
      gl.attachShader(p, fs);
      gl.linkProgram(p);
      gl.deleteShader(vs);
      gl.deleteShader(fs);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) return null;
      return p;
    }

    const voxProg = compileProgram(VOX_VS, VOX_FS);
    const postProg = compileProgram(POST_VS, POST_FS);
    if (!voxProg || !postProg) {
      voxelCanvas.style.display = 'none';
      voxelFallback.style.display = 'block';
      return;
    }

    const vox = [];
    for (let i = 0; i < CUBE_GRID; i++) {
      for (let j = 0; j < CUBE_GRID; j++) {
        for (let k = 0; k < CUBE_GRID; k++) {
          const front = k === 23, back = k === 0, top = j === 23, bot = j === 0, right = i === 23, left = i === 0;
          if (!(front || back || top || bot || right || left)) continue;
          const px = (i + 0.5) * VOXEL_UNIT - 0.5;
          const py = (j + 0.5) * VOXEL_UNIT - 0.5;
          const pz = (k + 0.5) * VOXEL_UNIT - 0.5;
          const r0 = Math.hypot(px, py, pz);
          let baseL = 0.05;
          if (top) baseL = 0.29 + 0.21 * (k / 23) + 0.12 * (i / 23);
          else if (right) baseL = 0.15 + 0.17 * (j / 23) + 0.08 * (k / 23);
          else if (left) baseL = 0.08 + 0.12 * (j / 23) + 0.05 * (k / 23);
          else if (front) baseL = 0.11 + 0.14 * (j / 23) + 0.06 * (i / 23);
          const sparkHash = ((i * 73 + j * 151 + k * 283) & 255) / 255;
          const octX = i < 12 ? -1 : 1;
          const octY = j < 12 ? -1 : 1;
          const octZ = k < 12 ? -1 : 1;
          const octIdx = (octX > 0 ? 1 : 0) + (octY > 0 ? 2 : 0) + (octZ > 0 ? 4 : 0);
          const onSeam = Math.abs(i - 11.5) < 1.1 || Math.abs(j - 11.5) < 1.1 || Math.abs(k - 11.5) < 1.1;
          vox.push({
            i, j, k, front, top, bot, right, left,
            px, py, pz, r0, rx: px / r0, ry: py / r0, rz: pz / r0,
            baseL, sparkHash, octX, octY, octZ, octIdx, onSeam,
            d: 0, glow: baseL,
          });
        }
      }
    }

    const cubeVerts = new Float32Array([
      -0.5,-0.5,0.5,0,0,1, 0.5,-0.5,0.5,0,0,1, 0.5,0.5,0.5,0,0,1, -0.5,0.5,0.5,0,0,1,
      -0.5,-0.5,-0.5,0,0,-1, -0.5,0.5,-0.5,0,0,-1, 0.5,0.5,-0.5,0,0,-1, 0.5,-0.5,-0.5,0,0,-1,
      -0.5,0.5,-0.5,0,1,0, -0.5,0.5,0.5,0,1,0, 0.5,0.5,0.5,0,1,0, 0.5,0.5,-0.5,0,1,0,
      -0.5,-0.5,-0.5,0,-1,0, 0.5,-0.5,-0.5,0,-1,0, 0.5,-0.5,0.5,0,-1,0, -0.5,-0.5,0.5,0,-1,0,
      0.5,-0.5,-0.5,1,0,0, 0.5,0.5,-0.5,1,0,0, 0.5,0.5,0.5,1,0,0, 0.5,-0.5,0.5,1,0,0,
      -0.5,-0.5,-0.5,-1,0,0, -0.5,-0.5,0.5,-1,0,0, -0.5,0.5,0.5,-1,0,0, -0.5,0.5,-0.5,-1,0,0,
    ]);
    const cubeIdx = new Uint16Array([
      0,1,2,0,2,3, 4,5,6,4,6,7, 8,9,10,8,10,11, 12,13,14,12,14,15, 16,17,18,16,18,19, 20,21,22,20,22,23,
    ]);
    const totalInstances = 1 + vox.length;
    const instData = new Float32Array(totalInstances * 7);

    const voxVao = gl.createVertexArray();
    gl.bindVertexArray(voxVao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, cubeVerts, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
    const ebo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ebo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, cubeIdx, gl.STATIC_DRAW);
    const instBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, instBuf);
    gl.bufferData(gl.ARRAY_BUFFER, instData.byteLength, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(2);
    gl.vertexAttribPointer(2, 3, gl.FLOAT, false, 28, 0);
    gl.vertexAttribDivisor(2, 1);
    gl.enableVertexAttribArray(3);
    gl.vertexAttribPointer(3, 3, gl.FLOAT, false, 28, 12);
    gl.vertexAttribDivisor(3, 1);
    gl.enableVertexAttribArray(4);
    gl.vertexAttribPointer(4, 1, gl.FLOAT, false, 28, 24);
    gl.vertexAttribDivisor(4, 1);

    const quadVao = gl.createVertexArray();
    gl.bindVertexArray(quadVao);
    const quadBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quadBuf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

    const fbo = gl.createFramebuffer();
    const rtTex = gl.createTexture();
    const depthRb = gl.createRenderbuffer();
    gl.bindTexture(gl.TEXTURE_2D, rtTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, PX_SIZE, PX_SIZE, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.bindRenderbuffer(gl.RENDERBUFFER, depthRb);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, PX_SIZE, PX_SIZE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, rtTex, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depthRb);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);

    const uMVP = gl.getUniformLocation(voxProg, 'uMVP');
    const uVoxDark = gl.getUniformLocation(voxProg, 'uDark');
    const uTex = gl.getUniformLocation(postProg, 'uTex');
    const uRes = gl.getUniformLocation(postProg, 'uRes');
    const uPs = gl.getUniformLocation(postProg, 'uPs');
    const uDark = gl.getUniformLocation(postProg, 'uDark');
    const uShadowScale = gl.getUniformLocation(postProg, 'uShadowScale');
    const uShadowAlpha = gl.getUniformLocation(postProg, 'uShadowAlpha');

    const darkMedia = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-color-scheme: dark)') : null;
    const reduceMedia = typeof window.matchMedia === 'function' ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

    let voxelRaf = 0;
    let smoothPitch = 0;
    let smoothYaw = 0;
    let smoothLungeX = 0;
    let smoothLungeY = 0;
    let smoothLightBody = shouldUseLightVoxelMonolith() ? 1.0 : 0.0;

    function drawVoxelFrame(nowMs) {
      if (!hudVisible || !isCompanionAllowed()) {
        voxelRaf = 0;
        return;
      }
      const reduced = Boolean(reduceMedia && reduceMedia.matches);
      const t = reduced ? 0 : nowMs / 1000;
      const realT = nowMs / 1000;
      const targetLight = shouldUseLightVoxelMonolith() ? 1.0 : 0.0;
      smoothLightBody += (targetLight - smoothLightBody) * (reduced ? 1.0 : 0.14);
      const dark = smoothLightBody >= 0.5;

      let octSep = 0;
      let coreActive = false;
      let targetYaw = 0;
      let targetPitch = 0;
      let lungeX = 0;
      let lungeY = 0;
      let shadowBump = 0;

      const impX = choreo.dirX * 0.85;
      const impY = -choreo.dirY * 0.85;
      const impZ = 0.55;
      const impLen = Math.hypot(impX, impY, impZ);
      const ux = impX / impLen;
      const uy = impY / impLen;
      const uz = impZ / impLen;

      if (choreo.phase === 'user_speaking') {
        targetYaw = -3.5;
      }

      // Locating pre-strike M2 8-octant levitation charge
      if (choreo.locatingActive) {
        const chargeAge = Math.max(0, realT - choreo.locateAt);
        const charge = easeOutCubic(chargeAge / 0.45);
        octSep = charge * (0.082 + 0.012 * Math.sin(t * 3.0));
        coreActive = true;
        targetYaw = choreo.dirX * 15;
        targetPitch = choreo.dirY * 9;
      }

      // Click / Double-Click / Right-Click synchronized M2 magnetic slam-shut & lunge
      if (
        choreo.actionKind === 'click' ||
        choreo.actionKind === 'double_click' ||
        choreo.actionKind === 'right_click'
      ) {
        const isDouble = choreo.actionKind === 'double_click';
        const tSnap1 = choreo.snaps[0] ?? (choreo.actionStartAt + 0.2);
        const tSnap2 = choreo.snaps[1] ?? (tSnap1 + 0.13);
        const ageAfterEnd = realT - (isDouble ? tSnap2 : tSnap1);

        if (ageAfterEnd < 0.65) {
          targetYaw = choreo.dirX * 15;
          targetPitch = choreo.dirY * 9;
          if (realT < tSnap1) {
            const dur = Math.max(0.04, tSnap1 - choreo.actionStartAt);
            const p = easeOutCubic((realT - choreo.actionStartAt) / dur);
            octSep = Math.max(octSep, p * 0.088);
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
            octSep =
              mid < 0.38
                ? 0.088 * (1 - mid / 0.38)
                : 0.052 * easeOutCubic((mid - 0.38) / 0.62);
            coreActive = octSep > 0.02;
            const kick1 = Math.exp(-(realT - tSnap1) * 14);
            lungeX = choreo.dirX * kick1 * 0.08;
            lungeY = -choreo.dirY * kick1 * 0.08;
            shadowBump = kick1 * 0.6;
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

      // Directional scroll pitch/yaw nod
      for (let s = 0; s < choreo.scrollTicks.length; s++) {
        const ds = realT - choreo.scrollTicks[s];
        if (ds >= 0 && ds < 0.34) {
          const nod = Math.exp(-ds * 10) * Math.sin(ds * 22) * 10;
          targetPitch += -choreo.scrollAxisY * nod;
          targetYaw += choreo.scrollAxisX * nod;
        }
      }

      // Drag tension lean
      if (choreo.dragActive) {
        const centered = -1 + 2 * choreo.dragProgress;
        targetYaw = choreo.dragUx * centered * 13;
        targetPitch = choreo.dragUy * centered * 8;
      }

      // Keystroke vertical thud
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

      if (coreActive || octSep > 0.012) {
        const sCore = 0.34 + octSep * 1.8;
        instData[0] = 0;
        instData[1] = 0;
        instData[2] = 0;
        instData[3] = sCore;
        instData[4] = sCore;
        instData[5] = sCore;
        instData[6] = 0.76;
      } else {
        instData[0] = 0;
        instData[1] = 0;
        instData[2] = 0;
        instData[3] = 0.96;
        instData[4] = 0.96;
        instData[5] = 0.96;
        instData[6] = 0.0;
      }

      const U = choreo.phase === 'user_speaking' ? syllableEnvelope(t, 0.3) * 0.82 : 0;
      const spkAmp = choreo.phase === 'speaking' ? syllableEnvelope(t, 1.1) : 0;

      // Thinking C2 ferrofluid attractors
      const c2Ax = 0.28 * Math.cos(t * 1.5), c2Ay = 0.24 * Math.sin(t * 1.9), c2Az = 0.5;
      const c2Bx = -0.22 * Math.sin(t * 1.3), c2By = 0.5, c2Bz = 0.22 * Math.cos(t * 1.7);
      const c2Cx = 0.5, c2Cy = -0.18 * Math.cos(t * 1.6), c2Cz = 0.24 * Math.sin(t * 1.4);

      // Working razor scan indices
      const scanIdxJ = Math.floor(t * 10) % CUBE_GRID;
      const scanIdxI = Math.floor(t * 8 + 7) % CUBE_GRID;

      // M3 Screen-watch slow orbital normal
      const watchAng = t * 1.35;
      const watchTilt = 30 * DEG;
      const wnx = -Math.sin(watchAng) * Math.sin(watchTilt);
      const wny = Math.cos(watchTilt);
      const wnz = Math.cos(watchAng) * Math.sin(watchTilt);
      const sinceWatchTick = realT - choreo.watchTickAt;
      const watchGlint = sinceWatchTick >= 0 && sinceWatchTick < 0.55 ? Math.exp(-sinceWatchTick * 6.5) : 0;

      // Single M4 observation sweep age
      const obsAge = realT - choreo.observeAt;
      const dragFade =
        choreo.dragActive
          ? 1.0
          : realT - choreo.dragEndAt >= 0 && realT - choreo.dragEndAt < 0.22
            ? 1 - (realT - choreo.dragEndAt) / 0.22
            : 0;

      for (let n = 0; n < vox.length; n++) {
        const v = vox[n];
        let d = 0;
        let lum = dark ? 0.12 + v.baseL * 0.88 : v.baseL;
        let ox = 0;
        let oy = 0;
        let oz = 0;

        if (choreo.phase === 'connecting') {
          const w = Math.pow(Math.max(0, Math.sin(v.py * 8.0 - t * 6.0)), 2);
          d += w * 0.85;
          lum += w * 0.28;
        }

        if (U > 0.02) {
          let crest = 0;
          let trough = 0;
          for (let m = 0; m < DROPS.length; m++) {
            const dr = DROPS[m];
            const age = (t * dr.rate + dr.phase) % 1.0;
            const R = age * 0.78;
            const dist = Math.hypot(v.px - dr.x, v.py - dr.y, v.pz - dr.z);
            const fade = (1 - age * 0.7) * Math.min(1, age * 8.5);
            const d1 = (dist - R) / 0.04;
            const dtrough = (dist - (R - 0.075)) / 0.036;
            crest += Math.exp(-d1 * d1) * fade;
            trough += R > 0.09 ? Math.exp(-dtrough * dtrough) * 0.6 * fade : 0;
          }
          d += (crest - trough) * U * 1.48;
          if (crest > 0.06) lum = Math.min(0.9, lum + crest * U * 0.48);
        }

        if (choreo.phase === 'thinking' && !choreo.locatingActive) {
          const dA = Math.hypot(v.px - c2Ax, v.py - c2Ay, v.pz - c2Az);
          const dB = Math.hypot(v.px - c2Bx, v.py - c2By, v.pz - c2Bz);
          const dC = Math.hypot(v.px - c2Cx, v.py - c2Cy, v.pz - c2Cz);
          const blob = Math.exp(-dA * dA * 22) + Math.exp(-dB * dB * 22) + Math.exp(-dC * dC * 22);
          const minD = Math.min(dA, dB, dC);
          const ring = Math.max(0, Math.sin(minD * 28 - t * 5.5)) * Math.min(1, blob * 1.4);
          d += blob * 1.85 + ring * 0.55;
          lum = Math.min(0.88, lum + blob * 0.48 + ring * 0.18);
        }

        if (spkAmp > 0.01) {
          const nx = v.rx, ny = v.ry, nz = v.rz;
          const y32 = nx * ny * nz * 3.6;
          const y40 = (35 * Math.pow(ny, 4) - 30 * ny * ny + 3) * 0.18;
          const y22 = (nx * nx - nz * nz) * 1.35;
          const field =
            Math.sin(t * 4.8) * y22 + Math.cos(t * 3.9) * y32 + Math.sin(t * 5.7 + 1.2) * y40;
          const lobe = Math.pow(Math.max(0, field), 1.35) * spkAmp;
          const indent = Math.min(0, field) * 0.65 * spkAmp;
          d += lobe * 5.4 + indent * 2.2;
          if (field > 0.08) lum = Math.min(0.92, lum + Math.pow(lobe, 0.9) * 0.72);
        }

        if (choreo.working && choreo.phase !== 'error') {
          if (v.j === scanIdxJ || v.i === scanIdxI) {
            d += 0.65;
            lum = Math.max(lum, 0.88);
          }
        }

        if (choreo.phase === 'error') {
          if (v.sparkHash > 0.86) {
            const spike = (0.55 + 0.45 * Math.sin(t * 22 + v.sparkHash * 40)) * 5.2;
            d += spike;
            lum = spike > 3.2 ? 0.92 : 0.62;
          } else {
            d -= 0.9;
            lum *= 0.35;
          }
        }

        // M3: Low-amplitude calm orbital horizon while screen_watch is active
        if (
          choreo.watchingScreen &&
          !choreo.locatingActive &&
          U < 0.02 &&
          spkAmp < 0.02
        ) {
          const lat = v.rx * wnx + v.ry * wny + v.rz * wnz;
          const eq = Math.exp(-(lat * lat) / (0.22 * 0.22));
          d += eq * (0.92 + 0.38 * watchGlint) - (1 - eq) * 0.15;
          lum = Math.min(0.88, lum + eq * (0.22 + 0.24 * watchGlint));
        }

        // M4: Single crisp top-to-bottom tomographic scan sweep on observe
        if (obsAge >= 0 && obsAge < 0.58) {
          const sweepPos = (obsAge / 0.52) * 1.9 - 0.95;
          const proj = -v.py * 1.35 + (v.px + v.pz) * 0.25;
          const dist = sweepPos - proj;
          if (dist > -0.08 && dist < 0.36) {
            const w = dist < 0 ? Math.exp(-(dist * dist) / 0.0025) : Math.exp(-dist * 7.5);
            d += w * 2.45;
            lum = Math.min(0.92, lum + w * 0.54);
          }
        }

        // M2: 8-octant magnetic separation & click slam-shut (right-click hinges octX > 0)
        if (octSep > 0.001) {
          const sideMask = choreo.rightHinge && v.octX < 0 ? 0.22 : 1.0;
          const wob = choreo.locatingActive ? 1 + 0.10 * Math.sin(t * 3.5 + v.octIdx) : 1.0;
          const sOct = octSep * sideMask * wob;
          ox += v.octX * sOct;
          oy += v.octY * sOct;
          oz += v.octZ * sOct;
          if (v.onSeam) lum = Math.min(0.92, lum + sOct * 3.2);
        }

        // M4: Directional impact shockwave propagating from impact face -> opposite face at each click snap
        if (choreo.snaps.length > 0) {
          const projImpact = -(v.px * ux + v.py * uy + v.pz * uz);
          for (let s = 0; s < choreo.snaps.length; s++) {
            const ds = realT - choreo.snaps[s];
            if (ds >= 0 && ds < 0.44) {
              const frontPos = -0.65 + (ds / 0.34) * 1.45;
              const diff = Math.abs(projImpact - frontPos);
              const ring = Math.exp(-(diff * diff) / 0.018) * (1 - ds / 0.44);
              d += ring * 2.35;
              lum = Math.min(0.94, lum + ring * 0.60);
            }
          }
        }

        // M4: Axis-aligned 3D scroll waves locked strictly to scroll direction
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
                d += w * fade * 2.50;
                lum = Math.min(0.93, lum + w * fade * 0.55);
              }
            }
          }
        }

        // M3: Vector-locked tidal ridge tracking live drag progress p in [0, 1]
        if (dragFade > 0.01) {
          const projDrag = v.px * choreo.dragUx - v.py * choreo.dragUy;
          const ridgeCenter = -0.44 + 0.88 * choreo.dragProgress;
          const diff = projDrag - ridgeCenter;
          const ridge =
            Math.exp(-(diff * diff) / 0.026) * (v.front || v.top || v.bot ? 1.0 : 0.45);
          d += ridge * 2.70 * dragFade;
          lum = Math.min(0.93, lum + ridge * 0.54 * dragFade);
        }

        // M2: Typing octant micro-piston cadence & keystroke equatorial compression
        for (let k = 0; k < choreo.typeTaps.length; k++) {
          const dk = realT - choreo.typeTaps[k];
          if (
            dk >= 0 &&
            dk < 0.15 &&
            (v.octIdx === (k * 3 + 1) % 8 || v.octIdx === (k * 5 + 2) % 8)
          ) {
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
          d += Math.max(0, comp) * eqBulge * 2.15;
          lum = Math.min(0.93, lum + Math.max(0, comp) * eqBulge * 0.50);
        }

        v.d += (d - v.d) * 0.32;
        v.glow += (lum - v.glow) * 0.38;

        const dPos = Math.max(0, v.d);
        const activity = Math.min(1, Math.abs(v.d) * 1.5);
        const fillRatio = 1.005 * (1 - activity) + 0.95 * activity;
        const tipFactor = 1 + (v.d * VOXEL_UNIT) / v.r0;
        const centerFactor = 1 + ((v.d - dPos * 0.38) * VOXEL_UNIT) / v.r0;
        const sTan = fillRatio * Math.max(0.86, tipFactor) * VOXEL_UNIT;
        const sCol = (fillRatio * Math.max(0.86, tipFactor) + dPos * 0.78) * VOXEL_UNIT;

        const base = (1 + n) * 7;
        instData[base] = v.px * centerFactor + ox;
        instData[base + 1] = v.py * centerFactor + oy;
        instData[base + 2] = v.pz * centerFactor + oz;
        if (v.top || v.bot) {
          instData[base + 3] = sTan;
          instData[base + 4] = sCol;
          instData[base + 5] = sTan;
        } else if (v.right || v.left) {
          instData[base + 3] = sCol;
          instData[base + 4] = sTan;
          instData[base + 5] = sTan;
        } else {
          instData[base + 3] = sTan;
          instData[base + 4] = sTan;
          instData[base + 5] = sCol;
        }
        const baseRef = dark ? 0.12 + v.baseL * 0.88 : v.baseL;
        instData[base + 6] = Math.min(0.92, Math.max(0, v.glow - baseRef));
      }

      const fl = 0.5 - 0.5 * Math.cos((t * 2 * Math.PI) / 5.4);
      const floatY = (-2 + 7 * fl) / 82 + 2 / 82 + smoothLungeY;
      const [ix, iy, iz] = idlePose(t);
      const fov = 2 * Math.atan(VIEW_H / 2 / CAM_Z);
      const proj = mat4Perspective(fov, 1, 0.1, 20);
      const view = mat4EulerXYZ(-ix * DEG, iy * DEG, -iz * DEG, smoothLungeX, floatY, -CAM_Z);
      const pose = mat4EulerXYZ((22 + smoothPitch) * DEG, (30 + smoothYaw) * DEG, 0);
      const mvp = mat4Mul(proj, mat4Mul(view, pose));

      gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
      gl.viewport(0, 0, PX_SIZE, PX_SIZE);
      gl.enable(gl.DEPTH_TEST);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(voxProg);
      gl.uniformMatrix4fv(uMVP, false, mvp);
      gl.uniform1f(uVoxDark, smoothLightBody);
      gl.bindVertexArray(voxVao);
      gl.bindBuffer(gl.ARRAY_BUFFER, instBuf);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, instData);
      gl.drawElementsInstanced(gl.TRIANGLES, 36, gl.UNSIGNED_SHORT, 0, totalInstances);

      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, PX_SIZE, PX_SIZE);
      gl.disable(gl.DEPTH_TEST);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(postProg);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, rtTex);
      gl.uniform1i(uTex, 0);
      gl.uniform2f(uRes, PX_SIZE, PX_SIZE);
      gl.uniform1f(uPs, 1.0);
      gl.uniform1f(uDark, smoothLightBody);
      gl.uniform1f(uShadowScale, (1 - 0.18 * fl) * (1 + shadowBump * 0.28));
      gl.uniform1f(uShadowAlpha, 0.22 + shadowBump * 0.20);
      gl.bindVertexArray(quadVao);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

      voxelRaf = requestAnimationFrame(drawVoxelFrame);
    }

    startVoxelLoop = () => {
      if (!voxelRaf && hudVisible && isCompanionAllowed()) {
        voxelRaf = requestAnimationFrame(drawVoxelFrame);
      }
    };
  })();

  function showHudContainer(inset) {
    if (inset) {
      currentInset = {
        right: Math.max(12, Number(inset.right) || 20),
        bottom: Math.max(12, Number(inset.bottom) || 20),
      };
    }
    syncCompanionState();
    applyHudPosition();
    hudEl.classList.add('visible');
    hudVisible = true;
    startVoxelLoop();
    reportInteractiveRects();
    requestAnimationFrame(() => {
      if (hudVisible) reportInteractiveRects();
    });
  }

  function applyLocalStopVisual() {
    activeActionSeq += 1;
    clearActionTimers();
    clearTransientPointerVisuals();
    choreo.keyThudAt = performance.now() / 1000;
    choreo.working = false;
    choreo.locatingActive = false;
    hudIcon.innerHTML = ACTION_SVGS.status;
    hudTag.textContent = 'STOPPED';
    hudSummary.textContent = 'Interrupted by user';
    syncCardVisibility(true);
    if (sessionPinned) {
      scheduleQuietCardRest();
    } else {
      schedulePostActionSettle(activeSeq, activeActionSeq);
    }
  }

  // Interactive Drag-to-Reposition & Hover Micro-Controls on 3D Voxel Companion / Active HUD
  (() => {
    if (!voxelWrap || typeof voxelWrap.addEventListener !== 'function') return;
    let dragStartX = 0;
    let dragStartY = 0;
    let startRight = 20;
    let startBottom = 20;
    let pointerDown = false;
    let activePointerId = null;
    let activeDragEl = null;

    const beginDrag = (ev, handleEl) => {
      if (typeof ev.button === 'number' && ev.button !== 0) return;
      if (handleEl === hudCard && isCompanionAllowed()) return;
      if (ev.target && ev.target.closest && ev.target.closest('#hud-controls')) return;
      ev.preventDefault();
      pointerDown = true;
      isPointerCaptured = true;
      activeDragEl = handleEl;
      dragStartX = ev.clientX;
      dragStartY = ev.clientY;
      const anchor = currentHudAnchorPx();
      startRight = anchor.right;
      startBottom = anchor.bottom;
      if (
        typeof ev.pointerId === 'number' &&
        handleEl &&
        typeof handleEl.setPointerCapture === 'function'
      ) {
        activePointerId = ev.pointerId;
        try {
          handleEl.setPointerCapture(ev.pointerId);
        } catch {
          activePointerId = null;
        }
      }
      // Lock main-process setIgnoreMouseEvents(false) immediately on press before movement!
      reportInteractiveRects();
    };

    const onMove = (ev) => {
      if (!pointerDown) return;
      const dx = ev.clientX - dragStartX;
      const dy = ev.clientY - dragStartY;
      if (!isDraggingHud && Math.hypot(dx, dy) >= 3) {
        isDraggingHud = true;
        voxelWrap.classList.add('dragging');
        if (hudCard) hudCard.classList.add('dragging');
        updateDodgeClass();
      }
      if (!isDraggingHud) return;
      const vw = Math.max(240, window.innerWidth || 1440);
      const vh = Math.max(200, window.innerHeight || 900);
      const nextRight = Math.min(vw - 96, Math.max(12, startRight - dx));
      const nextBottom = Math.min(vh - 110, Math.max(12, startBottom - dy));
      customAnchor = {
        rightRatio: nextRight / vw,
        bottomRatio: nextBottom / vh,
      };
      applyHudPosition();
      reportInteractiveRects();
    };

    const onUp = (ev) => {
      if (!pointerDown && !isPointerCaptured) return;
      pointerDown = false;
      isPointerCaptured = false;
      if (
        activePointerId !== null &&
        activeDragEl &&
        typeof activeDragEl.releasePointerCapture === 'function'
      ) {
        try {
          activeDragEl.releasePointerCapture(activePointerId);
        } catch {
          // Ignore if capture was already released.
        }
      }
      activePointerId = null;
      activeDragEl = null;
      if (isDraggingHud) {
        isDraggingHud = false;
        voxelWrap.classList.remove('dragging');
        if (hudCard) hudCard.classList.remove('dragging');
        updateDodgeClass();
      }
      reportInteractiveRects();
    };

    for (const handle of [voxelWrap, hudCard]) {
      if (!handle || typeof handle.addEventListener !== 'function') continue;
      handle.addEventListener('pointerdown', (ev) => beginDrag(ev, handle));
      handle.addEventListener('mousedown', (ev) => {
        if (!pointerDown) beginDrag(ev, handle);
      });
      handle.addEventListener('lostpointercapture', onUp);
      handle.addEventListener('dblclick', (ev) => {
        if (handle === hudCard && isCompanionAllowed()) return;
        ev.preventDefault();
        customAnchor = null;
        applyHudPosition();
        reportInteractiveRects();
      });
    }

    if (typeof window.addEventListener === 'function') {
      window.addEventListener('pointermove', onMove);
      window.addEventListener('mousemove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
      window.addEventListener('mouseup', onUp);
      window.addEventListener('resize', () => {
        if (hudVisible) {
          applyHudPosition();
          reportInteractiveRects();
        }
      });
    }

    // Bind pointerdown, mousedown, and click (with gesture dedup guard) so micro-buttons
    // fire reliably on the very first press on WS_EX_NOACTIVATE / WS_EX_LAYERED windows.
    const bindInstantButton = (btn, handler) => {
      if (!btn || typeof btn.addEventListener !== 'function') return;
      let gestureActive = false;
      const releaseGestureSoon = () => {
        if (!gestureActive) return;
        setTimeout(() => {
          gestureActive = false;
        }, 0);
      };
      const onPress = (ev) => {
        if (ev && typeof ev.button === 'number' && ev.button !== 0) return;
        if (ev && typeof ev.preventDefault === 'function') ev.preventDefault();
        if (ev && typeof ev.stopPropagation === 'function') ev.stopPropagation();
        if (gestureActive) return;
        gestureActive = true;
        handler();
      };
      btn.addEventListener('pointerdown', onPress);
      btn.addEventListener('mousedown', onPress);
      btn.addEventListener('pointerup', releaseGestureSoon);
      btn.addEventListener('pointercancel', releaseGestureSoon);
      btn.addEventListener('mouseup', releaseGestureSoon);
      if (typeof window.addEventListener === 'function') {
        window.addEventListener('pointerup', releaseGestureSoon);
        window.addEventListener('pointercancel', releaseGestureSoon);
        window.addEventListener('mouseup', releaseGestureSoon);
      }
      btn.addEventListener('click', (ev) => {
        if (ev && typeof ev.button === 'number' && ev.button !== 0) return;
        if (ev && typeof ev.preventDefault === 'function') ev.preventDefault();
        if (ev && typeof ev.stopPropagation === 'function') ev.stopPropagation();
        if (gestureActive) {
          gestureActive = false;
          return;
        }
        handler();
      });
    };

    bindInstantButton(btnMute, () => {
      applyMuteVisual(!micMuted);
      if (window.suzentOverlay && typeof window.suzentOverlay.sendControl === 'function') {
        window.suzentOverlay.sendControl('toggle_mute');
      }
      reportInteractiveRects();
    });

    bindInstantButton(btnStop, () => {
      if (window.suzentOverlay && typeof window.suzentOverlay.sendControl === 'function') {
        window.suzentOverlay.sendControl('stop');
      }
      applyLocalStopVisual();
      syncCuaBusyControls();
      reportInteractiveRects();
    });

    bindInstantButton(btnHangup, () => {
      if (window.suzentOverlay && typeof window.suzentOverlay.sendControl === 'function') {
        window.suzentOverlay.sendControl('hangup');
      }
      hideAllImmediate();
    });

    bindInstantButton(btnClose, () => {
      if (window.suzentOverlay && typeof window.suzentOverlay.sendControl === 'function') {
        window.suzentOverlay.sendControl('close');
      }
      hideAllImmediate();
    });
  })();

  applyUiTheme(null);

  function dispatchCommand(cmd) {
    if (!cmd || typeof cmd !== 'object') return;
    if (cmd.type === 'theme') {
      applyUiTheme(Boolean(cmd.dark));
      return;
    }
    if (cmd.type === 'muted') {
      applyMuteVisual(Boolean(cmd.muted));
      return;
    }
    if (cmd.type === 'dodge') {
      cursorDodged = Boolean(cmd.active);
      updateDodgeClass();
      return;
    }
    if (cmd.type === 'hover') {
      const hovered = Boolean(cmd.active);
      voxelColumn.classList.toggle('hovered', hovered);
      hudEl.classList.toggle('hovered', hovered);
      return;
    }
    if (cmd.type === 'foreground') {
      appForeground = Boolean(cmd.active);
      syncCompanionState();
      if (sessionPinned) {
        if (appForeground && !hasActivePhysicalCua()) {
          hudEl.classList.remove('visible', 'dodged', 'target-dodged');
          hudVisible = false;
          reportInteractiveRects();
        } else if (!appForeground) {
          showHudContainer();
          syncCardVisibility(false);
          scheduleQuietCardRest();
        } else {
          reportInteractiveRects();
        }
      } else {
        reportInteractiveRects();
      }
      return;
    }
    if (cmd.type === 'stopped') {
      applyLocalStopVisual();
      return;
    }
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

    if (typeof cmd.themeDark === 'boolean') {
      applyUiTheme(cmd.themeDark);
    }
    if (typeof cmd.muted === 'boolean') {
      applyMuteVisual(cmd.muted);
    }
    if (Array.isArray(cmd.lumaGrid) && cmd.lumaGrid.length === LUMA_COLS * LUMA_ROWS) {
      latestLumaGrid = cmd.lumaGrid;
    }
    if (typeof cmd.sessionActive === 'boolean') {
      sessionPinned = cmd.sessionActive;
    }
    if (typeof cmd.appForeground === 'boolean') {
      appForeground = cmd.appForeground;
    }
    if (typeof cmd.watchingScreen === 'boolean') {
      choreo.watchingScreen = cmd.watchingScreen;
      hudWatchPill.classList.toggle('visible', cmd.watchingScreen);
    }
    if (typeof cmd.working === 'boolean') {
      choreo.working = cmd.working;
    }
    syncCompanionState();

    const nowSec = performance.now() / 1000;
    if (cmd.watchTick) {
      choreo.watchTickAt = nowSec;
    }

    // Handle live status / transcript / observe / locate updates
    if (cmd.kind === 'status') {
      const isCuaPhase = cmd.phase === 'observing' || cmd.phase === 'locating';
      if (cmd.phase) {
        choreo.phase = cmd.phase;
        if (cmd.phase === 'observing') {
          choreo.observeAt = nowSec;
          choreo.locatingActive = false;
        } else if (cmd.phase === 'locating') {
          activeActionSeq = currentSeq;
          if (!choreo.locatingActive) choreo.locateAt = nowSec;
          choreo.locatingActive = true;
          if (cmd.point) {
            updateTargetDir(Number(cmd.point.x), Number(cmd.point.y));
          }
          if (cmd.bounds) {
            applyTargetBounds(cmd.bounds, 'LOCATE', 'move', true);
          }
        } else if (cmd.phase !== 'acting') {
          choreo.locatingActive = false;
        }
      }
      syncCuaBusyControls();

      hudIcon.innerHTML = ACTION_SVGS.status;
      hudTag.textContent = cmd.hudTag || 'LISTENING';

      const hasAccumulatedTranscript =
        (typeof cmd.userTranscript === 'string' && cmd.userTranscript.length > 0) ||
        (typeof cmd.assistantTranscript === 'string' && cmd.assistantTranscript.length > 0);
      if (typeof cmd.userTranscript === 'string' && cmd.userTranscript.length > 0) {
        renderRichRedacted(trUserText, cmd.userTranscript);
        trUserRow.classList.add('visible');
      }
      if (typeof cmd.assistantTranscript === 'string' && cmd.assistantTranscript.length > 0) {
        renderRichRedacted(trAgentText, cmd.assistantTranscript);
        trAgentRow.classList.add('visible');
      }

      const hasNewTranscript =
        hasAccumulatedTranscript ||
        (typeof cmd.transcript === 'string' && cmd.transcript.length > 0);
      if (typeof cmd.transcript === 'string' && cmd.transcript.length > 0) {
        if (cmd.speaker === 'user') {
          renderRichRedacted(trUserText, cmd.transcript);
          trUserRow.classList.add('visible');
        } else if (cmd.speaker === 'assistant') {
          renderRichRedacted(trAgentText, cmd.transcript);
          trAgentRow.classList.add('visible');
        }
      }

      const hasNewStep = typeof cmd.step === 'string' && cmd.step.length > 0;
      if (typeof cmd.step === 'string') {
        renderRichRedacted(hudSummary, cmd.step);
      } else if (
        !choreo.locatingActive &&
        !choreo.working &&
        cmd.phase === 'listening' &&
        !transientClearTimer
      ) {
        hudSummary.textContent = '';
      }

      // When voice is active and the user is inside the Suzent window, keep state updated
      // for instant reveal on Alt-Tab, without showing a duplicate floating voice HUD.
      if (sessionPinned && appForeground && !isCuaPhase && !hasActivePhysicalCua()) {
        if (cmd.hudInset) {
          currentInset = {
            right: Math.max(12, Number(cmd.hudInset.right) || 20),
            bottom: Math.max(12, Number(cmd.hudInset.bottom) || 20),
          };
        }
        hudEl.classList.remove('visible', 'dodged', 'target-dodged');
        hudVisible = false;
        reportInteractiveRects();
        return;
      }

      showHudContainer(cmd.hudInset);

      const foregroundActivity = Boolean(
        hasNewTranscript ||
          hasNewStep ||
          choreo.phase !== 'listening' ||
          choreo.locatingActive ||
          choreo.working
      );
      syncCardVisibility(foregroundActivity);
      if (sessionPinned) {
        if (foregroundActivity) {
          scheduleQuietCardRest();
        } else if (!quietCardTimer && !hudCard.classList.contains('quiet-rest')) {
          scheduleQuietCardRest();
        }
      } else if (cmd.phase !== 'observing' && cmd.phase !== 'locating') {
        schedulePostActionSettle(currentSeq, activeActionSeq);
      }
      return;
    }

    // Physical CUA action command (click / double / right / type / key / scroll / drag / move)
    activeActionSeq = currentSeq;
    const currentActionSeq = activeActionSeq;
    clearActionTimers();
    showHudContainer(cmd.hudInset);
    choreo.locatingActive = false;
    hudEl.classList.add('cua-busy');

    hudIcon.innerHTML = ACTION_SVGS[cmd.kind] || ACTION_SVGS.click;
    const actionLabel = cmd.hudTag || cmd.badge || 'ACTION';
    hudTag.textContent = actionLabel;
    renderRichRedacted(hudSummary, cmd.hudSummary || '');
    syncCardVisibility(true);

    applyTargetBounds(cmd.bounds, actionLabel, cmd.kind, false);

    if (cmd.kind === 'scroll' && cmd.direction) {
      const dirKey = String(cmd.direction).toLowerCase();
      setChipContent(DIR_SVGS[dirKey] || DIR_SVGS.down, dirKey.toUpperCase());
    } else if (cmd.kind === 'right_click') {
      setChipContent(
        ACTION_SVGS.right_click.replace(/width="11" height="11"/, 'width="9" height="9"'),
        'RIGHT'
      );
    } else {
      cursorChip.classList.remove('visible');
    }

    // Schedule axis-aligned voxel choreography for key / scroll / type without pointer movement
    if (cmd.kind === 'key') {
      choreo.actionKind = 'key';
      choreo.keyThudAt = nowSec;
    } else if (cmd.kind === 'scroll') {
      choreo.actionKind = 'scroll';
      const dir = String(cmd.direction || 'down').toLowerCase();
      choreo.scrollAxisX = dir === 'right' ? 1 : dir === 'left' ? -1 : 0;
      choreo.scrollAxisY = dir === 'up' ? 1 : dir === 'down' ? -1 : 0;
      const waves = Math.min(4, Math.max(1, Number(cmd.count) || 2));
      choreo.scrollTicks = [];
      for (let i = 0; i < waves; i++) {
        choreo.scrollTicks.push(nowSec + i * 0.16);
      }
    }

    if (!cmd.point) {
      if (cmd.kind === 'type') {
        choreo.actionKind = 'type';
        const taps = Math.min(8, Math.max(2, (cmd.hudSummary || '').length >> 1));
        choreo.typeTaps = [];
        for (let i = 0; i < taps; i++) choreo.typeTaps.push(nowSec + i * 0.075);
      }
      dragSvg.classList.remove('visible');
      schedulePostActionSettle(currentSeq, currentActionSeq);
      return;
    }

    const destX = Number(cmd.point.x);
    const destY = Number(cmd.point.y);
    updateTargetDir(destX, destY);
    targetDodged = pointOverlapsHud(destX, destY);
    updateDodgeClass();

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

    // Bind voxel strike / drag / type timeline to exact pointer travelMs!
    const arrivalSec = nowSec + travelMs / 1000;
    if (
      cmd.kind === 'click' ||
      cmd.kind === 'double_click' ||
      cmd.kind === 'right_click'
    ) {
      choreo.actionKind = cmd.kind;
      choreo.actionStartAt = nowSec;
      choreo.rightHinge = cmd.kind === 'right_click';
      choreo.snaps =
        cmd.kind === 'double_click' ? [arrivalSec, arrivalSec + 0.13] : [arrivalSec];
    } else if (cmd.kind === 'type') {
      choreo.actionKind = 'click';
      choreo.actionStartAt = nowSec;
      choreo.rightHinge = false;
      choreo.snaps = [arrivalSec];
      const taps = Math.min(8, Math.max(3, (cmd.hudSummary || '').length >> 1));
      choreo.typeTaps = [];
      for (let i = 0; i < taps; i++) {
        choreo.typeTaps.push(arrivalSec + 0.09 + i * 0.075);
      }
    }

    cursorEl.classList.remove('pressed');
    cursorEl.classList.add('visible');
    cursorVisible = true;
    setCursorPos(startX, startY);

    const isDrag = cmd.kind === 'drag' && cmd.fromPoint;
    if (isDrag) {
      const ddx = destX - startX;
      const ddy = destY - startY;
      const dlen = Math.max(1, Math.hypot(ddx, ddy));
      choreo.actionKind = 'drag';
      choreo.dragActive = true;
      choreo.dragProgress = 0;
      choreo.dragUx = ddx / dlen;
      choreo.dragUy = ddy / dlen;
      cursorEl.classList.add('pressed');
      updateDragLine(startX, startY, startX, startY);
      dragSvg.classList.add('visible');
    } else {
      choreo.dragActive = false;
      dragSvg.classList.remove('visible');
    }

    const finishArrival = () => {
      setCursorPos(destX, destY);
      if (isDrag) {
        choreo.dragProgress = 1;
        choreo.dragActive = false;
        choreo.dragEndAt = performance.now() / 1000;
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
      schedulePostActionSettle(currentSeq, currentActionSeq);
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
        choreo.dragProgress = eased;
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
