import React, { useMemo, useState } from 'react';
import type { A2UITable } from '../../../types/a2ui';
import { useI18n } from '../../../i18n';
import { isImeComposing } from '../../../lib/ime';
import { MarkdownRenderer } from '../../chat/MarkdownRenderer';

interface Props {
  component: A2UITable;
}

type SortDirection = 'asc' | 'desc';

interface SortState {
  key: string;
  direction: SortDirection;
}

function parseSortableNumber(raw: unknown): number | null {
  if (typeof raw === 'number' && Number.isFinite(raw)) return raw;
  if (typeof raw !== 'string') return null;
  // Strip markdown emphasis/code wrappers before extracting leading numeric value.
  const plain = raw.replace(/[*_`~]/g, '').trim();
  const match = plain.match(
    /^[$€£¥+\s]*(-?\d[\d,]*(?:\.\d+)?)\s*(%|ms|s|k|m|b|kb|mb|gb)?(?:\s*\/\s*[\w\d]+)?$/i
  );
  if (!match) return null;
  const base = Number(match[1].replace(/,/g, ''));
  if (!Number.isFinite(base)) return null;
  const unit = (match[2] ?? '').toLowerCase();
  const multiplier =
    unit === 'k' || unit === 'kb'
      ? 1e3
      : unit === 'm' || unit === 'mb'
        ? 1e6
        : unit === 'b' || unit === 'gb'
          ? 1e9
          : unit === 's'
            ? 1e3
            : 1;
  return base * multiplier;
}

export function compareTableCellValues(a: unknown, b: unknown): number {
  const aEmpty = a === null || a === undefined || String(a).trim() === '';
  const bEmpty = b === null || b === undefined || String(b).trim() === '';
  if (aEmpty && bEmpty) return 0;
  if (aEmpty) return 1;
  if (bEmpty) return -1;

  const aNum = parseSortableNumber(a);
  const bNum = parseSortableNumber(b);
  if (aNum !== null && bNum !== null) {
    return aNum - bNum;
  }

  return String(a).localeCompare(String(b), undefined, {
    numeric: true,
    sensitivity: 'base',
  });
}

export const A2UITableComponent: React.FC<Props> = ({ component }) => {
  const { columns = [], rows = [], sortable = false, searchable = false } = component;
  const { t } = useI18n();
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<SortState | null>(null);

  const visibleRows = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    const filtered =
      searchable && trimmed
        ? rows.filter((row) =>
            columns.some((col) =>
              String(row[col.key] ?? '')
                .toLowerCase()
                .includes(trimmed)
            )
          )
        : rows;

    if (!sortable || !sort) return filtered;

    const dir = sort.direction === 'asc' ? 1 : -1;
    return filtered
      .map((row, index) => ({ row, index }))
      .sort((a, b) => {
        const aVal = a.row[sort.key];
        const bVal = b.row[sort.key];
        const aEmpty = aVal === null || aVal === undefined || String(aVal).trim() === '';
        const bEmpty = bVal === null || bVal === undefined || String(bVal).trim() === '';
        // Always keep empty values at the bottom regardless of sort direction.
        if (aEmpty && bEmpty) return a.index - b.index;
        if (aEmpty) return 1;
        if (bEmpty) return -1;
        const cmp = compareTableCellValues(aVal, bVal);
        return cmp !== 0 ? cmp * dir : a.index - b.index;
      })
      .map((entry) => entry.row);
  }, [rows, columns, searchable, query, sortable, sort]);

  const toggleSort = (key: string) => {
    if (!sortable) return;
    setSort((prev) => {
      if (!prev || prev.key !== key) return { key, direction: 'asc' };
      if (prev.direction === 'asc') return { key, direction: 'desc' };
      return null;
    });
  };

  return (
    <div className="flex flex-col gap-2">
      {searchable && (
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <svg
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-neutral-400 dark:text-zinc-500"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="8" />
              <path d="m21 21-4.3-4.3" />
            </svg>
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (isImeComposing(e)) return;
                if (e.key === 'Escape' && query) {
                  e.preventDefault();
                  setQuery('');
                }
              }}
              placeholder={t('a2uiTable.searchPlaceholder')}
              aria-label={t('a2uiTable.searchPlaceholder')}
              className="w-full border border-neutral-300 bg-white py-1.5 pl-8 pr-7 text-xs text-brutal-black placeholder:text-neutral-400 focus:border-neutral-500 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-neutral-100 dark:placeholder:text-zinc-500 dark:focus:border-zinc-500"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                aria-label={t('a2uiTable.clearFilter')}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 text-neutral-400 transition-colors hover:text-neutral-700 dark:text-zinc-500 dark:hover:text-zinc-200"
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
                  <path d="M18 6 6 18" />
                  <path d="m6 6 12 12" />
                </svg>
              </button>
            )}
          </div>
          <span className="shrink-0 font-mono text-[11px] text-neutral-500 dark:text-zinc-400">
            {t('a2uiTable.rowCount', { shown: visibleRows.length, total: rows.length })}
          </span>
        </div>
      )}

      <div className="overflow-x-auto border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 scrollbar-thin">
        <table className="w-max min-w-full text-[13px] border-collapse tabular-nums">
          <thead>
            <tr className="border-b border-neutral-200 bg-neutral-50 text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-300">
              {columns.map((col) => {
                const isSorted = sortable && sort?.key === col.key;
                const ariaSort = isSorted
                  ? sort.direction === 'asc'
                    ? 'ascending'
                    : 'descending'
                  : sortable
                    ? 'none'
                    : undefined;
                return (
                  <th
                    key={col.key}
                    style={col.width ? { width: col.width } : undefined}
                    aria-sort={ariaSort}
                    className="p-0 text-left font-semibold text-[11px] uppercase tracking-wider whitespace-nowrap"
                  >
                    {sortable ? (
                      <button
                        type="button"
                        onClick={() => toggleSort(col.key)}
                        aria-label={t('a2uiTable.sortBy', { column: col.label })}
                        className={`flex w-full items-center justify-between gap-1.5 px-3 py-2 text-left font-semibold uppercase tracking-wider transition-colors hover:bg-neutral-100 hover:text-brutal-black dark:hover:bg-zinc-800 dark:hover:text-white ${
                          isSorted ? 'text-brutal-black dark:text-white' : ''
                        }`}
                      >
                        <span>{col.label}</span>
                        {isSorted ? (
                          sort.direction === 'asc' ? (
                            <svg
                              className="h-3 w-3 shrink-0"
                              viewBox="0 0 24 24"
                              fill="none"
                              stroke="currentColor"
                              strokeWidth="2.5"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                              aria-hidden="true"
                            >
                              <path d="m18 15-6-6-6 6" />
                            </svg>
                          ) : (
                            <svg
                              className="h-3 w-3 shrink-0"
                              viewBox="0 0 24 24"
                              fill="none"
                              stroke="currentColor"
                              strokeWidth="2.5"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                              aria-hidden="true"
                            >
                              <path d="m6 9 6 6 6-6" />
                            </svg>
                          )
                        ) : (
                          <svg
                            className="h-3 w-3 shrink-0 opacity-40"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="2"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            aria-hidden="true"
                          >
                            <path d="m7 15 5 5 5-5" />
                            <path d="m7 9 5-5 5 5" />
                          </svg>
                        )}
                      </button>
                    ) : (
                      <span className="block px-3 py-2">{col.label}</span>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {visibleRows.map((row, i) => (
              <tr
                key={i}
                className="border-t border-neutral-150 transition-colors hover:bg-neutral-50/90 dark:border-zinc-800 dark:hover:bg-zinc-800/50"
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className="px-3 py-2 text-brutal-black dark:text-neutral-200 whitespace-nowrap align-middle"
                  >
                    <span className="inline-block [&_p]:inline [&_p]:m-0 [&_code]:text-xs">
                      <MarkdownRenderer content={String(row[col.key] ?? '')} compact />
                    </span>
                  </td>
                ))}
              </tr>
            ))}
            {visibleRows.length === 0 && (
              <tr>
                <td
                  colSpan={Math.max(1, columns.length)}
                  className="px-3 py-4 text-center text-neutral-400 dark:text-zinc-500 italic text-xs"
                >
                  {rows.length === 0 ? t('a2uiTable.noData') : t('a2uiTable.noMatches')}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
