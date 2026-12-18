import { describe, expect, it } from 'vitest';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { I18nProvider } from '../../i18n';
import { isBrowserActionEvent, type BrowserActionEvent } from '../../lib/browserPreview';
import { BrowserActionStatusBar } from './BrowserActionStatusBar';

const renderBar = (node: React.ReactElement): string =>
  renderToStaticMarkup(<I18nProvider>{node}</I18nProvider>);

describe('BrowserActionStatusBar', () => {
  it('validates action telemetry payloads', () => {
    expect(
      isBrowserActionEvent({
        type: 'action',
        command: 'click',
        tag: 'CLICK',
        summary: 'CLICK · "Submit"',
      })
    ).toBe(true);
    expect(isBrowserActionEvent({ type: 'frame', data: 'abc' })).toBe(false);
    expect(isBrowserActionEvent(null)).toBe(false);
  });

  it('renders idle, active batch step, and last action states cleanly', () => {
    const idleHtml = renderBar(
      <BrowserActionStatusBar
        action={null}
        acting={false}
        idleLabel="Agent ready · idle"
        hint="Follows active tab"
      />
    );
    expect(idleHtml).toContain('Agent ready · idle');
    expect(idleHtml).toContain('Follows active tab');
    expect(idleHtml).toContain('data-acting="false"');

    const action: BrowserActionEvent = {
      type: 'action',
      command: 'fill',
      tag: 'FILL',
      ref: '@g1e2',
      target: 'Password',
      value: '••••••',
      sensitive: true,
      summary: 'FILL · "Password" · ••••••',
      step: '2/3',
    };

    const activeHtml = renderBar(
      <BrowserActionStatusBar
        action={action}
        acting={true}
        idleLabel="Agent ready · idle"
        hint="Follows active tab"
      />
    );
    expect(activeHtml).toContain('data-acting="true"');
    expect(activeHtml).toContain('2/3');
    expect(activeHtml).toContain('FILL · &quot;Password&quot; · ••••••');

    const settledHtml = renderBar(
      <BrowserActionStatusBar
        action={action}
        acting={false}
        idleLabel="Agent ready · idle"
        hint="Follows active tab"
      />
    );
    expect(settledHtml).toContain('data-acting="false"');
    expect(settledHtml).toContain('FILL · &quot;Password&quot; · ••••••');
  });
});
