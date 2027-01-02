import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { StatusBar } from './StatusBar';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import type { HeartbeatStatus } from '../lib/api';

let mockChatStatus: Record<string, HeartbeatStatus> = {};

vi.mock('../i18n', () => ({
  useI18n: () => ({
    locale: 'en-US',
    t: (key: string) => key,
  }),
}));

vi.mock('../hooks/useChatStore', () => ({
  useChatCoreStore: () => ({
    currentChatId: FOCAL_CHAT_ID,
    config: { heartbeat_enabled: true },
    chats: [],
    pinnedChats: [],
    loadedChatMetadata: {},
    loadChat: vi.fn(),
  }),
}));

vi.mock('../hooks/useHeartbeatRunning', () => ({
  useHeartbeatRunning: (selector?: (state: any) => any) => {
    const state = {
      inFlight: false,
      inFlightChatId: null,
      loopRunning: true,
      lastPingAt: null,
      statusError: null,
      chatStatus: mockChatStatus,
      pendingRegentHeartbeatNav: false,
      setRunning: vi.fn(),
      setStatus: vi.fn(),
      setChatStatus: vi.fn(),
      requestRegentHeartbeatNav: vi.fn(),
      clearRegentHeartbeatNav: vi.fn(),
    };
    return selector ? selector(state) : state;
  },
}));

vi.mock('../hooks/useDreamStatus', () => ({
  useDreamStatus: () => ({
    status: null,
    loading: false,
    error: null,
  }),
}));

vi.mock('../hooks/useSubAgentStatus', () => ({
  useSubAgentStatus: () => ({
    activeTasks: [],
  }),
}));

vi.mock('../hooks/useEventBus', () => ({
  isChatRunning: () => false,
  useEventBus: () => ({
    memoryChats: new Set<string>(),
  }),
}));

const baseStatus: HeartbeatStatus = {
  enabled: true,
  running: true,
  runner_enabled: true,
  is_running: false,
  chat_busy: false,
  interval_minutes: 30,
  last_run_at: '2027-01-02T09:00:00Z',
  next_run_at: '2027-01-02T09:30:00Z',
  last_result: null,
  last_error: null,
  last_outcome: 'ok',
  last_outcome_reason: null,
};

describe('StatusBar HeartbeatWidget (Plan B: idle-hidden)', () => {
  beforeEach(() => {
    mockChatStatus = {};
  });

  it('stays hidden in the top bar when Regent heartbeat is idle/ok or skipped', () => {
    mockChatStatus = { [FOCAL_CHAT_ID]: baseStatus };
    const okHtml = renderToStaticMarkup(<StatusBar inline />);
    expect(okHtml).not.toContain('chatWindow.heartbeatRunningShort');
    expect(okHtml).not.toContain('chatWindow.heartbeatFailed');
    expect(okHtml).not.toContain('chatWindow.heartbeatPaused');

    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        last_outcome: 'skipped',
        last_outcome_reason: 'no_new_findings',
      },
    };
    const skippedHtml = renderToStaticMarkup(<StatusBar inline />);
    expect(skippedHtml).not.toContain('chatWindow.heartbeatRunningShort');
    expect(skippedHtml).not.toContain('chatWindow.heartbeatFailed');
    expect(skippedHtml).not.toContain('chatWindow.heartbeatPaused');
  });

  it('surfaces the running badge while a Regent heartbeat check-in is executing', () => {
    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        is_running: true,
      },
    };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('chatWindow.heartbeatRunningShort');
  });

  it('surfaces the failure badge when Regent heartbeat has an unresolved error', () => {
    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        last_error: 'status_code: 404, model is no longer available',
        last_outcome: 'error',
      },
    };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('chatWindow.heartbeatFailed');
  });

  it('surfaces the paused badge when Regent heartbeat is enabled but global runner is off', () => {
    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        runner_enabled: false,
      },
    };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('chatWindow.heartbeatPaused');
  });
});
