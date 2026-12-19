import React, { useCallback, useEffect, useRef, useState } from 'react';

import { useI18n } from '../../i18n';
import { getApiBase } from '../../lib/api';
import { fetchGitHubAuthStatus, pollGitHubAuth, startGitHubAuth } from '../../lib/dataApi';
import { openExternal } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { BrutalButton } from '../BrutalButton';
import { Badge } from './SettingsCard';

export interface SecretHit {
  path: string;
  kind: string;
  commit: string;
  fingerprint: string;
}

export interface VaultRemoteStatus {
  available: boolean;
  connected: boolean;
  url?: string | null;
  github?: boolean;
  lastSyncAt?: string | null;
  lastError?: string | null;
  ahead?: number;
  behind?: number;
  syncing?: boolean;
  blocked?: SecretHit[];
  lastMerge?: 'git' | 'agent' | 'copies' | null;
  conflictCopies?: string[];
  tooLarge?: string[];
  usedOldSync?: boolean;
}

interface SyncResponse {
  status: VaultRemoteStatus;
  report?: { outcome: string; error?: string | null };
}

class RequestError extends Error {
  code?: string;
  installUrl?: string;
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${getApiBase()}${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new RequestError(
      data?.report?.error || data?.error || response.statusText || 'Request failed'
    );
    error.code = data?.code;
    error.installUrl = data?.installUrl;
    throw error;
  }
  return data as T;
}

type Notice = { text: string; tone: 'ok' | 'error'; installUrl?: string };

interface Props {
  /** The vault sits in a cloud-drive folder, which rules Git sync out. */
  cloudProvider: string | null;
}

