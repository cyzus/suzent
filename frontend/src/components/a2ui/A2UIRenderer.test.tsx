import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { A2UIRenderer } from './A2UIRenderer';
import { InlineSurface } from './InlineSurface';
import { InlineSurfaceProvider } from './InlineSurfaceContext';
import { ExpandedSurfaceCard } from '../ExpandedSurfaceCard';

describe('A2UIRenderer borderless surface integration', () => {
  it('unboxes root card and deduplicates matching surfaceTitle while keeping nested cards framed', () => {
    const html = renderToStaticMarkup(
      <A2UIRenderer
        unboxRoot
        surfaceTitle="Build Report"
        onAction={vi.fn()}
        component={{
          type: 'card',
          title: 'Build Report',
          children: [
            { type: 'text', content: 'All checks green' },
            {
              type: 'card',
              title: 'Details',
              children: [{ type: 'text', content: '12/12 jobs passed' }],
            },
          ],
        }}
      />
    );

    expect(html).not.toContain('bg-brutal-black text-white');
    expect(html).toContain('All checks green');
    expect(html).toContain('Details');
    expect(html).toContain('border border-neutral-300');
    expect(html).not.toContain('border-2 border-brutal-black');
  });

  it('renders HTML surfaces borderless and unclipped by default', () => {
    const html = renderToStaticMarkup(
      <A2UIRenderer
        onAction={vi.fn()}
        component={{
          type: 'html',
          html: '<p>Chart</p>',
        }}
      />
    );

    expect(html).toContain('border-0');
    expect(html).not.toContain('border-2 border-brutal-black');
    expect(html).not.toContain('max-h-[75vh]');
    expect(html).not.toContain('max-h-full');
  });

  it('keeps max-h-full when an explicit fixed height is provided so canvas panes can scroll internally', () => {
    const html = renderToStaticMarkup(
      <A2UIRenderer
        onAction={vi.fn()}
        component={{
          type: 'html',
          html: '<p>Dashboard</p>',
          height: 1000,
        }}
      />
    );

    expect(html).toContain('border-0');
    expect(html).toContain('max-h-full');
  });
});

describe('ExpandedSurfaceCard full-bleed layout', () => {
  it('renders without an outer gray surround mat or nested 2px card frame', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <ExpandedSurfaceCard title="Canvas" onShrink={vi.fn()}>
          <div>Body</div>
        </ExpandedSurfaceCard>
      </I18nProvider>
    );

    expect(html).toContain('border-b border-neutral-200');
    expect(html).not.toContain('bg-neutral-100 p-2 sm:p-4');
    expect(html).not.toContain('border-2 border-brutal-black');
  });
});

describe('InlineSurface side-panel pointer', () => {
  it('renders a lightweight sans-serif editorial pointer instead of a heavy 2px black box when placed in canvas', () => {
    const surface = {
      id: 'preview-1',
      title: 'Canvas Preview',
      target: 'canvas' as const,
      component: { type: 'html' as const, html: '<p>Hi</p>' },
    };
    const html = renderToStaticMarkup(
      <I18nProvider>
        <InlineSurfaceProvider openInCanvas={vi.fn()} surfaces={[surface]} onAction={vi.fn()}>
          <InlineSurface surface={surface} onAction={vi.fn()} />
        </InlineSurfaceProvider>
      </I18nProvider>
    );

    expect(html).toContain('Canvas Preview');
    expect(html).toContain('border-l-2 border-neutral-300');
    expect(html).not.toContain('border-2 border-brutal-black');
  });
});
