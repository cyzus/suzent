import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeftIcon,
  BellAlertIcon,
  BoltIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  CircleStackIcon,
  ClockIcon,
  Cog6ToothIcon,
  DocumentTextIcon,
  FolderIcon,
  InboxIcon,
  RectangleStackIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useChatCoreStore } from '../../hooks/useChatStore';
import { useFocalStatus } from '../../hooks/useFocalStatus';
import { resolveChat, useChatStates } from '../../hooks/useChatStates';
import { useArtifactIndex } from '../../hooks/useArtifactIndex';
import { useProjects } from '../../hooks/useProjects';
import { useMemorySection } from '../../hooks/useMemorySection';
import {
  disableHeartbeat,
  enableHeartbeat,
  fetchHeartbeatStatus,
  fetchMailboxItems,
  getSandboxServeUrl,
  MAILBOX_UNREAD_EVENT,
  markMailboxRead,
  type HeartbeatStatus,
  type MailboxItem,
} from '../../lib/api';
import { canResolve, type ChatStateRow } from '../../lib/chatStates';
import {
  cancelFocalWakeup,
  fetchFocalPanel,
  FOCAL_CHAT_ID,
  type FocalPanel,
  type FocalWakeup,
} from '../../lib/focalAgent';
import { formatRelativeTime } from '../../lib/chatUtils';
import {
  openBesideRegent,
  setRegentConsoleProjectFilter,
  setRegentLeftMode,
  useRegentConsoleNav,
} from '../../lib/regentReturn';
import { pollWhileVisible } from '../../lib/visiblePolling';
import { ArtifactCover } from '../artifacts/ArtifactCard';
import { BrutalSegmentedTabs, type BrutalSegmentedTab } from '../BrutalSegmentedTabs';
import { ChatStatusMark } from '../ChatStatusMark';
import { FileViewer } from '../FileViewer';
import { ImageViewer } from '../ImageViewer';
import { resolveCatalogText } from '../tools/CapabilityToolPicker';
import { ContextUsageSummary } from './ContextUsageSummary';
import { ContextWindowStats } from './ContextWindowStats';
import { MemoryDetails } from './MemorySummary';
import { RepositoryContextView } from './RepositoryContextView';
import type { TabId } from '../chat/RightSidebar';

export type RegentPanelTab = 'overview' | 'context';

interface RegentRightPanelProps {
  activeTab: RegentPanelTab;
  onSelectTab: (tab: TabId) => void;
  onOpenChat?: (chatId: string) => void;
  onOpenFile?: (path: string, name: string) => void;
}

type WatchDrillGroup = 'waiting' | 'running' | 'stalled' | 'idle';

const PANEL_POLL_MS = 30_000;

function formatWakeTime(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  return date.toLocaleString(locale, {
    ...(sameDay ? {} : { month: 'short', day: 'numeric' }),
    hour: '2-digit',
    minute: '2-digit',
  });
}

function fileExt(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot > 0
    ? name
        .slice(dot + 1)
        .toUpperCase()
        .slice(0, 4)
    : 'FILE';
}

const sectionCardClass =
  'border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800/80';

const sectionHeaderClass =
  'flex items-center justify-between gap-2 border-b border-neutral-100 px-3 py-2 dark:border-zinc-700/80';

const sectionTitleClass =
  'font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-neutral-500 dark:text-zinc-400';

