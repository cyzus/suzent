import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../../i18n';
import { MemoryTab } from './MemoryTab';

describe('memory settings', () => {
  it('shows the vault without exposing host mounts', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <MemoryTab />
      </I18nProvider>
    );
    expect(html).toContain('Memory vault');
    expect(html).not.toContain('Model Roles');
    expect(html).not.toContain('/mnt/');
    expect(html).not.toContain('Host folder');
    expect(html).not.toContain('Choose folder');
  });

  it('shows how to connect other agents and the write switch', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <MemoryTab />
      </I18nProvider>
    );
    expect(html).toContain('claude mcp add suzent -- suzent mcp serve');
    expect(html).toContain('Let them save memories');
  });
});
