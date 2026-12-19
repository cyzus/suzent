import React, { useEffect, useState } from 'react';
import { ArrowPathIcon, CommandLineIcon, StopIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { BackgroundTaskElapsed } from './BackgroundTaskElapsed';
import { getApiBase } from '../../lib/api';
import { useI18n } from '../../i18n';
import { BackgroundTaskSummary, useBackgroundTasks } from '../../hooks/useBackgroundTasks';
import { isStreamStateStale, isSubAgentActive, SubAgentStatusBadge } from '../chat/subAgentStatus';

interface Props {
  taskId: string;
  onClose?: () => void;
}

function ShellCommandView({ taskId, onClose }: Props): React.ReactElement {
  const { t } = useI18n();
  const { taskStates } = useBackgroundTasks();
  const [fetched, setFetched] = useState<BackgroundTaskSummary | null>(null);
  const [error, setError] = useState('');
  const [stopping, setStopping] = useState(false);
  const streamed = taskStates[taskId];
  const task = isStreamStateStale(streamed?.status, fetched?.status)
    ? fetched
    : (streamed ?? fetched);

  useEffect(() => {
    let active = true;
    setFetched(null);
    setError('');
    const refresh = async () => {
      try {
        const res = await fetch(`${getApiBase()}/background-tasks/${encodeURIComponent(taskId)}`);
        if (!res.ok) throw new Error();
        const data = await res.json();
        if (active) {
          setFetched(data.task);
          setError('');
        }
      } catch {
        if (active) setError('backgroundTasks.loadFailed');
      }
    };
    void refresh();
    const timer = setInterval(() => void refresh(), 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [taskId]);

  const stop = async () => {
    setStopping(true);
    try {
      const res = await fetch(
        `${getApiBase()}/background-tasks/${encodeURIComponent(taskId)}/stop`,
        { method: 'POST' }
      );
      if (!res.ok) throw new Error();
      const refreshed = await fetch(
        `${getApiBase()}/background-tasks/${encodeURIComponent(taskId)}`
      );
      if (refreshed.ok) setFetched((await refreshed.json()).task);
    } catch {
      setError('backgroundTasks.stopFailed');
    } finally {
      setStopping(false);
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex items-center gap-2 px-3 py-2.5 border-b border-neutral-200 dark:border-zinc-800 bg-white dark:bg-zinc-900">
        <CommandLineIcon className="w-4 h-4 shrink-0 text-neutral-500 dark:text-zinc-400" />
        <span className="text-xs font-semibold flex-1 text-zinc-900 dark:text-zinc-100">
          {t('backgroundTasks.shell')}
        </span>
        {task && isSubAgentActive(task.status) && (
          <button
            disabled={stopping}
            onClick={() => void stop()}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border border-transparent text-red-600 dark:text-red-400 hover:border-red-200 dark:hover:border-red-800 hover:bg-red-50 dark:hover:bg-red-950 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-red-500 disabled:opacity-50 disabled:cursor-wait transition-colors"
            type="button"
            title={t(stopping ? 'subAgents.stopping' : 'subAgents.stop')}
            aria-label={t(stopping ? 'subAgents.stopping' : 'subAgents.stop')}
            aria-busy={stopping}
          >
            {stopping ? (
              <ArrowPathIcon className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <StopIcon className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        )}
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border border-transparent text-neutral-400 hover:border-neutral-200 dark:hover:border-zinc-600 hover:bg-neutral-100 dark:hover:bg-zinc-700 hover:text-neutral-700 dark:hover:text-neutral-200 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue transition-colors"
            title={t('subAgents.close')}
            aria-label={t('subAgents.close')}
          >
            <XMarkIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="flex-1 overflow-auto p-3 space-y-3 text-xs">
        {error && (
          <p role="alert" className="text-red-600">
            {t(error)}
          </p>
        )}
        {!task && !error && <p>{t('subAgents.loading')}</p>}
        {task && (
          <>
            <section className="space-y-3 border border-neutral-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900">
              <h2 className="font-sans text-sm font-semibold leading-snug wrap-anywhere">
                {task.description}
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                <SubAgentStatusBadge status={task.status} t={t} />
                <BackgroundTaskElapsed task={task} />
                {task.exit_code != null && (
                  <span>{t('backgroundTasks.exitCode', { code: task.exit_code })}</span>
                )}
              </div>
              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 border-t border-neutral-200 pt-2 text-[11px] tabular-nums dark:border-zinc-700">
                {task.command_id && (
                  <>
                    <dt className="text-neutral-500">{t('backgroundTasks.commandId')}</dt>
                    <dd className="break-all">{task.command_id}</dd>
                  </>
                )}
                {task.started_at && (
                  <>
                    <dt className="text-neutral-500">{t('backgroundTasks.started')}</dt>
                    <dd>
                      <time dateTime={task.started_at}>
                        {new Date(task.started_at).toLocaleString()}
                      </time>
                    </dd>
                  </>
                )}
                {task.finished_at && (
                  <>
                    <dt className="text-neutral-500">{t('backgroundTasks.finished')}</dt>
                    <dd>
                      <time dateTime={task.finished_at}>
                        {new Date(task.finished_at).toLocaleString()}
                      </time>
                    </dd>
                  </>
                )}
              </dl>
            </section>
            {task.error && (
              <p className="border-l-2 border-red-600 pl-2 text-red-600 dark:text-red-400 wrap-break-word">
                {task.error}
              </p>
            )}
            <section className="overflow-hidden border border-neutral-200 bg-white text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200">
              <h3 className="flex items-center gap-2 border-b border-neutral-200 bg-neutral-50 px-3 py-2 text-zinc-600 dark:border-zinc-800 dark:bg-zinc-800/70 dark:text-zinc-200 text-xs font-medium">
                <CommandLineIcon className="h-3.5 w-3.5" />
                {t('backgroundTasks.output')}
              </h3>
              <pre className="whitespace-pre-wrap px-3 py-3 font-mono text-[11px] leading-relaxed wrap-anywhere">
                {task.result_summary || t('backgroundTasks.noOutput')}
              </pre>
            </section>
          </>
        )}
      </div>
    </div>
  );
}

export function BackgroundTaskView(props: Props): React.ReactElement {
  return <ShellCommandView key={props.taskId} {...props} />;
}
