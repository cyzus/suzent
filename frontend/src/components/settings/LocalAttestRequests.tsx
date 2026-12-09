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
import { Badge, SettingsListAction, SettingsListItem } from './SettingsCard';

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
      {rows.map(({ asker, kind }) => (
        <SettingsListItem key={asker.device_key}>
          <div className="flex w-full flex-wrap items-center gap-3 px-3 py-2.5">
            <LinkIcon className="h-5 w-5 shrink-0 stroke-2" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-bold">{t('identity.localAttestTitle')}</span>
                <span className="font-mono text-[11px] text-neutral-500">{asker.fingerprint}</span>
                {kind === 'pending' && (
                  <Badge tone="blue">{t('identity.localAttestWaiting')}</Badge>
                )}
              </div>
              <div className="text-[11px] text-neutral-500">
                {t(TEXT[kind], { label: asker.label })}
              </div>
            </div>
            {kind !== 'approved' && (
              <SettingsListAction tone="blue" disabled={busy} onClick={() => onDecide(asker, true)}>
                {t('identity.localAttestAllow')}
              </SettingsListAction>
            )}
            {kind !== 'denied' && (
              <SettingsListAction tone="red" disabled={busy} onClick={() => onDecide(asker, false)}>
                {kind === 'approved'
                  ? t('identity.localAttestWithdraw')
                  : t('identity.localAttestDeny')}
              </SettingsListAction>
            )}
          </div>
        </SettingsListItem>
      ))}
      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
    </div>
  );
}
