import React, { useState } from 'react';
import type { A2UIKeyValue } from '../../../types/a2ui';
import { useI18n } from '../../../i18n';

interface Props {
  component: A2UIKeyValue;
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
      <dl className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
        {entries.map((entry, idx) => (
          <div
            key={`${entry.label}-${idx}`}
            className="flex items-center justify-between gap-4 px-3.5 py-2.5"
          >
            <div className="min-w-0">
              <dt className="text-xs font-medium text-neutral-500 dark:text-zinc-400">
                {entry.label}
              </dt>
              {entry.hint && (
                <p className="text-[11px] text-neutral-400 dark:text-zinc-500">{entry.hint}</p>
              )}
            </div>
            <dd className="flex shrink-0 items-center gap-2 text-right">
              <span className="font-mono text-xs font-semibold text-brutal-black dark:text-neutral-100">
                {entry.value}
              </span>
              {entry.copyable && (
                <button
                  type="button"
                  onClick={() => handleCopy(entry.value, idx)}
                  className="border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 text-[10px] font-medium text-neutral-600 transition-colors hover:border-neutral-300 hover:text-brutal-black dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 dark:hover:text-white"
                >
                  {copiedIdx === idx ? t('a2uiCommon.copied') : t('a2uiCommon.copy')}
                </button>
              )}
            </dd>
          </div>
        ))}
      </dl>
    );
  }

  return (
    <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      {entries.map((entry, idx) => (
        <div
          key={`${entry.label}-${idx}`}
          className="flex flex-col justify-between gap-1 border border-neutral-200 bg-white px-3 py-2.5 dark:border-zinc-700 dark:bg-zinc-900"
        >
          <div className="flex items-center justify-between gap-2">
            <dt className="truncate text-[11px] font-semibold uppercase tracking-wider text-neutral-500 dark:text-zinc-400">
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
          <dd className="truncate font-mono text-sm font-semibold text-brutal-black dark:text-neutral-100">
            {entry.value}
          </dd>
          {entry.hint && (
            <p className="truncate text-[11px] text-neutral-400 dark:text-zinc-500">{entry.hint}</p>
          )}
        </div>
      ))}
    </dl>
  );
};
