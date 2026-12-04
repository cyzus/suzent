import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { PluginInfo } from '../../lib/api';
import { BrowsePlugins } from './BrowsePlugins';

vi.mock('../../i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}));

function plugin(overrides: Partial<PluginInfo>): PluginInfo {
  return {
    id: 'x',
    name: 'X',
    version: '1.0.0',
    description: '',
    source: 'builtin',
    aliases: [],
    hasCode: false,
    enabled: false,
    status: 'disabled',
    error: null,
    tools: [],
    commands: [],
    missing: [],
    restartRequired: false,
    ...overrides,
  };
}

function render(plugins: PluginInfo[], query = ''): string {
  return renderToStaticMarkup(
    <BrowsePlugins
      plugins={plugins}
      query={query}
      busyId={null}
      onInstall={() => {}}
      onOpen={() => {}}
    />
  );
}

describe('BrowsePlugins', () => {
  it('lists built-in plugins before community ones', () => {
    const html = render([
      plugin({ id: 'c', name: 'Zed Tools', source: 'package', hasCode: true }),
      plugin({ id: 'b', name: 'GitHub' }),
    ]);
    expect(html.indexOf('pluginsView.browse.builtIn')).toBeLessThan(
      html.indexOf('pluginsView.browse.community')
    );
    expect(html.indexOf('GitHub')).toBeLessThan(html.indexOf('Zed Tools'));
  });

  it('marks installed plugins instead of offering to install them again', () => {
    const html = render([plugin({ id: 'a', name: 'GitHub', enabled: true })]);
    expect(html).toContain('pluginsView.browse.installed');
    expect(html).not.toContain('pluginsView.browse.installNamed');
  });

  it('narrows the list to plugins matching the search', () => {
    const html = render(
      [
        plugin({ id: 'a', name: 'GitHub', description: 'Repositories and issues' }),
        plugin({ id: 'b', name: 'Notion' }),
      ],
      'issues'
    );
    expect(html).toContain('GitHub');
    expect(html).not.toContain('Notion');
  });

  it('skips a section with nothing in it', () => {
    expect(render([plugin({ id: 'a', name: 'GitHub' })])).not.toContain(
      'pluginsView.browse.community'
    );
  });
});
