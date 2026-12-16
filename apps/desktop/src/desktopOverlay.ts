/**
 * Click-through, focusless transparent overlay window for native desktop CUA
 * visual feedback (simulated NeoBrutalist cursor, click ripple, target bounds
 * highlight, and compact bottom-right Action HUD).
 */

import { BrowserWindow, ipcMain, screen, type Display, type IpcMainEvent } from 'electron';
import path from 'node:path';

import {
  parseOverlayEvent,
  resolveOverlayCommand,
  shouldAcceptIdle,
  type DisplayMetrics,
  type OverlayRect,
  type ResolvedOverlayCommand,
} from './desktopOverlayModel';
import { OVERLAY_ORIGIN } from './desktopOverlayPage';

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
  private window: BrowserWindow | null = null;
  private loaded = false;
  private destroyed = false;
  private currentBounds: OverlayRect | null = null;
  private pending: ResolvedOverlayCommand[] = [];
  private lastDispatchSeq = 0;
  private fallbackHideTimer: ReturnType<typeof setTimeout> | null = null;

  private readonly onIdle = (event: IpcMainEvent, reportedSeq: unknown): void => {
    if (!this.window || this.window.isDestroyed()) return;
    if (event.sender !== this.window.webContents) return;
    if (!shouldAcceptIdle(reportedSeq, this.lastDispatchSeq)) return;
    this.hideWindow();
  };

  constructor(private readonly url = `${OVERLAY_ORIGIN}/index.html`) {
    ipcMain.on('suzent:overlay-idle', this.onIdle);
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

    const resolved = resolveOverlayCommand(event, displays, primary, process.platform, screenToDip);
    if (!resolved) return false;

    this.dispatch(resolved);
    return true;
  }

  /** Clears active visuals and hides the overlay without destroying the window. */
  reset(): void {
    const seq = ++this.lastDispatchSeq;
    this.pending = [];
    this.clearFallbackTimer();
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
    this.clearFallbackTimer();
    ipcMain.removeListener('suzent:overlay-idle', this.onIdle);
    const win = this.window;
    this.window = null;
    this.loaded = false;
    this.currentBounds = null;
    if (win && !win.isDestroyed()) {
      win.destroy();
    }
  }

  private dispatch(command: ResolvedOverlayCommand): void {
    const win = this.ensureWindow(command.viewport);
    if (!sameRect(this.currentBounds, command.viewport)) {
      win.setBounds(command.viewport, false);
      this.currentBounds = { ...command.viewport };
    }

    const seq = ++this.lastDispatchSeq;
    const payload: ResolvedOverlayCommand = { ...command, seq };
    this.scheduleFallbackHide(seq, (command.durationMs ?? 380) + 3200);

    if (!this.loaded) {
      // Do not call showInactive() before the transparent HTML has loaded:
      // showing an unloaded transparent BrowserWindow on Windows 11 latches an
      // opaque dark DWM backdrop onto the surface.
      if (this.pending.length >= 8) this.pending.shift();
      this.pending.push(payload);
      return;
    }
    applyClickThrough(win);
    win.setAlwaysOnTop(true, 'screen-saver', 1);
    if (!win.isVisible()) {
      win.showInactive();
    }
    win.webContents.send('suzent:overlay-command', payload);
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
      const queued = this.pending.splice(0);
      if (queued.length > 0) {
        applyClickThrough(win);
        win.setAlwaysOnTop(true, 'screen-saver', 1);
        if (!win.isVisible()) {
          win.showInactive();
        }
        for (const item of queued) {
          win.webContents.send('suzent:overlay-command', item);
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
    if (this.window && !this.window.isDestroyed() && this.window.isVisible()) {
      this.window.hide();
    }
  }

  private scheduleFallbackHide(seq: number, delayMs: number): void {
    this.clearFallbackTimer();
    this.fallbackHideTimer = setTimeout(() => {
      this.fallbackHideTimer = null;
      if (this.lastDispatchSeq === seq) {
        this.hideWindow();
      }
    }, delayMs);
  }

  private clearFallbackTimer(): void {
    if (this.fallbackHideTimer) {
      clearTimeout(this.fallbackHideTimer);
      this.fallbackHideTimer = null;
    }
  }
}
