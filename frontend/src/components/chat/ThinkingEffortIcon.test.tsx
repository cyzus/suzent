import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ThinkingEffortIcon } from './ThinkingEffortIcon';
import type { ThinkingEffort, ThinkingSupport } from '../../types/api';

describe('ThinkingEffortIcon', () => {
  it.each<[ThinkingEffort, ThinkingSupport, string]>([
    ['off', 'effort', 'off'],
    ['auto', 'effort', 'auto'],
    ['low', 'effort', 'low'],
    ['medium', 'effort', 'medium'],
    ['high', 'effort', 'high'],
    ['xhigh', 'effort', 'xhigh'],
    ['auto', 'toggle', 'auto'],
    ['off', 'toggle', 'off'],
    ['medium', 'toggle', 'on'],
    ['xhigh', 'toggle', 'on'],
  ])('maps effort=%s support=%s to icon variant=%s', (effort, support, expected) => {
    const html = renderToStaticMarkup(<ThinkingEffortIcon effort={effort} support={support} />);
    expect(html).toContain(`data-thinking-icon="${expected}"`);
  });

  it('renders distinct lightbulb SVG states including M3 micro-sparkle animation for xhigh', () => {
    const offHtml = renderToStaticMarkup(
      <ThinkingEffortIcon effort="off" support="effort" label="Thinking: Off" />
    );
    expect(offHtml).toContain('data-thinking-icon="off"');
    expect(offHtml).toContain('M3 3l18 18');
    expect(offHtml).toContain('<span class="sr-only">Thinking: Off</span>');

    const autoHtml = renderToStaticMarkup(
      <ThinkingEffortIcon effort="auto" support="effort" label="Thinking: Default" />
    );
    expect(autoHtml).toContain('data-thinking-icon="auto"');
    expect(autoHtml).toContain('stroke-dasharray');

    const medHtml = renderToStaticMarkup(
      <ThinkingEffortIcon effort="medium" support="effort" label="Thinking: Med" />
    );
    expect(medHtml).toContain('data-thinking-icon="medium"');
    expect(medHtml).toMatch(/<clipPath id="thinking-effort-clip-[a-zA-Z0-9_-]+"/);
    expect(medHtml).not.toContain('url(#:');

    const xhighHtml = renderToStaticMarkup(
      <ThinkingEffortIcon effort="xhigh" support="effort" label="Thinking: X-High" />
    );
    expect(xhighHtml).toContain('data-thinking-icon="xhigh"');
    expect(xhighHtml).toContain('thinking-xhigh-ray-odd');
    expect(xhighHtml).toContain('thinking-xhigh-ray-even');
    expect(xhighHtml).toContain('thinking-xhigh-spark');
  });
});
