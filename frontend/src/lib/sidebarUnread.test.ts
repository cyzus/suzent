import { afterEach, expect, it, vi } from 'vitest';
import { markChatRead } from './api';
import { clearChatUnread } from './sidebarChatStatus';

afterEach(() => vi.unstubAllGlobals());

it('keeps the project list stable after clearing a chat or when the chat is absent', () => {
  const chat = {
    id: 'a',
    title: '',
    createdAt: '',
    updatedAt: '',
    messageCount: 1,
    unreadCount: 2,
  };
  const chats = [chat];
  const cleared = clearChatUnread(chats, 'a');
  expect(cleared[0].unreadCount).toBe(0);
  expect(chat.unreadCount).toBe(2);
  expect(clearChatUnread(cleared, 'a')).toBe(cleared);
  expect(clearChatUnread(chats, 'missing')).toBe(chats);
});

it('shares a pending read for one chat and accepts later reads after a failure', async () => {
  const fetch = vi.fn().mockResolvedValue(new Response());
  vi.stubGlobal('fetch', fetch);
  let fail!: (error: Error) => void;
  fetch.mockImplementationOnce(
    () =>
      new Promise((_resolve, reject) => {
        fail = reject;
      })
  );
  const first = markChatRead('a');
  const repeated = markChatRead('a');
  await markChatRead('b');
  expect(fetch).toHaveBeenCalledTimes(2);
  fail(new Error('offline'));
  await Promise.all([first, repeated]);
  await markChatRead('a');
  expect(fetch).toHaveBeenCalledTimes(3);
});
