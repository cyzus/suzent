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
import { useArtifactIndex, type IndexedArtifactItem } from '../../hooks/useArtifactIndex';
import { useChatCoreStore } from '../../hooks/useChatStore';
import { canResolve, chatProjects, type ChatStateRow } from '../../lib/chatStates';
import { formatRelativeTime } from '../../lib/chatUtils';
import { getSandboxServeUrl } from '../../lib/api';
import { openUrl } from '../../lib/desktop';
import { freshPointerPoint } from '../../lib/menuPlacement';
import {
  setRegentConsoleProjectFilter,
  useRegentConsoleNav,
  useRegentPeekChatId,
} from '../../lib/regentReturn';
import { ArtifactCover } from '../artifacts/ArtifactCard';
import { ChatStatusMark } from '../ChatStatusMark';
import { ImageViewer } from '../ImageViewer';
import { BoardRowMenu, type BoardRowMenuItem } from './BoardRowMenu';

const WAITING_PREVIEW = 4;
const RUNNING_PREVIEW = 4;
const IDLE_PREVIEW = 5;

function fileExt(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot > 0
    ? name
        .slice(dot + 1)
        .toUpperCase()
        .slice(0, 4)
    : 'FILE';
}

function cleanSummaryText(text: string | null | undefined): string | null {
  if (!text) return null;
  const cleaned = text
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || null;
}

function artifactServeUrl(item: IndexedArtifactItem, fallbackChatId: string): string {
  return getSandboxServeUrl(item.serve_chat_id || fallbackChatId, item.path, undefined, {
    version: String(item.modified),
  });
}

interface RegentQueueProps {
  onOpenChat: (chatId: string) => void;
  onNewChat?: () => void;
  onOpenArtifacts?: () => void;
  /** Optional header slot rendered inside the sticky top bar when the big 3D hero collapses. */
  stickyHeaderSlot?: React.ReactNode;
}

/**
 * Regent's primary thread board in the left sidebar:
 * waiting threads (with status context & artifact previews),
 * running threads, recent idle threads, and collapsible resolved threads.
 */
export function RegentQueue({
  onOpenChat,
  onNewChat,
  onOpenArtifacts,
  stickyHeaderSlot,
}: RegentQueueProps): React.ReactElement | null {
  const { states } = useChatStates();
  const activePeekChatId = useRegentPeekChatId();
  const { projectFilter } = useRegentConsoleNav();
  const { byChatId } = useArtifactIndex();
  const { chats, pinnedChats } = useChatCoreStore();

  const acpAgentByChatId = useMemo(() => {
    const map = new Map<string, string>();
    for (const chat of [...pinnedChats, ...chats]) {
      if (chat.acpAgentId) map.set(chat.id, chat.acpAgentName || chat.acpAgentId);
    }
    return map;
  }, [chats, pinnedChats]);

  if (!states) return null;
  return (
    <RegentQueueView
      rows={states.chats}
      onOpenChat={onOpenChat}
      onNewChat={onNewChat}
      onOpenArtifacts={onOpenArtifacts}
      activePeekChatId={activePeekChatId}
      artifactsByChatId={byChatId}
      acpAgentByChatId={acpAgentByChatId}
      projectFilter={projectFilter}
      onProjectFilterChange={setRegentConsoleProjectFilter}
      showControls
      showIdle
      stickyHeaderSlot={stickyHeaderSlot}
    />
  );
}

export interface RegentQueueViewProps extends RegentQueueProps {
  rows: ChatStateRow[];
  activePeekChatId?: string | null;
  artifactsByChatId?: Map<string, IndexedArtifactItem[]>;
  acpAgentByChatId?: Map<string, string>;
  projectFilter?: string;
  onProjectFilterChange?: (projectId: string) => void;
  showControls?: boolean;
  showIdle?: boolean;
}

