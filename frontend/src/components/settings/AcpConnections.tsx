import { CopyButton } from './CopyButton';
import React, { useCallback, useEffect, useState } from 'react';
import { TrashIcon } from '@heroicons/react/24/outline';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { useI18n } from '../../i18n';
import { decideAcpPairing, fetchAcpPairing, revokeAcpGrant } from '../../lib/acpPairing';
import type { AcpPairingStatus } from '../../lib/acpPairing';
import { SectionCardHeader, SettingsCard } from './SettingsCard';

export function AcpConnections(): React.ReactElement {
  const { t, locale } = useI18n();
  const [status, setStatus] = useState<AcpPairingStatus>({ pending: [], grants: [] });
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const refresh = useCallback(async () => setStatus(await fetchAcpPairing()), []);

  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const next = await fetchAcpPairing();
        if (!cancelled) setStatus(next);
      } catch (e) {
        if (!cancelled) setError(String(e));
      }
    };
    void poll();
    const timer = setInterval(() => void poll(), 3000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  const act = async (action: () => Promise<unknown>): Promise<void> => {
    setBusy(true);
    setError('');
    try {
      await action();
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard className="space-y-3">
      <SectionCardHeader
        className="mb-0!"
        title={t('settings.acp.connectionsTitle')}
        description={t('settings.acp.connectionsDesc')}
      />
      <dl className="divide-y divide-neutral-200 border border-neutral-200 bg-neutral-50/50 text-xs dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-950/30">
        <div className="flex items-center justify-between gap-3 px-3 py-2">
          <dt className="text-neutral-500 dark:text-zinc-400">{t('settings.acp.command')}</dt>
          <dd className="flex items-center gap-2 font-mono text-neutral-900 dark:text-white">
            <code>suzent</code>
            <CopyButton value="suzent" label={t('settings.acp.command')} />
          </dd>
        </div>
        <div className="flex items-center justify-between gap-3 px-3 py-2">
          <dt className="text-neutral-500 dark:text-zinc-400">{t('settings.acp.arguments')}</dt>
          <dd className="flex items-center gap-2 font-mono text-neutral-900 dark:text-white">
            <code>acp</code>
            <CopyButton value="acp" label={t('settings.acp.arguments')} />
          </dd>
        </div>
      </dl>
      {error && (
        <p role="alert" className="text-xs text-red-700 dark:text-red-300">
          {error}
        </p>
      )}
      {status.pending.length > 0 && (
        <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
          {status.pending.map((item) => (
            <div key={item.request_id} className="p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-semibold wrap-break-word">{item.client_name}</p>
                <span className="text-xs font-medium text-amber-700 dark:text-amber-400">
                  {t('settings.acp.pendingApproval')}
                </span>
              </div>
              <p className="text-xs text-neutral-600 dark:text-zinc-300">
                {t('settings.acp.pairingCode')}:{' '}
                <code className="font-mono font-semibold text-neutral-900 dark:text-white">
                  {item.code}
                </code>
              </p>
              <label className="flex items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={!!confirmed[item.request_id]}
                  onChange={(e) =>
                    setConfirmed((previous) => ({
                      ...previous,
                      [item.request_id]: e.target.checked,
                    }))
                  }
                />
                {t('settings.acp.confirmCode')}
              </label>
              <div className="flex flex-wrap gap-2">
                <BrutalButton
                  size="sm"
                  variant="primary"
                  disabled={busy || !confirmed[item.request_id]}
                  onClick={() => void act(() => decideAcpPairing(item.request_id, true))}
                >
                  {t('settings.acp.approveConnection')}
                </BrutalButton>
                <BrutalButton
                  size="sm"
                  surface="flat"
                  disabled={busy}
                  onClick={() => void act(() => decideAcpPairing(item.request_id, false))}
                >
                  {t('settings.acp.declineConnection')}
                </BrutalButton>
              </div>
            </div>
          ))}
        </div>
      )}
      {status.grants.length > 0 && (
        <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
          {status.grants.map((grant) => (
            <div
              key={grant.grant_id}
              className="flex items-center justify-between gap-3 px-3.5 py-2.5"
            >
              <div className="min-w-0">
                <p className="text-sm font-semibold wrap-break-word">{grant.client_name}</p>
                <p className="text-xs text-neutral-500 dark:text-zinc-400">
                  <time dateTime={new Date(grant.approved_at * 1000).toISOString()}>
                    {new Date(grant.approved_at * 1000).toLocaleString(locale)}
                  </time>
                  {' · '}
                  <code className="font-mono">{grant.grant_id}</code>
                </p>
              </div>
              <BrutalIconButton
                variant="default"
                disabled={busy}
                onClick={() => void act(() => revokeAcpGrant(grant.grant_id))}
                label={t('settings.acp.revokeConnection')}
                className="shrink-0 hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
              >
                <TrashIcon className="h-4 w-4 stroke-[1.75]" aria-hidden="true" />
              </BrutalIconButton>
            </div>
          ))}
        </div>
      )}
    </SettingsCard>
  );
}
