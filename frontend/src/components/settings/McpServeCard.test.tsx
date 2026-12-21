import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../../i18n';
import { McpServeCard } from './McpServeCard';

describe('MCP serve card', () => {
  it('shows the command and one switch per capability', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <McpServeCard />
      </I18nProvider>
    );
    expect(html).toContain('claude mcp add suzent -- suzent mcp serve');
    expect(html).toContain('agy mcp add suzent -- suzent mcp serve');
    for (const label of [
      'Search your memory',
      'Save memories',
      'Search past chats',
      'Send you notifications',
    ]) {
      expect(html).toContain(label);
    }
  });
});
