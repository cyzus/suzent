import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';

import { AgentBrowserLink, tokenFile } from '../src/agentBrowserLink';
import {
  formatHudSummary,
  isPointInsideHudRegion,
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
});

test('shouldAcceptIdle rejects stale or untyped idle notifications', () => {
  assert.equal(shouldAcceptIdle(3, 3), true);
  assert.equal(shouldAcceptIdle(2, 3), false);
  assert.equal(shouldAcceptIdle(undefined, 3), false);
  assert.equal(shouldAcceptIdle(0, 0), false);
  assert.equal(shouldAcceptIdle('3', 3), false);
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
