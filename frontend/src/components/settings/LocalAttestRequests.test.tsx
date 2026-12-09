import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { LocalAttestRequests } from '../../lib/api';
import { LocalAttestRows } from './LocalAttestRequests';

const asker = {
  device_key: '08011220' + 'ab'.repeat(32),
  fingerprint: '0123456789abcdef',
  label: 'macbook-pro',
  at: 0,
};

function render(requests: LocalAttestRequests): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <LocalAttestRows requests={requests} busy={false} error={null} onDecide={() => {}} />
    </I18nProvider>
  );
}

describe('LocalAttestRows', () => {
  it('asks about a waiting request and shows its fingerprint', () => {
    const html = render({ pending: [asker], approved: [], denied: [] });
    expect(html).toContain('0123456789abcdef');
    expect(html).toContain('macbook-pro asks to prove it is you in Circles');
    expect(html).toContain('Allow');
    expect(html).toContain('Refuse');
  });

  it('offers to disconnect an allowed one', () => {
    const html = render({ pending: [], approved: [asker], denied: [] });
    expect(html).toContain('Disconnect');
    expect(html).not.toContain('Refuse');
  });

  it('shows nothing when nothing asked', () => {
    expect(render({ pending: [], approved: [], denied: [] })).toBe('');
  });
});
