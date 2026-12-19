/**
 * Click-through, focusless transparent overlay window for native desktop CUA
 * visual feedback, 3D voxel companion, and selective hit-tested micro-controls.
 */

import {
  BrowserWindow,
  globalShortcut,
  ipcMain,
  screen,
  type Display,
  type IpcMainEvent,
} from 'electron';
import path from 'node:path';

import {
  isPointInsideHudRegion,
  isVoxelCompanionAllowed,
  parseOverlayEvent,
  resolveOverlayCommand,
  shouldAcceptIdle,
  type DisplayMetrics,
  type OverlayControlAction,
  type OverlayPoint,
  type OverlayRect,
  type ResolvedOverlayCommand,
} from './desktopOverlayModel';
import { OVERLAY_ORIGIN } from './desktopOverlayPage';

export const OVERLAY_EMERGENCY_STOP_SHORTCUT = 'CommandOrControl+Shift+.';

const VALID_CONTROL_ACTIONS = new Set<OverlayControlAction>([
  'stop',
  'close',
  'toggle_mute',
  'mute',
  'unmute',
  'hangup',
]);

export interface DesktopOverlayOptions {
  url?: string;
  onControl?: (action: OverlayControlAction) => void;
  isAppForeground?: () => boolean;
  initialThemeDark?: boolean;
}

function toDisplayMetrics(display: Display): DisplayMetrics {
  return {
    id: display.id,
    bounds: { ...display.bounds },
    workArea: { ...display.workArea },
    scaleFactor: display.scaleFactor,
  };
}

function sameRect(a: OverlayRect | null, b: OverlayRect): boolean {
  return a !== null && a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
}

function sanitizeClientRect(raw: unknown): OverlayRect | null {
  if (!raw || typeof raw !== 'object') return null;
  const r = raw as Record<string, unknown>;
  const x = Number(r.x);
  const y = Number(r.y);
  const width = Number(r.width);
  const height = Number(r.height);
  if (
    !Number.isFinite(x) ||
    !Number.isFinite(y) ||
    !Number.isFinite(width) ||
    !Number.isFinite(height) ||
    width <= 0 ||
    height <= 0
  ) {
    return null;
  }
  return { x, y, width, height };
}

export function pointInExpandedRect(
  pt: OverlayPoint,
  rect: OverlayRect,
  pad = 0
): boolean {
  return (
    pt.x >= rect.x - pad &&
    pt.x <= rect.x + rect.width + pad &&
    pt.y >= rect.y - pad &&
    pt.y <= rect.y + rect.height + pad
  );
}

function applyClickThrough(window: BrowserWindow): void {
  if (process.platform === 'win32' || process.platform === 'darwin') {
    try {
      window.setIgnoreMouseEvents(true, { forward: true });
      return;
    } catch {
      // Fall back below if forwarding is rejected by the OS window manager.
    }
  }
  window.setIgnoreMouseEvents(true);
}

export class DesktopOverlay {
  private readonly url: string;
  private readonly onControl?: (action: OverlayControlAction) => void;
  private readonly isAppForegroundFn?: () => boolean;
  private window: BrowserWindow | null = null;
  private loaded = false;
  private destroyed = false;
  private currentBounds: OverlayRect | null = null;
  private currentDisplayId: string | number | null = null;
  private pending: ResolvedOverlayCommand[] = [];
  private lastDispatchSeq = 0;
  private fallbackHideTimer: ReturnType<typeof setTimeout> | null = null;
  private sessionPinned = false;
  private appForeground = false;
  private themeDark = false;
  private pinnedMuted = false;
  private pinnedLumaGrid: number[] | undefined = undefined;
  private lastPinnedStatus: ResolvedOverlayCommand | null = null;
  private pinnedUserTranscript: string | undefined = undefined;
  private pinnedAssistantTranscript: string | undefined = undefined;
  private pinnedStep: string | undefined = undefined;
  private activeCuaUntil = 0;
  private sessionLeaseTimer: ReturnType<typeof setTimeout> | null = null;
  private dodgeTimer: ReturnType<typeof setInterval> | null = null;
  private cursorDodged = false;
  private interactiveActive = false;
  private rendererDragging = false;
  private interactiveHitRect: OverlayRect | null = null;
  private captionCardRect: OverlayRect | null = null;
  private cuaInjectingUntil = 0;
  private shortcutRegistered = false;
  private latestHudInset = { right: 20, bottom: 20 };

