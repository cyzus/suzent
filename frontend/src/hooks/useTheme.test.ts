import { describe, expect, it } from 'vitest';
import presentation from '../../../packages/presentation/tokens.json';
import { getTitleBarOverlayColor, SCHEME_COLORS, SCHEME_SURFACES } from './useTheme';

describe('warm accent', () => {
  it('uses the shared yellow and a deeper yellow in dark mode', () => {
    expect(SCHEME_COLORS.warm.light).toBe(presentation.colors.yellow);
    expect(SCHEME_COLORS.warm.dark).toBe(presentation.colors['yellow-dark']);
    expect(presentation.colors['yellow-dark']).not.toBe(presentation.colors.yellow);
  });
});

describe('getTitleBarOverlayColor', () => {
  it('returns opaque header colors matching each theme and color scheme', () => {
    expect(getTitleBarOverlayColor('light', 'warm')).toBe('#ffffff');
    expect(getTitleBarOverlayColor('light', 'cold')).toBe('#ffffff');
    expect(getTitleBarOverlayColor('light', 'green')).toBe('#ffffff');
    expect(getTitleBarOverlayColor('light', 'ember')).toBe('#ffffff');

    expect(getTitleBarOverlayColor('dark', 'warm')).toBe(SCHEME_SURFACES.warm.bg2);
    expect(getTitleBarOverlayColor('dark', 'cold')).toBe(SCHEME_SURFACES.cold.bg2);
    expect(getTitleBarOverlayColor('dark', 'green')).toBe(SCHEME_SURFACES.green.bg2);
    expect(getTitleBarOverlayColor('dark', 'ember')).toBe(SCHEME_SURFACES.ember.bg2);
  });
});
