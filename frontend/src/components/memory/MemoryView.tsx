/**
 * Main Memory View Component
 * Memory (core blocks + curated facts), Vault (the memory vault's pages and their
 * history), Organize (background tidy-up), and Logs (calendar-browsable daily logs).
 */

import { useEffect, useState, useRef } from 'react';
import { useI18n } from '../../i18n';
import { useMemory } from '../../hooks/useMemory';
import { useChatStreamingStore } from '../../hooks/useChatStore';
import { CoreMemoryBlock } from './CoreMemoryBlock';
import { ArchivalMemoryList } from './ArchivalMemoryList';
import { MemoryStatsComponent } from './MemoryStats';
import { DailyLogsPanel } from './DailyLogsPanel';
import { OrganizePanel } from './OrganizePanel';
import { VaultBrowser } from './VaultBrowser';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { ChevronDownIcon } from '@heroicons/react/24/outline';
import type { CoreMemoryLabel } from '../../types/memory';

// MEMORY.md is shown in Memory as the editable 'facts' core-memory block, so it
// has no standalone tab here.
export type MemoryTab = 'overview' | 'vault' | 'organize' | 'raw';

const TABS: { id: MemoryTab; labelKey: string }[] = [
  { id: 'overview', labelKey: 'memoryView.tabs.memory' },
  { id: 'vault', labelKey: 'memoryView.tabs.vault' },
  { id: 'organize', labelKey: 'memoryView.tabs.organize' },
  { id: 'raw', labelKey: 'memoryView.tabs.raw' },
];

interface MemoryViewProps {
  initialTab?: MemoryTab;
  /** A vault page to open on arrival, over `initialTab`. */
  initialNote?: string;
}

