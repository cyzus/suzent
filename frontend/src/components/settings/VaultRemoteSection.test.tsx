import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import { ConnectedRemote, type VaultRemoteStatus } from './VaultRemoteSection';

function render(status: VaultRemoteStatus): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <ConnectedRemote status={status} busy={false} onSync={() => {}} onDisconnect={() => {}} />
    </I18nProvider>
  );
}

const base: VaultRemoteStatus = {
  available: true,
  connected: true,
  url: 'https://github.com/me/suzent-vault.git',
  github: true,
  lastSyncAt: '2026-12-03T09:00:00+00:00',
  ahead: 0,
  behind: 0,
};

describe('vault sync through a Git repository', () => {
  it('shows the remote and when it last synced', () => {
    const html = render(base);
    expect(html).toContain('https://github.com/me/suzent-vault.git');
    expect(html).toContain('Synced ');
    expect(html).toContain('Sync now');
  });

  it('holds the upload when keys are found and lets the user upload anyway', () => {
    const html = render({
      ...base,
      ahead: 1,
      blocked: [
        { path: 'Keys.md', kind: 'Anthropic API key', commit: 'abc1234', fingerprint: 'f1' },
      ],
    });
    expect(html).toContain('Waiting: possible keys found');
    expect(html).toContain('Keys.md');
    expect(html).toContain('Upload anyway');
    expect(html).toContain('Waiting to upload: 1');
  });

  it('says when pages were kept as two copies', () => {
    const html = render({
      ...base,
      lastMerge: 'copies',
      conflictCopies: ['Tea (DESK conflicted copy 2026-12-03).md'],
    });
    expect(html).toContain('kept as two copies (1)');
  });
});
