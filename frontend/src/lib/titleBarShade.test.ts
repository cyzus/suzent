import { describe, expect, it } from 'vitest';
import { currentTitleBarShade, pushTitleBarShade, shadeHexColor } from './titleBarShade';

describe('shadeHexColor', () => {
  it('darkens like a black layer of the given opacity', () => {
    expect(shadeHexColor('#ffffff', 0.8)).toBe('#333333');
    expect(shadeHexColor('#27272a', 0.8)).toBe('#080808');
    expect(shadeHexColor('#ffffff', 0)).toBe('#ffffff');
  });
});

describe('title bar shade stack', () => {
  it('uses the strongest open backdrop and clears when all close', () => {
    expect(currentTitleBarShade()).toBe(0);
    const closeLight = pushTitleBarShade(0.45);
    const closeViewer = pushTitleBarShade(0.8);
    expect(currentTitleBarShade()).toBe(0.8);
    closeViewer();
    expect(currentTitleBarShade()).toBe(0.45);
    closeLight();
    expect(currentTitleBarShade()).toBe(0);
  });
});
