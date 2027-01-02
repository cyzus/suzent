import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../i18n';
import type { ChatSummary, Message } from '../types/api';
import {
  buildAdoptChatSnapshot,
  ChatProvider,
  FRESH_CHAT_SNAPSHOT_TTL_MS,
  resolveForkSeedConfig,
  shouldReuseFreshSnapshot,
  sliceMessagesForFork,
  upsertChatSummary,
  useChatStore,
} from './useChatStore';
import {
  shouldCheckNativeChatPermissions,
  shouldReloadAfterMissedLiveStream,
} from '../components/ChatWindow';
import { AssistantMessage } from '../components/chat/AssistantMessage';
import {
  EXTERNAL_SESSIONS_REFRESH_TTL_MS,
  shouldRefreshExternalSessions,
} from '../components/ChatList';

vi.mock('./useProjects', () => ({
  useProjects: () => ({
    currentProjectId: null,
    projects: [],
  }),
}));

vi.mock('./useEventBus', () => ({
  isBusStreaming: (chatId: string) => chatId === 'running',
  subscribeToBusPayloads: () => () => {},
  useEventBus: () => ({
    activeStreams: new Set<string>(),
    memoryChats: new Set<string>(),
    isChatRunning: () => false,
  }),
}));

function captureStore(): ReturnType<typeof useChatStore> {
  let captured: ReturnType<typeof useChatStore> | null = null;
  const Probe: React.FC = () => {
    captured = useChatStore();
    return null;
  };
  renderToStaticMarkup(
    <ChatProvider enabled={false}>
      <Probe />
    </ChatProvider>
  );
  if (!captured) throw new Error('Failed to capture ChatStore');
  return captured;
}

