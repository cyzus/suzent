import React, { useMemo, useState } from 'react';
import { ChevronRightIcon, NewspaperIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { refreshChatStates, resolveChat, useChatStates } from '../../hooks/useChatStates';
import { useI18n } from '../../i18n';
import {
  answerTodo,
  canResolve,
  chatStateRowMark,
  chatWaitReason,
  dismissNextStep,
  dismissTodo,
  isBlockingChatWait,
  plainSummary,
  startNextStep,
  type ChatStateRow,
  type ChatTodo,
  type NextStep,
} from '../../lib/chatStates';
import { formatRelativeTime } from '../../lib/chatUtils';
import { briefTitle, dailyBrief, useKeptBrief } from '../../lib/dailyBrief';
import { setRegentConsoleProjectFilter, useRegentConsoleNav } from '../../lib/regentReturn';
import { A2UIRenderer } from '../a2ui/A2UIRenderer';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { DailyBriefItems } from '../chat/RegentDailyBrief';
import { ContextMenu } from '../ContextMenu';
import { itemBase, itemDefault } from '../contextMenuStyles';
import { ChatStatusMark } from '../ChatStatusMark';
import { ChatPrStatus } from './ChatPrStatus';

const BRIEF_KEY = 'daily-brief';

interface RegentTodoProps {
  onOpenChat: (chatId: string) => void;
}

/** What the user should do next across their projects: Regent's right-hand panel. */
export function RegentTodo({ onOpenChat }: RegentTodoProps): React.ReactElement | null {
  const { states } = useChatStates();
  const { projectFilter } = useRegentConsoleNav();
  const briefSince = useKeptBrief();
  if (!states) return null;
  return (
    <RegentTodoView
      rows={states.chats}
      nextSteps={states.nextSteps}
      briefSince={briefSince}
      projectFilter={projectFilter}
      onClearProjectFilter={() => setRegentConsoleProjectFilter('')}
      onOpenChat={onOpenChat}
      onResolve={(chatId) => void resolveChat(chatId, true).catch(() => {})}
    />
  );
}

interface RegentTodoViewProps extends RegentTodoProps {
  rows: ChatStateRow[];
  nextSteps?: NextStep[];
  /** Where today's brief starts, once it has left the chat. */
  briefSince?: Date | null;
  projectFilter?: string;
  onClearProjectFilter?: () => void;
  onResolve: (chatId: string) => void;
}

export function RegentTodoView({
  rows,
  nextSteps = [],
  briefSince = null,
  projectFilter = '',
  onClearProjectFilter,
  onOpenChat,
  onResolve,
}: RegentTodoViewProps): React.ReactElement {
  const { t, locale } = useI18n();
  // Undefined until the user picks: the first item is then the open one.
  const [openId, setOpenId] = useState<string | null | undefined>(undefined);

  const [waiting, review, brief] = useMemo(() => {
    const shown = rows.filter((row) => !projectFilter || row.projectId === projectFilter);
    return [
      shown
        .filter((row) => row.state === 'waiting')
        .sort(
          (left, right) => Number(isBlockingChatWait(right)) - Number(isBlockingChatWait(left))
        ),
      shown.filter((row) => row.todo?.kind === 'review'),
      briefSince && dailyBrief(shown, briefSince, new Date()),
    ] as const;
  }, [rows, projectFilter, briefSince]);
  const steps = nextSteps.filter((step) => !projectFilter || step.projectId === projectFilter);
  const keys = [...[...waiting, ...review].map((row) => row.chatId), ...steps.map(nextStepKey)];
  const projectName = projectFilter
    ? rows.find((row) => row.projectId === projectFilter)?.projectName
    : null;
  const expandedId =
    openId === null || openId === BRIEF_KEY || (openId !== undefined && keys.includes(openId))
      ? openId
      : keys[0];
  const toggle = (key: string): void => setOpenId(key === expandedId ? null : key);
  const section = (label: string, group: ChatStateRow[]): React.ReactNode =>
    group.length > 0 && (
      <TodoSection label={label} count={group.length}>
        {group.map((row) => (
          <TodoItem
            key={row.chatId}
            row={row}
            expanded={row.chatId === expandedId}
            onToggle={() => toggle(row.chatId)}
            onOpenChat={onOpenChat}
            onResolve={onResolve}
          />
        ))}
      </TodoSection>
    );

  return (
    <div className="space-y-5 py-0.5">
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
      {keys.length === 0 && <TodoEmpty />}
      {section(t('sidebar.regentTodo.answer'), waiting)}
      {section(t('sidebar.regentTodo.review'), review)}
      {steps.length > 0 && (
        <TodoSection label={t('sidebar.regentTodo.next')} count={steps.length}>
          {steps.map((step) => (
            <NextStepItem
              key={step.id}
              step={step}
              expanded={nextStepKey(step) === expandedId}
              onToggle={() => toggle(nextStepKey(step))}
            />
          ))}
        </TodoSection>
      )}
      {brief && (
        <ul>
          <TodoCard
            mark={
              <NewspaperIcon
                className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                aria-hidden="true"
              />
            }
            kind={t('dailyBrief.title')}
            projectName={null}
            time={null}
            title={briefTitle(brief, t, locale)}
            hint={null}
            expanded={expandedId === BRIEF_KEY}
            onToggle={() => toggle(BRIEF_KEY)}
          >
            <div className="-mx-2">
              <DailyBriefItems brief={brief} onOpenChat={onOpenChat} />
            </div>
          </TodoCard>
        </ul>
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

interface TodoItemProps {
  row: ChatStateRow;
  expanded: boolean;
  onToggle: () => void;
  onOpenChat: (chatId: string) => void;
  onResolve: (chatId: string) => void;
}

/** A chat's to-do: the question on top, what to look at, then the answers. */
function TodoItem({
  row,
  expanded,
  onToggle,
  onOpenChat,
  onResolve,
}: TodoItemProps): React.ReactElement {
  const { t, locale } = useI18n();
  const todo = row.todo ?? null;
  const review = todo?.kind === 'review';
  const title = todo?.title ?? chatWaitReason(row, t);
  const summary = row.summary ? plainSummary(row.summary) : null;
  const detail = summary && summary !== title ? summary : row.title;
  const answer = useTodoAnswer(todo);
  const options = todo?.options ?? [];
  const totalTasks = row.openTasks + row.doneTasks;
  const pr = row.pr ?? null;
  const quiet = 'text-neutral-500 dark:text-zinc-400';

  return (
    <TodoCard
      mark={<ChatStatusMark status={review ? 'resolved' : chatStateRowMark(row)} decorative />}
      kind={
        review
          ? t('sidebar.regentTodo.kind.review')
          : todo
            ? t('sidebar.regentTodo.kind.decide')
            : t(`chatBoard.reason.${row.waitingKind ?? 'reply'}`)
      }
      projectName={row.projectName}
      time={formatRelativeTime(row.lastActiveAt, locale) || null}
      title={title}
      hint={row.title}
      expanded={expanded}
      onToggle={onToggle}
    >
      <p className="text-xs leading-relaxed text-neutral-600 dark:text-zinc-300">{detail}</p>
      {todo?.body && <A2UIRenderer component={todo.body} onAction={() => {}} unboxRoot />}
      {(pr || totalTasks > 0) && (
        <p className={`flex items-center gap-3 text-[11px] tabular-nums ${quiet}`}>
          {pr && <ChatPrStatus pr={pr} />}
          {totalTasks > 0 && (
            <span>
              {t('chatList.regentQueue.tasksProgress', { done: row.doneTasks, total: totalTasks })}
            </span>
          )}
        </p>
      )}
      {todo?.outcome && <p className={`text-[11.5px] leading-relaxed ${quiet}`}>{todo.outcome}</p>}
      {options.length > 0 && <TodoOptions options={options} answer={answer} />}
      <div className="flex flex-wrap items-center gap-x-1 gap-y-2">
        <BrutalButton
          size="sm"
          variant={options.length > 0 ? 'ghost' : 'primary'}
          className={options.length > 0 ? `-ml-3 ${quiet}` : 'mr-1'}
          onClick={() => onOpenChat(row.chatId)}
        >
          {t(`sidebar.regentTodo.open.${row.waitingKind ?? 'reply'}`)}
        </BrutalButton>
        {review && todo ? (
          <BrutalButton
            size="sm"
            variant="ghost"
            className={quiet}
            onClick={() => void dismissTodo(todo.id).then(refreshChatStates, refreshChatStates)}
          >
            {t('sidebar.regentTodo.seen')}
          </BrutalButton>
        ) : (
          canResolve(row) && (
            <BrutalButton
              size="sm"
              variant="ghost"
              className={quiet}
              onClick={() => onResolve(row.chatId)}
            >
              {t('sidebar.regentTodo.handled')}
            </BrutalButton>
          )
        )}
      </div>
    </TodoCard>
  );
}

const nextStepKey = (step: NextStep): string => `next-step:${step.id}`;

function NextStepItem({
  step,
  expanded,
  onToggle,
}: {
  step: NextStep;
  expanded: boolean;
  onToggle: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const act = (action: (stepId: number) => Promise<void>): void => {
    setBusy(true);
    setFailed(false);
    action(step.id)
      .catch(() => {
        setBusy(false);
        setFailed(true);
      })
      .finally(() => void refreshChatStates());
  };

  return (
    <TodoCard
      mark={<ChatStatusMark status="idle" decorative />}
      kind={t('sidebar.regentTodo.kind.next')}
      projectName={step.projectName}
      time={null}
      title={step.title}
      hint={step.why}
      expanded={expanded}
      onToggle={onToggle}
    >
      <p className="text-xs leading-relaxed text-neutral-600 dark:text-zinc-300">{step.why}</p>
      <div className="flex flex-wrap items-center gap-x-1 gap-y-2">
        <BrutalButton
          size="sm"
          variant="primary"
          className="mr-1"
          disabled={busy}
          onClick={() => act(startNextStep)}
        >
          {t('sidebar.regentTodo.start')}
        </BrutalButton>
        <BrutalButton
          size="sm"
          variant="ghost"
          className="text-neutral-500 dark:text-zinc-400"
          disabled={busy}
          onClick={() => act(dismissNextStep)}
        >
          {t('sidebar.regentTodo.notNow')}
        </BrutalButton>
      </div>
      {failed && (
        <p role="alert" className="text-[11.5px] text-brutal-red">
          {t('sidebar.regentTodo.startFailed')}
        </p>
      )}
    </TodoCard>
  );
}

interface TodoAnswer {
  busy: boolean;
  failed: boolean;
  send: (option: number) => void;
}

/** Sends an answer once: the buttons stay off until the board has moved on. */
function useTodoAnswer(todo: ChatTodo | null): TodoAnswer {
  const [sentId, setSentId] = useState<number | null>(null);
  const [failedId, setFailedId] = useState<number | null>(null);
  const send = (option: number): void => {
    if (!todo) return;
    setSentId(todo.id);
    setFailedId(null);
    answerTodo(todo.id, option)
      .catch(() => {
        setSentId(null);
        setFailedId(todo.id);
      })
      .finally(() => void refreshChatStates());
  };
  return {
    busy: todo !== null && sentId === todo.id,
    failed: todo !== null && failedId === todo.id,
    send,
  };
}

function TodoOptions({
  options,
  answer,
}: {
  options: string[];
  answer: TodoAnswer;
}): React.ReactElement {
  const { t } = useI18n();
  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {options.map((label, index) => (
          <BrutalButton
            key={label}
            size="sm"
            surface="flat"
            variant={index === 0 ? 'primary' : 'default'}
            className="text-left"
            disabled={answer.busy}
            onClick={() => answer.send(index)}
          >
            {label}
          </BrutalButton>
        ))}
      </div>
      {answer.failed && (
        <p role="alert" className="mt-2 text-[11.5px] text-brutal-red">
          {t('sidebar.regentTodo.sendFailed')}
        </p>
      )}
    </div>
  );
}

function ReplyOption({
  label,
  busy,
  onPick,
  onEdit,
}: {
  label: string;
  busy: boolean;
  onPick: () => void;
  onEdit: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const text = React.useRef<HTMLSpanElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);
  React.useEffect(() => {
    const node = text.current;
    if (!node || expanded) return;
    const observer = new ResizeObserver(() => setClipped(node.scrollHeight > node.clientHeight));
    observer.observe(node);
    return () => observer.disconnect();
  }, [expanded, label]);
  return (
    <div className="flex items-center max-w-full rounded-xl border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 hover:border-neutral-300">
      <BrutalButton
        variant="ghost"
        className="min-w-0 max-w-[30rem] text-left text-neutral-600 dark:text-zinc-300"
        disabled={busy}
        onClick={onPick}
        onContextMenu={(event) => {
          event.preventDefault();
          event.stopPropagation();
          setMenu({ x: event.clientX, y: event.clientY });
        }}
      >
        <span aria-hidden="true" className="self-start text-neutral-400">
          ↗
        </span>
        <span ref={text} className={expanded ? 'font-normal' : 'font-normal line-clamp-2'}>
          {label}
        </span>
      </BrutalButton>
      {menu && !busy && (
        <ContextMenu anchor={menu} label={label} onClose={() => setMenu(null)}>
          <button
            type="button"
            role="menuitem"
            className={`${itemBase} ${itemDefault}`}
            onClick={() => {
              setMenu(null);
              onEdit();
            }}
          >
            {t('sidebar.regentTodo.editBeforeSending')}
          </button>
        </ContextMenu>
      )}
      {(clipped || expanded) && (
        <BrutalButton
          variant="ghost"
          size="xs"
          className="shrink-0 self-end text-neutral-500"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {t(expanded ? 'sidebar.regentTodo.collapse' : 'sidebar.regentTodo.expand')}
        </BrutalButton>
      )}
    </div>
  );
}

export function ChatTodoPrompt({
  chatId,
  onEdit,
}: {
  chatId: string;
  onEdit: (option: string) => void;
}): React.ReactElement | null {
  const { states } = useChatStates();
  const todo = states?.chats.find((row) => row.chatId === chatId)?.todo ?? null;
  const answer = useTodoAnswer(todo);
  return todo ? (
    <ChatTodoChoices key={todo.id} todo={todo} answer={answer} onEdit={onEdit} />
  ) : null;
}

export function ChatTodoChoices({
  todo,
  answer,
  onEdit,
}: {
  todo: ChatTodo;
  answer: TodoAnswer;
  onEdit: (option: string) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  if (!todo.options.length) return null;
  return (
    <section
      aria-label={todo.title}
      className="chat-transcript-column mx-auto mt-4 space-y-2 text-sm [overflow-wrap:anywhere]"
    >
      <p className="font-semibold">{todo.title}</p>
      {todo.outcome && (
        <p className="text-xs text-neutral-500 dark:text-zinc-400">{todo.outcome}</p>
      )}
      <div className="flex flex-wrap items-start gap-2">
        {todo.options.map((label, index) => (
          <ReplyOption
            key={index + label}
            label={label}
            busy={answer.busy}
            onPick={() => answer.send(index)}
            onEdit={() => onEdit(label)}
          />
        ))}
      </div>
      {answer.failed && (
        <p role="alert" className="text-xs text-brutal-red">
          {t('sidebar.regentTodo.sendFailed')}
        </p>
      )}
    </section>
  );
}