  private readonly onIdle = (event: IpcMainEvent, reportedSeq: unknown): void => {
    if (!this.window || this.window.isDestroyed()) return;
    if (event.sender !== this.window.webContents) return;
    if (this.sessionPinned) return;
    if (!shouldAcceptIdle(reportedSeq, this.lastDispatchSeq)) return;
    this.hideWindow();
  };

  private readonly onControlIpc = (event: IpcMainEvent, rawAction: unknown): void => {
    if (!this.window || this.window.isDestroyed()) return;
    if (event.sender !== this.window.webContents) return;
    if (
      typeof rawAction !== 'string' ||
      !VALID_CONTROL_ACTIONS.has(rawAction as OverlayControlAction)
    ) {
      return;
    }
    this.triggerControl(rawAction as OverlayControlAction);
  };

  private readonly onInteractiveIpc = (event: IpcMainEvent, rawState: unknown): void => {
    if (!this.window || this.window.isDestroyed()) return;
    if (event.sender !== this.window.webContents) return;
    if (!rawState || typeof rawState !== 'object') return;
    const state = rawState as Record<string, unknown>;
    const suppressedInAppVoice =
      this.sessionPinned && this.appForeground && Date.now() >= this.activeCuaUntil;
    this.interactiveHitRect = suppressedInAppVoice ? null : sanitizeClientRect(state.hitRect);
    this.captionCardRect = sanitizeClientRect(state.cardRect);
    this.rendererDragging = !suppressedInAppVoice && state.dragging === true;
    if (this.rendererDragging && !this.interactiveActive && Date.now() >= this.cuaInjectingUntil) {
      this.interactiveActive = true;
      this.window.setIgnoreMouseEvents(false);
    }
  };

  constructor(options: DesktopOverlayOptions | string = {}) {
    if (typeof options === 'string') {
      this.url = options;
    } else {
      this.url = options.url ?? `${OVERLAY_ORIGIN}/index.html`;
      this.onControl = options.onControl;
      this.isAppForegroundFn = options.isAppForeground;
      this.themeDark = Boolean(options.initialThemeDark);
    }
    this.refreshAppForeground();
    ipcMain.on('suzent:overlay-idle', this.onIdle);
    ipcMain.on('suzent:overlay-control', this.onControlIpc);
    ipcMain.on('suzent:overlay-interactive', this.onInteractiveIpc);
  }

  /** Synchronizes Light / Dark theme changes from Suzent / Electron nativeTheme in real time. */
  public setThemeDark(dark: boolean): void {
    if (this.destroyed) return;
    const next = Boolean(dark);
    if (next === this.themeDark) return;
    this.themeDark = next;
    if (this.pending.length > 0) {
      this.pending = this.pending.map((item) => ({ ...item, themeDark: next }));
    }
    if (this.lastPinnedStatus) {
      this.lastPinnedStatus = { ...this.lastPinnedStatus, themeDark: next };
    }
    if (this.loaded && this.window && !this.window.isDestroyed()) {
      this.window.webContents.send('suzent:overlay-command', {
        type: 'theme',
        dark: next,
      });
    }
  }

  public isCompanionVisible(): boolean {
    return isVoxelCompanionAllowed(this.sessionPinned, this.appForeground);
  }

  private refreshAppForeground(): boolean {
    if (typeof this.isAppForegroundFn === 'function') {
      try {
        this.appForeground = Boolean(this.isAppForegroundFn());
      } catch {
        // Keep previous foreground state on transient window inspection errors.
      }
    }
    return this.appForeground;
  }

