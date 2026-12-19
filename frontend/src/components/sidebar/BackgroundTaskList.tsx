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
    <div className="flex flex-col h-full min-h-0">
      <div className="px-3 py-2 border-b border-neutral-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 shrink-0 flex items-center justify-between">
        <span className="text-xs font-semibold text-neutral-600 dark:text-zinc-300">
          {t('backgroundTasks.heading', { count: tasks.length })}
        </span>
        {activeCount > 0 && (
          <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-zinc-700 dark:text-zinc-300">
            <span className="w-1.5 h-1.5 bg-zinc-900 dark:bg-zinc-100 motion-safe:animate-pulse" />
            {activeCount} {t('subAgents.live')}
          </span>
        )}
      </div>
      {stopError && (
        <p
          role="alert"
          className="text-xs text-brutal-red px-3 py-1.5 border-b border-brutal-red/30 bg-red-50/70 dark:bg-red-950/20"
        >
          {t('backgroundTasks.stopFailed')}
        </p>
      )}
      <div className="flex-1 overflow-y-auto scrollbar-thin p-3 space-y-2 min-h-0">
        {tasks.map((task) => {
          const isActive = isSubAgentActive(task.status);
          const hasWorktree = task.isolation === 'worktree';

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
              className={`w-full text-left px-3 py-2.5 border border-neutral-200 dark:border-zinc-800 hover:border-neutral-300 dark:hover:border-zinc-700 transition-colors cursor-pointer group focus:outline-hidden ${
                isActive
                  ? 'bg-white dark:bg-zinc-900 hover:bg-neutral-50/80 dark:hover:bg-zinc-800/80'
                  : 'bg-neutral-50/60 dark:bg-zinc-900/60 hover:bg-neutral-100/80 dark:hover:bg-zinc-800/70'
              }`}
            >
              <div className="flex items-start gap-2">
                {task.kind === 'shell' ? (
                  <CommandLineIcon className="w-6 h-6 shrink-0 text-neutral-500" />
                ) : (
                  <AgentAvatar model={task.model_override} status={task.status} />
                )}
                <div className="flex-1 min-w-0">
                  {/* What this agent was sent to do -- its name, in effect. */}
                  <div className="font-sans text-xs font-semibold wrap-break-word text-neutral-800 dark:text-neutral-100 leading-snug line-clamp-2 group-hover:text-neutral-900 dark:group-hover:text-white">
                    {task.description}
                  </div>

                  {/* One quiet line of provenance: who ran it, and for how
                      long. The model belongs up here beside the agent rather
                      than trailing the card as an afterthought. */}
                  {(task.model_override || task.kind === 'shell') && (
                    <div
                      className="mt-0.5 text-[9px] text-neutral-500 dark:text-neutral-400 truncate"
                      title={
                        task.kind === 'shell'
                          ? t('backgroundTasks.shell')
                          : `${t('subAgents.model')}: ${task.model_override}`
                      }
                    >
                      {task.kind === 'shell' ? t('backgroundTasks.shell') : task.model_override}
                    </div>
                  )}

                  {/* Meta row: status + time + stop button */}
                  <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                    <SubAgentStatusBadge status={task.status} t={t} />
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
                        className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-xs border border-transparent text-red-600 dark:text-red-400 hover:border-red-200 dark:hover:border-red-800 hover:bg-red-50 dark:hover:bg-red-950 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-red-500 disabled:opacity-50 disabled:cursor-wait transition-colors"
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
                          <ArrowPathIcon className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        ) : (
                          <StopIcon className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                      </button>
                    )}

                    {task.started_at && (
                      <span className="text-[10px] tabular-nums text-neutral-500 dark:text-neutral-400">
                        {new Date(task.started_at).toLocaleTimeString()}
                      </span>
                    )}

                    <BackgroundTaskElapsed task={task} />
                  </div>

                  {/* What it was allowed to do. Named, not counted: "1 tools"
                      says nothing about the agent, "RunCommand" says what it
                      is for. */}
                  {task.tools_allowed.length > 0 && (
                    <div className="flex items-center gap-1 mt-1 flex-wrap">
                      {task.tools_allowed.slice(0, 3).map((tool) => (
                        <span
                          key={tool}
                          className="text-[9px] px-1 py-px bg-neutral-100 dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 text-neutral-600 dark:text-neutral-300 rounded-xs truncate max-w-30"
                          title={tool}
                        >
                          {toolLabel(tool)}
                        </span>
                      ))}
                      {task.tools_allowed.length > 3 && (
                        <span className="text-[10px] tabular-nums text-neutral-500 dark:text-neutral-400">
                          +{task.tools_allowed.length - 3}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Why a stopped or failed run ended, right on the row. */}
                  {!isActive && task.status !== 'completed' && task.error && (
                    <div
                      className={`mt-1 text-[10px] leading-snug line-clamp-2 ${
                        task.status === 'failed'
                          ? 'text-red-600 dark:text-red-400'
                          : 'text-neutral-500 dark:text-neutral-400'
                      }`}
                    >
                      {task.error}
                    </div>
                  )}

                  {/* Context / Isolation badges */}
                  {(task.inherit_context || hasWorktree) && (
                    <div className="flex items-center gap-1 mt-1 flex-wrap">
                      {task.inherit_context && (
                        <span className="text-[10px] px-1.5 py-0.5 bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-700 text-neutral-600 dark:text-neutral-300 font-medium">
                          {t('subAgents.contextForked')}
                        </span>
                      )}
                      {hasWorktree && (
                        <span className="text-[10px] px-1.5 py-0.5 bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-700 text-neutral-600 dark:text-neutral-300 font-mono truncate max-w-full">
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
