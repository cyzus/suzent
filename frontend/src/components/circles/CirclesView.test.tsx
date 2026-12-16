import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { CirclesProvider } from './CirclesProvider';
import { CirclesSidebar } from './CirclesSidebar';
import { CirclesView } from './CirclesView';

vi.mock('../../i18n', () => ({
  useI18n: () => ({ locale: 'en', t: (key: string) => key }),
}));

describe('CirclesView', () => {
  it('opens on the setup screen while it looks for enoxian', () => {
    const html = renderToStaticMarkup(
      <CirclesProvider>
        <CirclesView />
      </CirclesProvider>
    );
    expect(html).toContain('circles.setupTitle');
    expect(html).toContain('circles.loading');
  });

  it('shows a way back to chats in the sidebar', () => {
    const html = renderToStaticMarkup(
      <CirclesProvider>
        <CirclesSidebar onBack={() => {}} />
      </CirclesProvider>
    );
    expect(html).toContain('circles.backToChats');
    expect(html).not.toContain('circles.newCircle');
  });
});
