import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { tForLocale } from '../../i18n';
import type { ContextBreakdown } from '../../types/contextUsage';
import type { RepositoryContextResponse } from '../../types/memory';
import {
  LoadedContextBody,
  countLoadedContextItems,
  extractLoadedSkillNames,
} from './LoadedContextSummary';

vi.mock('../../i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../i18n')>()),
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) => tForLocale('en', key, params),
    locale: 'en',
  }),
}));

const sampleRepoContext: RepositoryContextResponse = {
  project: {
    projectId: 'p1',
    projectName: 'Suzent',
    content: '# Project context',
    exists: true,
    path: 'C:/Users/cyzus/.suzent/sandbox/projects/suzent/context.md',
    virtualPath: '/project/context.md',
  },
  instructions: [
    {
      name: 'CLAUDE.md',
      content: 'Use pytest',
      source: 'working',
      path: 'D:/workspace/suzent/CLAUDE.md',
      virtualPath: null,
    },
    {
      name: 'AGENTS.md',
      content: 'Follow repo rules',
      source: 'repository',
      path: 'D:/workspace/suzent/AGENTS.md',
      virtualPath: null,
    },
  ],
};

describe('LoadedContextSummary', () => {
  it('extracts deduplicated skill names and ignores catalog hooks and internal placeholders', () => {
    const breakdown: ContextBreakdown = {
      method: 'character_estimate',
      categories: [
        {
          id: 'skills',
          tokens: 500,
          items: [
            { name: 'skills_reminder_hook', tokens: 120 },
            { name: 'skill_invocation', tokens: 100 },
            { name: 'skill_execute', tokens: 40 },
            { name: 'notebook', tokens: 200 },
            { name: 'frontend-design', tokens: 150 },
            { name: 'notebook', tokens: 50 },
          ],
        },
      ],
      deferred: [],
      estimated_tokens: 500,
      reserve_tokens: 100,
      measured_input_tokens: 500,
      has_unmeasured_media: false,
    };
    expect(extractLoadedSkillNames(breakdown)).toEqual(['notebook', 'frontend-design']);
  });

  it('renders project context, repository instructions, loaded skills, and active memory counts', () => {
    const html = renderToStaticMarkup(
      <LoadedContextBody
        repoContext={sampleRepoContext}
        skills={['notebook']}
        memorySection={{
          enabled: true,
          extracting: false,
          fresh: new Set(),
          activity: {
            recalled: {
              items: [{ id: '1', content: 'fact' }],
              updated_at: '2026-12-11T00:00:00Z',
            },
            saved: [],
          },
        }}
      />
    );
    expect(html).toContain('context.md');
    expect(html).toContain('CLAUDE.md');
    expect(html).toContain('AGENTS.md');
    expect(html).toContain('notebook');
    expect(html).toContain('1 recalled');
    expect(html).not.toContain('Used this turn');
    expect(
      countLoadedContextItems({
        repoContext: sampleRepoContext,
        skills: ['notebook'],
        memorySection: null,
      })
    ).toBe(4);
  });

  it('reveals recalled memories and saved facts when the Memory row is expanded', () => {
    const html = renderToStaticMarkup(
      <LoadedContextBody
        repoContext={sampleRepoContext}
        skills={[]}
        defaultMemoryOpen
        memorySection={{
          enabled: true,
          extracting: false,
          fresh: new Set(['2026-12-11-10:00-Prefers Git at the bottom']),
          activity: {
            recalled: {
              items: [{ id: 'm1', content: 'Uses dark neutral theme' }],
              updated_at: '2026-12-11T00:00:00Z',
            },
            saved: [
              {
                date: '2026-12-11',
                time: '10:00',
                category: 'preference',
                kind: 'user',
                content: 'Prefers Git at the bottom',
                revision: false,
              },
            ],
          },
        }}
      />
    );
    expect(html).toContain('Used this turn');
    expect(html).toContain('Uses dark neutral theme');
    expect(html).toContain('Saved recently');
    expect(html).toContain('Prefers Git at the bottom');
    expect(html).toContain('New');
  });

  it('omits empty memory activity and returns null when nothing is loaded', () => {
    const html = renderToStaticMarkup(
      <LoadedContextBody
        repoContext={null}
        skills={[]}
        memorySection={{
          enabled: true,
          extracting: false,
          fresh: new Set(),
          activity: { recalled: { items: [], updated_at: null }, saved: [] },
        }}
      />
    );
    expect(html).toBe('');
    expect(
      countLoadedContextItems({
        repoContext: null,
        skills: [],
        memorySection: {
          enabled: true,
          extracting: false,
          fresh: new Set(),
          activity: { recalled: { items: [], updated_at: null }, saved: [] },
        },
      })
    ).toBe(0);
  });
});
