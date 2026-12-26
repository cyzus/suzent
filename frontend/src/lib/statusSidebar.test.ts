import { afterEach, describe, expect, it, vi } from 'vitest';
import { readStatusSidebarOpen, writeStatusSidebarOpen } from './statusSidebar';

afterEach(() => vi.unstubAllGlobals());

describe('status sidebar preference', () => {
  it('is open until the user closes it, and open again once they reopen it', () => {
    const store = new Map<string, string>();
    vi.stubGlobal('window', {
      localStorage: {
        getItem: (key: string) => store.get(key) ?? null,
        setItem: (key: string, value: string) => store.set(key, value),
      },
    });
    expect(readStatusSidebarOpen()).toBe(true);
    writeStatusSidebarOpen(false);
    expect(readStatusSidebarOpen()).toBe(false);
    writeStatusSidebarOpen(true);
    expect(readStatusSidebarOpen()).toBe(true);
  });

  it('falls back to open without storage', () => {
    vi.stubGlobal('window', {});
    expect(() => writeStatusSidebarOpen(false)).not.toThrow();
    expect(readStatusSidebarOpen()).toBe(true);
  });
});
