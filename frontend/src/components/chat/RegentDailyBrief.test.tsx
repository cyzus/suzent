import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { ChatStateRow } from '../../lib/chatStates';
import type { DailyBrief } from '../../lib/dailyBrief';
import { DailyBriefView } from './RegentDailyBrief';

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    locale: 'zh-CN',
    t: (key: string, values?: Record<string, string | number>) =>
      values ? `${key}:${Object.values(values).join(',')}` : key,
  }),
}));

const row = (chatId: string, extra: Partial<ChatStateRow> = {}): ChatStateRow => ({
  chatId,
  title: `Chat ${chatId}`,
  projectId: 'p',
  projectName: 'suzent',
  state: 'idle',
  waitingKind: null,
  waitingReason: null,
  summary: 'Moved forward.',
  lastActiveAt: '2027-01-01T08:00:00Z',
  resolvedAt: null,
  openTasks: 0,
  doneTasks: 0,
  ...extra,
});

describe('DailyBriefView status colors', () => {
  it('uses neutral borderless checkmarks for finished rows, idle grey for moved rows, and shared PR state colors', () => {
    const brief: DailyBrief = {
      since: new Date(2026, 11, 31, 5, 0),
      sinceYesterday: true,
      items: [
        row('done', { state: 'resolved', resolvedAt: '2027-01-01T07:00:00Z' }),
        row('review', {
          state: 'idle',
          todo: {
            id: 1,
            kind: 'review',
            title: 'Review release',
            outcome: 'PR merged and verified.',
            options: [],
            body: null,
          },
          pr: {
            number: 1149,
            title: 'Release automation',
            state: 'MERGED',
            url: 'https://github.com/cyzus/suzent/pull/1149',
          },
        }),
        row('moved', {
          state: 'idle',
          pr: {
            number: 1278,
            title: 'Open PR',
            state: 'OPEN',
            url: 'https://github.com/cyzus/suzent/pull/1278',
          },
        }),
      ],
      more: 8,
      running: 0,
      waiting: 1,
    };

    const html = renderToStaticMarkup(<DailyBriefView brief={brief} onOpenChat={() => {}} />);

    expect(html).toContain('text-neutral-500 dark:text-zinc-400');
    expect(html).toContain('<svg');
    expect(html).toContain('bg-neutral-300 dark:bg-zinc-600');
    expect(html).not.toContain('bg-emerald-500/80');
    expect(html).not.toContain('bg-brutal-green');
    expect(html).toContain('#1149');
    expect(html).toContain('text-purple-600 dark:text-purple-400');
    expect(html).toContain('#1278');
    expect(html).toContain('text-emerald-600 dark:text-emerald-400');
    expect(html).toContain('dailyBrief.more:8');
    expect(html).toContain('dailyBrief.waiting:1');
  });
});
