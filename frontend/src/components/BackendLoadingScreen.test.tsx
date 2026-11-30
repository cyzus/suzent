import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { BackendLoadingScreen } from './BackendLoadingScreen';

vi.mock('../i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
  getInitialLocale: () => 'en',
  tForLocale: (_locale: string, key: string) => key,
}));

afterEach(() => vi.unstubAllGlobals());

describe('startup recovery', () => {
  it.each([undefined, 'Backend unavailable'])(
    'offers recovery only after failure (error: %s)',
    (error) => {
      vi.stubGlobal('window', {});
      const html = renderToStaticMarkup(<BackendLoadingScreen error={error} />);
      expect(html.includes('app.reconnectStartup')).toBe(Boolean(error));
      expect(html.includes('app.recoveryHintWeb')).toBe(Boolean(error));
      expect(html.includes('role="progressbar"')).toBe(!error);
    }
  );

  it('offers no retry when retrying cannot fix the error', () => {
    vi.stubGlobal('window', { __TAURI__: { window: { getCurrentWindow: () => ({}) } } });
    const html = renderToStaticMarkup(
      <BackendLoadingScreen error="Run suzent repair" recoverable={false} />
    );
    expect(html).toContain('app.blockedStartupHint');
    expect(html).not.toContain('app.recoverStartup');
    expect(html).not.toContain('app.reconnectStartup');
  });

  it('keeps initialization free of retry controls and matches the application background', () => {
    vi.stubGlobal('window', { __TAURI__: { window: { getCurrentWindow: () => ({}) } } });
    const html = renderToStaticMarkup(<BackendLoadingScreen progressHint={45} />);
    expect(html).not.toContain('app.recoveryHintDesktop');
    expect(html).toContain('bg-neutral-50 dark:bg-zinc-900');
    expect(html).toContain('aria-valuenow="45"');
  });

  it('keeps the Windows window buttons outside the startup drag region', () => {
    vi.stubGlobal('window', { suzentDesktop: {} });
    vi.stubGlobal('navigator', { userAgent: 'Windows', platform: 'Win32' });
    const html = renderToStaticMarkup(<BackendLoadingScreen />);
    expect(html.match(/data-tauri-drag-region/g)).toHaveLength(1);
    expect(html).toMatch(/data-tauri-drag-region="true"><\/div><div[^>]+data-no-drag="true"/);
    expect(html).toContain('h-12');
    expect(html).toContain('titlebar.minimize');
    expect(html).toContain('titlebar.maximize');
    expect(html).toContain('titlebar.close');
  });

  it('leaves room for the native Windows controls without drawing a second set', () => {
    vi.stubGlobal('window', { suzentDesktop: { nativeWindowsControls: true } });
    vi.stubGlobal('navigator', { userAgent: 'Windows', platform: 'Win32' });
    const html = renderToStaticMarkup(<BackendLoadingScreen />);
    expect(html).toContain('windows-titlebar-inset');
    expect(html).toContain('data-tauri-drag-region');
    expect(html).not.toContain('titlebar.minimize');
    expect(html).not.toContain('titlebar.maximize');
    expect(html).not.toContain('titlebar.close');
  });
});
