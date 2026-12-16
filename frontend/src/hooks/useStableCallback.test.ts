import { describe, expect, it, vi } from 'vitest';

// A one-component hook runtime: slots persist across "renders" by call order,
// and layout effects run once the render returns, as React would after commit.
const runtime = vi.hoisted(() => ({
  slots: [] as unknown[],
  cursor: 0,
  effects: [] as Array<() => void>,
}));

vi.mock('react', () => ({
  useRef: (initial: unknown) => {
    const i = runtime.cursor++;
    if (!(i in runtime.slots)) runtime.slots[i] = { current: initial };
    return runtime.slots[i];
  },
  useCallback: (fn: unknown) => {
    const i = runtime.cursor++;
    if (!(i in runtime.slots)) runtime.slots[i] = fn;
    return runtime.slots[i];
  },
  useLayoutEffect: (effect: () => void) => {
    runtime.effects.push(effect);
  },
}));

const { useStableCallback } = await import('./useStableCallback');

function render<T>(hook: () => T): T {
  runtime.cursor = 0;
  const result = hook();
  runtime.effects.splice(0).forEach((effect) => effect());
  return result;
}

describe('useStableCallback', () => {
  it('keeps one identity across renders and calls the latest handler', () => {
    const first = vi.fn((n: number) => n + 1);
    const second = vi.fn((n: number) => n * 10);

    const a = render(() => useStableCallback(first));
    expect(a(1)).toBe(2);

    const b = render(() => useStableCallback(second));
    expect(b).toBe(a);
    expect(a(2)).toBe(20);
    expect(first).toHaveBeenCalledOnce();
  });
});