export const RegentRightPanel: React.FC<RegentRightPanelProps> = ({
  activeTab,
  onSelectTab,
  onOpenChat,
  onOpenFile,
}) => {
  const { t, locale } = useI18n();
  const { switchToView } = useChatCoreStore();
  const focalStatus = useFocalStatus();
  const { states } = useChatStates();
  const { data: artifactData } = useArtifactIndex();
  const artifactItems = useMemo(() => artifactData?.items ?? [], [artifactData]);
  const { projects } = useProjects();
  const memorySection = useMemorySection(FOCAL_CHAT_ID);
  const consoleNav = useRegentConsoleNav();

  const [mailboxItems, setMailboxItems] = useState<MailboxItem[]>([]);
  const [mailboxUnread, setMailboxUnread] = useState(0);
  const [focalPanel, setFocalPanel] = useState<FocalPanel | null>(null);
  const [cancellingWakeupId, setCancellingWakeupId] = useState<number | null>(null);
  const [heartbeat, setHeartbeat] = useState<HeartbeatStatus | null>(null);
  const [heartbeatBusy, setHeartbeatBusy] = useState(false);
  const [toolsExpanded, setToolsExpanded] = useState(false);
  const [wakeupsExpanded, setWakeupsExpanded] = useState(false);
  const [memoryExpanded, setMemoryExpanded] = useState(false);
  const [viewingImage, setViewingImage] = useState<string | null>(null);
  const [previewingArtifact, setPreviewingArtifact] = useState<{
    path: string;
    name: string;
    serveChatId: string;
  } | null>(null);
  const [contextFilesOpen, setContextFilesOpen] = useState(false);
  const [selectedWatchGroup, setSelectedWatchGroup] = useState<WatchDrillGroup | null>(null);
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const panelReqRef = useRef(0);
  const projectMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!projectMenuOpen) return;
    const onMouseDown = (event: MouseEvent) => {
      if (projectMenuRef.current && !projectMenuRef.current.contains(event.target as Node)) {
        setProjectMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setProjectMenuOpen(false);
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [projectMenuOpen]);

  const loadMailbox = useCallback(async () => {
    try {
      const res = await fetchMailboxItems({ unread_only: true, limit: 5 });
      setMailboxItems(res.items ?? []);
      setMailboxUnread(res.counts?.unread ?? res.items?.length ?? 0);
    } catch {
      // Keep last known snapshot.
    }
  }, []);

  const loadFocalPanel = useCallback(async () => {
    const seq = ++panelReqRef.current;
    try {
      const next = await fetchFocalPanel();
      if (seq === panelReqRef.current) setFocalPanel(next);
    } catch {
      // Keep last known panel.
    }
  }, []);

  const loadHeartbeat = useCallback(async () => {
    try {
      const next = await fetchHeartbeatStatus(FOCAL_CHAT_ID);
      setHeartbeat(next);
    } catch {
      // Heartbeat may be unavailable.
    }
  }, []);

  useEffect(() => {
    void loadMailbox();
    void loadFocalPanel();
    void loadHeartbeat();
    return pollWhileVisible(() => {
      void loadFocalPanel();
      void loadHeartbeat();
    }, PANEL_POLL_MS);
  }, [loadMailbox, loadFocalPanel, loadHeartbeat]);

  useEffect(() => {
    const onMailboxEvent = () => void loadMailbox();
    window.addEventListener(MAILBOX_UNREAD_EVENT, onMailboxEvent);
    return () => {
      window.removeEventListener(MAILBOX_UNREAD_EVENT, onMailboxEvent);
    };
  }, [loadMailbox]);

  // Reset nested context files view when leaving Runtime & Context.
  useEffect(() => {
    if (activeTab !== 'context') setContextFilesOpen(false);
  }, [activeTab]);

  const handleToggleHeartbeat = useCallback(async () => {
    if (!heartbeat || heartbeatBusy) return;
    setHeartbeatBusy(true);
    try {
      if (heartbeat.enabled) {
        await disableHeartbeat(FOCAL_CHAT_ID);
      } else {
        await enableHeartbeat(FOCAL_CHAT_ID);
      }
      await loadHeartbeat();
    } catch {
      // ignore
    } finally {
      setHeartbeatBusy(false);
    }
  }, [heartbeat, heartbeatBusy, loadHeartbeat]);

  const handleMarkMailRead = useCallback(
    async (id: number) => {
      setMailboxItems((prev) => prev.filter((item) => item.id !== id));
      setMailboxUnread((prev) => Math.max(0, prev - 1));
      try {
        await markMailboxRead([id]);
        window.dispatchEvent(new Event(MAILBOX_UNREAD_EVENT));
      } catch {
        void loadMailbox();
      }
    },
    [loadMailbox]
  );

  const handleCancelWakeup = useCallback(
    async (wakeup: FocalWakeup) => {
      setCancellingWakeupId(wakeup.id);
      try {
        await cancelFocalWakeup(wakeup.id);
        await loadFocalPanel();
      } catch {
        void loadFocalPanel();
      } finally {
        setCancellingWakeupId(null);
      }
    },
    [loadFocalPanel]
  );

  const handleResolveChat = useCallback(async (chatId: string) => {
    setResolvingId(chatId);
    try {
      await resolveChat(chatId, true);
    } catch {
      // Board polling will reconcile.
    } finally {
      setResolvingId((cur) => (cur === chatId ? null : cur));
    }
  }, []);

  const openThread = useCallback(
    (chatId: string) => {
      if (onOpenChat) {
        onOpenChat(chatId);
        return;
      }
      openBesideRegent(chatId);
    },
    [onOpenChat]
  );

  const chatRows = useMemo(() => states?.chats ?? [], [states?.chats]);
  const activeProjectId = consoleNav.projectFilter;

  // Project options for the compact single-row scope selector (handles any number of projects).
  const projectFilterOptions = useMemo(() => {
    const counts = new Map<
      string,
      { id: string; name: string; waiting: number; running: number; total: number }
    >();
    for (const p of projects) {
      counts.set(p.id, { id: p.id, name: p.name, waiting: 0, running: 0, total: 0 });
    }
    for (const row of chatRows) {
      const cur = counts.get(row.projectId) ?? {
        id: row.projectId,
        name: row.projectName || row.projectId,
        waiting: 0,
        running: 0,
        total: 0,
      };
      if (row.state === 'waiting') cur.waiting += 1;
      if (row.state === 'running') cur.running += 1;
      cur.total += 1;
      counts.set(row.projectId, cur);
    }
    return Array.from(counts.values()).sort(
      (a, b) => b.waiting - a.waiting || b.running - a.running || b.total - a.total
    );
  }, [projects, chatRows]);

  // Unified scope: selecting a project filters BOTH status counts and drill-down rows
  // (as well as syncing with the left thread board).
  const scopedChatRows = useMemo(
    () =>
      activeProjectId ? chatRows.filter((row) => row.projectId === activeProjectId) : chatRows,
    [chatRows, activeProjectId]
  );

  const waitingChats = useMemo(
    () => scopedChatRows.filter((row) => row.state === 'waiting'),
    [scopedChatRows]
  );
  const runningChats = useMemo(
    () => scopedChatRows.filter((row) => row.state === 'running'),
    [scopedChatRows]
  );
  const idleChats = useMemo(
    () => scopedChatRows.filter((row) => row.state === 'idle'),
    [scopedChatRows]
  );
  const stalledChats = useMemo(
    () => scopedChatRows.filter((row) => row.state === 'idle' && row.openTasks > 0),
    [scopedChatRows]
  );

  const waitingCount = waitingChats.length;
  const runningCount = runningChats.length;
  const idleCount = idleChats.length;
  const stalledCount = stalledChats.length;

  const drillChats: ChatStateRow[] = useMemo(() => {
    if (!selectedWatchGroup) return [];
    if (selectedWatchGroup === 'waiting') return waitingChats.slice(0, 8);
    if (selectedWatchGroup === 'running') return runningChats.slice(0, 8);
    if (selectedWatchGroup === 'stalled') return stalledChats.slice(0, 8);
    return idleChats.slice(0, 8);
  }, [selectedWatchGroup, waitingChats, runningChats, stalledChats, idleChats]);

  const recentArtifacts = useMemo(() => artifactItems.slice(0, 6), [artifactItems]);
  const artifactProjectNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const p of artifactData?.projects ?? []) {
      map.set(p.id, p.name);
    }
    return map;
  }, [artifactData]);
  const wakeups = focalPanel?.wakeups ?? [];
  const fixedTools = focalPanel?.tools ?? [];
  const nextWakeup = wakeups[0] ?? null;

  const regentRightTabs = useMemo<readonly BrutalSegmentedTab<RegentPanelTab>[]>(
    () => [
      { id: 'overview', label: t('sidebar.tabs.regentActivity') },
      { id: 'context', label: t('sidebar.tabs.regentContext') },
    ],
    [t]
  );

  const toggleWatchGroup = (group: WatchDrillGroup) => {
    setSelectedWatchGroup((prev) => (prev === group ? null : group));
  };

  const heartbeatRow = heartbeat ? (
    <div className="flex items-center justify-between gap-2">
      <div className="min-w-0">
        <div className="text-[11px] font-bold text-brutal-black dark:text-white">
          {t('sidebar.regentPanel.heartbeat')}
        </div>
        <div className="font-mono text-[10px] text-neutral-500 dark:text-zinc-400">
          {heartbeat.enabled
            ? `${t('sidebar.regentPanel.heartbeatOn')}${heartbeat.interval_minutes ? ` · ${heartbeat.interval_minutes}m` : ''}`
            : t('sidebar.regentPanel.heartbeatOff')}
        </div>
      </div>
      <button
        type="button"
        disabled={heartbeatBusy}
        onClick={() => void handleToggleHeartbeat()}
        className={`border px-2 py-0.5 font-mono text-[10px] font-bold uppercase transition-colors disabled:opacity-40 ${
          heartbeat.enabled
            ? 'border-brutal-black bg-brutal-black text-white dark:border-white dark:bg-white dark:text-brutal-black'
            : 'border-neutral-300 bg-white text-neutral-600 hover:border-brutal-black hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-white'
        }`}
      >
        {heartbeat.enabled
          ? t('sidebar.regentPanel.heartbeatOn')
          : t('sidebar.regentPanel.heartbeatOff')}
      </button>
    </div>
  ) : null;

  return (
    <div className="flex h-full min-h-0 flex-col bg-neutral-50 dark:bg-zinc-900">
      {/* Dual-tab top slider switcher */}
      <div className="shrink-0 border-b-2 border-brutal-black bg-white px-2.5 py-2 dark:border-zinc-700 dark:bg-zinc-800">
        <BrutalSegmentedTabs<RegentPanelTab>
          tabs={regentRightTabs}
          value={activeTab}
          onChange={(tab) => onSelectTab(tab)}
          className="w-full"
          containerClassName="border-2 border-brutal-black bg-neutral-100 dark:border-zinc-600 dark:bg-zinc-900"
          sliderClassName="bg-brutal-black dark:bg-brutal-yellow"
          activeTextClassName="text-white dark:text-brutal-black"
          inactiveTextClassName="text-neutral-600 hover:text-brutal-black dark:text-zinc-300 dark:hover:text-white"
          tabClassName="flex-1 px-2.5 py-1 text-[11px] font-bold"
        />
      </div>

      {/* Nested RepositoryContextView for Regent instructions & context.md */}
      {activeTab === 'context' && contextFilesOpen ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex shrink-0 items-center border-b border-neutral-200 bg-white px-2.5 py-1.5 dark:border-zinc-700 dark:bg-zinc-800">
            <button
              type="button"
              onClick={() => setContextFilesOpen(false)}
              className="inline-flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase tracking-wider text-neutral-600 transition-colors hover:text-brutal-black dark:text-zinc-300 dark:hover:text-white"
            >
              <ArrowLeftIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
              <span>{t('sidebar.regentPanel.backToRuntime')}</span>
            </button>
          </div>
          <div className="min-h-0 flex-1">
            <RepositoryContextView chatId={FOCAL_CHAT_ID} />
          </div>
        </div>
      ) : (
        <div className="scrollbar-thin flex-1 space-y-3 overflow-y-auto p-3">
          {activeTab === 'overview' ? (
            <>
              {/* 1. Interactive Global Watch Pulse */}
              <section className={sectionCardClass}>
                <div className={sectionHeaderClass}>
                  <span className={sectionTitleClass}>{t('sidebar.regentPanel.watching')}</span>
                  <button
                    type="button"
                    onClick={() => setRegentLeftMode('projects')}
                    className="inline-flex shrink-0 items-center gap-0.5 font-mono text-[10px] font-bold tabular-nums text-neutral-500 transition-colors hover:text-brutal-black dark:text-zinc-400 dark:hover:text-white"
                  >
                    <span>
                      {t('sidebar.regentPanel.projectsCount', { count: projects.length })}
                    </span>
                    <ChevronRightIcon className="h-3 w-3" aria-hidden="true" />
                  </button>
                </div>

                <div className="space-y-2.5 px-3 py-2.5">
                  {/* Single-row custom project scope dropdown (dark-mode safe, scales to any project count) */}
                  <div ref={projectMenuRef} className="relative flex items-center gap-1.5">
                    {(() => {
                      const activeProject = activeProjectId
                        ? projectFilterOptions.find((p) => p.id === activeProjectId)
                        : null;
                      const triggerLabel = activeProject
                        ? activeProject.name
                        : `${t('sidebar.regentPanel.clearProjectFilter')} (${projects.length})`;
                      const triggerCount = activeProject
                        ? activeProject.waiting + activeProject.running || activeProject.total
                        : null;
                      return (
                        <button
                          type="button"
                          aria-haspopup="listbox"
                          aria-expanded={projectMenuOpen}
                          onClick={() => setProjectMenuOpen((v) => !v)}
                          className={`flex h-7 min-w-0 flex-1 items-center justify-between gap-2 border px-2 font-mono text-[10.5px] font-bold transition-colors ${
                            activeProjectId
                              ? 'border-brutal-black bg-neutral-100 text-brutal-black shadow-[inset_3px_0_0_var(--brutal-yellow)] dark:border-brutal-yellow dark:bg-zinc-900 dark:text-white'
                              : 'border-neutral-300 bg-neutral-50 text-neutral-700 hover:border-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-400'
                          }`}
                        >
                          <span className="truncate">{triggerLabel}</span>
                          <span className="flex shrink-0 items-center gap-1 text-neutral-500 dark:text-zinc-400">
                            {triggerCount != null && (
                              <span className="tabular-nums text-[10px]">{triggerCount}</span>
                            )}
                            <ChevronDownIcon
                              className={`h-3 w-3 transition-transform ${projectMenuOpen ? 'rotate-180' : ''}`}
                              aria-hidden="true"
                            />
                          </span>
                        </button>
                      );
                    })()}
                    {activeProjectId && (
                      <button
                        type="button"
                        onClick={() => {
                          setRegentConsoleProjectFilter('');
                          setProjectMenuOpen(false);
                        }}
                        title={t('sidebar.regentPanel.clearProjectFilter')}
                        aria-label={t('sidebar.regentPanel.clearProjectFilter')}
                        className="flex h-7 w-7 shrink-0 items-center justify-center border border-neutral-300 bg-white text-neutral-500 transition-colors hover:border-brutal-black hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-white dark:hover:text-white"
                      >
                        <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    )}

                    {projectMenuOpen && (
                      <div
                        role="listbox"
                        className="scrollbar-thin absolute left-0 right-0 top-[calc(100%+4px)] z-30 max-h-56 overflow-y-auto border-2 border-brutal-black bg-white py-1 shadow-brutal-sm dark:border-zinc-500 dark:bg-zinc-900"
                      >
                        <button
                          type="button"
                          role="option"
                          aria-selected={!activeProjectId}
                          onClick={() => {
                            setRegentConsoleProjectFilter('');
                            setProjectMenuOpen(false);
                          }}
                          className={`flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left font-mono text-[10.5px] transition-colors ${
                            !activeProjectId
                              ? 'bg-neutral-100 font-bold text-brutal-black dark:bg-zinc-800 dark:text-white'
                              : 'text-neutral-600 hover:bg-neutral-50 hover:text-brutal-black dark:text-zinc-300 dark:hover:bg-zinc-800/70 dark:hover:text-white'
                          }`}
                        >
                          <span className="truncate">
                            {t('sidebar.regentPanel.clearProjectFilter')} ({projects.length})
                          </span>
                          {!activeProjectId && (
                            <CheckIcon className="h-3 w-3 shrink-0 stroke-2" aria-hidden="true" />
                          )}
                        </button>
                        <div className="my-1 border-t border-neutral-100 dark:border-zinc-800" />
                        {projectFilterOptions.map((proj) => {
                          const selected = activeProjectId === proj.id;
                          const activeCount = proj.waiting + proj.running;
                          return (
                            <button
                              key={proj.id}
                              type="button"
                              role="option"
                              aria-selected={selected}
                              onClick={() => {
                                setRegentConsoleProjectFilter(proj.id);
                                setProjectMenuOpen(false);
                              }}
                              className={`flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left font-mono text-[10.5px] transition-colors ${
                                selected
                                  ? 'bg-neutral-100 font-bold text-brutal-black shadow-[inset_3px_0_0_var(--brutal-yellow)] dark:bg-zinc-800 dark:text-white'
                                  : 'text-neutral-700 hover:bg-neutral-50 hover:text-brutal-black dark:text-zinc-300 dark:hover:bg-zinc-800/70 dark:hover:text-white'
                              }`}
                            >
                              <span className="truncate">{proj.name}</span>
                              <span className="flex shrink-0 items-center gap-1.5 text-[10px] tabular-nums text-neutral-500 dark:text-zinc-400">
                                {activeCount > 0 ? (
                                  <span className="font-bold text-brutal-black dark:text-brutal-yellow">
                                    {activeCount}
                                  </span>
                                ) : (
                                  <span>{proj.total}</span>
                                )}
                                {selected && (
                                  <CheckIcon
                                    className="h-3 w-3 shrink-0 stroke-2 text-brutal-black dark:text-white"
                                    aria-hidden="true"
                                  />
                                )}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Clickable unified-color status pills (scoped by selected project) */}
                  <div className="flex flex-wrap gap-1.5">
                    {(
                      [
                        {
                          key: 'waiting' as const,
                          label: t('chatBoard.groups.waiting'),
                          count: waitingCount,
                          dot: <ChatStatusMark status="question" />,
                        },
                        {
                          key: 'running' as const,
                          label: t('chatBoard.groups.running'),
                          count: runningCount,
                          dot: <ChatStatusMark status="running" />,
                        },
                        ...(stalledCount > 0
                          ? [
                              {
                                key: 'stalled' as const,
                                label: t('sidebar.regentPanel.stalled'),
                                count: stalledCount,
                                dot: <ChatStatusMark status="task" />,
                              },
                            ]
                          : []),
                        {
                          key: 'idle' as const,
                          label: t('chatBoard.groups.idle'),
                          count: idleCount,
                          dot: (
                            <span
                              aria-hidden="true"
                              className="inline-block h-2 w-2 shrink-0 rounded-sm border border-dashed border-neutral-400 dark:border-zinc-500"
                            />
                          ),
                        },
                      ] as const
                    ).map((chip) => {
                      const active = selectedWatchGroup === chip.key;
                      return (
                        <button
                          key={chip.key}
                          type="button"
                          aria-pressed={active}
                          onClick={() => toggleWatchGroup(chip.key)}
                          className={`inline-flex items-center gap-1.5 border px-2 py-0.5 font-mono text-[10px] font-bold transition-colors ${
                            active
                              ? 'border-brutal-black bg-brutal-black text-white dark:border-white dark:bg-white dark:text-brutal-black'
                              : 'border-neutral-300 bg-neutral-50 text-neutral-700 hover:border-brutal-black hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-white'
                          }`}
                        >
                          {chip.dot}
                          <span>{chip.label}</span>
                          <span className="tabular-nums opacity-85">{chip.count}</span>
                        </button>
                      );
                    })}
                  </div>

                  {/* Interactive drill-down session list for the active status pill (calm unified colors) */}
                  {selectedWatchGroup && (
                    <div className="space-y-1 border-t border-neutral-100 pt-2 dark:border-zinc-700/80">
                      {drillChats.length === 0 ? (
                        <p className="py-1 text-[11px] text-neutral-500 dark:text-zinc-400">
                          {t('sidebar.regentPanel.noChatsInGroup')}
                        </p>
                      ) : (
                        drillChats.map((row) => {
                          const canMarkDone = canResolve(row);
                          return (
                            <div
                              key={row.chatId}
                              className="group/watch flex items-center gap-2 border border-neutral-200 bg-neutral-50/70 px-2 py-1.5 transition-colors hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-900/60 dark:hover:border-zinc-500"
                            >
                              {row.state === 'waiting' || row.state === 'running' ? (
                                <ChatStatusMark
                                  status={
                                    row.state === 'running'
                                      ? 'running'
                                      : (row.waitingKind ?? 'reply')
                                  }
                                />
                              ) : row.openTasks > 0 ? (
                                <ChatStatusMark status="task" />
                              ) : (
                                <span
                                  aria-hidden="true"
                                  className="inline-block h-2 w-2 shrink-0 rounded-sm border border-dashed border-neutral-400 dark:border-zinc-500"
                                />
                              )}
                              <button
                                type="button"
                                onClick={() => openThread(row.chatId)}
                                className="min-w-0 flex-1 text-left"
                              >
                                <div className="truncate text-[11px] font-semibold text-brutal-black dark:text-white">
                                  {row.title}
                                </div>
                                <div className="truncate font-mono text-[9.5px] text-neutral-500 dark:text-zinc-400">
                                  {row.projectName}
                                  {row.openTasks > 0
                                    ? ` · ${t('sidebar.regentPanel.openTasks', { count: row.openTasks })}`
                                    : ''}
                                  {row.lastActiveAt
                                    ? ` · ${formatRelativeTime(row.lastActiveAt, locale)}`
                                    : ''}
                                </div>
                              </button>
                              <div className="flex shrink-0 items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => openThread(row.chatId)}
                                  className="border border-neutral-300 bg-white px-1.5 py-0.5 font-mono text-[9.5px] font-bold text-neutral-700 transition-colors hover:border-brutal-black hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-200 dark:hover:border-white dark:hover:text-white"
                                >
                                  {t('sidebar.regentPanel.openPeek')}
                                </button>
                                {canMarkDone && (
                                  <button
                                    type="button"
                                    disabled={resolvingId === row.chatId}
                                    onClick={() => void handleResolveChat(row.chatId)}
                                    title={t('chatBoard.resolve')}
                                    aria-label={t('chatBoard.resolve')}
                                    className="flex h-5 w-5 items-center justify-center border border-neutral-300 bg-white text-neutral-500 transition-colors hover:border-brutal-black hover:text-brutal-black disabled:opacity-40 dark:border-zinc-600 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:border-white dark:hover:text-white"
                                  >
                                    <CheckIcon className="h-3 w-3 stroke-2" aria-hidden="true" />
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })
                      )}
                    </div>
                  )}
                </div>
              </section>

              {/* 2. Cross-project Recent Artifacts Wall */}
              <section className={sectionCardClass}>
                <div className={sectionHeaderClass}>
                  <span className="flex min-w-0 items-center gap-1.5">
                    <RectangleStackIcon className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400" />
                    <span className={`truncate ${sectionTitleClass}`}>
                      {t('sidebar.regentPanel.recentArtifacts')}
                    </span>
                    {artifactItems.length > 0 && (
                      <span className="shrink-0 font-mono text-[10px] font-bold tabular-nums text-neutral-400 dark:text-zinc-500">
                        {artifactItems.length}
                      </span>
                    )}
                  </span>
                  <button
                    type="button"
                    onClick={() => switchToView?.('artifacts')}
                    className="inline-flex shrink-0 items-center gap-0.5 font-mono text-[10px] font-bold text-neutral-600 hover:text-brutal-black dark:text-zinc-300 dark:hover:text-white"
                  >
                    {t('sidebar.regentPanel.viewAll')}
                    <ChevronRightIcon className="h-3 w-3" aria-hidden="true" />
                  </button>
                </div>
                <div className="p-2.5">
                  {recentArtifacts.length === 0 ? (
                    <p className="px-0.5 py-0.5 text-[11px] text-neutral-500 dark:text-zinc-400">
                      {t('sidebar.regentPanel.noArtifacts')}
                    </p>
                  ) : (
                    <div className="grid grid-cols-3 gap-1.5">
                      {recentArtifacts.map((item) => {
                        const serveChatId = item.serve_chat_id || item.chat_id || FOCAL_CHAT_ID;
                        const src = getSandboxServeUrl(serveChatId, item.path, undefined, {
                          version: String(item.modified),
                        });
                        const isImage = item.kind === 'image';
                        const projName = artifactProjectNames.get(item.project_id) ?? '';
                        return (
                          <button
                            key={`${item.chat_id ?? ''}:${item.path}`}
                            type="button"
                            onClick={() => {
                              if (isImage) {
                                setViewingImage(src);
                              } else if (serveChatId === FOCAL_CHAT_ID && onOpenFile) {
                                onOpenFile(item.path, item.name);
                              } else {
                                setPreviewingArtifact({
                                  path: item.path,
                                  name: item.name,
                                  serveChatId,
                                });
                              }
                            }}
                            title={`${item.name}${projName ? ` · ${projName}` : ''}`}
                            className="group relative flex h-16 flex-col justify-between overflow-hidden border border-neutral-200 bg-neutral-50 text-left transition-colors hover:border-brutal-black dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-white"
                          >
                            {isImage ? (
                              <>
                                <ArtifactCover kind="image" name={item.name} src={src} />
                                <span className="absolute inset-x-0 bottom-0 truncate bg-black/65 px-1 py-0.5 font-mono text-[8.5px] text-white">
                                  {item.name}
                                </span>
                              </>
                            ) : (
                              <div className="flex h-full flex-col justify-between p-1.5">
                                <span className="line-clamp-2 text-[9.5px] font-semibold leading-tight text-neutral-800 dark:text-neutral-100">
                                  {item.name}
                                </span>
                                <span className="flex items-center justify-between font-mono text-[8.5px] uppercase text-neutral-400 dark:text-zinc-500">
                                  <span>{fileExt(item.name)}</span>
                                  <span className="truncate pl-1">{projName}</span>
                                </span>
                              </div>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </section>

              {/* 3. Mailbox Unread Stream */}
              <section className={sectionCardClass}>
                <div className={sectionHeaderClass}>
                  <span className="flex min-w-0 items-center gap-1.5">
                    <InboxIcon className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400" />
                    <span className={`truncate ${sectionTitleClass}`}>
                      {t('sidebar.regentPanel.mailboxUnread')}
                    </span>
                    {mailboxUnread > 0 && (
                      <span className="shrink-0 bg-brutal-yellow px-1.5 py-0.2 font-mono text-[9.5px] font-bold tabular-nums text-brutal-black">
                        {mailboxUnread}
                      </span>
                    )}
                  </span>
                  <button
                    type="button"
                    onClick={() => switchToView?.('mailbox')}
                    className="inline-flex shrink-0 items-center gap-0.5 font-mono text-[10px] font-bold text-neutral-600 hover:text-brutal-black dark:text-zinc-300 dark:hover:text-white"
                  >
                    {t('sidebar.regentPanel.viewAll')}
                    <ChevronRightIcon className="h-3 w-3" aria-hidden="true" />
                  </button>
                </div>
                <div className="divide-y divide-neutral-100 dark:divide-zinc-700/80">
                  {mailboxItems.length === 0 ? (
                    <p className="px-3 py-3 text-[11px] text-neutral-500 dark:text-zinc-400">
                      {t('sidebar.regentPanel.noUnreadMail')}
                    </p>
                  ) : (
                    mailboxItems.map((msg) => (
                      <div
                        key={msg.id}
                        className="group/mail flex items-start gap-2 px-3 py-2 hover:bg-neutral-50 dark:hover:bg-zinc-700/40"
                      >
                        <button
                          type="button"
                          onClick={() => switchToView?.('mailbox')}
                          className="min-w-0 flex-1 text-left"
                        >
                          <div className="flex items-baseline justify-between gap-2">
                            <span className="truncate text-[11px] font-bold text-brutal-black dark:text-white">
                              {msg.presentation?.title || msg.source_name || msg.event_type}
                            </span>
                            <span className="shrink-0 font-mono text-[9.5px] tabular-nums text-neutral-400 dark:text-zinc-500">
                              {formatRelativeTime(msg.created_at, locale)}
                            </span>
                          </div>
                          {msg.summary && (
                            <p className="mt-0.5 line-clamp-2 text-[10.5px] leading-snug text-neutral-500 dark:text-zinc-400">
                              {msg.summary}
                            </p>
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleMarkMailRead(msg.id)}
                          title={t('sidebar.regentPanel.markRead')}
                          aria-label={t('sidebar.regentPanel.markRead')}
                          className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center border border-transparent text-neutral-400 opacity-0 transition-all hover:border-brutal-black hover:bg-white hover:text-brutal-black group-hover/mail:opacity-100 focus-visible:opacity-100 dark:hover:border-white dark:hover:bg-zinc-800 dark:hover:text-white"
                        >
                          <CheckIcon className="h-3 w-3 stroke-2" aria-hidden="true" />
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </section>

              {/* 4. Next Wakeup & Heartbeat quick glance */}
              <section className={sectionCardClass}>
                <div className={sectionHeaderClass}>
                  <span className="flex items-center gap-1.5">
                    <BellAlertIcon className="h-3.5 w-3.5 text-neutral-500 dark:text-zinc-400" />
                    <span className={sectionTitleClass}>{t('sidebar.regentPanel.nextWakeup')}</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => onSelectTab('context')}
                    className="inline-flex items-center gap-0.5 font-mono text-[10px] font-bold text-neutral-600 hover:text-brutal-black dark:text-zinc-300 dark:hover:text-white"
                  >
                    {t('sidebar.regentPanel.manageWakeups')}
                    <ChevronRightIcon className="h-3 w-3" aria-hidden="true" />
                  </button>
                </div>
                <div className="space-y-2 px-3 py-2.5">
                  {nextWakeup ? (
                    <div className="flex items-start justify-between gap-2 text-[11px]">
                      <div className="min-w-0">
                        <div className="font-mono text-[10px] font-bold text-brutal-black dark:text-white">
                          {nextWakeup.nextRunAt
                            ? formatWakeTime(nextWakeup.nextRunAt, locale)
                            : nextWakeup.schedule}
                        </div>
                        <div className="truncate text-neutral-600 dark:text-zinc-300">
                          {nextWakeup.name}
                        </div>
                      </div>
                      {wakeups.length > 1 && (
                        <span className="shrink-0 font-mono text-[10px] font-bold text-neutral-400 dark:text-zinc-500">
                          +{wakeups.length - 1}
                        </span>
                      )}
                    </div>
                  ) : (
                    <p className="text-[11px] text-neutral-500 dark:text-zinc-400">
                      {t('sidebar.regentPanel.noWakeups')}
                    </p>
                  )}
                  {heartbeatRow && (
                    <div className="border-t border-neutral-100 pt-2 dark:border-zinc-700/80">
                      {heartbeatRow}
                    </div>
                  )}
                </div>
              </section>
            </>
          ) : (
            /* TAB 2: Borderless flat-row Runtime & Context (CC Inspector inspired) */
            <div className="space-y-4">
              {/* Section 1: Compact flat-row Runtime & Environment */}
              <section>
                <div className="mb-1.5 px-1 font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-neutral-500 dark:text-zinc-400">
                  {t('sidebar.regentPanel.runtimeSection')}
                </div>

                <div className="space-y-0.5">
                  {/* Workspace -> Files */}
                  <button
                    type="button"
                    onClick={() => onSelectTab('files')}
                    className="flex w-full items-center gap-2.5 px-2 py-1.5 text-left transition-colors hover:bg-neutral-200/60 dark:hover:bg-zinc-800"
                  >
                    <FolderIcon
                      className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                      aria-hidden="true"
                    />
                    <span className="text-xs font-semibold text-brutal-black dark:text-white">
                      {t('sidebar.regentPanel.workspaceRow')}
                    </span>
                    <span className="ml-auto truncate font-mono text-[10.5px] text-neutral-500 dark:text-zinc-400">
                      suzent-focal
                    </span>
                    <ChevronRightIcon
                      className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                      aria-hidden="true"
                    />
                  </button>

                  {/* Instructions -> Regent context.md */}
                  <button
                    type="button"
                    onClick={() => setContextFilesOpen(true)}
                    className="flex w-full items-center gap-2.5 px-2 py-1.5 text-left transition-colors hover:bg-neutral-200/60 dark:hover:bg-zinc-800"
                  >
                    <DocumentTextIcon
                      className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                      aria-hidden="true"
                    />
                    <span className="text-xs font-semibold text-brutal-black dark:text-white">
                      {t('sidebar.regentPanel.instructionsRow')}
                    </span>
                    <span className="ml-auto truncate font-mono text-[10.5px] text-neutral-600 dark:text-zinc-300">
                      context.md
                    </span>
                    <ChevronRightIcon
                      className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                      aria-hidden="true"
                    />
                  </button>

                  {/* Memory (collapsible inline details + quick open) */}
                  <div>
                    <button
                      type="button"
                      aria-expanded={memoryExpanded}
                      onClick={() => setMemoryExpanded((v) => !v)}
                      className="flex w-full items-center gap-2.5 px-2 py-1.5 text-left transition-colors hover:bg-neutral-200/60 dark:hover:bg-zinc-800"
                    >
                      <CircleStackIcon
                        className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                        aria-hidden="true"
                      />
                      <span className="text-xs font-semibold text-brutal-black dark:text-white">
                        {t('sidebar.regentPanel.memoryRow')}
                      </span>
                      <span className="ml-auto truncate font-mono text-[10.5px] text-neutral-500 dark:text-zinc-400">
                        {memorySection.enabled
                          ? t('sidebar.regentPanel.recalledCount', {
                              count: memorySection.activity?.recalled?.items.length ?? 0,
                            })
                          : t('sidebar.memory.off')}
                      </span>
                      {memoryExpanded ? (
                        <ChevronDownIcon
                          className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                          aria-hidden="true"
                        />
                      ) : (
                        <ChevronRightIcon
                          className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                          aria-hidden="true"
                        />
                      )}
                    </button>
                    {memoryExpanded && (
                      <div className="mx-2 my-1 border-l-2 border-neutral-300 pl-3 py-1 dark:border-zinc-700">
                        <MemoryDetails section={memorySection} />
                      </div>
                    )}
                  </div>

                  {/* Scheduled Wake-ups (1 compact row, expands inline) */}
                  <div>
                    <button
                      type="button"
                      aria-expanded={wakeupsExpanded}
                      onClick={() => setWakeupsExpanded((v) => !v)}
                      className="flex w-full items-center gap-2.5 px-2 py-1.5 text-left transition-colors hover:bg-neutral-200/60 dark:hover:bg-zinc-800"
                    >
                      <ClockIcon
                        className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                        aria-hidden="true"
                      />
                      <span className="text-xs font-semibold text-brutal-black dark:text-white">
                        {t('sidebar.regentPanel.wakeupsRow')}
                      </span>
                      <span className="ml-auto border border-neutral-300 bg-white px-1.5 py-0.5 font-mono text-[9.5px] font-bold tabular-nums text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                        {t('sidebar.regentPanel.wakeupsCount', { count: wakeups.length })}
                      </span>
                      {wakeupsExpanded ? (
                        <ChevronDownIcon
                          className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                          aria-hidden="true"
                        />
                      ) : (
                        <ChevronRightIcon
                          className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                          aria-hidden="true"
                        />
                      )}
                    </button>
                    {wakeupsExpanded && (
                      <div className="mx-2 my-1 space-y-1 border-l-2 border-neutral-300 pl-3 py-1 dark:border-zinc-700">
                        {wakeups.length === 0 ? (
                          <p className="py-1 text-[11px] text-neutral-500 dark:text-zinc-400">
                            {t('sidebar.regentPanel.noWakeups')}
                          </p>
                        ) : (
                          wakeups.map((w) => (
                            <div key={w.id} className="flex items-start justify-between gap-2 py-1">
                              <div className="min-w-0 flex-1">
                                <div className="font-mono text-[10px] font-bold text-brutal-black dark:text-white">
                                  {w.nextRunAt ? formatWakeTime(w.nextRunAt, locale) : w.schedule}
                                </div>
                                <p className="mt-0.5 text-[11px] leading-snug text-neutral-600 dark:text-zinc-300">
                                  {w.name}
                                </p>
                              </div>
                              <button
                                type="button"
                                disabled={cancellingWakeupId === w.id}
                                onClick={() => void handleCancelWakeup(w)}
                                title={t('sidebar.regentPanel.cancelWakeup')}
                                aria-label={t('sidebar.regentPanel.cancelWakeup')}
                                className="flex h-5 w-5 shrink-0 items-center justify-center text-neutral-400 hover:bg-neutral-200 hover:text-brutal-black disabled:opacity-40 dark:hover:bg-zinc-700 dark:hover:text-white"
                              >
                                <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          ))
                        )}
                      </div>
                    )}
                  </div>

                  {/* Heartbeat toggle row */}
                  {heartbeat && (
                    <div className="flex items-center gap-2.5 px-2 py-1.5">
                      <BoltIcon
                        className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                        aria-hidden="true"
                      />
                      <span className="text-xs font-semibold text-brutal-black dark:text-white">
                        {t('sidebar.regentPanel.heartbeat')}
                      </span>
                      {heartbeat.interval_minutes ? (
                        <span className="ml-auto font-mono text-[10px] text-neutral-500 dark:text-zinc-400">
                          {heartbeat.interval_minutes}m
                        </span>
                      ) : (
                        <span className="ml-auto" />
                      )}
                      <button
                        type="button"
                        role="switch"
                        aria-checked={heartbeat.enabled}
                        aria-label={t('sidebar.regentPanel.heartbeat')}
                        disabled={heartbeatBusy}
                        onClick={() => void handleToggleHeartbeat()}
                        className={`relative inline-flex h-4 w-8 shrink-0 items-center rounded-full border transition-colors disabled:opacity-40 ${
                          heartbeat.enabled
                            ? 'border-brutal-black bg-brutal-yellow dark:border-brutal-black'
                            : 'border-neutral-400 bg-neutral-200 dark:border-zinc-600 dark:bg-zinc-800'
                        }`}
                      >
                        <span
                          className={`inline-block h-2.5 w-2.5 rounded-full transition-transform ${
                            heartbeat.enabled
                              ? 'translate-x-4 bg-brutal-black'
                              : 'translate-x-0.5 bg-neutral-500 dark:bg-zinc-400'
                          }`}
                        />
                      </button>
                    </div>
                  )}
                </div>
              </section>

              <div className="border-t border-neutral-200 dark:border-zinc-800" />

              {/* Section 2: Context Usage Bar & Breakdown */}
              <section className="space-y-2">
                <div className="flex items-center justify-between px-1">
                  <span className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-neutral-500 dark:text-zinc-400">
                    {t('sidebar.regentPanel.contextSection')}
                  </span>
                  {focalStatus?.autoRun ? (
                    <span className="font-mono text-[9.5px] font-bold text-neutral-500 dark:text-zinc-400">
                      {t('sidebar.regentPanel.autoRunCount', { count: focalStatus.autoRun })}
                    </span>
                  ) : null}
                </div>
                <div className="space-y-2 px-1">
                  <ContextWindowStats chatId={FOCAL_CHAT_ID} />
                  <ContextUsageSummary chatId={FOCAL_CHAT_ID} plain />
                </div>
              </section>

              <div className="border-t border-neutral-200 dark:border-zinc-800" />

              {/* Section 3: Collapsible Fixed Orchestration Tools */}
              <section>
                <button
                  type="button"
                  aria-expanded={toolsExpanded}
                  onClick={() => setToolsExpanded((v) => !v)}
                  className="flex w-full items-center gap-2 px-2 py-1.5 text-left transition-colors hover:bg-neutral-200/60 dark:hover:bg-zinc-800"
                >
                  {toolsExpanded ? (
                    <ChevronDownIcon
                      className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                      aria-hidden="true"
                    />
                  ) : (
                    <ChevronRightIcon
                      className="h-3.5 w-3.5 shrink-0 text-neutral-400"
                      aria-hidden="true"
                    />
                  )}
                  <Cog6ToothIcon
                    className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                    aria-hidden="true"
                  />
                  <span className={sectionTitleClass}>
                    {t('sidebar.regentPanel.fixedTools', { count: fixedTools.length })}
                  </span>
                </button>
                {toolsExpanded && (
                  <div className="mt-1.5 flex flex-wrap gap-1 px-2">
                    {fixedTools.map((tool) => (
                      <span
                        key={tool.name}
                        title={resolveCatalogText(
                          t,
                          `tools.${tool.name}.description`,
                          tool.description
                        )}
                        className="border border-neutral-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-neutral-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                      >
                        {tool.name}
                      </span>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}
        </div>
      )}

      {viewingImage && <ImageViewer src={viewingImage} onClose={() => setViewingImage(null)} />}
      <FileViewer
        filePath={previewingArtifact?.path ?? null}
        fileName={previewingArtifact?.name ?? null}
        chatId={previewingArtifact?.serveChatId ?? null}
        onClose={() => setPreviewingArtifact(null)}
        inheritChatVolumes={false}
      />
    </div>
  );
};
