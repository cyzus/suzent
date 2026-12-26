/**
 * Archival Memory List Component
 * Displays list of archival memories with search, filtering, and sorting
 */

import React, { useState, useEffect, useMemo } from 'react';
import { useI18n } from '../../i18n';
import { useMemory } from '../../hooks/useMemory';
import { isNoteMemory, MemoryCard, NoteList } from './MemoryCard';
import { RecentChanges } from './RecentChanges';
import { BrutalButton } from '../BrutalButton';
import { BrutalSelect } from '../BrutalSelect';
import type { ArchivalMemory, ArchivalQueryOptions, MemoryKind } from '../../types/memory';

type SortOption =
  'date-desc' | 'date-asc' | 'importance-desc' | 'importance-asc' | 'relevance' | 'access-desc';
type ImportanceFilter = 'all' | 'high' | 'medium' | 'low';
type ShelfTab = 'all' | 'user' | 'experience' | 'world' | 'notebook';

/**
 * `unknown` covers rows written before `source_type` existed — extracted facts by
 * shape, so they belong with the facts.
 */
const FACT_SOURCES = ['archive_log', 'unknown'];
const CURATED_KINDS: MemoryKind[] = ['user', 'experience', 'world'];

/**
 * Notebook pages are indexed in page-sized chunks, so mixed into the facts they
 * bury the one-line memories that make the list worth scrolling. They get their
 * own tab instead of being dropped: still there, just not in the way.
 */
const SHELF_TABS: { value: ShelfTab; sourceTypes: string[]; kinds?: MemoryKind[] }[] = [
  { value: 'all', sourceTypes: FACT_SOURCES, kinds: CURATED_KINDS },
  { value: 'user', sourceTypes: FACT_SOURCES, kinds: ['user'] },
  { value: 'experience', sourceTypes: FACT_SOURCES, kinds: ['experience'] },
  { value: 'world', sourceTypes: FACT_SOURCES, kinds: ['world'] },
  { value: 'notebook', sourceTypes: ['notebook'] },
];

/** Records captured before memories had a kind: kept, but out of the curated view. */
const RAW_SHELF = { sourceTypes: FACT_SOURCES, kinds: ['untyped'] as MemoryKind[] };

/** Past this many the topic row collapses the rest behind "More". */
const VISIBLE_TOPICS = 6;

/**
 * Sorting and filtering happen in the database, not over the loaded pages —
 * "oldest first" has to mean the oldest memory, not the oldest of the first 20.
 */
const SORT_PARAMS: Record<
  Exclude<SortOption, 'relevance'>,
  { orderBy: NonNullable<ArchivalQueryOptions['orderBy']>; orderDesc: boolean }
> = {
  'date-desc': { orderBy: 'created_at', orderDesc: true },
  'date-asc': { orderBy: 'created_at', orderDesc: false },
  'importance-desc': { orderBy: 'importance', orderDesc: true },
  'importance-asc': { orderBy: 'importance', orderDesc: false },
  'access-desc': { orderBy: 'access_count', orderDesc: true },
};

/** Half-open bands, so high/medium/low tile the range without overlapping. */
const IMPORTANCE_BANDS: Record<
  Exclude<ImportanceFilter, 'all'>,
  { minImportance?: number; maxImportance?: number }
> = {
  high: { minImportance: 0.8 },
  medium: { minImportance: 0.5, maxImportance: 0.8 },
  low: { maxImportance: 0.5 },
};

/**
 * Day buckets give the list a journal-like rhythm — a wall of undifferentiated
 * cards is what makes archival memory unpleasant to read.
 */
interface MemoryGroup {
  key: string;
  label: string;
  memories: ArchivalMemory[];
}

interface ArchivalMemoryListProps {
  /** `curated` is the typed memory page; `raw` lists the early, untyped records. */
  mode?: 'curated' | 'raw';
  onOpenNote?: (target: string) => void;
  /** Opens the list of lessons behind this week's count. */
  onOpenLearned?: () => void;
}

