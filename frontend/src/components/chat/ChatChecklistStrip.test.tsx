import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import type { Task } from '../../types/api';
import { ChatChecklistStrip } from './ChatChecklistStrip';
import { buildChatChecklist } from './chatChecklist';

beforeAll(() => vi.stubGlobal('navigator', { language: 'en', languages: ['en'] }));
afterAll(() => vi.unstubAllGlobals());

const item = (id: number, status: Task['status'], extra: Partial<Task> = {}): Task => ({
  id,
  projectId: 'p',
  kind: 'step',
  title: `Item ${id}`,
  description: '',
  status,
  blocks: [],
  blockedBy: [],
  ...extra,
});
const waiting = item(9, 'blocked', { kind: 'task', waitingKind: 'user' });

describe('buildChatChecklist', () => {
  it('sorts steps into done, current and next, with waits kept apart', () => {
    const list = buildChatChecklist([
      waiting,
      item(3, 'pending'),
      item(1, 'completed'),
      item(2, 'in_progress'),
      item(4, 'cancelled'),
    ]);
    expect(list?.waiting.map((t) => t.id)).toEqual([9]);
    expect(list?.completed.map((t) => t.id)).toEqual([1]);
    expect(list?.current?.id).toBe(2);
    expect(list?.pending.map((t) => t.id)).toEqual([3]);
    expect(list?.all.map((t) => t.id)).toEqual([1, 2, 3, 9]);
  });

  it('goes away once every step is done, except for what waits on the user', () => {
    const done = [item(1, 'completed'), item(2, 'cancelled')];
    expect(buildChatChecklist(done)).toBeNull();
    expect(buildChatChecklist([...done, waiting])?.all).toEqual([waiting]);
  });

  it('leaves out durable tasks the user has nothing to do for', () => {
    const task = { kind: 'task' as const };
    expect(
      buildChatChecklist([
        item(1, 'in_progress', task),
        item(2, 'blocked', { ...task, waitingKind: 'dependency' }),
      ])
    ).toBeNull();
  });

  it('keeps a second running step instead of dropping it', () => {
    const list = buildChatChecklist([item(1, 'in_progress'), item(2, 'in_progress')]);
    expect(list?.current?.id).toBe(1);
    expect(list?.pending.map((t) => t.id)).toEqual([2]);
  });
});

describe('ChatChecklistStrip', () => {
  const render = (tasks: Task[], running = true): string =>
    renderToStaticMarkup(
      <I18nProvider>
        <ChatChecklistStrip tasks={tasks} running={running} onAnswer={vi.fn()} />
      </I18nProvider>
    );

  it('is one closed line with the current step and the count', () => {
    const html = render([item(1, 'completed'), item(2, 'in_progress'), waiting]);
    expect(html).toContain('Item 2');
    expect(html).not.toContain('Item 1');
    expect(html).toContain('1/3');
    expect(html).toContain('1 waiting on you');
    expect(html).toContain('aria-expanded="false"');
  });

  it('spins only while the agent is working', () => {
    expect(render([item(1, 'in_progress')])).toContain('animate-spin');
    expect(render([item(1, 'in_progress')], false)).not.toContain('animate-spin');
  });

  it('renders nothing without steps', () => {
    expect(render([])).toBe('');
  });
});
