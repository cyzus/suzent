import { afterEach, describe, expect, it, vi } from 'vitest';

import { getLocalApiBase } from './api';

function storage(values: Record<string, string>): Storage {
  return {
    getItem: (key: string) => values[key] ?? null,
  } as Storage;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('getLocalApiBase in the desktop app', () => {
  it('ignores a port left in localStorage by an earlier launch', () => {
    vi.stubGlobal('window', { suzentDesktop: {} });
    vi.stubGlobal('sessionStorage', storage({}));
    vi.stubGlobal('localStorage', storage({ SUZENT_PORT: '51234' }));

    expect(getLocalApiBase()).toBe('');
  });

  it('uses the port this window was given', () => {
    vi.stubGlobal('window', { suzentDesktop: {} });
    vi.stubGlobal('sessionStorage', storage({ SUZENT_PORT: '52345' }));
    vi.stubGlobal('localStorage', storage({ SUZENT_PORT: '51234' }));

    expect(getLocalApiBase()).toBe('http://127.0.0.1:52345');
  });

  it('prefers the port the main process injected', () => {
    vi.stubGlobal('window', { suzentDesktop: {}, __SUZENT_BACKEND_PORT__: 53456 });
    vi.stubGlobal('sessionStorage', storage({ SUZENT_PORT: '52345' }));

    expect(getLocalApiBase()).toBe('http://127.0.0.1:53456');
  });
});
