import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { BrutalButton, BrutalIconButton } from './BrutalButton';

describe('BrutalButton', () => {
  it('supports L0 flat toolbar buttons with calm 1px borders and no drop shadow', () => {
    const html = renderToStaticMarkup(
      <BrutalButton surface="flat" size="xs" isActive>
        Edit
      </BrutalButton>
    );

    expect(html).toContain('border border-neutral-900');
    expect(html).toContain('shadow-none');
    expect(html).not.toContain('brutal-btn');
  });

  it('keeps L1 raised buttons on calm soft shadow elevation without hard black offset shadow', () => {
    const html = renderToStaticMarkup(<BrutalButton variant="dark">Save</BrutalButton>);

    expect(html).toContain('shadow-xs');
    expect(html).toContain('font-sans');
    expect(html).not.toContain('brutal-btn');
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
    expect(html).toContain('active:translate-x-0!');
    expect(html).toContain('active:translate-y-0!');
    expect(html).toContain('shadow-none');
    expect(html).not.toContain('brutal-btn');
    expect(html).not.toContain('border-brutal-black');
  });

  it('keeps 1px semantic borders without drop shadow on explicit non-ghost variants at L0 flat elevation', () => {
    const html = renderToStaticMarkup(
      <BrutalIconButton label="Run" variant="primary">
        <span>▶</span>
      </BrutalIconButton>
    );

    expect(html).toContain('border border-zinc-900');
    expect(html).toContain('shadow-none');
    expect(html).not.toContain('border-transparent!');
    expect(html).not.toContain('brutal-btn');
  });
});
