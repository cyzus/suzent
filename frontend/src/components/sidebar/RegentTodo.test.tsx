import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { ChatStateRow } from '../../lib/chatStates';
import { RegentTodoView } from './RegentTodo';

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    locale: 'en-US',
    t: (key: string, values?: Record<string, string | number>) =>
      values ? `${key}:${Object.values(values).join(',')}` : key,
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

const render = (rows: ChatStateRow[], projectFilter = ''): string =>
  renderToStaticMarkup(
    <RegentTodoView
      rows={rows}
      projectFilter={projectFilter}
      onOpenChat={() => {}}
      onResolve={() => {}}
    />
  );

describe("Regent's to-do panel", () => {
  it('lists only what waits on the user, blocking ones first and the first one open', () => {
    const html = render([
      row('a', { waitingReason: 'Which layout?' }),
      row('b', { waitingKind: 'approval', waitingReason: 'Run the migration?' }),
      row('c', { state: 'running', waitingKind: null, summary: 'Building' }),
    ]);
    expect(html.indexOf('Run the migration?')).toBeLessThan(html.indexOf('Which layout?'));
    expect(html).not.toContain('Building');
    expect(html.match(/aria-expanded="true"/g)).toHaveLength(1);
    expect(html).toContain('sidebar.regentTodo.open.approval');
  });

  it('offers "handled" only where resolving is allowed', () => {
    expect(render([row('a')])).toContain('sidebar.regentTodo.handled');
    expect(render([row('a', { waitingKind: 'question' })])).not.toContain(
      'sidebar.regentTodo.handled'
    );
  });

  it('says so when nothing waits', () => {
    expect(render([row('a', { state: 'idle' })])).toContain('sidebar.regentTodo.emptyTitle');
  });
});
