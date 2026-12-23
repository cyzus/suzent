import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import { AgentBrowserLink, tokenFile } from '../src/agentBrowserLink';
import {
  formatHudSummary,
  isPointInsideHudRegion,
  isVoxelCompanionAllowed,
  parseOverlayEvent,
  pointToDip,
  rectToDip,
  resolveOverlayCommand,
  sanitizeTypedPreview,
  shouldAcceptIdle,
  type DisplayMetrics,
} from '../src/desktopOverlayModel';
import { buildOverlayHtml, OVERLAY_CSP } from '../src/desktopOverlayPage';

test('parseOverlayEvent validates payloads, computes bounds centers, and rejects sentinels', () => {
  assert.equal(parseOverlayEvent(null), null);
  assert.equal(parseOverlayEvent({ kind: 'explode' }), null);

  const click = parseOverlayEvent({
    kind: 'click',
    bounds: { x: 200, y: 100, width: 120, height: 40 },
    label: '  Save\nChanges  ',
    count: 2,
  });
  assert.ok(click);
  assert.equal(click.kind, 'double_click');
  assert.equal(click.x, 260);
  assert.equal(click.y, 120);
  assert.equal(click.label, 'Save Changes');

  const rightClick = parseOverlayEvent({
    kind: 'click',
    x: 400,
    y: 300,
    button: 'right',
  });
  assert.ok(rightClick);
  assert.equal(rightClick.kind, 'right_click');

  // Windows minimized windows report -32000,-32000; those off-desktop bounds are dropped.
  const minimized = parseOverlayEvent({
    kind: 'click',
    bounds: { x: -32000, y: -32000, width: 314, height: 50 },
    label: 'Minimized Window',
  });
  assert.ok(minimized);
  assert.equal(minimized.bounds, undefined);
  assert.equal(minimized.x, undefined);
});

test('credential and secret inputs are redacted from overlay events and HUD summaries', () => {
  assert.deepEqual(sanitizeTypedPreview('hunter2', { labelHint: 'Password input' }), {
    preview: '[REDACTED]',
    redacted: true,
  });
  assert.deepEqual(sanitizeTypedPreview('123456', { labelHint: '登录密码' }), {
    preview: '[REDACTED]',
    redacted: true,
  });
  assert.deepEqual(sanitizeTypedPreview('sk-proj-1234567890abcdefghijklmno'), {
    preview: '[REDACTED]',
    redacted: true,
  });
  assert.deepEqual(sanitizeTypedPreview('Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9'), {
    preview: '[REDACTED]',
    redacted: true,
  });

  const secretEvent = parseOverlayEvent({
    kind: 'type',
    label: '@e4 API Token',
    text: 'my-super-secret',
  });
  assert.ok(secretEvent);
  assert.equal(secretEvent.redacted, true);
  assert.equal(secretEvent.text, '[REDACTED]');
  assert.equal(formatHudSummary(secretEvent), '@e4 API Token · [REDACTED]');

  const normalEvent = parseOverlayEvent({
    kind: 'type',
    label: '@e2 Search',
    text: 'suzent desktop overlay',
  });
  assert.ok(normalEvent);
  assert.equal(normalEvent.redacted, undefined);
  assert.equal(formatHudSummary(normalEvent), '@e2 Search · "suzent desktop overlay"');
});

test('Windows High-DPI physical coordinates convert cleanly to DIP and position HUD above taskbar', () => {
  // 2880x1800 physical monitor @ 200% scaling => 1440x900 DIP, 48px DIP taskbar at bottom
  const primary: DisplayMetrics = {
    id: 1,
    bounds: { x: 0, y: 0, width: 1440, height: 900 },
    workArea: { x: 0, y: 0, width: 1440, height: 852 },
    scaleFactor: 2,
  };
  const event = parseOverlayEvent({
    kind: 'click',
    bounds: { x: 510, y: 1704, width: 90, height: 96 },
    label: '@e1 Start',
  });
  assert.ok(event);

  const resolved = resolveOverlayCommand(event, [primary], primary, 'win32');
  assert.ok(resolved);
  assert.deepEqual(resolved.viewport, { x: 0, y: 0, width: 1440, height: 900 });
  assert.deepEqual(resolved.bounds, { x: 255, y: 852, width: 45, height: 48 });
  assert.deepEqual(resolved.point, { x: 277.5, y: 876 });
  // 900 - 852 = 48px taskbar + 20px margin = 68px bottom inset
  assert.deepEqual(resolved.hudInset, { right: 20, bottom: 68 });
  assert.equal(resolved.badge, 'CLICK');
  assert.equal(resolved.pulseCount, 1);
});

