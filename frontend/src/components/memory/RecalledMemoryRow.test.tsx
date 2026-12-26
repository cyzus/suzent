import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { tForLocale } from '../../i18n';
import type { RecalledMemory } from '../../types/memory';
import { RecalledMemoryRow } from './RecalledMemoryRow';

vi.mock('../../hooks/useChatStore', () => ({ useChatStore: () => ({ loadChat: vi.fn() }) }));
vi.mock('../../hooks/useEventBus', () => ({ isChatRunning: () => false }));
vi.mock('../../i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../i18n')>()),
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) => tForLocale('en', key, params),
    locale: 'en',
  }),
}));

const fact: RecalledMemory = {
  id: 'm1',
  content: 'Likes rain',
  category: 'preference',
  kind: 'user',
  page: null,
  editable: true,
  used: true,
  lesson: null,
};

const render = (memory: RecalledMemory, startOpen = true): string =>
  renderToStaticMarkup(
    <RecalledMemoryRow memory={memory} chatId="c1" onOpenNote={vi.fn()} startOpen={startOpen} />
  );

describe('RecalledMemoryRow', () => {
  it('is one plain line until opened', () => {
    const html = render({ ...fact, content: 'Likes **rain**' }, false);
    expect(html).toContain('Likes rain');
    expect(html).toContain('Drawn on');
    expect(html).not.toContain('aria-label="Edit"');
  });

  it('lets a fact be corrected or deleted, and says when the reply drew on it', () => {
    const html = render(fact);
    expect(html).toContain('About you · Drawn on');
    expect(html).toContain('aria-label="Edit"');
    expect(html).toContain('aria-label="Delete"');
    expect(render({ ...fact, used: false })).not.toContain('Drawn on');
  });

  it('sends an excerpt to its page instead', () => {
    const html = render({
      ...fact,
      page: '1_Projects/Garden.md',
      editable: false,
      content: '# Garden\n\nTomatoes',
    });
    expect(html).toContain('Open “Garden”');
    expect(html).toContain('Tomatoes');
    expect(html).not.toContain('<h1');
    expect(html).not.toContain('aria-label="Edit"');
  });

  it('shows a learned lesson with its date and conversation', () => {
    const html = render({
      ...fact,
      page: '2_Wiki/Experience/ci.md',
      editable: false,
      lesson: {
        id: 'l1',
        content: 'Sync before testing',
        detail: '',
        page: '2_Wiki/Experience/ci.md',
        learned_at: '2026-10-20T03:00:00+00:00',
        sources: [{ chat_id: 'c2', title: 'Fix CI', turn: 4, date: null, note: '' }],
      },
    });
    expect(html).toContain('Lesson · Drawn on · October 20');
    expect(html).toContain('From “Fix CI”');
  });
});
