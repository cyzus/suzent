import { resourcePaths } from '../../lib/resourceAPI.generated';
/**
 * SubAgentView — sidebar panel showing a sub-agent's execution status and log.
 *
 * Status arrives on the shared sub-agent EventSource, so the panel updates the
 * moment a run finishes; the /subagents and /chats fetches fill in the parts
 * the stream does not carry (the tool-call log, the final result text).
 */
import { extractToolLog, type ToolLogEntry } from './subAgentToolLog';
import React, { useEffect, useState, useRef, useCallback } from 'react';
import {
  ArrowPathIcon,
  ExclamationTriangleIcon,
  StopIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { getApiBase } from '../../lib/api';
import { collectRunTimings, recordedWorkedSeconds } from '../../lib/runTiming';
import type { Message } from '../../types/api';
import { useSubAgentStatus } from '../../hooks/useSubAgentStatus';
import { useI18n } from '../../i18n';
import { AgentAvatar } from './subAgentDisplay';
import { SubAgentSteerBox } from '../chat/SubAgentSteerBox';
import { useSubAgentActivity } from '../../hooks/useSubAgentActivity';
import { toolLabel } from '../chat/toolSummary';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { getToolSummary, isFailedToolOutput } from '../chat/toolSummary';
import type { ToolTense } from '../chat/toolSummary';
import {
  isStreamStateStale,
  isSubAgentActive,
  isSubAgentTerminal,
  subAgentOutcomeLabel,
  SubAgentStatus,
  SubAgentStatusBadge,
} from '../chat/subAgentStatus';

interface SubAgentTask {
  task_id: string;
  parent_chat_id: string;
  chat_id: string;
  description: string;
  tools_allowed: string[];
  /** Returned by /subagents all along; the panel just never declared it. */
  model_override?: string | null;
  status: SubAgentStatus;
  result_summary: string | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  // Phase 2/3 fields
  inherit_context?: boolean;
  isolation?: string;
  worktree_path?: string | null;
  worktree_branch?: string | null;
}

interface SubAgentViewProps {
  taskId: string;
  onClose?: () => void;
}

function formatDuration(startedAt: string | null, finishedAt: string | null): string {
  if (!startedAt) return '';
  const end = finishedAt ? new Date(finishedAt).getTime() : Date.now();
  const ms = end - new Date(startedAt).getTime();
  if (ms < 0) return '';
  return formatSeconds(Math.floor(ms / 1000));
}

function formatSeconds(s: number): string {
  if (s < 60) return `${s}s`;
  return `${Math.floor(s / 60)}m ${s % 60}s`;
}

function elapsed(startedAt: string | null): string {
  return formatDuration(startedAt, null);
}

export const SubAgentView: React.FC<SubAgentViewProps> = ({ taskId, onClose }) => {
  const { t } = useI18n();
  const { taskStates } = useSubAgentStatus();
  const [fetchedTask, setFetchedTask] = useState<SubAgentTask | null>(null);
  const [toolLog, setToolLog] = useState<ToolLogEntry[]>([]);
  const [workedSeconds, setWorkedSeconds] = useState<number>();
  const [hasRecordedTiming, setHasRecordedTiming] = useState(false);
  const chatMessagesRef = useRef<Message[]>([]);
  const [elapsedTime, setElapsedTime] = useState('');
  const [stopping, setStopping] = useState(false);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const elapsedRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const taskRef = useRef<SubAgentTask | null>(null);

  // The stream is the fast path; the fetch fills in what it does not carry.
  const streamTask = taskStates[taskId];
  // A stream that stopped mid-run must not paint "running" back over a fetch
  // that has already seen the task finish.
  const liveTask = isStreamStateStale(streamTask?.status, fetchedTask?.status)
    ? undefined
    : streamTask;
  const task: SubAgentTask | null = fetchedTask
    ? ({ ...fetchedTask, ...(liveTask ?? {}) } as SubAgentTask)
    : ((liveTask as SubAgentTask | undefined) ?? null);
  // The ticking timer reads this, so it must see the stream's start and status
  // too, not only the 2s poll's.
  taskRef.current = task;

  const fetchChatLog = useCallback(async (chatId: string) => {
    try {
      const res = await fetch(`${getApiBase()}${resourcePaths.chat(chatId)}`);
      if (!res.ok) return;
      const data = await res.json();
      chatMessagesRef.current = data.messages ?? [];
      setHasRecordedTiming(collectRunTimings(chatMessagesRef.current).length > 0);
      setWorkedSeconds(recordedWorkedSeconds(data.messages ?? []));
      const entries = extractToolLog(data.messages ?? []);
      if (entries.length > 0) setToolLog(entries);
    } catch {
      /* ignore */
    }
  }, []);

  const fetchTask = useCallback(async () => {
    try {
      const res = await fetch(`${getApiBase()}/subagents/${taskId}`);
      if (!res.ok) return;
      const data = await res.json();
      const next: SubAgentTask = data.task;
      setFetchedTask(next);
      taskRef.current = next;
      if (next.chat_id) fetchChatLog(next.chat_id);
    } catch {
      /* ignore */
    }
  }, [taskId, fetchChatLog]);

  const stopAgent = async () => {
    setStopping(true);
    try {
      await fetch(`${getApiBase()}/subagents/${taskId}/stop`, { method: 'POST' });
      fetchTask();
    } catch {
      /* ignore */
    } finally {
      setStopping(false);
    }
  };

  useEffect(() => {
    setFetchedTask(null);
    setToolLog([]);
    setWorkedSeconds(undefined);
    setHasRecordedTiming(false);
    chatMessagesRef.current = [];
    taskRef.current = null;

    fetchTask();

    // Fallback poll only. The stream normally beats it to every transition;
    // this covers a dropped EventSource.
    intervalRef.current = setInterval(() => {
      if (isSubAgentTerminal(taskRef.current?.status)) {
        if (intervalRef.current) clearInterval(intervalRef.current);
        intervalRef.current = null;
        return;
      }
      fetchTask();
    }, 2000);

    elapsedRef.current = setInterval(() => {
      const current = taskRef.current;
      if (current?.started_at && isSubAgentActive(current.status)) {
        const seconds = recordedWorkedSeconds(chatMessagesRef.current, Date.now());
        setElapsedTime(
          seconds !== undefined
            ? formatSeconds(seconds)
            : collectRunTimings(chatMessagesRef.current).length
              ? ''
              : elapsed(current.started_at)
        );
      }
    }, 1000);

    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current);
      if (elapsedRef.current) clearInterval(elapsedRef.current);
    };
  }, [taskId]);

  // A finish arriving on the stream still needs one fetch: the result summary
  // and the last tool calls are not part of the status payload.
  const liveStatus = liveTask?.status;
  useEffect(() => {
    if (liveStatus && isSubAgentTerminal(liveStatus)) fetchTask();
  }, [liveStatus, fetchTask]);

  useEffect(() => {
    if (isSubAgentTerminal(task?.status) && intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    if (task?.started_at) {
      const seconds = recordedWorkedSeconds(chatMessagesRef.current, Date.now());
      setElapsedTime(
        seconds !== undefined
          ? formatSeconds(seconds)
          : collectRunTimings(chatMessagesRef.current).length
            ? ''
            : elapsed(task.started_at)
      );
    }
  }, [task?.status]);

  const isRunning = isSubAgentActive(task?.status);
  // Not rendered here — the panel has its own polled tool log. This keeps the
  // child's bus subscription open so a redirect sent from this panel still
  // learns when the run picked it up.
  useSubAgentActivity(task?.chat_id, isRunning);
  const duration =
    workedSeconds !== undefined
      ? formatSeconds(workedSeconds)
      : hasRecordedTiming
        ? ''
        : task
          ? formatDuration(task.started_at, task.finished_at)
          : '';
  const outcomeText = task?.status === 'completed' ? task.result_summary : task?.error;

  return (
    <div className="flex flex-col h-full min-h-0 font-mono">
      {/* Header */}
      <div className="flex items-start justify-between px-3 py-2 border-b-2 border-brutal-black bg-white dark:bg-zinc-800 shrink-0 gap-2">
        <div className="flex items-start gap-2 min-w-0 pt-0.5">
          <AgentAvatar model={task?.model_override} status={task?.status} />
          <div className="min-w-0">
            <div className="text-[10px] font-bold uppercase tracking-widest font-mono truncate flex items-center gap-1.5 text-neutral-500 dark:text-neutral-400">
              <span>{t('subAgents.title')}</span>
              <span className="opacity-70 normal-case tracking-normal truncate font-normal">
                {task?.task_id ?? taskId}
              </span>
              {isRunning && (
                <span className="text-[9px] leading-none px-1 py-[2px] border border-brutal-black bg-brutal-yellow text-brutal-black font-bold uppercase tracking-normal shrink-0">
                  {t('subAgents.live')}
                </span>
              )}
            </div>
            {/* Who ran it. The brief is the body's first block rather than a
                clamped copy up here -- it was printed twice, and a long one
                was cut off in the header while the copy below showed it whole. */}
            <div
              className="text-[11px] text-neutral-600 dark:text-neutral-300 truncate mt-0.5"
              title={task?.model_override ?? undefined}
            >
              {task?.model_override || t('subAgents.loading')}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0 self-start mt-0.5">
          {isRunning && elapsedTime && (
            <span className="text-[10px] font-mono text-neutral-400 dark:text-neutral-500">
              {elapsedTime}
            </span>
          )}
          {isRunning && (
            <button
              onClick={stopAgent}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border border-transparent text-red-600 dark:text-red-400 hover:border-red-200 dark:hover:border-red-800 hover:bg-red-50 dark:hover:bg-red-950 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-red-500 disabled:opacity-50 disabled:cursor-wait transition-colors"
              type="button"
              disabled={stopping}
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
              onClick={onClose}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xs border border-transparent text-neutral-400 hover:border-neutral-200 dark:hover:border-zinc-600 hover:bg-neutral-100 dark:hover:bg-zinc-700 hover:text-neutral-700 dark:hover:text-neutral-200 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue transition-colors"
              type="button"
              aria-label={t('subAgents.close')}
              title={t('subAgents.close')}
            >
              <XMarkIcon className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto scrollbar-thin p-3 space-y-3 min-h-0">
        {!task && (
          <div className="text-[11px] text-neutral-400 animate-pulse">{t('subAgents.loading')}</div>
        )}

        {task && (
          <>
            {/* Status + timing row */}
            <div className="flex items-center gap-2 flex-wrap">
              <SubAgentStatusBadge status={task.status} t={t} className="text-[10px] px-2 py-0.5" />
              {task.started_at && (
                <span className="text-[10px] text-neutral-400 dark:text-neutral-500">
                  {new Date(task.started_at).toLocaleTimeString()}
                  {task.finished_at && ` → ${new Date(task.finished_at).toLocaleTimeString()}`}
                </span>
              )}
              {duration && !isRunning && (
                <span className="text-[10px] text-neutral-400 dark:text-neutral-500">
                  {duration}
                </span>
              )}
            </div>

            {/* The brief, in full -- no longer competing with a clamped copy
                in the header. */}
            <div>
              <div className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 dark:text-neutral-500 mb-0.5">
                {t('subAgents.task')}
              </div>
              <div className="text-[12px] font-bold text-brutal-black dark:text-white leading-snug">
                {task.description}
              </div>
            </div>

            {/* Tools */}
            {task.tools_allowed.length > 0 && (
              <div>
                <div className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 dark:text-neutral-500 mb-1">
                  {t('subAgents.tools', { count: task.tools_allowed.length })}
                </div>
                <div className="flex flex-wrap gap-1">
                  {task.tools_allowed.map((toolName) => (
                    <span
                      key={toolName}
                      className="text-[10px] px-1.5 py-0.5 bg-neutral-100 dark:bg-zinc-700 rounded-xs border border-neutral-200 dark:border-zinc-600 text-neutral-600 dark:text-neutral-300"
                      title={toolName}
                    >
                      {toolLabel(toolName)}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Context / Isolation badges */}
            {(task.inherit_context || (task.isolation && task.isolation !== 'none')) && (
              <div className="flex flex-wrap gap-1.5">
                {task.inherit_context && (
                  <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 bg-white dark:bg-zinc-900 border-2 border-neutral-400 dark:border-zinc-500 text-neutral-600 dark:text-neutral-300 rounded-xs font-bold uppercase tracking-wide">
                    {t('subAgents.contextForked')}
                  </span>
                )}
                {task.isolation === 'worktree' && (
                  <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 bg-white dark:bg-zinc-900 border-2 border-neutral-400 dark:border-zinc-500 text-neutral-600 dark:text-neutral-300 rounded-xs font-bold uppercase tracking-wide">
                    {t('subAgents.worktreeIsolated')}
                  </span>
                )}
              </div>
            )}

            {/* Worktree details */}
            {task.isolation === 'worktree' && task.worktree_branch && (
              <div>
                <div className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 dark:text-neutral-500 mb-1">
                  {t('subAgents.worktree')}
                </div>
                <div className="space-y-0.5">
                  <div className="flex items-center gap-1.5 text-[10px]">
                    <span className="text-neutral-400 shrink-0 uppercase">
                      {t('subAgents.branch')}
                    </span>
                    <code className="text-neutral-700 dark:text-neutral-200 bg-neutral-100 dark:bg-zinc-800 px-1 py-px rounded-xs border border-neutral-200 dark:border-zinc-600 truncate">
                      {task.worktree_branch}
                    </code>
                  </div>
                  {task.worktree_path && (
                    <div className="flex items-start gap-1.5 text-[10px]">
                      <span className="text-neutral-400 shrink-0 uppercase">
                        {t('subAgents.path')}
                      </span>
                      <code className="text-neutral-600 dark:text-neutral-400 break-all leading-relaxed">
                        {task.worktree_path}
                      </code>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Tool call log — worded exactly like the transcript pills, so a
                call reads the same wherever you meet it. */}
            {toolLog.length > 0 && (
              <div>
                <div className="text-[10px] font-bold uppercase tracking-wide text-neutral-400 dark:text-neutral-500 mb-1">
                  {t('subAgents.toolCalls', { count: toolLog.length })}
                </div>
                <div className="space-y-1">
                  {toolLog.map((entry, i) => {
                    let parsedArgs: Record<string, unknown> | null = null;
                    try {
                      parsedArgs = entry.args ? JSON.parse(entry.args) : null;
                    } catch {
                      /* args may be truncated or non-JSON */
                    }
                    // A logged call with output is done; one without is either
                    // running now or was cut short when the agent stopped.
                    const entryTense: ToolTense =
                      entry.output !== undefined
                        ? isFailedToolOutput(entry.output)
                          ? 'failed'
                          : 'past'
                        : isRunning
                          ? 'active'
                          : 'imperative';
                    const summary = getToolSummary(entry.toolName, parsedArgs, t, entryTense);
                    return (
                      <details key={i} className="text-[10px] group">
                        <summary
                          className="flex items-center gap-1.5 cursor-pointer list-none select-none py-0.5 px-1 rounded-xs bg-neutral-50 dark:bg-zinc-800 hover:bg-neutral-100 dark:hover:bg-zinc-700 min-w-0"
                          title={summary.title ?? undefined}
                        >
                          {/* The panel is narrow and these verbs are long; let
                              it truncate rather than run off the edge. */}
                          <span className="font-bold uppercase tracking-wide text-neutral-700 dark:text-neutral-200 truncate max-w-[60%]">
                            {summary.verb}
                          </span>
                          {summary.detail && (
                            <span className="truncate min-w-0 text-neutral-500 dark:text-neutral-400">
                              {summary.detail}
                            </span>
                          )}
                          {/* The outcome glyph has to agree with the headline:
                              a row reading "FAILED TO …" cannot also carry a
                              green check. */}
                          {entry.output !== undefined &&
                            (entryTense === 'failed' ? (
                              <ExclamationTriangleIcon className="w-2.5 h-2.5 text-red-600 ml-auto shrink-0" />
                            ) : (
                              <svg
                                className="w-2.5 h-2.5 text-green-600 ml-auto shrink-0"
                                fill="none"
                                viewBox="0 0 24 24"
                                stroke="currentColor"
                                strokeWidth={3}
                              >
                                <path
                                  strokeLinecap="round"
                                  strokeLinejoin="round"
                                  d="M5 13l4 4L19 7"
                                />
                              </svg>
                            ))}
                        </summary>
                        <div className="mt-1 pl-2 border-l-2 border-neutral-200 dark:border-zinc-600 space-y-1">
                          {entry.args && (
                            <pre className="text-[10px] text-neutral-500 dark:text-neutral-400 whitespace-pre-wrap break-all">
                              {entry.args.length > 200
                                ? entry.args.slice(0, 200) + '…'
                                : entry.args}
                            </pre>
                          )}
                          {entry.output !== undefined && (
                            <pre className="text-[10px] text-neutral-600 dark:text-neutral-300 whitespace-pre-wrap break-all bg-neutral-50 dark:bg-zinc-800 p-1 rounded-xs">
                              {entry.output.length > 300
                                ? entry.output.slice(0, 300) + '…'
                                : entry.output}
                            </pre>
                          )}
                        </div>
                      </details>
                    );
                  })}
                </div>
              </div>
            )}

            {/* How the run ended. A stop is not an error, so it is not painted
                like one — only a genuine failure gets red. */}
            {!isRunning && outcomeText && (
              <div>
                <div
                  className={`text-[10px] font-bold uppercase tracking-wide mb-0.5 ${
                    task.status === 'failed'
                      ? 'text-red-500'
                      : 'text-neutral-400 dark:text-neutral-500'
                  }`}
                >
                  {subAgentOutcomeLabel(task.status, t)}
                </div>
                {/* A sub-agent writes its result in markdown -- headings,
                    fences, lists -- and a <pre> printed the syntax instead of
                    rendering it: literal ### and ``` on screen. A failure is
                    different: a traceback or a raw stderr line is not markdown,
                    and reflowing it would destroy the alignment that makes it
                    readable, so that one keeps its <pre>. */}
                {task.status === 'failed' ? (
                  <pre className="text-[11px] leading-relaxed whitespace-pre-wrap p-2 rounded-xs border-2 max-h-[300px] overflow-y-auto scrollbar-thin text-red-600 dark:text-red-400 bg-red-50 dark:bg-red-950 border-red-600">
                    {outcomeText}
                  </pre>
                ) : (
                  <div className="text-[11px] p-2 rounded-xs border-2 max-h-[300px] overflow-y-auto scrollbar-thin bg-neutral-50 dark:bg-zinc-800 border-neutral-200 dark:border-zinc-600 text-neutral-700 dark:text-neutral-300">
                    <MarkdownRenderer content={outcomeText} compact />
                  </div>
                )}
              </div>
            )}

            {/* Redirect this sub-agent. The panel is the only home a
                background child has, so without this the endpoint reached
                exactly the children whose parent was blocked on them. */}
            {task?.task_id && <SubAgentSteerBox taskId={task.task_id} canSend={isRunning} />}

            {/* Running indicator */}
            {isRunning && (
              <div className="flex items-center gap-2 text-[10px] text-neutral-400 animate-pulse">
                <div className="h-[2px] flex-1 bg-neutral-100 dark:bg-zinc-700 overflow-hidden rounded-full">
                  <div className="h-full bg-brutal-black dark:bg-white w-1/3 animate-neo-scan" />
                </div>
                <span className="uppercase tracking-wide">{t('subAgents.working')}</span>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
