import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryDetails } from './MemorySummary';
import { savedFactKey, type MemorySection } from '../../hooks/useMemorySection';
import { tForLocale } from '../../i18n';

vi.mock('../../hooks/useDreamStatus', () => ({
  useDreamStatus: () => ({ status: null, loading: true }),
}));
vi.mock('../../i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../i18n')>()),
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) => tForLocale('en', key, params),
    locale: 'en',
  }),
}));

const active: MemorySection = {
  enabled: true,
  extracting: false,
  fresh: new Set(),
  activity: {
    recalled: null,
    saved: [
      {
        date: '2026-10-20',
        time: '14:02',
        category: 'preference',
        kind: 'user',
        content: 'Prefers warm grey themes after all',
        revision: true,
      },
    ],
  },
};

describe('MemorySummary', () => {
  it('lists what the chat saved and the organize hint', () => {
    const html = renderToStaticMarkup(<MemoryDetails section={active} />);
    expect(html).toContain('Updated');
    expect(html).toContain('Prefers warm grey themes after all');
    expect(html).toContain('Organizing');
    expect(html).not.toContain('Open memory');
  });

  it('keeps only the newest saved facts and counts the rest', () => {
    const fact = active.activity!.saved[0];
    const busy: MemorySection = {
      ...active,
      activity: {
        ...active.activity!,
        saved: [1, 2, 3, 4, 5].map((n) => ({ ...fact, content: `Fact ${n}`, revision: false })),
      },
    };
    const html = renderToStaticMarkup(<MemoryDetails section={busy} />);
    expect(html).toContain('Saved recently');
    expect(html).toContain('Fact 3');
    expect(html).not.toContain('Fact 4');
    expect(html).toContain('5 saved in this chat');
  });

  it('marks facts saved since the chat was opened', () => {
    const fact = active.activity!.saved[0];
    const html = renderToStaticMarkup(
      <MemoryDetails section={{ ...active, fresh: new Set([savedFactKey(fact)]) }} />
    );
    expect(html).toContain('>New<');
    expect(html).toContain('bg-brutal-blue');
  });

  it('says when the chat is still saving', () => {
    const quiet: MemorySection = {
      enabled: true,
      extracting: true,
      fresh: new Set(),
      activity: { recalled: { items: [], updated_at: null }, saved: [] },
    };
    const html = renderToStaticMarkup(<MemoryDetails section={quiet} />);
    expect(html).toContain('Saving...');
    expect(html).not.toContain('Nothing saved yet');
  });

  it('shows only that memory is off when disabled', () => {
    const off: MemorySection = { ...active, enabled: false };
    expect(renderToStaticMarkup(<MemoryDetails section={off} />)).toBe('');
  });
});
