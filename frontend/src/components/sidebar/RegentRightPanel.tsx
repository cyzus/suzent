import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeftIcon,
  BoltIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  CircleStackIcon,
  ClockIcon,
  Cog6ToothIcon,
  DocumentTextIcon,
  FolderIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useFocalStatus } from '../../hooks/useFocalStatus';
import { useMemorySection } from '../../hooks/useMemorySection';
import {
  disableHeartbeat,
  enableHeartbeat,
  fetchHeartbeatStatus,
  type HeartbeatStatus,
} from '../../lib/api';
import {
  cancelFocalWakeup,
  fetchFocalPanel,
  FOCAL_CHAT_ID,
  type FocalPanel,
  type FocalWakeup,
} from '../../lib/focalAgent';
import { openBesideRegent } from '../../lib/regentReturn';
import { pollWhileVisible } from '../../lib/visiblePolling';
import { BrutalOnOff } from '../BrutalOnOff';
import { BrutalSegmentedTabs, type BrutalSegmentedTab } from '../BrutalSegmentedTabs';
import { resolveCatalogText } from '../tools/CapabilityToolPicker';
import { ContextUsageSummary } from './ContextUsageSummary';
import { ContextWindowStats } from './ContextWindowStats';
import { MemoryDetails } from './MemorySummary';
import { RegentTodo } from './RegentTodo';
import { RepositoryContextView } from './RepositoryContextView';
import type { TabId } from '../chat/RightSidebar';

export type RegentPanelTab = 'overview' | 'context';

interface RegentRightPanelProps {
  activeTab: RegentPanelTab;
  onSelectTab: (tab: TabId) => void;
  onOpenChat?: (chatId: string) => void;
}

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

const sectionTitleClass = 'font-sans text-[11px] font-normal text-neutral-500 dark:text-zinc-400';

