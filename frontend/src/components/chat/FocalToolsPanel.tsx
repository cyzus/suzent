import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useI18n } from '../../i18n';
import { resolveCatalogText } from '../tools/CapabilityToolPicker';
import {
  cancelFocalWakeup,
  fetchFocalPanel,
  type FocalPanel,
  type FocalWakeup,
} from '../../lib/focalAgent';
import { hoverText } from '../../lib/hoverText';
import { pollWhileVisible } from '../../lib/visiblePolling';

const PANEL_POLL_MS = 30_000;

/** The Tools tab on the Focal chat: Regent's fixed tools and its own wake-ups. */
export function FocalToolsPanel(): React.ReactElement {
  const [panel, setPanel] = useState<FocalPanel | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [cancelling, setCancelling] = useState<number | null>(null);
  const [cancelError, setCancelError] = useState(false);
  const request = useRef(0);

  const refresh = useCallback(async (): Promise<void> => {
    const sequence = ++request.current;
    try {
      const next = await fetchFocalPanel();
      if (sequence !== request.current) return;
      setPanel(next);
      setLoadError(false);
    } catch {
      if (sequence === request.current) setLoadError(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
    return pollWhileVisible(() => void refresh(), PANEL_POLL_MS);
  }, [refresh]);

  const cancel = async (wakeup: FocalWakeup): Promise<void> => {
    setCancelling(wakeup.id);
    setCancelError(false);
    try {
      await cancelFocalWakeup(wakeup.id);
      await refresh();
    } catch {
      setCancelError(true);
    } finally {
      setCancelling(null);
    }
  };

  return (
    <FocalToolsPanelView
      panel={panel}
      loadError={loadError}
      cancelling={cancelling}
      cancelError={cancelError}
      onRetry={() => void refresh()}
      onCancel={(wakeup) => void cancel(wakeup)}
    />
  );
}

interface FocalToolsPanelViewProps {
  panel: FocalPanel | null;
  loadError: boolean;
  cancelling: number | null;
  cancelError: boolean;
  onRetry: () => void;
  onCancel: (wakeup: FocalWakeup) => void;
}

export function FocalToolsPanelView({
  panel,
  loadError,
  cancelling,
  cancelError,
  onRetry,
  onCancel,
}: FocalToolsPanelViewProps): React.ReactElement {
  const { t, locale } = useI18n();
  const heading = (label: string, count?: number): React.ReactNode => (
    <div className="flex items-center justify-between px-3 pt-3 pb-1.5">
      <h2 className="font-sans text-xs font-semibold text-zinc-900 dark:text-zinc-100">{label}</h2>
      {count !== undefined && (
        <span className="font-mono text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
          {count}
        </span>
      )}
    </div>
  );
  const formatTime = (iso: string): string =>
    new Date(iso).toLocaleString(locale, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });

  if (!panel) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2.5 px-4 text-center font-sans text-xs text-neutral-500 dark:text-zinc-400">
        {loadError ? (
          <>
            <p role="alert">{t('focalTools.loadError')}</p>
            <button
              type="button"
              onClick={onRetry}
              className="border border-neutral-300 bg-white px-2.5 py-1 font-sans text-xs font-medium text-zinc-800 transition-colors hover:border-neutral-400 hover:bg-neutral-50 focus:border-neutral-500 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:focus:border-zinc-400"
            >
              {t('focalTools.retry')}
            </button>
          </>
        ) : (
          <p role="status">{t('focalTools.loading')}</p>
        )}
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto scrollbar-thin">
      <section aria-label={t('focalTools.wakeups')}>
        {heading(t('focalTools.wakeups'), panel.wakeups.length)}
        {panel.wakeups.length === 0 ? (
          <p className="px-3 pb-3 font-sans text-xs leading-relaxed text-neutral-500 dark:text-zinc-400">
            {t('focalTools.noWakeups')}
          </p>
        ) : (
          <ul className="flex flex-col gap-1.5 px-2.5 pb-3">
            {panel.wakeups.map((wakeup) => (
              <li
                key={wakeup.id}
                className="flex items-start gap-2 border border-neutral-200 bg-white px-2.5 py-2 transition-colors hover:border-neutral-300 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:border-zinc-700"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span
                      className={`shrink-0 border px-1.5 py-px font-sans text-[10px] font-medium ${
                        wakeup.kind === 'reminder'
                          ? 'border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900'
                          : 'border-neutral-200 bg-neutral-50 text-zinc-600 dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-300'
                      }`}
                    >
                      {t(`focalTools.${wakeup.kind}`)}
                    </span>
                    <span
                      className="truncate font-sans text-xs font-medium text-zinc-900 dark:text-zinc-100"
                      title={wakeup.name}
                    >
                      {wakeup.name}
                    </span>
                  </div>
                  <p className="mt-1 font-sans text-[11px] tabular-nums text-neutral-500 dark:text-zinc-400">
                    {wakeup.nextRunAt
                      ? t('focalTools.nextRun', { time: formatTime(wakeup.nextRunAt) })
                      : t('focalTools.unscheduled')}
                    {wakeup.scheduleKind !== 'once' && ` · ${wakeup.schedule}`}
                  </p>
                  {wakeup.lastError && (
                    <p
                      className="mt-1 truncate font-sans text-[11px] font-medium text-red-600 dark:text-red-400"
                      title={hoverText(wakeup.lastError)}
                    >
                      {t('focalTools.lastRunFailed')}
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => onCancel(wakeup)}
                  disabled={cancelling !== null}
                  aria-label={t('focalTools.cancelAria', { name: wakeup.name })}
                  className="shrink-0 border border-neutral-300 bg-white px-2 py-0.5 font-sans text-[11px] font-medium text-zinc-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-zinc-900 focus:border-neutral-500 focus:outline-hidden disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-zinc-100 dark:focus:border-zinc-400"
                >
                  {t('focalTools.cancel')}
                </button>
              </li>
            ))}
          </ul>
        )}
        {cancelError && (
          <p role="alert" className="px-3 pb-3 font-sans text-xs text-red-600 dark:text-red-400">
            {t('focalTools.cancelError')}
          </p>
        )}
      </section>

      <section
        aria-label={t('focalTools.tools')}
        className="border-t border-neutral-200 dark:border-zinc-800"
      >
        {heading(t('focalTools.tools'), panel.tools.length)}
        <p className="px-3 pb-2 font-sans text-[11px] leading-relaxed text-neutral-500 dark:text-zinc-400">
          {t('focalTools.fixedNote')}
        </p>
        <ul className="flex flex-col gap-1.5 px-2.5 pb-3">
          {panel.tools.map((tool) => (
            <li
              key={tool.id}
              className="border border-neutral-200 bg-neutral-50 px-2.5 py-2 dark:border-zinc-800 dark:bg-zinc-800/50"
            >
              <p className="font-sans text-xs font-medium text-zinc-900 dark:text-zinc-100">
                {resolveCatalogText(t, `config.toolCatalog.tools.${tool.id}.name`, tool.name)}
              </p>
              <p className="mt-0.5 font-sans text-[11px] leading-snug text-neutral-500 dark:text-zinc-400">
                {resolveCatalogText(
                  t,
                  `config.toolCatalog.tools.${tool.id}.description`,
                  tool.description
                )}
              </p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
