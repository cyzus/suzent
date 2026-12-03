import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../i18n';
import { ModelKeyNotice } from './ModelKeyNotice';

describe('model key notice', () => {
  it('names the missing key and the model chats use meanwhile', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <ModelKeyNotice
          fallback={{
            wanted: 'anthropic/claude-sonnet',
            provider: 'Anthropic',
            using: 'deepseek/deepseek-chat',
          }}
          onOpenSettings={() => {}}
        />
      </I18nProvider>
    );
    expect(html).toContain('This computer has no Anthropic key yet');
    expect(html).toContain('deepseek/deepseek-chat');
    expect(html).toContain('Add the key');
  });

  it('shows nothing when the saved model can run here', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <ModelKeyNotice fallback={null} onOpenSettings={() => {}} />
      </I18nProvider>
    );
    expect(html).toBe('');
  });
});