export const MemoryView: React.FC<MemoryViewProps> = ({ initialTab, initialNote }) => {
  const { t } = useI18n();
  const {
    coreMemory,
    coreMemoryLoading,
    coreMemoryError,
    projectContexts,
    projectContextsError,
    stats,
    statsLoading,
    loadCoreMemory,
    updateCoreMemoryBlock,
    loadProjectContexts,
    updateProjectContext,
    loadStats,
  } = useMemory();
  const { isStreaming } = useChatStreamingStore();
  const prevStreamingRef = useRef(isStreaming);

  const [activeTab, setActiveTab] = useState<MemoryTab>(
    initialNote ? 'vault' : (initialTab ?? 'overview')
  );
  const [vaultTarget, setVaultTarget] = useState<{ target: string } | null>(
    initialNote ? { target: initialNote } : null
  );
  const openNote = (target: string): void => {
    setVaultTarget({ target });
    setActiveTab('vault');
  };
  const [showCoreMemory, setShowCoreMemory] = useState(true);
  const visibleProjectContexts = projectContexts.filter(
    (project) => project.content.trim().length > 0
  );

  useEffect(() => {
    loadCoreMemory(); // No chatId - loads user-level blocks for Memory tab view
    loadProjectContexts();
    loadStats();
  }, []);

  // Auto-refresh when agent finishes streaming
  useEffect(() => {
    if (prevStreamingRef.current && !isStreaming) {
      loadCoreMemory();
      loadProjectContexts();
      loadStats();
    }
    prevStreamingRef.current = isStreaming;
  }, [isStreaming]);

  if (coreMemoryError && activeTab === 'overview') {
    return (
      <div className="p-6 space-y-4">
        <div className="border border-brutal-red/50 bg-white dark:bg-zinc-800 p-6 animate-brutal-shake">
          <div className="flex items-start gap-4">
            <span className="text-2xl">&#9888;&#65039;</span>
            <div className="flex-1">
              <h3 className="font-brutal text-lg text-brutal-red mb-2 uppercase">
                {t('memoryView.systemError')}
              </h3>
              <p className="text-neutral-800 dark:text-white font-mono text-sm mb-4">
                {coreMemoryError}
              </p>
              <BrutalButton surface="flat" onClick={() => loadCoreMemory()}>
                {t('memoryView.retryConnection')}
              </BrutalButton>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full w-full min-w-0 overflow-y-auto scrollbar-thin scrollbar-stable bg-neutral-50/70 dark:bg-zinc-950">
      <div
        className={`w-full min-w-0 mx-auto ${activeTab === 'vault' ? 'flex h-full flex-col gap-3 p-2 md:p-4' : 'max-w-7xl px-4 md:px-8 py-8 space-y-6'}`}
      >
        {/* Sub-navigation tabs */}
        <BrutalSegmentedTabs
          tabs={TABS.map((tab) => ({ id: tab.id, label: t(tab.labelKey) }))}
          value={activeTab}
          onChange={setActiveTab}
          tabClassName="flex-1 px-4 py-2 font-semibold text-xs md:text-sm"
        />

        {/* Tab content */}
        {activeTab === 'overview' && (
          <div className="space-y-6 animate-view-fade">
            {/* Stats Dashboard */}
            <section>
              <MemoryStatsComponent stats={stats} isLoading={statsLoading} />
            </section>

            <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
              {/* Core Memory Section */}
              <div className="xl:col-span-5 space-y-4">
                <div className="flex items-center justify-between gap-3 border border-neutral-200 bg-white px-3 py-2 text-brutal-black dark:border-zinc-700 dark:bg-zinc-800 dark:text-white">
                  <div className="min-w-0">
                    <h3 className="font-brutal text-base uppercase tracking-tight leading-none">
                      {t('memoryView.coreMemoryTitle')}
                    </h3>
                    <p className="text-[11px] text-neutral-600 dark:text-neutral-400 font-mono truncate">
                      {t('memoryView.coreMemoryDesc')}
                    </p>
                  </div>
                  <BrutalIconButton
                    onClick={() => setShowCoreMemory(!showCoreMemory)}
                    aria-expanded={showCoreMemory}
                    label={
                      showCoreMemory
                        ? t('memoryView.collapseSection')
                        : t('memoryView.expandSection')
                    }
                  >
                    <ChevronDownIcon
                      className={`h-4 w-4 stroke-2 transition-transform ${showCoreMemory ? '' : '-rotate-90'}`}
                    />
                  </BrutalIconButton>
                </div>

                {showCoreMemory && (
                  <div className="space-y-4">
                    {coreMemoryLoading && !coreMemory
                      ? [1, 2].map((i) => (
                          <div
                            key={i}
                            className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800 p-4 animate-brutal-blink"
                          >
                            <div className="h-3 bg-neutral-200 dark:bg-zinc-700 mb-3 w-1/3"></div>
                            <div className="h-16 bg-neutral-200 dark:bg-zinc-700"></div>
                          </div>
                        ))
                      : coreMemory &&
                        // Project context is rendered from the project listing below.
                        (Object.keys(coreMemory) as CoreMemoryLabel[])
                          .filter((label) => label !== 'context')
                          .map((label) => (
                            <div key={label}>
                              <CoreMemoryBlock
                                label={label}
                                content={coreMemory[label]}
                                onUpdate={updateCoreMemoryBlock}
                                onOpenNote={openNote}
                              />
                            </div>
                          ))}

                    {projectContextsError && (
                      <div className="border-2 border-brutal-red bg-white dark:bg-zinc-800 p-3 font-mono text-xs text-brutal-red">
                        {projectContextsError}
                      </div>
                    )}

                    {visibleProjectContexts.length > 0 && (
                      <section className="space-y-3">
                        <div className="border-b border-neutral-200 pb-1 dark:border-zinc-700">
                          <h4 className="font-brutal text-sm uppercase tracking-tight">
                            {t('memoryView.projectContextTitle')}
                          </h4>
                        </div>
                        {visibleProjectContexts.map((project) => (
                          <CoreMemoryBlock
                            key={project.projectId}
                            label="context"
                            content={project.content}
                            titleOverride={t('coreMemory.labels.context.title')}
                            descriptionOverride={t('memoryView.projectContextMeta', {
                              name: project.projectName,
                              count: project.chatCount,
                            })}
                            collapsible
                            defaultCollapsed
                            onUpdate={(_label, content) =>
                              updateProjectContext(project.projectId, content)
                            }
                          />
                        ))}
                      </section>
                    )}
                  </div>
                )}
              </div>

              {/* Archival Memory Section — its own header lives inside the list. */}
              <div className="xl:col-span-7">
                <ArchivalMemoryList
                  onOpenNote={openNote}
                  onOpenLearned={() => setActiveTab('organize')}
                />
              </div>
            </div>
          </div>
        )}

        {activeTab === 'vault' && (
          <div className="min-h-0 lg:flex-1 animate-view-fade">
            <VaultBrowser openTarget={vaultTarget} />
          </div>
        )}

        {activeTab === 'organize' && (
          <div className="animate-view-fade">
            <OrganizePanel onOpenNote={openNote} />
          </div>
        )}

        {activeTab === 'raw' && (
          <div className="animate-view-fade">
            <DailyLogsPanel />
          </div>
        )}
      </div>
    </div>
  );
};
