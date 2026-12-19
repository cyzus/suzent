import React, { useCallback, useEffect, useState } from 'react';
import { ArrowUturnLeftIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  decideRejoinRequest,
  fetchRejoinRequests,
  type IdentityState,
  type RejoinRequest,
} from '../../lib/api';
import { verifyUser } from '../../lib/desktop';
import { confirmSensitive } from '../identity/identityEvents';
import { SettingsListAction } from './SettingsCard';

// Requests arrive with the roster sync, every few minutes at most.
const POLL_MS = 10_000;

/**
 * Computers restored from the recovery phrase or a security key, asking to
 * come back to the devices that still hold this identity.
 */
export function RejoinRequests({
  onChanged,
}: {
  onChanged: (state: IdentityState) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  const [requests, setRequests] = useState<RejoinRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchRejoinRequests()
      .then((found) => setRequests(found.requests))
      .catch(() => setRequests([]));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const decide = async (request: RejoinRequest, accept: boolean): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      if (accept) {
        const ok = await confirmSensitive(
          verifyUser,
          t('identity.rejoinReason', { name: request.name }),
          t('identity.rejoinConfirm', { name: request.name, fingerprint: request.fingerprint })
        );
        if (!ok) return;
      }
      const next = await decideRejoinRequest(request.device_key, accept);
      setRequests(next.requests);
      onChanged(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return <RejoinRows requests={requests} busy={busy} error={error} onDecide={decide} />;
}

/** The requests, without fetching anything. */
export function RejoinRows({
  requests,
  busy,
  error,
  onDecide,
}: {
  requests: RejoinRequest[];
  busy: boolean;
  error: string | null;
  onDecide: (request: RejoinRequest, accept: boolean) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  if (requests.length === 0 && !error) return null;
  return (
    <div className="mt-3 space-y-2">
      {requests.length > 0 && (
        <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
          {requests.map((request) => (
            <div
              key={request.device_key}
              className="flex w-full flex-wrap items-center gap-3 px-4 py-3"
            >
              <ArrowUturnLeftIcon className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400" />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-neutral-900 dark:text-white">
                    {t('identity.rejoinAsks', { name: request.name })}
                  </span>
                </div>
                <div className="mt-0.5 text-xs text-neutral-500 dark:text-zinc-400">
                  <span className="font-mono">{request.fingerprint}</span> ·{' '}
                  {t('identity.rejoinAsksHint')}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <SettingsListAction
                  tone="blue"
                  disabled={busy}
                  onClick={() => onDecide(request, true)}
                >
                  {t('identity.rejoinAccept')}
                </SettingsListAction>
                <SettingsListAction disabled={busy} onClick={() => onDecide(request, false)}>
                  {t('identity.rejoinIgnore')}
                </SettingsListAction>
              </div>
            </div>
          ))}
        </div>
      )}
      {error && <p className="text-xs font-medium text-brutal-red">{error}</p>}
    </div>
  );
}
