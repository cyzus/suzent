import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { BrutalRange } from './BrutalRange';

describe('BrutalRange', () => {
  it('renders calm label typography, tabular output, and clamped progress ratio', () => {
    const html = renderToStaticMarkup(
      <BrutalRange
        label="Wake sensitivity"
        value={0.4}
        min={0}
        max={1}
        step={0.05}
        valueText="40%"
        onChange={() => {}}
      />
    );

    expect(html).toContain('text-xs font-medium');
    expect(html).not.toContain('uppercase');
    expect(html).toContain('40%');
    expect(html).toContain('aria-valuetext="40%"');
    expect(html).toContain('--range-progress:40%');
    expect(html).toContain('--range-ratio:0.4');
  });

  it('clamps out-of-range values between 0 and 1', () => {
    const low = renderToStaticMarkup(
      <BrutalRange
        label="Volume"
        value={-0.5}
        min={0}
        max={1}
        step={0.05}
        valueText="0%"
        onChange={() => {}}
      />
    );
    const high = renderToStaticMarkup(
      <BrutalRange
        label="Volume"
        value={2}
        min={0}
        max={1}
        step={0.05}
        valueText="100%"
        onChange={() => {}}
      />
    );

    expect(low).toContain('--range-ratio:0');
    expect(high).toContain('--range-ratio:1');
  });
});