/** Share the vault's history with the user's other computers through a Git remote. */
export function VaultRemoteSection({ cloudProvider }: Props): React.ReactElement | null {
  const { t } = useI18n();
  const [status, setStatus] = useState<VaultRemoteStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [customOpen, setCustomOpen] = useState(false);
  const [url, setUrl] = useState('');
  const [deviceCode, setDeviceCode] = useState<{ code: string; uri: string } | null>(null);
  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await call<VaultRemoteStatus>('/memory/notebook/remote'));
    } catch {
      setStatus(null);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    return () => {
      window.clearInterval(timer);
      if (pollTimer.current) clearTimeout(pollTimer.current);
    };
  }, [refresh]);

  const run = async (action: () => Promise<SyncResponse>): Promise<void> => {
    setBusy(true);
    setNotice(null);
    try {
      const result = await action();
      setStatus(result.status);
      if (result.report?.outcome === 'error') {
        setNotice({
          text: result.report.error || t('settings.data.notebook.remote.failed'),
          tone: 'error',
        });
      }
    } catch (err) {
      const error = err as RequestError;
      setNotice({
        text:
          error.code === 'install_app'
            ? t('settings.data.notebook.remote.installApp')
            : error.message,
        tone: 'error',
        installUrl: error.installUrl,
      });
    } finally {
      setBusy(false);
    }
  };

  const connectGitHub = (): Promise<void> =>
    run(() => call<SyncResponse>('/memory/notebook/remote/github', {}));

  const signInThenConnect = async (): Promise<void> => {
    setNotice(null);
    try {
      const auth = await fetchGitHubAuthStatus();
      if (auth.authenticated && !auth.token_expired) return connectGitHub();
      const flow = await startGitHubAuth();
      setDeviceCode({ code: flow.user_code, uri: flow.verification_uri });
      const poll = (interval: number): void => {
        pollTimer.current = setTimeout(async () => {
          try {
            const result = await pollGitHubAuth(flow.session_id);
            if (result.status === 'complete') {
              setDeviceCode(null);
              await connectGitHub();
            } else if (result.status === 'pending') {
              poll(result.interval ?? interval);
            } else {
              setDeviceCode(null);
              setNotice({ text: t('settings.data.notebook.remote.signInStopped'), tone: 'error' });
            }
          } catch {
            poll(interval);
          }
        }, interval * 1000);
      };
      poll(flow.interval);
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : String(err), tone: 'error' });
    }
  };

  const connectUrl = (): Promise<void> =>
    run(() => call<SyncResponse>('/memory/notebook/remote', { url: url.trim() }));

  if (!status?.available) return null;
  if (!status.connected && cloudProvider && !status.usedOldSync && !notice) return null;

  return (
    <div className="space-y-3 border-t border-neutral-200 pt-4 dark:border-zinc-800">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-xs font-medium text-neutral-500 dark:text-zinc-400">
          {t('settings.data.notebook.remote.title')}
        </h4>
        {status.connected && (
          <Badge tone="blue">
            {status.github
              ? t('settings.data.notebook.remote.viaGitHub')
              : t('settings.data.notebook.remote.viaGit')}
          </Badge>
        )}
      </div>

      {!status.connected && cloudProvider && (
        <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
          {t('settings.data.notebook.remote.cloudFirst', { name: cloudProvider })}
        </p>
      )}

      {!status.connected && !cloudProvider && (
        <div className="space-y-3">
          {status.usedOldSync && (
            <p className="text-xs leading-relaxed font-bold text-brutal-black dark:text-white">
              {t('settings.data.notebook.remote.oldSyncRetired')}
            </p>
          )}
          <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
            {t('settings.data.notebook.remote.intro')}
          </p>
          <div className="flex flex-wrap gap-2">
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              disabled={busy || deviceCode !== null}
              onClick={() => void signInThenConnect()}
            >
              {busy
                ? t('settings.data.notebook.remote.connecting')
                : t('settings.data.notebook.remote.useGitHub')}
            </BrutalButton>
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              disabled={busy}
              onClick={() => setCustomOpen((open) => !open)}
            >
              {t('settings.data.notebook.remote.useOther')}
            </BrutalButton>
          </div>
          {deviceCode && (
            <div className="space-y-2 border border-neutral-200 p-3 text-sm dark:border-zinc-700">
              <p>{t('settings.data.notebook.remote.enterCode')}</p>
              <p className="font-mono text-lg font-bold tracking-widest">{deviceCode.code}</p>
              <BrutalButton
                type="button"
                size="xs"
                surface="flat"
                onClick={() => void openExternal(deviceCode.uri)}
              >
                {t('settings.data.notebook.remote.openGitHub')}
              </BrutalButton>
            </div>
          )}
          {customOpen && (
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                onKeyDown={(e) => {
                  if (isImeComposing(e)) return;
                  if (e.key === 'Enter' && url.trim() && !busy) void connectUrl();
                }}
                placeholder="git@nas.local:me/vault.git"
                aria-label={t('settings.data.notebook.remote.urlLabel')}
                className="min-w-0 flex-1 border border-neutral-300 px-2 py-1 font-mono text-xs focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-950 dark:focus:border-zinc-400"
              />
              <BrutalButton
                type="button"
                size="sm"
                surface="flat"
                disabled={busy || !url.trim()}
                onClick={() => void connectUrl()}
              >
                {t('settings.data.notebook.remote.connect')}
              </BrutalButton>
            </div>
          )}
        </div>
      )}

      {status.connected && (
        <ConnectedRemote
          status={status}
          busy={busy || Boolean(status.syncing)}
          onSync={(pushSecrets) =>
            void run(() => call<SyncResponse>('/memory/notebook/remote/sync', { pushSecrets }))
          }
          onDisconnect={() =>
            void run(() => call<SyncResponse>('/memory/notebook/remote/disconnect', {}))
          }
        />
      )}

      {notice && (
        <div
          role="status"
          className={`border p-3 text-sm ${notice.tone === 'error' ? 'border-red-300 bg-red-50 text-red-800 dark:bg-red-400/10 dark:text-red-300 dark:border-red-400/25' : 'border-emerald-200 bg-emerald-50 text-emerald-900 dark:bg-emerald-400/10 dark:text-emerald-300 dark:border-emerald-400/25'}`}
        >
          <p className="wrap-break-word">{notice.text}</p>
          {notice.installUrl && (
            <BrutalButton
              type="button"
              size="xs"
              surface="flat"
              className="mt-2"
              onClick={() => void openExternal(notice.installUrl ?? '')}
            >
              {t('settings.data.notebook.remote.openInstall')}
            </BrutalButton>
          )}
        </div>
      )}
    </div>
  );
}