test('macOS Retina logical DIP coordinates are not double-scaled', () => {
  const macDisplay: DisplayMetrics = {
    id: 1,
    bounds: { x: 0, y: 0, width: 1512, height: 982 },
    workArea: { x: 0, y: 38, width: 1512, height: 880 },
    scaleFactor: 2,
  };
  const pt = pointToDip({ x: 400, y: 300 }, [macDisplay], 'darwin');
  assert.deepEqual(pt, { x: 400, y: 300 });
  const rect = rectToDip({ x: 100, y: 200, width: 80, height: 32 }, [macDisplay], 'darwin');
  assert.deepEqual(rect, { x: 100, y: 200, width: 80, height: 32 });
});

test('multi-monitor negative coordinates and mixed-DPI Windows displays map accurately', () => {
  const leftMonitor: DisplayMetrics = {
    id: 'left',
    bounds: { x: -1920, y: 0, width: 1920, height: 1080 },
    workArea: { x: -1920, y: 0, width: 1920, height: 1040 },
    scaleFactor: 1,
  };
  const rightMonitor: DisplayMetrics = {
    id: 'right',
    bounds: { x: 0, y: 0, width: 1920, height: 1080 },
    workArea: { x: 0, y: 0, width: 1920, height: 1040 },
    scaleFactor: 1,
  };

  // Uniform DPI spans both monitors so cursor travel across monitors is seamless.
  const uniformEvent = parseOverlayEvent({
    kind: 'move',
    x: -960,
    y: 540,
  });
  assert.ok(uniformEvent);
  const uniformResolved = resolveOverlayCommand(
    uniformEvent,
    [leftMonitor, rightMonitor],
    rightMonitor,
    'win32'
  );
  assert.ok(uniformResolved);
  assert.deepEqual(uniformResolved.viewport, { x: -1920, y: 0, width: 3840, height: 1080 });
  assert.deepEqual(uniformResolved.point, { x: 960, y: 540 });

  // Mixed-DPI on Windows snaps viewport to active target monitor to prevent Chromium DPI shift.
  const hiDpiRight: DisplayMetrics = {
    id: 'hidpi',
    bounds: { x: 0, y: 0, width: 1440, height: 900 },
    workArea: { x: 0, y: 0, width: 1440, height: 860 },
    scaleFactor: 2,
  };
  const mixedEvent = parseOverlayEvent({
    kind: 'double_click',
    x: 1440,
    y: 900,
  });
  assert.ok(mixedEvent);
  const mixedResolved = resolveOverlayCommand(
    mixedEvent,
    [leftMonitor, hiDpiRight],
    hiDpiRight,
    'win32'
  );
  assert.ok(mixedResolved);
  assert.deepEqual(mixedResolved.viewport, { x: 0, y: 0, width: 1440, height: 900 });
  assert.deepEqual(mixedResolved.point, { x: 720, y: 450 });
  assert.equal(mixedResolved.pulseCount, 2);
});

test('overlay renderer HTML follows Suzent calm B&W design standard with linear SVGs and zero emoji', () => {
  assert.match(OVERLAY_CSP, /connect-src 'none'/);
  const html = buildOverlayHtml();
  assert.match(html, /id="target-box"/);
  assert.match(html, /id="cursor"/);
  assert.match(html, /id="hud"/);
  assert.match(html, /id="voxel-canvas"/);
  assert.match(html, /id="hud-transcript"/);
  assert.match(html, /sz-ripple/);
  assert.match(html, /<svg /);
  // Restrained neutral B&W palette: no glaring yellow borders/fills, no gradients, no emoji/dingbats
  assert.doesNotMatch(html, /#FFE666/i);
  assert.doesNotMatch(html, /linear-gradient|radial-gradient/i);
  assert.doesNotMatch(html, /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}▲▼◀▶•]/u);
});

