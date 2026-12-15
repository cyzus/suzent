import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  desktopShell,
  desktopWindow,
  dismissMigrationNotice,
  getMigrationNotice,
  hasNativeWindowsControls,
  invoke,
  isDesktop,
  listen,
  openUrl,
  registerGlobalShortcut,
  type MigrationNotice,
} from './desktop';

function electronBridge() {
  const handlers = new Map<string, (payload: unknown) => void>();
  return {
    handlers,
    bridge: {
      platform: 'win32',
      invoke: vi.fn(async (command: string) => (command === 'get_backend_port' ? 4242 : undefined)),
      on: vi.fn((name: string, handler: (payload: unknown) => void) => {
        handlers.set(name, handler);
        return () => handlers.delete(name);
      }),
      openExternal: vi.fn(async () => undefined),
      registerShortcut: vi.fn(async () => true),
      unregisterShortcut: vi.fn(async () => undefined),
      onShortcut: vi.fn((handler: (accelerator: string) => void) => {
        handlers.set('shortcut-pressed', (payload) => handler(String(payload)));
        return () => handlers.delete('shortcut-pressed');
      }),
      getMigrationNotice: vi.fn<() => Promise<MigrationNotice | null>>(async () => null),
      dismissMigrationNotice: vi.fn(async () => undefined),
    },
  };
}

describe('desktop bridge', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('tells the shells and the browser apart', () => {
    vi.stubGlobal('window', {});
    expect(desktopShell()).toBeNull();
    expect(isDesktop()).toBe(false);
    vi.stubGlobal('window', { __TAURI__: {} });
    expect(desktopShell()).toBe('tauri');
    vi.stubGlobal('window', { suzentDesktop: electronBridge().bridge, __TAURI__: {} });
    expect(desktopShell()).toBe('electron');
  });

  it('routes commands and events through the Electron preload', async () => {
    const { bridge, handlers } = electronBridge();
    vi.stubGlobal('window', { suzentDesktop: bridge });
    await expect(invoke<number>('get_backend_port')).resolves.toBe(4242);
    const seen: number[] = [];
    const stop = await listen<number>('backend-ready', (port) => seen.push(port));
    handlers.get('backend-ready')?.(7);
    stop();
    expect(seen).toEqual([7]);
    expect(handlers.has('backend-ready')).toBe(false);
  });

  it('opens links in the system browser on desktop and a tab otherwise', async () => {
    const { bridge } = electronBridge();
    const open = vi.fn();
    vi.stubGlobal('window', { suzentDesktop: bridge, open });
    await openUrl('https://suzent.com');
    expect(bridge.openExternal).toHaveBeenCalledWith('https://suzent.com');
    expect(open).not.toHaveBeenCalled();

    vi.stubGlobal('window', { open });
    await openUrl('https://suzent.com');
    expect(open).toHaveBeenCalledWith('https://suzent.com', '_blank', 'noopener,noreferrer');
  });

  it('fires a global shortcut only for its own accelerator', async () => {
    const { bridge, handlers } = electronBridge();
    vi.stubGlobal('window', { suzentDesktop: bridge });
    const pressed = vi.fn();
    const stop = await registerGlobalShortcut('Alt+Space', pressed);
    handlers.get('shortcut-pressed')?.('Ctrl+K');
    handlers.get('shortcut-pressed')?.('Alt+Space');
    expect(pressed).toHaveBeenCalledTimes(1);
    stop();
    expect(bridge.unregisterShortcut).toHaveBeenCalledWith('Alt+Space');
  });

  it('reports a taken shortcut', async () => {
    const { bridge } = electronBridge();
    bridge.registerShortcut.mockResolvedValueOnce(false);
    vi.stubGlobal('window', { suzentDesktop: bridge });
    await expect(registerGlobalShortcut('Alt+Space', () => undefined)).rejects.toThrow(/taken/);
  });

  it('requires an active window controls overlay when the browser reports it', () => {
    vi.stubGlobal('window', { suzentDesktop: { nativeWindowsControls: true } });
    vi.stubGlobal('navigator', { windowControlsOverlay: { visible: false } });
    expect(hasNativeWindowsControls()).toBe(false);

    vi.stubGlobal('navigator', { windowControlsOverlay: { visible: true } });
    expect(hasNativeWindowsControls()).toBe(true);
  });

  it('forwards opaque titlebar colors and theme mode to Electron', async () => {
    const { bridge } = electronBridge();
    vi.stubGlobal('window', {
      suzentDesktop: { ...bridge, nativeWindowsControls: true },
    });
    vi.stubGlobal('navigator', { windowControlsOverlay: { visible: true } });

    await desktopWindow.setTitleBarTheme(true, '#1e222e', 'dark');
    expect(bridge.invoke).toHaveBeenCalledWith('window_set_titlebar_theme', {
      dark: true,
      color: '#1e222e',
      mode: 'dark',
    });

    await desktopWindow.setTitleBarTheme(false, '#ffffff', 'light');
    expect(bridge.invoke).toHaveBeenCalledWith('window_set_titlebar_theme', {
      dark: false,
      color: '#ffffff',
      mode: 'light',
    });

    await desktopWindow.setTitleBarTheme(false);
    expect(bridge.invoke).toHaveBeenCalledWith('window_set_titlebar_theme', {
      dark: false,
    });
  });

  it('reads and dismisses the migration notice on Electron and no-ops elsewhere', async () => {
    vi.stubGlobal('window', {});
    await expect(getMigrationNotice()).resolves.toBeNull();
    await expect(dismissMigrationNotice()).resolves.toBeUndefined();

    vi.stubGlobal('window', { __TAURI__: {} });
    await expect(getMigrationNotice()).resolves.toBeNull();
    await expect(dismissMigrationNotice()).resolves.toBeUndefined();

    const { bridge } = electronBridge();
    const notice = {
      schema: 1 as const,
      old_root: '/old/suzent',
      target_tag: 'v0.29.2',
      migrated_at: '2026-12-01T12:00:00Z',
      warnings: ['Turn the background service on again in Settings'],
    };
    bridge.getMigrationNotice.mockResolvedValueOnce(notice);
    vi.stubGlobal('window', { suzentDesktop: bridge });
    await expect(getMigrationNotice()).resolves.toEqual(notice);

    // Invalid schema or errors are ignored silently.
    bridge.getMigrationNotice.mockResolvedValueOnce({ schema: 2, old_root: '/old' } as never);
    await expect(getMigrationNotice()).resolves.toBeNull();
    bridge.getMigrationNotice.mockRejectedValueOnce(new Error('boom'));
    await expect(getMigrationNotice()).resolves.toBeNull();

    await dismissMigrationNotice();
    expect(bridge.dismissMigrationNotice).toHaveBeenCalledTimes(1);
  });
});