export function RegentQueueView({
  rows,
  onOpenChat,
  onNewChat,
  onOpenArtifacts,
  activePeekChatId = null,
  artifactsByChatId,
  acpAgentByChatId,
  projectFilter: controlledProjectFilter,
  onProjectFilterChange,
  showControls = false,
  showIdle = false,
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
  const [showAllWaiting, setShowAllWaiting] = useState(false);
  const [showAllIdle, setShowAllIdle] = useState(false);
  const [resolvedOpen, setResolvedOpen] = useState(false);
  const [viewingImage, setViewingImage] = useState<string | null>(null);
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

  // An open question or approval blocks the chat outright, so it comes first.
  const blocking = (row: ChatStateRow): number =>
    row.waitingKind === 'question' || row.waitingKind === 'approval' ? 0 : 1;

  const waiting = useMemo(
    () =>
      filteredRows
        .filter((row) => row.state === 'waiting')
        .sort((left, right) => blocking(left) - blocking(right)),
    [filteredRows]
  );
  const running = useMemo(
    () => filteredRows.filter((row) => row.state === 'running'),
    [filteredRows]
  );
  const idle = useMemo(
    () => (showIdle ? filteredRows.filter((row) => row.state === 'idle') : []),
    [filteredRows, showIdle]
  );
  const resolved = useMemo(
    () => (showIdle ? filteredRows.filter((row) => row.state === 'resolved') : []),
    [filteredRows, showIdle]
  );

  const visibleWaiting = showAllWaiting || isFiltered ? waiting : waiting.slice(0, WAITING_PREVIEW);
  const visibleRunning = isFiltered ? running : running.slice(0, RUNNING_PREVIEW);
  const visibleIdle = showAllIdle || isFiltered ? idle : idle.slice(0, IDLE_PREVIEW);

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

  const renderArtifactsStrip = (
    row: ChatStateRow,
    items: IndexedArtifactItem[],
    maxCount = 2
  ): React.ReactNode => {
    const previewItems = items.slice(0, maxCount);
    if (previewItems.length === 0) return null;
    return (
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {previewItems.map((item) => {
          const isImage = item.kind === 'image';
          const src = artifactServeUrl(item, row.chatId);
          if (isImage) {
            return (
              <button
                key={item.path}
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  setViewingImage(src);
                }}
                title={item.name}
                className="group/thumb relative h-14 w-[108px] shrink-0 overflow-hidden border border-neutral-300 bg-neutral-100 text-left transition-colors hover:border-neutral-400 dark:border-zinc-600 dark:bg-zinc-900 dark:hover:border-white"
              >
                <ArtifactCover kind="image" name={item.name} src={src} />
                <span className="absolute inset-x-0 bottom-0 truncate bg-black/65 px-1 py-0.5 font-mono text-[8px] text-white">
                  {item.name}
                </span>
              </button>
            );
          }
          return (
            <button
              key={item.path}
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                if (onOpenArtifacts) onOpenArtifacts();
                else onOpenChat(row.chatId);
              }}
              title={item.name}
              className="flex h-14 w-[108px] shrink-0 flex-col justify-between border border-neutral-300 bg-white px-1.5 py-1 text-left transition-colors hover:border-neutral-400 dark:border-zinc-600 dark:bg-zinc-900 dark:hover:border-white"
            >
              <span className="truncate text-[9px] font-semibold text-neutral-800 dark:text-neutral-100">
                {item.name}
              </span>
              <span className="space-y-1" aria-hidden="true">
                <span className="block h-[2px] w-11/12 bg-neutral-200 dark:bg-zinc-700" />
                <span className="block h-[2px] w-8/12 bg-neutral-200 dark:bg-zinc-700" />
              </span>
              <span className="font-mono text-[8px] uppercase text-neutral-400 dark:text-zinc-500">
                {fileExt(item.name)}
              </span>
            </button>
          );
        })}
      </div>
    );
  };

  const renderRow = (row: ChatStateRow, compact: boolean): React.ReactNode => {
    const isWaiting = row.state === 'waiting';
    const isRunning = row.state === 'running';
    const isResolved = row.state === 'resolved';
    const isSelected = activePeekChatId === row.chatId;
    const reason = cleanSummaryText(
      isWaiting
        ? (row.waitingReason ??
            (row.waitingKind && row.waitingKind !== 'reply'
              ? t(`chatBoard.reason.${row.waitingKind}`)
              : null) ??
            row.summary ??
            (row.waitingKind ? t(`chatBoard.reason.${row.waitingKind}`) : null))
        : row.summary
    );
    const time = formatRelativeTime(row.lastActiveAt, locale);

    // Low-attention archive: ultra-compact single-line rows (no vertical spine or summary)
    if (isResolved) {
      return (
        <li key={row.chatId} className="group/thread relative">
          <button
            type="button"
            onClick={() => onOpenChat(row.chatId)}
            onContextMenu={(event) => openMenu(event, row)}
            title={row.title}
            aria-current={isSelected ? 'true' : undefined}
            className={`flex w-full items-center gap-2 px-2 py-1.5 text-left transition-colors focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue ${
              isSelected
                ? 'bg-neutral-100 shadow-[inset_3px_0_0_var(--brutal-yellow)] dark:bg-zinc-700/80'
                : 'hover:bg-neutral-100/80 dark:hover:bg-zinc-700/60'
            }`}
          >
            <span
              aria-hidden="true"
              className="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full bg-neutral-300 text-white dark:bg-zinc-600 dark:text-zinc-900"
            >
              <CheckIcon className="h-2.5 w-2.5 stroke-[2.5]" />
            </span>
            <span className="min-w-0 flex-1 truncate text-[11.5px] text-neutral-600 dark:text-zinc-300">
              {row.title}
            </span>
            {time && (
              <span className="shrink-0 font-sans text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
                {time}
              </span>
            )}
          </button>
        </li>
      );
    }

    const totalTasks = row.openTasks + row.doneTasks;
    const acpName = row.acpAgentId ?? acpAgentByChatId?.get(row.chatId) ?? null;
    const chatArtifacts = artifactsByChatId?.get(row.chatId) ?? [];
    const pr = row.pr ?? null;
    const prUpper = pr?.state?.toUpperCase();

    return (
      <li key={row.chatId} className="group/thread relative">
        <div
          role="button"
          tabIndex={0}
          onClick={() => onOpenChat(row.chatId)}
          onKeyDown={(event) => {
            if (event.target !== event.currentTarget) return;
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              onOpenChat(row.chatId);
            }
          }}
          onContextMenu={(event) => openMenu(event, row)}
          aria-current={isSelected ? 'true' : undefined}
          className={`grid w-full cursor-pointer grid-cols-[12px_minmax(0,1fr)] gap-x-2.5 px-2.5 py-2.5 text-left transition-colors focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue ${
            isSelected
              ? 'bg-neutral-100 shadow-[inset_3px_0_0_var(--brutal-yellow)] dark:bg-zinc-700/80'
              : 'hover:bg-neutral-100/80 dark:hover:bg-zinc-700/60'
          }`}
        >
          {/* Left status anchor aligned to the title baseline */}
          <span className="flex justify-center pt-1">
            {isWaiting || isRunning ? (
              <ChatStatusMark status={isRunning ? 'running' : (row.waitingKind ?? 'reply')} />
            ) : (
              <span
                aria-hidden="true"
                className={`inline-block h-2 w-2 shrink-0 ${
                  isResolved
                    ? 'bg-brutal-green border border-brutal-black'
                    : 'border border-neutral-300 dark:border-zinc-600'
                }`}
              />
            )}
          </span>

          {/* Thread content stack */}
          <span className="min-w-0">
            {/* L1: Title + ACP badge + relative time */}
            <span className="flex items-baseline gap-1.5 min-w-0">
              <span
                title={row.title}
                className="min-w-0 flex-1 truncate text-xs font-semibold text-brutal-black dark:text-white"
              >
                {row.title}
              </span>
              {acpName && (
                <span className="shrink-0 border border-neutral-300 bg-neutral-100 px-1 font-mono text-[8.5px] font-bold uppercase text-neutral-600 dark:border-zinc-600 dark:bg-zinc-700 dark:text-zinc-200">
                  ACP
                </span>
              )}
              {time && (
                <span className="shrink-0 font-sans text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
                  {time}
                </span>
              )}
            </span>

            {/* L2: Waiting reason or progress summary */}
            {reason && (
              <span
                title={reason}
                className={`mt-0.5 block text-[11px] leading-snug ${
                  compact ? 'line-clamp-1' : 'line-clamp-2'
                } ${
                  isWaiting
                    ? 'text-neutral-700 dark:text-neutral-200'
                    : 'text-neutral-500 dark:text-neutral-400'
                }`}
              >
                {reason}
              </span>
            )}

            {/* L3: PR / Task progress / Project / Artifact count */}
            <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 font-sans text-[10px] text-neutral-500 dark:text-zinc-400">
              {pr && (
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    if (pr.url) void openUrl(pr.url);
                  }}
                  title={pr.title || `#${pr.number}`}
                  className={`font-mono font-semibold hover:underline ${
                    prUpper === 'MERGED'
                      ? 'text-purple-700 dark:text-purple-400'
                      : prUpper === 'OPEN'
                        ? 'text-emerald-700 dark:text-emerald-400'
                        : 'text-neutral-400 dark:text-zinc-500'
                  }`}
                >
                  #{pr.number}
                </button>
              )}
              {totalTasks > 0 && (
                <span className="bg-neutral-100 px-1 font-mono text-[9.5px] tabular-nums text-neutral-700 dark:bg-zinc-700/80 dark:text-zinc-200">
                  {row.blockedTaskId
                    ? `#${row.blockedTaskId}`
                    : t('chatList.regentQueue.tasksProgress', {
                        done: row.doneTasks,
                        total: totalTasks,
                      })}
                </span>
              )}
              {row.projectName && <span className="truncate">{row.projectName}</span>}
              {!isWaiting && !isRunning && chatArtifacts.length > 0 && (
                <span className="tabular-nums text-neutral-400 dark:text-zinc-500">
                  {t('chatList.regentQueue.artifactsCount', { count: chatArtifacts.length })}
                </span>
              )}
            </span>

            {/* L4: Artifact thumbnail previews (up to 2 on waiting/running, 1 lightweight preview on idle) */}
            {chatArtifacts.length > 0 &&
              (isWaiting || isRunning
                ? renderArtifactsStrip(row, chatArtifacts, 2)
                : renderArtifactsStrip(row, chatArtifacts, 1))}
          </span>
        </div>

        {/* Subtle hover quick-resolve for waiting rows */}
        {isWaiting && canResolve(row) && (
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              void resolveChat(row.chatId, true).catch(() => {});
            }}
            title={t('chatBoard.resolve')}
            aria-label={t('chatBoard.resolve')}
            className="absolute right-1.5 bottom-1.5 hidden h-5 w-5 items-center justify-center border border-neutral-300 bg-white text-neutral-500 hover:border-neutral-400 hover:text-brutal-black group-hover/thread:inline-flex dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:border-white dark:hover:text-white"
          >
            <CheckIcon className="h-3 w-3 stroke-2" aria-hidden="true" />
          </button>
        )}
      </li>
    );
  };

  const heading = (label: string, count: number): React.ReactNode => (
    <h2 className="flex items-center justify-between px-2.5 pt-2.5 pb-1 font-sans text-[10px] font-semibold uppercase tracking-[0.08em] text-neutral-500 dark:text-zinc-400">
      <span>{label}</span>
      <span className="font-mono tabular-nums text-neutral-400 dark:text-zinc-500">{count}</span>
    </h2>
  );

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

  const hasAny = waiting.length > 0 || running.length > 0 || idle.length > 0 || resolved.length > 0;

  if (!hasAny) {
    return (
      <div>
        {controls}
        <p className="px-3 py-4 text-xs text-neutral-500 dark:text-neutral-400">
          {isFiltered ? t('chatList.regentQueue.emptySearch') : t('chatBoard.allClear')}
        </p>
      </div>
    );
  }

  return (
    <div>
      {controls}
      <div className="px-1 pb-2">
        {waiting.length > 0 && (
          <section>
            {heading(t('chatBoard.groups.waiting'), waiting.length)}
            <ul className="divide-y divide-neutral-200/70 dark:divide-zinc-700/60">
              {visibleWaiting.map((row) => renderRow(row, false))}
            </ul>
            {!isFiltered && waiting.length > WAITING_PREVIEW && (
              <button
                type="button"
                aria-expanded={showAllWaiting}
                onClick={() => setShowAllWaiting((value) => !value)}
                className="flex w-full items-center gap-1 px-2.5 py-1.5 text-[10px] font-semibold text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
              >
                {showAllWaiting
                  ? t('chatList.regentQueue.showLess')
                  : t('chatList.regentQueue.showMore', {
                      count: waiting.length - WAITING_PREVIEW,
                    })}
                <ChevronDownIcon
                  className={`h-3 w-3 transition-transform ${showAllWaiting ? 'rotate-180' : ''}`}
                  aria-hidden="true"
                />
              </button>
            )}
          </section>
        )}

        {running.length > 0 && (
          <section>
            {heading(t('chatBoard.groups.running'), running.length)}
            <ul className="divide-y divide-neutral-200/70 dark:divide-zinc-700/60">
              {visibleRunning.map((row) => renderRow(row, true))}
            </ul>
          </section>
        )}

        {idle.length > 0 && (
          <section>
            {heading(t('chatBoard.groups.idle'), idle.length)}
            <ul className="divide-y divide-neutral-200/70 dark:divide-zinc-700/60">
              {visibleIdle.map((row) => renderRow(row, true))}
            </ul>
            {!isFiltered && idle.length > IDLE_PREVIEW && (
              <button
                type="button"
                aria-expanded={showAllIdle}
                onClick={() => setShowAllIdle((value) => !value)}
                className="flex w-full items-center gap-1 px-2.5 py-1.5 text-[10px] font-semibold text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
              >
                {showAllIdle
                  ? t('chatList.regentQueue.showLess')
                  : t('chatList.regentQueue.showMore', {
                      count: idle.length - IDLE_PREVIEW,
                    })}
                <ChevronDownIcon
                  className={`h-3 w-3 transition-transform ${showAllIdle ? 'rotate-180' : ''}`}
                  aria-hidden="true"
                />
              </button>
            )}
          </section>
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
            {resolvedOpen && <ul>{resolved.map((row) => renderRow(row, true))}</ul>}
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

      <ImageViewer
        src={viewingImage}
        images={viewingImage ? [viewingImage] : []}
        onNavigate={setViewingImage}
        onClose={() => setViewingImage(null)}
      />
    </div>
  );
}