  /**
   * Notifies the overlay whenever the Suzent desktop window enters or leaves
   * the foreground (focus, blur, minimize, restore, hide, show).
   */
  public setAppForeground(foreground: boolean): void {
    if (this.destroyed) return;
    const next = Boolean(foreground);
    if (next === this.appForeground) return;
    this.appForeground = next;
    if (this.pending.length > 0) {
      this.pending = this.pending.map((item) => ({ ...item, appForeground: next }));
    }

    if (next) {
      this.interactiveHitRect = null;
      this.rendererDragging = false;
      if (this.interactiveActive && this.window && !this.window.isDestroyed()) {
        this.interactiveActive = false;
        applyClickThrough(this.window);
      }
      if (this.loaded && this.window && !this.window.isDestroyed()) {
        this.window.webContents.send('suzent:overlay-command', {
          type: 'foreground',
          active: true,
        });
      }
      if (this.sessionPinned && Date.now() >= this.activeCuaUntil) {
        this.pending = this.pending.filter(
          (item) =>
            item.kind !== 'status' || item.phase === 'observing' || item.phase === 'locating'
        );
        this.hideWindow();
      }
      return;
    }

    // User switched out of Suzent while a voice session is active: surface companion immediately.
    if (this.sessionPinned && this.lastPinnedStatus) {
      const status: ResolvedOverlayCommand = {
        ...this.lastPinnedStatus,
        seq: ++this.lastDispatchSeq,
        appForeground: false,
        themeDark: this.themeDark,
        muted: this.pinnedMuted,
        lumaGrid: this.pinnedLumaGrid ?? this.lastPinnedStatus.lumaGrid,
        userTranscript: this.pinnedUserTranscript,
        assistantTranscript: this.pinnedAssistantTranscript,
        step: this.lastPinnedStatus.step ?? this.pinnedStep,
      };
      this.lastPinnedStatus = status;
      this.presentCommand(status, true);
    } else if (this.loaded && this.window && !this.window.isDestroyed()) {
      this.window.webContents.send('suzent:overlay-command', {
        type: 'foreground',
        active: false,
      });
    }
  }

  /** Handles one raw overlay message from the backend bridge. Never throws. */
  handle(raw: unknown): boolean {
    if (this.destroyed) return false;
    const event = parseOverlayEvent(raw);
    if (!event) return false;
    if (event.kind === 'clear') {
      this.reset();
      return true;
    }

    const displays = screen.getAllDisplays().map(toDisplayMetrics);
    const primary = toDisplayMetrics(screen.getPrimaryDisplay());
    const screenToDip =
      process.platform === 'win32' && typeof screen.screenToDipPoint === 'function'
        ? (pt: { x: number; y: number }) => screen.screenToDipPoint(pt)
        : undefined;

    const preferredDisplay =
      this.currentDisplayId !== null
        ? displays.find((d) => d.id === this.currentDisplayId)
        : undefined;

    const resolved = resolveOverlayCommand(
      event,
      displays,
      primary,
      process.platform,
      screenToDip,
      preferredDisplay
    );
    if (!resolved) return false;

    this.dispatch(resolved);
    return true;
  }

  /** Clears active visuals and hides the overlay without destroying the window. */
  reset(): void {
    const seq = ++this.lastDispatchSeq;
    this.pending = [];
    this.sessionPinned = false;
    this.pinnedMuted = false;
    this.pinnedLumaGrid = undefined;
    this.lastPinnedStatus = null;
    this.pinnedUserTranscript = undefined;
    this.pinnedAssistantTranscript = undefined;
    this.pinnedStep = undefined;
    this.activeCuaUntil = 0;
    this.currentDisplayId = null;
    this.clearSessionLease();
    this.clearFallbackTimer();
    this.stopDodgeMonitor();
    this.unregisterEmergencyShortcut();
    if (!this.window || this.window.isDestroyed()) return;
    if (this.loaded) {
      this.window.webContents.send('suzent:overlay-command', { type: 'clear', seq });
    }
    this.hideWindow();
  }

