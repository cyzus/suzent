import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import { PhoneAlertsCard } from './PhoneAlertsCard';

describe('PhoneAlertsCard', () => {
  it('asks to turn on alerts in the Suzent app and offers no other push app', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <PhoneAlertsCard />
      </I18nProvider>
    );

    expect(html).toContain('Phone alerts');
    expect(html).toContain('Suzent app');
    expect(html).toContain('turn on Alerts for this computer');
    expect(html).not.toContain('Another push app');
    expect(html).not.toContain('ntfy');
    expect(html).not.toContain('Send test');
  });
});
