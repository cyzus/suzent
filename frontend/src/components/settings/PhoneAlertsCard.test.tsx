import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import { PhoneAlertsCard } from './PhoneAlertsCard';

describe('PhoneAlertsCard', () => {
  it('starts on ntfy with its public server and asks for a topic', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <PhoneAlertsCard />
      </I18nProvider>
    );

    expect(html).toContain('Phone alerts');
    expect(html).toContain('Suzent app');
    expect(html).toContain('turn on Alerts for this computer');
    expect(html).toContain('Another push app');
    expect(html).toContain('value="https://ntfy.sh"');
    expect(html).toContain('Topic');
    expect(html).toContain('Bark (iPhone)');
    expect(html).not.toContain('Send test');
  });
});
