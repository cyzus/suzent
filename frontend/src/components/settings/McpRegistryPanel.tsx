import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  MagnifyingGlassIcon,
  XMarkIcon,
  ExclamationTriangleIcon,
  ArrowTopRightOnSquareIcon,
  GlobeAltIcon,
  ServerStackIcon,
} from '@heroicons/react/24/outline';
import {
  fetchMcpRegistry,
  installMcpRegistryServer,
  type McpProbeResult,
  type RegistryMcpArgSpec,
  type RegistryMcpPackage,
  type RegistryMcpRemote,
  type RegistryMcpServer,
  type RegistryProviderHealth,
} from '../../lib/api';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { RefreshButton } from '../RefreshButton';
import { CollapsibleSettingsCard } from './SettingsCard';
import { useI18n } from '../../i18n';
import { AddButton } from '../plugins/AddButton';
import { isImeComposing } from '../../lib/ime';

export type McpRegistrySource = 'all' | 'github' | 'official';

interface McpRegistryPanelProps {
  onInstalled: (name: string, probe?: McpProbeResult) => Promise<void>;
  /** Render the browser directly with its own search bar, without the outer collapsible card. */
  inline?: boolean;
  /**
   * Show the list straight away, without the collapsible card or its own
   * search row; the page around it supplies the search instead.
   */
  embedded?: {
    query: string;
    source: McpRegistrySource;
    refreshNonce: number;
    onLoadingChange?: (loading: boolean) => void;
  };
}

type InstallOption =
  | { kind: 'remote'; index: number; remote: RegistryMcpRemote; label: string }
  | { kind: 'package'; index: number; pkg: RegistryMcpPackage; label: string };

const McpServerIcon: React.FC<{ server: RegistryMcpServer; size?: 'sm' | 'md' }> = ({
  server,
  size = 'sm',
}) => {
  const [failed, setFailed] = useState(false);
  const box = size === 'md' ? 'h-9 w-9' : 'h-7 w-7';
  const glyph = size === 'md' ? 'h-4 w-4' : 'h-3.5 w-3.5';

  if (server.icon_url && !failed) {
    return (
      <span
        className={`${box} shrink-0 inline-flex items-center justify-center overflow-hidden`}
      >
        <img
          src={server.icon_url}
          alt={server.title}
          className="h-full w-full object-cover"
          loading="lazy"
          onError={() => setFailed(true)}
        />
      </span>
    );
  }

  return (
    <span
      className={`${box} shrink-0 inline-flex items-center justify-center text-neutral-500 dark:text-zinc-400`}
    >
      <ServerStackIcon className={glyph} />
    </span>
  );
};

function suggestLocalName(registryName: string): string {
  const tail = registryName.split('/').pop() || registryName;
  return tail.replace(/[^a-zA-Z0-9._-]+/g, '-').replace(/^-+|-+$/g, '') || 'mcp-server';
}

function argSpecKey(spec: RegistryMcpArgSpec, idx: number): string {
  return spec.name || spec.valueHint || `arg_${idx}`;
}

interface ArgInput {
  key: string;
  description?: string;
  placeholder?: string;
  isRequired?: boolean;
}

/**
 * The fields an argument asks the user for. A templated value such as
 * `{path}` is filled from its variables, which the installer reads by name.
 */
function argInputs(spec: RegistryMcpArgSpec, idx: number): ArgInput[] {
  if (spec.value !== undefined && spec.variables) {
    return Object.entries(spec.variables).map(([name, variable]) => ({
      key: name,
      description: variable.description,
      placeholder: variable.default,
      isRequired: variable.isRequired,
    }));
  }
  if (spec.value !== undefined) return [];
  return [
    {
      key: argSpecKey(spec, idx),
      description: spec.description,
      placeholder: spec.default,
      isRequired: spec.isRequired,
    },
  ];
}

