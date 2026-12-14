import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { abortAfter } from './abortAfter';

describe('abortAfter', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('aborts the controller once the deadline passes', () => {
    const controller = new AbortController();
    const deadline = abortAfter(controller, 20_000);

    vi.advanceTimersByTime(19_999);
    expect(controller.signal.aborted).toBe(false);
    expect(deadline.expired).toBe(false);

    vi.advanceTimersByTime(1);
    expect(controller.signal.aborted).toBe(true);
    expect(deadline.expired).toBe(true);
  });

  it('leaves the controller alone once cleared', () => {
    const controller = new AbortController();
    const deadline = abortAfter(controller, 20_000);

    deadline.clear();
    vi.advanceTimersByTime(60_000);
    expect(controller.signal.aborted).toBe(false);
    expect(deadline.expired).toBe(false);
  });

  it('does not count an abort from elsewhere as expiry', () => {
    const controller = new AbortController();
    const deadline = abortAfter(controller, 20_000);

    controller.abort();
    expect(deadline.expired).toBe(false);
  });
});
