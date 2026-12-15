/**
 * The one way the UI talks to the desktop shell.
 *
 * Two shells host this bundle while Suzent moves from Tauri to Electron. The
 * Electron preload exposes `window.suzentDesktop`; Tauri exposes
 * `window.__TAURI__` and its `@tauri-apps/*` packages. Both answer the same
 * command names, so callers never branch on the shell. In a plain browser
 * every function here is unavailable: gate calls on `isDesktop()`.
 */

export type Unlisten = () => void;

export interface OpenDialogOptions {
  directory?: boolean;
  multiple?: boolean;
  title?: string;
  defaultPath?: string;
}

export interface MigrationNotice {
  schema: 1;
  old_root: string;
  target_tag: string;
  migrated_at: string;
  warnings: string[];
}

export interface ElectronDesktopBridge {
  platform: string;
  nativeWindowsControls?: boolean;
  invoke(command: string, args?: Record<string, unknown>): Promise<unknown>;
  on(event: string, callback: (payload: unknown) => void): Unlisten;
  window: {
    minimize(): Promise<void>;
    toggleMaximize(): Promise<boolean>;
    close(): Promise<void>;
    show(): Promise<void>;
  };
  openExternal(url: string): Promise<void>;
  openDialog(options: OpenDialogOptions): Promise<string | string[] | null>;
  registerShortcut(accelerator: string): Promise<boolean>;
  unregisterShortcut(accelerator: string): Promise<void>;
  onShortcut(callback: (accelerator: string) => void): Unlisten;
  getMigrationNotice(): Promise<MigrationNotice | null>;
  dismissMigrationNotice(): Promise<void>;
  pathForFile(file: File): string;
}

export type DesktopShell = 'electron' | 'tauri';

export function desktopShell(): DesktopShell | null {
  if (typeof window === 'undefined') return null;
  if (window.suzentDesktop) return 'electron';
  if (window.__TAURI__) return 'tauri';
  return null;
}

export function isDesktop(): boolean {
  return desktopShell() !== null;
}

function electron(): ElectronDesktopBridge | undefined {
  return typeof window === 'undefined' ? undefined : window.suzentDesktop;
}

export function hasNativeWindowsControls(): boolean {
  if (electron()?.nativeWindowsControls !== true) return false;
  const overlay =
    typeof navigator === 'undefined'
      ? undefined
      : (navigator as Navigator & { windowControlsOverlay?: { visible?: boolean } })
          .windowControlsOverlay;
  return overlay ? overlay.visible === true : true;
}

export async function invoke<T>(command: string, args?: Record<string, unknown>): Promise<T> {
  const bridge = electron();
  if (bridge) return (await bridge.invoke(command, args)) as T;
  const core = await import('@tauri-apps/api/core');
  return core.invoke<T>(command, args);
}

export async function listen<T>(event: string, callback: (payload: T) => void): Promise<Unlisten> {
  const bridge = electron();
  if (bridge) return bridge.on(event, (payload) => callback(payload as T));
  const { listen: tauriListen } = await import('@tauri-apps/api/event');
  return tauriListen<T>(event, (message) => callback(message.payload));
}

export type NativeThemeMode = 'light' | 'dark' | 'system';

export const desktopWindow = {
  async setTitleBarTheme(dark: boolean, color?: string, mode?: NativeThemeMode): Promise<void> {
    if (!electron()) return;
    const payload: Record<string, unknown> = { dark };
    if (color) payload.color = color;
    if (mode) payload.mode = mode;
    await invoke<void>('window_set_titlebar_theme', payload);
  },
  async minimize(): Promise<void> {
    const bridge = electron();
    if (bridge) return bridge.window.minimize();
    await window.__TAURI__?.window.getCurrentWindow().minimize();
  },
  async isMaximized(): Promise<boolean> {
    const bridge = electron();
    if (bridge) return invoke<boolean>('window_is_maximized');
    const { getCurrentWindow } = await import('@tauri-apps/api/window');
    return getCurrentWindow().isMaximized();
  },
  async toggleMaximize(): Promise<boolean> {
    const bridge = electron();
    if (bridge) return bridge.window.toggleMaximize();
    const { getCurrentWindow } = await import('@tauri-apps/api/window');
    const currentWindow = getCurrentWindow();
    await currentWindow.toggleMaximize();
    return currentWindow.isMaximized();
  },
  async close(): Promise<void> {
    const bridge = electron();
    if (bridge) return bridge.window.close();
    await window.__TAURI__?.window.getCurrentWindow().close();
  },
  /** Electron drags through CSS (`app-region: drag`), so only Tauri needs this. */
  async startDragging(): Promise<void> {
    if (electron()) return;
    await window.__TAURI__?.window.getCurrentWindow().startDragging();
  },
  async reveal(): Promise<void> {
    const bridge = electron();
    if (bridge) return bridge.window.show();
    const { getCurrentWindow } = await import('@tauri-apps/api/window');
    const appWindow = getCurrentWindow();
    await appWindow.show();
    await appWindow.unminimize();
    await appWindow.setFocus();
  },
};