function stubMemoryStorage() {
  const map = new Map<string, string>();
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => {
      map.set(key, String(value));
    },
    removeItem: (key: string) => {
      map.delete(key);
    },
    clear: () => {
      map.clear();
    },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('hover prefetch deadlines', () => {
  function stalledPrefetch() {
    vi.useFakeTimers();
    stubMemoryStorage();
    const fetchMock = vi.fn(
      (_url: string, init: RequestInit) =>
        new Promise<Response>((_, reject) => {
          init.signal?.addEventListener('abort', () => reject(init.signal?.reason));
        })
    );
    vi.stubGlobal('fetch', fetchMock);
    const store = captureStore();
    store.prefetchChat('slow');
    return { store, fetchMock, signal: fetchMock.mock.calls[0][1].signal! };
  }

  it('expires a stalled hover even without a click', async () => {
    const { signal } = stalledPrefetch();
    await vi.advanceTimersByTimeAsync(5000);
    expect(signal.aborted).toBe(true);
  });

  it('allows a foreground request to take over after a short grace period', async () => {
    const { store, fetchMock, signal } = stalledPrefetch();
    fetchMock.mockResolvedValueOnce(Response.json({ id: 'slow', messages: [], config: {} }));
    const opened = store.loadChat('slow');
    await vi.advanceTimersByTimeAsync(250);
    expect(signal.aborted).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    for (const [url] of fetchMock.mock.calls) {
      expect(new URL(url, 'http://localhost').searchParams.get('limit')).toBe('8');
    }
    await opened;
  });

  it('does not restart a stale load after switching chats', async () => {
    const { store, fetchMock } = stalledPrefetch();
    const stale = store.loadChat('slow');
    fetchMock.mockResolvedValueOnce(Response.json({ id: 'next', messages: [], config: {} }));
    await store.loadChat('next');
    await vi.advanceTimersByTimeAsync(250);
    await stale;
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe('fork pre-seeding and snapshot helpers', () => {
  it('slices messages up to raw_message_end_index on fork and reuses all when unspecified', () => {
    const msgs: Message[] = [
      { role: 'user', content: 'u1', raw_message_end_index: 1 },
      { role: 'assistant', content: 'a1', raw_message_end_index: 2 },
      { role: 'user', content: 'u2', raw_message_end_index: 3 },
      { role: 'assistant', content: 'a2', raw_message_end_index: 5 },
    ];

    const sliced = sliceMessagesForFork(msgs, 2);
    expect(sliced?.map((m) => m.content)).toEqual(['u1', 'a1']);

    const full = sliceMessagesForFork(msgs, undefined);
    expect(full?.map((m) => m.content)).toEqual(['u1', 'a1', 'u2', 'a2']);
    expect(full).not.toBe(msgs);

    // Falls back to null when messages lack raw_message_end_index.
    const unindexed: Message[] = [
      { role: 'user', content: 'u1' },
      { role: 'assistant', content: 'a1' },
    ];
    expect(sliceMessagesForFork(unindexed, 2)).toBeNull();
  });

  it('upserts chat summaries at head without duplicating existing rows', () => {
    const a: ChatSummary = {
      id: 'chat-a',
      title: 'A',
      createdAt: '2026-01-01T00:00:00Z',
      updatedAt: '2026-01-01T00:00:00Z',
      messageCount: 2,
    };
    const b: ChatSummary = {
      id: 'chat-b',
      title: 'B',
      createdAt: '2026-01-02T00:00:00Z',
      updatedAt: '2026-01-02T00:00:00Z',
      messageCount: 4,
    };

    const inserted = upsertChatSummary([a], b);
    expect(inserted.inserted).toBe(true);
    expect(inserted.chats.map((c) => c.id)).toEqual(['chat-b', 'chat-a']);

    const updated = upsertChatSummary(inserted.chats, { ...a, title: 'A updated' });
    expect(updated.inserted).toBe(false);
    expect(updated.chats).toHaveLength(2);
    expect(updated.chats[1].title).toBe('A updated');
  });

  it('consumes initial messages/config/summary from /acp/sessions/adopt and stays backward compatible', () => {
    const legacy = buildAdoptChatSnapshot({
      chat_id: 'legacy-1',
      agent_id: 'claude-code',
      session_id: 'sess-1',
      cwd: '/repo',
    });
    expect(legacy).toBeNull();

    const rich = buildAdoptChatSnapshot({
      chat_id: 'acp-1',
      agent_id: 'claude-code',
      session_id: 'sess-2',
      cwd: '/repo',
      title: 'Imported session',
      messages: [
        { role: 'user', content: 'hi' },
        { role: 'assistant', content: 'hello' },
      ],
      total_messages: 10,
      message_offset: 8,
      has_more_messages: true,
      config: { runtime: 'acp', acp_agent_id: 'claude-code' },
      config_options: [
        {
          id: 'mode',
          name: 'Mode',
          currentValue: 'code',
          options: [{ value: 'code', name: 'Code' }],
        },
      ],
      chat_summary: {
        id: 'acp-1',
        title: 'Imported session',
        createdAt: '2026-01-01T00:00:00Z',
        updatedAt: '2026-01-02T00:00:00Z',
        messageCount: 10,
        acpAgentId: 'claude-code',
      },
    });

    expect(rich).not.toBeNull();
    expect(rich?.rawMessages).toHaveLength(2);
    expect(rich?.config?.acp_config_options?.[0].id).toBe('mode');
    expect(rich?.pagination).toEqual({
      messageOffset: 8,
      totalMessages: 10,
      hasMoreMessages: true,
    });
    expect(rich?.summary?.id).toBe('acp-1');
  });

  it('enforces the 1500ms fresh-snapshot TTL window', () => {
    expect(shouldReuseFreshSnapshot(undefined, 10_000)).toBe(false);
    expect(shouldReuseFreshSnapshot(10_000, 10_500)).toBe(true);
    expect(shouldReuseFreshSnapshot(10_000, 10_000 + FRESH_CHAT_SNAPSHOT_TTL_MS - 1)).toBe(true);
    expect(shouldReuseFreshSnapshot(10_000, 10_000 + FRESH_CHAT_SNAPSHOT_TTL_MS)).toBe(false);
  });
});

describe('ChatProvider seedChatSnapshot and loadChat deduplication', () => {
  it('opens a cached active stream without reading history again until reconciliation', async () => {
    stubMemoryStorage();
    const fetchMock = vi
      .fn()
      .mockResolvedValue(Response.json({ id: 'running', messages: [], config: {} }));
    vi.stubGlobal('fetch', fetchMock);
    const store = captureStore();
    store.seedChatSnapshot('running', { messages: [{ role: 'user', content: 'ok' }], config: {} });
    store.streamCheckpoints.save('running', {
      role: 'assistant',
      parts: [{ type: 'tool', toolCallId: 'step' }],
      cursor: { runId: 'run', seq: 7 },
    });
    await store.loadChat('running', { force: true });
    expect(fetchMock).not.toHaveBeenCalled();
    await store.loadChat('running', { force: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('rechecks a fresh tool checkpoint when opening a chat', async () => {
    stubMemoryStorage();
    const fetchMock = vi.fn().mockResolvedValue(
      Response.json({
        id: 'away',
        messages: [{ role: 'assistant', content: 'Done' }],
        config: {},
      })
    );
    vi.stubGlobal('fetch', fetchMock);
    const store = captureStore();
    store.seedChatSnapshot('away', {
      messages: [
        { role: 'user', content: 'ok' },
        { role: 'assistant', content: '', parts: [{ type: 'tool', state: 'completed' }] },
      ],
      config: {},
    });
    await store.loadChat('away', { authoritative: true, preferFreshCache: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('skips network fetch when switching to a freshly seeded fork/adopt snapshot', async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-15T10:00:00Z'));
    stubMemoryStorage();

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          id: 'seeded-chat',
          title: 'Seeded',
          createdAt: '2026-12-15T10:00:00Z',
          updatedAt: '2026-12-15T10:00:00Z',
          messages: [{ role: 'user', content: 'hi' }],
          config: { model: 'm', agent: 'a', tools: [] },
        }),
        { status: 200 }
      )
    );
    vi.stubGlobal('fetch', fetchMock);

    const store = captureStore();
    store.seedChatSnapshot('seeded-chat', {
      rawMessages: [
        { role: 'user', content: 'hello' },
        { role: 'assistant', content: 'world' },
      ],
      config: { model: 'm', agent: 'a', tools: [] },
      summary: {
        id: 'seeded-chat',
        title: 'Seeded',
        createdAt: '2026-12-15T10:00:00Z',
        updatedAt: '2026-12-15T10:00:00Z',
        messageCount: 2,
      },
      pagination: { messageOffset: 0, totalMessages: 2, hasMoreMessages: false },
    });

    // Immediate non-forced switch (e.g. post-fork / post-adopt) issues zero fetches.
    await store.loadChat('seeded-chat', { force: false });
    expect(fetchMock).toHaveBeenCalledTimes(0);

    // Sidebar click with preferFreshCache inside 1500ms also reuses the fresh snapshot.
    await store.loadChat('seeded-chat', { authoritative: true, preferFreshCache: true });
    expect(fetchMock).toHaveBeenCalledTimes(0);

    // Once the TTL expires, authoritative sidebar click refreshes from server.
    vi.advanceTimersByTime(FRESH_CHAT_SNAPSHOT_TTL_MS + 10);
    await store.loadChat('seeded-chat', { authoritative: true, preferFreshCache: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('reuses in-flight loadChat for the same chatId and aborts only when switching to another chatId', async () => {
    stubMemoryStorage();
    const signals: AbortSignal[] = [];
    let resolveFirst!: (res: Response) => void;
    let resolveSecond!: (res: Response) => void;

    const fetchMock = vi.fn().mockImplementation((_url: string, init?: RequestInit) => {
      if (init?.signal) signals.push(init.signal);
      if (signals.length === 1) {
        return new Promise<Response>((resolve) => {
          resolveFirst = resolve;
        });
      }
      return new Promise<Response>((resolve) => {
        resolveSecond = resolve;
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const store = captureStore();

    // Two concurrent force loads for the same chat reuse the single in-flight request.
    const p1 = store.loadChat('chat-1', { force: true });
    const p2 = store.loadChat('chat-1', { force: true });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(signals[0].aborted).toBe(false);

    // Switching to a different chat aborts the previous chat's in-flight request.
    const p3 = store.loadChat('chat-2', { force: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(signals[0].aborted).toBe(true);
    expect(signals[1].aborted).toBe(false);

    resolveFirst(new Response('{}', { status: 200 }));
    resolveSecond(
      new Response(
        JSON.stringify({
          id: 'chat-2',
          title: 'Two',
          createdAt: '2026-12-15T10:00:00Z',
          updatedAt: '2026-12-15T10:00:00Z',
          messages: [],
          config: { model: 'm', agent: 'a', tools: [] },
        }),
        { status: 200 }
      )
    );
    await Promise.all([p1, p2, p3]);
  });
});

describe('ChatWindow tryConnect 204 and ACP permission guards', () => {
  it('does not trigger loadChat after an idle cold 204 probe, only when state needs backfill', () => {
    expect(
      shouldReloadAfterMissedLiveStream({
        wasOptimistic: false,
        attachingRunStartedElsewhere: false,
        hadAbandoned: false,
      })
    ).toBe(false);

    expect(
      shouldReloadAfterMissedLiveStream({
        wasOptimistic: true,
        attachingRunStartedElsewhere: false,
        hadAbandoned: false,
      })
    ).toBe(true);

    expect(
      shouldReloadAfterMissedLiveStream({
        wasOptimistic: false,
        attachingRunStartedElsewhere: true,
        hadAbandoned: false,
      })
    ).toBe(true);

    expect(
      shouldReloadAfterMissedLiveStream({
        wasOptimistic: false,
        attachingRunStartedElsewhere: false,
        hadAbandoned: true,
      })
    ).toBe(true);
  });

  it('skips native permission polling for ACP chats without a native approval seed', () => {
    expect(
      shouldCheckNativeChatPermissions({
        isBusStreaming: false,
        isAcpChat: true,
        hasNativeApprovalSeed: false,
      })
    ).toBe(false);

    expect(
      shouldCheckNativeChatPermissions({
        isBusStreaming: false,
        isAcpChat: true,
        hasNativeApprovalSeed: true,
      })
    ).toBe(true);

    expect(
      shouldCheckNativeChatPermissions({
        isBusStreaming: false,
        isAcpChat: false,
        hasNativeApprovalSeed: false,
      })
    ).toBe(true);

    expect(
      shouldCheckNativeChatPermissions({
        isBusStreaming: true,
        isAcpChat: false,
        hasNativeApprovalSeed: false,
      })
    ).toBe(false);
  });
});

describe('AssistantMessage ForkButton immediate loading feedback', () => {
  it('renders a disabled spinner state when isForking is true and idle icon otherwise', () => {
    const message: Message = {
      role: 'assistant',
      content: 'Ready to branch.',
      raw_message_end_index: 4,
    };

    const busyHtml = renderToStaticMarkup(
      <I18nProvider>
        <AssistantMessage
          message={message}
          messageIndex={1}
          isStreaming={false}
          isLastMessage={true}
          onFork={() => {}}
          isForking={true}
        />
      </I18nProvider>
    );
    expect(busyHtml).toContain('aria-busy="true"');
    expect(busyHtml).toContain('disabled=""');
    expect(busyHtml).toContain('animate-spin');
    expect(busyHtml).toContain('Creating…');

    const idleHtml = renderToStaticMarkup(
      <I18nProvider>
        <AssistantMessage
          message={message}
          messageIndex={1}
          isStreaming={false}
          isLastMessage={true}
          onFork={() => {}}
          isForking={false}
        />
      </I18nProvider>
    );
    expect(idleHtml).not.toContain('aria-busy="true"');
    expect(idleHtml).not.toContain('animate-spin');
    expect(idleHtml).toContain('Branch from here');
  });
});

describe('ChatList external session discovery throttle', () => {
  it('throttles focus/visibility refreshes within the 30s TTL unless forced', () => {
    expect(shouldRefreshExternalSessions(0, 1_000, false)).toBe(true);
    expect(
      shouldRefreshExternalSessions(1_000, 1_000 + EXTERNAL_SESSIONS_REFRESH_TTL_MS - 1, false)
    ).toBe(false);
    expect(
      shouldRefreshExternalSessions(1_000, 1_000 + EXTERNAL_SESSIONS_REFRESH_TTL_MS, false)
    ).toBe(true);
    expect(shouldRefreshExternalSessions(1_000, 1_005, true)).toBe(true);
  });
});

describe('resolveForkSeedConfig', () => {
  const acpSourceConfig = {
    model: 'claude-sonnet',
    agent: 'agent',
    tools: ['read_file'],
    runtime: 'acp' as const,
    acp_agent_id: 'claude-code',
    acp_agent_name: 'Claude Code',
    acp_session_id: 'sess-origin-123',
    acp_cwd: '/repo',
  };

  it('treats serverConfig as authoritative without resurrecting stripped ACP keys', () => {
    const resolved = resolveForkSeedConfig({
      sourceConfig: acpSourceConfig,
      serverConfig: {
        model: 'claude-sonnet',
        agent: 'agent',
        tools: ['read_file'],
        forked_from_chat_id: 'chat-origin',
        forked_from_chat_title: 'Origin',
        forked_from_message_index: 4,
      },
      sourceChatId: 'chat-origin',
      sourceChatTitle: 'Origin',
      messageIndex: 4,
    });

    expect(resolved.runtime).toBeUndefined();
    expect(resolved.acp_agent_id).toBeUndefined();
    expect(resolved.acp_session_id).toBeUndefined();
    expect(resolved.acp_cwd).toBeUndefined();
    expect(resolved.forked_from_chat_id).toBe('chat-origin');
  });

  it('strips chat-scoped ACP keys when building a fallback config for older backends', () => {
    const fallback = resolveForkSeedConfig({
      sourceConfig: acpSourceConfig,
      sourceChatId: 'chat-origin',
      sourceChatTitle: 'Origin',
      messageIndex: 4,
    });

    expect(fallback.runtime).toBeUndefined();
    expect(fallback.acp_agent_id).toBeUndefined();
    expect(fallback.acp_session_id).toBeUndefined();
    expect(fallback.acp_cwd).toBeUndefined();
    expect(fallback.forked_from_chat_id).toBe('chat-origin');
  });
});
