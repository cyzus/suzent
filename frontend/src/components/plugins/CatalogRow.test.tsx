import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider, useI18n } from '../../i18n';
import type { Skill } from '../../types/skills';
import { skillItem } from './catalog';
import { CatalogRow } from './CatalogRow';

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

function Rows(): React.ReactElement {
  const { t } = useI18n();
  return (
    <>
      {skills.map((skill) => (
        <CatalogRow
          key={skill.id}
          item={skillItem(skill, t)}
          busy={false}
          toggleLabel={skill.name}
          onOpen={() => {}}
          onToggle={() => {}}
        />
      ))}
    </>
  );
}

describe('skills that need a certain computer', () => {
  it('greys out the switch and says why', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <Rows />
      </I18nProvider>
    );

    expect(html).toContain('This computer is missing himalaya');
    expect(html).toContain('Only for macOS');
    expect(html.match(/disabled=""/g)?.length).toBe(2);
  });
});
