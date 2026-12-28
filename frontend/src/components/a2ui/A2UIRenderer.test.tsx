import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { A2UIRenderer } from './A2UIRenderer';
import { InlineSurface } from './InlineSurface';
import { InlineSurfaceProvider } from './InlineSurfaceContext';
import { ExpandedSurfaceCard } from '../ExpandedSurfaceCard';
import { resolveImageSource } from './components/A2UIImageComponent';
import { compareTableCellValues } from './components/A2UITableComponent';
import { niceAxisTicks, pickVisibleAxisIndices } from './components/A2UIChartComponent';

vi.mock('./SaveSurfaceButton', () => ({
  SaveSurfaceButton: () => null,
}));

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

describe('Interactive A2UI primitives (table, tabs, collapsible)', () => {
  it('compares numeric strings, percentages, currencies, units, and empties cleanly for table sorting', () => {
    expect(compareTableCellValues('92%', '88%')).toBeGreaterThan(0);
    expect(compareTableCellValues('$1,200', '$950')).toBeGreaterThan(0);
    expect(compareTableCellValues('310 ms', '1.2 s')).toBeLessThan(0);
    expect(compareTableCellValues('200k', '1M')).toBeLessThan(0);
    expect(compareTableCellValues(2, 10)).toBeLessThan(0);
    expect(compareTableCellValues('Alpha', 'beta')).toBeLessThan(0);
    expect(compareTableCellValues(null, 'value')).toBeGreaterThan(0);
    expect(compareTableCellValues('', 0)).toBeGreaterThan(0);
  });

  it('renders searchable and sortable table controls when enabled', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'table',
            sortable: true,
            searchable: true,
            columns: [
              { key: 'model', label: 'Model' },
              { key: 'score', label: 'Score' },
            ],
            rows: [
              { model: 'Claude', score: '92%' },
              { model: 'Gemini', score: '95%' },
            ],
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('Filter rows');
    expect(html).toContain('aria-sort="none"');
    expect(html).toContain('2 / 2');
    expect(html).toContain('border-neutral-300');
  });

  it('renders tabs with default_tab selection and collapsible sections', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'tabs',
            default_tab: 'details',
            tabs: [
              {
                id: 'overview',
                label: 'Overview',
                children: [{ type: 'text', content: 'Hidden overview body' }],
              },
              {
                id: 'details',
                label: 'Details',
                children: [
                  {
                    type: 'collapsible',
                    title: 'Methodology',
                    summary: '2 notes',
                    default_open: true,
                    children: [{ type: 'text', content: 'Visible detail body' }],
                  },
                  {
                    type: 'collapsible',
                    title: 'Closed section',
                    default_open: false,
                    children: [{ type: 'text', content: 'Collapsed content' }],
                  },
                ],
              },
            ],
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('Overview');
    expect(html).toContain('Details');
    expect(html).toContain('Visible detail body');
    expect(html).not.toContain('Hidden overview body');
    expect(html).toContain('Methodology');
    expect(html).toContain('2 notes');
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain('Collapsed content');
  });

  it('renders rich Intelligent UI primitives (metric, chart, callout, timeline, kv)', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'stack',
            children: [
              {
                type: 'metric',
                label: 'MRR',
                value: '$48.2k',
                delta: '+18%',
                trend: 'up',
                caption: 'Net new',
                sparkline: [32, 36, 41, 48.2],
              },
              {
                type: 'chart',
                chart_type: 'donut',
                title: 'Spend Split',
                labels: ['Compute', 'Storage'],
                series: [{ name: 'USD', values: [720, 280] }],
                unit: '$',
              },
              {
                type: 'callout',
                title: 'Routing Active',
                content: 'Fast tier handles **68%** of traffic.',
                tone: 'success',
              },
              {
                type: 'timeline',
                events: [
                  { title: 'Canary', time: '09:00', status: 'done' },
                  { title: 'Cutover', time: '10:30', status: 'active' },
                ],
              },
              {
                type: 'kv',
                layout: 'grid',
                entries: [{ label: 'Region', value: 'us-west-2', copyable: true }],
              },
              {
                type: 'image',
                src: 'https://example.com/watch.png',
                alt: '40mm watch',
                caption: '40 mm',
                subtitle: 'Balanced everyday size',
                aspect: 'square',
              },
              {
                type: 'image',
                src: 'javascript:alert(1)',
                caption: 'Unsafe',
              },
            ],
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('$48.2k');
    expect(html).toContain('+18%');
    expect(html).toContain('<polyline');
    expect(html).toContain('Spend Split');
    expect(html).toContain('$1,000');
    expect(html).toContain('Routing Active');
    expect(html).toContain('Cutover');
    expect(html).toContain('us-west-2');
    expect(html).toContain('Copy');
    expect(html).toContain('Balanced everyday size');
    expect(html).not.toContain('javascript:alert');
  });

  it('opens a card with its first image as a cover, above the title', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'card',
            title: 'Kyoto',
            children: [
              { type: 'image', src: 'https://example.com/kyoto.jpg', alt: 'A red gate' },
              { type: 'text', content: 'Six slow days' },
            ],
          }}
        />
      </I18nProvider>
    );

    expect(html.indexOf('kyoto.jpg')).toBeLessThan(html.indexOf('>Kyoto<'));
    expect(html).toContain('aspect-video');
    expect(html).not.toContain('uppercase');
  });

  it('writes the value on each bar of a single-series chart, without a legend', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'chart',
            title: 'Cost',
            labels: ['Kyoto', 'Osaka'],
            series: [{ name: 'Total', values: [2840, 3340] }],
            unit: '$',
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('$2,840');
    expect(html).toContain('$3,340');
    expect(html).not.toContain('Total');
  });

  it.each([
    [0, 1800, [0, 500, 1000, 1500, 2000]],
    [0, 0, [0, 0.25, 0.5, 0.75, 1]],
    [12, 100, [0, 25, 50, 75, 100]],
    [-30, 45, [-40, -20, 0, 20, 40, 60]],
    [0, 0.3, [0, 0.1, 0.2, 0.3]],
  ])('rounds the axis for %d to %d', (min, max, expected) => {
    expect(niceAxisTicks(min, max)).toEqual(expected);
  });

  it.each([
    ['https://example.com/a.png', { kind: 'url', url: 'https://example.com/a.png' }],
    ['/workspace/a.png', { kind: 'file', path: '/workspace/a.png' }],
    ['charts/a.png', { kind: 'file', path: 'charts/a.png' }],
    ['C:\\pics\\a.png', { kind: 'file', path: 'C:\\pics\\a.png' }],
    ['javascript:alert(1)', null],
    ['data:text/html,x', null],
    ['//example.com/a.png', null],
    ['  ', null],
  ])('resolves the image source %s', (src, expected) => {
    expect(resolveImageSource(src)).toEqual(expected);
  });

  it('omits permanent header bar on untitled inline surfaces so visuals blend into prose', () => {
    const surface = {
      id: 'sunset-sim',
      title: 'sunset-sim',
      target: 'inline' as const,
      component: { type: 'text' as const, content: 'Inline visual' },
    };
    const html = renderToStaticMarkup(
      <I18nProvider>
        <InlineSurfaceProvider openInCanvas={vi.fn()} surfaces={[surface]} onAction={vi.fn()}>
          <InlineSurface surface={surface} onAction={vi.fn()} />
        </InlineSurfaceProvider>
      </I18nProvider>
    );

    expect(html).not.toContain('min-h-7');
    expect(html).toContain('-top-3 right-2');
  });

  it('preserves negative values and renders a zero baseline in Cartesian charts', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'chart',
            chart_type: 'bar',
            title: 'Net Profit',
            labels: ['Q1', 'Q2', 'Q3'],
            series: [{ name: 'PnL', values: [-20, 40, -10], color: 'info' }],
            unit: '$',
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('Net Profit');
    expect(html).toContain('>-20<');
    expect(html).toContain('stroke-width="1.2"');
  });

  it('stacks long CJK kv list values instead of crushing labels into vertical text', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'kv',
            layout: 'list',
            entries: [
              { label: '周六天气', value: '早晨薄雾阴天，16:00 起转小雪/雨夹雪' },
              { label: 'Rain chance', value: '2%' },
              { label: 'Cluster ID', value: 'prod_cluster_us_east', copyable: true },
            ],
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('flex-col gap-1');
    expect(html).toContain('font-sans');
    expect(html).toContain('font-mono');
    expect(html).toContain('min-w-0 text-xs font-semibold text-brutal-black wrap-anywhere');
    expect(html).not.toContain('shrink-0 items-center gap-2 text-right');
  });

  it('thins dense X-axis labels automatically so 48-hour charts never overlap', () => {
    const labels = Array.from(
      { length: 48 },
      (_, i) => `${i < 24 ? '六' : '日'}${String(i % 24).padStart(2, '0')}`
    );
    const visible = pickVisibleAxisIndices(labels, 458);

    expect(visible.has(0)).toBe(true);
    expect(visible.has(47)).toBe(true);
    expect(visible.size).toBeGreaterThanOrEqual(4);
    expect(visible.size).toBeLessThanOrEqual(10);

    const html = renderToStaticMarkup(
      <I18nProvider>
        <A2UIRenderer
          onAction={vi.fn()}
          component={{
            type: 'chart',
            chart_type: 'area',
            title: '12/26-27 逐小时气温',
            labels,
            series: [
              { name: '东京', values: labels.map((_, i) => 5 - Math.sin(i / 6) * 4) },
              { name: '新加坡', values: labels.map((_, i) => 25 + Math.cos(i / 5) * 2) },
            ],
            unit: '°C',
          }}
        />
      </I18nProvider>
    );

    expect(html).toContain('六00');
    expect(html).toContain('日23');
    expect(html).not.toContain('>六01<');
  });
});