function buildPreviewString(
  option: InstallOption | undefined,
  envValues: Record<string, string>,
  argValues: Record<string, string>,
  varValues: Record<string, string>
): string {
  if (!option) return '';
  if (option.kind === 'remote') {
    let url = option.remote.url;
    for (const [k, v] of Object.entries(varValues)) {
      if (v) url = url.replace(`{${k}}`, v);
    }
    return `${option.remote.type.toUpperCase()} ${url}`;
  }
  const pkg = option.pkg;
  const reg = (pkg.registryType || pkg.registry_name || '').toLowerCase();
  const id = pkg.identifier || pkg.name || '';
  const ver = pkg.version || '';
  const hint = pkg.runtimeHint || pkg.runtime_hint || '';

  const collectArgs = (specs: RegistryMcpArgSpec[] | undefined): string[] => {
    const out: string[] = [];
    (specs || []).forEach((spec, i) => {
      const key = argSpecKey(spec, i);
      const val =
        spec.value !== undefined && spec.variables
          ? Object.entries(spec.variables).reduce(
              (text, [name, variable]) =>
                text.split(`{${name}}`).join(argValues[name] || variable.default || ''),
              spec.value
            )
          : spec.value !== undefined
            ? spec.value
            : argValues[key] || spec.default || '';
      if (!val) return;
      if (spec.type === 'named' && spec.name) {
        out.push(spec.name, val);
      } else {
        out.push(val);
      }
    });
    return out;
  };

  const rArgs = collectArgs(pkg.runtimeArguments);
  const pArgs = collectArgs(pkg.packageArguments);

  let cmd = hint;
  let tokens: string[] = [];
  if (reg === 'npm' || (!reg && ['npx', 'npm', 'pnpx', 'bunx'].includes(hint))) {
    cmd = ['npx', 'pnpx', 'bunx'].includes(hint) ? hint : 'npx';
    const base = [...rArgs];
    if (cmd === 'npx' && !base.includes('-y') && !base.includes('--yes')) base.unshift('-y');
    tokens = [...base, ver ? `${id}@${ver}` : id, ...pArgs];
  } else if (reg === 'pypi' || (!reg && ['uvx', 'pipx', 'python'].includes(hint))) {
    const pinned = ver ? `${id}==${ver}` : id;
    cmd = hint === 'pipx' ? 'pipx' : 'uvx';
    tokens = hint === 'pipx' ? ['run', ...rArgs, pinned, ...pArgs] : [...rArgs, pinned, ...pArgs];
  } else if (reg === 'oci' || hint === 'docker') {
    cmd = hint || 'docker';
    const envFlags = Object.keys(envValues)
      .filter((k) => envValues[k])
      .flatMap((k) => ['-e', k]);
    tokens = ['run', '-i', '--rm', ...envFlags, ...rArgs, ver ? `${id}:${ver}` : id, ...pArgs];
  } else {
    cmd = hint || id;
    tokens = [...rArgs, ...pArgs];
  }
  return [cmd, ...tokens].join(' ');
}

