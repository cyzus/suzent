import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const store = vi.hoisted(() => ({
  currentChatId: 'focal-suzent' as string | null,
  chats: [] as Array<{ id: string; title: string; projectName?: string }>,
  pinnedChats: [] as Array<{ id: string; title: string; projectName?: string }>,
  loadedChatMetadata: {} as Record<string, { title: string; projectId?: string | null }>,
}));

vi.mock('../hooks/useChatStore', () => ({
  useChatCoreStore: () => store,
  useChatStreamingStore: () => ({ isStreaming: false, activeStreamingChatId: null }),
  useChatStore: () => ({}),
}));
vi.mock('../i18n', () => ({
  useI18n: () => ({ locale: 'en', t: (key: string) => key }),
}));

import { ConversationIdentity } from './StatusBar';

const text = (): string =>
  renderToStaticMarkup(<ConversationIdentity />)
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();

describe('ConversationIdentity', () => {
  beforeEach(() => {
    store.currentChatId = 'focal-suzent';
    store.chats = [];
    store.pinnedChats = [];
    store.loadedChatMetadata = {};
  });

  it('shows Regent as a contact: its cube beside Suzent Regent', () => {
    expect(text()).toBe('chatList.focal.brand chatList.focal.name');
  });

  it('keeps a regular chat to its title and project', () => {
    store.currentChatId = 'chat-1';
    store.chats = [{ id: 'chat-1', title: 'Nav fix', projectName: 'Website' }];

    expect(text()).toBe('Nav fix Website');
  });

  it('names a pinned chat, which the chat list leaves out', () => {
    store.currentChatId = 'chat-2';
    store.pinnedChats = [{ id: 'chat-2', title: 'Pinned plan', projectName: 'Home' }];

    expect(text()).toBe('Pinned plan Home');
  });

  it('names an older chat that is past the loaded page', () => {
    store.currentChatId = 'chat-3';
    store.loadedChatMetadata = { 'chat-3': { title: 'Old notes', projectId: null } };

    expect(text()).toBe('Old notes');
  });
});
