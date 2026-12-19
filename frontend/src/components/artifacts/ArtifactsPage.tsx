import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ChatBubbleLeftRightIcon,
  ListBulletIcon,
  MagnifyingGlassIcon,
  RectangleStackIcon,
  Squares2X2Icon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { getApiBase, getSandboxServeUrl } from '../../lib/api';
import { formatRelativeTime } from '../../lib/chatUtils';
import type { ChatArtifactKind } from '../../lib/chatArtifacts';
import { isImeComposing } from '../../lib/ime';
import { ArtifactActions, ArtifactCard, ArtifactCover, revealArtifact } from './ArtifactCard';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { RefreshButton } from '../RefreshButton';
import { FileViewer } from '../FileViewer';
import { ImageViewer } from '../ImageViewer';

type ArtifactKind = ChatArtifactKind;

interface IndexedArtifact {
  path: string;
  name: string;
  kind: ArtifactKind;
  project_id: string;
  chat_id: string | null;
  chat_title: string | null;
  serve_chat_id: string | null;
  modified: number;
  size: number;
}

interface ArtifactProject {
  id: string;
  name: string;
  count: number;
}

type KindFilter = 'all' | 'image' | 'media' | 'file';

const KIND_FILTERS: KindFilter[] = ['all', 'image', 'media', 'file'];

type ViewMode = 'grid' | 'list';

const VIEW_STORAGE_KEY = 'suzent.artifacts.view';

/** Projects shown as chips; the rest go behind a "more" menu so the row stays one line. */
const MAX_PROJECT_CHIPS = 5;

function readViewMode(): ViewMode {
  try {
    return localStorage.getItem(VIEW_STORAGE_KEY) === 'list' ? 'list' : 'grid';
  } catch {
    return 'grid';
  }
}

function matchesKind(filter: KindFilter, kind: ArtifactKind): boolean {
  if (filter === 'all') return true;
  if (filter === 'media') return kind === 'video' || kind === 'audio';
  return filter === kind;
}

