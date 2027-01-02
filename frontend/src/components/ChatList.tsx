import { ChatStatusMark } from './ChatStatusMark';
import {
  buildChatDisplayGroups,
  clearChatUnread,
  collectCollapsedProjectRows,
  collectSubagentDescendantIds,
  getChatAncestorIds,
  getCollapsedTreeStatus,
  pickHigherChatStatus,
  resolveChatTreeParents,
  selectCascadeDeleteTargets,
  INBOUND_PROJECT_SLUG,
  sortProjectsByName,
  useChatsNeedingInput,
  type ActiveChatStatus,
  type ChatTreeRow,
} from '../lib/sidebarChatStatus';
import { subscribeToBusPayloads, useEventBus } from '../hooks/useEventBus';
import { useChatStates } from '../hooks/useChatStates';
import { resourcePaths } from '../lib/resourceAPI.generated';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ChatBubbleLeftRightIcon,
  CheckIcon,
  MagnifyingGlassIcon,
  ChevronRightIcon,
  CircleStackIcon,
  EllipsisVerticalIcon,
  FolderIcon,
  FolderOpenIcon,
  InboxStackIcon,
  UserGroupIcon,
  PencilSquareIcon,
  PlusIcon,
  PuzzlePieceIcon,
  RectangleStackIcon,
  SparklesIcon,
} from '@heroicons/react/24/outline';
import { buildAdoptChatSnapshot, useChatStore } from '../hooks/useChatStore';
import { useProjects } from '../hooks/useProjects';
import type { ChatKindCounts, ChatSummary, DiscoveredExternalSession, Project } from '../types/api';
import { RobotAvatar } from './chat/RobotAvatar';
import { FocalAgentCardView } from './FocalAgentCard';
import { BrutalSegmentedTabs, type BrutalSegmentedTab } from './BrutalSegmentedTabs';
import { RegentQueue } from './sidebar/RegentQueue';
import { refreshFocalStatus, useFocalStatus } from '../hooks/useFocalStatus';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import {
  markOpenedFromRegent,
  openBesideRegent,
  setRegentLeftMode,
  useRegentConsoleNav,
} from '../lib/regentReturn';
import { useI18n } from '../i18n';
import { useCirclesUnread } from './circles/CirclesProvider';
import {
  getApiBase,
  markChatRead,
  fetchMailboxUnread,
  MAILBOX_UNREAD_EVENT,
  discoverAcpSessions,
  adoptAcpSession,
} from '../lib/api';
import { AcpAgentIcon } from './AcpAgentIcon';
import { formatAcpAgentName } from './chat/AssistantMessage';
import { detectDesktopPlatform } from '../lib/titleBarPlatform';
import {
  applySelection,
  isDeleteShortcut,
  isSelectAllShortcut,
  selectionIntent,
  type SelectionIntent,
  type SelectionState,
} from '../lib/chatSelection';
import { ChatRowMenu, type View as ChatRowMenuView } from './ChatRowMenu';
import { ProjectRowMenu } from './ProjectRowMenu';
import { freshPointerPoint } from '../lib/menuPlacement';
import { ProjectSettingsDialog, SYSTEM_PROJECT_SLUGS } from './ProjectSettingsDialog';
import { BrutalDialog } from './BrutalDialog';
import { isImeComposing } from '../lib/ime';
import { pollWhileVisible } from '../lib/visiblePolling';
import { SidebarRenameInput } from './sidebar/SidebarRenameInput';
import { CountBadge } from './CountBadge';
import { ChatSourceIcon } from './sidebar/ChatSourceIcon';
import {
  chatSourceKindLabel,
  chatSourceName,
  groupBySource,
  type ChatSourceGroup,
} from '../lib/chatSources';

const ALL_PROJECTS_FILTER = '__all__';
// Long enough for the backend to finish its start-up work first.
const PROJECT_PREFETCH_DELAY_MS = 3_000;
const PROJECT_PREFETCH_LIMIT = 30;
const ORGANIZATION_STORAGE_KEY = 'suzent-chat-organization';
const EMPTY_SELECTION: SelectionState = { selected: new Set(), anchor: null };
type ChatKind = 'you' | 'subagent' | 'scheduled';
type ChatOrganization = 'projects' | 'agents' | 'list';

const MoreActionsIcon = (): React.ReactElement => (
  <EllipsisVerticalIcon className="h-4 w-4 stroke-[2.5]" />
);

function SidebarRowSkeleton({ compact = false }: { compact?: boolean }): React.ReactElement {
  return (
    <div
      className={`${compact ? 'min-h-11 px-3.5 py-2' : 'min-h-[58px] px-3.5 py-3'} border-b border-neutral-200 dark:border-zinc-700`}
    >
      <div className="flex animate-pulse items-center justify-between gap-4">
        <div className="h-3 w-3/5 bg-neutral-200 dark:bg-zinc-700" />
        <div className="h-2 w-9 bg-neutral-200 dark:bg-zinc-700" />
      </div>
      <div className="mt-2 flex animate-pulse items-center gap-2">
        <div className="h-2 w-14 bg-neutral-200 dark:bg-zinc-700" />
        <div className="h-2 w-24 bg-neutral-100 dark:bg-zinc-700/70" />
      </div>
    </div>
  );
}

export type SidebarView = 'chat' | 'mailbox' | 'circles' | 'memory' | 'skills' | 'artifacts';

interface ChatListProps {
  mobile?: boolean;
  onOpenChat?: () => void;
  onOpenAutomation?: () => void;
  /** The main area's current view, so its sidebar entry reads as selected. */
  activeView?: string;
  chatVisible?: boolean;
  onOpenView?: (view: Exclude<SidebarView, 'chat'>) => void;
  /** Search opens from the row under Regent, or its keyboard shortcut. */
  searchOpen?: boolean;
  onSearchOpenChange?: (open: boolean) => void;
}

/** Search and new chat, as icons in the sidebar's logo row. */
const ARCHIVED_PAGE_SIZE = 50;

/** One row of the sidebar's top-level navigation (scheduled tasks, memory, skills). */
function sidebarNavRowClass(selected: boolean): string {
  return `w-full flex items-center gap-2 px-2 py-1.5 text-left text-xs transition-colors ${selected ? 'bg-neutral-200/70 font-semibold text-brutal-black dark:bg-zinc-700 dark:text-white' : 'text-neutral-600 hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-300 dark:hover:bg-zinc-700 dark:hover:text-white'}`;
}

const MAILBOX_UNREAD_POLL_MS = 15_000;
export const EXTERNAL_SESSIONS_REFRESH_TTL_MS = 30_000;

export function shouldRefreshExternalSessions(
  lastRefreshedAt: number,
  now = Date.now(),
  force = false,
  ttlMs = EXTERNAL_SESSIONS_REFRESH_TTL_MS
): boolean {
  if (force || lastRefreshedAt <= 0) return true;
  return now - lastRefreshedAt >= ttlMs;
}

interface ChatRowItemProps {
  chat: ChatSummary;
  chatKind: ChatKind;
  showProject: boolean;
  nested: boolean;
  compact: boolean;
  isActive: boolean;
  isSelected: boolean;
  isUnreadRow: boolean;
  unread: number;
  isLocated: boolean;
  isRenaming: boolean;
  menuOpen: boolean;
  hasSearchQuery: boolean;
  status: ActiveChatStatus | null;
  isRunning: boolean;
  parentTitle: string | null;
  hasChildren: boolean;
  descendantCount: number;
  childrenExpanded: boolean;
  hasForkDescendant: boolean;
  depth: number;
  visualDepth: number;
  relation: ChatTreeRow['relation'] | null;
  clamped: boolean;
  isLastSibling: boolean;
  ancestorHasNextMask: string;
  isLastRowInGroup: boolean;
  formattedDate: string;
  platformDisplayLabel: string | null;
  onMouseEnterChat: (chatId: string, running: boolean) => void;
  onMouseLeaveChat: () => void;
  onClickChat: (chat: ChatSummary, e: React.MouseEvent<HTMLDivElement>) => void;
  onContextMenuChat: (chatId: string, e: React.MouseEvent<HTMLDivElement>) => void;
  onOpenRowMenu: (chatId: string, e: React.MouseEvent<HTMLButtonElement>) => void;
  onToggleTreeParent: (chatId: string, expanded: boolean) => void;
  onRenameSave: (chatId: string, name: string) => void;
  onRenameCancel: () => void;
}

const ChatRowItem: React.FC<ChatRowItemProps> = React.memo(
  ({
    chat,
    chatKind,
    showProject,
    nested,
    compact,
    isActive,
    isSelected,
    isUnreadRow,
    unread,
    isLocated,
    isRenaming,
    menuOpen,
    hasSearchQuery,
    status,
    isRunning,
    parentTitle,
    hasChildren,
    descendantCount,
    childrenExpanded,
    hasForkDescendant,
    depth,
    visualDepth,
    relation,
    clamped,
    isLastSibling,
    ancestorHasNextMask,
    isLastRowInGroup,
    formattedDate,
    platformDisplayLabel,
    onMouseEnterChat,
    onMouseLeaveChat,
    onClickChat,
    onContextMenuChat,
    onOpenRowMenu,
    onToggleTreeParent,
    onRenameSave,
    onRenameCancel,
  }) => {
    const { t } = useI18n();
    const isAttached = depth > 0;
    const isSubagentChild = isAttached && relation === 'subagent';
    const rowSurface = isAttached
      ? isSelected
        ? 'bg-blue-50 dark:bg-blue-950/40 shadow-[inset_2px_0_0_#2563eb] dark:shadow-[inset_2px_0_0_#60a5fa]'
        : isActive
          ? 'bg-neutral-200/70 dark:bg-zinc-700'
          : 'hover:bg-neutral-100/80 dark:hover:bg-zinc-700/60'
      : isSelected
        ? 'bg-blue-50 border-blue-200 dark:bg-blue-950/40 dark:border-blue-900 shadow-[inset_3px_0_0_#2563eb] dark:shadow-[inset_3px_0_0_#60a5fa]'
        : isActive
          ? 'bg-neutral-200/70 dark:bg-zinc-700 border-neutral-300 dark:border-zinc-600'
          : chat.heartbeatEnabled
            ? 'bg-yellow-50 border-neutral-200 dark:bg-zinc-800 dark:border-zinc-700 shadow-[inset_4px_0_0_var(--brutal-yellow)] hover:bg-yellow-100/70 dark:hover:bg-zinc-700/80'
            : chatKind === 'scheduled'
              ? 'border-neutral-200 dark:border-zinc-700 hover:bg-neutral-50 dark:hover:bg-zinc-700/80'
              : isUnreadRow
                ? 'bg-white border-neutral-200 dark:bg-zinc-800 dark:border-zinc-700 shadow-[inset_4px_0_0_#171717] dark:shadow-[inset_4px_0_0_#f5f5f5] hover:bg-neutral-50 dark:hover:bg-zinc-700/80'
                : 'border-neutral-200 dark:border-zinc-700 hover:bg-neutral-50 dark:hover:bg-zinc-700/80 hover:border-neutral-300 dark:hover:border-zinc-600';
    const acpAgent =
      chat.acpAgentName ||
      (chat as { acp_agent_name?: string }).acp_agent_name ||
      chat.acpAgentId ||
      (chat as { acp_agent_id?: string }).acp_agent_id;
    const metaParts = isAttached
      ? []
      : [
          showProject ? chat.projectName : null,
          chatKind === 'subagent' && parentTitle
            ? t('chatList.labels.subagentOf', { name: parentTitle })
            : chatKind !== 'subagent' && chat.forkedFromChatId && parentTitle
              ? t('chatList.labels.branchOf', { name: parentTitle })
              : null,
        ].filter(Boolean);
    const toggleLabel = hasForkDescendant
      ? t('chatList.labels.nestedCount', { count: descendantCount })
      : t('chatList.labels.subagentsCount', { count: descendantCount });
    const subagentToggle =
      !compact && hasChildren && !hasSearchQuery ? (
        <button
          type="button"
          aria-expanded={childrenExpanded}
          aria-label={toggleLabel}
          title={toggleLabel}
          onClick={(event) => {
            event.stopPropagation();
            onToggleTreeParent(chat.id, childrenExpanded);
          }}
          className={`inline-flex shrink-0 items-center gap-0.5 rounded px-1 py-0.5 -my-0.5 text-[10px] font-medium tabular-nums transition-colors ${
            childrenExpanded
              ? 'bg-neutral-200/80 text-neutral-700 dark:bg-zinc-600/80 dark:text-neutral-100'
              : 'text-neutral-400 hover:bg-neutral-200/70 hover:text-neutral-700 dark:text-neutral-500 dark:hover:bg-zinc-700 dark:hover:text-neutral-200'
          }`}
        >
          <svg
            className="h-2.5 w-2.5 shrink-0 opacity-80"
            viewBox="0 0 16 16"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M4 3v6a2 2 0 0 0 2 2h6" />
            <path d="M9.5 8.5 12 11l-2.5 2.5" />
          </svg>
          <span>{descendantCount}</span>
          <ChevronRightIcon
            className={`h-2.5 w-2.5 transition-transform ${childrenExpanded ? 'rotate-90' : ''}`}
            aria-hidden="true"
          />
        </button>
      ) : null;
    const trailing = (
      <span className="relative flex h-5 shrink-0 items-center justify-end gap-1.5 min-w-6">
        <span
          className={`flex items-center justify-end gap-1.5 transition-opacity ${menuOpen ? 'opacity-0' : 'group-hover:opacity-0 group-focus-within:opacity-0'}`}
        >
          {status ? (
            <span className="flex h-5 w-6 items-center justify-center">
              <ChatStatusMark status={status} />
            </span>
          ) : (
            <span
              className={`text-[10px] font-medium uppercase tabular-nums ${isActive ? 'text-neutral-600 dark:text-neutral-300' : 'text-neutral-400 dark:text-neutral-500'}`}
            >
              {formattedDate}
            </span>
          )}
        </span>
        <button
          type="button"
          aria-label={t('chatList.menu.title')}
          title={t('chatList.menu.title')}
          onClick={(e) => onOpenRowMenu(chat.id, e)}
          onContextMenu={(e) => {
            if (isRenaming) return;
            e.preventDefault();
            onOpenRowMenu(chat.id, e);
          }}
          className={`absolute right-0 top-1/2 -translate-y-1/2 flex h-5 w-6 items-center justify-center transition-opacity text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white hover:bg-neutral-200 dark:hover:bg-zinc-600 ${
            menuOpen
              ? 'opacity-100 bg-neutral-200 dark:bg-zinc-600 text-brutal-black dark:text-white'
              : 'opacity-0 group-hover:opacity-100 focus:opacity-100'
          }`}
        >
          <MoreActionsIcon />
        </button>
      </span>
    );
    const kindIcon = chat.heartbeatEnabled ? (
      <span
        title={t('chatWindow.heartbeatEnabled')}
        className="shrink-0 text-neutral-400 dark:text-neutral-500"
      >
        <svg
          className="h-3.5 w-3.5"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
        </svg>
      </span>
    ) : chat.forkedFromChatId ? (
      <span
        title={parentTitle ? t('chatList.labels.branchOf', { name: parentTitle }) : undefined}
        className="shrink-0 text-neutral-400 dark:text-neutral-500"
      >
        <svg
          className="h-3.5 w-3.5"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <circle cx="6" cy="5" r="2" />
          <circle cx="18" cy="5" r="2" />
          <circle cx="12" cy="19" r="2" />
          <path d="M6 7v1a4 4 0 0 0 4 4h4a4 4 0 0 0 4-4V7M12 12v5" />
        </svg>
      </span>
    ) : acpAgent ? (
      <span
        title={`External · ${acpAgent}`}
        className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center text-neutral-500 dark:text-neutral-400"
      >
        <AcpAgentIcon
          id={chat.acpAgentId || acpAgent}
          className={isSubagentChild ? 'h-3 w-3 shrink-0' : 'h-3.5 w-3.5 shrink-0'}
        />
      </span>
    ) : chat.source ? (
      // Under Inbound each source has its own header, so its rows skip the icon.
      nested && chat.projectSlug === INBOUND_PROJECT_SLUG ? null : (
        <span
          title={[chatSourceName(chat.source, t), chatSourceKindLabel(chat.source, t)]
            .filter(Boolean)
            .join(' · ')}
          className="shrink-0 text-neutral-400 dark:text-neutral-500"
        >
          <ChatSourceIcon source={chat.source} />
        </span>
      )
    ) : chat.platform && chatKind !== 'subagent' && chatKind !== 'scheduled' ? (
      <span
        title={platformDisplayLabel ?? undefined}
        className="shrink-0 text-neutral-400 dark:text-neutral-500"
      >
        <ChatBubbleLeftRightIcon className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    ) : null;
    const hangKindIcon = kindIcon !== null && nested && !isAttached;
    const renameInput = isRenaming ? (
      <SidebarRenameInput
        saveLabel={t('chatList.rename.confirm')}
        cancelLabel={t('chatList.rename.cancel')}
        initialValue={chat.title || ''}
        ariaLabel={t('chatList.rename.placeholder')}
        placeholder={t('chatList.rename.placeholder')}
        onSave={(name) => onRenameSave(chat.id, name)}
        onCancel={onRenameCancel}
        className="-ml-1.5"
      />
    ) : null;
    const rowContent = compact ? (
      <div className="flex min-w-0 items-center gap-2">
        {isRenaming ? (
          renameInput
        ) : (
          <h3
            title={chat.title || t('chatList.untitled')}
            className={`min-w-0 flex-1 truncate text-[11px] leading-5 ${unread > 0 ? 'font-extrabold text-neutral-950 dark:text-white' : 'font-medium text-neutral-700 dark:text-neutral-200'}`}
          >
            {chat.title || t('chatList.untitled')}
          </h3>
        )}
        {chat.projectName && (
          <span
            title={chat.projectName}
            className="max-w-18 truncate text-[9px] font-medium text-neutral-400 dark:text-neutral-500"
          >
            {chat.projectName}
          </span>
        )}
        {!isRenaming && trailing}
      </div>
    ) : (
      <div className="min-w-0 space-y-0.5">
        <div className={`flex items-center gap-1.5 ${hangKindIcon ? '' : 'overflow-hidden'}`}>
          {kindIcon &&
            (hangKindIcon ? <span className="-ml-5 flex shrink-0">{kindIcon}</span> : kindIcon)}
          {isRenaming ? (
            renameInput
          ) : (
            <h3
              title={
                clamped && parentTitle
                  ? `${chat.title || t('chatList.untitled')} · ${parentTitle}`
                  : chat.title || t('chatList.untitled')
              }
              className={`${isSubagentChild ? 'text-[11px]' : 'text-xs'} leading-snug truncate flex-1 min-w-0 transition-colors ${isUnreadRow ? 'font-extrabold' : 'font-medium'} ${isActive ? 'text-brutal-black dark:text-white' : isUnreadRow ? 'text-neutral-950 dark:text-white' : isSubagentChild ? 'text-neutral-500 dark:text-neutral-400 group-hover:text-brutal-black dark:group-hover:text-white' : 'text-neutral-700 dark:text-neutral-200 group-hover:text-brutal-black dark:group-hover:text-white'}`}
            >
              {clamped && (
                <span className="mr-1 inline-block rounded-[2px] border border-neutral-300 px-1 text-[9px] font-bold leading-tight text-neutral-500 dark:border-zinc-600 dark:text-neutral-400">
                  L{depth + 1}
                </span>
              )}
              {chat.title || t('chatList.untitled')}
            </h3>
          )}
          {!isRenaming && subagentToggle}
          {!isRenaming && trailing}
        </div>
        {metaParts.length > 0 && (
          <div className="flex items-center gap-1.5 overflow-hidden text-[10px] text-neutral-500 dark:text-neutral-400">
            <span className="truncate">{metaParts.join(' · ')}</span>
          </div>
        )}
      </div>
    );

    const guideCount = Math.max(0, visualDepth - 1);
    return (
      <div
        data-chat-row={compact ? undefined : chat.id}
        onMouseEnter={() => onMouseEnterChat(chat.id, isRunning)}
        onMouseLeave={onMouseLeaveChat}
        onClick={(e) => onClickChat(chat, e)}
        onMouseDown={(e) => {
          if (e.shiftKey) e.preventDefault();
        }}
        onContextMenu={(e) => onContextMenuChat(chat.id, e)}
        style={
          !compact && visualDepth > 0
            ? { paddingLeft: `${(nested ? 28 : 14) + visualDepth * 12}px` }
            : undefined
        }
        className={`group relative transition-colors ${
          compact
            ? 'min-h-9 px-2.5 py-2 rounded-xs'
            : isAttached
              ? nested
                ? 'py-1.5 rounded-xs pr-2'
                : isLastRowInGroup
                  ? 'py-1.5 pr-3.5 border-b last:border-b-0'
                  : 'py-1.5 pr-3.5'
              : nested
                ? 'py-2 rounded-xs border-transparent pl-7 pr-2'
                : childrenExpanded && hasChildren && !hasSearchQuery
                  ? 'py-2 px-3.5'
                  : 'py-2 px-3.5 border-b last:border-b-0'
        }
          ${isRenaming ? 'cursor-default' : 'cursor-pointer'}
          ${rowSurface} ${isLocated ? 'chat-row-located' : ''}`}
      >
        {!compact && visualDepth > 0 && (
          <>
            {Array.from({ length: guideCount }, (_, level) =>
              ancestorHasNextMask[level] === '1' ? (
                <span
                  key={`guide-${level}`}
                  aria-hidden="true"
                  style={{ left: `${(nested ? 28 : 14) + level * 12}px` }}
                  className="pointer-events-none absolute top-0 bottom-0 w-px bg-neutral-300 dark:bg-zinc-600"
                />
              ) : null
            )}
            <span
              aria-hidden="true"
              style={{ left: `${(nested ? 28 : 14) + (visualDepth - 1) * 12}px` }}
              className="pointer-events-none absolute top-0 bottom-0 w-2"
            >
              {isLastSibling ? (
                <span className="absolute left-0 top-0 h-1/2 w-2 rounded-bl-[2px] border-b border-l border-neutral-300 dark:border-zinc-600" />
              ) : (
                <>
                  <span className="absolute left-0 top-0 bottom-0 w-px bg-neutral-300 dark:bg-zinc-600" />
                  <span className="absolute left-0 top-1/2 h-px w-2 bg-neutral-300 dark:bg-zinc-600" />
                </>
              )}
            </span>
          </>
        )}
        {rowContent}
      </div>
    );
  }
);

