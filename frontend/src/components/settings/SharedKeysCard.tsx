import React, { useCallback, useEffect, useState } from 'react';
import { KeyIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { fetchSharedApiKeys, setApiKeyLocalOnly, type SharedApiKey } from '../../lib/api';
import { isDesktop } from '../../lib/desktop';
import { BrutalOnOff } from '../BrutalOnOff';
import { onIdentityChanged } from '../identity/identityEvents';
import { CollapsibleSettingsCard, SettingsListItem } from './SettingsCard';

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
      <p className="mb-2 text-xs text-neutral-500">{t('identity.sharedKeysDescription')}</p>
      <div className="space-y-2">
        {keys.map((key) => (
          <SettingsListItem key={key.name}>
            <div className="flex items-center gap-3 px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-bold">{key.provider}</div>
                <div className="text-[11px] text-neutral-500">
                  {key.local_only
                    ? t('identity.sharedKeyLocal')
                    : key.from_device
                      ? t('identity.sharedKeyFrom', { name: key.from_device })
                      : t('identity.sharedKeyHere')}
                </div>
              </div>
              <span className="text-xs">{t('identity.sharedKeyLocalLabel')}</span>
              <BrutalOnOff
                size="sm"
                checked={key.local_only}
                disabled={busy}
                aria-label={t('identity.sharedKeyLocalLabel')}
                onChange={(next) => void toggle(key, next)}
              />
            </div>
          </SettingsListItem>
        ))}
      </div>
      {error && <p className="mt-2 text-xs font-bold text-brutal-red">{error}</p>}
    </CollapsibleSettingsCard>
  );
}
