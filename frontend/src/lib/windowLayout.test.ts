import { afterEach, expect, it, vi } from 'vitest';
import { readWindowLayout, rememberSidebar, rememberWindowChat } from './windowLayout';

afterEach(() => vi.unstubAllGlobals());

function openWindow(search = ''): void {
  const values = new Map<string, string>();
  vi.stubGlobal('window', {
    location: { search },
    sessionStorage: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
    },
  });
}

it('keeps the main sidebar independent of newly opened chats', () => {
  openWindow();
  const main = window;
  expect(readWindowLayout()).toEqual({ chatId: null, secondary: false, sidebarOpen: true });
  openWindow('?openChat=a%2Fb');
  expect(readWindowLayout()).toEqual({ chatId: 'a/b', secondary: true, sidebarOpen: false });
  rememberSidebar(false);
  vi.stubGlobal('window', main);
  expect(readWindowLayout().sidebarOpen).toBe(true);
});

it('restores the window role and manual sidebar choice after navigation and reload', () => {
  openWindow();
  rememberWindowChat('next');
  rememberSidebar(true);
  expect(readWindowLayout()).toEqual({ chatId: 'next', secondary: true, sidebarOpen: true });
});