  /** Destroys the non-closable overlay window on app shutdown. */
  destroy(): void {
    this.destroyed = true;
    this.pending = [];
    this.sessionPinned = false;
    this.lastPinnedStatus = null;
    this.pinnedUserTranscript = undefined;
    this.pinnedAssistantTranscript = undefined;
    this.pinnedStep = undefined;
    this.activeCuaUntil = 0;
    this.currentDisplayId = null;
    this.clearSessionLease();
    this.clearFallbackTimer();
    this.stopDodgeMonitor();
    this.unregisterEmergencyShortcut();
    ipcMain.removeListener('suzent:overlay-idle', this.onIdle);
    ipcMain.removeListener('suzent:overlay-control', this.onControlIpc);
    ipcMain.removeListener('suzent:overlay-interactive', this.onInteractiveIpc);
    const win = this.window;
    this.window = null;
    this.loaded = false;
    this.currentBounds = null;
    if (win && !win.isDestroyed()) {
      win.destroy();
    }
  }

  private triggerControl(action: OverlayControlAction): void {
    try {
      this.onControl?.(action);
    } catch {
      // Never throw inside IPC or globalShortcut handlers.
    }
    if (action === 'close' || action === 'hangup') {
      this.reset();
    } else if (action === 'toggle_mute' || action === 'mute' || action === 'unmute') {
      this.pinnedMuted = action === 'toggle_mute' ? !this.pinnedMuted : action === 'mute';
      if (this.lastPinnedStatus) {
        this.lastPinnedStatus = { ...this.lastPinnedStatus, muted: this.pinnedMuted };
      }
      if (this.loaded && this.window && !this.window.isDestroyed()) {
        this.window.webContents.send('suzent:overlay-command', {
          type: 'muted',
          muted: this.pinnedMuted,
        });
      }
    } else if (this.loaded && this.window && !this.window.isDestroyed()) {
      this.window.webContents.send('suzent:overlay-command', { type: 'stopped' });
    }
  }

  private dispatch(command: ResolvedOverlayCommand): void {
    if (command.kind === 'status' && command.sessionActive === false && command.phase === 'idle') {
      this.reset();
      return;
    }
    this.refreshAppForeground();

    if (command.sessionActive === true) {
      this.sessionPinned = true;
      this.armSessionLease(45_000);
    } else if (command.sessionActive === false) {
      this.sessionPinned = false;
      this.pinnedMuted = false;
      this.pinnedLumaGrid = undefined;
      this.lastPinnedStatus = null;
      this.pinnedUserTranscript = undefined;
      this.pinnedAssistantTranscript = undefined;
      this.pinnedStep = undefined;
      this.clearSessionLease();
    } else if (this.sessionPinned) {
      this.armSessionLease(45_000);
    }

    const isCuaStatus =
      command.kind === 'status' &&
      (command.phase === 'observing' || command.phase === 'locating');
    const isPhysicalCua = command.kind !== 'status' || isCuaStatus;
    if (isPhysicalCua) {
      this.activeCuaUntil = Date.now() + Math.max(0, command.durationMs ?? 380) + 2600;
    }

    // Force click-through during physical CUA pointer injection so the agent
    // can never click its own overlay Stop/Close micro-buttons.
    if (command.kind !== 'status' && command.point !== undefined) {
      this.cuaInjectingUntil = Date.now() + Math.max(0, command.durationMs ?? 380) + 260;
      if (this.interactiveActive && this.window && !this.window.isDestroyed()) {
        this.interactiveActive = false;
        applyClickThrough(this.window);
      }
    }

    if (typeof command.muted === 'boolean') {
      this.pinnedMuted = command.muted;
    }
    if (Array.isArray(command.lumaGrid)) {
      this.pinnedLumaGrid = command.lumaGrid;
    }

    const seq = ++this.lastDispatchSeq;
    const payload: ResolvedOverlayCommand = {
      ...command,
      seq,
      appForeground: this.appForeground,
      themeDark: this.themeDark,
      muted: command.muted ?? (this.sessionPinned ? this.pinnedMuted : undefined),
      lumaGrid: command.lumaGrid ?? this.pinnedLumaGrid,
    };

    if (this.sessionPinned && command.kind === 'status') {
      if (typeof command.transcript === 'string' && command.transcript.length > 0) {
        if (command.speaker === 'user') {
          this.pinnedUserTranscript = command.transcript;
        } else if (command.speaker === 'assistant') {
          this.pinnedAssistantTranscript = command.transcript;
        }
      }
      if (typeof command.step === 'string') {
        this.pinnedStep = command.step.length > 0 ? command.step : undefined;
      } else if (!isCuaStatus && !command.working && command.phase === 'listening') {
        this.pinnedStep = undefined;
      }
      if (!isCuaStatus) {
        this.lastPinnedStatus = {
          ...payload,
          userTranscript: this.pinnedUserTranscript,
          assistantTranscript: this.pinnedAssistantTranscript,
          step: payload.step ?? this.pinnedStep,
        };
      }
    }

    // While Suzent itself is in the foreground, keep voice session state cached
    // for instant reveal on Alt-Tab without floating a duplicate voice companion/HUD.
    if (
      this.sessionPinned &&
      this.appForeground &&
      !isPhysicalCua &&
      Date.now() >= this.activeCuaUntil
    ) {
      this.clearFallbackTimer();
      if (this.loaded && this.window && !this.window.isDestroyed()) {
        this.window.webContents.send('suzent:overlay-command', payload);
      }
      this.hideWindow();
      return;
    }

    if (this.sessionPinned) {
      this.clearFallbackTimer();
    } else {
      const fallbackMs = isCuaStatus ? 12_000 : (command.durationMs ?? 380) + 3200;
      this.scheduleFallbackHide(seq, fallbackMs);
    }

    this.presentCommand(payload, false);
  }

