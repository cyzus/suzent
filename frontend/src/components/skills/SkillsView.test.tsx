import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { Skill } from '../../types/skills';
import { SkillsView } from './SkillsView';

const skills: Skill[] = [
  {
    id: 'user:mail',
    name: 'mail',
    enabled: false,
    description: 'Read and send email',
    path: '/mnt/skills/user/mail/SKILL.md',
    source: 'user',
    unavailable: { os: [], bins: ['himalaya'] },
  },
  {
    id: 'user:notes',
    name: 'notes',
    enabled: false,
    description: 'Take notes',
    path: '/mnt/skills/user/notes/SKILL.md',
    source: 'user',
    unavailable: { os: ['mac'], bins: [] },
  },
];

vi.mock('../../hooks/useSkills', () => ({
  useSkills: () => ({
    skills,
    loading: false,
    error: null,
    loadSkills: async () => {},
    reload: async () => {},
    toggle: async () => {},
  }),
}));

describe('skills that need a certain computer', () => {
  it('greys out the toggle and says why', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <SkillsView />
      </I18nProvider>
    );

    expect(html).toContain('This computer is missing himalaya');
    expect(html).toContain('Only for macOS');
    expect(html.match(/disabled=""/g)?.length).toBe(2);
  });
});