export async function openExternal(url: string): Promise<void> {
  const bridge = electron();
  if (bridge) return bridge.openExternal(url);
  const { open } = await import('@tauri-apps/plugin-shell');
  await open(url);
}

/** Opens a URL in the system browser on desktop, and in a new tab otherwise. */
export async function openUrl(url: string): Promise<void> {
  if (isDesktop()) {
    try {
      await openExternal(url);
      return;
    } catch (err) {
      console.warn('Desktop shell could not open the URL; falling back to window.open', err);
    }
  }
  window.open(url, '_blank', 'noopener,noreferrer');
}

export async function openDialog(options: OpenDialogOptions): Promise<string | string[] | null> {
  const bridge = electron();
  if (bridge) return bridge.openDialog(options);
  const { open } = await import('@tauri-apps/plugin-dialog');
  return open(options);
}

/**
 * Registers a system-wide shortcut. `onPress` runs on each press. Returns an
 * unregister function, or throws when the accelerator is taken or invalid.
 */
export async function registerGlobalShortcut(
  accelerator: string,
  onPress: () => void
): Promise<Unlisten> {
  const bridge = electron();
  if (bridge) {
    const stopListening = bridge.onShortcut((pressed) => {
      if (pressed === accelerator) onPress();
    });
    if (!(await bridge.registerShortcut(accelerator))) {
      stopListening();
      throw new Error(`Shortcut ${accelerator} is taken or invalid`);
    }
    return () => {
      stopListening();
      void bridge.unregisterShortcut(accelerator);
    };
  }
  const shortcuts = await import('@tauri-apps/plugin-global-shortcut');
  await shortcuts.register(accelerator, (event) => {
    if (event.state === 'Pressed') onPress();
  });
  return () => {
    void shortcuts.unregister(accelerator).catch(() => undefined);
  };
}

/** Whether the shell may show notifications, asking the OS where it must. */
export async function ensureNotificationPermission(): Promise<boolean> {
  // Electron's main process shows notifications without a page permission.
  if (electron()) return true;
  const { isPermissionGranted, requestPermission } =
    await import('@tauri-apps/plugin-notification');
  if (await isPermissionGranted()) return true;
  return (await requestPermission()) === 'granted';
}

function parseMigrationNotice(value: unknown): MigrationNotice | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  if (record.schema !== 1) return null;
  if (typeof record.old_root !== 'string') return null;
  if (record.target_tag !== undefined && typeof record.target_tag !== 'string') return null;
  if (record.migrated_at !== undefined && typeof record.migrated_at !== 'string') return null;
  if (
    record.warnings !== undefined &&
    record.warnings !== null &&
    (!Array.isArray(record.warnings) ||
      !record.warnings.every((entry) => typeof entry === 'string'))
  ) {
    return null;
  }
  return {
    schema: 1,
    old_root: record.old_root,
    target_tag: typeof record.target_tag === 'string' ? record.target_tag : '',
    migrated_at: typeof record.migrated_at === 'string' ? record.migrated_at : '',
    warnings: Array.isArray(record.warnings)
      ? record.warnings.filter((entry) => entry.trim().length > 0)
      : [],
  };
}

/** Reads the one-time Git-to-installer migration notice, or `null` outside Electron. */
export async function getMigrationNotice(): Promise<MigrationNotice | null> {
  const bridge = electron();
  if (!bridge || typeof bridge.getMigrationNotice !== 'function') return null;
  try {
    return parseMigrationNotice(await bridge.getMigrationNotice());
  } catch {
    return null;
  }
}

/** Deletes the one-time migration notice marker; a no-op outside Electron. */
export async function dismissMigrationNotice(): Promise<void> {
  const bridge = electron();
  if (!bridge || typeof bridge.dismissMigrationNotice !== 'function') return;
  await bridge.dismissMigrationNotice();
}

export type UserVerification = 'verified' | 'denied' | 'unavailable';

/**
 * Asks the OS to confirm the person at the computer (Touch ID, Windows Hello).
 * 'unavailable' means the system has no such prompt; callers fall back to an
 * in-app confirmation.
 */
export async function verifyUser(reason: string): Promise<UserVerification> {
  if (!electron()) return 'unavailable';
  try {
    const result = await invoke<string>('verify_user', { reason });
    return result === 'verified' || result === 'denied' ? result : 'unavailable';
  } catch {
    return 'unavailable';
  }
}
