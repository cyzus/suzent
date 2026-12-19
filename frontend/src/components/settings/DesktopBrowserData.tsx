import React, { useState } from 'react';

import { useI18n } from '../../i18n';
import { desktopShell, invoke } from '../../lib/desktop';
import { shownComputer } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';

interface DesktopBrowserDataProps {
  keep: boolean;
  disabled: boolean;
  onKeepChange: (keep: boolean) => void;
}

/** Whether the built-in browser keeps sign-ins, and a way to forget them. */
export function DesktopBrowserData({
  keep,
  disabled,
  onKeepChange,
}: DesktopBrowserDataProps): React.ReactElement {
  const { t } = useI18n();
  const [clearing, setClearing] = useState(false);
  const [result, setResult] = useState<'cleared' | 'clearError' | null>(null);

  const clear = async (): Promise<void> => {
    setClearing(true);
    setResult(null);
    try {
      await invoke('agent_browser_clear_data');
      setResult('cleared');
    } catch {
      setResult('clearError');
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div>
        <label className="flex items-center gap-2.5 text-sm font-medium">
          <input
            type="checkbox"
            className="h-4 w-4 accent-neutral-900 dark:accent-zinc-200"
            checked={keep}
            disabled={disabled}
            onChange={(event) => onKeepChange(event.target.checked)}
          />
          {t('settings.browser.desktopPersistent')}
        </label>
        <p className="mt-1.5 text-xs text-neutral-500 dark:text-neutral-400">
          {t('settings.browser.desktopPersistentHelp')}
        </p>
      </div>
      {/* Clearing acts on this app's own browser, not the shown computer's. */}
      {desktopShell() === 'electron' && !shownComputer() && (
        <div className="flex flex-col items-start justify-center gap-1.5">
          <BrutalButton size="sm" surface="flat" disabled={clearing} onClick={() => void clear()}>
            {t('settings.browser.clearData')}
          </BrutalButton>
          {result && (
            <p role="status" className="text-xs font-medium text-neutral-600 dark:text-zinc-300">
              {t(`settings.browser.${result}`)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
