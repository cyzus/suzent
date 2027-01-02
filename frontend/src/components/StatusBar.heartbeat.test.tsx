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
    config: { heartbeat_enabled: false },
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
      setRunning: vi.fn(),
      setStatus: vi.fn(),
      setChatStatus: vi.fn(),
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

describe('StatusBar HeartbeatWidget (non-interactive EKG pulse)', () => {
  beforeEach(() => {
    mockChatStatus = {};
  });

  it('stays hidden when Regent heartbeat is disabled', () => {
    mockChatStatus = { [FOCAL_CHAT_ID]: { ...baseStatus, enabled: false } };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).not.toContain('ekg-active-wave');
    expect(html).not.toContain('ekg-flatline');
    expect(html).not.toContain('<button');
  });

  it('renders the animated pixel heart + EKG wave without a clickable popover while idle', () => {
    mockChatStatus = { [FOCAL_CHAT_ID]: baseStatus };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('ekg-active-wave');
    expect(html).not.toContain('<button');
    expect(html).not.toContain('aria-haspopup="dialog"');
    expect(html).not.toContain('chatWindow.heartbeatRunningShort');
  });

  it('speeds up the EKG wave and shows the running label while executing', () => {
    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        is_running: true,
      },
    };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('pixel-heart-beat-fast');
    expect(html).toContain('ekg-active-wave [animation-duration:1.5s]');
    expect(html).toContain('chatWindow.heartbeatRunningShort');
    expect(html).not.toContain('<button');
  });

  it('shows the failure label in red when Regent heartbeat has an unresolved error', () => {
    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        last_error: 'status_code: 404, model is no longer available',
        last_outcome: 'error',
      },
    };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('chatWindow.heartbeatFailed');
    expect(html).toContain('text-red-600');
    expect(html).not.toContain('<button');
  });

  it('shows a flatline and paused label when Regent heartbeat is enabled but global runner is off', () => {
    mockChatStatus = {
      [FOCAL_CHAT_ID]: {
        ...baseStatus,
        runner_enabled: false,
      },
    };
    const html = renderToStaticMarkup(<StatusBar inline />);
    expect(html).toContain('ekg-flatline');
    expect(html).toContain('chatWindow.heartbeatPaused');
    expect(html).not.toContain('<button');
  });
});