  private presentCommand(payload: ResolvedOverlayCommand, sendForegroundWake: boolean): void {
    this.currentDisplayId = payload.displayId ?? null;
    this.latestHudInset = payload.hudInset;
    const win = this.ensureWindow(payload.viewport);
    if (!sameRect(this.currentBounds, payload.viewport)) {
      win.setBounds(payload.viewport, false);
      this.currentBounds = { ...payload.viewport };
    }

    if (!this.loaded) {
      // Do not call showInactive() before the transparent HTML has loaded:
      // showing an unloaded transparent BrowserWindow on Windows 11 latches an
      // opaque dark DWM backdrop onto the surface.
      if (this.pending.length >= 8) this.pending.shift();
      this.pending.push(payload);
      return;
    }
    const suppressedInAppVoice =
      this.sessionPinned && this.appForeground && Date.now() >= this.activeCuaUntil;
    if ((!this.interactiveActive && !this.rendererDragging) || suppressedInAppVoice) {
      this.interactiveActive = false;
      applyClickThrough(win);
    }
    if (!win.isVisible()) {
      win.setAlwaysOnTop(true, 'screen-saver', 1);
      win.showInactive();
    } else if (!this.interactiveActive && !this.rendererDragging) {
      win.setAlwaysOnTop(true, 'screen-saver', 1);
    }
    this.registerEmergencyShortcut();
    this.startDodgeMonitor();
    win.webContents.send('suzent:overlay-command', payload);
    if (sendForegroundWake) {
      win.webContents.send('suzent:overlay-command', {
        type: 'foreground',
        active: this.appForeground,
      });
    }
  }

