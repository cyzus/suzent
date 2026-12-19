import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeftIcon,
  FolderIcon,
  LinkIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  Squares2X2Icon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { setMcpServerEnabled, setPluginInstalled, type PluginInfo } from '../../lib/api';
import { useSkills } from '../../hooks/useSkills';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalDialog } from '../BrutalDialog';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { PageLoading } from '../PageLoading';
import { RefreshButton } from '../RefreshButton';
import { McpRegistryPanel, type McpRegistrySource } from '../settings/McpRegistryPanel';
import type { SettingsCategory } from '../settings/SettingsNavigation';
import { SkillsDiscoverPanel, type SkillRegistrySource } from '../skills/SkillsDiscoverPanel';
import {
  compareItems,
  connectionItem,
  matchesQuery,
  pluginItem,
  skillItem,
  type CatalogItem,
  type CatalogKind,
} from './catalog';
import { BrowsePlugins } from './BrowsePlugins';
import { CatalogDetail } from './CatalogDetail';
import { CatalogRow } from './CatalogRow';
import { useConnectionsAndPlugins } from './useConnectionsAndPlugins';

type Filter = 'all' | CatalogKind;
type BrowseTab = 'plugins' | 'skills' | 'connections';

interface PluginsViewProps {
  chatId?: string | null;
  onOpenSettings?: (category: SettingsCategory) => void;
}

const FILTERS: { id: Filter; labelKey: string }[] = [
  { id: 'all', labelKey: 'pluginsView.filters.all' },
  { id: 'skill', labelKey: 'pluginsView.filters.skills' },
  { id: 'connection', labelKey: 'pluginsView.filters.connections' },
  { id: 'plugin', labelKey: 'pluginsView.filters.plugins' },
];

