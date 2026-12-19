import React from 'react';
import { CheckIcon } from '@heroicons/react/24/outline';
import type { Task } from '../../types/api';
import { useI18n } from '../../i18n';
import { planStatusColor } from '../chat/SidebarOverview';
import { hoverText } from '../../lib/hoverText';

interface TaskProgressCardProps {
  task: Task;
  tasks: Task[];
  chatTitle?: string;
  compact?: boolean;
  checklist?: boolean;
  selected?: boolean;
  opening?: boolean;
  disabled?: boolean;
  onOpen?: (task: Task) => void;
}

export function TaskProgressCard({
  task,
  tasks,
  chatTitle,
  compact = false,
  checklist = false,
  selected = false,
  opening = false,
  disabled = false,
  onOpen,
}: TaskProgressCardProps): React.ReactElement {
  const { t, locale } = useI18n();
  const openTask = task.chatId?.trim() ? onOpen : undefined;
  const waiting = task.status === 'blocked';
  const done = task.status === 'completed';
  const statusKey = task.status === 'in_progress' ? 'inprogress' : task.status;
  const dependencies = task.blockedBy.map(
    (id) => tasks.find((item) => item.id === id)?.title ?? `#${id}`
  );
  const detail = done ? task.resultSummary : waiting ? task.waitingReason : task.activeForm;
  const updated = task.updatedAt ? new Date(task.updatedAt) : null;
  if (compact) {
    const summary = [
      detail ||
        (waiting && dependencies.length > 0
          ? t('taskFlow.dependencies', {
              titles: dependencies.join(locale === 'zh-CN' ? '、' : ', '),
            })
          : task.description),
      waiting ? task.nextAction : null,
    ]
      .filter(Boolean)
      .join(' · ');
    return (
      <article
        aria-busy={opening}
        className={`task-row ${selected ? 'bg-neutral-100/90 border-l-2 border-l-zinc-900 dark:bg-zinc-800 dark:border-l-zinc-100' : ''} relative flex items-center gap-2.5 border-b border-neutral-200/80 dark:border-zinc-800 last:border-b-0 px-3.5 py-2.5 ${openTask ? 'hover:bg-neutral-50 dark:hover:bg-zinc-800/70' : ''}`}
      >
        {openTask && (
          <button
            type="button"
            disabled={disabled}
            aria-current={selected ? 'true' : undefined}
            onClick={() => openTask(task)}
            aria-label={`${task.title} · ${t(task.chatId ? 'taskFlow.openChat' : 'taskFlow.start')}`}
            className="absolute inset-0 w-full focus-visible:outline-solid focus-visible:outline-1 focus-visible:outline-neutral-400 focus-visible:-outline-offset-2"
          />
        )}
        {checklist &&
          (done ? (
            <CheckIcon
              role="img"
              aria-label={t(`task.status.${statusKey}`)}
              title={t(`task.status.${statusKey}`)}
              className="pointer-events-none mt-0.5 self-start h-3.5 w-3.5 shrink-0 stroke-2 text-emerald-600/85 dark:text-emerald-400/80"
            />
          ) : (
            <span
              role="img"
              aria-label={t(`task.status.${statusKey}`)}
              title={t(`task.status.${statusKey}`)}
              className={`pointer-events-none mt-1.5 mx-1 self-start h-1.5 w-1.5 shrink-0 rounded-full ${planStatusColor(task.status)}`}
            />
          ))}
        <div className="min-w-0 flex-1 pointer-events-none">
          <h3
            className={`truncate font-sans text-xs leading-5 ${checklist && done ? 'text-neutral-500 dark:text-zinc-400' : 'text-neutral-800 dark:text-zinc-100'}`}
            title={task.title}
          >
            {task.title}
          </h3>
          {summary && (
            <p
              title={hoverText(summary)}
              className={`mt-0.5 truncate text-[11px] text-neutral-500 dark:text-zinc-400 ${waiting ? 'task-waiting-summary' : ''}`}
            >
              {summary}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-3 text-xs">
          {opening && <span role="status">{t('taskFlow.loading')}</span>}
          {!checklist && updated && !Number.isNaN(updated.getTime()) && (
            <time
              className="pointer-events-none font-mono text-neutral-500 dark:text-zinc-400"
              dateTime={task.updatedAt}
              title={updated.toLocaleString(locale)}
            >
              {updated.toLocaleDateString(locale, { month: 'short', day: 'numeric' })}
            </time>
          )}
        </div>
      </article>
    );
  }
  return (
    <article
      aria-busy={opening}
      className={`min-w-0 border border-neutral-200 dark:border-zinc-800 p-3 space-y-2 ${waiting ? 'bg-amber-50/40 dark:bg-amber-950/15' : 'bg-white dark:bg-zinc-900'}`}
    >
      <div className="min-w-0 space-y-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span
            className={`inline-flex items-center gap-1.5 font-medium ${waiting ? 'text-amber-700 dark:text-amber-300' : 'text-neutral-600 dark:text-zinc-300'}`}
          >
            <span
              aria-hidden="true"
              className={`h-1.5 w-1.5 ${waiting ? 'bg-amber-500' : done ? 'bg-emerald-600/80' : task.status === 'in_progress' ? 'bg-zinc-900 dark:bg-zinc-100' : 'bg-neutral-400'}`}
            />
            {waiting && task.waitingKind
              ? t(`taskFlow.wait.${task.waitingKind}`)
              : t(`task.status.${statusKey}`)}
          </span>
          {updated && !Number.isNaN(updated.getTime()) && (
            <time
              className="ml-auto text-neutral-500 dark:text-zinc-400"
              dateTime={task.updatedAt}
              title={updated.toLocaleString(locale)}
            >
              {updated.toLocaleDateString(locale, { month: 'short', day: 'numeric' })}
            </time>
          )}
        </div>
        {openTask ? (
          <button
            type="button"
            disabled={disabled}
            aria-current={selected ? 'true' : undefined}
            onClick={() => openTask?.(task)}
            className="block text-left text-sm font-bold leading-snug hover:underline focus-visible:outline-offset-4 wrap-break-word"
          >
            {task.title}
          </button>
        ) : (
          <h3 className="text-sm font-bold leading-snug wrap-break-word">{task.title}</h3>
        )}
        {detail && (
          <p className="text-xs leading-relaxed text-neutral-600 dark:text-zinc-300 wrap-break-word whitespace-pre-wrap">
            {detail}
          </p>
        )}
        {waiting && dependencies.length > 0 && (
          <p className="text-xs text-amber-800 dark:text-amber-300">
            {t('taskFlow.dependencies', {
              titles: dependencies.join(locale === 'zh-CN' ? '、' : ', '),
            })}
          </p>
        )}
        {task.nextAction && waiting && (
          <p className="text-xs font-medium">
            {t('taskFlow.nextAction', { action: task.nextAction })}
          </p>
        )}
        {!detail && !waiting && task.description && (
          <p className="text-xs text-neutral-600 dark:text-zinc-300 line-clamp-2">
            {task.description}
          </p>
        )}
      </div>
      {openTask && (
        <div className="flex flex-wrap gap-x-4 gap-y-2 pt-1 text-xs">
          {openTask && (
            <button
              type="button"
              disabled={disabled}
              aria-current={selected ? 'true' : undefined}
              onClick={() => openTask?.(task)}
              className="max-w-full text-left wrap-break-word font-bold underline underline-offset-4"
            >
              {task.chatId
                ? chatTitle || t('taskFlow.openChat')
                : task.status === 'pending' || waiting
                  ? t('taskFlow.start')
                  : t('taskFlow.discuss')}{' '}
              →
            </button>
          )}
        </div>
      )}
    </article>
  );
}
