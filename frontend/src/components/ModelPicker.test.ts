import { describe, expect, it } from 'vitest';
import { tForLocale } from '../i18n';
import {
  buildPickerItems,
  canAddCustomModel,
  groupModelsByProvider,
  matchesModelQuery,
} from './ModelPicker';
describe('ModelPicker grouping and search helpers', () => {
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

describe('ModelPicker keyboard choices', () => {
  const agent = { id: 'codex', label: 'Codex', selected: true, icon: null };
  const extraGroup = {
    label: 'External agents',
    active: true,
    icon: null,
    keywords: 'acp',
    options: [agent],
    onSelect: () => {},
  };
  it('keeps locked models visible without making them selectable', () => {
    const models = ['openai/gpt'];
    const { items, selectable } = buildPickerItems({
      models,
      disabledModels: new Set(models),
      extraGroup,
      query: '',
      showCustomAdd: false,
    });
    expect(items).toHaveLength(2);
    expect(selectable).toEqual([{ kind: 'extra', option: agent }]);
  });
  it('matches agents by keyword and name and skips unavailable agents', () => {
    const unavailable = { ...agent, disabled: true };
    const { items, selectable } = buildPickerItems({
      models: [],
      extraGroup: {
        ...extraGroup,
        options: [unavailable, { ...agent, id: 'other', label: 'Other' }],
      },
      query: 'ACP cod',
      showCustomAdd: false,
    });
    expect(items).toEqual([{ kind: 'extra', option: unavailable }]);
    expect(selectable).toEqual([]);
  });
  it('keeps automatic selection and custom IDs distinct from disabled models', () => {
    const { selectable } = buildPickerItems({
      models: ['', 'p/live'],
      disabledModels: new Set(['p/live']),
      query: 'p/custom',
      showCustomAdd: true,
    });
    expect(selectable).toEqual([
      { kind: 'model', value: '' },
      { kind: 'custom', value: 'p/custom' },
    ]);
  });
});
