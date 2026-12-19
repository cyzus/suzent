import React, { useEffect, useState } from 'react';
import { DevicePhoneMobileIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { getApiBase } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { SectionCardHeader, SettingsCard } from './SettingsCard';

interface SubscribedPhone {
  device_id: string;
  name: string;
  platform: 'ios' | 'android';
  events?: ('reply' | 'inbox')[];
}

interface PhoneAlertStatus {
  phones?: SubscribedPhone[];
}

const ENDPOINT = (): string => `${getApiBase()}/config/phone-alerts`;

async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => ({}))) as { error?: string };
  return body.error ?? response.statusText;
}

export function PhoneAlertsCard(): React.ReactElement {
  const { t } = useI18n();
  const [phones, setPhones] = useState<SubscribedPhone[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);

  useEffect(() => {
    void fetch(ENDPOINT())
      .then((response) => response.json() as Promise<PhoneAlertStatus>)
      .then((loaded) => setPhones(loaded.phones ?? []))
      .catch(() => setPhones([]));
  }, []);

  const sendTest = async (): Promise<void> => {
    setBusy(true);
    setMessage(null);
    try {
      const response = await fetch(`${ENDPOINT()}/test`, { method: 'POST' });
      if (!response.ok) throw new Error(await readError(response));
      setMessage({ tone: 'ok', text: t('settings.notifications.phone.testSent') });
    } catch (error) {
      setMessage({ tone: 'error', text: error instanceof Error ? error.message : String(error) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<DevicePhoneMobileIcon className="h-5 w-5" aria-hidden="true" />}
        title={t('settings.notifications.phone.title')}
        actions={
          phones.length > 0 ? (
            <BrutalButton
              type="button"
              size="xs"
              surface="flat"
              disabled={busy}
              onClick={() => void sendTest()}
            >
              {t('settings.notifications.phone.app.test')}
            </BrutalButton>
          ) : undefined
        }
      />
      <div className="space-y-2">
        {phones.length > 0 ? (
          <ul className="divide-y divide-neutral-200 border border-neutral-200 dark:divide-zinc-800 dark:border-zinc-700 text-sm">
            {phones.map((phone) => (
              <li key={phone.device_id} className="flex items-center gap-2.5 px-3 py-2">
                <DevicePhoneMobileIcon
                  className="h-4 w-4 text-neutral-500 dark:text-zinc-400"
                  aria-hidden="true"
                />
                <span className="font-medium text-neutral-900 dark:text-white">{phone.name}</span>
                <span className="text-xs text-neutral-500 dark:text-zinc-400">
                  {[
                    t('settings.notifications.phone.app.events.attention'),
                    ...(phone.events ?? []).map((event) =>
                      t(`settings.notifications.phone.app.events.${event}`)
                    ),
                  ].join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-neutral-500 dark:text-zinc-400">
            {t('settings.notifications.phone.app.empty')}
          </p>
        )}
        {message && (
          <p
            role={message.tone === 'error' ? 'alert' : 'status'}
            className={`text-xs ${message.tone === 'error' ? 'text-red-700 dark:text-red-300' : 'text-neutral-600 dark:text-zinc-300'}`}
          >
            {message.text}
          </p>
        )}
      </div>
    </SettingsCard>
  );
}
