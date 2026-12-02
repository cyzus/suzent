import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  normalizeThinkingForSupport,
  readThinkingForModel,
  rememberThinkingForModel,
  resolveThinkingOnModelSwitch,
} from './thinkingMemory';

function createMemoryStorage() {
  const store = new Map<string, string>();
  return {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => {
      store.set(key, value);
    },
    removeItem: (key: string) => {
      store.delete(key);
    },
    clear: () => store.clear(),
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('thinkingMemory', () => {
  it('normalizes thinking values according to per-model capability', () => {
    expect(normalizeThinkingForSupport('high', 'effort')).toBe('high');
    expect(normalizeThinkingForSupport('xhigh', 'toggle')).toBe('medium');
    expect(normalizeThinkingForSupport('low', 'toggle')).toBe('medium');
    expect(normalizeThinkingForSupport('off', 'toggle')).toBe('off');
    expect(normalizeThinkingForSupport('auto', 'toggle')).toBe('auto');
    expect(normalizeThinkingForSupport('high', 'none')).toBe('auto');
    expect(normalizeThinkingForSupport('off', 'none')).toBe('auto');
  });

  it('remembers and restores per-model thinking preferences', () => {
    vi.stubGlobal('window', { localStorage: createMemoryStorage() });

    expect(readThinkingForModel('anthropic/claude-opus-4-7')).toBeNull();
    rememberThinkingForModel('anthropic/claude-opus-4-7', 'high');
    rememberThinkingForModel('deepseek/deepseek-chat', 'off');

    expect(readThinkingForModel('anthropic/claude-opus-4-7')).toBe('high');
    expect(readThinkingForModel('deepseek/deepseek-chat')).toBe('off');

    // Switching back to auto removes the explicit entry so the model falls back cleanly.
    rememberThinkingForModel('deepseek/deepseek-chat', 'auto');
    expect(readThinkingForModel('deepseek/deepseek-chat')).toBeNull();
  });

  it('resolves thinking cleanly when switching between models with different capabilities', () => {
    vi.stubGlobal('window', { localStorage: createMemoryStorage() });

    rememberThinkingForModel('anthropic/claude-opus-4-7', 'xhigh');
    rememberThinkingForModel('vllm/qwen3-32b', 'high');
    rememberThinkingForModel('openai/gpt-4o', 'high');

    expect(resolveThinkingOnModelSwitch('anthropic/claude-opus-4-7', 'effort')).toBe('xhigh');
    expect(resolveThinkingOnModelSwitch('vllm/qwen3-32b', 'toggle')).toBe('medium');
    expect(resolveThinkingOnModelSwitch('openai/gpt-4o', 'none')).toBe('auto');
    expect(resolveThinkingOnModelSwitch('gemini/gemini-4-neon', 'effort')).toBe('auto');
  });
});
