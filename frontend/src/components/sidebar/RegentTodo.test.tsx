import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { ChatStateRow, ChatTodo, NextStep } from '../../lib/chatStates';
import { ChatTodoChoices, RegentTodoView } from './RegentTodo';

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

const render = (rows: ChatStateRow[], projectFilter = '', nextSteps: NextStep[] = []): string =>
  renderToStaticMarkup(
    <RegentTodoView
      rows={rows}
      nextSteps={nextSteps}
      projectFilter={projectFilter}
      onOpenChat={() => {}}
      onResolve={() => {}}
    />
  );

describe("Regent's to-do panel", () => {
  it('keeps the daily brief folded at the bottom once it has left the chat', () => {
    const moved = row('moved', { state: 'idle', lastActiveAt: new Date().toISOString() });
    const panel = (briefSince: Date | null): string =>
      renderToStaticMarkup(
        <RegentTodoView
          rows={[row('a'), moved]}
          briefSince={briefSince}
          onOpenChat={() => {}}
          onResolve={() => {}}
        />
      );
    expect(panel(null)).not.toContain('dailyBrief');
    const html = panel(new Date(Date.now() - 3 * 24 * 60 * 60 * 1000));
    expect(html.indexOf('dailyBrief.since')).toBeGreaterThan(html.indexOf('Chat a'));
    expect(html).not.toContain('Chat moved');
  });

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

  const todo: ChatTodo = {
    id: 1,
    kind: 'decide',
    title: 'Which layout?',
    outcome: 'Only this screen changes.',
    options: ['Use B', 'Use A'],
    body: { type: 'kv', entries: [{ label: 'iOS build', value: 'not run' }] },
  };

  it('offers complete replies in the transcript only when there are choices', () => {
    const renderChoices = (options: string[]): string =>
      renderToStaticMarkup(
        <ChatTodoChoices
          todo={{ ...todo, options }}
          answer={{ busy: false, failed: false, send: vi.fn() }}
          onEdit={vi.fn()}
        />
      );
    expect(renderChoices([])).toBe('');
    const long = 'long'.repeat(80);
    const html = renderChoices([long]);
    expect(html).toContain(long);
    expect(html).toContain('line-clamp-2');
    expect(html).toContain(todo.title);
  });

  it('disables every choice while sending and shows failures for retry', () => {
    const choices = (busy: boolean, failed: boolean): string =>
      renderToStaticMarkup(
        <ChatTodoChoices todo={todo} answer={{ busy, failed, send: vi.fn() }} onEdit={vi.fn()} />
      );
    expect(choices(true, false).match(/disabled=""/g)).toHaveLength(todo.options.length);
    const retry = choices(false, true);
    expect(retry).not.toContain('disabled=""');
    expect(retry).toContain('sidebar.regentTodo.sendFailed');
  });

  it('answers from the card, with what to look at above the options', () => {
    const html = render([row('a', { todo })]);
    const order = ['Which layout?', 'not run', 'Only this screen changes.', 'Use B', 'Use A'];
    const at = order.map((text) => html.indexOf(text));
    expect(at).not.toContain(-1);
    expect(at).toEqual([...at].sort((left, right) => left - right));
  });

  it('puts finished work in its own section, below what waits', () => {
    const html = render([
      row('a', { state: 'idle', waitingKind: null, todo: { ...todo, kind: 'review' } }),
      row('b', { waitingReason: 'Run it?' }),
    ]);
    expect(html.indexOf('Run it?')).toBeLessThan(html.indexOf('sidebar.regentTodo.review'));
    expect(
      render([row('a', { state: 'idle', waitingKind: null, todo: { ...todo, kind: 'review' } })])
    ).toContain('sidebar.regentTodo.seen');
  });

  it('offers what Regent suggests last, and only for the project in view', () => {
    const nextSteps = [
      { id: 1, title: 'Run the iOS build', why: 'Skipped', projectId: 'p', projectName: 'suzent' },
      { id: 2, title: 'Elsewhere', why: 'Other', projectId: 'q', projectName: 'other' },
    ];
    const html = render([row('a')], 'p', nextSteps);
    expect(html.indexOf('Chat a')).toBeLessThan(html.indexOf('Run the iOS build'));
    expect(html).not.toContain('Elsewhere');
    expect(render([], '', nextSteps)).toContain('sidebar.regentTodo.start');
  });

  it('says so when nothing waits', () => {
    expect(render([row('a', { state: 'idle' })])).toContain('sidebar.regentTodo.emptyTitle');
  });
});
