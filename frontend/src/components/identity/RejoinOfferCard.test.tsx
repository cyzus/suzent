import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import { RejoinRows } from '../settings/RejoinRequests';
import { RejoinOfferCard } from './RejoinOfferCard';

function render(node: React.ReactElement): string {
  return renderToStaticMarkup(<I18nProvider>{node}</I18nProvider>);
}

describe('rejoining', () => {
  it('shows who offers to take a restored computer back, and what it would sync with', () => {
    const html = render(
      <RejoinOfferCard
        rejoin={{ offer: { by: 'MacBook', devices: ['MacBook', 'iPhone'] } }}
        onChanged={() => {}}
        onRefreshed={() => {}}
      />
    );
    expect(html).toContain('MacBook offers to take this computer back.');
    expect(html).toContain('You will sync with: MacBook, iPhone.');
    expect(html).toContain('If MacBook is a device you lost');
  });

  it('waits quietly until another device answers', () => {
    const html = render(
      <RejoinOfferCard rejoin={{ offer: null }} onChanged={() => {}} onRefreshed={() => {}} />
    );
    expect(html).toContain('Looking for your other devices');
  });

  it('lists restored computers asking to come back', () => {
    const html = render(
      <RejoinRows
        requests={[{ device_key: 'k', fingerprint: 'abcd', name: 'New PC', seen_at: 0 }]}
        busy={false}
        error={null}
        onDecide={() => {}}
      />
    );
    expect(html).toContain('New PC was restored and asks to come back');
    expect(html).toContain('Take back');
  });
});
