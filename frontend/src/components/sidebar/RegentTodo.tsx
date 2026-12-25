import React, { useMemo, useState } from 'react';
import { ChevronRightIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { resolveChat, useChatStates } from '../../hooks/useChatStates';
import { useI18n } from '../../i18n';
import {
  canResolve,
  chatStateRowMark,
  chatWaitReason,
  isBlockingChatWait,
  plainSummary,
  type ChatStateRow,
} from '../../lib/chatStates';
import { formatRelativeTime } from '../../lib/chatUtils';
import { openUrl } from '../../lib/desktop';
import { setRegentConsoleProjectFilter, useRegentConsoleNav } from '../../lib/regentReturn';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { ChatStatusMark } from '../ChatStatusMark';

interface RegentTodoProps {
  onOpenChat: (chatId: string) => void;
}

/** What the user should do next across their projects: Regent's right-hand panel. */
export function RegentTodo({ onOpenChat }: RegentTodoProps): React.ReactElement | null {
  const { states } = useChatStates();
  const { projectFilter } = useRegentConsoleNav();
  if (!states) return null;
  return (
    <RegentTodoView
      rows={states.chats}
      projectFilter={projectFilter}
      onClearProjectFilter={() => setRegentConsoleProjectFilter('')}
      onOpenChat={onOpenChat}
      onResolve={(chatId) => void resolveChat(chatId, true).catch(() => {})}
    />
  );
}

interface RegentTodoViewProps extends RegentTodoProps {
  rows: ChatStateRow[];
  projectFilter?: string;
  onClearProjectFilter?: () => void;
  onResolve: (chatId: string) => void;
}

export function RegentTodoView({
  rows,
  projectFilter = '',
  onClearProjectFilter,
  onOpenChat,
  onResolve,
}: RegentTodoViewProps): React.ReactElement {
  const { t } = useI18n();
  // Undefined until the user picks: the first item is then the open one.
  const [openId, setOpenId] = useState<string | null | undefined>(undefined);

  const waiting = useMemo(
    () =>
      rows
        .filter((row) => row.state === 'waiting')
        .filter((row) => !projectFilter || row.projectId === projectFilter)
        .sort(
          (left, right) => Number(isBlockingChatWait(right)) - Number(isBlockingChatWait(left))
        ),
    [rows, projectFilter]
  );
  const projectName = projectFilter
    ? rows.find((row) => row.projectId === projectFilter)?.projectName
    : null;
  const expandedId =
    openId === null || waiting.some((row) => row.chatId === openId) ? openId : waiting[0]?.chatId;

  return (
    <div className="space-y-5 px-3 py-3.5">
      {projectName && (
        <div className="flex items-center justify-between gap-2 border border-neutral-200 bg-neutral-50 py-0.5 pl-2.5 pr-0.5 text-[11px] text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800/60 dark:text-zinc-300">
          <span className="truncate">
            {t('sidebar.regentTodo.onlyProject', { project: projectName })}
          </span>
          <BrutalIconButton
            label={t('sidebar.regentPanel.clearProjectFilter')}
            onClick={onClearProjectFilter}
            className="h-6! w-6! p-1!"
          >
            <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
          </BrutalIconButton>
        </div>
      )}
      {waiting.length === 0 ? (
        <TodoEmpty />
      ) : (
        <TodoSection label={t('sidebar.regentTodo.answer')} count={waiting.length}>
          {waiting.map((row) => (
            <WaitingItem
              key={row.chatId}
              row={row}
              expanded={row.chatId === expandedId}
              onToggle={() => setOpenId(row.chatId === expandedId ? null : row.chatId)}
              onOpenChat={onOpenChat}
              onResolve={onResolve}
            />
          ))}
        </TodoSection>
      )}
    </div>
  );
}

function TodoEmpty(): React.ReactElement {
  const { t } = useI18n();
  return (
    <div className="px-1 py-8 text-center">
      <p className="text-[13px] font-semibold text-neutral-800 dark:text-zinc-100">
        {t('sidebar.regentTodo.emptyTitle')}
      </p>
      <p className="mx-auto mt-1 max-w-[16rem] text-xs leading-relaxed text-neutral-500 dark:text-zinc-400">
        {t('sidebar.regentTodo.emptyHint')}
      </p>
    </div>
  );
}

function TodoSection({
  label,
  count,
  children,
}: {
  label: string;
  count: number;
  children: React.ReactNode;
}): React.ReactElement {
  return (
    <section>
      <h2 className="mb-2 flex items-baseline gap-2 px-0.5 text-[13px] font-semibold text-neutral-900 dark:text-white">
        {label}
        <span className="text-xs font-normal tabular-nums text-neutral-400 dark:text-zinc-500">
          {count}
        </span>
      </h2>
      <ul className="space-y-1.5">{children}</ul>
    </section>
  );
}

interface TodoCardProps {
  mark: React.ReactNode;
  /** What is asked, such as "Needs your approval". */
  kind: string;
  projectName: string | null;
  time: string | null;
  title: string;
  /** One line shown under the title while folded. */
  hint: string | null;
  expanded: boolean;
  onToggle: () => void;
  children: React.ReactNode;
}

/** One matter for the user: a row while folded, a card with its actions while open. */
export function TodoCard({
  mark,
  kind,
  projectName,
  time,
  title,
  hint,
  expanded,
  onToggle,
  children,
}: TodoCardProps): React.ReactElement {
  if (!expanded) {
    return (
      <li>
        <button
          type="button"
          aria-expanded={false}
          onClick={onToggle}
          className="group flex w-full items-center gap-2.5 border border-neutral-200 bg-white px-3 py-2 text-left transition-colors hover:border-neutral-300 hover:bg-neutral-50 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-zinc-600 dark:hover:bg-zinc-800/60"
        >
          {mark}
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[12.5px] font-medium leading-5 text-neutral-900 dark:text-zinc-100">
              {title}
            </span>
            {hint && (
              <span className="block truncate text-[11px] leading-4 text-neutral-500 dark:text-zinc-400">
                {hint}
              </span>
            )}
          </span>
          <ChevronRightIcon
            className="h-3.5 w-3.5 shrink-0 text-neutral-400 transition-transform group-hover:translate-x-0.5 motion-reduce:transform-none dark:text-zinc-500"
            aria-hidden="true"
          />
        </button>
      </li>
    );
  }
  return (
    <li className="border border-neutral-300 bg-neutral-50/70 dark:border-zinc-700 dark:bg-zinc-800">
      <button
        type="button"
        aria-expanded
        onClick={onToggle}
        className="block w-full px-3.5 pt-3 text-left focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue"
      >
        <span className="flex items-center gap-2 text-[11px] leading-4">
          {mark}
          <span className="shrink-0 font-semibold text-neutral-900 dark:text-white">{kind}</span>
          {projectName && (
            <span className="min-w-0 truncate text-neutral-500 dark:text-zinc-400">
              {projectName}
            </span>
          )}
          {time && (
            <span className="ml-auto shrink-0 tabular-nums text-neutral-400 dark:text-zinc-500">
              {time}
            </span>
          )}
        </span>
        <span className="mt-2 block text-sm font-semibold leading-snug text-neutral-950 [overflow-wrap:anywhere] dark:text-white">
          {title}
        </span>
      </button>
      <div className="space-y-3 px-3.5 pb-3.5 pt-1.5">{children}</div>
    </li>
  );
}

function WaitingItem({
  row,
  expanded,
  onToggle,
  onOpenChat,
  onResolve,
}: {
  row: ChatStateRow;
  expanded: boolean;
  onToggle: () => void;
  onOpenChat: (chatId: string) => void;
  onResolve: (chatId: string) => void;
}): React.ReactElement {
  const { t, locale } = useI18n();
  const reason = chatWaitReason(row, t);
  const summary = row.summary ? plainSummary(row.summary) : null;
  const totalTasks = row.openTasks + row.doneTasks;
  const pr = row.pr ?? null;
  return (
    <TodoCard
      mark={<ChatStatusMark status={chatStateRowMark(row)} />}
      kind={t(`chatBoard.reason.${row.waitingKind ?? 'reply'}`)}
      projectName={row.projectName}
      time={formatRelativeTime(row.lastActiveAt, locale) || null}
      title={reason}
      hint={row.title}
      expanded={expanded}
      onToggle={onToggle}
    >
      <p className="text-xs leading-relaxed text-neutral-600 dark:text-zinc-300">
        {summary && summary !== reason ? summary : row.title}
      </p>
      {(pr || totalTasks > 0) && (
        <p className="flex items-center gap-3 text-[11px] tabular-nums text-neutral-500 dark:text-zinc-400">
          {pr && (
            <button
              type="button"
              onClick={() => pr.url && void openUrl(pr.url)}
              title={pr.title || undefined}
              className="font-mono hover:text-neutral-900 hover:underline dark:hover:text-white"
            >
              PR #{pr.number}
            </button>
          )}
          {totalTasks > 0 && (
            <span>
              {t('chatList.regentQueue.tasksProgress', { done: row.doneTasks, total: totalTasks })}
            </span>
          )}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <BrutalButton size="sm" variant="primary" onClick={() => onOpenChat(row.chatId)}>
          {t(`sidebar.regentTodo.open.${row.waitingKind ?? 'reply'}`)}
        </BrutalButton>
        {canResolve(row) && (
          <BrutalButton
            size="sm"
            variant="ghost"
            className="text-neutral-500 dark:text-zinc-400"
            onClick={() => onResolve(row.chatId)}
          >
            {t('sidebar.regentTodo.handled')}
          </BrutalButton>
        )}
      </div>
    </TodoCard>
  );
}
