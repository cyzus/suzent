import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../i18n';
import { ListSkeleton, PageLoading } from './PageLoading';

describe('PageLoading', () => {
  it('puts the settings cube over a settings-shaped skeleton', () => {
    const html = renderToStaticMarkup(<PageLoading variant="settings" label="Loading config" />);

    expect(html).toContain('page-loading-skeleton');
    expect(html).toContain('cube-loading-settings');
    expect(html).toContain('Loading config');
  });

  it('uses the conveyor cube and list rows for plugins', () => {
    const html = renderToStaticMarkup(<PageLoading variant="plugins" label="Loading plugins" />);

    expect(html).toContain('cube-loading-skills');
    expect(html.match(/h-10 w-10/g)).toHaveLength(6);
  });

  it('uses the chat cube over message-shaped bars', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <PageLoading variant="chat" />
      </I18nProvider>
    );

    expect(html).toContain('core-connection-cluster');
    expect(html).toContain('justify-end');
  });

  it('staggers list skeleton rows', () => {
    const html = renderToStaticMarkup(<ListSkeleton rows={3} />);

    expect(html).toContain('--row:2');
  });
});
