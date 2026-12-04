import { afterEach, describe, expect, it, vi } from 'vitest';

let shown: string | null = null;
vi.mock('../../lib/api', () => ({
  shownComputer: () => shown,
  shownComputerName: () => (shown ? 'Desk' : null),
}));

import { isCategoryAvailable, visibleCategoryGroups } from './SettingsNavigation';

const listed = (): string[] =>
  visibleCategoryGroups().flatMap((group) => group.categories.map((category) => category.id));

describe('settings while another computer is shown', () => {
  afterEach(() => {
    shown = null;
  });

  it("hides this app's own settings", () => {
    expect(listed()).toEqual(expect.arrayContaining(['appearance', 'notifications', 'providers']));
    shown = 'desk';
    expect(listed()).not.toContain('appearance');
    expect(listed()).not.toContain('notifications');
    expect(listed()).not.toContain('service');
    expect(listed()).toContain('providers');
    expect(isCategoryAvailable('appearance')).toBe(false);
  });
});
