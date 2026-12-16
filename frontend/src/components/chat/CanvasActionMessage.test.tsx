import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../../i18n';
import { parseCanvasAction } from '../../lib/canvasAction';
import { CanvasActionMessage } from './CanvasActionMessage';

function renderCanvasAction(content: string): string {
  const parsed = parseCanvasAction(content);
  if (!parsed) throw new Error(`Expected canvas action: ${content}`);
  return renderToStaticMarkup(
    <I18nProvider>
      <CanvasActionMessage action={parsed} />
    </I18nProvider>
  );
}

describe('CanvasActionMessage', () => {
  it('renders structured selection parameters without raw JSON, surface_id, or mid-word break-all', () => {
    const html = renderCanvasAction(
      '[canvas: select_regent_status_option] {"option":"A","include_c1":true,"include_c2":true,"surface_id":"regent-status-color-demo"}'
    );

    expect(html).toContain('Select regent status option');
    expect(html).toContain('Option');
    expect(html).toContain('>A<');
    expect(html).toContain('Include C1');
    expect(html).toContain('Include C2');
    expect(html).toMatch(/>Yes<|>是</);
    expect(html).not.toContain('[canvas:');
    expect(html).not.toContain('surface_id');
    expect(html).not.toContain('regent-status-color-demo');
    expect(html).not.toContain('border-dashed');
    expect(html).not.toContain('break-all');
    expect(html).toContain('wrap-break-word');
    expect(html).toContain('justify-end');
  });

  it('renders a compact single-line pill when a button has no visible context fields', () => {
    const html = renderCanvasAction('[canvas: later] "Later" {"surface_id":"booking"}');

    expect(html).toContain('Later');
    expect(html).not.toContain('<dl');
    expect(html).not.toContain('booking');
  });

  it('collapses long parameter lists behind a disclosure toggle', () => {
    const payload = JSON.stringify({
      f1: '1',
      f2: '2',
      f3: '3',
      f4: '4',
      f5: '5',
      f6: '6',
      f7: '7',
      f8: '8',
      surface_id: 'big-form',
    });
    const html = renderCanvasAction(`[canvas: submit_form] ${payload}`);

    expect(html).toContain('>F1<');
    expect(html).toContain('>F6<');
    expect(html).not.toContain('>F7<');
    expect(html).toMatch(/\+2 more|展开其余 2 项/);
  });

  it('falls back cleanly on malformed JSON without crashing or mid-word breaks', () => {
    const html = renderCanvasAction('[canvas: custom_action] {bad json payload');

    expect(html).toContain('Custom action');
    expect(html).toContain('{bad json payload');
    expect(html).not.toContain('break-all');
  });
});
