import React, { useCallback, useMemo, useState } from 'react';
import {
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  FunnelIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { resolveChat, useChatStates } from '../../hooks/useChatStates';
import {
  canResolve,
  chatProjects,
  chatStateRowMark,
  chatWaitReason,
  type ChatStateRow,
} from '../../lib/chatStates';
import { formatRelativeTime } from '../../lib/chatUtils';
import { freshPointerPoint } from '../../lib/menuPlacement';
import {
  setRegentConsoleProjectFilter,
  useRegentConsoleNav,
  useRegentPeekChatId,
} from '../../lib/regentReturn';
import { ChatPrStatus } from './ChatPrStatus';
import { ChatStatusMark } from '../ChatStatusMark';
import { BoardRowMenu, type BoardRowMenuItem } from './BoardRowMenu';

/** Quiet threads shown before the rest fold away. Waiting and running ones always show. */
const IDLE_PREVIEW = 10;

interface RegentQueueProps {
  onOpenChat: (chatId: string) => void;
  onNewChat?: () => void;
  /** Optional header slot rendered inside the sticky top bar when the big 3D hero collapses. */
  stickyHeaderSlot?: React.ReactNode;
}

/**
 * Regent's thread list in the left sidebar: where every thread is and how it
 * stands, one short row each. What a thread needs from the user is on the
 * to-do panel on the right, so it is not repeated here.
 */
export function RegentQueue({
  onOpenChat,
  onNewChat,
  stickyHeaderSlot,
}: RegentQueueProps): React.ReactElement | null {
  const { states } = useChatStates();
  const activePeekChatId = useRegentPeekChatId();
  const { projectFilter } = useRegentConsoleNav();

  if (!states) return null;
  return (
    <RegentQueueView
      rows={states.chats}
      onOpenChat={onOpenChat}
      onNewChat={onNewChat}
      activePeekChatId={activePeekChatId}
      projectFilter={projectFilter}
      onProjectFilterChange={setRegentConsoleProjectFilter}
      showControls
      stickyHeaderSlot={stickyHeaderSlot}
    />
  );
}

export interface RegentQueueViewProps extends RegentQueueProps {
  rows: ChatStateRow[];
  activePeekChatId?: string | null;
  projectFilter?: string;
  onProjectFilterChange?: (projectId: string) => void;
  showControls?: boolean;
}

export function RegentQueueView({
  rows,
  onOpenChat,
  onNewChat,
  activePeekChatId = null,
  projectFilter: controlledProjectFilter,
  onProjectFilterChange,
  showControls = false,
  stickyHeaderSlot,
}: RegentQueueViewProps): React.ReactElement {
  const { t, locale } = useI18n();
  const [query, setQuery] = useState('');
  const [localProjectFilter, setLocalProjectFilter] = useState<string>('');
  const projectFilter = controlledProjectFilter ?? localProjectFilter;
  const setProjectFilter = useCallback(
    (next: string) => {
      setLocalProjectFilter(next);
      onProjectFilterChange?.(next);
    },
    [onProjectFilterChange]
  );
  const [filterOpen, setFilterOpen] = useState(false);
  const [showAllIdle, setShowAllIdle] = useState(false);
  const [resolvedOpen, setResolvedOpen] = useState(false);
  const [menu, setMenu] = useState<{
    anchor: { x: number; y: number };
    title: string;
    items: BoardRowMenuItem[];
  } | null>(null);
  const closeMenu = useCallback(() => setMenu(null), []);

  const projects = useMemo(() => chatProjects(rows), [rows]);
  const normalizedQuery = query.trim().toLowerCase();
  const isFiltered = Boolean(normalizedQuery || projectFilter);

  const filteredRows = useMemo(() => {
    return rows.filter((row) => {
      if (projectFilter && row.projectId !== projectFilter) return false;
      if (!normalizedQuery) return true;
      const hay = [row.title, row.projectName, row.waitingReason, row.summary]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(normalizedQuery);
    });
  }, [rows, projectFilter, normalizedQuery]);

  const open = useMemo(
    () => filteredRows.filter((row) => row.state !== 'resolved'),
    [filteredRows]
  );
  const resolved = useMemo(
    () => filteredRows.filter((row) => row.state === 'resolved'),
    [filteredRows]
  );

  // One list by last activity, so a thread keeps its place when it starts or
  // stops waiting. Only idle threads fold: a waiting one must never be hidden.
  const idleCount = open.filter((row) => row.state === 'idle').length;
  const hiddenIdle = isFiltered || showAllIdle ? 0 : Math.max(0, idleCount - IDLE_PREVIEW);
  const visible = useMemo(() => {
    if (hiddenIdle === 0) return open;
    let idleShown = 0;
    return open.filter((row) => row.state !== 'idle' || ++idleShown <= IDLE_PREVIEW);
  }, [open, hiddenIdle]);

  const openMenu = (event: React.MouseEvent, row: ChatStateRow): void => {
    event.preventDefault();
    const rect = event.currentTarget.getBoundingClientRect();
    const anchor = freshPointerPoint(event) ?? { x: rect.left + 16, y: rect.top + 16 };
    const items: BoardRowMenuItem[] = [
      { key: 'open', label: t('chatBoard.menu.open'), onSelect: () => onOpenChat(row.chatId) },
    ];
    if (row.state === 'resolved') {
      items.push({
        key: 'reopen',
        label: t('chatBoard.reopen'),
        onSelect: () => void resolveChat(row.chatId, false).catch(() => {}),
      });
    } else if (canResolve(row)) {
      items.push({
        key: 'resolve',
        label: t('chatBoard.resolve'),
        onSelect: () => void resolveChat(row.chatId, true).catch(() => {}),
      });
    }
    setMenu({ anchor, title: row.title, items });
  };

  const renderRow = (row: ChatStateRow): React.ReactNode => {
    const isWaiting = row.state === 'waiting';
    const isResolved = row.state === 'resolved';
    const isSelected = activePeekChatId === row.chatId;
    const time = formatRelativeTime(row.lastActiveAt, locale);
    const pr = row.pr ?? null;
    const quickResolve = isWaiting && canResolve(row);
    const reason = isWaiting ? chatWaitReason(row, t) : null;

    return (
      <li key={row.chatId} className="group/thread relative">
        <button
          type="button"
          onClick={() => onOpenChat(row.chatId)}
          onContextMenu={(event) => openMenu(event, row)}
          title={reason ? `${row.title}\n${reason}` : row.title}
          aria-current={isSelected ? 'true' : undefined}
          className={`grid w-full grid-cols-[12px_minmax(0,1fr)] gap-x-2.5 px-2.5 text-left transition-colors focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue ${
            isResolved ? 'py-1.5' : 'py-2'
          } ${
            isSelected
              ? 'bg-neutral-100 shadow-[inset_3px_0_0_var(--brutal-yellow)] dark:bg-zinc-700/80'
              : 'hover:bg-neutral-100/80 dark:hover:bg-zinc-700/60'
          }`}
        >
          <span className="flex h-4 items-center justify-center">
            <ChatStatusMark status={chatStateRowMark(row)} />
          </span>
          <span className="min-w-0">
            <span className="flex h-4 min-w-0 items-center gap-2">
              <span
                className={`min-w-0 flex-1 truncate text-xs ${
                  isResolved
                    ? 'text-neutral-500 dark:text-zinc-400'
                    : isWaiting
                      ? 'font-semibold text-brutal-black dark:text-white'
                      : 'font-medium text-neutral-800 dark:text-zinc-200'
                }`}
              >
                {row.title}
              </span>
              {time && (
                <span
                  className={`shrink-0 font-sans text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500 ${
                    quickResolve ? 'group-hover/thread:invisible' : ''
                  }`}
                >
                  {time}
                </span>
              )}
            </span>
            {!isResolved && (row.projectName || pr) && (
              <span
                className={`mt-0.5 block truncate font-sans text-[10.5px] leading-4 text-neutral-500 dark:text-zinc-400 ${pr ? 'pr-24' : ''}`}
              >
                {row.projectName || '\u00a0'}
              </span>
            )}
          </span>
        </button>
        {pr && !isResolved && (
          <ChatPrStatus
            pr={pr}
            className="absolute bottom-2 right-2.5 font-sans text-[10.5px] leading-4"
          />
        )}
        {quickResolve && (
          <button
            type="button"
            onClick={() => void resolveChat(row.chatId, true).catch(() => {})}
            title={t('chatBoard.resolve')}
            aria-label={t('chatBoard.resolve')}
            className="absolute right-2 top-1.5 flex h-5 w-5 items-center justify-center border border-neutral-300 bg-white text-neutral-500 opacity-0 hover:border-neutral-400 hover:text-brutal-black focus-visible:opacity-100 group-hover/thread:opacity-100 dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:border-zinc-400 dark:hover:text-white"
          >
            <CheckIcon className="h-3 w-3 stroke-2" aria-hidden="true" />
          </button>
        )}
      </li>
    );
  };

  const controls = showControls ? (
    <div className="sticky top-0 z-20 border-b border-neutral-200 bg-white/95 backdrop-blur-xs dark:border-zinc-700 dark:bg-zinc-800/95">
      {stickyHeaderSlot}
      <div className="flex items-center gap-1 px-2 py-1.5">
        <label className="relative flex min-w-0 flex-1 items-center">
          <MagnifyingGlassIcon
            className="pointer-events-none absolute left-2 h-3.5 w-3.5 text-neutral-400 dark:text-zinc-500"
            aria-hidden="true"
          />
          <input
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t('chatList.regentQueue.searchPlaceholder')}
            aria-label={t('chatList.regentQueue.searchPlaceholder')}
            className="h-7 w-full border border-neutral-300 bg-neutral-50 pl-7 pr-6 text-xs text-brutal-black placeholder:text-neutral-400 focus:border-neutral-500 focus:bg-white focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder:text-zinc-500 dark:focus:border-white"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label={t('chatList.regentQueue.clearFilter')}
              className="absolute right-1.5 text-neutral-400 hover:text-brutal-black dark:hover:text-white"
            >
              <XMarkIcon className="h-3 w-3" />
            </button>
          )}
        </label>
        {projects.length > 1 && (
          <button
            type="button"
            onClick={() => setFilterOpen((open) => !open)}
            aria-expanded={filterOpen}
            aria-label={t('chatList.regentQueue.filterToggle')}
            title={t('chatList.regentQueue.filterToggle')}
            className={`flex h-7 w-7 shrink-0 items-center justify-center border transition-colors ${
              projectFilter || filterOpen
                ? 'border-brutal-black bg-brutal-black text-white dark:border-white dark:bg-white dark:text-brutal-black'
                : 'border-neutral-300 bg-white text-neutral-500 hover:border-neutral-400 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:border-white dark:hover:text-white'
            }`}
          >
            <FunnelIcon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}
        {onNewChat && (
          <button
            type="button"
            onClick={onNewChat}
            aria-label={t('chatList.regentQueue.newThread')}
            title={t('chatList.regentQueue.newThread')}
            className="flex h-7 w-7 shrink-0 items-center justify-center border border-neutral-300 bg-white text-neutral-600 transition-colors hover:border-neutral-400 hover:bg-neutral-100 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-white"
          >
            <PlusIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
          </button>
        )}
      </div>
      {filterOpen && projects.length > 1 && (
        <div className="flex flex-wrap gap-1 border-t border-neutral-200 px-2 py-1.5 dark:border-zinc-700">
          <button
            type="button"
            onClick={() => setProjectFilter('')}
            className={`px-1.5 py-0.5 font-sans text-[10px] transition-colors ${
              !projectFilter
                ? 'bg-brutal-black text-white dark:bg-white dark:text-brutal-black font-semibold'
                : 'bg-neutral-100 text-neutral-600 hover:bg-neutral-200 dark:bg-zinc-700 dark:text-zinc-300'
            }`}
          >
            {t('chatList.regentQueue.filterAllProjects')}
          </button>
          {projects.map((project) => (
            <button
              key={project.id}
              type="button"
              onClick={() => setProjectFilter(projectFilter === project.id ? '' : project.id)}
              className={`px-1.5 py-0.5 font-sans text-[10px] transition-colors ${
                projectFilter === project.id
                  ? 'bg-brutal-black text-white dark:bg-white dark:text-brutal-black font-semibold'
                  : 'bg-neutral-100 text-neutral-600 hover:bg-neutral-200 dark:bg-zinc-700 dark:text-zinc-300'
              }`}
            >
              {project.label}
            </button>
          ))}
        </div>
      )}
    </div>
  ) : null;

  if (filteredRows.length === 0) {
    return (
      <div>
        {controls}
        <p className="px-3 py-4 text-xs text-neutral-500 dark:text-neutral-400">
          {isFiltered ? t('chatList.regentQueue.emptySearch') : t('chatBoard.empty')}
        </p>
      </div>
    );
  }

  return (
    <div>
      {controls}
      <div className="px-1 pt-1 pb-2">
        <ul>{visible.map(renderRow)}</ul>
        {!isFiltered && idleCount > IDLE_PREVIEW && (
          <button
            type="button"
            aria-expanded={showAllIdle}
            onClick={() => setShowAllIdle((value) => !value)}
            className="flex w-full items-center gap-1 px-2.5 py-1.5 text-[10px] font-semibold text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
          >
            {showAllIdle
              ? t('chatList.regentQueue.showLess')
              : t('chatList.regentQueue.showMore', { count: hiddenIdle })}
            <ChevronDownIcon
              className={`h-3 w-3 transition-transform ${showAllIdle ? 'rotate-180' : ''}`}
              aria-hidden="true"
            />
          </button>
        )}

        {resolved.length > 0 && (
          <section className="mt-1">
            <button
              type="button"
              aria-expanded={resolvedOpen}
              onClick={() => setResolvedOpen((value) => !value)}
              className="flex w-full items-center justify-between px-2.5 pt-2 pb-1 font-sans text-[10px] font-semibold uppercase tracking-[0.08em] text-neutral-500 hover:text-brutal-black dark:text-zinc-400 dark:hover:text-white"
            >
              <span className="flex items-center gap-1">
                <ChevronRightIcon
                  className={`h-3 w-3 transition-transform ${resolvedOpen ? 'rotate-90' : ''}`}
                  aria-hidden="true"
                />
                {t('chatBoard.groups.resolved')}
              </span>
              <span className="font-mono tabular-nums text-neutral-400 dark:text-zinc-500">
                {resolved.length}
              </span>
            </button>
            {resolvedOpen && <ul>{resolved.map(renderRow)}</ul>}
          </section>
        )}
      </div>

      {menu && (
        <BoardRowMenu
          anchor={menu.anchor}
          title={menu.title}
          items={menu.items}
          onClose={closeMenu}
        />
      )}
    </div>
  );
}
