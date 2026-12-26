import { describe, expect, it } from 'vitest';
import type { PluginInfo } from '../../lib/api';
import { compareItems, connectionItem, matchesQuery, pluginItem, skillItem } from './catalog';

const t = (key: string, params?: Record<string, unknown>): string =>
  params ? `${key}:${JSON.stringify(params)}` : key;

function plugin(overrides: Partial<PluginInfo> = {}): PluginInfo {
  return {
    id: 'github',
    name: 'GitHub',
    version: '1.0.0',
    description: 'Work with repositories',
    source: 'builtin',
    aliases: [],
    hasCode: false,
    enabled: true,
    status: 'loaded',
    error: null,
    tools: [],
    commands: [],
    missing: [],
    restartRequired: false,
    ...overrides,
  };
}

describe('pluginItem', () => {
  it('asks for sign-in while a connected service is not signed in', () => {
    const item = pluginItem(
      plugin({
        integrations: [
          { id: 'gh', name: 'GitHub', auth: 'token', connected: false, tokenHelpUrl: null },
        ],
      }),
      t
    );
    expect(item.warning).toBe('pluginsView.warnings.needsSignIn');
    expect(item.meta).toContain('pluginsView.meta.connection');
  });

  it('does not nag about a plugin that is off', () => {
    const item = pluginItem(plugin({ enabled: false, missing: ['ffmpeg'] }), t);
    expect(item.warning).toBeNull();
  });

  it('reports a load error even when the plugin is off', () => {
    const item = pluginItem(plugin({ enabled: false, status: 'error', error: 'boom' }), t);
    expect(item.warning).toBe('boom');
  });
});

describe('skillItem', () => {
  it('locks the switch and says why for a skill this computer cannot run', () => {
    const item = skillItem(
      {
        id: 's',
        name: 'imessage',
        enabled: false,
        path: '/s',
        unavailable: { os: ['mac'], bins: [] },
      },
      t
    );
    expect(item.toggleable).toBe(false);
    expect(item.meta).toContain('skills.unavailableOs:{"systems":"mac"}');
  });

  it('marks a draft until it is turned on', () => {
    const draft = { id: 'd', name: 'gh-releases', path: '/d', draft: true };

    expect(skillItem({ ...draft, enabled: false }, t).meta).toContain('skills.draft');
    expect(skillItem({ ...draft, enabled: true }, t).meta).not.toContain('skills.draft');
  });
});

describe('connectionItem', () => {
  it('shows the host of a URL server and its connection error', () => {
    const item = connectionItem(
      {
        name: 'netdata',
        transport: 'url',
        target: 'https://mcp.example.com/sse',
        enabled: true,
        health: { state: 'error', error: 'refused' },
      },
      t
    );
    expect(item.meta).toEqual(['pluginsView.kinds.connection', 'mcp.example.com']);
    expect(item.warning).toBe('refused');
  });

  it('ignores health for a connection that is off', () => {
    const item = connectionItem(
      {
        name: 'x',
        transport: 'stdio',
        target: 'uvx x',
        enabled: false,
        health: { state: 'error' },
      },
      t
    );
    expect(item.warning).toBeNull();
  });
});

describe('compareItems', () => {
  it('puts items that need attention first, then enabled ones, then by name', () => {
    const items = [
      skillItem({ id: 'a', name: 'alpha', enabled: false, path: '/a' }, t),
      skillItem({ id: 'z', name: 'zulu', enabled: true, path: '/z' }, t),
      pluginItem(plugin({ name: 'Mid', status: 'error', error: 'bad' }), t),
      skillItem({ id: 'b', name: 'Bravo', enabled: true, path: '/b' }, t),
    ];
    expect(items.sort(compareItems).map((item) => item.name)).toEqual([
      'Mid',
      'Bravo',
      'zulu',
      'alpha',
    ]);
  });
});

describe('matchesQuery', () => {
  it('matches the name or the description', () => {
    const item = skillItem(
      { id: 'p', name: 'pdf', description: 'Fill **PDF** forms', enabled: true, path: '/p' },
      t
    );
    expect(matchesQuery(item, 'forms')).toBe(true);
    expect(matchesQuery(item, 'docx')).toBe(false);
  });
});
