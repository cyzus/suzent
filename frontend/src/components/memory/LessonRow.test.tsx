import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { tForLocale } from '../../i18n';
import type { LearnedLesson } from '../../types/memory';
import { LessonRow } from './LessonRow';

vi.mock('../../hooks/useChatStore', () => ({ useChatStore: () => ({ loadChat: vi.fn() }) }));
vi.mock('../../hooks/useEventBus', () => ({ isChatRunning: () => false }));
vi.mock('../../i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../i18n')>()),
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) => tForLocale('en', key, params),
    locale: 'en',
  }),
}));

const lesson: LearnedLesson = {
  id: 'l1',
  content: 'Sync before testing',
  detail: '- tried: pytest alone',
  page: '2_Wiki/Experience/ci.md',
  learned_at: '2026-10-20T03:00:00+00:00',
  sources: [{ chat_id: 'c1', title: 'Fix CI', turn: 4, date: '2026-10-19', note: 'pytest failed' }],
};

describe('LessonRow', () => {
  it('leads with the lesson and its conversation', () => {
    const html = renderToStaticMarkup(<LessonRow lesson={lesson} onOpenNote={vi.fn()} />);
    expect(html).toContain('Sync before testing');
    expect(html).toContain('From “Fix CI”');
    expect(html).not.toContain('pytest alone');
    expect(html).not.toContain('Withdraw');
  });

  it('opens to what was tried and a way to take it back', () => {
    const html = renderToStaticMarkup(<LessonRow lesson={lesson} onOpenNote={vi.fn()} startOpen />);
    expect(html).toContain('pytest alone');
    expect(html).toContain('Open page');
    expect(html).toContain('Withdraw');
  });

  it('leaves out a link to the chat already open', () => {
    const html = renderToStaticMarkup(<LessonRow lesson={lesson} currentChatId="c1" startOpen />);
    expect(html).not.toContain('Fix CI');
    expect(html).not.toContain('Open page');
  });
});
