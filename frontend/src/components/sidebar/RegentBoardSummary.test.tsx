import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import {
  chatStateGroupMark,
  chatStateRowMark,
  type ChatStateRow,
  type ChatStates,
} from '../../lib/chatStates';

let states: ChatStates | null = null;

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    t: (key: string, values?: Record<string, number>) =>
      values?.count !== undefined ? `${key}:${values.count}` : key,
  }),
}));
vi.mock('../../hooks/useChatStates', () => ({
  useChatStates: () => ({ states, failed: false }),
}));

const { RegentBoardCounts, RegentBoardList } = await import('./RegentBoardSummary');

const row = (chatId: string, extra: Partial<ChatStateRow> = {}): ChatStateRow => ({
  chatId,
  title: `Chat ${chatId}`,
  projectId: 'p',
  projectName: 'suzent',
  state: 'waiting',
  waitingKind: 'reply',
  waitingReason: null,
  summary: null,
  lastActiveAt: null,
  resolvedAt: null,
  openTasks: 0,
  doneTasks: 0,
  ...extra,
});

describe('RegentBoardSummary status marks', () => {
  it('maps board rows and group summaries to canonical ChatStatusMark kinds', () => {
    expect(chatStateRowMark(row('a', { waitingKind: 'approval' }))).toBe('approval');
    expect(chatStateRowMark(row('b', { waitingKind: 'question' }))).toBe('question');
    expect(chatStateRowMark(row('c', { waitingKind: 'reply' }))).toBe('reply');
    expect(chatStateRowMark(row('d', { waitingKind: 'task' }))).toBe('task');
    expect(chatStateRowMark(row('e', { waitingKind: null }))).toBe('reply');
    expect(chatStateRowMark(row('f', { state: 'running', waitingKind: null }))).toBe('running');
    expect(chatStateRowMark(row('g', { state: 'idle', waitingKind: null }))).toBe('idle');
    expect(chatStateRowMark(row('h', { state: 'resolved', waitingKind: null }))).toBe('resolved');

    expect(chatStateGroupMark('waiting', [row('a', { waitingKind: 'reply' })])).toBe('reply');
    expect(
      chatStateGroupMark('waiting', [
        row('a', { waitingKind: 'reply' }),
        row('b', { waitingKind: 'question' }),
      ])
    ).toBe('approval');
    expect(chatStateGroupMark('running', [])).toBe('running');
    expect(chatStateGroupMark('idle', [])).toBe('idle');
    expect(chatStateGroupMark('resolved', [])).toBe('resolved');
  });

  it('uses grey-outlined squares in counts when waiting chats are only ordinary replies', () => {
    states = {
      chats: [
        row('a', { waitingKind: 'reply' }),
        row('b', { waitingKind: 'task' }),
        row('c', { state: 'idle', waitingKind: null }),
      ],
      counts: { waiting: 2, running: 0, idle: 1, resolved: 0 },
    };
    const html = renderToStaticMarkup(<RegentBoardCounts />);
    expect(html).toContain('rounded-xs border-2 border-neutral-500');
    expect(html).toContain('bg-neutral-300');
    expect(html).not.toContain('bg-brutal-yellow');
    expect(html).not.toContain('rounded-full');
  });

  it('lights up waiting counts yellow only when at least one chat needs approval or an answer', () => {
    states = {
      chats: [
        row('a', { waitingKind: 'reply' }),
        row('b', { waitingKind: 'approval' }),
        row('c', { state: 'running', waitingKind: null }),
        row('d', { state: 'resolved', waitingKind: null }),
      ],
      counts: { waiting: 2, running: 1, idle: 0, resolved: 1 },
    };
    const html = renderToStaticMarkup(<RegentBoardCounts />);
    expect(html).toContain('bg-brutal-yellow ring-1 ring-inset ring-black/25');
    expect(html).toContain('bg-brutal-blue motion-safe:animate-pulse dark:bg-blue-400');
    expect(html).toContain('text-neutral-500 dark:text-zinc-400');
    expect(html).toContain('<svg');
  });

  it('renders RegentBoardList with ChatStatusMark and sorts blocking waits before ordinary waits and running', () => {
    states = {
      chats: [
        row('reply-1', { waitingKind: 'reply' }),
        row('running-1', { state: 'running', waitingKind: null }),
        row('approval-1', { waitingKind: 'approval' }),
        row('idle-1', { state: 'idle', waitingKind: null }),
      ],
      counts: { waiting: 2, running: 1, idle: 1, resolved: 0 },
    };
    const html = renderToStaticMarkup(<RegentBoardList onOpenChat={() => {}} />);
    expect(html.indexOf('Chat approval-1')).toBeLessThan(html.indexOf('Chat reply-1'));
    expect(html.indexOf('Chat reply-1')).toBeLessThan(html.indexOf('Chat running-1'));
    expect(html).not.toContain('Chat idle-1');
    expect(html).toContain('bg-brutal-yellow ring-1 ring-inset ring-black/25');
    expect(html).toContain('border-2 border-neutral-500');
    expect(html).toContain('bg-brutal-blue motion-safe:animate-pulse dark:bg-blue-400');
    expect(html).not.toContain('rounded-full');
  });
});