export const ArchivalMemoryList: React.FC<ArchivalMemoryListProps> = ({
  mode = 'curated',
  onOpenNote,
  onOpenLearned,
}) => {
  const { t } = useI18n();
  const {
    archivalMemories,
    archivalLoading,
    archivalError,
    archivalHasMore,
    archivalTotal,
    archivalFacets,
    loadArchivalMemories,
    deleteArchivalMemory,
  } = useMemory();
  const isRaw = mode === 'raw';

  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [sortBy, setSortBy] = useState<SortOption>('date-desc');
  const [importanceFilter, setImportanceFilter] = useState<ImportanceFilter>('all');
  const [showFilters, setShowFilters] = useState(false);
  const [isCompact, setIsCompact] = useState(isRaw);
  const [shelf, setShelf] = useState<ShelfTab>('all');
  const [selectedTopics, setSelectedTopics] = useState<string[]>([]);
  const [showAllTopics, setShowAllTopics] = useState(false);
  // Kind counts come from the facts shelf; kept so the notebook tab does not blank them.
  const [kindCounts, setKindCounts] = useState<Record<string, number>>({});

  // Debounce search query
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchQuery);
    }, 500);

    return () => clearTimeout(timer);
  }, [searchQuery]);

  // Relevance ordering needs similarity scores, which only a search returns.
  useEffect(() => {
    if (!debouncedQuery && sortBy === 'relevance') {
      setSortBy('date-desc');
    }
  }, [debouncedQuery, sortBy]);

  // Topics belong to a shelf; one picked on another tab would silently empty this one.
  useEffect(() => {
    setSelectedTopics([]);
    setShowAllTopics(false);
  }, [shelf]);

  useEffect(() => {
    if (!isRaw && shelf !== 'notebook' && archivalFacets?.kinds) {
      setKindCounts(archivalFacets.kinds);
    }
  }, [archivalFacets, isRaw, shelf]);

  // Joined so the effect below re-runs on content change, not array identity.
  const topicKey = selectedTopics.join(',');

  const queryOptions = useMemo<ArchivalQueryOptions>(() => {
    const sort = sortBy === 'relevance' ? undefined : SORT_PARAMS[sortBy];
    const band = importanceFilter === 'all' ? undefined : IMPORTANCE_BANDS[importanceFilter];
    const tab = isRaw ? RAW_SHELF : SHELF_TABS.find((entry) => entry.value === shelf);
    return {
      ...sort,
      ...band,
      sourceTypes: tab?.sourceTypes,
      kinds: tab?.kinds,
      topics: topicKey ? topicKey.split(',') : undefined,
    };
  }, [sortBy, importanceFilter, shelf, topicKey, isRaw]);

  const topics = useMemo<[string, number][]>(
    () => (isRaw ? [] : Object.entries(archivalFacets?.topics ?? {})),
    [archivalFacets, isRaw]
  );
  const visibleTopics = showAllTopics ? topics : topics.slice(0, VISIBLE_TOPICS);

  const shelfCounts = useMemo<Record<ShelfTab, number>>(
    () => ({
      all: CURATED_KINDS.reduce((sum, kind) => sum + (kindCounts[kind] ?? 0), 0),
      user: kindCounts.user ?? 0,
      experience: kindCounts.experience ?? 0,
      world: kindCounts.world ?? 0,
      notebook: archivalFacets?.source_types?.notebook ?? 0,
    }),
    [kindCounts, archivalFacets]
  );

  const toggleTopic = (topic: string) => {
    setSelectedTopics((current) =>
      current.includes(topic) ? current.filter((v) => v !== topic) : [...current, topic]
    );
  };

  // Refetch from the top whenever the query, the ordering, or the band changes —
  // page 1 of the new ordering is a different set of rows, not a re-sort of this one.
  useEffect(() => {
    loadArchivalMemories(debouncedQuery, false, queryOptions);
  }, [debouncedQuery, queryOptions]);

  const handleLoadMore = () => {
    loadArchivalMemories(debouncedQuery, true, queryOptions);
  };

  // The server already ordered and filtered the list path. A relevance search comes
  // back ranked by similarity, so re-sorting it here is the one case left — and it
  // can only reach the results already loaded.
  const processedMemories = useMemo(() => {
    if (!debouncedQuery || sortBy === 'relevance') return archivalMemories;

    return [...archivalMemories].sort((a, b) => {
      switch (sortBy) {
        case 'date-desc':
          return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
        case 'date-asc':
          return new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
        case 'importance-desc':
          return b.importance - a.importance;
        case 'importance-asc':
          return a.importance - b.importance;
        case 'access-desc':
          return b.access_count - a.access_count;
        default:
          return 0;
      }
    });
  }, [archivalMemories, debouncedQuery, sortBy]);

  // Grouping only makes sense while the list is in date order; under relevance or
  // importance ordering the dates interleave and headers would be meaningless.
  const isDateOrdered = sortBy === 'date-desc' || sortBy === 'date-asc';

  const groupedMemories = useMemo<MemoryGroup[]>(() => {
    if (!isDateOrdered) return [];

    const groups: MemoryGroup[] = [];
    for (const memory of processedMemories) {
      const date = new Date(memory.created_at);
      const key = Number.isNaN(date.getTime()) ? 'unknown' : date.toDateString();
      const last = groups[groups.length - 1];
      if (last && last.key === key) {
        last.memories.push(memory);
      } else {
        groups.push({ key, label: formatDayLabel(date), memories: [memory] });
      }
    }
    return groups;
  }, [processedMemories, isDateOrdered]);

  function formatDayLabel(date: Date): string {
    if (Number.isNaN(date.getTime())) return t('archival.group.unknownDate');

    const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const diffDays = Math.round((startOfDay(new Date()) - startOfDay(date)) / 86400000);
    if (diffDays === 0) return t('memoryCard.today');
    if (diffDays === 1) return t('memoryCard.yesterday');
    if (diffDays < 7) return date.toLocaleDateString(undefined, { weekday: 'long' });

    return date.toLocaleDateString(undefined, {
      year: date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
      month: 'long',
      day: 'numeric',
    });
  }

  const activeFiltersCount = (importanceFilter !== 'all' ? 1 : 0) + selectedTopics.length;

  const clearAll = () => {
    setImportanceFilter('all');
    setSelectedTopics([]);
  };

  const renderCard = (memory: ArchivalMemory, asRow = false) => (
    <MemoryCard
      key={memory.id}
      memory={memory}
      onDelete={deleteArchivalMemory}
      searchQuery={debouncedQuery}
      compact={isCompact}
      onTopicClick={isRaw ? undefined : toggleTopic}
      activeTopics={selectedTopics}
      onOpenNote={onOpenNote}
      asRow={asRow}
      showDate={!isDateOrdered}
    />
  );

  // Notes come from vault pages the user already keeps, so a day's notes share one
  // box after that day's memories, and in a ranked list each run of notes does.
  const renderItems = (memories: ArchivalMemory[], notesLast: boolean): React.ReactNode => {
    if (isCompact) return memories.map((m) => renderCard(m));
    const ordered = notesLast
      ? [...memories.filter((m) => !isNoteMemory(m)), ...memories.filter(isNoteMemory)]
      : memories;
    const runs: ArchivalMemory[][] = [];
    for (const memory of ordered) {
      const last = runs[runs.length - 1];
      if (last && isNoteMemory(last[0]) && isNoteMemory(memory)) last.push(memory);
      else runs.push([memory]);
    }
    return runs.map((run) =>
      isNoteMemory(run[0]) ? (
        <NoteList key={`notes-${run[0].id}`} count={run.length}>
          {run.map((m) => renderCard(m, true))}
        </NoteList>
      ) : (
        renderCard(run[0])
      )
    );
  };

  return (
    <div className="space-y-4">
      {!isRaw && <RecentChanges onOpenLearned={onOpenLearned} />}

      {/* Search and Filters Header */}
      <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800 p-4">
        <div className="flex items-start justify-between gap-3 mb-3">
          <div className="min-w-0">
            <h3 className="font-brutal text-lg uppercase tracking-tight leading-none text-brutal-black dark:text-white">
              {isRaw ? t('archival.rawTitle') : t('archival.title')}
            </h3>
            <p className="text-[11px] text-neutral-600 dark:text-neutral-400 font-mono">
              {isRaw ? t('archival.rawDesc') : t('memoryView.archivalDesc')}
            </p>
          </div>
          <div className="flex shrink-0 gap-1.5">
            <BrutalButton
              onClick={() => setIsCompact(!isCompact)}
              size="xs"
              surface="flat"
              isActive={isCompact}
              title={isCompact ? t('archival.view.switchToCards') : t('archival.view.switchToList')}
            >
              {isCompact ? t('archival.view.list') : t('archival.view.cards')}
            </BrutalButton>
            <BrutalButton
              onClick={() => setShowFilters(!showFilters)}
              size="xs"
              surface="flat"
              isActive={showFilters}
              aria-expanded={showFilters}
            >
              {t('archival.filters')}
              {importanceFilter !== 'all' && ' (1)'}
            </BrutalButton>
          </div>
        </div>

        {/* Shelf tabs — what kind of memory you are reading */}
        {!isRaw && (
          <div className="mb-3 flex flex-wrap gap-1.5">
            {SHELF_TABS.map((tab) => (
              <BrutalButton
                key={tab.value}
                onClick={() => setShelf(tab.value)}
                size="xs"
                surface="flat"
                isActive={shelf === tab.value}
              >
                {t(`archival.shelf.${tab.value}`)}
                {shelfCounts[tab.value] > 0 && (
                  <span className="ml-1.5 font-mono opacity-60">{shelfCounts[tab.value]}</span>
                )}
              </BrutalButton>
            ))}
          </div>
        )}

        {/* Search Bar */}
        <div className="relative mb-3">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={t('archival.searchPlaceholder')}
            className="w-full pl-3 pr-9 py-1.5 border border-neutral-300 dark:border-zinc-600 rounded-none focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 text-sm font-sans transition-colors bg-white dark:bg-zinc-900 text-brutal-black dark:text-white placeholder:text-neutral-400"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery('')}
              className="absolute right-2 top-1/2 -translate-y-1/2 w-6 h-6 text-neutral-400 hover:text-brutal-black dark:hover:text-white flex items-center justify-center font-bold transition-colors"
            >
              ×
            </button>
          )}
        </div>

        {/* Topics — one row, the commonest first */}
        {topics.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[10px] font-bold uppercase text-neutral-500 dark:text-neutral-400">
              {t('archival.topicsLabel')}
            </span>
            {visibleTopics.map(([topic, count]) => (
              <button
                key={topic}
                onClick={() => toggleTopic(topic)}
                aria-pressed={selectedTopics.includes(topic)}
                className={`border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                  selectedTopics.includes(topic)
                    ? 'border-brutal-black bg-brutal-black text-white dark:border-white dark:bg-white dark:text-brutal-black'
                    : 'border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-800 dark:text-neutral-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700'
                }`}
              >
                {topic}
                <span className="ml-1 opacity-60">{count}</span>
              </button>
            ))}
            {topics.length > VISIBLE_TOPICS && (
              <button
                onClick={() => setShowAllTopics(!showAllTopics)}
                aria-expanded={showAllTopics}
                className="px-1 text-[10px] font-bold text-neutral-600 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
              >
                {showAllTopics
                  ? t('archival.topicsLess')
                  : t('archival.topicsMore', { count: String(topics.length - VISIBLE_TOPICS) })}
              </button>
            )}
          </div>
        )}

        {searchQuery !== debouncedQuery && (
          <div className="mt-3 flex items-center gap-2 text-xs text-neutral-500">
            <div className="w-3 h-3 border-2 border-brutal-black border-t-transparent animate-spin rounded-full"></div>
            <span>{t('archival.searching')}</span>
          </div>
        )}

        {/* Filters Panel */}
        {showFilters && (
          <div className="mt-3 pt-3 border-t border-neutral-200 dark:border-zinc-700 space-y-3 animate-brutal-slide">
            {/* Sort By */}
            <div className="flex items-center gap-3">
              <label className="w-24 shrink-0 text-[10px] font-bold uppercase text-neutral-600 dark:text-neutral-400">
                {t('archival.sortBy')}
              </label>
              <BrutalSelect
                value={sortBy}
                onChange={(value) => setSortBy(value as SortOption)}
                className="flex-1"
                buttonClassName="py-1.5 text-xs"
                options={[
                  { value: 'date-desc', label: t('archival.sort.newestFirst') },
                  { value: 'date-asc', label: t('archival.sort.oldestFirst') },
                  { value: 'importance-desc', label: t('archival.sort.highToLow') },
                  { value: 'importance-asc', label: t('archival.sort.lowToHigh') },
                  { value: 'access-desc', label: t('archival.sort.mostAccessed') },
                  {
                    value: 'relevance',
                    label: t('archival.sort.mostRelevant'),
                    // Similarity only comes back from a search response.
                    disabled: !debouncedQuery,
                    hint: !debouncedQuery ? t('archival.sort.relevanceNeedsQuery') : undefined,
                  },
                ]}
              />
            </div>

            {/* Importance Filter */}
            <div className="flex items-center gap-3">
              <label className="w-24 shrink-0 text-[10px] font-bold uppercase text-neutral-600 dark:text-neutral-400">
                {t('archival.importanceLevel')}
              </label>
              <div className="flex flex-1 flex-wrap gap-2">
                {[
                  { value: 'all', label: t('archival.importance.all') },
                  { value: 'high', label: t('archival.importance.highRange') },
                  { value: 'medium', label: t('archival.importance.mediumRange') },
                  { value: 'low', label: t('archival.importance.lowRange') },
                ].map((option) => (
                  <BrutalButton
                    key={option.value}
                    onClick={() => setImportanceFilter(option.value as ImportanceFilter)}
                    size="xs"
                    surface="flat"
                    isActive={importanceFilter === option.value}
                  >
                    {option.label}
                  </BrutalButton>
                ))}
              </div>
            </div>

            {/* Clear Filters */}
            {activeFiltersCount > 0 && (
              <BrutalButton
                onClick={() => {
                  clearAll();
                  setSortBy('date-desc');
                }}
                size="xs"
                surface="flat"
                className="w-full"
              >
                {t('archival.clearFilters')}
              </BrutalButton>
            )}
          </div>
        )}
      </div>

      {/* Results Count */}
      {processedMemories.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-neutral-600 dark:text-neutral-400 px-1">
          <span>
            {archivalTotal === null
              ? t('archival.showingCount', { count: String(processedMemories.length) })
              : t('archival.showingOfTotal', {
                  count: String(processedMemories.length),
                  total: String(archivalTotal),
                })}
            {importanceFilter !== 'all' &&
              ` (${t('archival.filteredBy', { importance: importanceFilter })})`}
            {selectedTopics.length > 0 && ` (${selectedTopics.join(', ')})`}
          </span>
          {/* Only a relevance search still sorts over the loaded pages. */}
          {archivalHasMore && debouncedQuery && sortBy !== 'relevance' && (
            <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-500">
              {t('archival.loadedOnlyNote')}
            </span>
          )}
        </div>
      )}

      {/* Error State */}
      {archivalError && (
        <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800 p-6 animate-brutal-shake">
          <div className="flex items-start gap-3">
            <span className="text-3xl">⚠️</span>
            <div>
              <p className="font-bold text-brutal-black dark:text-white mb-1">
                {t('archival.errorTitle')}
              </p>
              <p className="text-sm text-brutal-black dark:text-neutral-300">{archivalError}</p>
            </div>
          </div>
        </div>
      )}

      {/* Empty State */}
      {processedMemories.length === 0 && !archivalLoading && (
        <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800 p-12 text-center">
          <h4 className="font-brutal text-2xl uppercase mb-2 dark:text-white">
            {debouncedQuery || activeFiltersCount > 0
              ? t('archival.empty.noMatchesTitle')
              : isRaw
                ? t('archival.empty.noRawTitle')
                : t('archival.empty.noMemoriesTitle')}
          </h4>
          <p className="text-neutral-600 dark:text-neutral-400 text-sm max-w-md mx-auto">
            {debouncedQuery
              ? t('archival.empty.noMatchesDesc')
              : importanceFilter !== 'all'
                ? t('archival.empty.noImportanceDesc', { importance: importanceFilter })
                : isRaw
                  ? t('archival.empty.noRawDesc')
                  : t('archival.empty.noMemoriesDesc')}
          </p>
          {(debouncedQuery || activeFiltersCount > 0) && (
            <button
              onClick={() => {
                setSearchQuery('');
                clearAll();
              }}
              className="mt-4 px-4 py-2 border border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-700 dark:text-white hover:border-neutral-400 hover:bg-neutral-50 dark:hover:bg-zinc-600 font-semibold text-xs"
            >
              {t('archival.clearAllFilters')}
            </button>
          )}
        </div>
      )}

      {/* Memory Cards */}
      {isDateOrdered ? (
        <div className="space-y-6">
          {groupedMemories.map((group) => (
            <section key={group.key} className="space-y-2">
              <div className="sticky top-0 z-10 -mx-1 flex items-baseline gap-2 bg-neutral-100/95 px-1 py-1 backdrop-blur-sm dark:bg-zinc-900/95">
                <h4 className="font-brutal text-sm uppercase tracking-tight text-brutal-black dark:text-white">
                  {group.label}
                </h4>
                <span className="h-px flex-1 bg-brutal-black/20 dark:bg-white/20" />
                <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
                  {group.memories.length}
                </span>
              </div>
              <div className={isCompact ? 'space-y-2' : 'space-y-3'}>
                {renderItems(group.memories, true)}
              </div>
            </section>
          ))}
        </div>
      ) : (
        <div className={isCompact ? 'space-y-2' : 'space-y-3'}>
          {renderItems(processedMemories, false)}
        </div>
      )}

      {/* Loading State */}
      {archivalLoading && (
        <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800 p-8 text-center">
          <div className="flex items-center justify-center gap-3 mb-2">
            <div className="w-4 h-4 border-2 border-neutral-700 dark:border-white border-t-transparent animate-spin rounded-full"></div>
            <p className="text-neutral-800 dark:text-white font-bold uppercase">
              {t('archival.loading')}
            </p>
          </div>
        </div>
      )}

      {/* Load More Button */}
      {archivalHasMore && !archivalLoading && archivalMemories.length > 0 && (
        <BrutalButton onClick={handleLoadMore} surface="flat" className="w-full py-2.5 text-xs">
          {t('archival.loadMore')}
        </BrutalButton>
      )}
    </div>
  );
};
