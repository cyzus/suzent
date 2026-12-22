import { describe, expect, it } from 'vitest';
import { parseInlineA2UI, repairPartialJson } from './a2uiInlineParser';

describe('a2uiInlineParser', () => {
  it('parses a complete bare component object without a surface wrapper', () => {
    const res = parseInlineA2UI(
      JSON.stringify({
        type: 'metric',
        label: 'P95 Latency',
        value: '184 ms',
        delta: '-28%',
        trend: 'down',
      }),
      false
    );

    expect(res).not.toBeNull();
    expect(res!.partial).toBe(false);
    expect(res!.pendingHtml).toBe(false);
    expect(res!.surface.component).toMatchObject({
      type: 'metric',
      label: 'P95 Latency',
      value: '184 ms',
    });
  });

  it('parses a surface envelope preserving id and title', () => {
    const res = parseInlineA2UI(
      JSON.stringify({
        surface_id: 'weather-compare',
        title: 'Seattle vs. Portland',
        component: { type: 'callout', content: 'Portland wins', tone: 'success' },
      }),
      false
    );

    expect(res?.surface.id).toBe('weather-compare');
    expect(res?.surface.title).toBe('Seattle vs. Portland');
    expect(res?.surface.component.type).toBe('callout');
  });

  it('progressively renders already-streamed children while trailing JSON is incomplete', () => {
    const truncated = `{
      "type": "columns",
      "children": [
        {"type": "metric", "label": "Seattle", "value": "53°F"},
        {"type": "metric", "label": "Portla`;

    const res = parseInlineA2UI(truncated, true);

    expect(res).not.toBeNull();
    expect(res!.partial).toBe(true);
    expect(res!.surface.component.type).toBe('columns');
    if (res!.surface.component.type === 'columns') {
      expect(res!.surface.component.children).toHaveLength(1);
      expect(res!.surface.component.children[0]).toMatchObject({
        type: 'metric',
        label: 'Seattle',
        value: '53°F',
      });
    }
  });

  it('streams table rows incrementally as each row arrives', () => {
    const truncated = `{
      "type": "table",
      "sortable": true,
      "columns": [{"key": "city", "label": "City"}, {"key": "temp", "label": "Temp"}],
      "rows": [
        {"city": "Seattle", "temp": "53°F"},
        {"city": "Port`;

    const res = parseInlineA2UI(truncated, true);

    expect(res?.surface.component.type).toBe('table');
    if (res?.surface.component.type === 'table') {
      expect(res.surface.component.rows.length).toBeGreaterThanOrEqual(1);
      expect(res.surface.component.rows[0]).toEqual({ city: 'Seattle', temp: '53°F' });
    }
  });

  it('marks incomplete html components as pendingHtml while streaming', () => {
    const truncated = `{"type": "html", "html": "<div><svg><circle cx='10'`;
    const res = parseInlineA2UI(truncated, true);

    expect(res).not.toBeNull();
    expect(res!.partial).toBe(true);
    expect(res!.pendingHtml).toBe(true);
  });

  it('returns null for broken JSON once streaming has finished so MarkdownRenderer falls back cleanly', () => {
    expect(parseInlineA2UI('{"type": "metric", "label": ', false)).toBeNull();
    expect(parseInlineA2UI('not json at all', true)).toBeNull();
    expect(repairPartialJson('[1, 2, 3]')).toBeNull();
  });
});
