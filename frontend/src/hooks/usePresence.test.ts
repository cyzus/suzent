import { describe, expect, it } from 'vitest';
import { PRESENCE_REPORT_EVERY_MS, shouldReportPresence } from './usePresence';

describe('shouldReportPresence', () => {
  const now = 10 * PRESENCE_REPORT_EVERY_MS;

  it('reports recent input in a visible window once a minute', () => {
    expect(shouldReportPresence(now, now, 0, true, false)).toBe(true);
    expect(shouldReportPresence(now, now, now - 1000, true, false)).toBe(false);
  });

  it('reports at once when the chat on screen changes', () => {
    expect(shouldReportPresence(now, now, now - 1000, true, true)).toBe(true);
  });

  it('stays quiet when the window is hidden or nobody touched it', () => {
    expect(shouldReportPresence(now, now, 0, false, true)).toBe(false);
    expect(shouldReportPresence(now, now - 2 * PRESENCE_REPORT_EVERY_MS, 0, true, true)).toBe(
      false
    );
  });
});