export function ConnectedRemote({
  status,
  busy,
  onSync,
  onDisconnect,
}: {
  status: VaultRemoteStatus;
  busy: boolean;
  onSync: (pushSecrets: boolean) => void;
  onDisconnect: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const blocked = status.blocked ?? [];
  const copies = status.conflictCopies ?? [];
  const tooLarge = status.tooLarge ?? [];

  let dot = 'bg-emerald-500/80 dark:bg-emerald-400/80';
  let line = status.lastSyncAt
    ? t('settings.data.notebook.remote.syncedAt', {
        time: new Date(status.lastSyncAt).toLocaleString(),
      })
    : t('settings.data.notebook.remote.notYet');
  if (status.syncing) {
    dot = 'bg-neutral-500 dark:bg-zinc-400';
    line = t('settings.data.notebook.remote.syncing');
  } else if (blocked.length > 0) {
    dot = 'bg-amber-500';
    line = t('settings.data.notebook.remote.blocked');
  } else if (status.lastError) {
    dot = 'bg-red-500';
    line = t('settings.data.notebook.remote.error');
  }

  return (
    <div className="space-y-3">
      <div className="break-all border border-neutral-200 bg-neutral-50 px-3 py-2 font-mono text-xs dark:border-zinc-700 dark:bg-zinc-950">
        {status.url}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${dot}`} />
        <span className="font-medium text-neutral-800 dark:text-zinc-200">{line}</span>
        {(status.ahead ?? 0) > 0 && (
          <span className="text-xs text-neutral-600 dark:text-neutral-400">
            {t('settings.data.notebook.remote.ahead', { count: String(status.ahead) })}
          </span>
        )}
      </div>

      {status.lastError && !status.syncing && (
        <p className="wrap-break-word text-xs text-brutal-red dark:text-red-300">
          {status.lastError}
        </p>
      )}

      {blocked.length > 0 && (
        <div className="space-y-2 border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-100">
          <p>{t('settings.data.notebook.remote.blockedBody')}</p>
          <ul className="list-disc space-y-1 pl-5 text-xs">
            {blocked.map((hit) => (
              <li key={hit.fingerprint}>
                <span className="font-mono">{hit.path}</span> · {hit.kind}
              </li>
            ))}
          </ul>
          <BrutalButton
            type="button"
            size="xs"
            surface="flat"
            disabled={busy}
            onClick={() => onSync(true)}
          >
            {t('settings.data.notebook.remote.pushAnyway')}
          </BrutalButton>
        </div>
      )}

      {copies.length > 0 && (
        <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
          {t('settings.data.notebook.remote.copies', { count: String(copies.length) })}
        </p>
      )}
      {status.lastMerge === 'agent' && copies.length === 0 && (
        <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
          {t('settings.data.notebook.remote.mergedByAgent')}
        </p>
      )}
      {tooLarge.length > 0 && (
        <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
          {t('settings.data.notebook.remote.tooLarge', {
            count: String(tooLarge.length),
            files: tooLarge.slice(0, 3).join(', '),
          })}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <BrutalButton
          type="button"
          size="sm"
          surface="flat"
          disabled={busy}
          onClick={() => onSync(false)}
        >
          {status.syncing
            ? t('settings.data.notebook.remote.syncing')
            : t('settings.data.notebook.remote.syncNow')}
        </BrutalButton>
        {confirmDisconnect ? (
          <>
            <BrutalButton
              type="button"
              size="sm"
              variant="danger"
              disabled={busy}
              onClick={onDisconnect}
            >
              {t('settings.data.notebook.remote.confirmDisconnect')}
            </BrutalButton>
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              onClick={() => setConfirmDisconnect(false)}
            >
              {t('settings.data.notebook.move.cancel')}
            </BrutalButton>
          </>
        ) : (
          <BrutalButton
            type="button"
            size="sm"
            surface="flat"
            disabled={busy}
            onClick={() => setConfirmDisconnect(true)}
          >
            {t('settings.data.notebook.remote.disconnect')}
          </BrutalButton>
        )}
      </div>
    </div>
  );
}
