import { useI18n } from '../../i18n';
import React, { useCallback, useEffect, useState } from 'react';
import { TrashIcon } from '@heroicons/react/24/outline';
import {
  createHostToken,
  fetchApprovedDevices,
  revokeDevice,
  type ApprovedDevice,
} from '../../lib/api';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { CopyButton } from './CopyButton';
import { SettingsCard, SectionCardHeader, SettingsListAction } from './SettingsCard';
import { relativeTime } from '../../lib/chatUtils';

/**
 * Host-token management: mint, list, revoke full-scope credentials.
 *
 * Self-contained: fetches its own device list filtered to scope=full, so it
 * can live in SecurityTab without threading state from DevicesTab.
 */
export function HostTokenCard(): React.ReactElement {
  const { t } = useI18n();
  const [minted, setMinted] = useState<string | null>(null);
  const [tokens, setTokens] = useState<ApprovedDevice[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const all = await fetchApprovedDevices();
      setTokens(all.filter((d) => d.scope === 'full'));
    } catch {
      /* non-critical */
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const mint = useCallback(async () => {
    setBusy('mint');
    setError(null);
    try {
      const { token } = await createHostToken('Host access');
      setMinted(token);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }, [refresh]);

  const revoke = useCallback(
    async (deviceId: string) => {
      setBusy(deviceId);
      setError(null);
      try {
        await revokeDevice(deviceId);
        await refresh();
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setBusy(null);
      }
    },
    [refresh]
  );

  return (
    <SettingsCard>
      <SectionCardHeader
        iconTone="black"
        icon={
          <svg
            className="w-6 h-6"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M15.75 5.25a3 3 0 013 3m3 0a6 6 0 01-7.029 5.912c-.563-.097-1.159.026-1.563.43L10.5 17.25H8.25v2.25H6v2.25H2.25v-2.818c0-.597.237-1.17.659-1.591l6.499-6.499c.404-.404.527-1 .43-1.563A6 6 0 1121.75 8.25z"
            />
          </svg>
        }
        title="Host tokens"
        description="Full-access credentials for remote administration. Treat these like root passwords."
        actions={
          <BrutalButton disabled={busy === 'mint'} onClick={mint}>
            Create token
          </BrutalButton>
        }
      />

      {error && (
        <div className="border border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-950/30 text-red-800 dark:text-red-200 px-3 py-2 text-xs font-mono mb-3">
          {error}
        </div>
      )}

      {minted && (
        <div className="border border-red-300 bg-red-50/50 dark:border-red-500/40 dark:bg-red-950/20 px-3 py-2 space-y-1 mb-3">
          <div className="text-[11px] font-bold uppercase text-brutal-red">
            Copy now — shown once
          </div>
          <div className="flex items-center gap-2">
            <code className="flex-1 font-mono text-xs break-all">{minted}</code>
            <CopyButton value={minted} tone="red" />
            <SettingsListAction onClick={() => setMinted(null)}>Dismiss</SettingsListAction>
          </div>
        </div>
      )}

      {tokens.length > 0 ? (
        <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
          {tokens.map((tok) => (
            <div
              key={tok.device_id}
              className="flex items-center justify-between gap-3 px-3.5 py-2.5"
            >
              <div className="flex items-center gap-2 min-w-0">
                <span
                  className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                    tok.connected
                      ? 'bg-emerald-500/80 dark:bg-emerald-400/80'
                      : 'bg-neutral-300 dark:bg-zinc-600'
                  }`}
                />
                <span className="font-semibold text-sm truncate">{tok.display_name}</span>
                {tok.token_hint && (
                  <code className="text-[11px] text-neutral-500 dark:text-neutral-400">
                    {tok.token_hint}
                  </code>
                )}
                {tok.approved_at && (
                  <span className="text-[11px] text-neutral-400 dark:text-zinc-500">
                    {relativeTime(tok.approved_at)}
                  </span>
                )}
              </div>
              <BrutalIconButton
                variant="default"
                disabled={busy === tok.device_id}
                onClick={() => revoke(tok.device_id)}
                label={t('common.remove')}
                className="hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
              >
                <TrashIcon className="h-4 w-4 stroke-[1.75]" aria-hidden="true" />
              </BrutalIconButton>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-xs text-neutral-500 dark:text-neutral-400">
          {t('settings.concise.noHostTokens')}
        </p>
      )}
    </SettingsCard>
  );
}
