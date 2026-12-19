import { ArrowPathIcon, CommandLineIcon, StopIcon } from '@heroicons/react/24/outline';
import React, { useState } from 'react';
import { getApiBase } from '../../lib/api';
import type { BackgroundTaskSummary } from '../../hooks/useBackgroundTasks';
import { isSubAgentActive, SubAgentStatusBadge } from '../chat/subAgentStatus';
import { BackgroundTaskElapsed } from './BackgroundTaskElapsed';
import { AgentAvatar } from './subAgentDisplay';
import { toolLabel } from '../chat/toolSummary';
import { useI18n } from '../../i18n';

interface BackgroundTaskListProps {
  tasks: BackgroundTaskSummary[];
  loading: boolean;
  onSelect: (taskId: string, chatId: string) => void;
}

async function stopBackgroundTask(taskId: string): Promise<void> {
  const res = await fetch(`${getApiBase()}/background-tasks/${encodeURIComponent(taskId)}/stop`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error();
}

function cleanDescription(text: string): string {
  return text
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

function compactModelName(model: string): string {
  const slash = model.indexOf('/');
  return slash > 0 && slash < model.length - 1 ? model.slice(slash + 1) : model;
}

export const BackgroundTaskList: React.FC<BackgroundTaskListProps> = ({
  tasks,
  loading,
  onSelect,
}) => {
  const { t } = useI18n();
  const [stopError, setStopError] = useState(false);
  const [stopping, setStopping] = useState<Set<string>>(new Set());

  if (loading && tasks.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-xs font-medium text-neutral-400 dark:text-zinc-500 animate-pulse">
        {t('subAgents.loading')}
      </div>
    );
  }

  if (tasks.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-xs font-medium text-neutral-400 dark:text-zinc-500">
        {t('backgroundTasks.empty')}
      </div>
    );
  }

  const activeCount = tasks.filter((task) => isSubAgentActive(task.status)).length;

  return (
    <div className="flex flex-col h-full min-h-0 bg-white dark:bg-zinc-900">
      <div className="px-3.5 py-2.5 border-b border-neutral-200 dark:border-zinc-800 shrink-0 flex items-center justify-between">
        <span className="font-sans text-xs font-semibold text-zinc-800 dark:text-zinc-200 tabular-nums">
          {t('backgroundTasks.heading', { count: tasks.length })}
        </span>
        {activeCount > 0 && (
          <span className="inline-flex items-center gap-1.5 font-sans text-[11px] font-medium tabular-nums text-zinc-700 dark:text-zinc-300">
            <span className="w-1.5 h-1.5 bg-zinc-900 dark:bg-zinc-100 motion-safe:animate-pulse" />
            {activeCount} {t('subAgents.live')}
          </span>
        )}
      </div>
      {stopError && (
        <p
          role="alert"
          className="text-xs text-brutal-red px-3.5 py-1.5 border-b border-brutal-red/30 bg-red-50/70 dark:bg-red-950/20"
        >
          {t('backgroundTasks.stopFailed')}
        </p>
      )}
      <div className="flex-1 overflow-y-auto scrollbar-thin divide-y divide-neutral-200/70 dark:divide-zinc-800 min-h-0">
        {tasks.map((task) => {
          const isActive = isSubAgentActive(task.status);
          const hasWorktree = task.isolation === 'worktree';
          const title = cleanDescription(task.description);
          const provenance =
            task.kind === 'shell'
              ? t('backgroundTasks.shell')
              : task.model_override
                ? compactModelName(task.model_override)
                : null;
          const provenanceTitle =
            task.kind === 'shell'
              ? t('backgroundTasks.shell')
              : task.model_override
                ? `${t('subAgents.model')}: ${task.model_override}`
                : undefined;

          const hasElapsed =
            Number.isFinite(Date.parse(task.started_at ?? '')) &&
            (isActive || Number.isFinite(Date.parse(task.finished_at ?? '')));

          return (
            <div
              key={task.task_id}
              role="button"
              tabIndex={0}
              onClick={() => onSelect(task.task_id, task.chat_id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelect(task.task_id, task.chat_id);
                }
              }}
              className={`w-full text-left px-3.5 py-3 transition-colors cursor-pointer group focus-visible:outline-solid focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brutal-blue ${
                isActive
                  ? 'bg-neutral-50/60 hover:bg-neutral-100/70 dark:bg-zinc-800/40 dark:hover:bg-zinc-800/70'
                  : 'bg-white hover:bg-neutral-50/80 dark:bg-zinc-900 dark:hover:bg-zinc-800/50'
              }`}
            >
              <div className="flex items-start gap-2.5">
                {task.kind === 'shell' ? (
                  <div
                    className="flex h-6 w-6 shrink-0 items-center justify-center border border-neutral-200 bg-neutral-100/80 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                    aria-hidden="true"
                  >
                    <CommandLineIcon className="h-3.5 w-3.5" />
                  </div>
                ) : (
                  <AgentAvatar model={task.model_override} status={task.status} />
                )}
                <div className="flex-1 min-w-0">
                  {/* Top row: clean task description + status badge (and stop button if active) */}
                  <div className="flex items-start gap-2">
                    <div
                      title={title}
                      className="flex-1 min-w-0 font-sans text-xs font-semibold wrap-break-word text-zinc-900 dark:text-zinc-100 leading-snug line-clamp-2 group-hover:text-black dark:group-hover:text-white"
                    >
                      {title}
                    </div>
                    <div className="flex items-center gap-1 shrink-0 pt-px">
                      {isActive && (
                        <button
                          onKeyDown={(e) => e.stopPropagation()}
                          onClick={(e) => {
                            e.stopPropagation();
                            setStopping((s) => new Set(s).add(task.task_id));
                            setStopError(false);
                            stopBackgroundTask(task.task_id)
                              .catch(() => setStopError(true))
                              .finally(() =>
                                setStopping((s) => {
                                  const n = new Set(s);
                                  n.delete(task.task_id);
                                  return n;
                                })
                              );
                          }}
                          disabled={stopping.has(task.task_id)}
                          className="inline-flex h-5 w-5 shrink-0 items-center justify-center border border-transparent text-red-600 dark:text-red-400 hover:border-red-200 dark:hover:border-red-800 hover:bg-red-50 dark:hover:bg-red-950/60 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-red-500 disabled:opacity-50 disabled:cursor-wait transition-colors"
                          type="button"
                          title={t(
                            stopping.has(task.task_id) ? 'subAgents.stopping' : 'subAgents.stop'
                          )}
                          aria-label={t(
                            stopping.has(task.task_id) ? 'subAgents.stopping' : 'subAgents.stop'
                          )}
                          aria-busy={stopping.has(task.task_id)}
                        >
                          {stopping.has(task.task_id) ? (
                            <ArrowPathIcon className="h-3 w-3 animate-spin" aria-hidden="true" />
                          ) : (
                            <StopIcon className="h-3 w-3" aria-hidden="true" />
                          )}
                        </button>
                      )}
                      <SubAgentStatusBadge status={task.status} t={t} />
                    </div>
                  </div>

                  {/* Quiet single-line provenance + timestamp + elapsed */}
                  <div className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-sans text-[11px] text-neutral-500 dark:text-zinc-400">
                    {provenance && (
                      <span className="truncate max-w-[160px]" title={provenanceTitle}>
                        {provenance}
                      </span>
                    )}
                    {provenance && task.started_at && (
                      <span className="text-neutral-300 dark:text-zinc-600" aria-hidden="true">
                        ·
                      </span>
                    )}
                    {task.started_at && (
                      <span className="tabular-nums">
                        {new Date(task.started_at).toLocaleTimeString()}
                      </span>
                    )}
                    {hasElapsed && (provenance || task.started_at) && (
                      <span className="text-neutral-300 dark:text-zinc-600" aria-hidden="true">
                        ·
                      </span>
                    )}
                    <BackgroundTaskElapsed task={task} />
                  </div>

                  {/* Subtle inline tool list without repetitive bordered boxes */}
                  {task.tools_allowed.length > 0 && (
                    <div className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-mono text-[10px] text-neutral-400 dark:text-zinc-500">
                      {task.tools_allowed.slice(0, 3).map((tool, idx) => (
                        <React.Fragment key={tool}>
                          {idx > 0 && (
                            <span
                              className="text-neutral-300 dark:text-zinc-700"
                              aria-hidden="true"
                            >
                              ·
                            </span>
                          )}
                          <span className="truncate max-w-30" title={tool}>
                            {toolLabel(tool)}
                          </span>
                        </React.Fragment>
                      ))}
                      {task.tools_allowed.length > 3 && (
                        <span className="tabular-nums text-neutral-400 dark:text-zinc-500">
                          +{task.tools_allowed.length - 3}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Why a stopped or failed run ended, right on the row. */}
                  {!isActive && task.status !== 'completed' && task.error && (
                    <div
                      className={`mt-1.5 text-[11px] leading-snug line-clamp-2 ${
                        task.status === 'failed'
                          ? 'text-red-600 dark:text-red-400'
                          : 'text-neutral-500 dark:text-zinc-400'
                      }`}
                    >
                      {task.error}
                    </div>
                  )}

                  {/* Context / Isolation badges */}
                  {(task.inherit_context || hasWorktree) && (
                    <div className="flex items-center gap-1.5 mt-1.5 flex-wrap">
                      {task.inherit_context && (
                        <span className="text-[10px] px-1.5 py-0.5 bg-neutral-100 dark:bg-zinc-800 border border-neutral-200 dark:border-zinc-700 text-neutral-600 dark:text-zinc-300 font-medium">
                          {t('subAgents.contextForked')}
                        </span>
                      )}
                      {hasWorktree && (
                        <span className="text-[10px] px-1.5 py-0.5 bg-neutral-100 dark:bg-zinc-800 border border-neutral-200 dark:border-zinc-700 text-neutral-600 dark:text-zinc-300 font-mono truncate max-w-full">
                          {task.worktree_branch ?? t('subAgents.worktree')}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