test('status events carry live voice transcripts, locating phases, redaction, and HUD dodge geometry', () => {
  const primary: DisplayMetrics = {
    id: 1,
    bounds: { x: 0, y: 0, width: 1440, height: 900 },
    workArea: { x: 0, y: 0, width: 1440, height: 852 },
    scaleFactor: 2,
  };

  const voiceStatus = parseOverlayEvent({
    kind: 'status',
    phase: 'speaking',
    sessionActive: true,
    watchingScreen: true,
    watchTick: true,
    speaker: 'assistant',
    transcript: '  正在为你播放第二首《晴天》  ',
    transcriptFinal: true,
    step: 'double @"02 晴天"',
  });
  assert.ok(voiceStatus);
  assert.equal(voiceStatus.kind, 'status');
  assert.equal(voiceStatus.phase, 'speaking');
  assert.equal(voiceStatus.sessionActive, true);
  assert.equal(voiceStatus.watchingScreen, true);
  assert.equal(voiceStatus.watchTick, true);
  assert.equal(voiceStatus.speaker, 'assistant');
  assert.equal(voiceStatus.transcript, '正在为你播放第二首《晴天》');

  const resolved = resolveOverlayCommand(voiceStatus, [primary], primary, 'win32');
  assert.ok(resolved);
  assert.equal(resolved.badge, 'STATUS');
  assert.equal(resolved.hudTag, 'SPEAKING');
  assert.equal(resolved.hudSummary, 'double @"02 晴天"');
  assert.equal(resolved.sessionActive, true);
  assert.equal(resolved.watchingScreen, true);
  assert.equal(resolved.watchTick, true);

  // Secret tokens spoken or displayed in step must be redacted automatically
  const secretTranscript = parseOverlayEvent({
    kind: 'status',
    phase: 'user_speaking',
    speaker: 'user',
    transcript: 'My key is sk-proj-1234567890abcdefghijklmno',
    step: 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9',
  });
  assert.ok(secretTranscript);
  assert.equal(secretTranscript.transcript, '[REDACTED]');
  assert.equal(secretTranscript.step, '[REDACTED]');

  // Cursor dodge region sits in bottom-right above taskbar inset
  assert.equal(
    isPointInsideHudRegion({ x: 1380, y: 810 }, resolved.viewport, resolved.hudInset),
    true
  );
  assert.equal(
    isPointInsideHudRegion({ x: 200, y: 200 }, resolved.viewport, resolved.hudInset),
    false
  );

  // Mixed-DPI secondary monitor preservation for positionless voice status events
  const secondary: DisplayMetrics = {
    id: 2,
    bounds: { x: 1440, y: 0, width: 1920, height: 1080 },
    workArea: { x: 1440, y: 0, width: 1920, height: 1040 },
    scaleFactor: 1,
  };
  const clickOnSecondary = parseOverlayEvent({
    kind: 'click',
    space: 'dip',
    x: 2000,
    y: 400,
  })!;
  const resolvedSecondary = resolveOverlayCommand(
    clickOnSecondary,
    [primary, secondary],
    primary,
    'win32'
  )!;
  assert.equal(resolvedSecondary.displayId, 2);
  assert.deepEqual(resolvedSecondary.viewport, secondary.bounds);

  const followUpStatus = resolveOverlayCommand(
    voiceStatus,
    [primary, secondary],
    primary,
    'win32',
    undefined,
    secondary
  )!;
  assert.equal(followUpStatus.displayId, 2);
  assert.deepEqual(followUpStatus.viewport, secondary.bounds);
});