interface ExternalSessionRowItemProps {
  ext: DiscoveredExternalSession;
  targetProjectId?: string | null;
  nested: boolean;
  busy: boolean;
  formattedDate: string;
  onAdopt: (ext: DiscoveredExternalSession, targetProjectId?: string | null) => void;
}

const ExternalSessionRowItem: React.FC<ExternalSessionRowItemProps> = React.memo(
  ({ ext, targetProjectId, nested, busy, formattedDate, onAdopt }) => {
    const folder = ext.cwd
      ? ext.cwd
          .replace(/[\\/]+$/, '')
          .split(/[\\/]/)
          .pop() || ext.cwd
      : '';
    return (
      <button
        type="button"
        disabled={busy}
        onClick={() => onAdopt(ext, targetProjectId)}
        title={`${formatAcpAgentName(ext.agent_id)} · ${ext.title}${ext.cwd ? `\n${ext.cwd}` : ''}`}
        className={`group relative w-full text-left transition-colors hover:bg-neutral-100 dark:hover:bg-zinc-700/80 disabled:opacity-50 ${
          nested
            ? 'pl-7 pr-2 py-2 rounded-xs border-transparent'
            : 'px-3.5 py-2 border-b border-neutral-200 dark:border-zinc-700 last:border-b-0'
        }`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          <span
            className={`${nested ? '-ml-5 ' : ''}inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center text-neutral-400 dark:text-neutral-500`}
          >
            <AcpAgentIcon id={ext.agent_id} className="h-3.5 w-3.5 shrink-0" />
          </span>
          <span className="min-w-0 flex-1 truncate text-xs leading-snug font-medium text-neutral-700 dark:text-neutral-200 group-hover:text-brutal-black dark:group-hover:text-white">
            {ext.title}
          </span>
          {!targetProjectId && folder && (
            <span className="max-w-18 truncate text-[9px] font-medium text-neutral-400 dark:text-neutral-500">
              {folder}
            </span>
          )}
          <span className="shrink-0 text-[10px] font-medium uppercase tabular-nums text-neutral-400 dark:text-neutral-500">
            {busy ? '…' : formattedDate || 'CLI'}
          </span>
        </div>
      </button>
    );
  }
);

/** Unread Mailbox notifications, polled and refreshed when some are marked read. */
function useMailboxUnread(): number {
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    let alive = true;
    const refresh = () => {
      void fetchMailboxUnread().then((count) => {
        if (alive) setUnread(count);
      });
    };
    const onChange = (event: Event) => {
      const count = (event as CustomEvent<number>).detail;
      if (typeof count === 'number') setUnread(count);
      else refresh();
    };
    refresh();
    const stopPolling = pollWhileVisible(refresh, MAILBOX_UNREAD_POLL_MS);
    window.addEventListener(MAILBOX_UNREAD_EVENT, onChange);
    return () => {
      alive = false;
      stopPolling();
      window.removeEventListener(MAILBOX_UNREAD_EVENT, onChange);
    };
  }, []);
  return unread;
}

