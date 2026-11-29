import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { BrutalButton, BrutalIconButton } from './BrutalButton';

describe('BrutalButton', () => {
  it('supports L0 flat toolbar buttons without hard drop shadows', () => {
    const html = renderToStaticMarkup(
      <BrutalButton surface="flat" size="xs" isActive>
        Edit
      </BrutalButton>
    );

    expect(html).toContain('shadow-none');
    expect(html).not.toContain('brutal-btn');
  });

  it('keeps L1 raised buttons on the canonical brutal-btn press shadow', () => {
    const html = renderToStaticMarkup(<BrutalButton variant="dark">Save</BrutalButton>);

    expect(html).toContain('brutal-btn');
  });
});

describe('BrutalIconButton', () => {
  it('defaults to an L0 borderless, shadowless icon button with accessible label', () => {
    const html = renderToStaticMarkup(
      <BrutalIconButton label="Copy">
        <span>icon</span>
      </BrutalIconButton>
    );

    expect(html).toContain('aria-label="Copy"');
    expect(html).toContain('title="Copy"');
    expect(html).toContain('active:!translate-x-0');
    expect(html).toContain('active:!translate-y-0');
    expect(html).toContain('shadow-none');
    expect(html).not.toContain('brutal-btn');
    expect(html).not.toContain('border-brutal-black');
  });
});