test('pinned voice status events preserve 2.4s action pointer cleanup and background watch ticks do not wake resting captions', () => {
  const vm = require('node:vm') as typeof import('node:vm');
  const html = buildOverlayHtml();
  const scriptMatch = html.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(scriptMatch);

  class FakeClassList {
    private set = new Set<string>();
    constructor(initial: string[] = []) {
      for (const c of initial) this.set.add(c);
    }
    add(...names: string[]) {
      for (const n of names) this.set.add(n);
    }
    remove(...names: string[]) {
      for (const n of names) this.set.delete(n);
    }
    toggle(name: string, force?: boolean) {
      const next = force === undefined ? !this.set.has(name) : Boolean(force);
      if (next) this.set.add(name);
      else this.set.delete(name);
      return next;
    }
    contains(name: string) {
      return this.set.has(name);
    }
  }

  class FakeEl {
    id: string;
    classList: FakeClassList;
    style: Record<string, string> = {};
    children: FakeEl[] = [];
    parentNode: FakeEl | null = null;
    listeners = new Map<string, Array<(ev: any) => void>>();
    private _text = '';
    private _html = '';
    width = 0;
    height = 0;
    constructor(id = '', initialClasses: string[] = []) {
      this.id = id;
      this.classList = new FakeClassList(initialClasses);
    }
    addEventListener(type: string, fn: (ev: any) => void) {
      const list = this.listeners.get(type) ?? [];
      list.push(fn);
      this.listeners.set(type, list);
    }
    emit(type: string, ev: Record<string, unknown> = {}) {
      for (const fn of this.listeners.get(type) ?? []) {
        fn({
          button: 0,
          preventDefault() {},
          stopPropagation() {},
          ...ev,
        });
      }
    }
    get textContent() {
      return this._text;
    }
    set textContent(v: string) {
      this._text = String(v ?? '');
      if (this._text === '') this.children = [];
    }
    get innerHTML() {
      return this._html;
    }
    set innerHTML(v: string) {
      this._html = String(v ?? '');
    }
    appendChild(child: FakeEl) {
      child.parentNode = this;
      this.children.push(child);
      return child;
    }
    removeChild(child: FakeEl) {
      this.children = this.children.filter((c) => c !== child);
      child.parentNode = null;
    }
    setAttribute() {}
    getContext() {
      return null;
    }
  }

  const elements = new Map<string, FakeEl>();
  for (const id of [
    'target-box',
    'target-badge-icon',
    'target-badge-text',
    'ripple-layer',
    'cursor',
    'cursor-chip',
    'hud',
    'hud-card',
    'hud-icon',
    'hud-tag',
    'hud-watch-pill',
    'hud-transcript',
    'tr-user-row',
    'tr-user-text',
    'tr-agent-row',
    'tr-agent-text',
    'hud-summary',
    'drag-svg',
    'drag-line-bg',
    'drag-line-fg',
    'drag-origin',
    'voxel-canvas',
    'voxel-fallback',
    'voxel-column',
    'voxel-wrap',
    'hud-controls',
    'mute-pill',
    'mute-slash',
    'btn-mute',
    'btn-stop',
    'btn-hangup',
    'btn-close',
  ]) {
    elements.set(id, new FakeEl(id, id === 'hud-card' ? ['quiet-rest'] : []));
  }

  let nowMs = 1000;
  let nextTimerId = 1;
  const timers = new Map<number, { due: number; fn: () => void }>();
  const advanceMs = (delta: number) => {
    const target = nowMs + delta;
    while (true) {
      let earliestId = 0;
      let earliestDue = Infinity;
      for (const [id, entry] of timers) {
        if (entry.due <= target && entry.due < earliestDue) {
          earliestDue = entry.due;
          earliestId = id;
        }
      }
      if (!earliestId) break;
      nowMs = earliestDue;
      const entry = timers.get(earliestId)!;
      timers.delete(earliestId);
      entry.fn();
    }
    nowMs = target;
  };

  const controlsSent: string[] = [];
  const winListeners = new Map<string, Array<(ev: any) => void>>();
  const interactiveReports: Array<Record<string, unknown>> = [];
  const win: Record<string, any> = {
    innerWidth: 1440,
    innerHeight: 900,
    addEventListener(type: string, fn: (ev: any) => void) {
      const list = winListeners.get(type) ?? [];
      list.push(fn);
      winListeners.set(type, list);
    },
    emit(type: string, ev: Record<string, unknown> = {}) {
      for (const fn of winListeners.get(type) ?? []) fn(ev);
    },
    suzentOverlay: {
      onCommand() {},
      notifyIdle() {},
      sendControl(action: string) {
        controlsSent.push(action);
      },
      reportInteractiveState(state: Record<string, unknown>) {
        interactiveReports.push(state);
      },
    },
  };
  const ctx = vm.createContext({
    window: win,
    performance: { now: () => nowMs },
    document: {
      getElementById: (id: string) => elements.get(id) ?? new FakeEl(id),
      createElement: (tag: string) => new FakeEl(tag),
    },
    setTimeout: (fn: () => void, ms = 0) => {
      const id = nextTimerId++;
      timers.set(id, { due: nowMs + Math.max(0, Number(ms) || 0), fn });
      return id;
    },
    clearTimeout: (id: number) => {
      timers.delete(id);
    },
    requestAnimationFrame: (fn: (t: number) => void) => {
      const id = nextTimerId++;
      timers.set(id, { due: nowMs + 16, fn: () => fn(nowMs) });
      return id;
    },
    cancelAnimationFrame: (id: number) => {
      timers.delete(id);
    },
  });
  vm.runInContext(scriptMatch[1], ctx);
  const dispatch = win.__suzentOverlayDispatch as (cmd: Record<string, unknown>) => void;
  assert.equal(typeof dispatch, 'function');

  // 1. Start pinned voice session in listening with spoken caption, wait 3.5s (100ms before rest)
  dispatch({
    seq: 1,
    type: 'action',
    kind: 'status',
    phase: 'listening',
    sessionActive: true,
    watchingScreen: true,
    hudTag: 'LISTENING',
    hudInset: { right: 20, bottom: 20 },
    speaker: 'user',
    transcript: '双击晴天',
  });
  assert.equal(elements.get('hud-card')!.classList.contains('quiet-rest'), false);
  advanceMs(3500);

  // 2. Dispatch CUA click action with bounds -> must cancel inherited 100ms rest deadline!
  dispatch({
    seq: 2,
    type: 'action',
    kind: 'click',
    point: { x: 400, y: 300 },
    bounds: { x: 360, y: 284, width: 80, height: 32 },
    durationMs: 0,
    badge: 'CLICK',
    hudTag: 'CLICK',
    hudSummary: '02 晴天',
    hudInset: { right: 20, bottom: 20 },
    pulseCount: 1,
  });
  assert.equal(elements.get('cursor')!.classList.contains('visible'), true);
  assert.equal(elements.get('target-box')!.classList.contains('visible'), true);

  // 3. 300ms later (well past inherited 100ms deadline, well before 2.4s), card is still readable!
  advanceMs(300);
  assert.equal(elements.get('hud-card')!.classList.contains('quiet-rest'), false);
  dispatch({
    seq: 3,
    type: 'action',
    kind: 'status',
    phase: 'speaking',
    sessionActive: true,
    watchingScreen: true,
    hudTag: 'SPEAKING',
    hudInset: { right: 20, bottom: 20 },
    speaker: 'assistant',
    transcript: '好的，已播放晴天',
  });
  advanceMs(400);
  dispatch({
    seq: 4,
    type: 'action',
    kind: 'status',
    phase: 'listening',
    sessionActive: true,
    watchingScreen: true,
    hudTag: 'LISTENING',
    hudInset: { right: 20, bottom: 20 },
  });

  // After 2.4s total from click, cursor & target-box MUST have cleaned up despite seq 3 & 4!
  advanceMs(1800);
  assert.equal(elements.get('cursor')!.classList.contains('visible'), false);
  assert.equal(elements.get('target-box')!.classList.contains('visible'), false);
  assert.equal(elements.get('hud')!.classList.contains('visible'), true);

  // 4. Advance past 3.6s quiet-rest deadline -> caption card rests cleanly
  advanceMs(3700);
  assert.equal(elements.get('hud-card')!.classList.contains('quiet-rest'), true);

  // 5. Background 1fps watchTick and silent listening heartbeat MUST NOT wake the resting caption card!
  dispatch({
    seq: 5,
    type: 'action',
    kind: 'status',
    phase: 'listening',
    sessionActive: true,
    watchingScreen: true,
    watchTick: true,
    hudTag: 'WATCHING SCREEN',
    hudInset: { right: 20, bottom: 20 },
  });
  assert.equal(elements.get('hud-card')!.classList.contains('quiet-rest'), true);

  // 6. Dragging #voxel-wrap to the left half of the screen flips #hud to .left-docked and persists across status ticks
  dispatch({ type: 'hover', active: true });
  assert.equal(elements.get('voxel-column')!.classList.contains('hovered'), true);

  elements.get('voxel-wrap')!.emit('mousedown', { clientX: 1380, clientY: 840 });
  win.emit('mousemove', { clientX: 180, clientY: 160 });
  win.emit('mouseup', {});
  assert.equal(elements.get('hud')!.classList.contains('left-docked'), true);

  // Subsequent status frame keeps the user's dragged left-docked anchor
  dispatch({
    seq: 6,
    type: 'action',
    kind: 'status',
    phase: 'speaking',
    sessionActive: true,
    hudTag: 'SPEAKING',
    hudInset: { right: 20, bottom: 20 },
    speaker: 'assistant',
    transcript: '仍在左侧位置',
  });
  assert.equal(elements.get('hud')!.classList.contains('left-docked'), true);
  assert.equal(elements.get('hud-card')!.classList.contains('quiet-rest'), false);

  // Double-click #voxel-wrap resets position back to default right-docked corner
  elements.get('voxel-wrap')!.emit('dblclick');
  assert.equal(elements.get('hud')!.classList.contains('left-docked'), false);
  assert.equal(elements.get('hud')!.style.right, '20px');

  // 7. Interactive micro-buttons: Mute toggle (with corner pill), Stop, Hang up, and Close
  assert.equal(elements.get('btn-mute')!.classList.contains('active-mute'), false);
  assert.equal(elements.get('mute-pill')!.classList.contains('visible'), false);
  elements.get('btn-mute')!.emit('click');
  assert.equal(elements.get('btn-mute')!.classList.contains('active-mute'), true);
  assert.equal(elements.get('mute-pill')!.classList.contains('visible'), true);
  assert.deepEqual(controlsSent, ['toggle_mute']);

  // Server-pushed mute state syncs overlay visual cleanly too
  dispatch({ type: 'muted', muted: false });
  assert.equal(elements.get('btn-mute')!.classList.contains('active-mute'), false);
  assert.equal(elements.get('mute-pill')!.classList.contains('visible'), false);

  // Busy CUA state dynamically exposes Stop button in voice mode via `cua-busy` class
  assert.equal(elements.get('hud')!.classList.contains('cua-busy'), false);
  dispatch({
    seq: 61,
    kind: 'status',
    phase: 'acting',
    working: true,
    sessionActive: true,
    hudTag: 'ACTING',
    hudInset: { right: 20, bottom: 20 },
  });
  assert.equal(elements.get('hud')!.classList.contains('cua-busy'), true);

  elements.get('btn-stop')!.emit('click');
  assert.deepEqual(controlsSent, ['toggle_mute', 'stop']);
  assert.equal(elements.get('hud-tag')!.textContent, 'STOPPED');

  elements.get('btn-hangup')!.emit('click');
  assert.deepEqual(controlsSent, ['toggle_mute', 'stop', 'hangup']);
  assert.equal(elements.get('hud')!.classList.contains('visible'), false);

  // 8. Standalone CUA action without voice hides 3D voxel companion while keeping cursor, target box, and HUD summary
  dispatch({
    seq: 7,
    type: 'action',
    kind: 'click',
    sessionActive: false,
    appForeground: true,
    point: { x: 520, y: 340 },
    bounds: { x: 480, y: 320, width: 80, height: 40 },
    durationMs: 0,
    badge: 'CLICK',
    hudTag: 'CLICK',
    hudSummary: '@e4 Submit',
    hudInset: { right: 20, bottom: 20 },
    pulseCount: 1,
  });
  assert.equal(elements.get('hud')!.classList.contains('no-companion'), true);
  assert.equal(elements.get('hud')!.classList.contains('visible'), true);
  assert.equal(elements.get('cursor')!.classList.contains('visible'), true);
  assert.equal(elements.get('target-box')!.classList.contains('visible'), true);
  advanceMs(2500);
  assert.equal(elements.get('hud')!.classList.contains('visible'), false);

  // 9. Voice active WHILE Suzent window is in foreground suppresses duplicate floating voice companion/HUD,
  //    then immediately surfaces 3D voxel companion on Alt-Tab out (foreground: false) and hides on return!
  assert.equal(isVoxelCompanionAllowed(false, false), false);
  assert.equal(isVoxelCompanionAllowed(false, true), false);
  assert.equal(isVoxelCompanionAllowed(true, true), false);
  assert.equal(isVoxelCompanionAllowed(true, false), true);

  dispatch({
    seq: 8,
    type: 'action',
    kind: 'status',
    phase: 'listening',
    sessionActive: true,
    appForeground: true,
    hudTag: 'LISTENING',
    hudInset: { right: 20, bottom: 20 },
    speaker: 'user',
    transcript: '在应用内说话不重复浮窗',
  });
  assert.equal(elements.get('hud')!.classList.contains('visible'), false);
  assert.equal(elements.get('hud')!.classList.contains('no-companion'), true);

  // User switches out of Suzent window -> 3D voxel companion & accumulated dual-speaker HUD appear immediately
  dispatch({
    seq: 9,
    type: 'action',
    kind: 'status',
    phase: 'listening',
    sessionActive: true,
    appForeground: false,
    hudTag: 'LISTENING',
    hudInset: { right: 20, bottom: 20 },
    userTranscript: '帮我查一下后台日志',
    assistantTranscript: '正在为你查看日志',
  });
  assert.equal(elements.get('hud')!.classList.contains('visible'), true);
  assert.equal(elements.get('hud')!.classList.contains('no-companion'), false);
  assert.equal(elements.get('tr-user-text')!.textContent, '帮我查一下后台日志');
  assert.equal(elements.get('tr-agent-text')!.textContent, '正在为你查看日志');

  // User focuses Suzent window again -> 3D voxel companion & voice HUD hide immediately
  dispatch({ type: 'foreground', active: true });
  assert.equal(elements.get('hud')!.classList.contains('visible'), false);
  assert.equal(elements.get('hud')!.classList.contains('no-companion'), true);

  // 10. Pointer capture & instant pointerdown micro-controls on WS_EX_NOACTIVATE windows:
  //     pointerdown locks `dragging: true` immediately before pointermove, and pointerdown+click on
  //     a micro-button fires at once without double-dispatching!
  dispatch({ type: 'foreground', active: false });
  assert.equal(elements.get('hud')!.classList.contains('visible'), true);
  interactiveReports.length = 0;
  let capturedPtr: number | null = null;
  (elements.get('voxel-wrap') as any).setPointerCapture = (pid: number) => {
    capturedPtr = pid;
  };
  elements.get('voxel-wrap')!.emit('pointerdown', { button: 0, pointerId: 7, clientX: 1380, clientY: 840 });
  assert.equal(capturedPtr, 7);
  assert.equal(interactiveReports.at(-1)?.dragging, true);
  win.emit('pointermove', { clientX: 300, clientY: 300 });
  assert.equal(elements.get('hud')!.classList.contains('left-docked'), true);
  win.emit('pointerup', { pointerId: 7 });
  assert.equal(interactiveReports.at(-1)?.dragging, false);

  // Hiding the native overlay can swallow pointerup before the next reveal.
  const handle = elements.get('voxel-wrap')!;
  handle.emit('pointerdown', { button: 0, pointerId: 8, clientX: 300, clientY: 300 });
  win.emit('pointermove', { clientX: 400, clientY: 350 });
  dispatch({ type: 'foreground', active: true });
  dispatch({ type: 'foreground', active: false });
  assert.equal(interactiveReports.at(-1)?.dragging, false);
  assert.equal(handle.classList.contains('dragging'), false);
  win.emit('pointermove', { clientX: 1380, clientY: 840 });
  assert.equal(elements.get('hud')!.classList.contains('left-docked'), true);
  handle.emit('pointerdown', { button: 0, pointerId: 9, clientX: 400, clientY: 350 });
  win.emit('pointermove', { clientX: 1380, clientY: 840 });
  assert.equal(elements.get('hud')!.classList.contains('left-docked'), false);
  win.emit('pointerup', { pointerId: 9 });

  controlsSent.length = 0;
  elements.get('btn-stop')!.emit('pointerdown', { button: 0 });
  elements.get('btn-stop')!.emit('mousedown', { button: 0 });
  // Even after a 450ms button hold before release, trailing click is suppressed for the same gesture
  advanceMs(450);
  elements.get('btn-stop')!.emit('pointerup', { button: 0 });
  elements.get('btn-stop')!.emit('mouseup', { button: 0 });
  elements.get('btn-stop')!.emit('click', { button: 0 });
  advanceMs(10);
  assert.deepEqual(controlsSent, ['stop']);

  // mousedown-only delivery on WS_EX_NOACTIVATE layered windows also fires btn-mute & btn-hangup once
  elements.get('btn-mute')!.emit('mousedown', { button: 0 });
  elements.get('btn-mute')!.emit('mouseup', { button: 0 });
  elements.get('btn-mute')!.emit('click', { button: 0 });
  advanceMs(10);
  elements.get('btn-hangup')!.emit('pointerdown', { button: 0 });
  advanceMs(10);
  assert.deepEqual(controlsSent, ['stop', 'toggle_mute', 'hangup']);
  assert.doesNotMatch(html, /#hud-controls\s*\{[^}]*pointer-events:\s*none/);
});

test('shouldAcceptIdle rejects stale or untyped idle notifications', () => {
  assert.equal(shouldAcceptIdle(3, 3), true);
  assert.equal(shouldAcceptIdle(2, 3), false);
  assert.equal(shouldAcceptIdle(undefined, 3), false);
  assert.equal(shouldAcceptIdle(0, 0), false);
  assert.equal(shouldAcceptIdle('3', 3), false);
});

test('sampleBackdropLuma and resolveLightVoxelPolarity adapt 3D monolith contrast with hysteresis', () => {
  const {
    LUMA_GRID_CELLS,
    parseOverlayEvent,
    resolveLightVoxelPolarity,
    sampleBackdropLuma,
  } = require('../src/desktopOverlayModel') as typeof import('../src/desktopOverlayModel');

  // Left half dark (20), right half bright (235)
  const splitGrid = Array.from({ length: LUMA_GRID_CELLS }, (_, idx) => (idx % 12 < 6 ? 20 : 235));
  const parsed = parseOverlayEvent({
    kind: 'status',
    phase: 'listening',
    muted: true,
    lumaGrid: splitGrid,
  });
  assert.equal(parsed?.muted, true);
  assert.equal(parsed?.lumaGrid?.length, LUMA_GRID_CELLS);

  const leftLuma = sampleBackdropLuma(splitGrid, 0.08, 0.85);
  const rightLuma = sampleBackdropLuma(splitGrid, 0.92, 0.85);
  assert.equal(leftLuma, 20);
  assert.equal(rightLuma, 235);

  // Dark backdrop (<112) -> Light Porcelain monolith (true), even if UI theme is light!
  assert.equal(resolveLightVoxelPolarity(false, leftLuma, null), true);
  // Bright backdrop (>144) -> Dark Obsidian monolith (false), even if UI theme is dark!
  assert.equal(resolveLightVoxelPolarity(true, rightLuma, null), false);
  // Mid-tone backdrop (128) preserves previous polarity (hysteresis prevents flicker)
  assert.equal(resolveLightVoxelPolarity(false, 128, true), true);
  assert.equal(resolveLightVoxelPolarity(true, 128, false), false);
  // No screen capture -> follows UI themeDark
  assert.equal(resolveLightVoxelPolarity(true, null, null), true);
  assert.equal(resolveLightVoxelPolarity(false, null, null), false);
});

test('AgentBrowserLink delivers overlay frames out-of-band only after authentication', async () => {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'overlay-link-'));
  fs.mkdirSync(path.join(dataDir, 'runtime'));
  fs.writeFileSync(tokenFile(dataDir, 4321), 'secret-token\n');

  let releaseSlowAction!: () => void;
  const slowAction = new Promise<void>((resolve) => {
    releaseSlowAction = resolve;
  });

  const receivedOverlay: unknown[] = [];
  let fakeSocket!: {
    readyState: number;
    sent: unknown[];
    onopen: ((e: unknown) => void) | null;
    onmessage: ((e: { data: unknown }) => void) | null;
    onclose: ((e: unknown) => void) | null;
    onerror: ((e: unknown) => void) | null;
    send(data: string): void;
    close(): void;
  };

  const link = new AgentBrowserLink({
    dataDir,
    port: () => 4321,
    host: {
      dispatch: async () => {
        await slowAction;
        return {};
      },
      reset: () => undefined,
    },
    onOverlay: (event) => {
      receivedOverlay.push(event);
    },
    retryMs: 60_000,
    connect: () => {
      fakeSocket = {
        readyState: 1,
        sent: [],
        onopen: null,
        onmessage: null,
        onclose: null,
        onerror: null,
        send(data: string) {
          this.sent.push(JSON.parse(data));
        },
        close() {
          this.readyState = 3;
          this.onclose?.({});
        },
      };
      return fakeSocket;
    },
  });

  link.start();
  fakeSocket.onopen?.({});

  // Unauthenticated socket frame before 'ready' must be ignored.
  fakeSocket.onmessage?.({
    data: JSON.stringify({ type: 'overlay', event: { kind: 'click', x: 10, y: 20 } }),
  });
  assert.deepEqual(receivedOverlay, []);

  // Authenticate and block the browser queue on a slow request.
  fakeSocket.onmessage?.({ data: JSON.stringify({ type: 'ready' }) });
  fakeSocket.onmessage?.({ data: JSON.stringify({ id: 1, action: 'open', params: {} }) });

  // Overlay frame arrives while browser navigation is still in-flight: must deliver immediately!
  fakeSocket.onmessage?.({
    data: JSON.stringify({ type: 'overlay', event: { kind: 'click', x: 320, y: 240 } }),
  });
  assert.deepEqual(receivedOverlay, [{ kind: 'click', x: 320, y: 240 }]);

  // Disconnect clears lingering overlay state.
  fakeSocket.close();
  assert.deepEqual(receivedOverlay.at(-1), { kind: 'clear' });

  releaseSlowAction();
  link.stop();
});
