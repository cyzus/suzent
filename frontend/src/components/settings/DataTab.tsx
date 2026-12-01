import React, { useState } from 'react';

import { useI18n } from '../../i18n';
import { GitHubSyncSection } from './GitHubSyncSection';
import { NotebookSection } from './NotebookSection';
import { SettingsHeader } from './SettingsHeader';
import { SettingsPage } from './SettingsCard';

type Notification = { text: string; isError: boolean };

export function DataTab({ onSyncComplete }: { onSyncComplete?: () => void }): React.ReactElement {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [notification, setNotification] = useState<Notification | null>(null);

  function notify(text: string, isError: boolean): void {
    setNotification({ text, isError });
  }

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.data.title')} />

      <NotebookSection />

      <GitHubSyncSection
        busy={busy}
        onBusyChange={setBusy}
        onNotify={notify}
        onSyncComplete={onSyncComplete}
      />

      {notification && (
        <div
          className={`border-2 border-brutal-black p-3 font-mono text-sm ${notification.isError ? 'bg-red-100 text-brutal-black dark:bg-red-400/10 dark:text-red-300 dark:border-red-400/25' : 'bg-green-100 text-brutal-black dark:bg-emerald-400/10 dark:text-emerald-300 dark:border-emerald-400/25'}`}
        >
          {notification.text}
        </div>
      )}
    </SettingsPage>
  );
}