function serveUrl(item: IndexedArtifact): string {
  return getSandboxServeUrl(item.serve_chat_id || '', item.path, undefined, {
    version: String(item.modified),
  });
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

interface ArtifactsPageProps {
  onOpenChat: (chatId: string) => void;
}

interface ArtifactsSnapshot {
  projects: ArtifactProject[];
  items: IndexedArtifact[];
}

let cachedSnapshot: ArtifactsSnapshot | null = null;

/** Everything the agent delivered, across projects. */
export const ArtifactsPage: React.FC<ArtifactsPageProps> = ({ onOpenChat }) => {
  const { t, locale } = useI18n();
  const [projects, setProjects] = useState<ArtifactProject[]>(() => cachedSnapshot?.projects ?? []);
  const [items, setItems] = useState<IndexedArtifact[]>(() => cachedSnapshot?.items ?? []);
  const [loading, setLoading] = useState(false);
  const [loaded, setLoaded] = useState(() => cachedSnapshot !== null);
  const [error, setError] = useState<string | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [kind, setKind] = useState<KindFilter>('all');
  const [query, setQuery] = useState('');
  const [viewingImage, setViewingImage] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState<IndexedArtifact | null>(null);
  const [view, setView] = useState<ViewMode>(readViewMode);
  const [showAllProjects, setShowAllProjects] = useState(false);

  const changeView = (next: ViewMode): void => {
    setView(next);
    try {
      localStorage.setItem(VIEW_STORAGE_KEY, next);
    } catch {
      // Remembering the view is a convenience; the page works without it.
    }
  };

  const load = useCallback(async (): Promise<void> => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${getApiBase()}/artifacts`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = (await response.json()) as {
        projects: ArtifactProject[];
        items: IndexedArtifact[];
      };
      cachedSnapshot = { projects: data.projects, items: data.items };
      setProjects(data.projects);
      setItems(data.items);
    } catch {
      setError(t('artifactsPage.loadFailed'));
    } finally {
      setLoading(false);
      setLoaded(true);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  const inProject = useMemo(
    () => items.filter((item) => !projectId || item.project_id === projectId),
    [items, projectId]
  );

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return inProject.filter(
      (item) =>
        matchesKind(kind, item.kind) &&
        (!needle ||
          item.name.toLowerCase().includes(needle) ||
          (item.chat_title || '').toLowerCase().includes(needle))
    );
  }, [inProject, kind, query]);

  /** One section per project; items arrive newest first, so the most recent project leads. */
  const sections = useMemo(() => {
    const byProject = new Map<string, IndexedArtifact[]>();
    visible.forEach((item) => {
      byProject.set(item.project_id, [...(byProject.get(item.project_id) ?? []), item]);
    });
    return [...byProject.entries()].map(([id, sectionItems]) => ({
      id,
      name: projects.find((project) => project.id === id)?.name ?? '',
      items: sectionItems,
    }));
  }, [visible, projects]);

  const imageUrls = useMemo(
    () => visible.filter((item) => item.kind === 'image' && item.serve_chat_id).map(serveUrl),
    [visible]
  );

  const open = (item: IndexedArtifact): void => {
    if (!item.serve_chat_id) revealArtifact(item.path);
    else if (item.kind === 'image') setViewingImage(serveUrl(item));
    else setPreviewing(item);
  };

  const kindCount = (filter: KindFilter): number =>
    inProject.filter((item) => matchesKind(filter, item.kind)).length;

  const kindLabel: Record<KindFilter, string> = {
    all: t('artifactsPage.kinds.all'),
    image: t('artifacts.images'),
    media: t('artifacts.media'),
    file: t('artifacts.files'),
  };

  const actions = (item: IndexedArtifact): React.ReactNode => <ArtifactActions path={item.path} />;

  const chatLink = (item: IndexedArtifact): React.ReactNode =>
    item.chat_id ? (
      <button
        type="button"
        onClick={() => onOpenChat(item.chat_id as string)}
        title={t('artifactsPage.openChat')}
        className="flex min-w-0 items-center gap-1 text-[11px] text-neutral-500 hover:text-brutal-black hover:underline dark:text-neutral-400 dark:hover:text-white"
      >
        <ChatBubbleLeftRightIcon className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span className="truncate">{item.chat_title || t('artifactsPage.untitledChat')}</span>
      </button>
    ) : (
      <span className="truncate text-[11px] text-neutral-400 dark:text-neutral-500">
        {t('artifactsPage.inLibrary')}
      </span>
    );

  const meta = (item: IndexedArtifact): string =>
    `${formatRelativeTime(new Date(item.modified * 1000).toISOString(), locale)} · ${formatSize(item.size)}`;

  const extLabel = (name: string): string => {
    const dot = name.lastIndexOf('.');
    return dot > 0
      ? name
          .slice(dot + 1)
          .toUpperCase()
          .slice(0, 5)
      : 'FILE';
  };

  const row = (item: IndexedArtifact): React.ReactNode => {
    const hasVisualThumb =
      (item.kind === 'image' || item.kind === 'video') && Boolean(item.serve_chat_id);
    return (
      <li
        key={item.path}
        className="group flex min-w-0 items-center gap-3 px-2.5 py-2 transition-colors hover:bg-neutral-50 dark:hover:bg-zinc-800/60"
      >
        <button
          type="button"
          onClick={() => open(item)}
          title={item.path}
          aria-label={item.name}
          className="relative flex h-9 w-12 shrink-0 items-center justify-center overflow-hidden border border-neutral-200 bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-800/70"
        >
          {hasVisualThumb ? (
            <ArtifactCover kind={item.kind} name={item.name} src={serveUrl(item)} />
          ) : (
            <span className="font-mono text-[10px] font-medium uppercase tracking-wide text-neutral-500 dark:text-zinc-400">
              {extLabel(item.name)}
            </span>
          )}
        </button>
        <div className="flex min-w-0 flex-1 flex-col gap-0.5 sm:flex-row sm:items-center sm:gap-4">
          <button
            type="button"
            onClick={() => open(item)}
            title={item.name}
            className="min-w-0 truncate text-left font-mono text-xs font-medium text-neutral-800 hover:text-neutral-950 hover:underline dark:text-zinc-100 dark:hover:text-white sm:w-2/5 sm:shrink-0"
          >
            {item.name}
          </button>
          <div className="min-w-0 flex-1">{chatLink(item)}</div>
        </div>
        <span className="hidden shrink-0 font-sans text-[11px] tabular-nums text-neutral-400 dark:text-zinc-500 md:block">
          {meta(item)}
        </span>
        <div className="flex shrink-0 gap-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
          {actions(item)}
        </div>
      </li>
    );
  };

  const card = (item: IndexedArtifact): React.ReactNode => (
    <ArtifactCard
      key={item.path}
      kind={item.kind}
      name={item.name}
      src={item.serve_chat_id ? serveUrl(item) : null}
      title={item.path}
      onOpen={() => open(item)}
      actions={actions(item)}
    >
      {chatLink(item)}
      <span className="shrink-0 font-sans text-[11px] tabular-nums text-neutral-400 dark:text-zinc-500">
        {meta(item)}
      </span>
    </ArtifactCard>
  );

  const projectChip = (id: string | null, label: string, count: number): React.ReactNode => {
    const selected = projectId === id;
    return (
      <button
        key={id ?? 'all'}
        type="button"
        aria-pressed={selected}
        onClick={() => setProjectId(id)}
        className={`flex max-w-[16rem] shrink-0 items-center gap-1.5 border px-2.5 py-1 font-sans text-xs transition-colors duration-150 ${
          selected
            ? 'border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900'
            : 'border-neutral-200 bg-white text-neutral-600 hover:border-neutral-300 hover:text-neutral-900 dark:border-zinc-700 dark:bg-zinc-800/70 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:text-white'
        }`}
      >
        <span className="min-w-0 truncate">{label}</span>
        <span
          className={`font-mono text-[10.5px] tabular-nums ${
            selected ? 'opacity-75' : 'text-neutral-400 dark:text-zinc-500'
          }`}
        >
          {count}
        </span>
      </button>
    );
  };

  const visibleProjects = projects.filter((project) => project.count > 0);
  const hiddenProjects = showAllProjects ? [] : visibleProjects.slice(MAX_PROJECT_CHIPS);
  const chipProjects = visibleProjects.filter(
    (project, index) => showAllProjects || index < MAX_PROJECT_CHIPS || project.id === projectId
  );
  const hiddenCount = hiddenProjects.filter((project) => project.id !== projectId).length;
  const canCollapse = showAllProjects && visibleProjects.length > MAX_PROJECT_CHIPS;

  return (
    <div className="h-full w-full overflow-y-auto scrollbar-thin px-4 md:px-8 py-7 space-y-5 max-w-7xl mx-auto">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <RectangleStackIcon className="h-6 w-6 shrink-0 text-neutral-700 dark:text-zinc-200" />
          <div>
            <h2 className="font-sans text-xl font-semibold leading-tight tracking-tight text-neutral-900 dark:text-white">
              {t('artifactsPage.title')}
            </h2>
            <p className="mt-0.5 font-sans text-xs tabular-nums text-neutral-500 dark:text-zinc-400">
              {t('artifactsPage.summary', {
                count: items.length,
                projects: visibleProjects.length,
              })}
            </p>
          </div>
        </div>
        <div className="flex w-full items-center gap-2 sm:w-auto">
          <div className="relative flex-1 sm:flex-none">
            <MagnifyingGlassIcon className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (isImeComposing(event)) return;
                if (event.key === 'Escape') setQuery('');
              }}
              placeholder={t('artifactsPage.search')}
              aria-label={t('artifactsPage.search')}
              className="w-full border border-neutral-200 bg-white py-1.5 pl-8 pr-2.5 font-sans text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:focus:border-zinc-500 sm:w-64"
            />
          </div>
          <div
            role="group"
            aria-label={t('artifactsPage.view')}
            className="flex shrink-0 border border-neutral-200 bg-neutral-100/80 p-0.5 dark:border-zinc-700 dark:bg-zinc-900"
          >
            {(['grid', 'list'] as const).map((mode) => {
              const Icon = mode === 'grid' ? Squares2X2Icon : ListBulletIcon;
              const active = view === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={active}
                  title={t(`artifactsPage.views.${mode}`)}
                  aria-label={t(`artifactsPage.views.${mode}`)}
                  onClick={() => changeView(mode)}
                  className={`flex h-7 w-7 items-center justify-center transition-colors ${
                    active
                      ? 'bg-white text-neutral-900 shadow-xs dark:bg-zinc-700 dark:text-white'
                      : 'text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </button>
              );
            })}
          </div>
          <RefreshButton onClick={() => void load()} spinning={loading} />
        </div>
      </header>

      <BrutalSegmentedTabs
        tabs={KIND_FILTERS.map((filter) => ({
          id: filter,
          label: kindLabel[filter],
          trailing: (
            <span className="font-mono text-[10.5px] font-normal tabular-nums opacity-60">
              {kindCount(filter)}
            </span>
          ),
        }))}
        value={kind}
        onChange={setKind}
        tabClassName="flex-1 gap-1.5 px-2 py-2 font-sans text-xs font-medium normal-case tracking-normal"
      />

      {error ? (
        <div className="border border-brutal-red/40 bg-red-50/70 p-4 font-sans text-xs text-brutal-red dark:bg-red-950/20">
          {error}
        </div>
      ) : (
        <div className="space-y-5">
          {(visibleProjects.length > 1 || projectId !== null) && (
            <nav
              aria-label={t('artifactsPage.projects')}
              className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 scrollbar-thin md:flex-wrap md:overflow-visible"
            >
              {projectChip(null, t('artifactsPage.allProjects'), items.length)}
              {chipProjects.map((project) => projectChip(project.id, project.name, project.count))}
              {(hiddenCount > 0 || canCollapse) && (
                <button
                  type="button"
                  aria-expanded={showAllProjects}
                  onClick={() => setShowAllProjects((current) => !current)}
                  className="shrink-0 border border-dashed border-neutral-300 px-2.5 py-1 font-sans text-xs text-neutral-600 transition-colors hover:border-neutral-400 hover:text-neutral-900 dark:border-zinc-600 dark:text-zinc-300 dark:hover:border-zinc-400 dark:hover:text-white"
                >
                  {showAllProjects
                    ? t('artifactsPage.fewerProjects')
                    : t('artifactsPage.moreProjects', { count: hiddenCount })}
                </button>
              )}
            </nav>
          )}

          <div className="min-w-0 space-y-7">
            {loaded && visible.length === 0 && (
              <div className="flex flex-col items-center border border-dashed border-neutral-200 px-6 py-14 text-center dark:border-zinc-700">
                <RectangleStackIcon className="mb-3 h-7 w-7 text-neutral-400 dark:text-zinc-500" />
                <p className="font-sans text-sm font-medium text-neutral-700 dark:text-zinc-200">
                  {items.length === 0 ? t('artifactsPage.empty') : t('artifactsPage.noMatches')}
                </p>
                {items.length === 0 && (
                  <p className="mt-1.5 max-w-sm text-xs text-neutral-500 dark:text-zinc-400">
                    {t('artifactsPage.emptyHint')}
                  </p>
                )}
              </div>
            )}

            {sections.map((section) => (
              <section key={section.id} className="space-y-3">
                {!projectId && (
                  <div className="flex items-center gap-3">
                    <h3 className="font-sans text-xs font-semibold tracking-wide text-neutral-700 dark:text-zinc-200">
                      {section.name}
                    </h3>
                    <span className="h-px flex-1 bg-neutral-200/80 dark:bg-zinc-800" />
                    <span className="font-mono text-[11px] tabular-nums text-neutral-400 dark:text-zinc-500">
                      {section.items.length}
                    </span>
                  </div>
                )}
                {view === 'grid' ? (
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(190px,1fr))] md:gap-4">
                    {section.items.map(card)}
                  </div>
                ) : (
                  <ul className="divide-y divide-neutral-200/80 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-900">
                    {section.items.map(row)}
                  </ul>
                )}
              </section>
            ))}
          </div>
        </div>
      )}

      <ImageViewer
        src={viewingImage}
        images={imageUrls}
        onNavigate={setViewingImage}
        onClose={() => setViewingImage(null)}
      />
      <FileViewer
        filePath={previewing?.path ?? null}
        fileName={previewing?.name ?? null}
        chatId={previewing?.serve_chat_id ?? null}
        onClose={() => setPreviewing(null)}
        inheritChatVolumes={false}
      />
    </div>
  );
};