export const McpRegistryPanel: React.FC<McpRegistryPanelProps> = ({
  onInstalled,
  inline,
  embedded,
}) => {
  const { t } = useI18n();
  const [open, setOpen] = useState(!!embedded || !!inline);
  const [ownQuery, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [ownSource, setSource] = useState<McpRegistrySource>('all');
  const query = embedded ? embedded.query : ownQuery;
  const source = embedded ? embedded.source : ownSource;
  const refreshNonce = embedded?.refreshNonce ?? 0;
  const onLoadingChange = embedded?.onLoadingChange;
  const [items, setItems] = useState<RegistryMcpServer[]>([]);
  const [health, setHealth] = useState<RegistryProviderHealth[]>([]);
  const [nextCursors, setNextCursors] = useState<Record<string, string | null>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<RegistryMcpServer | null>(null);
  const [localName, setLocalName] = useState('');
  const [optionIdx, setOptionIdx] = useState(0);
  const [envValues, setEnvValues] = useState<Record<string, string>>({});
  const [headerValues, setHeaderValues] = useState<Record<string, string>>({});
  const [argValues, setArgValues] = useState<Record<string, string>>({});
  const [varValues, setVarValues] = useState<Record<string, string>>({});
  const [enableAfter, setEnableAfter] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [installError, setInstallError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [query]);

  const load = useCallback(
    async (opts?: {
      refresh?: boolean;
      cursor?: string | null;
      cursorSource?: McpRegistrySource;
      append?: boolean;
    }) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchMcpRegistry({
          q: debouncedQuery,
          // A cursor belongs to one provider, so page that provider alone.
          source: opts?.cursor && opts.cursorSource ? opts.cursorSource : source,
          cursor: opts?.cursor ?? null,
          limit: 20,
          refresh: opts?.refresh,
        });
        setItems((prev) => {
          if (!opts?.append) return res.items;
          const seen = new Set(prev.map((i) => i.name.toLowerCase()));
          return [...prev, ...res.items.filter((i) => !seen.has(i.name.toLowerCase()))];
        });
        setHealth(res.source_health);
        setNextCursors(res.next_cursors || {});
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    },
    [debouncedQuery, source]
  );

  useEffect(() => {
    if (!open) return;
    void load();
  }, [open, load]);

  useEffect(() => {
    if (refreshNonce > 0) void load({ refresh: true });
    // Only an explicit refresh from the page reloads past the cache.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshNonce]);

  useEffect(() => {
    onLoadingChange?.(loading);
  }, [loading, onLoadingChange]);

  useEffect(() => {
    if (!selected) return;
    const onKey = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === 'Escape') setSelected(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selected]);

  const installOptions = useMemo<InstallOption[]>(() => {
    if (!selected) return [];
    const opts: InstallOption[] = [];
    selected.remotes.forEach((remote, index) => {
      opts.push({
        kind: 'remote',
        index,
        remote,
        label: t('registry.mcp.remoteOption', { type: remote.type }),
      });
    });
    selected.packages.forEach((pkg, index) => {
      const reg = (
        pkg.registryType ||
        pkg.registry_name ||
        pkg.runtimeHint ||
        'stdio'
      ).toUpperCase();
      const id = pkg.identifier || pkg.name || 'package';
      opts.push({
        kind: 'package',
        index,
        pkg,
        label: t('registry.mcp.packageOption', { registry: reg, identifier: id }),
      });
    });
    return opts;
  }, [selected, t]);

  const activeOption = installOptions[optionIdx];

  const openInstallModal = (server: RegistryMcpServer) => {
    setSelected(server);
    setLocalName(suggestLocalName(server.name));
    setOptionIdx(0);
    setEnvValues({});
    setHeaderValues({});
    setArgValues({});
    setVarValues({});
    setEnableAfter(false);
    setInstallError(null);
  };

  const handleConfirmInstall = async () => {
    if (!selected || !activeOption) return;
    setInstalling(true);
    setInstallError(null);
    try {
      const res = await installMcpRegistryServer({
        server: selected,
        provider: selected.provider,
        kind: activeOption.kind,
        index: activeOption.index,
        local_name: localName.trim() || undefined,
        env: envValues,
        headers: headerValues,
        args: argValues,
        variables: varValues,
        enable: enableAfter,
      });
      setItems((prev) =>
        prev.map((s) =>
          s.uid === selected.uid ? { ...s, installed: true, installed_name: res.name } : s
        )
      );
      setSelected(null);
      await onInstalled(res.name, res.probe);
    } catch (err) {
      setInstallError(err instanceof Error ? err.message : String(err));
    } finally {
      setInstalling(false);
    }
  };

  const degradedSources = useMemo(
    () => health.filter((h) => h.status === 'degraded' || h.status === 'stale'),
    [health]
  );

  const loadMoreTarget = useMemo<{ source: McpRegistrySource; cursor: string } | null>(() => {
    const candidates: McpRegistrySource[] =
      source !== 'all' ? [source] : debouncedQuery ? [] : ['github', 'official'];
    for (const candidate of candidates) {
      const cursor = nextCursors[candidate];
      if (cursor) return { source: candidate, cursor };
    }
    return null;
  }, [source, debouncedQuery, nextCursors]);

  const previewCommand = useMemo(
    () => buildPreviewString(activeOption, envValues, argValues, varValues),
    [activeOption, envValues, argValues, varValues]
  );

  const list = (
    <div className="space-y-3">
      {!embedded && (
        <>
          <p className="text-xs text-neutral-600 dark:text-neutral-400">
            {t('registry.mcp.discoverSubtitle')}
          </p>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <MagnifyingGlassIcon className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (isImeComposing(e)) return;
                  if (e.key === 'Enter') setDebouncedQuery(query.trim());
                }}
                placeholder={t('registry.common.searchMcpPlaceholder')}
                className="w-full border border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-900 py-1.5 pl-8 pr-3 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
              />
            </div>

            <div className="flex items-center gap-1">
              {(['all', 'github', 'official'] as const).map((src) => (
                <BrutalButton
                  key={src}
                  size="xs"
                  surface="flat"
                  isActive={source === src}
                  onClick={() => setSource(src)}
                >
                  {src === 'all'
                    ? t('registry.sources.all')
                    : src === 'github'
                      ? t('registry.sources.github')
                      : t('registry.sources.official')}
                </BrutalButton>
              ))}
            </div>

            <RefreshButton
              onClick={() => void load({ refresh: true })}
              label={t('registry.common.refresh')}
              spinning={loading}
            />
          </div>
        </>
      )}

      {degradedSources.length > 0 && (
        <div className="flex items-center gap-2 border border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-950/30 px-3 py-2 font-mono text-xs text-amber-900 dark:text-amber-200">
          <ExclamationTriangleIcon className="h-4 w-4 shrink-0" />
          <span>
            {t('registry.common.degradedNotice', {
              sources: degradedSources.map((s) => s.provider).join(', '),
            })}
          </span>
        </div>
      )}

      {error && (
        <div className="border border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-950/30 p-3 font-mono text-xs text-red-800 dark:text-red-200">
          {error}
        </div>
      )}

      {loading && items.length === 0 ? (
        <p className="py-6 text-center font-mono text-xs text-neutral-500">
          {t('registry.common.loading')}
        </p>
      ) : items.length === 0 ? (
        <p className="py-6 text-center font-mono text-xs text-neutral-500">
          {t('registry.common.empty')}
        </p>
      ) : (
        <div
          className={
            embedded ? 'space-y-2' : 'space-y-2 max-h-[420px] overflow-y-auto pr-1 scrollbar-thin'
          }
        >
          {items.map((srv) => (
            <div
              key={srv.uid}
              className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900 p-3 flex items-start justify-between gap-3"
            >
              <McpServerIcon server={srv} size="sm" />
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-xs font-black truncate">{srv.title}</span>
                  {srv.version && (
                    <span className="font-mono text-[10px] text-neutral-500">v{srv.version}</span>
                  )}
                  <span className="px-1.5 py-0.5 font-mono text-[10px] uppercase border border-neutral-200 dark:border-zinc-700 bg-neutral-100 dark:bg-zinc-800">
                    {srv.provider}
                  </span>
                  {srv.transports.map((tr) => (
                    <span
                      key={tr}
                      className="px-1.5 py-0.5 font-mono text-[10px] bg-neutral-100 dark:bg-zinc-800 text-neutral-600 dark:text-neutral-300"
                    >
                      {tr}
                    </span>
                  ))}
                  {typeof srv.stars === 'number' && (
                    <span className="font-mono text-[10px] text-neutral-500">
                      ★ {srv.stars.toLocaleString()}
                    </span>
                  )}
                </div>
                <p className="font-mono text-[10px] text-neutral-500 truncate">{srv.name}</p>
                {srv.description && (
                  <p className="text-xs text-neutral-600 dark:text-neutral-300 line-clamp-2">
                    {srv.description}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                {(srv.repository_url || srv.website_url) && (
                  <a
                    href={srv.repository_url || srv.website_url || '#'}
                    target="_blank"
                    rel="noreferrer"
                    className="p-1.5 text-neutral-500 hover:text-brutal-black dark:hover:text-white"
                    title={t('registry.mcp.openHomepage')}
                  >
                    <ArrowTopRightOnSquareIcon className="h-4 w-4" />
                  </a>
                )}
                <AddButton
                  name={srv.title}
                  added={!!srv.installed}
                  onClick={() => openInstallModal(srv)}
                />
              </div>
            </div>
          ))}
          {loadMoreTarget && (
            <div className="pt-2 text-center">
              <BrutalButton
                size="xs"
                surface="flat"
                disabled={loading}
                onClick={() =>
                  void load({
                    cursor: loadMoreTarget.cursor,
                    cursorSource: loadMoreTarget.source,
                    append: true,
                  })
                }
              >
                {t('registry.common.loadMore')}
              </BrutalButton>
            </div>
          )}
        </div>
      )}
    </div>
  );

  return (
    <>
      {embedded || inline ? (
        list
      ) : (
        <CollapsibleSettingsCard
          open={open}
          onOpenChange={setOpen}
          openLabel={t('registry.mcp.browseButton')}
          closeLabel={t('registry.common.close')}
          iconTone="neutral"
          icon={<GlobeAltIcon className="w-5 h-5" />}
          title={t('registry.mcp.discoverTitle')}
        >
          {list}
        </CollapsibleSettingsCard>
      )}

      {selected && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => setSelected(null)}
        >
          <div
            className="w-full max-w-2xl max-h-[88vh] overflow-hidden bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 shadow-xl flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-neutral-200 dark:border-zinc-700 p-4 bg-white dark:bg-zinc-800">
              <div className="flex items-start gap-3 min-w-0">
                <McpServerIcon server={selected} size="md" />
                <div className="min-w-0">
                  <h3 className="font-brutal text-lg uppercase">{t('registry.mcp.modalTitle')}</h3>
                  <p className="font-mono text-xs text-neutral-500 truncate">{selected.name}</p>
                </div>
              </div>
              <BrutalIconButton
                onClick={() => setSelected(null)}
                label={t('registry.common.close')}
              >
                <XMarkIcon className="h-5 w-5 stroke-3" />
              </BrutalIconButton>
            </div>

            <div className="overflow-y-auto p-4 space-y-4 scrollbar-thin">
              {selected.description && (
                <p className="text-xs text-neutral-600 dark:text-neutral-300">
                  {selected.description}
                </p>
              )}

              {installOptions.length === 0 ? (
                <div className="border border-neutral-200 dark:border-zinc-700 p-4 font-mono text-xs space-y-2">
                  <p>{t('registry.mcp.noInstallTarget')}</p>
                  {(selected.website_url || selected.repository_url) && (
                    <a
                      href={selected.website_url || selected.repository_url || '#'}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 underline font-bold"
                    >
                      {t('registry.mcp.openHomepage')}
                      <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              ) : (
                <>
                  <div className="space-y-1">
                    <label className="block font-mono text-[11px] font-bold uppercase">
                      {t('registry.mcp.localNameLabel')}
                    </label>
                    <input
                      value={localName}
                      onChange={(e) => setLocalName(e.target.value)}
                      className="w-full border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-3 py-1.5 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                    />
                  </div>

                  {installOptions.length > 1 && (
                    <div className="space-y-1">
                      <label className="block font-mono text-[11px] font-bold uppercase">
                        {t('registry.mcp.transportOptionLabel')}
                      </label>
                      <div className="flex flex-wrap gap-1.5">
                        {installOptions.map((opt, i) => (
                          <BrutalButton
                            key={`${opt.kind}-${opt.index}`}
                            size="xs"
                            surface="flat"
                            isActive={optionIdx === i}
                            onClick={() => setOptionIdx(i)}
                          >
                            {opt.label}
                          </BrutalButton>
                        ))}
                      </div>
                    </div>
                  )}

                  {activeOption?.kind === 'remote' &&
                    activeOption.remote.variables &&
                    Object.keys(activeOption.remote.variables).length > 0 && (
                      <div className="space-y-2">
                        <p className="font-mono text-[11px] font-bold uppercase">
                          {t('registry.mcp.urlVarsTitle')}
                        </p>
                        {Object.entries(activeOption.remote.variables).map(([vname, vspec]) => (
                          <div key={vname} className="space-y-0.5">
                            <label className="font-mono text-xs">
                              {vname}
                              {vspec.isRequired && (
                                <span className="ml-1 text-brutal-red">
                                  ({t('registry.mcp.requiredTag')})
                                </span>
                              )}
                            </label>
                            <input
                              value={varValues[vname] || ''}
                              placeholder={vspec.default || vspec.description || ''}
                              onChange={(e) =>
                                setVarValues((prev) => ({ ...prev, [vname]: e.target.value }))
                              }
                              className="w-full border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2.5 py-1.5 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                            />
                          </div>
                        ))}
                      </div>
                    )}

                  {activeOption?.kind === 'remote' &&
                    (activeOption.remote.headers?.length || 0) > 0 && (
                      <div className="space-y-2">
                        <p className="font-mono text-[11px] font-bold uppercase">
                          {t('registry.mcp.headersTitle')}
                        </p>
                        {activeOption.remote.headers!.map((hdr) => (
                          <div key={hdr.name} className="space-y-0.5">
                            <label className="font-mono text-xs">
                              {hdr.name}
                              {hdr.isRequired && (
                                <span className="ml-1 text-brutal-red">
                                  ({t('registry.mcp.requiredTag')})
                                </span>
                              )}
                            </label>
                            <input
                              type={hdr.isSecret ? 'password' : 'text'}
                              value={headerValues[hdr.name] || ''}
                              placeholder={hdr.default || hdr.description || ''}
                              onChange={(e) =>
                                setHeaderValues((prev) => ({
                                  ...prev,
                                  [hdr.name]: e.target.value,
                                }))
                              }
                              className="w-full border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2.5 py-1.5 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                            />
                          </div>
                        ))}
                      </div>
                    )}

                  {activeOption?.kind === 'package' &&
                    (activeOption.pkg.environmentVariables?.length || 0) > 0 && (
                      <div className="space-y-2">
                        <p className="font-mono text-[11px] font-bold uppercase">
                          {t('registry.mcp.envVarsTitle')}
                        </p>
                        {activeOption.pkg.environmentVariables!.map((envVar) => (
                          <div key={envVar.name} className="space-y-0.5">
                            <label className="font-mono text-xs">
                              {envVar.name}
                              {envVar.isRequired && (
                                <span className="ml-1 text-brutal-red">
                                  ({t('registry.mcp.requiredTag')})
                                </span>
                              )}
                            </label>
                            {envVar.description && (
                              <p className="text-[11px] text-neutral-500">{envVar.description}</p>
                            )}
                            <input
                              type={envVar.isSecret ? 'password' : 'text'}
                              value={envValues[envVar.name] || ''}
                              placeholder={envVar.default || ''}
                              onChange={(e) =>
                                setEnvValues((prev) => ({
                                  ...prev,
                                  [envVar.name]: e.target.value,
                                }))
                              }
                              className="w-full border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2.5 py-1.5 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                            />
                          </div>
                        ))}
                      </div>
                    )}

                  {activeOption?.kind === 'package' &&
                    (activeOption.pkg.packageArguments || []).some(
                      (spec) => spec.value === undefined || Boolean(spec.variables)
                    ) && (
                      <div className="space-y-2">
                        <p className="font-mono text-[11px] font-bold uppercase">
                          {t('registry.mcp.argumentsTitle')}
                        </p>
                        {(activeOption.pkg.packageArguments || [])
                          .flatMap((spec, idx) => argInputs(spec, idx))
                          .map(({ key, description, placeholder, isRequired }) => (
                            <div key={key} className="space-y-0.5">
                              <label className="font-mono text-xs">
                                {key}
                                {isRequired && (
                                  <span className="ml-1 text-brutal-red">
                                    ({t('registry.mcp.requiredTag')})
                                  </span>
                                )}
                              </label>
                              {description && (
                                <p className="text-[11px] text-neutral-500">{description}</p>
                              )}
                              <input
                                value={argValues[key] || ''}
                                placeholder={placeholder || ''}
                                onChange={(e) =>
                                  setArgValues((prev) => ({ ...prev, [key]: e.target.value }))
                                }
                                className="w-full border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-900 px-2.5 py-1.5 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
                              />
                            </div>
                          ))}
                      </div>
                    )}

                  {previewCommand && (
                    <div className="space-y-1">
                      <p className="font-mono text-[11px] font-bold uppercase">
                        {t('registry.mcp.previewTitle')}
                      </p>
                      <pre className="border border-neutral-200 dark:border-zinc-700 bg-neutral-100 dark:bg-zinc-800 p-2.5 font-mono text-[11px] overflow-x-auto">
                        {previewCommand}
                      </pre>
                    </div>
                  )}

                  {installError && (
                    <p className="font-mono text-xs text-brutal-red">{installError}</p>
                  )}
                </>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-neutral-200 dark:border-zinc-700 p-4 bg-neutral-50 dark:bg-zinc-800">
              <label className="flex items-center gap-2 font-mono text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={enableAfter}
                  onChange={(e) => setEnableAfter(e.target.checked)}
                />
                <span>{t('registry.mcp.enableAfterInstall')}</span>
              </label>
              <div className="flex items-center gap-2">
                <BrutalButton size="sm" surface="flat" onClick={() => setSelected(null)}>
                  {t('registry.common.close')}
                </BrutalButton>
                {installOptions.length > 0 && (
                  <BrutalButton
                    size="sm"
                    variant="primary"
                    disabled={installing}
                    onClick={() => void handleConfirmInstall()}
                  >
                    {installing
                      ? t('registry.common.installing')
                      : t('registry.mcp.confirmInstall')}
                  </BrutalButton>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
