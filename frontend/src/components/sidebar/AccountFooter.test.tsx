import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { I18nProvider } from '../../i18n';
import { AccountFooter } from './AccountFooter';

describe('AccountFooter', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders a dedicated settings icon button at the bottom-right alongside the account/host button', () => {
    vi.stubGlobal('window', {
      location: { host: 'localhost:25314', hostname: 'localhost', protocol: 'http:' },
    });

    const html = renderToStaticMarkup(
      <I18nProvider>
        <AccountFooter onOpenSettings={() => {}} />
      </I18nProvider>
    );

    const buttons = html.match(/<button\b/g) ?? [];
    expect(buttons).toHaveLength(2);
    expect(html).toContain('aria-label="Settings"');
    expect(html).not.toContain('role="separator"');
    expect(html).not.toContain('role="menuitem"');
  });
});