  private ensureWindow(viewport: OverlayRect): BrowserWindow {
    if (this.window && !this.window.isDestroyed()) return this.window;

    this.loaded = false;
    const win = new BrowserWindow({
      title: 'Suzent Desktop Overlay',
      x: viewport.x,
      y: viewport.y,
      width: viewport.width,
      height: viewport.height,
      show: false,
      frame: false,
      transparent: true,
      backgroundColor: '#00000000',
      hasShadow: false,
      roundedCorners: false,
      resizable: false,
      movable: false,
      minimizable: false,
      maximizable: false,
      closable: false,
      focusable: false,
      skipTaskbar: true,
      fullscreenable: false,
      enableLargerThanScreen: true,
      hiddenInMissionControl: true,
      type: process.platform === 'darwin' ? 'panel' : undefined,
      webPreferences: {
        preload: path.join(__dirname, 'desktopOverlayPreload.js'),
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        backgroundThrottling: false,
        spellcheck: false,
      },
    });
    win.setBounds(viewport, false);
    this.currentBounds = { ...viewport };
    win.setMenuBarVisibility(false);
    applyClickThrough(win);
    win.setAlwaysOnTop(true, 'screen-saver', 1);
    // Exclude the overlay from OS screen capture (Windows WDA_EXCLUDEFROMCAPTURE /
    // macOS NSWindowSharingNone) so CUA screenshots and 1fps screen_watch never
    // see or read back the overlay's own cursor, target frame, or live captions.
    try {
      win.setContentProtection(true);
    } catch {
      // Ignore if unsupported by the host window manager.
    }
    if (process.platform !== 'win32') {
      try {
        win.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
      } catch {
        // Ignore if unsupported by the host window manager.
      }
    }

    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    win.webContents.on('will-navigate', (event, targetUrl) => {
      if (targetUrl !== this.url) event.preventDefault();
    });
    win.webContents.on('did-finish-load', () => {
      if (this.window !== win || win.isDestroyed()) return;
      this.loaded = true;
      this.refreshAppForeground();
      const queued = this.pending.splice(0).map((item) => ({
        ...item,
        appForeground: this.appForeground,
        themeDark: this.themeDark,
      }));
      win.webContents.send('suzent:overlay-command', {
        type: 'theme',
        dark: this.themeDark,
      });
      if (queued.length > 0) {
        const suppressVoiceHud =
          this.sessionPinned && this.appForeground && Date.now() >= this.activeCuaUntil;
        applyClickThrough(win);
        win.setAlwaysOnTop(true, 'screen-saver', 1);
        for (const item of queued) {
          win.webContents.send('suzent:overlay-command', item);
        }
        if (suppressVoiceHud) {
          this.hideWindow();
        } else {
          if (!win.isVisible()) {
            win.showInactive();
          }
          this.registerEmergencyShortcut();
          this.startDodgeMonitor();
        }
      }
    });
    win.on('closed', () => {
      if (this.window === win) {
        this.window = null;
        this.loaded = false;
        this.currentBounds = null;
      }
    });

    this.window = win;
    void win.loadURL(this.url);
    return win;
  }

  private hideWindow(): void {
    this.clearFallbackTimer();
    this.stopDodgeMonitor();
    this.unregisterEmergencyShortcut();
    this.currentDisplayId = null;
    this.interactiveHitRect = null;
    this.captionCardRect = null;
    this.rendererDragging = false;
    if (this.window && !this.window.isDestroyed()) {
      if (this.interactiveActive) {
        this.interactiveActive = false;
        applyClickThrough(this.window);
      }
      if (this.window.isVisible()) {
        this.window.hide();
      }
    }
  }

  private scheduleFallbackHide(seq: number, delayMs: number): void {
    this.clearFallbackTimer();
    this.fallbackHideTimer = setTimeout(() => {
      this.fallbackHideTimer = null;
      if (!this.sessionPinned && this.lastDispatchSeq === seq) {
        this.reset();
      }
    }, delayMs);
  }

  private clearFallbackTimer(): void {
    if (this.fallbackHideTimer) {
      clearTimeout(this.fallbackHideTimer);
      this.fallbackHideTimer = null;
    }
  }

  private armSessionLease(timeoutMs: number): void {
    this.clearSessionLease();
    this.sessionLeaseTimer = setTimeout(() => {
      this.sessionLeaseTimer = null;
      this.sessionPinned = false;
      this.reset();
    }, timeoutMs);
  }

  private clearSessionLease(): void {
    if (this.sessionLeaseTimer) {
      clearTimeout(this.sessionLeaseTimer);
      this.sessionLeaseTimer = null;
    }
  }

