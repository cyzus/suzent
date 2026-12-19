import React, { useCallback, useEffect, useState } from 'react';
import { KeyIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { fetchSharedApiKeys, setApiKeyLocalOnly, type SharedApiKey } from '../../lib/api';
import { isDesktop } from '../../lib/desktop';
import { BrutalOnOff } from '../BrutalOnOff';
import { onIdentityChanged } from '../identity/identityEvents';
import { CollapsibleSettingsCard } from './SettingsCard';

/** Settings → Devices: the API keys this computer shares with the user's others. */
export function SharedKeysCard(): React.ReactElement | null {
  const { t } = useI18n();
  const [keys, setKeys] = useState<SharedApiKey[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  const load = useCallback(() => {
    fetchSharedApiKeys()
      .then((status) => setKeys(status.keys))
      .catch(() => setKeys(null));
  }, []);

  useEffect(() => {
    load();
    return onIdentityChanged(load);
  }, [load]);

  if (!isDesktop() || !keys || keys.length === 0) return null;

  const toggle = async (key: SharedApiKey, localOnly: boolean): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await setApiKeyLocalOnly(key.name, localOnly);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const shared = keys.filter((key) => !key.local_only).length;

  return (
    <CollapsibleSettingsCard
      icon={<KeyIcon className="h-5 w-5 stroke-2" />}
      title={t('identity.sharedKeysTitle')}
      description={t('identity.sharedKeysSummary', { count: shared })}
      open={open}
      onOpenChange={setOpen}
      openLabel={t('identity.sharedKeysManage')}
      closeLabel={t('identity.sharedKeysHide')}
    >
      <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
        {keys.map((key) => (
          <div key={key.name} className="flex items-center gap-3 px-3.5 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold">{key.provider}</div>
              <div className="text-xs text-neutral-500 dark:text-zinc-400">
                {key.local_only
                  ? t('identity.sharedKeyLocal')
                  : key.from_device
                    ? t('identity.sharedKeyFrom', { name: key.from_device })
                    : t('identity.sharedKeyHere')}
              </div>
            </div>
            <span className="text-xs text-neutral-500 dark:text-zinc-400">
              {t('identity.sharedKeyLocalLabel')}
            </span>
            <BrutalOnOff
              size="sm"
              checked={key.local_only}
              disabled={busy}
              aria-label={t('identity.sharedKeyLocalLabel')}
              onChange={(next) => void toggle(key, next)}
            />
          </div>
        ))}
      </div>
      {error && <p className="mt-2 text-xs font-medium text-red-700 dark:text-red-300">{error}</p>}
    </CollapsibleSettingsCard>
  );
}
