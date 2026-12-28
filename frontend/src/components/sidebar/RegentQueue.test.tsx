import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { RegentQueueView } from './RegentQueue';
import type { ChatStateRow } from '../../lib/chatStates';

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    t: (key: string, values?: Record<string, number>) =>
      values?.count !== undefined ? `${key}:${values.count}` : key,
  }),
}));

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
const render = (rows: ChatStateRow[]): string =>
  renderToStaticMarkup(<RegentQueueView rows={rows} onOpenChat={() => {}} />);

describe("Regent's sidebar queue", () => {
  it('keeps one list in the order given, whatever state each thread is in', () => {
    const html = render([
      row('a'),
      row('b', { state: 'idle', waitingKind: null }),
      row('c', { waitingKind: 'approval' }),
      row('d', { state: 'running', waitingKind: null }),
    ]);
    const order = ['a', 'b', 'c', 'd'].map((id) => html.indexOf(`>Chat ${id}<`));
    expect(order.every((at) => at > 0)).toBe(true);
    expect([...order].sort((x, y) => x - y)).toEqual(order);
    expect(html).toContain('chatBoard.reason.approval');
  });

  it('folds quiet threads but never a waiting or running one', () => {
    const quiet = Array.from({ length: 12 }, (_, n) =>
      row(`q${n + 1}`, { state: 'idle', waitingKind: null })
    );
    const html = render([...quiet, row('late'), row('busy', { state: 'running' })]);
    expect(html).toContain('>Chat q10<');
    expect(html).not.toContain('>Chat q11<');
    expect(html).toContain('>Chat late<');
    expect(html).toContain('>Chat busy<');
    expect(html).toContain('chatList.regentQueue.showMore:2');
  });

  it("shows where a thread's pull request stands, whatever the thread's state", () => {
    const pr = { number: 7, state: 'MERGED', url: 'https://github.com/o/r/pull/7' };
    const html = render([row('a', { state: 'idle', waitingKind: null, pr })]);
    expect(html).toContain('#7');
    expect(html).toContain('status.gitPrMerged');
  });

  it('leaves what a thread needs to the to-do panel, with the reason as a tooltip', () => {
    const html = render([row('a', { waitingReason: 'Keep the old field?', summary: 'Done' })]);
    expect(html).toContain('title="Chat a\nKeep the old field?"');
    expect(html).not.toContain('>Keep the old field?<');
  });

  it('marks the thread open beside Regent', () => {
    const html = renderToStaticMarkup(
      <RegentQueueView rows={[row('a')]} onOpenChat={() => {}} activePeekChatId="a" />
    );
    expect(html).toContain('aria-current="true"');
  });

  it('distinguishes an approval from a question and an ordinary wait', () => {
    expect(render([row('a', { waitingKind: 'approval' })])).toContain('bg-brutal-yellow');
    expect(render([row('a', { waitingKind: 'question' })])).toContain('bg-brutal-yellow');
    expect(render([row('a', { state: 'running', waitingKind: null })])).toContain('bg-brutal-blue');
    for (const waitingKind of ['reply', 'task'] as const) {
      expect(render([row('a', { waitingKind })])).toContain('border-2 border-neutral-500');
    }
  });

  it('filters threads by controlled projectFilter', () => {
    const html = renderToStaticMarkup(
      <RegentQueueView
        rows={[
          row('a', { projectId: 'p1', projectName: 'Alpha' }),
          row('b', { projectId: 'p2', projectName: 'Beta' }),
        ]}
        projectFilter="p2"
        onOpenChat={() => {}}
      />
    );
    expect(html).toContain('Chat b');
    expect(html).not.toContain('Chat a');
  });
});
