import { describe, expect, it } from 'vitest';
import {
  currentTitleBarShade,
  isDarkHexColor,
  pushTitleBarShade,
  shadeHexColor,
} from './titleBarShade';

describe('shadeHexColor', () => {
  it('darkens like a black layer of the given opacity', () => {
    expect(shadeHexColor('#ffffff', 0.8)).toBe('#333333');
    expect(shadeHexColor('#27272a', 0.8)).toBe('#080808');
    expect(shadeHexColor('#ffffff', 0)).toBe('#ffffff');
  });
});

describe('isDarkHexColor', () => {
  it('keeps dark symbols on a lightly dimmed white header', () => {
    expect(isDarkHexColor('#999999')).toBe(false);
    expect(isDarkHexColor('#bfbfbf')).toBe(false);
  });

  it('switches to light symbols on dark headers', () => {
    expect(isDarkHexColor('#333333')).toBe(true);
    expect(isDarkHexColor('#27272a')).toBe(true);
  });
});

describe('title bar shade stack', () => {
  it('stacks open backdrops like layered black overlays and clears when all close', () => {
    expect(currentTitleBarShade()).toBe(0);
    const closePanel = pushTitleBarShade(0.45);
    expect(currentTitleBarShade()).toBe(0.45);
    const closeConfirm = pushTitleBarShade(0.4);
    expect(currentTitleBarShade()).toBe(0.67);
    closePanel();
    expect(currentTitleBarShade()).toBe(0.4);
    closeConfirm();
    expect(currentTitleBarShade()).toBe(0);
  });

  it('uses the dark-mode opacity in dark mode', () => {
    const close = pushTitleBarShade(0.25, 0.45);
    expect(currentTitleBarShade(false)).toBe(0.25);
    expect(currentTitleBarShade(true)).toBe(0.45);
    close();
  });
});
