import { afterEach, describe, expect, it, vi } from 'vitest';
import { compositeOverHex, isDarkHexColor, parseCssColor, readShadeLayers } from './titleBarShade';

describe('parseCssColor', () => {
  it('reads rgb and rgba computed colors', () => {
    expect(parseCssColor('rgba(0, 0, 0, 0.4)')).toEqual([0, 0, 0, 0.4]);
    expect(parseCssColor('rgb(255, 255, 255)')).toEqual([255, 255, 255, 1]);
    expect(parseCssColor('rgb(0 0 0 / 45%)')).toEqual([0, 0, 0, 0.45]);
    expect(parseCssColor('transparent')).toEqual([0, 0, 0, 0]);
  });
});

describe('compositeOverHex', () => {
  it('darkens like a black layer of the given opacity', () => {
    expect(compositeOverHex('#ffffff', [[0, 0, 0, 0.8]])).toBe('#333333');
    expect(compositeOverHex('#27272a', [[0, 0, 0, 0.8]])).toBe('#080808');
    expect(compositeOverHex('#ffffff', [])).toBe('#ffffff');
  });

  it('stacks layers like the page does', () => {
    // A 40% confirmation above a 45% panel lets 0.6 * 0.55 of the header through.
    expect(
      compositeOverHex('#ffffff', [
        [0, 0, 0, 0.4],
        [0, 0, 0, 0.45],
      ])
    ).toBe('#545454');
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

describe('readShadeLayers', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  type FakeLayer = { position: string; backgroundColor: string };

  function stubStack(elements: FakeLayer[]): void {
    vi.stubGlobal('document', { elementsFromPoint: () => elements });
    vi.stubGlobal('getComputedStyle', (element: FakeLayer) => element);
  }

  it('collects translucent fixed backdrops above the opaque header', () => {
    stubStack([
      { position: 'fixed', backgroundColor: 'rgba(0, 0, 0, 0.4)' },
      { position: 'static', backgroundColor: 'rgba(0, 0, 0, 0)' },
      { position: 'fixed', backgroundColor: 'rgba(0, 0, 0, 0.45)' },
      { position: 'static', backgroundColor: 'rgb(255, 255, 255)' },
      { position: 'fixed', backgroundColor: 'rgba(0, 0, 0, 0.5)' },
    ]);

    expect(readShadeLayers(10, 10)).toEqual([
      [0, 0, 0, 0.4],
      [0, 0, 0, 0.45],
    ]);
  });

  it('ignores translucent hover tints that are not fixed overlays', () => {
    stubStack([
      { position: 'static', backgroundColor: 'rgba(0, 0, 0, 0.1)' },
      { position: 'static', backgroundColor: 'rgb(255, 255, 255)' },
    ]);

    expect(readShadeLayers(10, 10)).toEqual([]);
  });
});
