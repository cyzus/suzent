import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Sidebar } from './Sidebar';

vi.mock('../../i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}));

vi.mock('./AccountFooter', () => ({
  AccountFooter: () => <div data-testid="account-footer" />,
}));

vi.mock('./HostStatus', () => ({
  HostStatus: () => <div data-testid="host-status" />,
}));

afterEach(() => vi.unstubAllGlobals());

describe('Sidebar presentation modes', () => {
  const baseProps = {
    chatsContent: <div data-testid="chats" />,
    width: 320,
    maxWidth: 480,
    onWidthChange: () => {},
    onOpenSettings: () => {},
    onClose: () => {},
  };

  it('renders a modern slide-over overlay drawer without mobile-home overrides', () => {
    vi.stubGlobal('window', { suzentDesktop: {} });
    vi.stubGlobal('navigator', { userAgent: 'Windows', platform: 'Win32' });

    const html = renderToStaticMarkup(<Sidebar {...baseProps} mode="drawer" isOpen />);

    expect(html).toContain('data-sidebar-mode="drawer"');
    expect(html).toContain('data-testid="sidebar-drawer-backdrop"');
    expect(html).toContain('width:320px');
    expect(html).toContain('sidebar.close');
    expect(html).not.toContain('mobile-home');
    expect(html).not.toContain('>SUZENT<');
  });

  it('hides the drawer backdrop when the overlay drawer is closed', () => {
    vi.stubGlobal('window', { suzentDesktop: {} });
    vi.stubGlobal('navigator', { userAgent: 'Windows', platform: 'Win32' });

    const html = renderToStaticMarkup(<Sidebar {...baseProps} mode="drawer" isOpen={false} />);

    expect(html).toContain('data-sidebar-mode="drawer"');
    expect(html).not.toContain('data-testid="sidebar-drawer-backdrop"');
    expect(html).toContain('-translate-x-full');
  });

  it('keeps mobile-home class and SUZENT title exclusively for phone web mode', () => {
    vi.stubGlobal('window', {});
    vi.stubGlobal('navigator', { userAgent: 'iPhone', platform: 'iPhone' });

    const html = renderToStaticMarkup(<Sidebar {...baseProps} mode="mobile-home" isOpen />);

    expect(html).toContain('data-sidebar-mode="mobile-home"');
    expect(html).toContain('mobile-home');
    expect(html).toContain('width:100%');
    expect(html).toContain('>SUZENT<');
    expect(html).not.toContain('data-testid="sidebar-drawer-backdrop"');
  });

  it('renders a docked resizable sidebar without backdrop on wide viewports', () => {
    vi.stubGlobal('window', { suzentDesktop: {} });
    vi.stubGlobal('navigator', { userAgent: 'Windows', platform: 'Win32' });

    const html = renderToStaticMarkup(<Sidebar {...baseProps} mode="docked" isOpen />);

    expect(html).toContain('data-sidebar-mode="docked"');
    expect(html).toContain('width:320px');
    expect(html).toContain('sidebar.close');
    expect(html).not.toContain('data-testid="sidebar-drawer-backdrop"');
    expect(html).not.toContain('mobile-home');
  });
});
