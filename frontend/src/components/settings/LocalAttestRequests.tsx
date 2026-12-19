import React, { useCallback, useEffect, useState } from 'react';
import { LinkIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  decideLocalAttest,
  fetchLocalAttestRequests,
  type LocalAttestAsker,
  type LocalAttestRequests as Requests,
} from '../../lib/api';
import { verifyUser } from '../../lib/desktop';
import { confirmSensitive } from '../identity/identityEvents';
import { Badge, SettingsListAction } from './SettingsCard';

// enoxian asks every 15 seconds while it waits, so a request shows up soon.
const POLL_MS = 5000;

/**
 * enoxian on this computer asking to prove, in Circles, that it acts for this
 * identity. Once allowed here, Suzent keeps giving it a short-lived
 * certificate; disconnecting stops that. It is never listed as a device.
 */
export function LocalAttestRequests(): React.ReactElement | null {
  const { t } = useI18n();
  const [requests, setRequests] = useState<Requests | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchLocalAttestRequests()
      .then(setRequests)
      .catch(() => setRequests(null));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const decide = async (asker: LocalAttestAsker, allow: boolean) => {
    setBusy(true);
    setError(null);
    try {
      if (allow) {
        const ok = await confirmSensitive(
          verifyUser,
          t('identity.localAttestReason', { label: asker.label }),
          t('identity.localAttestConfirm', { label: asker.label, fingerprint: asker.fingerprint })
        );
        if (!ok) return;
      }
      setRequests(await decideLocalAttest(asker.device_key, allow));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (!requests) return null;
  return (
    <LocalAttestRows
      requests={requests}
      busy={busy}
      error={error}
      onDecide={(asker, allow) => void decide(asker, allow)}
    />
  );
}

const TEXT = {
  pending: 'identity.localAttestAsks',
  approved: 'identity.localAttestAllowed',
  denied: 'identity.localAttestDenied',
} as const;

/** The requests and their answers, without fetching anything. */
export function LocalAttestRows({
  requests,
  busy,
  error,
  onDecide,
}: {
  requests: Requests;
  busy: boolean;
  error: string | null;
  onDecide: (asker: LocalAttestAsker, allow: boolean) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  const rows: Array<{ asker: LocalAttestAsker; kind: 'pending' | 'approved' | 'denied' }> = [
    ...requests.pending.map((asker) => ({ asker, kind: 'pending' as const })),
    ...requests.approved.map((asker) => ({ asker, kind: 'approved' as const })),
    ...requests.denied.map((asker) => ({ asker, kind: 'denied' as const })),
  ];
  if (rows.length === 0) return null;
  return (
    <div className="mt-3 space-y-2">
      <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
        {rows.map(({ asker, kind }) => (
          <div
            key={asker.device_key}
            className="flex w-full flex-wrap items-center gap-3 px-4 py-3"
          >
            <LinkIcon className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="truncate text-sm font-semibold text-neutral-900 dark:text-white">
                  {t('identity.localAttestTitle')}
                </span>
                {kind === 'pending' && (
                  <Badge tone="neutral">{t('identity.localAttestWaiting')}</Badge>
                )}
              </div>
              <div className="mt-0.5 text-xs text-neutral-500 dark:text-zinc-400">
                <span className="font-mono">{asker.fingerprint}</span> ·{' '}
                {t(TEXT[kind], { label: asker.label })}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {kind !== 'approved' && (
                <SettingsListAction
                  tone="blue"
                  disabled={busy}
                  onClick={() => onDecide(asker, true)}
                >
                  {t('identity.localAttestAllow')}
                </SettingsListAction>
              )}
              {kind !== 'denied' && (
                <SettingsListAction
                  tone="red"
                  disabled={busy}
                  onClick={() => onDecide(asker, false)}
                >
                  {kind === 'approved'
                    ? t('identity.localAttestWithdraw')
                    : t('identity.localAttestDeny')}
                </SettingsListAction>
              )}
            </div>
          </div>
        ))}
      </div>
      {error && <p className="text-xs font-medium text-brutal-red">{error}</p>}
    </div>
  );
}