function AddMenu({
  onCustomConnection,
  onLocalSkill,
}: {
  onCustomConnection: () => void;
  onLocalSkill: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent): void => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent): void => {
      if (isImeComposing(event)) return;
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const entries = [
    {
      id: 'connection',
      icon: LinkIcon,
      label: t('pluginsView.add.connection'),
      hint: t('pluginsView.add.connectionHint'),
      onClick: onCustomConnection,
    },
    {
      id: 'skill',
      icon: FolderIcon,
      label: t('pluginsView.add.localSkill'),
      hint: t('pluginsView.add.localSkillHint'),
      onClick: onLocalSkill,
    },
  ];

  return (
    <div ref={ref} className="relative">
      <BrutalButton
        size="sm"
        variant="primary"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <PlusIcon className="h-4 w-4 stroke-2" aria-hidden="true" />
        {t('pluginsView.add.button')}
      </BrutalButton>
      {open && (
        <div
          role="menu"
          className="absolute right-0 top-full z-30 mt-1.5 w-72 border border-neutral-300 bg-white py-1 shadow-lg dark:border-zinc-700 dark:bg-zinc-900"
        >
          {entries.map(({ id, icon: Icon, label, hint, onClick }) => (
            <button
              key={id}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onClick();
              }}
              className="flex w-full items-start gap-3 px-3 py-2.5 text-left text-neutral-800 transition-colors hover:bg-neutral-100 dark:text-zinc-100 dark:hover:bg-zinc-800"
            >
              <Icon
                className="mt-0.5 h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                aria-hidden="true"
              />
              <span className="min-w-0">
                <span className="block font-sans text-xs font-medium">{label}</span>
                <span className="mt-0.5 block font-sans text-[11px] text-neutral-500 dark:text-zinc-400">
                  {hint}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const SKILL_SOURCES: { id: SkillRegistrySource; labelKey: string }[] = [
  { id: 'all', labelKey: 'registry.sources.all' },
  { id: 'curated', labelKey: 'registry.sources.curated' },
  { id: 'skills_sh', labelKey: 'registry.sources.skillsSh' },
];

const CONNECTION_SOURCES: { id: McpRegistrySource; labelKey: string }[] = [
  { id: 'all', labelKey: 'registry.sources.all' },
  { id: 'github', labelKey: 'registry.sources.github' },
  { id: 'official', labelKey: 'registry.sources.official' },
];

const SEARCH_PLACEHOLDERS: Record<BrowseTab, string> = {
  plugins: 'pluginsView.browse.searchPlugins',
  skills: 'registry.common.searchSkillsPlaceholder',
  connections: 'registry.common.searchMcpPlaceholder',
};

function BrowsePane({
  plugins,
  pluginsLoading,
  busyPluginId,
  onBack,
  onRefreshPlugins,
  onInstallPlugin,
  onOpenPlugin,
  onSkillInstalled,
  onConnectionInstalled,
}: {
  plugins: PluginInfo[];
  pluginsLoading: boolean;
  busyPluginId: string | null;
  onBack: () => void;
  onRefreshPlugins: () => void;
  onInstallPlugin: (plugin: PluginInfo) => void;
  onOpenPlugin: (item: CatalogItem) => void;
  onSkillInstalled: () => void;
  onConnectionInstalled: () => Promise<void>;
}): React.ReactElement {
  const { t } = useI18n();
  const [tab, setTab] = useState<BrowseTab>('plugins');
  const [query, setQuery] = useState('');
  const [skillSource, setSkillSource] = useState<SkillRegistrySource>('all');
  const [connectionSource, setConnectionSource] = useState<McpRegistrySource>('all');
  const [skillsLoading, setSkillsLoading] = useState(false);
  const [connectionsLoading, setConnectionsLoading] = useState(false);
  const [skillsNonce, setSkillsNonce] = useState(0);
  const [connectionsNonce, setConnectionsNonce] = useState(0);

  const sources =
    tab === 'skills'
      ? SKILL_SOURCES.map((source) => ({
          ...source,
          active: skillSource === source.id,
          select: () => setSkillSource(source.id),
        }))
      : tab === 'connections'
        ? CONNECTION_SOURCES.map((source) => ({
            ...source,
            active: connectionSource === source.id,
            select: () => setConnectionSource(source.id),
          }))
        : [];

  const refresh = (): void => {
    if (tab === 'plugins') onRefreshPlugins();
    else if (tab === 'skills') setSkillsNonce((n) => n + 1);
    else setConnectionsNonce((n) => n + 1);
  };
  const refreshing =
    tab === 'plugins' ? pluginsLoading : tab === 'skills' ? skillsLoading : connectionsLoading;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <BrutalIconButton label={t('pluginsView.browse.back')} onClick={onBack} className="-ml-1.5">
          <ArrowLeftIcon className="h-5 w-5 stroke-2" />
        </BrutalIconButton>
        <h2 className="mr-auto font-sans text-xl font-semibold leading-tight tracking-tight text-neutral-900 dark:text-white">
          {t('pluginsView.browse.title')}
        </h2>
        <BrutalSegmentedTabs
          value={tab}
          onChange={setTab}
          tabs={[
            { id: 'plugins', label: t('pluginsView.filters.plugins') },
            { id: 'skills', label: t('pluginsView.filters.skills') },
            { id: 'connections', label: t('pluginsView.filters.connections') },
          ]}
          tabClassName="px-3 py-1 font-sans text-xs font-medium normal-case tracking-normal"
        />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-48 flex-1">
          <MagnifyingGlassIcon className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400" />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (isImeComposing(event)) return;
              if (event.key === 'Escape' && query) {
                event.stopPropagation();
                setQuery('');
              }
            }}
            placeholder={t(SEARCH_PLACEHOLDERS[tab])}
            aria-label={t(SEARCH_PLACEHOLDERS[tab])}
            className="w-full border border-neutral-200 bg-white py-1.5 pl-8 pr-2.5 font-sans text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:focus:border-zinc-500"
          />
        </div>
        {sources.map((source) => (
          <BrutalButton
            key={source.id}
            size="xs"
            surface="flat"
            isActive={source.active}
            onClick={source.select}
          >
            {t(source.labelKey)}
          </BrutalButton>
        ))}
        <RefreshButton
          onClick={refresh}
          label={t('registry.common.refresh')}
          spinning={refreshing}
        />
      </div>

      {tab === 'plugins' && (
        <BrowsePlugins
          plugins={plugins}
          query={query}
          busyId={busyPluginId}
          onInstall={onInstallPlugin}
          onOpen={onOpenPlugin}
        />
      )}
      {tab === 'skills' && (
        <SkillsDiscoverPanel
          query={query}
          source={skillSource}
          refreshNonce={skillsNonce}
          onLoadingChange={setSkillsLoading}
          onInstalled={onSkillInstalled}
        />
      )}
      {tab === 'connections' && (
        <McpRegistryPanel
          embedded={{
            query,
            source: connectionSource,
            refreshNonce: connectionsNonce,
            onLoadingChange: setConnectionsLoading,
          }}
          onInstalled={() => onConnectionInstalled()}
        />
      )}
    </div>
  );
}

export function PluginsView({ chatId, onOpenSettings }: PluginsViewProps): React.ReactElement {
  const { t } = useI18n();
  const skillsState = useSkills();
  const { skills, loadSkills, reload: reloadSkills, toggle: toggleSkill } = skillsState;
  const { connections, plugins, loading, error, load, setConnections, setPlugins } =
    useConnectionsAndPlugins();
  const [filter, setFilter] = useState<Filter>('all');
  const [query, setQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingPlugin, setPendingPlugin] = useState<PluginInfo | null>(null);
  // Plugins removed on this visit stay listed, switched off, so a removal can be undone.
  const [removedIds, setRemovedIds] = useState<ReadonlySet<string>>(new Set());
  const searchRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    void loadSkills(chatId);
  }, [chatId, loadSkills]);

  useEffect(() => {
    if (searchOpen) searchRef.current?.focus();
  }, [searchOpen]);

  const items = useMemo<CatalogItem[]>(
    () => [
      ...skills.map((skill) => skillItem(skill, t)),
      ...connections.map((connection) => connectionItem(connection, t)),
      ...plugins.map((plugin) => pluginItem(plugin, t)),
    ],
    [skills, connections, plugins, t]
  );

  const installed = useMemo(
    () =>
      items.filter(
        (item) => item.kind !== 'plugin' || item.plugin.enabled || removedIds.has(item.plugin.id)
      ),
    [items, removedIds]
  );

  const counts = useMemo(() => {
    const result: Record<Filter, number> = {
      all: installed.length,
      skill: 0,
      connection: 0,
      plugin: 0,
    };
    installed.forEach((item) => (result[item.kind] += 1));
    return result;
  }, [installed]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return installed
      .filter((item) => (filter === 'all' || item.kind === filter) && matchesQuery(item, needle))
      .sort(compareItems);
  }, [installed, filter, query]);

  const openItem = items.find((item) => item.key === openKey) ?? null;

  const quietReload = useCallback(() => load(true), [load]);

  const refreshAll = async (): Promise<void> => {
    await Promise.all([reloadSkills(chatId), load()]);
  };

  const installPlugin = async (plugin: PluginInfo, installing: boolean): Promise<void> => {
    const key = `plugin:${plugin.id}`;
    setBusyKey(key);
    try {
      const updated = await setPluginInstalled(plugin.id, installing);
      setPlugins((previous) => previous.map((p) => (p.id === updated.id ? updated : p)));
      if (!installing) setRemovedIds((previous) => new Set(previous).add(plugin.id));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
      await load(true);
    } finally {
      setBusyKey(null);
    }
  };

  const requestInstall = (plugin: PluginInfo): void => {
    setActionError(null);
    if (plugin.hasCode && plugin.source !== 'builtin') setPendingPlugin(plugin);
    else void installPlugin(plugin, true);
  };

  const toggleItem = async (item: CatalogItem): Promise<void> => {
    setActionError(null);
    if (item.kind === 'skill') {
      await toggleSkill(item.skill.id, chatId);
      return;
    }
    if (item.kind === 'plugin') {
      const { plugin } = item;
      if (plugin.enabled) await installPlugin(plugin, false);
      else requestInstall(plugin);
      return;
    }
    const { name, enabled } = item.connection;
    setBusyKey(item.key);
    setConnections((previous) =>
      previous.map((c) => (c.name === name ? { ...c, enabled: !enabled } : c))
    );
    try {
      await setMcpServerEnabled(name, !enabled);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyKey(null);
      await load(true);
    }
  };

  const shownError = actionError || error || skillsState.error;
  const initialLoad = (loading || skillsState.loading) && items.length === 0;

  return (
    <div className="mx-auto h-full w-full max-w-4xl overflow-y-auto px-4 py-8 scrollbar-thin md:px-8">
      {browsing ? (
        <BrowsePane
          plugins={plugins}
          pluginsLoading={loading}
          onRefreshPlugins={() => void load()}
          busyPluginId={busyKey?.startsWith('plugin:') ? busyKey.slice('plugin:'.length) : null}
          onBack={() => setBrowsing(false)}
          onInstallPlugin={requestInstall}
          onOpenPlugin={(item) => setOpenKey(item.key)}
          onSkillInstalled={() => void loadSkills(chatId)}
          onConnectionInstalled={quietReload}
        />
      ) : (
        <div className="space-y-6">
          <header className="flex flex-wrap items-end gap-4">
            <div className="mr-auto min-w-0">
              <h2 className="font-sans text-xl font-semibold leading-tight tracking-tight text-neutral-900 dark:text-white">
                {t('pluginsView.title')}
              </h2>
              <p className="mt-1 font-sans text-xs text-neutral-500 dark:text-zinc-400">
                {t('pluginsView.subtitle')}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <BrutalButton size="sm" surface="flat" onClick={() => setBrowsing(true)}>
                <Squares2X2Icon className="h-4 w-4" aria-hidden="true" />
                {t('pluginsView.browse.button')}
              </BrutalButton>
              <AddMenu
                onCustomConnection={() => onOpenSettings?.('mcp')}
                onLocalSkill={() => void reloadSkills(chatId)}
              />
            </div>
          </header>

          <div className="flex items-center gap-3 border-b border-neutral-200 dark:border-zinc-800">
            <nav
              className="-mb-px flex min-w-0 flex-1 gap-5 overflow-x-auto scrollbar-none"
              aria-label={t('pluginsView.title')}
            >
              {FILTERS.map(({ id, labelKey }) => {
                const active = filter === id;
                return (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setFilter(id)}
                    className={`shrink-0 border-b-2 pb-2.5 pt-1 font-sans text-xs font-medium transition-colors ${
                      active
                        ? 'border-zinc-900 text-neutral-900 dark:border-zinc-100 dark:text-white'
                        : 'border-transparent text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white'
                    }`}
                  >
                    {t(labelKey)}
                    <span className="ml-1.5 font-mono text-[11px] font-normal tabular-nums text-neutral-400 dark:text-zinc-500">
                      {counts[id]}
                    </span>
                  </button>
                );
              })}
            </nav>
            <div className="flex shrink-0 items-center gap-1 pb-1.5">
              {searchOpen ? (
                <div className="relative">
                  <MagnifyingGlassIcon className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
                  <input
                    ref={searchRef}
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    onKeyDown={(event) => {
                      if (isImeComposing(event)) return;
                      if (event.key === 'Escape') {
                        event.stopPropagation();
                        setQuery('');
                        setSearchOpen(false);
                      }
                    }}
                    onBlur={() => {
                      if (!query.trim()) setSearchOpen(false);
                    }}
                    placeholder={t('pluginsView.searchPlaceholder')}
                    aria-label={t('pluginsView.searchPlaceholder')}
                    className="w-40 border border-neutral-200 bg-white py-1 pl-7 pr-2 font-sans text-xs text-neutral-900 placeholder:text-neutral-400 focus:border-neutral-400 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:focus:border-zinc-500 sm:w-52"
                  />
                </div>
              ) : (
                <BrutalIconButton
                  label={t('pluginsView.search')}
                  onClick={() => setSearchOpen(true)}
                >
                  <MagnifyingGlassIcon className="h-4 w-4 stroke-2" />
                </BrutalIconButton>
              )}
              <RefreshButton
                onClick={() => void refreshAll()}
                spinning={loading || skillsState.loading}
              />
            </div>
          </div>

          {shownError && (
            <div
              role="alert"
              className="flex items-start gap-3 border border-brutal-red/40 bg-red-50/70 p-3 font-sans text-xs text-brutal-red dark:bg-red-950/20"
            >
              <p className="min-w-0 flex-1 whitespace-pre-wrap">{shownError}</p>
              {actionError && (
                <button
                  type="button"
                  onClick={() => setActionError(null)}
                  aria-label={t('common.close')}
                >
                  <XMarkIcon className="h-4 w-4 stroke-2" />
                </button>
              )}
            </div>
          )}

          {initialLoad ? (
            <PageLoading variant="plugins" label={t('pluginsView.loading')} />
          ) : visible.length === 0 ? (
            <div className="py-16 text-center">
              <p className="font-sans text-xs text-neutral-500 dark:text-zinc-400">
                {query.trim() ? t('pluginsView.noMatches') : t(`pluginsView.empty.${filter}`)}
              </p>
              {!query.trim() && (
                <BrutalButton
                  size="sm"
                  surface="flat"
                  className="mt-4"
                  onClick={() => setBrowsing(true)}
                >
                  {t('pluginsView.browse.button')}
                </BrutalButton>
              )}
            </div>
          ) : (
            <div className="page-reveal divide-y divide-neutral-200 dark:divide-zinc-800">
              {visible.map((item) => (
                <CatalogRow
                  key={item.key}
                  item={item}
                  busy={busyKey === item.key}
                  toggleLabel={
                    item.enabled
                      ? t('pluginsView.turnOffNamed', { name: item.name })
                      : t('pluginsView.turnOnNamed', { name: item.name })
                  }
                  onOpen={() => setOpenKey(item.key)}
                  onToggle={() => void toggleItem(item)}
                />
              ))}
            </div>
          )}
        </div>
      )}

      {openItem && (
        <CatalogDetail
          item={openItem}
          busy={busyKey === openItem.key}
          onClose={() => setOpenKey(null)}
          onToggle={() => void toggleItem(openItem)}
          onChanged={quietReload}
          onOpenSettings={onOpenSettings}
        />
      )}

      <BrutalDialog
        open={pendingPlugin !== null}
        title={t('pluginsView.thirdPartyTitle')}
        message={t('settings.plugins.confirmThirdParty')}
        onClose={() => setPendingPlugin(null)}
        actions={[
          { label: t('common.cancel') },
          {
            label: t('pluginsView.browse.install'),
            tone: 'primary',
            onClick: () => {
              if (pendingPlugin) void installPlugin(pendingPlugin, true);
            },
          },
        ]}
      />
    </div>
  );
}
