/**
 * ChatChecklistStrip — where the agent is on a long job, in one line above the
 * composer. Clicking it opens the full checklist over the transcript, so
 * neither the messages nor the composer move.
 */
import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { CheckIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import type { Task } from '../../types/api';
import { DisclosureChevron } from '../DisclosureChevron';
import { buildChatChecklist } from './chatChecklist';
import { planStatusColor } from './SidebarOverview';

interface ChatChecklistStripProps {
  tasks: Task[];
  /** Whether the agent is working now; a stopped one shows no spinner. */
  running: boolean;
  /** The user picked something waiting on them and is about to answer. */
  onAnswer: () => void;
}

const ROW_CLASS = 'flex h-[24px] w-full items-center gap-2.5 px-3.5 text-left';
const BUTTON_CLASS =
  'hover:bg-neutral-50 dark:hover:bg-zinc-800/70 focus:outline-hidden focus-visible:outline-solid focus-visible:outline-1 focus-visible:outline-brutal-blue focus-visible:-outline-offset-1';
const MUTED_CLASS = 'text-neutral-500 dark:text-zinc-400';

function StatusMark({ task, running }: { task: Task; running: boolean }): React.ReactElement {
  const { t } = useI18n();
  const statusKey = task.status === 'in_progress' ? 'inprogress' : task.status;
  const label = t(`task.status.${statusKey}`);
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      className="flex h-3.5 w-3.5 shrink-0 items-center justify-center"
    >
      {task.status === 'completed' ? (
        <CheckIcon className="h-3.5 w-3.5 stroke-2 text-emerald-600/85 dark:text-emerald-400/80" />
      ) : task.status === 'in_progress' && running ? (
        <span className="block h-2.5 w-2.5 animate-spin rounded-full border border-current border-t-transparent motion-reduce:animate-none" />
      ) : (
        <span className={`h-1.5 w-1.5 rounded-full ${planStatusColor(task.status)}`} />
      )}
    </span>
  );
}

export function ChatChecklistStrip({
  tasks,
  running,
  onAnswer,
}: ChatChecklistStripProps): React.ReactElement | null {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [showCompleted, setShowCompleted] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const currentRef = useRef<HTMLDivElement>(null);
  const listId = useId();
  const checklist = buildChatChecklist(tasks);
  const visible = checklist !== null;
  const currentId = checklist?.current?.id;

  useEffect(() => {
    if (!visible) setOpen(false);
  }, [visible]);

  useEffect(() => {
    if (!open) return;
    const onMouseDown = (event: MouseEvent): void => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent): void => {
      if (isImeComposing(event) || event.key !== 'Escape') return;
      event.preventDefault();
      setOpen(false);
      toggleRef.current?.focus();
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  // Follow the current step in a list too long to show whole. Scrolls the list
  // itself: scrollIntoView would also move the transcript behind it.
  useLayoutEffect(() => {
    const list = listRef.current;
    const row = currentRef.current;
    if (!open || !list || !row) return;
    const below = row.offsetTop + row.offsetHeight - (list.scrollTop + list.clientHeight);
    if (below > 0) list.scrollTop += below;
  }, [open, currentId]);

  if (!checklist) return null;
  const { waiting, completed, current, pending, all } = checklist;
  const headline = current ?? pending[0] ?? waiting[0];
  const doneCount = completed.length;

  const stepRow = (task: Task): React.ReactElement => (
    <div
      key={task.id}
      role="listitem"
      ref={task === current ? currentRef : undefined}
      className={ROW_CLASS}
    >
      <StatusMark task={task} running={running} />
      <span
        title={task.title}
        className={`min-w-0 truncate ${task.status === 'completed' ? MUTED_CLASS : ''}`}
      >
        {task.title}
      </span>
    </div>
  );

  return (
    <div
      ref={rootRef}
      className="@container relative font-sans text-xs text-neutral-800 dark:text-zinc-100"
    >
      {open && (
        <div
          ref={listRef}
          id={listId}
          role="list"
          aria-label={t('taskFlow.checklist')}
          className="absolute inset-x-0 bottom-full z-30 max-h-[min(154px,33vh)] overflow-y-auto border border-b-0 border-neutral-200 bg-white py-1 shadow-md scrollbar-thin dark:border-zinc-700 dark:bg-zinc-900"
        >
          {waiting.map((task) => (
            <div key={task.id} role="listitem">
              <button
                type="button"
                title={[task.title, task.waitingReason, task.nextAction]
                  .filter(Boolean)
                  .join(' · ')}
                onClick={() => {
                  setOpen(false);
                  onAnswer();
                }}
                className={`${ROW_CLASS} ${BUTTON_CLASS}`}
              >
                <StatusMark task={task} running={running} />
                <span className="min-w-0 truncate">
                  {task.title}
                  {(task.waitingReason || task.nextAction) && (
                    <span className={`ml-1.5 text-[11px] ${MUTED_CLASS}`}>
                      {task.waitingReason || task.nextAction}
                    </span>
                  )}
                </span>
              </button>
            </div>
          ))}
          {doneCount > 0 && (
            <div role="listitem">
              <button
                type="button"
                aria-expanded={showCompleted}
                onClick={() => setShowCompleted((shown) => !shown)}
                className={`${ROW_CLASS} ${BUTTON_CLASS} ${MUTED_CLASS}`}
              >
                <StatusMark task={completed[0]} running={running} />
                {t('taskFlow.completedSteps', { count: doneCount })}
                <DisclosureChevron expanded={showCompleted} className="h-2.5 w-2.5" />
              </button>
            </div>
          )}
          {showCompleted && completed.map(stepRow)}
          {current && stepRow(current)}
          {pending.map(stepRow)}
        </div>
      )}
      <button
        ref={toggleRef}
        type="button"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        onClick={() => setOpen((shown) => !shown)}
        className={`flex w-full items-center gap-2.5 border border-neutral-200 bg-white px-3.5 py-[3px] text-left leading-[22px] dark:border-zinc-700 dark:bg-zinc-900 ${BUTTON_CLASS}`}
      >
        {!open && <StatusMark task={headline} running={running} />}
        <span className="min-w-0 flex-1 truncate" title={open ? undefined : headline.title}>
          {open ? t('taskFlow.checklist') : headline.title}
        </span>
        {waiting.length > 0 && (
          <span className={`flex shrink-0 items-center gap-1.5 text-[11px] ${MUTED_CLASS}`}>
            <span
              aria-hidden="true"
              className={`h-1.5 w-1.5 rounded-full ${planStatusColor('blocked')}`}
            />
            {t('taskFlow.waitingOnYou', { count: waiting.length })}
          </span>
        )}
        <span aria-hidden="true" className="hidden w-28 shrink-0 gap-1 @md:flex">
          {all.map((task) => (
            <span key={task.id} className={`h-1 flex-1 ${planStatusColor(task.status)}`} />
          ))}
        </span>
        <span
          className="shrink-0 font-mono text-[11px] tabular-nums text-neutral-400 dark:text-zinc-500"
          aria-label={t('taskFlow.checklistProgress', { completed: doneCount, total: all.length })}
        >
          {doneCount}/{all.length}
        </span>
        <DisclosureChevron
          className={`h-3 w-3 text-neutral-400 transition-transform duration-200 ${open ? '-rotate-90' : ''}`}
        />
      </button>
    </div>
  );
}