export const ChatList: React.FC<ChatListProps> = ({
  mobile = false,
  onOpenChat,
  onOpenAutomation,
  activeView,
  chatVisible = activeView === undefined || activeView === 'chat',
  onOpenView,
  searchOpen = false,
  onSearchOpenChange,
}) => {
  const {
    chats,
    pinnedChats,
    archivedCount,
    chatTotal,
    chatKindTotals,
    loadingChats,
    loadingMoreChats,
    refreshingChats,
    currentChatId,
    selectedChatId,
    currentChatProjectId,
    searchQuery,
    setSearchQuery,
    loadChat,
    prefetchChat,
    seedChatSnapshot,
    beginNewChat,
    deleteChat,
    renameChat,
    switchToView,
    refreshChatList,
    loadMoreChats,
  } = useChatStore();

  const activeChatId = selectedChatId ?? currentChatId;
  const activeChatIdRef = useRef<string | null>(activeChatId);
  activeChatIdRef.current = activeChatId;

  // `isRunning` on a chat summary is a snapshot from whenever the list was
  // last fetched, so a run that starts or ends afterwards leaves a stale badge
  // in the sidebar. The event bus carries the same signal live, so prefer it
  // once its snapshot has landed and fall back to the fetched flag until then.
  const { activeStreams, isChatRunning } = useEventBus();
  const { states: chatStates } = useChatStates();
  const chatsNeedingInput = useChatsNeedingInput();

  const prefetchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelPrefetchChat = useCallback(() => {
    if (prefetchTimerRef.current !== null) {
      clearTimeout(prefetchTimerRef.current);
      prefetchTimerRef.current = null;
    }
  }, []);
  const schedulePrefetchChat = useCallback(
    (chatId: string, running: boolean) => {
      cancelPrefetchChat();
      if (!chatId || chatId === activeChatIdRef.current || running) return;
      prefetchTimerRef.current = setTimeout(() => {
        prefetchTimerRef.current = null;
        prefetchChat(chatId);
      }, 150);
    },
    [cancelPrefetchChat, prefetchChat]
  );
  useEffect(() => cancelPrefetchChat, [cancelPrefetchChat]);

  const {
    projects,
    currentProjectId,
    setCurrentProjectId,
    createProject,
    renameProject,
    updateProjectSettings,
    deleteProject,
    moveChat,
    moveAllChats,
    refresh: refreshProjects,
  } = useProjects();
  // Keep project folders in a stable alphabetical order so concurrent streams
  // and switching between projects never shuffle folder positions under the cursor.
  const sortedProjects = useMemo(() => sortProjectsByName(projects), [projects]);

  const unreadSummaryKey = JSON.stringify(chats.map((chat) => [chat.id, chat.unreadCount ?? 0]));
  useEffect(() => {
    void refreshProjects();
  }, [activeStreams, unreadSummaryKey, refreshProjects]);

  const [renamingChatId, setRenamingChatId] = useState<string | null>(null);
  // Inbound's source groups the user folded, by source key.
  const [foldedSources, setFoldedSources] = useState<ReadonlySet<string>>(() => new Set());
  const [showRefreshIndicator, setShowRefreshIndicator] = useState(false);
  const [localSearchQuery, setLocalSearchQuery] = useState<string>('');
  // Unified menu state: which chat's context menu is open, and where to anchor it.
  // anchor.point is for right-click; anchor.rect is for the dots button.
  const [openMenu, setOpenMenu] = useState<{
    chatId: string;
    anchor: { x: number; y: number } | { rect: DOMRect };
  } | null>(null);

  // Project context menu (kebab on each project row).
  const [projectMenu, setProjectMenu] = useState<{
    projectId: string;
    anchor: { x: number; y: number } | { rect: DOMRect };
  } | null>(null);
  const [renamingProjectId, setRenamingProjectId] = useState<string | null>(null);
  const [settingsProjectId, setSettingsProjectId] = useState<string | null>(null);
  const [organizationMenuOpen, setOrganizationMenuOpen] = useState(false);
  const platform = useMemo(
    () => detectDesktopPlatform(navigator.userAgent, navigator.platform),
    []
  );
  const [selection, setSelection] = useState<SelectionState>(EMPTY_SELECTION);
  const [bulkMenu, setBulkMenu] = useState<{
    anchor: { x: number; y: number } | { rect: DOMRect };
    view: ChatRowMenuView;
  } | null>(null);
  const organizationMenuRef = useRef<HTMLDivElement | null>(null);
  const [organization, setOrganization] = useState<ChatOrganization>(() => {
    try {
      const saved = localStorage.getItem(ORGANIZATION_STORAGE_KEY);
      return saved === 'list' || saved === 'agents' ? saved : 'projects';
    } catch {
      return 'projects';
    }
  });
  const [expandedAgentId, setExpandedAgentId] = useState<string>('claude-code');

  // Dialog state — replaces window.alert / window.confirm so we keep
  // brutalist styling and never get blocked by browser dialog rendering.
  const [dialog, setDialog] = useState<{
    title?: string;
    message: React.ReactNode;
    actions: {
      label: string;
      tone?: 'default' | 'primary' | 'danger';
      onClick?: () => void | Promise<void>;
      preventDismiss?: boolean;
    }[];
  } | null>(null);

  // A single expanded project keeps the sidebar compact.
  const [filterId, setFilterId] = useState<string>(ALL_PROJECTS_FILTER);
  // Explicit user expand/collapse overrides per parent chat ID.
  // Absent keys fall back to the default (expanded if direct fork child exists, else collapsed).
  const [treeExpansion, setTreeExpansion] = useState<Map<string, boolean>>(() => new Map());
  const [creatingProjectInline, setCreatingProjectInline] = useState(false);
  const sidebarBoundsRef = useRef<HTMLDivElement | null>(null);
  const [projectChats, setProjectChats] = useState<ChatSummary[]>([]);
  const [archivedOpen, setArchivedOpen] = useState(false);
  const [archivedChats, setArchivedChats] = useState<ChatSummary[]>([]);
  const [loadingArchived, setLoadingArchived] = useState(false);
  // Grows by a page per "load more"; a refetch covers everything already shown.
  const [archivedLimit, setArchivedLimit] = useState(ARCHIVED_PAGE_SIZE);
  // Reopening a project shows its last list at once while a fresh one loads.
  const projectChatCacheRef = useRef(
    new Map<string, { chats: ChatSummary[]; totals: ChatKindCounts; hasMore?: boolean }>()
  );
  // Outlives the project's chat list, so collapsing or leaving a project keeps open/active rows.
  const [retainedChats, setRetainedChats] = useState<Map<string, ChatSummary>>(() => new Map());
  const liveKnownChats = useMemo(
    () =>
      new Map(
        [...archivedChats, ...projectChats, ...pinnedChats, ...chats].map((chat) => [chat.id, chat])
      ),
    [archivedChats, chats, pinnedChats, projectChats]
  );
  const knownChats = useMemo(() => {
    const map = new Map(retainedChats);
    for (const [id, chat] of liveKnownChats) map.set(id, chat);
    return map;
  }, [liveKnownChats, retainedChats]);
  const evictRetainedAndCachedChats = useCallback(
    (shouldEvict: (chat: ChatSummary) => boolean): void => {
      for (const page of projectChatCacheRef.current.values()) {
        if (page.chats.some(shouldEvict)) {
          page.chats = page.chats.filter((chat) => !shouldEvict(chat));
        }
      }
      setRetainedChats((prev) => {
        let changed = false;
        const next = new Map<string, ChatSummary>();
        for (const [id, chat] of prev) {
          if (shouldEvict(chat)) changed = true;
          else next.set(id, chat);
        }
        return changed ? next : prev;
      });
    },
    []
  );
  useEffect(() => {
    setRetainedChats((prev) => {
      const lookup = new Map<string, ChatSummary>(prev);
      for (const page of projectChatCacheRef.current.values()) {
        for (const chat of page.chats) lookup.set(chat.id, chat);
      }
      for (const [id, chat] of liveKnownChats) lookup.set(id, chat);

      const next = new Map<string, ChatSummary>();
      const keep = (chat: ChatSummary | undefined): void => {
        if (!chat || chat.archived) return;
        next.set(chat.id, chat);
        for (const ancestorId of getChatAncestorIds(chat.id, lookup)) {
          const ancestor = lookup.get(ancestorId);
          if (ancestor && !ancestor.archived) next.set(ancestor.id, ancestor);
        }
      };
      if (currentChatId) keep(lookup.get(currentChatId));
      for (const chat of lookup.values()) {
        if (chatsNeedingInput.has(chat.id) || isChatRunning(chat.id, chat.isRunning)) {
          keep(chat);
        }
      }
      if (
        next.size === prev.size &&
        Array.from(next.entries()).every(([id, chat]) => prev.get(id) === chat)
      ) {
        return prev;
      }
      return next;
    });
  }, [activeStreams, chatsNeedingInput, currentChatId, isChatRunning, liveKnownChats]);

  // When a chat opens from outside the sidebar (the task board, a link), open
  // its project and bring its row into view so the list shows where you are.
  const [locatedChatId, setLocatedChatId] = useState<string | null>(null);
  const [locatingChatId, setLocatingChatId] = useState<string | null>(null);
  const followedChatRef = useRef<string | null>(null);
  const awaitingProjectFollowRef = useRef<string | null>(null);
  const pickedInSidebarRef = useRef<string | null>(null);
  const projectsRef = useRef(projects);
  projectsRef.current = projects;
  const scrollAreaRef = useRef<HTMLDivElement | null>(null);
  const findChatRow = useCallback(
    (chatId: string): HTMLElement | null =>
      scrollAreaRef.current?.querySelector<HTMLElement>(
        `[data-chat-row="${CSS.escape(chatId)}"]`
      ) ?? null,
    []
  );

  useEffect(() => {
    if (!currentChatId || currentChatId === FOCAL_CHAT_ID) {
      // Leaving for Regent ends the visit, so reopening the same chat follows it again.
      followedChatRef.current = null;
      awaitingProjectFollowRef.current = null;
      return;
    }
    if (followedChatRef.current === currentChatId) return;
    followedChatRef.current = currentChatId;
    awaitingProjectFollowRef.current = null;
    // A chat picked in the sidebar is already where the user is looking.
    const picked = pickedInSidebarRef.current === currentChatId;
    pickedInSidebarRef.current = null;
    if (picked) return;
    setLocatingChatId(currentChatId);
    if (findChatRow(currentChatId) || organization !== 'projects' || searchQuery) return;
    const chatId = currentChatId;
    const openProject = (projectId: string | null | undefined): void => {
      if (followedChatRef.current !== chatId) return;
      if (projectId && projectsRef.current.some((project) => project.id === projectId)) {
        setFilterId(projectId);
      }
    };
    const known = knownChats.get(chatId);
    if (known) {
      openProject(known.projectId);
      return;
    }
    if (currentChatProjectId) {
      openProject(currentChatProjectId);
      return;
    }
    // Wait for the in-flight loadChat() call to populate currentChatProjectId
    // instead of issuing a duplicate full-chat GET request.
    awaitingProjectFollowRef.current = chatId;
  }, [currentChatId, currentChatProjectId, findChatRow, knownChats, organization, searchQuery]);

  useEffect(() => {
    if (!currentChatId || awaitingProjectFollowRef.current !== currentChatId) return;
    if (!currentChatProjectId) return;
    awaitingProjectFollowRef.current = null;
    if (projectsRef.current.some((project) => project.id === currentChatProjectId)) {
      setFilterId(currentChatProjectId);
    }
  }, [currentChatId, currentChatProjectId]);

  useEffect(() => {
    if (!locatingChatId) return;
    if (locatingChatId !== currentChatId) {
      setLocatingChatId(null);
      return;
    }
    const row = findChatRow(locatingChatId);
    if (!row) return;
    row.scrollIntoView({ block: 'nearest' });
    setLocatingChatId(null);
    setLocatedChatId(locatingChatId);
  });

  useEffect(() => {
    if (!locatedChatId) return;
    const timer = setTimeout(() => setLocatedChatId(null), 1600);
    return () => clearTimeout(timer);
  }, [locatedChatId]);

  const [projectChatKindTotals, setProjectChatKindTotals] = useState<ChatKindCounts>({
    you: 0,
    scheduled: 0,
    all: 0,
  });
  const [projectChatOffset, setProjectChatOffset] = useState(0);
  const [loadingProjectChats, setLoadingProjectChats] = useState(false);
  const [loadingMoreProjectChats, setLoadingMoreProjectChats] = useState(false);
  const focalStatus = useFocalStatus();
  // On Regent's chat the rest of the sidebar steps back behind its card.
  const regentOpen = currentChatId === FOCAL_CHAT_ID && (activeView ?? 'chat') === 'chat';
  // On desktop the sidebar becomes Regent's queue instead: what waits on the
  // user and what runs, with projects folded away and the rest as icons. It
  // stays while memory or skills fill the main area; only leaving Regent ends it.
  const regentConsole = currentChatId === FOCAL_CHAT_ID && !mobile;
  const regentConsoleNav = useRegentConsoleNav();
  const regentProjectsOpen = regentConsoleNav.leftMode === 'projects';
  const [regentHeroCollapsed, setRegentHeroCollapsed] = useState(false);
  const regentHeroCollapsedRef = useRef(false);
  const regentHeroLockUntilRef = useRef(0);
  useEffect(() => {
    regentHeroCollapsedRef.current = regentHeroCollapsed;
  }, [regentHeroCollapsed]);
  useEffect(() => {
    if (!regentConsole) {
      setRegentHeroCollapsed(false);
      return;
    }
    const scroller = scrollAreaRef.current;
    if (!scroller) return;
    const onScroll = () => {
      if (Date.now() < regentHeroLockUntilRef.current) return;
      const top = scroller.scrollTop;
      const maxScroll = scroller.scrollHeight - scroller.clientHeight;
      if (!regentHeroCollapsedRef.current && top > 32 && maxScroll > 140) {
        regentHeroLockUntilRef.current = Date.now() + 360;
        setRegentHeroCollapsed(true);
      } else if (regentHeroCollapsedRef.current && top <= 4) {
        regentHeroLockUntilRef.current = Date.now() + 360;
        setRegentHeroCollapsed(false);
      }
    };
    scroller.addEventListener('scroll', onScroll, { passive: true });
    return () => scroller.removeEventListener('scroll', onScroll);
  }, [regentConsole]);
  const toggleRegentHeroCollapsed = useCallback(() => {
    regentHeroLockUntilRef.current = Date.now() + 360;
    setRegentHeroCollapsed((prev) => {
      const next = !prev;
      if (!next) {
        scrollAreaRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
      }
      return next;
    });
  }, []);
  // Leaving Regent returns to the chat the user came from.
  const chatBeforeRegentRef = useRef<string | null>(null);
  useEffect(() => {
    if (currentChatId && currentChatId !== FOCAL_CHAT_ID)
      chatBeforeRegentRef.current = currentChatId;
  }, [currentChatId]);
  const exitRegentRef = useRef<() => void>(() => {});
  useEffect(() => {
    if (!regentConsole) return;
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key !== 'Escape' || event.defaultPrevented || isImeComposing(event)) return;
      // Escape inside a field belongs to that field, and while a menu or dialog
      // is open it closes that first, wherever focus happens to be.
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (document.querySelector('[role="menu"], [role="dialog"]')) return;
      exitRegentRef.current();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [regentConsole]);

  const { t } = useI18n();
  const regentLeftTabs = useMemo<readonly BrutalSegmentedTab<'threads' | 'projects'>[]>(
    () => [
      {
        id: 'threads',
        label: t('chatList.regentQueue.threadsTab'),
      },
      {
        id: 'projects',
        label: t('chatList.regentQueue.projectsTab'),
        trailing: (
          <span className="font-mono text-[10px] tabular-nums opacity-75">{projects.length}</span>
        ),
      },
    ],
    [t, projects.length]
  );
  const mailboxUnread = useMailboxUnread();
  const circlesUnread = useCirclesUnread();

  useEffect(() => {
    if (!organizationMenuOpen) return;
    const closeMenu = (event: MouseEvent): void => {
      if (!organizationMenuRef.current?.contains(event.target as Node)) {
        setOrganizationMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', closeMenu);
    return () => document.removeEventListener('mousedown', closeMenu);
  }, [organizationMenuOpen]);

  const selectOrganization = (next: ChatOrganization): void => {
    setOrganization(next);
    setOrganizationMenuOpen(false);
    if (next !== 'projects') setFilterId(ALL_PROJECTS_FILTER);
    try {
      localStorage.setItem(ORGANIZATION_STORAGE_KEY, next);
    } catch {
      // The preference remains active for this session when storage is unavailable.
    }
  };

  const chatsRef = useRef(chats);
  useEffect(() => {
    chatsRef.current = chats;
  }, [chats]);
  const projectChatsRef = useRef(projectChats);
  useEffect(() => {
    projectChatsRef.current = projectChats;
  }, [projectChats]);
  const initialProjectSelectedRef = useRef(false);

  useEffect(() => {
    if (initialProjectSelectedRef.current || projects.length === 0) return;
    if (organization === 'projects') {
      const selectedProjectId = chats.find((chat) => chat.id === currentChatId)?.projectId;
      if (selectedProjectId && projects.some((project) => project.id === selectedProjectId)) {
        setFilterId(selectedProjectId);
      }
    }
    initialProjectSelectedRef.current = true;
  }, [chats, currentChatId, organization, projects]);

  // When a new-chat draft is explicitly switched to a specific project (e.g. via
  // GlobalSearchModal), keep the sidebar's project filter aligned with that project.
  useEffect(() => {
    if (
      !currentChatId &&
      organization === 'projects' &&
      currentProjectId &&
      projects.some((project) => project.id === currentProjectId)
    ) {
      setFilterId(currentProjectId);
    }
  }, [currentChatId, currentProjectId, organization, projects]);

  // Whenever the chat list changes (create / delete / move), the server-side
  // project chat counts may be stale. Refresh them so the dropdown shows
  // accurate numbers without the user having to do anything.
  useEffect(() => {
    void refreshProjects();
  }, [chats.length, refreshProjects]);

  // Keep projectChats in sync with changes to the global chats list while a
  // project filter is active (new chat added, or title/fields updated locally).
  const prevChatsLengthRef = useRef(chats.length);
  useEffect(() => {
    const prevLen = prevChatsLengthRef.current;
    prevChatsLengthRef.current = chats.length;

    if (chats.length > prevLen) {
      const newest = chats[0];
      if (newest?.projectId) {
        const cachedPage = projectChatCacheRef.current.get(newest.projectId);
        if (cachedPage && !cachedPage.chats.some((c) => c.id === newest.id)) {
          cachedPage.chats = [newest, ...cachedPage.chats];
          cachedPage.totals = {
            ...cachedPage.totals,
            all: cachedPage.totals.all + 1,
            you: cachedPage.totals.you + 1,
          };
        }
      }
      if (filterId === ALL_PROJECTS_FILTER || !newest || newest.projectId !== filterId) return;
      setProjectChats((prev) => {
        if (prev.some((c) => c.id === newest.id)) return prev;
        return [newest, ...prev];
      });
      setProjectChatKindTotals((prev) => ({ ...prev, all: prev.all + 1, you: prev.you + 1 }));
    } else {
      for (const page of projectChatCacheRef.current.values()) {
        let pageChanged = false;
        const nextPageChats = page.chats.map((pc) => {
          const updated = chats.find((c) => c.id === pc.id);
          if (
            updated &&
            (updated.title !== pc.title ||
              updated.updatedAt !== pc.updatedAt ||
              updated.unreadCount !== pc.unreadCount ||
              updated.isRunning !== pc.isRunning)
          ) {
            pageChanged = true;
            return { ...pc, ...updated };
          }
          return pc;
        });
        if (pageChanged) page.chats = nextPageChats;
      }
      if (filterId === ALL_PROJECTS_FILTER) return;
      // No length change — propagate live summary fields such as title, unread,
      // and running state to the project-scoped list.
      setProjectChats((prev) => {
        let changed = false;
        const next = prev.map((pc) => {
          const updated = chats.find((c) => c.id === pc.id);
          if (
            updated &&
            (updated.title !== pc.title ||
              updated.updatedAt !== pc.updatedAt ||
              updated.unreadCount !== pc.unreadCount ||
              updated.isRunning !== pc.isRunning)
          ) {
            changed = true;
            return { ...pc, ...updated };
          }
          return pc;
        });
        return changed ? next : prev;
      });
    }
  }, [chats, filterId]);

  const markRead = useCallback(
    (chatId: string) => {
      const chat = chatsRef.current.find((c) => c.id === chatId);
      if (chat) chat.unreadCount = 0;
      setProjectChats((prev) => clearChatUnread(prev, chatId));
      void markChatRead(chatId).then(() => {
        void refreshProjects();
        if (chatId === FOCAL_CHAT_ID) void refreshFocalStatus();
      });
    },
    [refreshProjects]
  );

  const visibleChatId = chatVisible ? currentChatId : null;
  const isUnread = (chat: ChatSummary) => {
    if (chat.id === visibleChatId) return false;
    return (chat.unreadCount ?? 0) > 0;
  };

  const unreadMessages = (chat: ChatSummary) => {
    if (!isUnread(chat)) return 0;
    return chat.unreadCount ?? 0;
  };

  const visibleUnread = visibleChatId ? (knownChats.get(visibleChatId)?.unreadCount ?? 0) : 0;
  const projectUnreadCount = visibleChatId
    ? projects.reduce(
        (max, project) => Math.max(max, project.unreadChatCounts?.[visibleChatId] ?? 0),
        0
      )
    : 0;
  useEffect(() => {
    if (
      visibleChatId &&
      visibleChatId !== FOCAL_CHAT_ID &&
      (visibleUnread > 0 || projectUnreadCount > 0)
    ) {
      markRead(visibleChatId);
    }
  }, [markRead, projectUnreadCount, visibleChatId, visibleUnread]);

  // A turn counts as unread when post-processing saves it, after the reply has
  // streamed in. Regent is not in `chats`, so the refresh that re-marks an open
  // chat read never reaches it; watch its own count while its chat is on screen.
  const focalUnread = focalStatus?.unread ?? 0;
  useEffect(() => {
    if (visibleChatId === FOCAL_CHAT_ID && focalUnread > 0) markRead(FOCAL_CHAT_ID);
  }, [visibleChatId, focalUnread, markRead]);

  useEffect(() => {
    setLocalSearchQuery(searchQuery);
  }, []);

  const [externalSearchSessions, setExternalSearchSessions] = useState<DiscoveredExternalSession[]>(
    []
  );
  const [allExternalSessions, setAllExternalSessions] = useState<DiscoveredExternalSession[]>([]);
  const [adoptingExternalIds, setAdoptingExternalIds] = useState<ReadonlySet<string>>(
    () => new Set()
  );
  const [unassignedCliOpen, setUnassignedCliOpen] = useState(false);

  const lastExternalRefreshAtRef = useRef(0);
  const externalRefreshInFlightRef = useRef(false);

  const refreshExternalSessions = useCallback((force = false) => {
    if (externalRefreshInFlightRef.current) return;
    const now = Date.now();
    if (!shouldRefreshExternalSessions(lastExternalRefreshAtRef.current, now, force)) {
      return;
    }
    externalRefreshInFlightRef.current = true;
    lastExternalRefreshAtRef.current = now;
    discoverAcpSessions({ limit: 50 })
      .then((res) => setAllExternalSessions(res.sessions))
      .catch(() => {})
      .finally(() => {
        externalRefreshInFlightRef.current = false;
      });
  }, []);

  useEffect(() => {
    refreshExternalSessions(true);
    const handleWindowFocus = () => {
      refreshExternalSessions(false);
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        refreshExternalSessions(false);
      }
    };
    window.addEventListener('focus', handleWindowFocus);
    document.addEventListener('visibilitychange', handleVisibilityChange);
    return () => {
      window.removeEventListener('focus', handleWindowFocus);
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    };
  }, [refreshExternalSessions]);

  const normalizeCwd = (p?: string | null): string =>
    (p || '').trim().replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();

  const { externalByProject, unassignedExternalSessions } = useMemo(() => {
    const byProj = new Map<string, DiscoveredExternalSession[]>();
    const unassigned: DiscoveredExternalSession[] = [];
    const projDirs = projects
      .map((p) => ({ id: p.id, dir: normalizeCwd(p.workingDirectory) }))
      .filter((p) => Boolean(p.dir))
      // Match the most specific (longest) project directory first
      .sort((a, b) => b.dir.length - a.dir.length);

    for (const ext of allExternalSessions) {
      const extDir = normalizeCwd(ext.cwd);
      let matchedProjectId: string | null = null;
      if (extDir) {
        for (const p of projDirs) {
          if (extDir === p.dir || extDir.startsWith(`${p.dir}/`)) {
            matchedProjectId = p.id;
            break;
          }
        }
      }
      if (matchedProjectId) {
        const list = byProj.get(matchedProjectId) ?? [];
        list.push(ext);
        byProj.set(matchedProjectId, list);
      } else {
        unassigned.push(ext);
      }
    }
    return { externalByProject: byProj, unassignedExternalSessions: unassigned };
  }, [allExternalSessions, projects]);

  useEffect(() => {
    const q = localSearchQuery.trim();
    const timeout = setTimeout(() => {
      setSearchQuery(localSearchQuery);
      refreshChatList(localSearchQuery, true);
      if (q) {
        discoverAcpSessions({ query: q })
          .then((res) => setExternalSearchSessions(res.sessions.slice(0, 8)))
          .catch(() => setExternalSearchSessions([]));
      } else {
        setExternalSearchSessions([]);
      }
    }, 300);
    return () => clearTimeout(timeout);
  }, [localSearchQuery]);

  const adoptingExternalRef = useRef(new Set<string>());
  // Only the most recent click navigates, so a slow agent finishing late never
  // yanks the user away from a session they opened after it.
  const latestAdoptRef = useRef<string | null>(null);

  const handleAdoptFromSearch = useCallback(
    async (item: DiscoveredExternalSession, targetProjectId?: string | null) => {
      if (adoptingExternalRef.current.has(item.session_id)) return;
      adoptingExternalRef.current.add(item.session_id);
      latestAdoptRef.current = item.session_id;
      setAdoptingExternalIds(new Set(adoptingExternalRef.current));
      try {
        const res = await adoptAcpSession({
          agentId: item.agent_id,
          sessionId: item.session_id,
          projectId: targetProjectId || undefined,
          cwd: item.cwd,
          title: item.title,
          updatedAt: item.updated_at,
          mtime: item.mtime,
        });
        const adoptSeed = buildAdoptChatSnapshot(res);
        const hasInitialMessages = Array.isArray(res.messages);
        if (adoptSeed) {
          seedChatSnapshot(res.chat_id, adoptSeed);
        }
        setExternalSearchSessions((prev) => prev.filter((s) => s.session_id !== item.session_id));
        setAllExternalSessions((prev) => prev.filter((s) => s.session_id !== item.session_id));
        if (!res.chat_summary || localSearchQuery.trim()) {
          void refreshChatList(localSearchQuery, true);
        }
        if (targetProjectId) void fetchProjectChats(targetProjectId);
        if (latestAdoptRef.current !== item.session_id) return;
        if (switchToView) switchToView('chat');
        onOpenChat?.();
        await loadChat(res.chat_id, { force: !hasInitialMessages });
      } catch (error) {
        setDialog({
          title: t('newChat.acp.resumeFailed'),
          message: (error as Error).message || t('newChat.acp.resumeFailed'),
          actions: [{ label: t('common.close') }],
        });
      } finally {
        adoptingExternalRef.current.delete(item.session_id);
        setAdoptingExternalIds(new Set(adoptingExternalRef.current));
      }
    },
    [localSearchQuery, loadChat, onOpenChat, refreshChatList, seedChatSnapshot, switchToView, t]
  );

  useEffect(() => {
    let timeout: NodeJS.Timeout | null = null;
    if (refreshingChats) {
      timeout = setTimeout(() => setShowRefreshIndicator(true), 250);
    } else {
      setShowRefreshIndicator(false);
    }
    return () => {
      if (timeout) clearTimeout(timeout);
    };
  }, [refreshingChats]);

  const projectChatRequestRef = useRef<string | null>(null);
  useEffect(
    () =>
      subscribeToBusPayloads((event) => {
        if (event.event !== 'chat_title_updated' || typeof event.title !== 'string') return;
        const rename = (rows: ChatSummary[]): ChatSummary[] =>
          rows.some((row) => row.id === event.chat_id && row.title !== event.title)
            ? rows.map((row) => (row.id === event.chat_id ? { ...row, title: event.title } : row))
            : rows;
        setProjectChats(rename);
        setArchivedChats(rename);
        setRetainedChats((prev) => {
          const existing = prev.get(event.chat_id);
          if (!existing || existing.title === event.title) return prev;
          const next = new Map(prev);
          next.set(event.chat_id, { ...existing, title: event.title });
          return next;
        });
        for (const page of projectChatCacheRef.current.values()) {
          page.chats = rename(page.chats);
        }
      }),
    []
  );
  const projectChatOffsetRef = useRef(0);
  const [projectHasMore, setProjectHasMore] = useState(false);
  // Which project projectChats holds; until it matches the open one, that project is still loading.
  const [projectChatsFor, setProjectChatsFor] = useState<string | null>(null);
  const fetchProjectChats = useCallback(
    async (
      projectId: string,
      options?: { offset?: number; append?: boolean; keepWindow?: boolean }
    ) => {
      const offset = options?.offset ?? 0;
      const append = !!options?.append;
      const keepWindow = !!options?.keepWindow;
      const pageLimit = keepWindow ? Math.max(50, projectChatOffsetRef.current + 50) : 50;
      if (append) setLoadingMoreProjectChats(true);
      else if (!keepWindow) {
        projectChatRequestRef.current = projectId;
        const cached = projectChatCacheRef.current.get(projectId);
        setLoadingProjectChats(!cached);
        setProjectChatsFor(cached ? projectId : null);
        setProjectChats(cached?.chats ?? []);
        setProjectChatKindTotals(cached?.totals ?? { you: 0, scheduled: 0, all: 0 });
        setProjectHasMore(cached?.hasMore ?? false);
        projectChatOffsetRef.current = 0;
        setProjectChatOffset(0);
      }

      try {
        const params = new URLSearchParams({
          limit: String(pageLimit),
          offset: String(offset),
          project_id: projectId,
        });

        const res = await fetch(`${getApiBase()}${resourcePaths.chats()}?${params.toString()}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const data = await res.json();
        // A slower answer for a project the user already left must not replace the open one.
        if (projectChatRequestRef.current !== projectId) return;
        const nextChats: ChatSummary[] = data.chats || [];
        const totals: ChatKindCounts = data.kindCounts ?? {
          you: nextChats.filter(
            (chat) => !['cron', 'subagent'].includes((chat.platform || '').toLowerCase())
          ).length,
          scheduled: nextChats.filter((chat) => (chat.platform || '').toLowerCase() === 'cron')
            .length,
          all: data.total ?? nextChats.length,
        };
        const rawTotal = data.total ?? totals.all;
        const more = nextChats.length === pageLimit && offset + nextChats.length < rawTotal;
        if (!append) {
          projectChatCacheRef.current.set(projectId, {
            chats: nextChats,
            totals,
            hasMore: more,
          });
        }
        setProjectChatKindTotals(totals);
        setProjectHasMore(more);
        if (!keepWindow) {
          projectChatOffsetRef.current = offset;
          setProjectChatOffset(offset);
        }
        setProjectChatsFor(projectId);
        setProjectChats((prev) => {
          if (!append) return nextChats;
          const existingIds = new Set(prev.map((c) => c.id));
          const appended = nextChats.filter((c) => !existingIds.has(c.id));
          return [...prev, ...appended];
        });
      } catch (error) {
        console.error('Error fetching project chats:', error);
        if (!append && !keepWindow && projectChatRequestRef.current === projectId) {
          setProjectChatsFor(projectId);
          setProjectChats([]);
          setProjectChatKindTotals({ you: 0, scheduled: 0, all: 0 });
          setProjectHasMore(false);
          projectChatOffsetRef.current = 0;
          setProjectChatOffset(0);
        }
      } finally {
        if (append) setLoadingMoreProjectChats(false);
        else setLoadingProjectChats(false);
      }
    },
    []
  );

  // Fill the cache in the background, one project at a time, so even the first
  // open of a project shows its chats at once. Opening it still refreshes them.
  const projectIdsKey = sortedProjects.map((project) => project.id).join(',');
  useEffect(() => {
    if (organization !== 'projects' || !projectIdsKey) return;
    let cancelled = false;
    const prefetch = async (): Promise<void> => {
      for (const projectId of projectIdsKey.split(',').slice(0, PROJECT_PREFETCH_LIMIT)) {
        if (cancelled) return;
        if (projectChatCacheRef.current.has(projectId)) continue;
        try {
          const params = new URLSearchParams({ limit: '50', offset: '0', project_id: projectId });
          const res = await fetch(`${getApiBase()}${resourcePaths.chats()}?${params.toString()}`);
          if (!res.ok) continue;
          const data = await res.json();
          // An open in the meantime cached a fresher list.
          if (cancelled || projectChatCacheRef.current.has(projectId)) continue;
          const chats: ChatSummary[] = data.chats || [];
          projectChatCacheRef.current.set(projectId, {
            chats,
            totals: data.kindCounts ?? { you: 0, scheduled: 0, all: data.total ?? chats.length },
          });
        } catch {
          // Prefetching is a convenience; opening the project fetches it anyway.
        }
      }
    };
    const timer = window.setTimeout(() => void prefetch(), PROJECT_PREFETCH_DELAY_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [organization, projectIdsKey]);

  useEffect(() => {
    if (filterId === ALL_PROJECTS_FILTER) {
      // Forget which project projectChats held, or reopening it would render
      // the emptied list as that project's and flash the empty state.
      projectChatRequestRef.current = null;
      setProjectChatsFor(null);
      setProjectChats([]);
      setProjectChatKindTotals({ you: 0, scheduled: 0, all: 0 });
      setProjectHasMore(false);
      projectChatOffsetRef.current = 0;
      setProjectChatOffset(0);
      return;
    }
    void fetchProjectChats(filterId);
  }, [filterId, fetchProjectChats]);

  useEffect(() => {
    if (filterId === ALL_PROJECTS_FILTER) return;
    if (projectChatRequestRef.current === filterId) {
      void fetchProjectChats(filterId, { keepWindow: true });
    }
  }, [chatTotal, filterId, fetchProjectChats]);

  const fetchArchivedChats = useCallback(async () => {
    setLoadingArchived(true);
    try {
      const res = await fetch(
        `${getApiBase()}${resourcePaths.chats()}?archived=true&limit=${archivedLimit}`
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setArchivedChats(data.chats || []);
    } catch (error) {
      console.error('Error fetching archived chats:', error);
    } finally {
      setLoadingArchived(false);
    }
  }, [archivedLimit]);

  useEffect(() => {
    if (archivedOpen) void fetchArchivedChats();
  }, [archivedOpen, archivedCount, fetchArchivedChats]);

  // The render that opens a project comes before the effect that fetches it, so
  // it shows the cached list, or a skeleton, rather than the previous project's.
  const projectListPending = filterId !== ALL_PROJECTS_FILTER && projectChatsFor !== filterId;
  const filteredChats = useMemo(() => {
    if (filterId === ALL_PROJECTS_FILTER) return chats;
    if (projectChatsFor !== filterId) return projectChatCacheRef.current.get(filterId)?.chats ?? [];
    return projectChats;
  }, [chats, filterId, projectChats, projectChatsFor]);

  const getChatKind = (chat: ChatSummary): ChatKind => {
    const platform = (chat.platform || '').toLowerCase();
    if (platform === 'subagent') return 'subagent';
    if (platform === 'cron') return 'scheduled';
    return 'you';
  };

  // Subagent-only adjacency (used for cascade-delete prompts & agent bucket subagent merging).
  const subagentsByParent = useMemo(() => {
    const childrenByParent = new Map<string, ChatSummary[]>();
    for (const chat of filteredChats) {
      if (getChatKind(chat) !== 'subagent' || !chat.parentChatId) continue;
      const list = childrenByParent.get(chat.parentChatId) ?? [];
      list.push(chat);
      childrenByParent.set(chat.parentChatId, list);
    }
    return childrenByParent;
  }, [filteredChats]);

  // Unified tree adjacency (forks + subagents) for recursive status rollup & ancestor lookup.
  const filteredById = useMemo(
    () => new Map(filteredChats.map((chat) => [chat.id, chat])),
    [filteredChats]
  );

  const treeChildrenByParent = useMemo(() => {
    const links = resolveChatTreeParents(filteredById, (chat) => Date.parse(chat.updatedAt) || 0);
    const map = new Map<string, ChatSummary[]>();
    for (const [childId, link] of links.entries()) {
      const child = filteredById.get(childId);
      if (!child) continue;
      const list = map.get(link.parentId) ?? [];
      list.push(child);
      map.set(link.parentId, list);
    }
    return map;
  }, [filteredById]);

  useEffect(() => {
    if (!currentChatId) return;
    const lookup = filteredById.has(currentChatId) ? filteredById : knownChats;
    const ancestors = getChatAncestorIds(currentChatId, lookup);
    if (ancestors.length === 0) return;
    setTreeExpansion((prev) => {
      if (ancestors.every((id) => prev.get(id) === true)) return prev;
      const next = new Map(prev);
      for (const id of ancestors) next.set(id, true);
      return next;
    });
  }, [currentChatId, filteredById, knownChats]);

  const toggleTreeParent = (chatId: string, currentlyExpanded: boolean) => {
    setTreeExpansion((prev) => {
      const next = new Map(prev);
      next.set(chatId, !currentlyExpanded);
      return next;
    });
  };

  const previousRunningTimes = useRef(new Map<string, number>());
  const runningTimes = useMemo(() => {
    const times = new Map<string, number>();
    for (const chat of filteredChats) {
      if (isChatRunning(chat.id, chat.isRunning)) {
        times.set(
          chat.id,
          previousRunningTimes.current.get(chat.id) ?? (Date.parse(chat.updatedAt) || 0)
        );
      }
    }
    return times;
  }, [filteredChats, activeStreams, isChatRunning]);
  React.useLayoutEffect(() => {
    previousRunningTimes.current = runningTimes;
  }, [runningTimes]);
  const chatDisplayGroups = useMemo(
    () => buildChatDisplayGroups(filteredChats, subagentsByParent, treeExpansion, runningTimes),
    [treeExpansion, filteredChats, subagentsByParent, runningTimes]
  );

  const visibleChats = useMemo(
    () => chatDisplayGroups.flatMap((group) => group.rows),
    [chatDisplayGroups]
  );

  // Collapsed projects keep only the selected chat row and roll other active chats onto the header.
  const {
    byId: allKnownChats,
    treeChildrenByParent: knownTreeChildrenByParent,
    keptRowsByProject,
    keptTreeRowsByProject,
    projectStatuses,
  } = useMemo(
    () =>
      collectCollapsedProjectRows({
        knownChats: knownChats.values(),
        trackedChats: chatStates?.chats ?? [],
        openProjectId: filterId,
        currentChatId,
        expandedSubagentParents: treeExpansion,
        getChatStatus: (chat) =>
          chatsNeedingInput.get(chat.id) ??
          (isChatRunning(chat.id, chat.isRunning) ? 'running' : null),
      }),
    [
      chatStates?.chats,
      chatsNeedingInput,
      currentChatId,
      treeExpansion,
      filterId,
      isChatRunning,
      knownChats,
    ]
  );

  const hasDescendant = useCallback(
    (rootId: string, targetId: string | null): boolean => {
      if (!targetId) return false;
      if (rootId === targetId) return true;
      const visited = new Set<string>([rootId]);
      const queue = [...(treeChildrenByParent.get(rootId) ?? [])];
      while (queue.length > 0) {
        const node = queue.shift()!;
        if (node.id === targetId) return true;
        if (visited.has(node.id)) continue;
        visited.add(node.id);
        for (const child of treeChildrenByParent.get(node.id) ?? []) {
          if (!visited.has(child.id)) queue.push(child);
        }
      }
      return false;
    },
    [treeChildrenByParent]
  );

  const agentBuckets = useMemo(() => {
    const presentIds = new Set(filteredChats.map((chat) => chat.id));
    const topLevelNonScheduled = filteredChats.filter(
      (chat) =>
        getChatKind(chat) !== 'scheduled' &&
        !(
          getChatKind(chat) === 'subagent' &&
          chat.parentChatId &&
          presentIds.has(chat.parentChatId)
        )
    );
    const normalizeAgentBucket = (id?: string | null): string => {
      const raw = (id || '').trim().toLowerCase();
      if (!raw) return 'suzent';
      if (raw.startsWith('claude')) return 'claude-code';
      if (raw === 'antigravity-acp' || raw === 'agy') return 'antigravity';
      return raw;
    };
    const bucketMap = new Map<
      string,
      { chats: ChatSummary[]; external: DiscoveredExternalSession[] }
    >();
    const ensureBucket = (id: string) => {
      let b = bucketMap.get(id);
      if (!b) {
        b = { chats: [], external: [] };
        bucketMap.set(id, b);
      }
      return b;
    };
    ensureBucket('suzent');
    ensureBucket('claude-code');
    ensureBucket('codex');
    ensureBucket('antigravity');
    for (const c of topLevelNonScheduled) {
      ensureBucket(normalizeAgentBucket(c.acpAgentId)).chats.push(c);
    }
    for (const ext of allExternalSessions) {
      ensureBucket(normalizeAgentBucket(ext.agent_id)).external.push(ext);
    }
    return Array.from(bucketMap.entries())
      .filter(([, b]) => b.chats.length > 0 || b.external.length > 0)
      .map(([agentKey, bucket]) => ({
        agentKey,
        chats: bucket.chats,
        external: bucket.external,
        groups: buildChatDisplayGroups(
          bucket.chats,
          subagentsByParent,
          treeExpansion,
          runningTimes
        ),
      }));
  }, [allExternalSessions, treeExpansion, filteredChats, subagentsByParent, runningTimes]);

  // Range selection follows the order rows appear on screen.
  const selectableOrder = useMemo(() => {
    if (localSearchQuery.trim()) return chats.map((chat) => chat.id);
    const openRows = visibleChats.filter((chat) => getChatKind(chat) !== 'scheduled');
    const listed =
      organization === 'list'
        ? openRows
        : organization === 'agents'
          ? agentBuckets.flatMap((bucket) =>
              bucket.agentKey === expandedAgentId
                ? bucket.groups.flatMap((group) => group.rows)
                : bucket.groups
                    .filter(
                      (group) =>
                        group.rows.some((row) => row.id === currentChatId) ||
                        hasDescendant(group.lead.id, currentChatId)
                    )
                    .flatMap((group) => group.rows)
            )
          : sortedProjects.flatMap((project) =>
              project.id === filterId ? openRows : (keptRowsByProject.get(project.id) ?? [])
            );
    const archived = archivedOpen ? archivedChats : [];
    return [...new Set([...pinnedChats, ...listed, ...archived].map((chat) => chat.id))];
  }, [
    agentBuckets,
    archivedChats,
    archivedOpen,
    chats,
    currentChatId,
    expandedAgentId,
    filterId,
    hasDescendant,
    keptRowsByProject,
    localSearchQuery,
    organization,
    pinnedChats,
    sortedProjects,
    visibleChats,
  ]);

  const handleLoadMore = useCallback(async () => {
    if (filterId === ALL_PROJECTS_FILTER) {
      await loadMoreChats();
      return;
    }
    await fetchProjectChats(filterId, {
      offset: projectChatOffset + 50,
      append: true,
    });
  }, [fetchProjectChats, filterId, loadMoreChats, projectChatOffset]);

  // ── Chat actions ──

  const findChatSummary = (chatId: string): ChatSummary | undefined =>
    chatsRef.current.find((c) => c.id === chatId) ??
    projectChatsRef.current.find((c) => c.id === chatId) ??
    pinnedChats.find((c) => c.id === chatId) ??
    archivedChats.find((c) => c.id === chatId) ??
    allKnownChats.get(chatId);

  const clearSelection = (): void => {
    setSelection(EMPTY_SELECTION);
    setBulkMenu(null);
  };

  const handleSelectionClick = (
    chatId: string,
    intent: Exclude<SelectionIntent, 'replace' | 'ignore'>
  ) => {
    // The open chat counts as already selected, as the focused file does in a file manager.
    setSelection((prev) => {
      const base: SelectionState =
        prev.selected.size > 0
          ? prev
          : {
              selected: new Set(
                currentChatId && selectableOrder.includes(currentChatId) ? [currentChatId] : []
              ),
              anchor: currentChatId,
            };
      return applySelection(base, selectableOrder, chatId, intent);
    });
  };

  const handleSelectAll = (): void => {
    setSelection((prev) => ({
      selected: new Set(selectableOrder),
      anchor: prev.anchor ?? selectableOrder[0] ?? null,
    }));
  };

  const handleRequestBulkDelete = (): void => {
    const ids = [...selection.selected];
    if (ids.length === 0) return;
    const idSet = new Set(ids);
    const allChatsForCascade = [
      ...new Map(
        [...filteredChats, ...allKnownChats.values()].map((chat) => [chat.id, chat])
      ).values(),
    ];
    const cascadedSubagents = collectSubagentDescendantIds(ids, allChatsForCascade);
    const hasSubagents = [...cascadedSubagents].some((id) => !idSet.has(id));
    const doDelete = async (cascade: boolean) => {
      // A cascading delete already removes selected sub-agents along with their parent
      // (while leaving forked conversations intact).
      const targets = cascade ? selectCascadeDeleteTargets(ids, allChatsForCascade) : ids;
      clearSelection();
      const shouldDrop = (c: ChatSummary): boolean =>
        idSet.has(c.id) || Boolean(cascade && cascadedSubagents.has(c.id));
      setProjectChats((prev) => prev.filter((c) => !shouldDrop(c)));
      evictRetainedAndCachedChats(shouldDrop);
      for (const id of targets) {
        try {
          await deleteChat(id, { cascade });
        } catch {
          /* deleteChat restores the row itself when the request fails */
        }
      }
    };

    const title =
      ids.length === 1
        ? t('chatList.delete.confirmTitle')
        : t('chatList.selection.deleteTitle', { count: ids.length });
    setDialog({
      title,
      message: hasSubagents
        ? t('chatList.selection.cascadeMessage')
        : t('chatList.selection.deleteMessage'),
      actions: hasSubagents
        ? [
            { label: t('common.cancel'), tone: 'default' },
            {
              label: t('chatList.delete.cascadeNo'),
              tone: 'default',
              onClick: () => doDelete(false),
            },
            {
              label: t('chatList.delete.cascadeYes'),
              tone: 'danger',
              onClick: () => doDelete(true),
            },
          ]
        : [
            { label: t('common.cancel'), tone: 'default' },
            { label: t('chatList.delete.confirm'), tone: 'danger', onClick: () => doDelete(false) },
          ],
    });
  };

  const handleBulkMove = async (projectId: string): Promise<void> => {
    const ids = [...selection.selected];
    clearSelection();
    const movedIds = new Set<string>();
    for (const id of ids) {
      const chat = findChatSummary(id);
      if (!chat || chat.projectId === projectId) continue;
      if (await moveChat(id, projectId, chat.projectId)) movedIds.add(id);
    }
    if (movedIds.size === 0) return;
    evictRetainedAndCachedChats((chat) => movedIds.has(chat.id));
    projectChatCacheRef.current.delete(projectId);
    await Promise.all([
      refreshChatList(undefined, true),
      refreshProjects(),
      filterId !== ALL_PROJECTS_FILTER ? fetchProjectChats(filterId) : undefined,
    ]);
  };

  // A chat dropping out of view (search, filter, organization) leaves the
  // selection, so bulk actions never reach chats the user can no longer see.
  useEffect(() => {
    setSelection((prev) => {
      const visible = new Set(selectableOrder);
      const kept = [...prev.selected].filter((id) => visible.has(id));
      if (kept.length === prev.selected.size) return prev;
      return {
        selected: new Set(kept),
        anchor: prev.anchor && visible.has(prev.anchor) ? prev.anchor : null,
      };
    });
  }, [selectableOrder]);

  // Re-subscribes every render so the handler always sees the current selection.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent): void => {
      if (dialog || openMenu || bulkMenu || renamingChatId) return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
      ) {
        return;
      }
      // Select-all only while the sidebar has focus, so Ctrl/Command-A still
      // selects text elsewhere in the app.
      if (isSelectAllShortcut(event, platform)) {
        if (target && sidebarBoundsRef.current?.contains(target)) {
          event.preventDefault();
          handleSelectAll();
        }
        return;
      }
      if (selection.selected.size === 0) return;
      if (event.key === 'Escape' && !isImeComposing(event)) {
        event.preventDefault();
        clearSelection();
      } else if (isDeleteShortcut(event, platform)) {
        event.preventDefault();
        handleRequestBulkDelete();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  });

  const handleRequestDelete = (chatId: string) => {
    const allChatsForCascade = [
      ...new Map(
        [...filteredChats, ...allKnownChats.values()].map((chat) => [chat.id, chat])
      ).values(),
    ];
    const cascadedSubagents = collectSubagentDescendantIds([chatId], allChatsForCascade);
    const hasSubagents = cascadedSubagents.size > 0;
    const doDelete = async (cascade: boolean) => {
      const shouldDrop = (c: ChatSummary): boolean =>
        c.id === chatId || Boolean(cascade && cascadedSubagents.has(c.id));
      setProjectChats((prev) => prev.filter((c) => !shouldDrop(c)));
      evictRetainedAndCachedChats(shouldDrop);
      try {
        await deleteChat(chatId, { cascade });
      } catch {
        /* ignore */
      }
    };

    if (hasSubagents) {
      setDialog({
        title: t('chatList.delete.confirmTitle'),
        message: t('chatList.delete.cascadeMessage'),
        actions: [
          { label: t('common.cancel'), tone: 'default' },
          {
            label: t('chatList.delete.cascadeNo'),
            tone: 'default',
            onClick: () => doDelete(false),
          },
          { label: t('chatList.delete.cascadeYes'), tone: 'danger', onClick: () => doDelete(true) },
        ],
      });
    } else {
      setDialog({
        title: t('chatList.delete.confirmTitle'),
        message: t('chatList.delete.confirmMessage'),
        actions: [
          { label: t('common.cancel'), tone: 'default' },
          { label: t('chatList.delete.confirm'), tone: 'danger', onClick: () => doDelete(false) },
        ],
      });
    }
  };

  const handleRenameSave = async (chatId: string, name: string): Promise<void> => {
    setRenamingChatId(null);
    await renameChat(chatId, name);
  };

  const formatDate = (dateString: string) => {
    const date = new Date(dateString);
    const now = new Date();
    const diffInHours = (now.getTime() - date.getTime()) / (1000 * 60 * 60);
    if (diffInHours < 24) {
      return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } else if (diffInHours < 24 * 7) {
      return date.toLocaleDateString([], { weekday: 'short' });
    } else {
      return date.toLocaleDateString([], { month: 'short', day: 'numeric' });
    }
  };

  // ── Project expansion / creation ──

  const handleSelectFilter = (id: string) => {
    setFilterId(id);
    // Expanding a project also makes it the destination for new chats.
    if (id !== ALL_PROJECTS_FILTER) setCurrentProjectId(id);
    setCreatingProjectInline(false);
  };

  const handleCreateProjectInline = async (name: string): Promise<void> => {
    setCreatingProjectInline(false);
    const project = await createProject(name);
    if (project) {
      setCurrentProjectId(project.id);
      setFilterId(project.id);
    }
  };

  const handleTogglePin = async (chatId: string): Promise<void> => {
    try {
      const response = await fetch(`${getApiBase()}${resourcePaths.chat(chatId)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pinned: !pinnedChats.some((chat) => chat.id === chatId) }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      await refreshChatList(undefined, true);
    } catch (error) {
      console.error('Failed to pin chat:', error);
      setDialog({
        title: t('chatList.pinError'),
        message: t('chatList.pinErrorMessage'),
        actions: [{ label: t('common.cancel'), tone: 'default' }],
      });
    }
  };

  const handleSetArchived = async (chatIds: string[], archived: boolean): Promise<void> => {
    if (chatIds.length === 0) return;
    const ids = new Set(chatIds);
    if (archived) {
      setProjectChats((prev) => prev.filter((chat) => !ids.has(chat.id)));
      evictRetainedAndCachedChats((chat) => ids.has(chat.id));
    } else {
      setArchivedChats((prev) => prev.filter((chat) => !ids.has(chat.id)));
    }
    const results = await Promise.allSettled(
      chatIds.map(async (chatId) => {
        const response = await fetch(`${getApiBase()}${resourcePaths.chat(chatId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ archived }),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
      })
    );
    await Promise.all([
      refreshChatList(undefined, true),
      refreshProjects(),
      filterId !== ALL_PROJECTS_FILTER ? fetchProjectChats(filterId) : undefined,
      archivedOpen ? fetchArchivedChats() : undefined,
    ]);
    if (results.some((result) => result.status === 'rejected')) {
      setDialog({
        title: t('chatList.archiveError'),
        message: t('chatList.archiveErrorMessage'),
        actions: [{ label: t('common.cancel'), tone: 'default' }],
      });
    }
  };

  const handleBulkArchive = (): void => {
    const ids = [...selection.selected];
    clearSelection();
    void handleSetArchived(ids, !ids.every((id) => findChatSummary(id)?.archived));
  };

  // ── Move chat to project ──

  const handleMoveChatToProject = async (chatId: string, projectId: string) => {
    const chat = findChatSummary(chatId);
    if (!chat || chat.projectId === projectId) return;
    const ok = await moveChat(chatId, projectId, chat.projectId);
    if (ok) {
      evictRetainedAndCachedChats((item) => item.id === chatId);
      projectChatCacheRef.current.delete(projectId);
      await Promise.all([
        refreshChatList(undefined, true),
        refreshProjects(),
        filterId !== ALL_PROJECTS_FILTER ? fetchProjectChats(filterId) : undefined,
      ]);
    }
  };

  // ── Render ──

  const platformLabel = (platform?: string | null) => {
    if (!platform) return null;
    if (platform.toLowerCase() === 'cron') return t('chatList.kind.scheduled');
    return platform.toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
  };

  const openChatMenu = (chatId: string, anchor: { x: number; y: number } | { rect: DOMRect }) => {
    // Right-clicking inside a selection acts on the whole selection, as in a file manager.
    // Right-clicking outside it makes that chat the selection instead; with no
    // selection, right-click leaves the list untouched.
    if (selection.selected.has(chatId) && selection.selected.size > 1) {
      setBulkMenu({ anchor, view: 'root' });
      return;
    }
    if (selection.selected.size > 0) {
      setSelection({ selected: new Set([chatId]), anchor: chatId });
    }
    setOpenMenu({ chatId, anchor });
  };

  // Keep row callbacks referentially stable across currentChatId/selectedChatId changes
  // so React.memo on ChatRowItem and ExternalSessionRowItem skips all unaffected rows.
  const rowHandlersRef = useRef({
    cancelPrefetchChat,
    renamingChatId,
    platform,
    handleSelectionClick,
    clearSelection,
    markRead,
    regentConsole,
    loadChat,
    isChatRunning,
    switchToView,
    onOpenChat,
    openChatMenu,
    toggleTreeParent,
    handleRenameSave,
    setRenamingChatId,
    handleAdoptFromSearch,
  });
  rowHandlersRef.current = {
    cancelPrefetchChat,
    renamingChatId,
    platform,
    handleSelectionClick,
    clearSelection,
    markRead,
    regentConsole,
    loadChat,
    isChatRunning,
    switchToView,
    onOpenChat,
    openChatMenu,
    toggleTreeParent,
    handleRenameSave,
    setRenamingChatId,
    handleAdoptFromSearch,
  };

  const handleRowClick = useCallback((chat: ChatSummary, e: React.MouseEvent<HTMLDivElement>) => {
    const h = rowHandlersRef.current;
    h.cancelPrefetchChat();
    if (h.renamingChatId) return;
    const intent = selectionIntent(e, h.platform);
    if (intent === 'ignore') return;
    if (intent !== 'replace') {
      h.handleSelectionClick(chat.id, intent);
      return;
    }
    h.clearSelection();
    h.markRead(chat.id);
    if (h.regentConsole && openBesideRegent(chat.id)) return;
    pickedInSidebarRef.current = chat.id;
    h.loadChat(
      chat.id,
      h.isChatRunning(chat.id, chat.isRunning)
        ? { force: true }
        : { authoritative: true, preferFreshCache: true }
    );
    if (h.switchToView) h.switchToView('chat');
    h.onOpenChat?.();
  }, []);

  const handleRowContextMenu = useCallback(
    (chatId: string, e: React.MouseEvent<HTMLDivElement>) => {
      const h = rowHandlersRef.current;
      if (h.renamingChatId) return;
      e.preventDefault();
      e.stopPropagation();
      const rect = e.currentTarget.getBoundingClientRect();
      h.openChatMenu(
        chatId,
        freshPointerPoint(e) ?? { x: rect.left + 16, y: rect.top + rect.height / 2 }
      );
    },
    []
  );

  const handleOpenRowMenu = useCallback(
    (chatId: string, e: React.MouseEvent<HTMLButtonElement>) => {
      e.stopPropagation();
      rowHandlersRef.current.openChatMenu(chatId, {
        rect: e.currentTarget.getBoundingClientRect(),
      });
    },
    []
  );

  const handleToggleTreeParentStable = useCallback((chatId: string, expanded: boolean) => {
    rowHandlersRef.current.toggleTreeParent(chatId, expanded);
  }, []);

  const handleRenameSaveStable = useCallback((chatId: string, name: string) => {
    void rowHandlersRef.current.handleRenameSave(chatId, name);
  }, []);

  const handleRenameCancelStable = useCallback(() => {
    rowHandlersRef.current.setRenamingChatId(null);
  }, []);

  const handleAdoptExternalStable = useCallback(
    (ext: DiscoveredExternalSession, targetProjectId?: string | null) => {
      void rowHandlersRef.current.handleAdoptFromSearch(ext, targetProjectId);
    },
    []
  );

  const renderChatRow = (
    chat: ChatSummary,
    showProject = false,
    nested = false,
    compact = false,
    treeRow?: ChatTreeRow,
    isLastRowInGroup = true
  ) => {
    const unread = unreadMessages(chat);
    const chatKind = getChatKind(chat);
    const depth = treeRow?.depth ?? 0;
    const visualDepth = treeRow?.visualDepth ?? 0;
    const relatedChatId = chat.parentChatId ?? chat.forkedFromChatId;
    const parentTitle =
      treeRow?.parentTitle ??
      (relatedChatId
        ? (filteredChats.find((item) => item.id === relatedChatId)?.title ??
          chats.find((item) => item.id === relatedChatId)?.title ??
          chat.forkedFromChatTitle ??
          null)
        : null);
    const activeTreeChildren =
      treeChildrenByParent.get(chat.id) ?? knownTreeChildrenByParent.get(chat.id) ?? [];
    const hasChildren = treeRow ? treeRow.hasChildren : activeTreeChildren.length > 0;
    const descendantCount = treeRow ? treeRow.descendantCount : activeTreeChildren.length;
    const childrenExpanded = treeRow ? treeRow.isExpanded : false;
    const activeChildrenLookup = treeChildrenByParent.has(chat.id)
      ? treeChildrenByParent
      : knownTreeChildrenByParent;
    const collapsedChildStatus =
      hasChildren && !childrenExpanded
        ? getCollapsedTreeStatus(
            chat.id,
            activeChildrenLookup,
            (member) =>
              chatsNeedingInput.get(member.id) ??
              (isChatRunning(member.id, member.isRunning) ? 'running' : null)
          )
        : null;
    const running = isChatRunning(chat.id, chat.isRunning);
    const status =
      chatsNeedingInput.get(chat.id) ?? collapsedChildStatus ?? (running ? 'running' : null);
    const ancestorHasNextMask = treeRow
      ? treeRow.ancestorHasNext.map((hasNext) => (hasNext ? '1' : '0')).join('')
      : '';

    return (
      <ChatRowItem
        key={chat.id}
        chat={chat}
        chatKind={chatKind}
        showProject={showProject}
        nested={nested}
        compact={compact}
        isActive={activeChatId === chat.id}
        isSelected={selection.selected.has(chat.id)}
        isUnreadRow={isUnread(chat)}
        unread={unread}
        isLocated={locatedChatId === chat.id}
        isRenaming={renamingChatId === chat.id}
        menuOpen={openMenu?.chatId === chat.id}
        hasSearchQuery={Boolean(localSearchQuery.trim())}
        status={status}
        isRunning={running}
        parentTitle={parentTitle}
        hasChildren={hasChildren}
        descendantCount={descendantCount}
        childrenExpanded={childrenExpanded}
        hasForkDescendant={Boolean(treeRow?.hasForkDescendant)}
        depth={depth}
        visualDepth={visualDepth}
        relation={treeRow?.relation ?? null}
        clamped={Boolean(treeRow?.clamped)}
        isLastSibling={Boolean(treeRow?.isLastSibling)}
        ancestorHasNextMask={ancestorHasNextMask}
        isLastRowInGroup={isLastRowInGroup}
        formattedDate={formatDate(chat.updatedAt)}
        platformDisplayLabel={platformLabel(chat.platform)}
        onMouseEnterChat={schedulePrefetchChat}
        onMouseLeaveChat={cancelPrefetchChat}
        onClickChat={handleRowClick}
        onContextMenuChat={handleRowContextMenu}
        onOpenRowMenu={handleOpenRowMenu}
        onToggleTreeParent={handleToggleTreeParentStable}
        onRenameSave={handleRenameSaveStable}
        onRenameCancel={handleRenameCancelStable}
      />
    );
  };

  const renderExternalSessionRow = (
    ext: DiscoveredExternalSession,
    targetProjectId?: string | null,
    nested = true
  ) => (
    <ExternalSessionRowItem
      key={`ext:${ext.agent_id}:${ext.session_id}`}
      ext={ext}
      targetProjectId={targetProjectId}
      nested={nested}
      busy={adoptingExternalIds.has(ext.session_id)}
      formattedDate={ext.updated_at ? formatDate(ext.updated_at) : ''}
      onAdopt={handleAdoptExternalStable}
    />
  );

  const renderListSkeleton = () => (
    <div
      className="h-full bg-white dark:bg-zinc-800"
      role="status"
      aria-label={t('common.loading')}
    >
      <div className="border-b border-neutral-200 p-3 dark:border-zinc-700">
        <div className="h-10 animate-pulse border-2 border-neutral-300 bg-neutral-100 dark:border-zinc-600 dark:bg-zinc-700" />
      </div>
      <div className="flex items-center justify-between px-3 py-2">
        <div className="h-2.5 w-16 animate-pulse bg-neutral-200 dark:bg-zinc-700" />
        <div className="h-2.5 w-5 animate-pulse bg-neutral-100 dark:bg-zinc-700/70" />
      </div>
      <div className="border-t border-neutral-200 dark:border-zinc-700">
        {[...Array(6)].map((_, i) => (
          <SidebarRowSkeleton key={i} />
        ))}
      </div>
    </div>
  );

  if (loadingChats) {
    return renderListSkeleton();
  }

  const filteredTotal =
    filterId === ALL_PROJECTS_FILTER ? chatKindTotals.you || chatTotal : projectChatKindTotals.you;
  const loadedYouCount = filteredChats.filter((c) => getChatKind(c) === 'you').length;
  const remaining =
    filterId === ALL_PROJECTS_FILTER
      ? Math.max(0, filteredTotal - loadedYouCount)
      : projectHasMore
        ? Math.max(0, filteredTotal - loadedYouCount)
        : 0;
  const loadMoreButton =
    remaining > 0 ? (
      <button
        type="button"
        onClick={() => void handleLoadMore()}
        disabled={loadingMoreProjectChats}
        className="w-full py-2.5 border-t border-neutral-200 dark:border-zinc-700 text-[10px] font-extrabold uppercase text-neutral-500 hover:bg-neutral-50 hover:text-brutal-black dark:hover:bg-zinc-700 dark:hover:text-white disabled:opacity-50"
      >
        {loadingMoreProjectChats
          ? t('chatList.loadingMore')
          : t('chatList.loadMore', { count: remaining })}
      </button>
    ) : null;
  const projectLabel = (project: Project): string =>
    project.slug === INBOUND_PROJECT_SLUG ? t('chatList.sources.inbound') : project.name;
  const renderSourceGroup = <T,>(
    sourceGroup: ChatSourceGroup<T>,
    renderItem: (item: T) => React.ReactNode
  ): React.ReactNode => {
    const folded = foldedSources.has(sourceGroup.key);
    const kindLabel = chatSourceKindLabel(sourceGroup.source, t);
    return (
      <div key={sourceGroup.key}>
        <button
          type="button"
          aria-expanded={!folded}
          onClick={() =>
            setFoldedSources((current) => {
              const next = new Set(current);
              if (!next.delete(sourceGroup.key)) next.add(sourceGroup.key);
              return next;
            })
          }
          className="flex min-h-7 w-full items-center gap-1.5 pl-4 pr-2 py-1 text-left outline-hidden hover:bg-neutral-100 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brutal-blue dark:hover:bg-zinc-700"
        >
          <span className="shrink-0 text-neutral-400 dark:text-neutral-500">
            <ChatSourceIcon source={sourceGroup.source} />
          </span>
          <span className="min-w-0 truncate text-[11px] font-medium text-neutral-600 dark:text-neutral-300">
            {chatSourceName(sourceGroup.source, t)}
          </span>
          {kindLabel && (
            <span className="shrink-0 text-[10px] text-neutral-400 dark:text-neutral-500">
              {kindLabel}
            </span>
          )}
          <span className="shrink-0 text-[10px] tabular-nums text-neutral-400 dark:text-neutral-500">
            {sourceGroup.items.length}
          </span>
          <ChevronRightIcon
            aria-hidden="true"
            className={`ml-auto h-3 w-3 shrink-0 text-neutral-400 transition-transform ${folded ? '' : 'rotate-90'}`}
          />
        </button>
        {!folded && <div className="pl-3">{sourceGroup.items.map(renderItem)}</div>}
      </div>
    );
  };
  const isSearching = localSearchQuery.trim().length > 0;
  const projectUnread = (project: Project): number =>
    Object.entries(project.unreadChatCounts ?? {}).reduce(
      (total, [chatId, count]) => total + (chatId === visibleChatId ? 0 : count),
      0
    );

  const openChatById = (chatId: string): void => {
    pickedInSidebarRef.current = chatId;
    markRead(chatId);
    const chat = allKnownChats.get(chatId);
    loadChat(
      chatId,
      isChatRunning(chatId, chat?.isRunning)
        ? { force: true }
        : { authoritative: true, preferFreshCache: true }
    );
    if (switchToView) switchToView('chat');
    onOpenChat?.();
  };

  const openNewChat = (): void => {
    beginNewChat();
    if (switchToView) switchToView('chat');
    onOpenChat?.();
  };

  // The chat row is created lazily on the first message. Point that creation at
  // this project before opening the draft, including for Home and Social.
  const startChatInProject = (projectId: string): void => {
    setFilterId(projectId);
    setCurrentProjectId(projectId);
    beginNewChat();
    if (switchToView) switchToView('chat');
    onOpenChat?.();
  };

  exitRegentRef.current = () => {
    const previous = chatBeforeRegentRef.current;
    // Off the chat view, leaving Regent only changes the sidebar.
    if (!regentOpen) {
      if (previous) {
        const chat = chats.find((item) => item.id === previous);
        loadChat(
          previous,
          isChatRunning(previous, chat?.isRunning)
            ? { force: true }
            : { authoritative: true, preferFreshCache: true }
        );
      } else beginNewChat();
      return;
    }
    if (previous) openChatById(previous);
    else openNewChat();
  };

  // Behind Regent's queue, projects stay one click away instead of dimmed.
  const regentRestClass = regentConsole
    ? regentProjectsOpen
      ? ''
      : 'hidden'
    : `regent-dimmable ${regentOpen ? 'regent-dimmed' : ''}`;

  return (
    <div
      ref={sidebarBoundsRef}
      // Focusable so clicks in the sidebar give it keyboard focus for select-all.
      tabIndex={-1}
      className="flex flex-col h-full min-h-0 overflow-hidden relative outline-hidden"
    >
      {showRefreshIndicator && (
        <div className="absolute top-0 left-0 right-0 z-20 pointer-events-none">
          <div className="h-1 bg-brutal-blue animate-brutal-blink"></div>
        </div>
      )}

      <div className="flex flex-1 min-h-0 flex-col overflow-hidden bg-white dark:bg-zinc-800">
        <div className="flex shrink-0 flex-col">
          {/* Regent stays pinned above the scroll list in every mode. In desktop
              Regent console mode the big 3D hero folds smoothly in place as you
              scroll, and a pinned Threads / Projects switcher keeps all projects
              one click away without scrolling to the bottom. */}
          {!isSearching && (
            <div className="order-0 border-b border-neutral-200 px-1.5 pt-1.5 pb-1.5 dark:border-zinc-700">
              <FocalAgentCardView
                status={focalStatus}
                active={regentConsole || regentOpen}
                collapsed={regentConsole ? regentHeroCollapsed : false}
                onToggleCollapsed={regentConsole ? toggleRegentHeroCollapsed : undefined}
                onOpen={openChatById}
                onExit={regentConsole ? () => exitRegentRef.current() : undefined}
                onReturn={
                  regentConsole && !regentOpen ? () => openChatById(FOCAL_CHAT_ID) : undefined
                }
              />
            </div>
          )}
          {!isSearching && regentConsole && (
            <div className="border-b border-neutral-200 bg-white px-2 py-1.5 dark:border-zinc-700 dark:bg-zinc-800">
              <BrutalSegmentedTabs<'threads' | 'projects'>
                tabs={regentLeftTabs}
                value={regentProjectsOpen ? 'projects' : 'threads'}
                onChange={(mode) => {
                  setRegentLeftMode(mode);
                  scrollAreaRef.current?.scrollTo({ top: 0 });
                }}
                className="w-full"
                tabClassName="flex-1 px-2 py-1 text-[11px] font-semibold"
              />
            </div>
          )}
          {!isSearching && !regentConsole && (
            <nav
              aria-label={t('chatList.sections.navigation')}
              className={`order-0 px-1.5 pt-1 pb-1 regent-dimmable ${regentOpen ? 'regent-dimmed' : ''}`}
            >
              <button
                type="button"
                aria-current={activeView === 'mailbox' ? 'page' : undefined}
                onClick={() => (onOpenView ? onOpenView('mailbox') : onOpenAutomation?.())}
                className={sidebarNavRowClass(activeView === 'mailbox')}
              >
                <InboxStackIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="flex-1 truncate">{t('nav.mailbox')}</span>
                {mailboxUnread > 0 ? (
                  <CountBadge
                    count={mailboxUnread}
                    aria-label={t('mailboxView.unreadCount', { count: String(mailboxUnread) })}
                  />
                ) : null}
              </button>
              <button
                type="button"
                aria-current={activeView === 'circles' ? 'page' : undefined}
                onClick={() => onOpenView?.('circles')}
                className={sidebarNavRowClass(activeView === 'circles')}
              >
                <UserGroupIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="flex-1 truncate">{t('nav.circles')}</span>
                {circlesUnread > 0 ? (
                  <CountBadge
                    count={circlesUnread}
                    aria-label={t('circles.unread', { count: String(circlesUnread) })}
                  />
                ) : null}
              </button>
              <button
                type="button"
                aria-current={activeView === 'memory' ? 'page' : undefined}
                onClick={() => onOpenView?.('memory')}
                className={sidebarNavRowClass(activeView === 'memory')}
              >
                <CircleStackIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="flex-1 truncate">{t('nav.memory')}</span>
              </button>
              <button
                type="button"
                aria-current={activeView === 'skills' ? 'page' : undefined}
                onClick={() => onOpenView?.('skills')}
                className={sidebarNavRowClass(activeView === 'skills')}
              >
                <PuzzlePieceIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="flex-1 truncate">{t('nav.plugins')}</span>
              </button>
              <button
                type="button"
                aria-current={activeView === 'artifacts' ? 'page' : undefined}
                onClick={() => onOpenView?.('artifacts')}
                className={sidebarNavRowClass(activeView === 'artifacts')}
              >
                <RectangleStackIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="flex-1 truncate">{t('nav.artifacts')}</span>
              </button>
            </nav>
          )}
          {/* New chat and Search sit just above the projects, at full strength even
                while Regent's chat dims the rest. Search opens right under its row,
                and this block keeps its place while results replace the list, so
                the input keeps focus as the first keystroke turns searching on. */}
          {/* On Regent's queue both live in the icon row below; only an open search stays here. */}
          <div
            className={`chat-list-actions order-0 flex items-center gap-1 border-t border-neutral-200 px-1.5 py-1 dark:border-zinc-700 ${regentConsole ? 'hidden' : ''}`}
          >
            <button
              type="button"
              onClick={openNewChat}
              className={`${sidebarNavRowClass(false)} min-w-0 flex-1`}
            >
              <PencilSquareIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span className="flex-1 truncate">{t('chatList.newChat')}</span>
            </button>
            <button
              type="button"
              onClick={() => onSearchOpenChange?.(true)}
              aria-label={t('chatList.search')}
              title={mobile ? t('chatList.search') : `${t('chatList.search')} (Ctrl+K)`}
              className={`${sidebarNavRowClass(searchOpen)} w-auto! shrink-0 justify-center`}
            >
              <MagnifyingGlassIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
            </button>
          </div>
        </div>
        <div
          ref={scrollAreaRef}
          className="flex-1 min-h-0 overflow-y-auto overscroll-contain scrollbar-thin scrollbar-stable"
        >
          {isSearching ? (
            <section>
              <div className="flex items-center justify-between px-3 py-2 border-y-2 border-brutal-black bg-white dark:bg-zinc-800">
                <h2 className="text-[10px] font-extrabold uppercase tracking-[0.16em] text-neutral-400 dark:text-neutral-500">
                  {t('chatList.sections.searchResults')}
                </h2>
                <span className="text-[10px] font-bold tabular-nums text-neutral-500 dark:text-neutral-400">
                  {chatTotal}
                </span>
              </div>
              {chats.length === 0 && externalSearchSessions.length === 0 ? (
                <div className="px-6 py-10 text-center">
                  <RobotAvatar variant="ghost" />
                  <p className="mt-3 text-xs font-extrabold uppercase text-brutal-black dark:text-white">
                    {t('chatList.empty.noResultsTitle')}
                  </p>
                  <p className="mt-1 text-[10px] text-neutral-500 dark:text-neutral-400">
                    {t('chatList.empty.noResultsDesc')}
                  </p>
                </div>
              ) : (
                <div>{chats.map((chat) => renderChatRow(chat, true))}</div>
              )}
              {chatTotal > chats.length && (
                <button
                  type="button"
                  onClick={() => void loadMoreChats()}
                  disabled={loadingMoreChats}
                  className="w-full py-3 border-t border-neutral-200 dark:border-zinc-700 text-[10px] font-extrabold uppercase text-neutral-500 hover:bg-neutral-50 hover:text-brutal-black dark:hover:bg-zinc-700 dark:hover:text-white disabled:opacity-50"
                >
                  {loadingMoreChats
                    ? t('chatList.loadingMore')
                    : t('chatList.loadMore', { count: chatTotal - chats.length })}
                </button>
              )}
              {externalSearchSessions.length > 0 && (
                <div className="mt-1">
                  <div className="flex items-center justify-between px-3 py-1.5 border-y border-neutral-200 dark:border-zinc-700 bg-neutral-50 dark:bg-zinc-800/80">
                    <h3 className="text-[10px] font-extrabold uppercase tracking-[0.14em] text-neutral-400 dark:text-neutral-500">
                      {t('chatList.sections.externalSessions')}
                    </h3>
                    <span className="text-[10px] font-bold tabular-nums text-neutral-500 dark:text-neutral-400">
                      {externalSearchSessions.length}
                    </span>
                  </div>
                  <div className="divide-y divide-neutral-200/70 dark:divide-zinc-700/70">
                    {externalSearchSessions.map((ext) => {
                      const busy = adoptingExternalIds.has(ext.session_id);
                      const folderName = ext.cwd
                        ? ext.cwd
                            .replace(/[\\/]+$/, '')
                            .split(/[\\/]/)
                            .pop() || ext.cwd
                        : '';
                      return (
                        <button
                          key={`${ext.agent_id}:${ext.session_id}`}
                          type="button"
                          disabled={busy}
                          onClick={() => void handleAdoptFromSearch(ext)}
                          className="w-full text-left px-3.5 py-2.5 hover:bg-neutral-100 dark:hover:bg-zinc-700/60 transition-colors disabled:opacity-50"
                        >
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center text-neutral-500 dark:text-neutral-400">
                              <AcpAgentIcon id={ext.agent_id} className="w-3.5 h-3.5 shrink-0" />
                            </span>
                            <span className="min-w-0 flex-1 truncate text-xs font-medium text-neutral-800 dark:text-neutral-100">
                              {ext.title}
                            </span>
                            <span className="shrink-0 px-1.5 py-0.5 text-[9px] font-extrabold uppercase tracking-wider border border-brutal-black dark:border-zinc-500 bg-white dark:bg-zinc-800 text-brutal-black dark:text-neutral-200">
                              {busy ? t('newChat.acp.adopting') : t('newChat.acp.adoptAction')}
                            </span>
                          </div>
                          <div className="mt-1 flex items-center gap-1.5 text-[10px] font-mono text-neutral-400 dark:text-neutral-500 truncate">
                            <span>{formatAcpAgentName(ext.agent_id)}</span>
                            <span>· {ext.session_id.slice(0, 8)}</span>
                            {folderName && <span className="truncate">· {folderName}</span>}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </section>
          ) : (
            <>
              {regentConsole && !regentProjectsOpen && (
                <RegentQueue
                  onOpenChat={(chatId) => {
                    if (openBesideRegent(chatId)) return;
                    // Marked before the switch, so the header offers the way back.
                    markOpenedFromRegent(chatId);
                    openChatById(chatId);
                  }}
                  onNewChat={openNewChat}
                />
              )}
              {pinnedChats.length > 0 && (
                <section className={`order-0 px-1.5 pb-2 pt-1 ${regentRestClass}`}>
                  <h2 className="px-1.5 py-2 text-[9px] font-bold uppercase tracking-[0.12em] text-neutral-400 dark:text-neutral-500">
                    {t('chatList.pinnedChats')}
                  </h2>
                  <div>{pinnedChats.map((chat) => renderChatRow(chat, true, false, true))}</div>
                </section>
              )}
              <section
                className={`relative order-1 ${pinnedChats.length > 0 ? 'pt-2' : 'border-t border-neutral-200 dark:border-zinc-700'} ${regentRestClass}`}
              >
                <div
                  ref={organizationMenuRef}
                  className="group/hdr relative flex items-center justify-between px-3 py-2"
                >
                  <h2 className="text-[10px] font-extrabold uppercase tracking-[0.16em] text-neutral-400 dark:text-neutral-500">
                    {regentConsole ? (
                      <span>
                        {organization === 'projects'
                          ? t('chatList.sections.projects')
                          : organization === 'agents'
                            ? t('chatList.sections.agents')
                            : t('chatList.sections.chats')}
                      </span>
                    ) : organization === 'projects' ? (
                      t('chatList.sections.projects')
                    ) : organization === 'agents' ? (
                      t('chatList.sections.agents')
                    ) : (
                      t('chatList.sections.chats')
                    )}
                  </h2>
                  <div
                    className={`flex items-center gap-0.5 transition-opacity ${mobile || organizationMenuOpen ? 'opacity-100' : 'opacity-0 group-hover/hdr:opacity-100 focus-within:opacity-100'}`}
                  >
                    <button
                      type="button"
                      onClick={() => setOrganizationMenuOpen((value) => !value)}
                      className="flex h-6 w-6 items-center justify-center text-neutral-500 hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white"
                      title={t('chatList.organization.title')}
                      aria-label={t('chatList.organization.title')}
                      aria-expanded={organizationMenuOpen}
                    >
                      <MoreActionsIcon />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        if (organization !== 'projects') {
                          beginNewChat();
                          if (switchToView) switchToView('chat');
                          onOpenChat?.();
                          return;
                        }
                        setCreatingProjectInline(true);
                      }}
                      className="w-6 h-6 flex items-center justify-center text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white transition-colors"
                      title={
                        organization !== 'projects'
                          ? t('chatList.newChat')
                          : t('chatList.newProject')
                      }
                      aria-label={
                        organization !== 'projects'
                          ? t('chatList.newChat')
                          : t('chatList.newProject')
                      }
                    >
                      <PlusIcon className="w-4 h-4 stroke-3" />
                    </button>
                  </div>
                  {organizationMenuOpen && (
                    <div
                      role="menu"
                      className="absolute right-3 top-8 z-30 min-w-[180px] border border-neutral-200 bg-white py-1 shadow-md dark:border-zinc-700 dark:bg-zinc-800"
                    >
                      <div className="px-3 py-1.5 text-[9px] font-extrabold uppercase tracking-[0.14em] text-neutral-400 dark:text-neutral-500">
                        {t('chatList.organization.title')}
                      </div>
                      {(['projects', 'agents', 'list'] as const).map((mode) => (
                        <button
                          key={mode}
                          type="button"
                          role="menuitemradio"
                          aria-checked={organization === mode}
                          onClick={() => selectOrganization(mode)}
                          className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-medium text-neutral-800 hover:bg-neutral-100 dark:text-neutral-100 dark:hover:bg-zinc-700"
                        >
                          <span className="flex h-4 w-4 items-center justify-center">
                            {organization === mode && (
                              <CheckIcon className="h-4 w-4 stroke-[2.5]" />
                            )}
                          </span>
                          {mode === 'projects'
                            ? t('chatList.organization.byProject')
                            : mode === 'agents'
                              ? t('chatList.organization.byAgent')
                              : t('chatList.organization.singleList')}
                        </button>
                      ))}
                      <div role="separator" className="my-1 h-px bg-neutral-200 dark:bg-zinc-700" />
                      <button
                        type="button"
                        role="menuitemcheckbox"
                        aria-checked={archivedOpen}
                        onClick={() => {
                          setArchivedOpen((open) => !open);
                          setOrganizationMenuOpen(false);
                        }}
                        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-medium text-neutral-800 hover:bg-neutral-100 dark:text-neutral-100 dark:hover:bg-zinc-700"
                      >
                        <span className="flex h-4 w-4 items-center justify-center">
                          {archivedOpen && <CheckIcon className="h-4 w-4 stroke-[2.5]" />}
                        </span>
                        <span className="flex-1">{t('chatList.showArchived')}</span>
                        <span className="text-[10px] tabular-nums text-neutral-400">
                          {archivedCount}
                        </span>
                      </button>
                    </div>
                  )}
                </div>

                {organization === 'projects' ? (
                  <>
                    {creatingProjectInline && (
                      <div className="flex items-center px-3 pb-2">
                        <SidebarRenameInput
                          saveLabel={t('chatList.rename.confirm')}
                          cancelLabel={t('chatList.rename.cancel')}
                          initialValue=""
                          ariaLabel={t('chatList.newProjectPlaceholder')}
                          placeholder={t('chatList.newProjectPlaceholder')}
                          autoFocus={!mobile}
                          onSave={(name) => void handleCreateProjectInline(name)}
                          onCancel={() => setCreatingProjectInline(false)}
                        />
                      </div>
                    )}

                    <div className="space-y-0.5 px-2 pb-2">
                      {sortedProjects.map((project) => {
                        const isOpen = filterId === project.id;
                        const unread = projectUnread(project);
                        const projectStatus = !isOpen
                          ? (projectStatuses.get(project.id) ?? null)
                          : null;
                        const isRenaming = renamingProjectId === project.id;
                        return (
                          <div key={project.id}>
                            <div
                              onContextMenu={(event) => {
                                if (isRenaming) return;
                                event.preventDefault();
                                // Keep the open menu's own contextmenu listener from closing it.
                                event.stopPropagation();
                                const rect = event.currentTarget.getBoundingClientRect();
                                setProjectMenu({
                                  projectId: project.id,
                                  anchor: freshPointerPoint(event) ?? {
                                    x: rect.left + 16,
                                    y: rect.top + rect.height / 2,
                                  },
                                });
                              }}
                              className={`group/proj relative grid min-h-8 grid-cols-[minmax(0,1fr)_24px_24px] transition-colors hover:bg-neutral-100 dark:hover:bg-zinc-700`}
                            >
                              {isRenaming ? (
                                <div className="col-span-3 flex items-center px-2 py-1">
                                  <SidebarRenameInput
                                    saveLabel={t('chatList.rename.confirm')}
                                    cancelLabel={t('chatList.rename.cancel')}
                                    initialValue={project.name}
                                    ariaLabel={t('chatList.rename.placeholder')}
                                    autoFocus={!mobile}
                                    onSave={(name) => {
                                      setRenamingProjectId(null);
                                      void renameProject(project.id, name);
                                    }}
                                    onCancel={() => setRenamingProjectId(null)}
                                  />
                                </div>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    aria-expanded={isOpen}
                                    aria-current={isOpen ? 'true' : undefined}
                                    onClick={() =>
                                      isOpen
                                        ? setFilterId(ALL_PROJECTS_FILTER)
                                        : handleSelectFilter(project.id)
                                    }
                                    className="min-w-0 flex items-center gap-1.5 px-2 py-1.5 text-left outline-hidden focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brutal-blue"
                                  >
                                    {isOpen ? (
                                      <FolderOpenIcon
                                        aria-hidden="true"
                                        className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-neutral-400"
                                      />
                                    ) : (
                                      <FolderIcon
                                        aria-hidden="true"
                                        className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                                      />
                                    )}
                                    <span
                                      className={`min-w-0 truncate text-[11px] ${unread > 0 ? 'font-extrabold text-brutal-black dark:text-white' : 'font-medium text-neutral-500 dark:text-neutral-400'}`}
                                    >
                                      {projectLabel(project)}
                                    </span>
                                    {!isOpen && unread > 0 && (
                                      <CountBadge
                                        count={unread}
                                        aria-label={t('chatList.labels.unreadCount', {
                                          count: unread,
                                        })}
                                        title={t('chatList.labels.unreadCount', { count: unread })}
                                      />
                                    )}
                                    {mobile && projectStatus && (
                                      <span className="ml-auto flex shrink-0 items-center pr-1">
                                        <ChatStatusMark status={projectStatus} />
                                      </span>
                                    )}
                                  </button>
                                  <span className="relative flex items-center justify-center">
                                    <button
                                      type="button"
                                      aria-label={t('chatList.menu.title')}
                                      title={t('chatList.menu.title')}
                                      onClick={(event) => {
                                        event.stopPropagation();
                                        const rect = event.currentTarget.getBoundingClientRect();
                                        setProjectMenu({
                                          projectId: project.id,
                                          anchor: { rect },
                                        });
                                      }}
                                      className={`absolute inset-0 flex items-center justify-center hover:bg-neutral-200 dark:hover:bg-zinc-600 ${projectMenu?.projectId === project.id ? 'opacity-100' : 'opacity-0 group-hover/proj:opacity-100 focus:opacity-100'}`}
                                    >
                                      <MoreActionsIcon />
                                    </button>
                                  </span>
                                  <span className="relative flex items-center justify-center">
                                    <button
                                      type="button"
                                      aria-label={t('chatList.newChatInProject', {
                                        name: projectLabel(project),
                                      })}
                                      title={t('chatList.newChatInProject', {
                                        name: projectLabel(project),
                                      })}
                                      onClick={(event) => {
                                        event.stopPropagation();
                                        startChatInProject(project.id);
                                      }}
                                      className={`absolute inset-0 flex items-center justify-center text-neutral-500 hover:bg-neutral-200/70 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white transition-colors ${mobile ? 'opacity-100' : 'opacity-0 group-hover/proj:opacity-100 focus:opacity-100'}`}
                                    >
                                      <PencilSquareIcon
                                        className="h-3.5 w-3.5"
                                        aria-hidden="true"
                                      />
                                    </button>
                                  </span>
                                  {!mobile && projectStatus && (
                                    <span
                                      className={`pointer-events-none absolute right-2 top-1/2 flex -translate-y-1/2 items-center transition-opacity ${
                                        projectMenu?.projectId === project.id
                                          ? 'opacity-0'
                                          : 'group-hover/proj:opacity-0 group-focus-within/proj:opacity-0'
                                      }`}
                                    >
                                      <ChatStatusMark status={projectStatus} />
                                    </span>
                                  )}
                                </>
                              )}
                            </div>

                            {isOpen && (
                              <div>
                                {loadingProjectChats ||
                                (projectListPending &&
                                  !projectChatCacheRef.current.has(project.id)) ? (
                                  renderListSkeleton()
                                ) : visibleChats.length === 0 &&
                                  (externalByProject.get(project.id)?.length ?? 0) === 0 ? (
                                  <div className="px-4 py-6 text-center">
                                    <p className="text-[10px] font-bold uppercase text-neutral-400">
                                      {t('chatList.empty.noChatsTitle')}
                                    </p>
                                    <button
                                      type="button"
                                      onClick={() => startChatInProject(project.id)}
                                      className="mt-3 inline-flex items-center gap-1 border border-zinc-900 bg-zinc-900 px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-wide text-white hover:bg-zinc-800 dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-white transition-colors"
                                    >
                                      <PlusIcon
                                        className="h-3.5 w-3.5 stroke-3"
                                        aria-hidden="true"
                                      />
                                      {t('chatList.newChat')}
                                    </button>
                                  </div>
                                ) : project.slug === INBOUND_PROJECT_SLUG ? (
                                  <>
                                    {groupBySource(chatDisplayGroups, (group) => group.lead).map(
                                      (sourceGroup) =>
                                        renderSourceGroup(sourceGroup, (group) =>
                                          group.treeRows.map((treeRow, idx) =>
                                            renderChatRow(
                                              treeRow.chat,
                                              false,
                                              true,
                                              false,
                                              treeRow,
                                              idx === group.treeRows.length - 1
                                            )
                                          )
                                        )
                                    )}
                                    {(externalByProject.get(project.id) ?? []).map((ext) =>
                                      renderExternalSessionRow(ext, project.id, true)
                                    )}
                                    {loadMoreButton}
                                  </>
                                ) : (
                                  <>
                                    {[
                                      ...chatDisplayGroups.map((group) => ({
                                        time: group.time,
                                        nodes: group.treeRows.map((treeRow, idx) =>
                                          renderChatRow(
                                            treeRow.chat,
                                            false,
                                            true,
                                            false,
                                            treeRow,
                                            idx === group.treeRows.length - 1
                                          )
                                        ),
                                      })),
                                      ...(externalByProject.get(project.id) ?? []).map((ext) => ({
                                        time:
                                          (ext.mtime ? ext.mtime * 1000 : 0) ||
                                          Date.parse(ext.updated_at || '') ||
                                          0,
                                        nodes: [renderExternalSessionRow(ext, project.id, true)],
                                      })),
                                    ]
                                      .sort((a, b) => b.time - a.time)
                                      .flatMap((entry) => entry.nodes)}
                                    {loadMoreButton}
                                  </>
                                )}
                              </div>
                            )}
                            {!isOpen &&
                              (keptTreeRowsByProject.get(project.id) ?? []).map(
                                (treeRow, idx, rows) =>
                                  renderChatRow(
                                    treeRow.chat,
                                    false,
                                    true,
                                    false,
                                    treeRow,
                                    idx === rows.length - 1
                                  )
                              )}
                          </div>
                        );
                      })}
                    </div>
                  </>
                ) : organization === 'agents' ? (
                  <div className="space-y-0.5 px-2 pb-2">
                    {agentBuckets.map(({ agentKey, chats: bucketChats, external, groups }) => {
                      const isOpen = expandedAgentId === agentKey;
                      const label = agentKey === 'suzent' ? 'Suzent' : formatAcpAgentName(agentKey);
                      const totalCount = bucketChats.length + external.length;
                      let bucketStatus: ActiveChatStatus | null = null;
                      if (!isOpen) {
                        for (const group of groups) {
                          if (hasDescendant(group.lead.id, currentChatId)) {
                            continue;
                          }
                          const leadStatus =
                            chatsNeedingInput.get(group.lead.id) ??
                            (isChatRunning(group.lead.id, group.lead.isRunning) ? 'running' : null);
                          const subtreeStatus = getCollapsedTreeStatus(
                            group.lead.id,
                            treeChildrenByParent,
                            (member) =>
                              chatsNeedingInput.get(member.id) ??
                              (isChatRunning(member.id, member.isRunning) ? 'running' : null)
                          );
                          bucketStatus = pickHigherChatStatus(
                            bucketStatus,
                            pickHigherChatStatus(leadStatus, subtreeStatus)
                          );
                        }
                      }
                      return (
                        <div key={agentKey}>
                          <button
                            type="button"
                            aria-expanded={isOpen}
                            onClick={() =>
                              setExpandedAgentId((prev) => (prev === agentKey ? '' : agentKey))
                            }
                            className="w-full flex items-center justify-between gap-1.5 px-2 py-1.5 text-left transition-colors hover:bg-neutral-100 dark:hover:bg-zinc-700"
                          >
                            <span className="min-w-0 flex items-center gap-1.5">
                              {agentKey === 'suzent' ? (
                                <SparklesIcon className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-neutral-400" />
                              ) : (
                                <span className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center text-neutral-500 dark:text-neutral-400">
                                  <AcpAgentIcon id={agentKey} className="h-3.5 w-3.5 shrink-0" />
                                </span>
                              )}
                              <span className="truncate text-[11px] font-medium text-neutral-600 dark:text-neutral-300">
                                {label}
                              </span>
                            </span>
                            <span className="flex items-center gap-1.5 text-[10px] font-bold tabular-nums text-neutral-400 dark:text-neutral-500">
                              {bucketStatus && <ChatStatusMark status={bucketStatus} />}
                              {totalCount}
                              <ChevronRightIcon
                                className={`h-3 w-3 transition-transform ${isOpen ? 'rotate-90' : ''}`}
                              />
                            </span>
                          </button>
                          {isOpen ? (
                            <div>
                              {[
                                ...groups.map((group) => ({
                                  time: group.time,
                                  nodes: group.treeRows.map((treeRow, idx) =>
                                    renderChatRow(
                                      treeRow.chat,
                                      true,
                                      true,
                                      false,
                                      treeRow,
                                      idx === group.treeRows.length - 1
                                    )
                                  ),
                                })),
                                ...external.map((ext) => ({
                                  time:
                                    (ext.mtime ? ext.mtime * 1000 : 0) ||
                                    Date.parse(ext.updated_at || '') ||
                                    0,
                                  nodes: [renderExternalSessionRow(ext, null, true)],
                                })),
                              ]
                                .sort((a, b) => b.time - a.time)
                                .flatMap((entry) => entry.nodes)}
                            </div>
                          ) : (
                            groups
                              .filter(
                                (group) =>
                                  group.rows.some((row) => row.id === currentChatId) ||
                                  hasDescendant(group.lead.id, currentChatId)
                              )
                              .flatMap((group) =>
                                group.treeRows.map((treeRow, idx) =>
                                  renderChatRow(
                                    treeRow.chat,
                                    true,
                                    true,
                                    false,
                                    treeRow,
                                    idx === group.treeRows.length - 1
                                  )
                                )
                              )
                          )}
                        </div>
                      );
                    })}
                    {remaining > 0 && (
                      <button
                        type="button"
                        onClick={() => void handleLoadMore()}
                        disabled={loadingMoreChats}
                        className="w-full border-t border-neutral-200 py-2.5 text-[10px] font-extrabold uppercase text-neutral-500 hover:bg-neutral-50 hover:text-brutal-black disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-700 dark:hover:text-white"
                      >
                        {loadingMoreChats
                          ? t('chatList.loadingMore')
                          : t('chatList.loadMore', { count: remaining })}
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="border-t border-neutral-200 dark:border-zinc-700">
                    {[
                      ...chatDisplayGroups.map((group) => ({
                        time: group.time,
                        nodes: group.treeRows.map((treeRow, idx) =>
                          renderChatRow(
                            treeRow.chat,
                            true,
                            false,
                            false,
                            treeRow,
                            idx === group.treeRows.length - 1
                          )
                        ),
                      })),
                      ...allExternalSessions.map((ext) => ({
                        time:
                          (ext.mtime ? ext.mtime * 1000 : 0) ||
                          Date.parse(ext.updated_at || '') ||
                          0,
                        nodes: [renderExternalSessionRow(ext, null, false)],
                      })),
                    ]
                      .sort((a, b) => b.time - a.time)
                      .flatMap((entry) => entry.nodes)}
                    {remaining > 0 && (
                      <button
                        type="button"
                        onClick={() => void handleLoadMore()}
                        disabled={loadingMoreChats}
                        className="w-full border-t border-neutral-200 py-2.5 text-[10px] font-extrabold uppercase text-neutral-500 hover:bg-neutral-50 hover:text-brutal-black disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-700 dark:hover:text-white"
                      >
                        {loadingMoreChats
                          ? t('chatList.loadingMore')
                          : t('chatList.loadMore', { count: remaining })}
                      </button>
                    )}
                  </div>
                )}
              </section>
              {organization === 'projects' && unassignedExternalSessions.length > 0 && (
                <section
                  className={`order-2 border-t border-neutral-200 dark:border-zinc-700 ${regentRestClass}`}
                >
                  <button
                    type="button"
                    aria-expanded={unassignedCliOpen}
                    onClick={() => setUnassignedCliOpen((v) => !v)}
                    className="flex w-full items-center justify-between px-3 py-2 text-left hover:bg-neutral-100 dark:hover:bg-zinc-700"
                  >
                    <span className="text-[10px] font-extrabold uppercase tracking-[0.16em] text-neutral-400 dark:text-neutral-500">
                      {t('chatList.sections.externalSessions')}
                    </span>
                    <span className="flex items-center gap-1.5 text-[10px] font-bold tabular-nums text-neutral-500 dark:text-neutral-400">
                      {unassignedExternalSessions.length}
                      <ChevronRightIcon
                        className={`h-3 w-3 transition-transform ${unassignedCliOpen ? 'rotate-90' : ''}`}
                        aria-hidden="true"
                      />
                    </span>
                  </button>
                  {unassignedCliOpen && (
                    <div className="px-1.5 pb-2">
                      {unassignedExternalSessions.map((ext) =>
                        renderExternalSessionRow(ext, null, true)
                      )}
                    </div>
                  )}
                </section>
              )}
              {archivedOpen && (
                <section
                  className={`order-2 border-t border-neutral-200 dark:border-zinc-700 ${regentRestClass}`}
                >
                  <button
                    type="button"
                    aria-expanded={archivedOpen}
                    onClick={() => setArchivedOpen((open) => !open)}
                    className="flex w-full items-center justify-between px-3 py-2 text-left hover:bg-neutral-100 dark:hover:bg-zinc-700"
                  >
                    <span className="text-[10px] font-extrabold uppercase tracking-[0.16em] text-neutral-400 dark:text-neutral-500">
                      {t('chatList.archivedChats')}
                    </span>
                    <span className="flex items-center gap-1.5 text-[10px] font-bold tabular-nums text-neutral-500 dark:text-neutral-400">
                      {archivedCount}
                      <svg
                        className={`h-3 w-3 transition-transform ${archivedOpen ? 'rotate-90' : ''}`}
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                        strokeWidth={3}
                      >
                        <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                      </svg>
                    </span>
                  </button>
                  {archivedOpen &&
                    (loadingArchived && archivedChats.length === 0 ? (
                      renderListSkeleton()
                    ) : archivedChats.length === 0 ? (
                      <div className="px-4 py-4 text-center text-[10px] font-bold uppercase text-neutral-400">
                        {t('chatList.archivedEmpty')}
                      </div>
                    ) : (
                      <div className="px-1.5 pb-2">
                        {archivedChats.map((chat) => renderChatRow(chat, true, false, true))}
                        {archivedCount > archivedChats.length && (
                          <button
                            type="button"
                            onClick={() => setArchivedLimit((limit) => limit + ARCHIVED_PAGE_SIZE)}
                            disabled={loadingArchived}
                            className="w-full py-2.5 border-t border-neutral-200 dark:border-zinc-700 text-[10px] font-extrabold uppercase text-neutral-500 hover:bg-neutral-50 hover:text-brutal-black dark:hover:bg-zinc-700 dark:hover:text-white disabled:opacity-50"
                          >
                            {loadingArchived
                              ? t('chatList.loadingMore')
                              : t('chatList.loadMore', {
                                  count: archivedCount - archivedChats.length,
                                })}
                          </button>
                        )}
                      </div>
                    ))}
                </section>
              )}
            </>
          )}
        </div>
        {regentConsole && (
          <nav
            aria-label={t('chatList.regentQueue.shortcuts')}
            className="flex shrink-0 items-center justify-around border-t border-neutral-200 px-1.5 py-1 dark:border-zinc-700"
          >
            {[
              { label: t('chatList.newChat'), Icon: PencilSquareIcon, onClick: openNewChat },
              {
                label: t('chatList.search'),
                Icon: MagnifyingGlassIcon,
                onClick: () => onSearchOpenChange?.(true),
              },
              {
                label: t('nav.mailbox'),
                Icon: InboxStackIcon,
                onClick: () => (onOpenView ? onOpenView('mailbox') : onOpenAutomation?.()),
                selected: activeView === 'mailbox',
                badge: mailboxUnread > 0 ? mailboxUnread : undefined,
              },
              {
                label: t('nav.circles'),
                Icon: UserGroupIcon,
                onClick: () => onOpenView?.('circles'),
                selected: activeView === 'circles',
                badge: circlesUnread > 0 ? circlesUnread : undefined,
              },
              {
                label: t('nav.artifacts'),
                Icon: RectangleStackIcon,
                onClick: () => onOpenView?.('artifacts'),
                selected: activeView === 'artifacts',
              },
              {
                label: t('nav.memory'),
                Icon: CircleStackIcon,
                onClick: () => onOpenView?.('memory'),
                selected: activeView === 'memory',
              },
              {
                label: t('nav.plugins'),
                Icon: PuzzlePieceIcon,
                onClick: () => onOpenView?.('skills'),
                selected: activeView === 'skills',
              },
            ].map(({ label, Icon, onClick, selected, badge }) => (
              <button
                key={label}
                type="button"
                onClick={onClick}
                aria-label={label}
                aria-current={selected ? 'page' : undefined}
                title={label}
                className={`relative flex h-8 w-8 items-center justify-center transition-colors hover:bg-neutral-100 hover:text-brutal-black focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:hover:bg-zinc-700 dark:hover:text-white ${selected ? 'bg-neutral-200/70 text-brutal-black dark:bg-zinc-700 dark:text-white' : 'text-neutral-500 dark:text-neutral-400'}`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {badge !== undefined && (
                  <CountBadge count={badge} size="xs" className="absolute top-0.5 right-0.5" />
                )}
              </button>
            ))}
          </nav>
        )}
      </div>

      {bulkMenu && (
        <ChatRowMenu
          anchor={bulkMenu.anchor}
          boundary={sidebarBoundsRef.current?.getBoundingClientRect() ?? null}
          projects={projects}
          pinned={false}
          archived={[...selection.selected].every((id) => findChatSummary(id)?.archived)}
          bulkCount={Math.max(2, selection.selected.size)}
          initialView={bulkMenu.view}
          onTogglePin={() => undefined}
          onToggleArchive={handleBulkArchive}
          onRename={() => undefined}
          onDelete={handleRequestBulkDelete}
          onMoveToProject={(projectId) => void handleBulkMove(projectId)}
          onClose={() => setBulkMenu(null)}
        />
      )}

      {/* Floating row menu (portalled, never clipped) */}
      {openMenu &&
        (() => {
          const chat =
            pinnedChats.find((c) => c.id === openMenu.chatId) ??
            chatsRef.current.find((c) => c.id === openMenu.chatId) ??
            projectChatsRef.current.find((c) => c.id === openMenu.chatId) ??
            archivedChats.find((c) => c.id === openMenu.chatId) ??
            allKnownChats.get(openMenu.chatId);
          if (!chat) return null;
          return (
            <ChatRowMenu
              anchor={openMenu.anchor}
              chatId={chat.id}
              onWindowOpenError={() =>
                setDialog({
                  title: t('chatList.menu.openInNewWindow'),
                  message: t('chatList.menu.windowOpenFailed'),
                  actions: [{ label: t('common.close') }],
                })
              }
              boundary={sidebarBoundsRef.current?.getBoundingClientRect() ?? null}
              projects={projects}
              currentProjectId={chat.projectId ?? undefined}
              pinned={pinnedChats.some((item) => item.id === chat.id)}
              archived={!!chat.archived}
              onTogglePin={() => void handleTogglePin(chat.id)}
              onToggleArchive={() => void handleSetArchived([chat.id], !chat.archived)}
              onRename={() => {
                setRenamingChatId(chat.id);
              }}
              onDelete={() => {
                setOpenMenu(null);
                handleRequestDelete(chat.id);
              }}
              onMoveToProject={(pid) => handleMoveChatToProject(chat.id, pid)}
              onClose={() => setOpenMenu(null)}
            />
          );
        })()}

      {/* Modal dialog (replaces window.alert / window.confirm) */}
      <BrutalDialog
        open={dialog !== null}
        title={dialog?.title}
        message={dialog?.message ?? ''}
        actions={dialog?.actions ?? []}
        onClose={() => setDialog(null)}
        rootDataAttrs={{ 'data-popover-source': 'project-filter' }}
      />

      {/* Floating project menu */}
      {projectMenu &&
        (() => {
          const p = projects.find((pr) => pr.id === projectMenu.projectId);
          if (!p) return null;
          const isSystem = SYSTEM_PROJECT_SLUGS.has(p.slug);
          return (
            <ProjectRowMenu
              anchor={projectMenu.anchor}
              boundary={sidebarBoundsRef.current?.getBoundingClientRect() ?? null}
              rootDataAttrs={{ 'data-popover-source': 'project-filter' }}
              onNewChat={() => startChatInProject(p.id)}
              onSettings={() => setSettingsProjectId(p.id)}
              onRename={
                isSystem
                  ? undefined
                  : () => {
                      setRenamingProjectId(p.id);
                    }
              }
              onDelete={
                isSystem
                  ? undefined
                  : () => {
                      // Always allow delete. If the project has chats, prompt the user
                      // to confirm — chats will be moved to the default project first.
                      const fallback = projects.find((pr) => pr.slug === 'default');
                      const finalizeDelete = async () => {
                        const result = await deleteProject(p.id);
                        if (!result.success) {
                          setDialog({
                            title: p.name,
                            message: result.error || t('chatList.menu.deleteFailed'),
                            actions: [{ label: t('common.ok'), tone: 'primary' }],
                          });
                          return;
                        }
                        if (filterId === p.id) setFilterId(ALL_PROJECTS_FILTER);
                        await Promise.all([refreshChatList(undefined, true), refreshProjects()]);
                      };

                      if (p.chatCount === 0) {
                        setDialog({
                          title: t('chatList.menu.deleteConfirmTitle', { name: p.name }),
                          message: t('chatList.menu.deleteConfirmEmpty'),
                          actions: [
                            { label: t('common.cancel') },
                            {
                              label: t('chatList.menu.delete'),
                              tone: 'danger',
                              onClick: finalizeDelete,
                            },
                          ],
                        });
                        return;
                      }

                      if (!fallback) {
                        setDialog({
                          title: p.name,
                          message: t('chatList.menu.deleteFailed'),
                          actions: [{ label: t('common.ok'), tone: 'primary' }],
                        });
                        return;
                      }

                      setDialog({
                        title: t('chatList.menu.deleteConfirmTitle', { name: p.name }),
                        message: t('chatList.menu.deleteConfirmWithChats', {
                          count: p.chatCount,
                          target: fallback.name,
                        }),
                        actions: [
                          { label: t('common.cancel') },
                          {
                            label: t('chatList.menu.delete'),
                            tone: 'danger',
                            onClick: async () => {
                              const moveResult = await moveAllChats(p.id, fallback.id);
                              if (!moveResult.success) {
                                setDialog({
                                  title: p.name,
                                  message: moveResult.error || t('chatList.menu.deleteFailed'),
                                  actions: [{ label: t('common.ok'), tone: 'primary' }],
                                });
                                return;
                              }
                              await finalizeDelete();
                            },
                          },
                        ],
                      });
                    }
              }
              onClose={() => setProjectMenu(null)}
            />
          );
        })()}

      {settingsProjectId &&
        (() => {
          const p = projects.find((pr) => pr.id === settingsProjectId);
          if (!p) return null;
          return (
            <ProjectSettingsDialog
              project={p}
              canRename={!SYSTEM_PROJECT_SLUGS.has(p.slug)}
              onSave={(update) => updateProjectSettings(p.id, update)}
              onClose={() => setSettingsProjectId(null)}
              rootDataAttrs={{ 'data-popover-source': 'project-filter' }}
            />
          );
        })()}
    </div>
  );
};

// Project type imported for completeness; not used here directly.
export type _ProjectMarker = Project;