export const RegentRightPanel: React.FC<RegentRightPanelProps> = ({
  activeTab,
  onSelectTab,
  onOpenChat,
}) => {
  const { t, locale } = useI18n();
  const focalStatus = useFocalStatus();
  const memorySection = useMemorySection(FOCAL_CHAT_ID);

  const [focalPanel, setFocalPanel] = useState<FocalPanel | null>(null);
  const [cancellingWakeupId, setCancellingWakeupId] = useState<number | null>(null);
  const [heartbeat, setHeartbeat] = useState<HeartbeatStatus | null>(null);
  const [heartbeatBusy, setHeartbeatBusy] = useState(false);
  const [toolsExpanded, setToolsExpanded] = useState(false);
  const [wakeupsExpanded, setWakeupsExpanded] = useState(false);
  const [memoryExpanded, setMemoryExpanded] = useState(false);
  const [contextFilesOpen, setContextFilesOpen] = useState(false);
  const panelReqRef = useRef(0);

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
    void loadFocalPanel();
    void loadHeartbeat();
    return pollWhileVisible(() => {
      void loadFocalPanel();
      void loadHeartbeat();
    }, PANEL_POLL_MS);
  }, [loadFocalPanel, loadHeartbeat]);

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

  const wakeups = focalPanel?.wakeups ?? [];
  const fixedTools = focalPanel?.tools ?? [];

  const regentRightTabs = useMemo<readonly BrutalSegmentedTab<RegentPanelTab>[]>(
    () => [
      { id: 'overview', label: t('sidebar.tabs.regentActivity') },
      { id: 'context', label: t('sidebar.tabs.regentContext') },
    ],
    [t]
  );

  return (
    <div className="flex h-full min-h-0 flex-col bg-white dark:bg-zinc-900">
      {/* Dual-tab top slider switcher */}
      <div className="shrink-0 border-b border-neutral-200/80 bg-white px-2.5 py-2 dark:border-zinc-800 dark:bg-zinc-900">
        <BrutalSegmentedTabs<RegentPanelTab>
          tabs={regentRightTabs}
          value={activeTab}
          onChange={(tab) => onSelectTab(tab)}
          className="w-full"
          tabClassName="flex-1 px-2.5 py-1 font-sans text-[11px] font-normal"
        />
      </div>

      {/* Nested RepositoryContextView for Regent instructions & context.md */}
      {activeTab === 'context' && contextFilesOpen ? (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex shrink-0 items-center border-b border-neutral-200/80 bg-white px-2.5 py-1.5 dark:border-zinc-800 dark:bg-zinc-900">
            <button
              type="button"
              onClick={() => setContextFilesOpen(false)}
              className="inline-flex items-center gap-1.5 font-sans text-[11px] text-neutral-500 transition-colors hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white"
            >
              <ArrowLeftIcon className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t('sidebar.regentPanel.backToRuntime')}</span>
            </button>
          </div>
          <div className="min-h-0 flex-1">
            <RepositoryContextView chatId={FOCAL_CHAT_ID} />
          </div>
        </div>
      ) : (
        <div
          className={`scrollbar-thin scrollbar-stable flex-1 overflow-y-auto py-3 pl-3 pr-1 pointer-coarse:pr-3 ${activeTab === 'context' ? 'space-y-3' : ''}`}
        >
          {activeTab === 'overview' ? (
            <RegentTodo onOpenChat={openThread} />
          ) : (
            /* TAB 2: Borderless flat-row Runtime & Context (CC Inspector inspired) */
            <div className="space-y-4">
              {/* Section 1: Compact flat-row Runtime & Environment */}
              <section>
                <div className={`mb-1.5 px-1 ${sectionTitleClass}`}>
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
                    <span className="text-xs text-neutral-800 dark:text-zinc-200">
                      {t('sidebar.regentPanel.workspaceRow')}
                    </span>
                    <span className="ml-auto truncate font-mono text-[11px] text-neutral-500 dark:text-zinc-400">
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
                    <span className="text-xs text-neutral-800 dark:text-zinc-200">
                      {t('sidebar.regentPanel.instructionsRow')}
                    </span>
                    <span className="ml-auto truncate font-mono text-[11px] text-neutral-600 dark:text-zinc-300">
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
                      <span className="text-xs text-neutral-800 dark:text-zinc-200">
                        {t('sidebar.regentPanel.memoryRow')}
                      </span>
                      <span className="ml-auto truncate font-sans text-[11px] tabular-nums text-neutral-500 dark:text-zinc-400">
                        {memorySection.enabled
                          ? t('sidebar.loadedContext.savedCount', {
                              count: memorySection.activity?.saved.length ?? 0,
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
                      <div className="mx-2 my-1 border-l border-neutral-300 pl-3 py-1 dark:border-zinc-700">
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
                      <span className="text-xs text-neutral-800 dark:text-zinc-200">
                        {t('sidebar.regentPanel.wakeupsRow')}
                      </span>
                      <span className="ml-auto border border-neutral-200 bg-white px-1.5 py-0.5 font-sans text-[10.5px] tabular-nums text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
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
                      <div className="mx-2 my-1 space-y-1 border-l border-neutral-300 pl-3 py-1 dark:border-zinc-700">
                        {wakeups.length === 0 ? (
                          <p className="py-1 text-[11px] text-neutral-500 dark:text-zinc-400">
                            {t('sidebar.regentPanel.noWakeups')}
                          </p>
                        ) : (
                          wakeups.map((w) => (
                            <div key={w.id} className="flex items-start justify-between gap-2 py-1">
                              <div className="min-w-0 flex-1">
                                <div className="font-mono text-[10.5px] tabular-nums text-neutral-700 dark:text-zinc-200">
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
                      <span className="text-xs text-neutral-800 dark:text-zinc-200">
                        {t('sidebar.regentPanel.heartbeat')}
                      </span>
                      {heartbeat.interval_minutes ? (
                        <span className="ml-auto font-mono text-[10.5px] tabular-nums text-neutral-500 dark:text-zinc-400">
                          {heartbeat.interval_minutes}m
                        </span>
                      ) : (
                        <span className="ml-auto" />
                      )}
                      <BrutalOnOff
                        size="sm"
                        checked={heartbeat.enabled}
                        disabled={heartbeatBusy}
                        aria-label={t('sidebar.regentPanel.heartbeat')}
                        onChange={() => void handleToggleHeartbeat()}
                      />
                    </div>
                  )}
                </div>
              </section>

              <div className="border-t border-neutral-200 dark:border-zinc-800" />

              {/* Section 2: Context Usage Bar & Breakdown */}
              <section className="space-y-2">
                <div className="flex items-center justify-between px-1">
                  <span className={sectionTitleClass}>
                    {t('sidebar.regentPanel.contextSection')}
                  </span>
                  {focalStatus?.autoRun ? (
                    <span className="font-sans text-[11px] tabular-nums text-neutral-500 dark:text-zinc-400">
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
    </div>
  );
};
