import React, { useEffect, useState } from 'react';
import { DevicePhoneMobileIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { getApiBase } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { SettingsChoiceGroup } from './SettingsChoiceGroup';
import { SectionCardHeader, SettingsCard } from './SettingsCard';

type PushKind = 'ntfy' | 'bark' | 'webhook';

interface SubscribedPhone {
  device_id: string;
  name: string;
  platform: 'ios' | 'android';
  events?: ('reply' | 'inbox')[];
}

interface PhoneAlertStatus {
  configured: boolean;
  phones?: SubscribedPhone[];
  kind?: PushKind;
  server?: string;
  topic?: string;
  hasToken?: boolean;
}

const KINDS: PushKind[] = ['ntfy', 'bark', 'webhook'];
const DEFAULT_SERVER: Record<PushKind, string> = {
  ntfy: 'https://ntfy.sh',
  bark: 'https://api.day.app',
  webhook: '',
};

const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm font-mono focus-visible:outline focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

const ENDPOINT = (): string => `${getApiBase()}/config/phone-alerts`;

async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => ({}))) as { error?: string };
  return body.error ?? response.statusText;
}

export function PhoneAlertsCard(): React.ReactElement {
  const { t, locale } = useI18n();
  const [status, setStatus] = useState<PhoneAlertStatus | null>(null);
  const [kind, setKind] = useState<PushKind>('ntfy');
  const [server, setServer] = useState(DEFAULT_SERVER.ntfy);
  const [topic, setTopic] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);

  useEffect(() => {
    void fetch(ENDPOINT())
      .then((response) => response.json() as Promise<PhoneAlertStatus>)
      .then((loaded) => {
        setStatus(loaded);
        if (loaded.configured && loaded.kind) {
          setKind(loaded.kind);
          setServer(loaded.server ?? DEFAULT_SERVER[loaded.kind]);
        }
      })
      .catch(() => setStatus({ configured: false, phones: [] }));
  }, []);

  const chooseKind = (next: PushKind): void => {
    setKind(next);
    setServer(status?.kind === next && status.server ? status.server : DEFAULT_SERVER[next]);
    setTopic('');
    setToken('');
  };

  const run = async (action: () => Promise<string>): Promise<void> => {
    setBusy(true);
    setMessage(null);
    try {
      setMessage({ tone: 'ok', text: await action() });
    } catch (error) {
      setMessage({ tone: 'error', text: error instanceof Error ? error.message : String(error) });
    } finally {
      setBusy(false);
    }
  };

  const save = (): Promise<void> =>
    run(async () => {
      const response = await fetch(ENDPOINT(), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          kind,
          server,
          topic,
          token,
          language: locale === 'zh-CN' ? 'zh' : 'en',
        }),
      });
      if (!response.ok) throw new Error(await readError(response));
      setStatus((await response.json()) as PhoneAlertStatus);
      setTopic('');
      setToken('');
      return t('settings.notifications.phone.saved');
    });

  const sendTest = (to: 'phones' | 'service'): Promise<void> =>
    run(async () => {
      const response = await fetch(`${ENDPOINT()}/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ to }),
      });
      if (!response.ok) throw new Error(await readError(response));
      return t('settings.notifications.phone.testSent');
    });

  const turnOff = (): Promise<void> =>
    run(async () => {
      const response = await fetch(ENDPOINT(), { method: 'DELETE' });
      if (!response.ok) throw new Error(await readError(response));
      setStatus((await response.json()) as PhoneAlertStatus);
      return t('settings.notifications.phone.turnedOff');
    });

  const needsTopic = kind !== 'webhook';
  const phones = status?.phones ?? [];
  const topicLabel = t(`settings.notifications.phone.topic.${kind}`);

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<DevicePhoneMobileIcon className="h-5 w-5" aria-hidden="true" />}
        title={t('settings.notifications.phone.title')}
        description={t('settings.notifications.phone.desc')}
      />
      <div className="space-y-2">
        <h4 className="text-xs font-bold uppercase">
          {t('settings.notifications.phone.app.title')}
        </h4>
        {phones.length > 0 ? (
          <>
            <ul className="space-y-1 text-sm">
              {phones.map((phone) => (
                <li key={phone.device_id} className="flex items-center gap-2">
                  <DevicePhoneMobileIcon className="h-4 w-4" aria-hidden="true" />
                  <span>{phone.name}</span>
                  <span className="text-xs text-neutral-600 dark:text-neutral-400">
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
            <BrutalButton
              type="button"
              size="sm"
              disabled={busy}
              onClick={() => void sendTest('phones')}
            >
              {t('settings.notifications.phone.app.test')}
            </BrutalButton>
          </>
        ) : (
          <p className="text-sm text-neutral-600 dark:text-neutral-400">
            {t('settings.notifications.phone.app.empty')}
          </p>
        )}
      </div>
      <form
        className="space-y-3 border-t border-brutal-black pt-4"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <div className="space-y-1">
          <h4 className="text-xs font-bold uppercase">
            {t('settings.notifications.phone.other.title')}
          </h4>
          <p className="text-sm text-neutral-600 dark:text-neutral-400">
            {t('settings.notifications.phone.other.desc')}
          </p>
        </div>
        <SettingsChoiceGroup
          label={t('settings.notifications.phone.service')}
          value={kind}
          onChange={chooseKind}
          options={KINDS.map((value) => ({
            value,
            label: t(`settings.notifications.phone.kinds.${value}`),
          }))}
        />
        <label className="block space-y-1">
          <span className="text-xs font-bold uppercase">
            {t('settings.notifications.phone.server')}
          </span>
          <input
            type="url"
            value={server}
            onChange={(event) => setServer(event.target.value)}
            placeholder={DEFAULT_SERVER[kind] || 'https://example.com/hook'}
            className={inputClass}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        {needsTopic && (
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">{topicLabel}</span>
            <input
              type="password"
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              placeholder={status?.configured && status.kind === kind ? status.topic : topicLabel}
              className={inputClass}
              autoComplete="off"
              spellCheck={false}
            />
          </label>
        )}
        {kind !== 'bark' && (
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">
              {t('settings.notifications.phone.token')}
            </span>
            <input
              type="password"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              placeholder={
                status?.configured && status.kind === kind && status.hasToken
                  ? t('settings.notifications.phone.tokenSaved')
                  : t('settings.notifications.phone.tokenOptional')
              }
              className={inputClass}
              autoComplete="off"
            />
          </label>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <BrutalButton
            type="submit"
            variant="primary"
            size="sm"
            disabled={busy || !server.trim() || (needsTopic && !topic.trim())}
          >
            {t('settings.notifications.phone.save')}
          </BrutalButton>
          {status?.configured && (
            <>
              <BrutalButton
                type="button"
                size="sm"
                disabled={busy}
                onClick={() => void sendTest('service')}
              >
                {t('settings.notifications.phone.test')}
              </BrutalButton>
              <BrutalButton
                type="button"
                variant="danger"
                size="sm"
                disabled={busy}
                onClick={() => void turnOff()}
              >
                {t('settings.notifications.phone.turnOff')}
              </BrutalButton>
            </>
          )}
        </div>
        {message && (
          <p
            role={message.tone === 'error' ? 'alert' : 'status'}
            className={`text-sm ${message.tone === 'error' ? 'text-brutal-red' : ''}`}
          >
            {message.text}
          </p>
        )}
        <p className="text-xs text-neutral-600 dark:text-neutral-400">
          {t('settings.notifications.phone.privacy')}
        </p>
      </form>
    </SettingsCard>
  );
}