  private registerEmergencyShortcut(): void {
    if (this.shortcutRegistered || this.destroyed) return;
    try {
      const ok = globalShortcut.register(OVERLAY_EMERGENCY_STOP_SHORTCUT, () => {
        this.triggerControl('stop');
      });
      this.shortcutRegistered = Boolean(ok);
    } catch {
      this.shortcutRegistered = false;
    }
  }

  private unregisterEmergencyShortcut(): void {
    if (!this.shortcutRegistered) return;
    this.shortcutRegistered = false;
    try {
      globalShortcut.unregister(OVERLAY_EMERGENCY_STOP_SHORTCUT);
    } catch {
      // Ignore during shutdown.
    }
  }

  private fallbackInteractiveRect(bounds: OverlayRect): OverlayRect {
    const right = Math.max(12, this.latestHudInset.right);
    const bottom = Math.max(12, this.latestHudInset.bottom);
    return {
      x: Math.max(0, bounds.width - right - 88),
      y: Math.max(0, bounds.height - bottom - 112),
      width: 92,
      height: 116,
    };
  }

  private startDodgeMonitor(): void {
    const syncPointer = (forceSync = false): void => {
      const win = this.window;
      if (!win || win.isDestroyed() || !win.isVisible() || !this.currentBounds) {
        this.stopDodgeMonitor();
        return;
      }
      try {
        const cursor = screen.getCursorScreenPoint();
        const local = {
          x: cursor.x - this.currentBounds.x,
          y: cursor.y - this.currentBounds.y,
        };
        const injecting = Date.now() < this.cuaInjectingUntil;
        const hudInteractiveAllowed =
          this.isCompanionVisible() || !this.sessionPinned || Date.now() < this.activeCuaUntil;
        const hitBox = hudInteractiveAllowed
          ? (this.interactiveHitRect ?? this.fallbackInteractiveRect(this.currentBounds))
          : null;
        const overInteractive =
          hudInteractiveAllowed &&
          !injecting &&
          (this.rendererDragging ||
            (hitBox !== null && pointInExpandedRect(local, hitBox, 14)));

        if (forceSync || overInteractive !== this.interactiveActive) {
          this.interactiveActive = overInteractive;
          if (overInteractive) {
            win.setIgnoreMouseEvents(false);
          } else {
            applyClickThrough(win);
          }
          if (this.loaded) {
            win.webContents.send('suzent:overlay-command', {
              type: 'hover',
              active: overInteractive,
            });
          }
        }

        // Caption card remains click-through and dodges to 20% opacity when hovered
        // (unless the user is hovering/interacting with the interactive handle/controls).
        const overCard =
          !overInteractive &&
          this.isCompanionVisible() &&
          (this.captionCardRect !== null
            ? pointInExpandedRect(local, this.captionCardRect, 8)
            : isPointInsideHudRegion(local, this.currentBounds, this.latestHudInset));

        if (forceSync || overCard !== this.cursorDodged) {
          this.cursorDodged = overCard;
          if (this.loaded) {
            win.webContents.send('suzent:overlay-command', { type: 'dodge', active: overCard });
          }
        }
      } catch {
        // Ignore transient screen query errors during display reconfiguration.
      }
    };
    syncPointer(true);
    if (this.dodgeTimer) return;
    this.dodgeTimer = setInterval(() => syncPointer(false), 24);
  }

  private stopDodgeMonitor(): void {
    if (this.dodgeTimer) {
      clearInterval(this.dodgeTimer);
      this.dodgeTimer = null;
    }
    this.rendererDragging = false;
    if (this.interactiveActive) {
      this.interactiveActive = false;
      if (this.window && !this.window.isDestroyed()) {
        applyClickThrough(this.window);
        if (this.loaded) {
          this.window.webContents.send('suzent:overlay-command', { type: 'hover', active: false });
        }
      }
    }
    if (this.cursorDodged) {
      this.cursorDodged = false;
      if (this.loaded && this.window && !this.window.isDestroyed()) {
        this.window.webContents.send('suzent:overlay-command', { type: 'dodge', active: false });
      }
    }
  }
}
