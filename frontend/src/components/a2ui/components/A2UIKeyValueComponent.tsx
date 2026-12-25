import React, { useState } from 'react';
import type { A2UIKeyValue } from '../../../types/a2ui';
import { useI18n } from '../../../i18n';

interface Props {
  component: A2UIKeyValue;
}

const ASCII_COMPACT_RE = /^[\x20-\x7E]+$/;

function isCompactValue(value: string): boolean {
  const trimmed = value.trim();
  // Short ASCII codes/numbers/ranges stay single-line on the right in monospace;
  // longer prose or CJK descriptions stack cleanly so labels never get crushed.
  if (ASCII_COMPACT_RE.test(trimmed)) return trimmed.length <= 22;
  return trimmed.length <= 8;
}

function valueFontClass(value: string): string {
  return ASCII_COMPACT_RE.test(value.trim()) ? 'font-mono' : 'font-sans';
}

export const A2UIKeyValueComponent: React.FC<Props> = ({ component }) => {
  const entries = component.entries ?? [];
  const layout = component.layout ?? 'grid';
  const { t } = useI18n();
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  if (entries.length === 0) return null;

  const handleCopy = (value: string, idx: number) => {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(value);
    }
    setCopiedIdx(idx);
    window.setTimeout(() => {
      setCopiedIdx((curr) => (curr === idx ? null : curr));
    }, 1500);
  };

  if (layout === 'list') {
    return (
      <dl className="min-w-0 divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
        {entries.map((entry, idx) => {
          const inlineRow = isCompactValue(entry.value);
          const fontCls = valueFontClass(entry.value);

          if (!inlineRow) {
            return (
              <div
                key={`${entry.label}-${idx}`}
                className="flex min-w-0 flex-col gap-1 px-3 py-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[11px] font-semibold text-neutral-500 dark:text-zinc-400">
                    {entry.label}
                  </dt>
                  {entry.copyable && (
                    <button
                      type="button"
                      onClick={() => handleCopy(entry.value, idx)}
                      className="shrink-0 border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 text-[10px] font-medium text-neutral-600 transition-colors hover:border-neutral-300 hover:text-brutal-black dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:text-white"
                    >
                      {copiedIdx === idx ? t('a2uiCommon.copied') : t('a2uiCommon.copy')}
                    </button>
                  )}
                </div>
                <dd
                  className={`${fontCls} m-0 text-xs font-medium leading-relaxed text-brutal-black wrap-break-word dark:text-neutral-100`}
                >
                  {entry.value}
                </dd>
                {entry.hint && (
                  <p className="m-0! text-[11px] text-neutral-400 wrap-break-word dark:text-zinc-500">
                    {entry.hint}
                  </p>
                )}
              </div>
            );
          }

          return (
            <div
              key={`${entry.label}-${idx}`}
              className="flex min-w-0 items-baseline justify-between gap-3 px-3 py-2.5"
            >
              <div className="min-w-0 shrink-0 max-w-[55%]">
                <dt className="text-xs font-medium text-neutral-500 wrap-break-word dark:text-zinc-400">
                  {entry.label}
                </dt>
                {entry.hint && (
                  <p className="m-0! text-[11px] text-neutral-400 wrap-break-word dark:text-zinc-500">
                    {entry.hint}
                  </p>
                )}
              </div>
              <dd className="m-0 flex min-w-0 items-center justify-end gap-2 text-right">
                <span
                  className={`${fontCls} min-w-0 text-xs font-semibold text-brutal-black wrap-anywhere dark:text-neutral-100`}
                >
                  {entry.value}
                </span>
                {entry.copyable && (
                  <button
                    type="button"
                    onClick={() => handleCopy(entry.value, idx)}
                    className="shrink-0 border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 text-[10px] font-medium text-neutral-600 transition-colors hover:border-neutral-300 hover:text-brutal-black dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:text-white"
                  >
                    {copiedIdx === idx ? t('a2uiCommon.copied') : t('a2uiCommon.copy')}
                  </button>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
    );
  }

  return (
    <dl className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-2">
      {entries.map((entry, idx) => (
        <div
          key={`${entry.label}-${idx}`}
          className="flex min-w-0 flex-col justify-between gap-1 border border-neutral-200 bg-white px-3 py-2.5 dark:border-zinc-700 dark:bg-zinc-900"
        >
          <div className="flex items-center justify-between gap-2">
            <dt className="min-w-0 truncate text-[11px] font-semibold uppercase tracking-wider text-neutral-500 dark:text-zinc-400">
              {entry.label}
            </dt>
            {entry.copyable && (
              <button
                type="button"
                onClick={() => handleCopy(entry.value, idx)}
                className="shrink-0 border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 text-[10px] font-medium text-neutral-600 transition-colors hover:border-neutral-300 hover:text-brutal-black dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:text-white"
              >
                {copiedIdx === idx ? t('a2uiCommon.copied') : t('a2uiCommon.copy')}
              </button>
            )}
          </div>
          <dd
            className={`${valueFontClass(entry.value)} m-0 text-sm font-semibold leading-snug text-brutal-black wrap-break-word dark:text-neutral-100`}
          >
            {entry.value}
          </dd>
          {entry.hint && (
            <p className="m-0! text-[11px] text-neutral-400 wrap-break-word dark:text-zinc-500">
              {entry.hint}
            </p>
          )}
        </div>
      ))}
    </dl>
  );
};
