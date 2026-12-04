/**
 * The memory vault, read in place: a file tree, one page at a time with its
 * links working, the pages that link to it, and its history. Pages are edited
 * in Obsidian or any editor; the only change made here is restoring an earlier
 * version, which the vault history records as the user's own commit.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowPathIcon,
  ChevronRightIcon,
  DocumentTextIcon,
  FolderIcon,
  MagnifyingGlassIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { memoryApi } from '../../lib/memoryApi';
import { getApiBase, shownComputer } from '../../lib/api';
import { isDesktop, openExternal, openUrl } from '../../lib/desktop';
import { formatRelativeTime } from '../../lib/chatUtils';
import type { VaultFile, VaultPage, VaultPageChange, VaultPageHistory } from '../../types/memory';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalDialog } from '../BrutalDialog';
import { MemoryMarkdown } from './MemoryMarkdown';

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

/** `key: value` lines of a page's frontmatter, shown as small labels. */
function frontmatterPairs(content: string): string[] {
  const match = content.match(/^\uFEFF?---\s*\n([\s\S]*?)\n---\s*(\n|$)/);
  if (!match) return [];
  return match[1]
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => /^[\w-]+:\s*\S/.test(line))
    .slice(0, 6);
}

/** Whether the page opens with its own `# Title`, so the file name is not shown twice. */
function startsWithTitle(content: string, title: string): boolean {
  const body = content.replace(/^\uFEFF?---\s*\n[\s\S]*?\n---\s*(\n|$)/, '').trimStart();
  const heading = body.match(/^#\s+(.+)/);
  return !!heading && heading[1].trim().toLowerCase() === title.toLowerCase();
}

function isMarkdown(path: string): boolean {
  return /\.md$/i.test(path);
}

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
            type="button"
            onClick={() => onSelect(file.path)}
            disabled={file.onlineOnly}
            title={file.onlineOnly ? t('memoryView.vault.onlineOnlyHint') : file.path}
            style={{ paddingLeft: `${30 + depth * 14}px` }}
            className={`flex w-full items-center gap-1.5 py-1 pr-3 text-left text-[13px] ${
              active
                ? 'bg-brutal-yellow font-bold text-brutal-black'
                : 'hover:bg-neutral-100 dark:hover:bg-zinc-700'
            } ${file.onlineOnly ? 'cursor-default italic text-neutral-500' : ''}`}
          >
            <DocumentTextIcon className="h-4 w-4 shrink-0" />
            <span className="min-w-0 flex-1 truncate">{fileName(file.path)}</span>
            {file.conflict && (
              <span className="shrink-0 border border-brutal-black bg-brutal-yellow px-1 text-[10px] font-bold text-brutal-black">
                {t('memoryView.vault.copyBadge')}
              </span>
            )}
            {file.onlineOnly && (
              <span className="shrink-0 border border-brutal-black px-1 text-[10px] font-bold">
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
  <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words border-2 border-brutal-black bg-neutral-50 p-2 font-mono text-[11px] leading-4 dark:border-zinc-600 dark:bg-zinc-900">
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

export const VaultBrowser: React.FC = () => {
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

  const select = useCallback((path: string) => {
    setSelected(path);
    setOpen((prev) => new Set([...prev, ...parentFolders(path)]));
  }, []);

  useEffect(() => {
    void loadFiles().then((list) => {
      const start =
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
    setPage(null);
    setPageError(null);
    setHistory(null);
    try {
      const next = await memoryApi.getVaultPage(path);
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

  const tree = useMemo(() => buildTree(files ?? []), [files]);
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
      <div className="border-2 border-brutal-black bg-white p-6 text-sm dark:bg-zinc-800">
        {t('memoryView.vault.empty')}
      </div>
    );
  }

  const meta = page?.content ? frontmatterPairs(page.content) : [];

  return (
    <div className="flex flex-col border-2 border-brutal-black bg-white text-brutal-black dark:bg-zinc-800 dark:text-white lg:h-[calc(100vh-13rem)] lg:min-h-[520px] lg:flex-row">
      <aside className="flex max-h-80 flex-col border-b-2 border-brutal-black lg:max-h-none lg:w-64 lg:shrink-0 lg:border-b-0 lg:border-r-2">
        <div className="flex items-center gap-1 border-b-2 border-brutal-black p-2">
          <label className="flex min-w-0 flex-1 items-center gap-1.5 border-2 border-brutal-black bg-white px-2 py-1 dark:bg-zinc-900">
            <MagnifyingGlassIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span className="sr-only">{t('memoryView.vault.search')}</span>
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t('memoryView.vault.search')}
              className="min-w-0 flex-1 bg-transparent text-[13px] outline-none"
            />
          </label>
          <BrutalIconButton onClick={() => void refresh()} label={t('memoryView.vault.refresh')}>
            <ArrowPathIcon className="h-4 w-4 stroke-2" />
          </BrutalIconButton>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto py-1 scrollbar-thin">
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
                    r.path === selected ? 'bg-brutal-yellow text-brutal-black' : ''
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
      </aside>

      <main className="min-w-0 flex-1 overflow-y-auto px-4 py-5 md:px-8 scrollbar-thin">
        {error && <p className="mb-3 text-sm text-brutal-red">{error}</p>}
        {selected && (
          <div className="mb-4 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 truncate font-mono text-xs text-neutral-500">
                {selected}
              </span>
              {vaultPath?.obsidian && !shownComputer() && (
                <BrutalButton size="xs" surface="flat" onClick={() => void openInObsidian()}>
                  {t('settings.data.notebook.openObsidian')}
                </BrutalButton>
              )}
            </div>
            {!(page?.content && startsWithTitle(page.content, pageTitle(selected))) && (
              <h2 className="font-brutal text-2xl uppercase tracking-tight">
                {pageTitle(selected)}
              </h2>
            )}
            <div className="flex flex-wrap gap-1.5">
              {page && (
                <span className="border border-brutal-black px-1.5 font-mono text-[11px]">
                  {t('memoryView.vault.modified', {
                    when: formatRelativeTime(new Date(page.modified * 1000).toISOString(), locale),
                  })}
                </span>
              )}
              {meta.map((m) => (
                <span key={m} className="border border-brutal-black px-1.5 font-mono text-[11px]">
                  {m}
                </span>
              ))}
            </div>
          </div>
        )}
        {selectedFile?.conflict && (
          <p className="mb-4 border-2 border-brutal-black bg-brutal-yellow/40 p-2 text-sm">
            {t('memoryView.vault.conflictNote')}
          </p>
        )}
        {pageError && <p className="text-sm text-brutal-red">{pageError}</p>}
        {page &&
          (page.content === null ? (
            <p className="text-sm text-neutral-500">{t('memoryView.vault.cannotShow')}</p>
          ) : isMarkdown(page.path) ? (
            <MemoryMarkdown
              content={page.content}
              variant="document"
              links={page.links}
              onOpenPage={select}
              className="max-w-3xl"
            />
          ) : (
            <pre className="max-w-3xl overflow-x-auto whitespace-pre-wrap font-mono text-xs">
              {page.content}
            </pre>
          ))}
        {page && (
          <p className="mt-8 max-w-3xl text-xs text-neutral-500">
            {t('memoryView.vault.editHint')}
          </p>
        )}
      </main>

      {selected && (
        <aside className="border-t-2 border-brutal-black lg:w-72 lg:shrink-0 lg:overflow-y-auto lg:border-l-2 lg:border-t-0 scrollbar-thin">
          <section className="space-y-2 p-4">
            <h3 className="text-sm font-bold">
              {t('memoryView.vault.backlinks')} · {page?.backlinks.length ?? 0}
            </h3>
            {page && page.backlinks.length === 0 && (
              <p className="text-xs text-neutral-500">{t('memoryView.vault.noBacklinks')}</p>
            )}
            {page?.backlinks.map((path) => (
              <button
                key={path}
                type="button"
                onClick={() => select(path)}
                className="block w-full border-2 border-brutal-black px-2 py-1.5 text-left hover:bg-neutral-100 dark:hover:bg-zinc-700"
              >
                <span className="block text-[13px] font-bold">{pageTitle(path)}</span>
                <span className="block truncate font-mono text-[10px] text-neutral-500">
                  {path}
                </span>
              </button>
            ))}
          </section>
          <section className="space-y-2 border-t border-brutal-black p-4">
            <h3 className="text-sm font-bold">{t('memoryView.vault.history')}</h3>
            <HistoryList path={selected} history={history} onRestored={() => void refresh()} />
          </section>
        </aside>
      )}
    </div>
  );
};
