import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider, tForLocale } from '../../i18n';
import { ModelRolesTab, stripModelPrefix } from './ModelRolesTab';
import {
  canAddCustomModel,
  groupModelsByProvider,
  matchesModelQuery,
  ModelDropdown,
} from './ModelPickerDropdown';

function renderRoles(
  roleModels: Record<string, string[]>,
  providerLabels?: Record<string, string>
): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <ModelRolesTab
        roleModels={roleModels}
        suggestions={{}}
        unregisteredModels={[]}
        providerLabels={providerLabels}
        onChange={() => {}}
      />
    </I18nProvider>
  );
}

describe('Model role inheritance settings', () => {
  it('keeps editing controls out of the overview', () => {
    const html = renderRoles({ primary: ['model-a', 'model-b'] });
    expect(html).toContain('model-a');
    expect(html).toContain('+');
    expect(html).not.toContain('Apply changes');
    expect(html).not.toContain('Add model...');
    expect(html).toContain('aria-expanded="false"');
  });
  it('groups defaults, background tasks and specialists in order', () => {
    const html = renderRoles({ primary: ['main'] });
    expect(html.indexOf('Default models')).toBeLessThan(html.indexOf('Background tasks'));
    expect(html.indexOf('Background tasks')).toBeLessThan(html.indexOf('Specialist models'));
    expect(html).toContain('From Primary');
    expect(html).toContain('Not configured');
  });
  it('keeps individual decision overrides in the collapsed advanced section', () => {
    const html = renderRoles({ decision: ['decision-model'], cheap: ['lightweight'] });
    const advanced = html.slice(html.indexOf('<details'), html.indexOf('</details>'));
    expect(advanced).not.toContain('open=""');
    expect(advanced).toContain('Goal Judge');
    expect(advanced).toContain('Permission Review');
    expect(advanced).toContain('decision-model');
    expect(advanced).toContain('From Decision');
    expect(advanced).not.toContain('lightweight');
    expect(html).not.toContain('settings.roles.');
  });

  it('shows the nearest parent and respects explicit child assignments', () => {
    const html = renderRoles({ primary: ['main'], goal_judge: ['custom-judge'] });
    const advanced = html.slice(html.indexOf('<details'), html.indexOf('</details>'));
    expect(advanced).toContain('custom-judge');
    expect(advanced).toContain('1 overrides');
    expect(advanced).not.toContain('Apply changes');
    expect(advanced.match(/From Primary/g)).toHaveLength(1);
  });

  it('strips the leading provider prefix in role rows while preserving the full id in title', () => {
    expect(stripModelPrefix('gemini/gemini-4-neon')).toBe('gemini-4-neon');
    expect(stripModelPrefix('openrouter/anthropic/claude-sonnet-4')).toBe(
      'anthropic/claude-sonnet-4'
    );
    expect(stripModelPrefix('plain-model')).toBe('plain-model');

    const html = renderRoles({ primary: ['gemini/gemini-4-neon'] });
    expect(html).toContain('>gemini-4-neon<');
    expect(html).toContain('title="gemini/gemini-4-neon"');
    expect(html).toContain('Google Gemini');
  });

  it('shows custom provider labels in role rows and picker triggers', () => {
    const html = renderRoles(
      { primary: ['my_gateway/claude-sonnet-4'] },
      { my_gateway: 'Company Gateway' }
    );
    expect(html).toContain('>claude-sonnet-4<');
    expect(html).toContain('Company Gateway');

    const triggerHtml = renderToStaticMarkup(
      <I18nProvider>
        <ModelDropdown
          label="claude-sonnet-4"
          title="my_gateway/claude-sonnet-4"
          selectedValue="my_gateway/claude-sonnet-4"
          options={['my_gateway/claude-sonnet-4']}
          unregisteredModels={new Set()}
          providerLabels={{ my_gateway: 'Company Gateway' }}
          onSelect={() => {}}
        />
      </I18nProvider>
    );
    expect(triggerHtml).toContain('Company Gateway');
    expect(triggerHtml).toContain('claude-sonnet-4');
  });
});

describe('ModelPickerDropdown grouping and search helpers', () => {
  it('groups models by canonical provider id and merges known aliases', () => {
    const groups = groupModelsByProvider(
      [
        'openai/gpt-4o',
        'gemini/gemini-2.5-pro',
        'google/gemini-2.5-flash',
        'openrouter/anthropic/claude-sonnet-4',
        'my_proxy/llama-3',
        'plain-local',
      ],
      { my_proxy: 'My Proxy' },
      'Other'
    );

    expect(groups.map((g) => g.id)).toEqual([
      'openai',
      'gemini',
      'openrouter',
      'my_proxy',
      '_other',
    ]);
    expect(groups[1]).toMatchObject({
      id: 'gemini',
      label: 'Google Gemini',
      models: ['gemini/gemini-2.5-pro', 'google/gemini-2.5-flash'],
      hasMixedPrefixes: true,
    });
    expect(groups[3]).toMatchObject({
      id: 'my_proxy',
      label: 'My Proxy',
      models: ['my_proxy/llama-3'],
      hasMixedPrefixes: false,
    });
    expect(groups[4]).toMatchObject({
      id: '_other',
      label: 'Other',
      models: ['plain-local'],
    });
  });

  it('matches multi-token queries across provider display labels, ids, and model names', () => {
    const labels = { my_proxy: 'Internal Relay' };
    expect(matchesModelQuery('openrouter/anthropic/claude-sonnet-4', 'openrouter sonnet')).toBe(
      true
    );
    expect(matchesModelQuery('dashscope/qwen3-max', 'qwen max')).toBe(true);
    expect(matchesModelQuery('gemini/gemini-2.5-flash', 'google flash')).toBe(true);
    expect(matchesModelQuery('my_proxy/gpt-4o-mini', 'internal mini', labels)).toBe(true);
    expect(matchesModelQuery('openai/gpt-4o-mini', 'anthropic mini', labels)).toBe(false);
  });

  it('allows adding custom provider/model ids unless already listed or malformed', () => {
    const existing = ['openai/gpt-4o-mini'];
    expect(canAddCustomModel('openai/gpt-4o', existing)).toBe(true);
    expect(canAddCustomModel('openai/gpt-4o-mini', existing)).toBe(false);
    expect(canAddCustomModel('openai/', existing)).toBe(false);
    expect(canAddCustomModel('/gpt-4o', existing)).toBe(false);
    expect(canAddCustomModel('gpt-4o', existing)).toBe(false);
  });

  it('resolves new model picker i18n keys in both English and Simplified Chinese', () => {
    const keys = [
      'settings.roles.clearSearch',
      'settings.roles.providersLabel',
      'settings.roles.otherProviders',
    ];
    for (const locale of ['en', 'zh-CN'] as const) {
      for (const key of keys) {
        expect(tForLocale(locale, key)).not.toBe(key);
      }
    }
  });
});
