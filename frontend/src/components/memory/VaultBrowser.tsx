import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import {
  ArrowPathIcon,
  ChevronRightIcon,
  ClockIcon,
  PencilSquareIcon,
  DocumentTextIcon,
  FolderIcon,
  LinkIcon,
  MagnifyingGlassIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { memoryApi } from '../../lib/memoryApi';
import { getApiBase, shownComputer } from '../../lib/api';
import { isDesktop, openExternal, openUrl } from '../../lib/desktop';
import { formatRelativeTime } from '../../lib/chatUtils';
import type { VaultFile, VaultPage, VaultPageChange, VaultPageHistory } from '../../types/memory';
import { BrutalIconButton } from '../BrutalButton';
import { BrutalDialog } from '../BrutalDialog';
import { MemoryMarkdown } from './MemoryMarkdown';

import { VaultAutosave } from './vaultAutosave';
const autosave = new VaultAutosave(memoryApi.saveVaultPage);

const START_PAGES = ['sovereign-brain/MEMORY.md', 'index.md'];

interface TreeFolder {
  name: string;
  path: string;
  folders: TreeFolder[];
  files: VaultFile[];
  count: number;
}

function buildTree(files: VaultFile[]): TreeFolder {
  const root: TreeFolder = { name: '', path: '', folders: [], files: [], count: 0 };
  for (const file of files) {
    const parts = file.path.split('/');
    let node = root;
    node.count += 1;
    for (const part of parts.slice(0, -1)) {
      const path = node.path ? `${node.path}/${part}` : part;
      let next = node.folders.find((f) => f.name === part);
      if (!next) {
        next = { name: part, path, folders: [], files: [], count: 0 };
        node.folders.push(next);
      }
      next.count += 1;
      node = next;
    }
    node.files.push(file);
  }
  return root;
}

function parentFolders(path: string): string[] {
  const parts = path.split('/').slice(0, -1);
  return parts.map((_, i) => parts.slice(0, i + 1).join('/'));
}

function fileName(path: string): string {
  return path.split('/').pop() ?? path;
}

function pageTitle(path: string): string {
  return fileName(path).replace(/\.md$/i, '');
}

/** `key: value` lines of a page's frontmatter, as [key, value]. */
function frontmatterPairs(content: string): [string, string][] {
  const match = content.match(/^\uFEFF?---\s*\n([\s\S]*?)\n---\s*(\n|$)/);
  if (!match) return [];
  return match[1]
    .split('\n')
    .map((line) => line.trim().match(/^([\w-]+):\s*(\S.*)$/))
    .filter((m): m is RegExpMatchArray => m !== null)
    .map((m): [string, string] => [m[1], m[2].replace(/^["']|["']$/g, '')])
    .slice(0, 8);
}

/** Whether the page opens with its own `# Title`, so the file name is not shown twice. */
function startsWithTitle(content: string, title: string): boolean {
  const body = content.replace(/^\uFEFF?---\s*\n[\s\S]*?\n---\s*(\n|$)/, '').trimStart();
  const heading = body.match(/^#\s+(.+)/);
  return !!heading && heading[1].trim().toLowerCase() === title.toLowerCase();
}

/** A vault path, or a wikilink target as written, to the file Obsidian would open. */
function resolveTarget(files: VaultFile[], target: string): string | undefined {
  const clean = target.replace(/\\/g, '/').replace(/^\/+/, '').trim().toLowerCase();
  const paths = files.map((f) => f.path);
  const exact = paths.find((p) => {
    const lower = p.toLowerCase();
    return lower === clean || lower === `${clean}.md`;
  });
  if (exact) return exact;
  const name = clean.split('/').pop() ?? clean;
  return paths
    .filter((p) => {
      const base = (p.split('/').pop() ?? p).toLowerCase();
      return base === name || base === `${name}.md`;
    })
    .sort((a, b) => a.split('/').length - b.split('/').length)[0];
}

function isMarkdown(path: string): boolean {
  return /\.md$/i.test(path);
}

/**
 * Notes are what the vault is for. Scripts, logs and attachments an agent or a
 * plugin left beside them stay one click away instead of crowding the tree.
 */
function isNote(path: string): boolean {
  return /\.(md|canvas)$/i.test(path);
}

const ObsidianIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.8}
    strokeLinejoin="round"
    className={className}
    aria-hidden="true"
  >
    <path d="M9 2.5 17 6l2 8.5-5.5 7.5-7-3.5L5 11z" />
    <path d="M9 2.5 10.5 12 6.5 18.5M10.5 12 19 14.5M10.5 12l3 10" />
  </svg>
);

const FolderNode: React.FC<{
  folder: TreeFolder;
  depth: number;
  open: Set<string>;
  selected: string | null;
  onToggle: (path: string) => void;
  onSelect: (path: string) => void;
}> = ({ folder, depth, open, selected, onToggle, onSelect }) => {
  const { t } = useI18n();
  const indent = { paddingLeft: `${12 + depth * 14}px` };
  return (
    <>
      {folder.folders.map((child) => {
        const expanded = open.has(child.path);
        return (
          <React.Fragment key={child.path}>
            <button
              type="button"
              onClick={() => onToggle(child.path)}
              aria-expanded={expanded}
              style={indent}
              className="flex w-full items-center gap-1.5 py-1 pr-3 text-left text-[13px] font-bold hover:bg-neutral-100 dark:hover:bg-zinc-700"
            >
              <ChevronRightIcon
                className={`h-3.5 w-3.5 shrink-0 stroke-2 transition-transform ${expanded ? 'rotate-90' : ''}`}
              />
              <FolderIcon className="h-4 w-4 shrink-0" />
              <span className="min-w-0 flex-1 truncate">{child.name}</span>
              <span className="text-[11px] font-normal text-neutral-500">{child.count}</span>
            </button>
            {expanded && (
              <FolderNode
                folder={child}
                depth={depth + 1}
                open={open}
                selected={selected}
                onToggle={onToggle}
                onSelect={onSelect}
              />
            )}
          </React.Fragment>
        );
      })}
      {folder.files.map((file) => {
        const active = file.path === selected;
        return (
          <button
            key={file.path}
            ref={active ? (el) => el?.scrollIntoView({ block: 'nearest' }) : undefined}
            type="button"
            onClick={() => onSelect(file.path)}
            disabled={file.onlineOnly}
            title={file.onlineOnly ? t('memoryView.vault.onlineOnlyHint') : file.path}
            style={{ paddingLeft: `${30 + depth * 14}px` }}
            className={`flex w-full items-center gap-1.5 py-1 pr-3 text-left text-[13px] transition-colors ${
              active
                ? 'bg-neutral-200/80 font-semibold text-neutral-900 dark:bg-zinc-700 dark:text-white'
                : 'hover:bg-neutral-100 dark:hover:bg-zinc-700/60'
            } ${file.onlineOnly ? 'cursor-default italic text-neutral-500' : ''}`}
          >
            <DocumentTextIcon className="h-4 w-4 shrink-0 text-neutral-500 dark:text-neutral-400" />
            <span className="min-w-0 flex-1 truncate">{fileName(file.path)}</span>
            {file.conflict && (
              <span className="shrink-0 border border-amber-400/60 bg-amber-50 px-1 text-[10px] font-semibold text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/20 dark:text-amber-200">
                {t('memoryView.vault.copyBadge')}
              </span>
            )}
            {file.onlineOnly && (
              <span className="shrink-0 border border-neutral-300 px-1 text-[10px] font-medium text-neutral-600 dark:border-zinc-600 dark:text-neutral-300">
                {t('memoryView.vault.cloudBadge')}
              </span>
            )}
          </button>
        );
      })}
    </>
  );
};

function useAuthorLabel(): (change: VaultPageChange) => string {
  const { t } = useI18n();
  return (change) => {
    if (change.author === 'You') return t('memoryView.vault.by.you');
    if (change.author === 'Outside Suzent') return t('memoryView.vault.by.outside');
    if (change.chat) return t('memoryView.vault.by.chat');
    if (/^(Tidy-up|Lint)\b/.test(change.subject)) return t('memoryView.vault.by.tidyUp');
    return change.author;
  };
}

const PatchView: React.FC<{ patch: string }> = ({ patch }) => (
  <pre className="max-h-72 overflow-auto whitespace-pre-wrap wrap-break-word border border-neutral-200 bg-neutral-50 p-2 font-mono text-[11px] leading-4 dark:border-zinc-700 dark:bg-zinc-900">
    {patch
      .split('\n')
      .filter((line) => !/^(diff --git|index |--- |\+\+\+ )/.test(line))
      .map((line, i) => (
        <div
          key={i}
          className={
            line.startsWith('+')
              ? 'bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200'
              : line.startsWith('-')
                ? 'bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200'
                : line.startsWith('@@')
                  ? 'text-neutral-500'
                  : ''
          }
        >
          {line || ' '}
        </div>
      ))}
  </pre>
);

const HistoryList: React.FC<{
  path: string;
  history: VaultPageHistory | null;
  onRestored: () => void;
}> = ({ path, history, onRestored }) => {
  const { t, locale } = useI18n();
  const authorLabel = useAuthorLabel();
  const [openSha, setOpenSha] = useState<string | null>(null);
  const [patches, setPatches] = useState<Record<string, string>>({});
  const [restoring, setRestoring] = useState<VaultPageChange | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setOpenSha(null);
    setPatches({});
    setError(null);
  }, [path]);

  const toggle = async (sha: string): Promise<void> => {
    if (openSha === sha) return setOpenSha(null);
    setOpenSha(sha);
    if (patches[sha] !== undefined) return;
    try {
      const { patch } = await memoryApi.getVaultPageChange(path, sha);
      setPatches((prev) => ({ ...prev, [sha]: patch }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const restore = async (change: VaultPageChange): Promise<void> => {
    try {
      await memoryApi.restoreVaultPage(path, change.sha);
      onRestored();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  if (!history) return <p className="text-xs text-neutral-500">{t('memoryView.vault.loading')}</p>;
  if (!history.available) {
    return <p className="text-xs text-neutral-500">{t('memoryView.vault.noHistory')}</p>;
  }
  if (history.changes.length === 0) {
    return <p className="text-xs text-neutral-500">{t('memoryView.vault.noChanges')}</p>;
  }
  return (
    <div className="space-y-2">
      {error && <p className="text-xs text-brutal-red">{error}</p>}
      {history.changes.map((change) => (
        <div
          key={change.sha}
          className="space-y-1 border-b border-neutral-200 pb-2 last:border-b-0 dark:border-zinc-700"
        >
          <div className="flex flex-wrap items-baseline gap-x-2 text-xs">
            <span className="font-bold" title={new Date(change.date).toLocaleString(locale)}>
              {formatRelativeTime(change.date, locale)}
            </span>
            <span className="text-neutral-600 dark:text-neutral-400">{authorLabel(change)}</span>
            {change.device && (
              <span className="font-mono text-[11px] text-neutral-500">{change.device}</span>
            )}
            <span className="ml-auto font-mono text-[11px]">
              {change.added > 0 && (
                <span className="text-green-700 dark:text-green-400">+{change.added}</span>
              )}
              {change.deleted > 0 && (
                <span className="ml-1 text-red-700 dark:text-red-400">−{change.deleted}</span>
              )}
            </span>
          </div>
          <p className="text-xs leading-5">{change.subject}</p>
          <div className="flex gap-3 text-xs">
            <button
              type="button"
              onClick={() => void toggle(change.sha)}
              aria-expanded={openSha === change.sha}
              className="font-bold underline-offset-2 hover:underline"
            >
              {openSha === change.sha
                ? t('memoryView.vault.hideChange')
                : t('memoryView.vault.showChange')}
            </button>
            <button
              type="button"
              onClick={() => setRestoring(change)}
              className="font-bold underline-offset-2 hover:underline"
            >
              {t('memoryView.vault.restore')}
            </button>
          </div>
          {openSha === change.sha &&
            (patches[change.sha] === undefined ? (
              <p className="text-xs text-neutral-500">{t('memoryView.vault.loading')}</p>
            ) : (
              <PatchView patch={patches[change.sha] || t('memoryView.vault.noDiff')} />
            ))}
        </div>
      ))}
      <BrutalDialog
        open={restoring !== null}
        title={t('memoryView.vault.restoreTitle')}
        message={t('memoryView.vault.restoreMessage', {
          when: restoring ? new Date(restoring.date).toLocaleString(locale) : '',
        })}
        onClose={() => setRestoring(null)}
        actions={[
          { label: t('common.cancel'), onClick: () => setRestoring(null) },
          {
            label: t('memoryView.vault.restore'),
            tone: 'primary',
            onClick: async () => {
              const change = restoring;
              setRestoring(null);
              if (change) await restore(change);
            },
          },
        ]}
      />
    </div>
  );
};

interface VaultBrowserProps {
  /** A page to open, from a memory card; a new object reopens the same page. */
  openTarget?: { target: string } | null;
}

export const VaultBrowser: React.FC<VaultBrowserProps> = ({ openTarget }) => {
  const { t, locale } = useI18n();
  const [files, setFiles] = useState<VaultFile[] | null>(null);
  const [truncated, setTruncated] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [page, setPage] = useState<VaultPage | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [history, setHistory] = useState<VaultPageHistory | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<{ path: string; snippet: string }[] | null>(null);
  const [vaultPath, setVaultPath] = useState<{ path: string; obsidian: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [panel, setPanel] = useState<'links' | 'history' | null>(null);
  const [linksError, setLinksError] = useState<string | null>(null);
  const linksRequest = useRef<number | null>(null);
  useSyncExternalStore(autosave.subscribe, autosave.snapshot);
  const draft = selected ? autosave.drafts.get(selected) : undefined;
  useEffect(
    () =>
      autosave.onSaved((path, text, meta) => {
        setPage((current) =>
          current?.path === path
            ? {
                ...current,
                content: text,
                links: meta.links ?? current.links,
                modified: meta.modified ?? Date.now() / 1000,
                backlinks: null,
              }
            : current
        );
      }),
    []
  );
  useEffect(
    () => () => {
      if (selected) void autosave.flush(selected);
    },
    [selected]
  );
  const [editing, setEditing] = useState(false);
  const [showProps, setShowProps] = useState(false);

  const loadFiles = useCallback(async (): Promise<VaultFile[]> => {
    try {
      const data = await memoryApi.listVaultFiles();
      setFiles(data.files);
      setTruncated(data.truncated);
      setError(null);
      return data.files;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setFiles([]);
      return [];
    }
  }, []);

  // The tab mounts afresh each time a card opens a page, so only the first target counts.
  const firstTarget = useRef(openTarget);

  const select = useCallback((path: string) => {
    setSelected(path);
    setOpen((prev) => new Set([...prev, ...parentFolders(path)]));
  }, []);

  useEffect(() => {
    void loadFiles().then((list) => {
      const start =
        (firstTarget.current && resolveTarget(list, firstTarget.current.target)) ??
        START_PAGES.find((p) => list.some((f) => f.path === p)) ??
        list.find((f) => isMarkdown(f.path) && !f.onlineOnly)?.path;
      if (start) select(start);
    });
    fetch(`${getApiBase()}/memory/notebook`)
      .then((r) => (r.ok ? r.json() : null))
      .then((status) => status && setVaultPath({ path: status.path, obsidian: status.obsidian }))
      .catch(() => setVaultPath(null));
  }, [loadFiles, select]);

  // Only the newest navigation may fill the page: a slow answer for the page
  // left behind would otherwise show its history beside another page's path.
  const loadSeq = useRef(0);
  const loadPage = useCallback(async (path: string) => {
    const seq = ++loadSeq.current;
    setEditing(false);
    setPanel(null);
    linksRequest.current = null;
    setLinksError(null);
    setPage(null);
    setPageError(null);
    setHistory(null);
    try {
      await autosave.flush(path);
      const next = await memoryApi.getVaultPage(path, false);
      if (seq === loadSeq.current) setPage(next);
    } catch (err) {
      if (seq === loadSeq.current) setPageError(err instanceof Error ? err.message : String(err));
    }
    let history: VaultPageHistory;
    try {
      history = await memoryApi.getVaultPageHistory(path);
    } catch {
      history = { available: false, changes: [] };
    }
    if (seq === loadSeq.current) setHistory(history);
  }, []);

  useEffect(() => {
    if (selected) void loadPage(selected);
  }, [selected, loadPage]);

  useEffect(() => {
    const needle = query.trim();
    if (!needle) {
      setResults(null);
      return;
    }
    const timer = window.setTimeout(() => {
      memoryApi
        .searchVault(needle)
        .then(setResults)
        .catch(() => setResults([]));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  const otherCount = useMemo(() => (files ?? []).filter((f) => !isNote(f.path)).length, [files]);
  const tree = useMemo(
    () => buildTree((files ?? []).filter((f) => showAll || isNote(f.path) || f.path === selected)),
    [files, showAll, selected]
  );
  const selectedFile = files?.find((f) => f.path === selected);

  const refresh = async (): Promise<void> => {
    await loadFiles();
    if (selected) await loadPage(selected);
  };

  const openInObsidian = async (): Promise<void> => {
    if (!vaultPath) return;
    const target = selected ? `${vaultPath.path}/${selected}` : vaultPath.path;
    const url = `obsidian://open?path=${encodeURIComponent(target)}`;
    if (!isDesktop()) return openUrl(url);
    try {
      await openExternal(url);
    } catch {
      setError(t('settings.data.notebook.obsidianFailed'));
    }
  };

  const toggleFolder = (path: string): void =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });

  if (files !== null && files.length === 0 && !error) {
    return (
      <div className="border border-neutral-200 bg-white p-6 text-sm dark:border-zinc-700 dark:bg-zinc-800">
        {t('memoryView.vault.empty')}
      </div>
    );
  }

  const meta = page?.content ? frontmatterPairs(page.content) : [];
  const backlinks = page?.backlinks ?? [];
  const linksLabel = page?.backlinks
    ? `${t('memoryView.vault.backlinks')} · ${backlinks.length}`
    : t('memoryView.vault.backlinks');
  const togglePanel = (next: 'links' | 'history'): void => {
    setPanel(panel === next ? null : next);
    if (next !== 'links' || panel === next || !page || page.backlinks !== null) return;
    const seq = loadSeq.current;
    if (linksRequest.current === seq) return;
    linksRequest.current = seq;
    setLinksError(null);
    void memoryApi
      .getVaultPage(page.path)
      .then(({ backlinks: found }) => {
        if (loadSeq.current === seq)
          setPage((current) => current && { ...current, backlinks: found });
      })
      .catch((err: unknown) => {
        if (loadSeq.current === seq)
          setLinksError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (linksRequest.current === seq) linksRequest.current = null;
      });
  };

  const backlinkList = linksError ? (
    <p role="alert">{linksError}</p>
  ) : !page?.backlinks ? (
    <p className="text-xs text-neutral-500">{t('memoryView.vault.loading')}</p>
  ) : backlinks.length === 0 ? (
    <p className="text-xs text-neutral-500">{t('memoryView.vault.noBacklinks')}</p>
  ) : (
    <ul className="space-y-0.5">
      {backlinks.map((path) => (
        <li key={path}>
          <button
            type="button"
            onClick={() => select(path)}
            title={path}
            className="flex w-full items-baseline gap-2 px-1 py-1 text-left hover:bg-neutral-100 dark:hover:bg-zinc-700"
          >
            <span className="shrink-0 text-[13px] font-bold">{pageTitle(path)}</span>
            <span className="min-w-0 truncate font-mono text-[10px] text-neutral-500">{path}</span>
          </button>
        </li>
      ))}
    </ul>
  );

  return (
    <div className="flex flex-col border border-neutral-200 bg-white text-neutral-900 dark:border-zinc-700 dark:bg-zinc-800 dark:text-white lg:h-full lg:min-h-0 lg:flex-row">
      <aside className="flex max-h-[25dvh] flex-col border-b border-neutral-200 dark:border-zinc-700 lg:max-h-none lg:w-[clamp(9rem,18%,13rem)] lg:shrink-0 lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-1 border-b border-neutral-200 p-2 dark:border-zinc-700">
          <label className="flex min-w-0 flex-1 items-center gap-1.5 border border-neutral-300 bg-white px-2 py-1 focus-within:border-neutral-500 dark:border-zinc-600 dark:bg-zinc-900 dark:focus-within:border-zinc-400">
            <MagnifyingGlassIcon
              className="h-3.5 w-3.5 shrink-0 text-neutral-400"
              aria-hidden="true"
            />
            <span className="sr-only">{t('memoryView.vault.search')}</span>
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t('memoryView.vault.search')}
              className="min-w-0 flex-1 bg-transparent text-[13px] outline-hidden"
            />
          </label>
          <BrutalIconButton onClick={() => void refresh()} label={t('memoryView.vault.refresh')}>
            <ArrowPathIcon className="h-4 w-4 stroke-2" />
          </BrutalIconButton>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto py-1 scrollbar-thin scrollbar-stable">
          {results !== null ? (
            results.length === 0 ? (
              <p className="px-3 py-2 text-xs text-neutral-500">
                {t('memoryView.vault.noResults')}
              </p>
            ) : (
              results.map((r) => (
                <button
                  key={r.path}
                  type="button"
                  onClick={() => select(r.path)}
                  className={`block w-full px-3 py-1.5 text-left hover:bg-neutral-100 dark:hover:bg-zinc-700 ${
                    r.path === selected
                      ? 'bg-neutral-200/80 text-neutral-900 dark:bg-zinc-700 dark:text-white'
                      : ''
                  }`}
                >
                  <span className="block truncate text-[13px] font-bold">{pageTitle(r.path)}</span>
                  <span className="block truncate font-mono text-[10px] text-neutral-500">
                    {r.path}
                  </span>
                  {r.snippet && <span className="line-clamp-2 block text-[11px]">{r.snippet}</span>}
                </button>
              ))
            )
          ) : (
            <FolderNode
              folder={tree}
              depth={0}
              open={open}
              selected={selected}
              onToggle={toggleFolder}
              onSelect={select}
            />
          )}
          {truncated && results === null && (
            <p className="px-3 py-2 text-[11px] text-neutral-500">
              {t('memoryView.vault.truncated')}
            </p>
          )}
        </div>
        {results === null && otherCount > 0 && (
          <button
            type="button"
            onClick={() => setShowAll((v) => !v)}
            className="border-t border-neutral-200 px-3 py-1.5 text-left text-[11px] text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900 dark:border-zinc-700 dark:hover:bg-zinc-700 dark:hover:text-white"
          >
            {showAll
              ? t('memoryView.vault.hideOtherFiles')
              : t('memoryView.vault.showOtherFiles', { count: otherCount })}
          </button>
        )}
      </aside>

      <main className="min-w-0 flex-1 overflow-y-auto px-4 py-4 md:px-5 scrollbar-thin scrollbar-stable">
        {error && <p className="mb-3 text-sm text-brutal-red">{error}</p>}
        {selected && (
          <div className="mb-4">
            <div className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-neutral-500">
                {selected}
                {page && (
                  <>
                    {' · '}
                    {t('memoryView.vault.modified', {
                      when: formatRelativeTime(
                        new Date(page.modified * 1000).toISOString(),
                        locale
                      ),
                    })}
                  </>
                )}
              </span>
              <div className="flex shrink-0 items-center">
                {page &&
                  page.path === selected &&
                  page.content !== null &&
                  !editing &&
                  isMarkdown(page.path) && (
                    <BrutalIconButton label={t('common.edit')} onClick={() => setEditing(true)}>
                      <PencilSquareIcon className="h-4 w-4" />
                    </BrutalIconButton>
                  )}
                <BrutalIconButton
                  onClick={() => togglePanel('links')}
                  disabled={!page}
                  label={linksLabel}
                  aria-pressed={panel === 'links'}
                  className={`w-auto! px-1.5! ${panel === 'links' ? 'bg-neutral-200! dark:bg-zinc-600!' : ''}`}
                >
                  <LinkIcon className="h-4 w-4 stroke-2" />
                  {backlinks.length > 0 && (
                    <span className="ml-1 font-mono text-xs">{backlinks.length}</span>
                  )}
                </BrutalIconButton>
                <BrutalIconButton
                  onClick={() => togglePanel('history')}
                  label={t('memoryView.vault.history')}
                  aria-pressed={panel === 'history'}
                  className={panel === 'history' ? 'bg-neutral-200! dark:bg-zinc-600!' : ''}
                >
                  <ClockIcon className="h-4 w-4 stroke-2" />
                </BrutalIconButton>
                {vaultPath?.obsidian && !shownComputer() && (
                  <BrutalIconButton
                    onClick={() => void openInObsidian()}
                    label={t('settings.data.notebook.openObsidian')}
                  >
                    <ObsidianIcon className="h-4 w-4" />
                  </BrutalIconButton>
                )}
              </div>
            </div>
            {!(page?.content && startsWithTitle(page.content, pageTitle(selected))) && (
              <h2 className="mt-2 font-brutal text-xl uppercase tracking-tight">
                {pageTitle(selected)}
              </h2>
            )}
            {meta.length > 0 && (
              <div className="mt-1">
                <button
                  type="button"
                  onClick={() => setShowProps((v) => !v)}
                  aria-expanded={showProps}
                  className="flex max-w-full items-center gap-1 text-left font-mono text-[11px] text-neutral-500 hover:text-brutal-black dark:hover:text-white"
                >
                  <ChevronRightIcon
                    className={`h-3 w-3 shrink-0 stroke-2 transition-transform ${showProps ? 'rotate-90' : ''}`}
                  />
                  <span className="truncate">
                    {showProps
                      ? t('memoryView.vault.properties')
                      : meta
                          .filter(([key]) => key !== 'title')
                          .map(([, value]) => value)
                          .join(' · ')}
                  </span>
                </button>
                {showProps && (
                  <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5 border-l-2 border-neutral-200 pl-3 font-mono text-[11px] dark:border-zinc-600">
                    {meta.map(([key, value]) => (
                      <React.Fragment key={key}>
                        <dt className="text-neutral-500">{key}</dt>
                        <dd className="wrap-break-word">{value}</dd>
                      </React.Fragment>
                    ))}
                  </dl>
                )}
              </div>
            )}
          </div>
        )}
        <div>
          {selectedFile?.conflict && (
            <p className="mb-4 border border-amber-300/70 bg-amber-50/70 p-2 text-sm text-amber-950 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200">
              {t('memoryView.vault.conflictNote')}
            </p>
          )}
          {pageError && <p className="text-sm text-brutal-red">{pageError}</p>}
          {Array.from(autosave.drafts)
            .filter(([, d]) => d.error)
            .map(([path, d]) => (
              <div key={path} role="alert" className="mb-2 text-sm text-brutal-red">
                {path} ·{' '}
                {t(
                  d.error === 409 ? 'memoryView.vault.editConflict' : 'memoryView.vault.saveFailed'
                )}
                {d.error === 409 ? (
                  <button
                    className="ml-2 underline"
                    onClick={() => {
                      autosave.discardFailed(path);
                      if (path === selected) void loadPage(path);
                    }}
                  >
                    {t('memoryView.vault.discardDraft')}
                  </button>
                ) : (
                  <button
                    className="ml-2 underline"
                    onClick={() => void autosave.flush(path, true)}
                  >
                    {t('memoryView.vault.retrySave')}
                  </button>
                )}
              </div>
            ))}
          {page &&
            (page.content === null ? (
              <p className="text-sm text-neutral-500">{t('memoryView.vault.cannotShow')}</p>
            ) : isMarkdown(page.path) ? (
              editing && selected === page.path ? (
                <textarea
                  autoFocus
                  aria-label={t('memoryView.vault.editNote')}
                  className="min-h-[60dvh] w-full resize-y border border-neutral-300 bg-white p-3 font-mono text-sm leading-6 focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:focus:border-zinc-400"
                  value={(draft?.text ?? page.content).replace(/\r\n/g, '\n')}
                  onChange={(event) => {
                    const original = page.content ?? '';
                    const text = original.includes('\r\n')
                      ? event.target.value.replace(/\n/g, '\r\n')
                      : event.target.value;
                    autosave.edit(page.path, original, text);
                  }}
                  onBlur={() => {
                    setEditing(false);
                    void autosave.flush(page.path);
                  }}
                />
              ) : (
                <div
                  className="min-h-16 cursor-text"
                  onClick={(event) => {
                    if (
                      page.path === selected &&
                      !(event.target as Element).closest('a,button,input,summary') &&
                      !window.getSelection()?.toString()
                    )
                      setEditing(true);
                  }}
                >
                  <MemoryMarkdown
                    content={draft?.text ?? page.content}
                    variant="document"
                    links={page.links}
                    onOpenPage={select}
                  />
                </div>
              )
            ) : (
              <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs">
                {page.content}
              </pre>
            ))}
        </div>
      </main>

      {selected && panel && (
        <aside className="border-t border-neutral-200 dark:border-zinc-700 lg:w-[clamp(10rem,20%,15rem)] lg:shrink-0 lg:overflow-y-auto lg:border-l lg:border-t-0 scrollbar-thin">
          <section className="space-y-2 p-4">
            <h3 className="text-sm font-bold">
              {panel === 'links' ? linksLabel : t('memoryView.vault.history')}
            </h3>
            {panel === 'links' ? (
              backlinkList
            ) : (
              <HistoryList path={selected} history={history} onRestored={() => void refresh()} />
            )}
          </section>
        </aside>
      )}
    </div>
  );
};
