import { ClipboardDocumentIcon } from '@heroicons/react/24/outline';
import React, { useCallback, useEffect, useState } from 'react';
import { invoke } from '../../lib/desktop';

import { useI18n } from '../../i18n';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalOnOff } from '../BrutalOnOff';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { SectionCardHeader, SettingsCard, SettingsPage } from './SettingsCard';
import { SettingsHeader } from './SettingsHeader';
import { ServiceLogCard } from './ServiceLogCard';

interface ServiceStatus {
  installed: boolean;
  autostart: boolean;
  running: boolean;
  ready: boolean;
  pid: number | null;
  port: number | null;
  version: string | null;
  uptime_seconds: number | null;
  rss_bytes: number | null;
  error: string | null;
}

function parseStatus(raw: string): ServiceStatus {
  return JSON.parse(raw) as ServiceStatus;
}

function formatUptime(seconds: number | null): string {
  if (seconds === null) return '—';
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return hours > 0 ? `${hours}h ${minutes}m` : `${minutes}m`;
}

type CloseAction = 'ask' | 'tray' | 'quit';

/** What the window's close button does. Hidden where there is no tray. */
function CloseBehaviorCard(): React.ReactElement | null {
  const { t } = useI18n();
  const [action, setAction] = useState<CloseAction | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    invoke<CloseAction | null>('get_close_action')
      .then(setAction)
      .catch(() => setAction(null));
  }, []);

  if (action === null) return null;

  const choose = async (next: CloseAction): Promise<void> => {
    const previous = action;
    setAction(next);
    setError(null);
    try {
      await invoke('set_close_action', { action: next });
    } catch (saveError) {
      setAction(previous);
      setError(String(saveError));
    }
  };

  return (
    <SettingsCard>
      <SectionCardHeader
        className={error ? 'mb-3' : 'mb-0!'}
        title={t('settings.service.closeTitle')}
        actions={
          <BrutalSegmentedTabs<CloseAction>
            value={action}
            onChange={(next) => void choose(next)}
            tabs={[
              { id: 'ask', label: t('settings.service.closeAsk') },
              { id: 'tray', label: t('settings.service.closeTray') },
              { id: 'quit', label: t('settings.service.closeQuit') },
            ]}
          />
        }
      />
      {error && (
        <div className="border border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-950/30 p-3 text-xs font-mono text-red-800 dark:text-red-200">
          {error}
        </div>
      )}
    </SettingsCard>
  );
}

export function BackgroundServiceTab(): React.ReactElement {
  const { t } = useI18n();
  const [status, setStatus] = useState<ServiceStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async (): Promise<void> => {
    try {
      const raw = await invoke<string>('get_service_status');
      setStatus(parseStatus(raw));
      setError(null);
    } catch (refreshError) {
      setError(String(refreshError));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const setEnabled = async (enabled: boolean): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      const raw = await invoke<string>('set_service_enabled', { enabled });
      setStatus(parseStatus(raw));
      window.setTimeout(() => void refresh(), 1500);
    } catch (actionError) {
      setError(String(actionError));
    } finally {
      setBusy(false);
    }
  };

  const restart = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await invoke<string>('restart_background_service');
      window.setTimeout(() => void refresh(), 1500);
    } catch (actionError) {
      setError(String(actionError));
    } finally {
      setBusy(false);
    }
  };

  const copyLogPath = async (): Promise<void> => {
    try {
      const path = await invoke<string>('get_service_log_path');
      await navigator.clipboard.writeText(path);
    } catch (copyError) {
      setError(String(copyError));
    }
  };

  const memory =
    status?.rss_bytes == null ? '—' : `${(status.rss_bytes / 1024 / 1024).toFixed(1)} MiB`;
  const stateLabel = !status?.installed
    ? t('settings.service.notInstalled')
    : status.ready
      ? t('settings.service.ready')
      : status.running
        ? t('settings.service.starting')
        : t('settings.service.stopped');
  const visibleError = error ?? status?.error;

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.service.title')} />

      <SettingsCard>
        <SectionCardHeader
          iconTone={status?.ready ? 'green' : 'neutral'}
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
                d="M5 12h14M5 12a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2M5 12a2 2 0 00-2 2v4a2 2 0 002 2h14a2 2 0 002-2v-4a2 2 0 00-2-2"
              />
            </svg>
          }
          title={t('settings.service.backgroundTitle')}
          description={t('settings.service.backgroundDesc')}
          actions={
            <BrutalOnOff
              checked={status?.installed ?? false}
              disabled={busy || status === null || Boolean(status.error)}
              onChange={(enabled) => void setEnabled(enabled)}
            />
          }
        />

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 font-mono text-xs">
          <div className="border border-neutral-200 dark:border-zinc-700 p-3 bg-neutral-50/70 dark:bg-zinc-900">
            <div className="text-neutral-500 dark:text-neutral-400">
              {t('settings.service.status')}
            </div>
            <div className="font-semibold mt-1">{stateLabel}</div>
          </div>
          <div className="border border-neutral-200 dark:border-zinc-700 p-3 bg-neutral-50/70 dark:bg-zinc-900">
            <div className="text-neutral-500 dark:text-neutral-400">
              {t('settings.service.uptime')}
            </div>
            <div className="font-semibold mt-1">{formatUptime(status?.uptime_seconds ?? null)}</div>
          </div>
          <div className="border border-neutral-200 dark:border-zinc-700 p-3 bg-neutral-50/70 dark:bg-zinc-900">
            <div className="text-neutral-500 dark:text-neutral-400">
              {t('settings.service.memory')}
            </div>
            <div className="font-semibold mt-1">{memory}</div>
          </div>
          <div className="border border-neutral-200 dark:border-zinc-700 p-3 bg-neutral-50/70 dark:bg-zinc-900">
            <div className="text-neutral-500 dark:text-neutral-400">PID</div>
            <div className="font-semibold mt-1">{status?.pid ?? '—'}</div>
          </div>
        </div>

        {visibleError && (
          <div className="mt-4 border border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-950/30 p-3 text-xs font-mono text-red-800 dark:text-red-200">
            {visibleError}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 mt-4">
          {status?.port ? (
            <span className="text-xs font-mono text-neutral-500 dark:text-neutral-400">
              127.0.0.1:{status.port} · v{status.version ?? '—'}
            </span>
          ) : (
            <span />
          )}
          <div className="flex items-center gap-2">
            <BrutalButton
              size="sm"
              surface="flat"
              disabled={busy || !status?.installed || Boolean(status.error)}
              onClick={() => void restart()}
            >
              {t('settings.service.restart')}
            </BrutalButton>
            <BrutalIconButton
              variant="default"
              disabled={busy}
              onClick={() => void copyLogPath()}
              label={t('settings.service.copyLogPath')}
            >
              <ClipboardDocumentIcon className="h-4 w-4" aria-hidden="true" />
            </BrutalIconButton>
          </div>
        </div>
      </SettingsCard>

      <CloseBehaviorCard />

      {/* The same card the web console shows at #/ops. The service writes one
          log wherever it runs, so both shells read it the same way rather than
          this one handing over a path to open by hand. */}
      <ServiceLogCard />
    </SettingsPage>
  );
}
