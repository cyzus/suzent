import type { JSX } from 'react';
/**
 * The overview's memory section: what this chat saved, and a light hint of the
 * background organizing that spans every chat.
 */

import { useEffect, useState } from 'react';
import { useDreamStatus } from '../../hooks/useDreamStatus';
import { savedFactKey, type MemorySection } from '../../hooks/useMemorySection';
import { useI18n } from '../../i18n';
import { formatRelativeTime } from '../../lib/chatUtils';
import { memoryApi } from '../../lib/memoryApi';
import type { MemoryKind, RecentMemoryChanges } from '../../types/memory';

const KIND_ORDER: MemoryKind[] = ['user', 'experience', 'world'];
const RECENT_SAVED = 3;

function Group({
  title,
  meta,
  children,
}: {
  title: string;
  meta?: string | null;
  children: React.ReactNode;
}): JSX.Element {
  return (
    <div className="mb-2.5 last:mb-0">
      <div className="mb-1 flex items-baseline justify-between gap-2 text-[10px] text-neutral-400 dark:text-zinc-500">
        <span className="uppercase tracking-wide">{title}</span>
        {meta ? <span className="shrink-0 tabular-nums">{meta}</span> : null}
      </div>
      {children}
    </div>
  );
}

function OrganizeHint(): JSX.Element {
  const { t, locale } = useI18n();
  const { status, loading } = useDreamStatus();
  const [changes, setChanges] = useState<RecentMemoryChanges | null>(null);

  useEffect(() => {
    let cancelled = false;
    memoryApi
      .getRecentChanges()
      .then((next) => {
        if (!cancelled) setChanges(next);
      })
      .catch(() => {
        // Only a hint; the organize status above still reads fine without it.
        if (!cancelled) setChanges(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const pendingDays = status?.pending_count ?? 0;
  const headline =
    loading && !status
      ? t('memoryView.organize.loading')
      : !status?.active || !status.enabled
        ? t('memoryView.organize.off')
        : status.running
          ? t('memoryView.organize.running')
          : pendingDays > 0
            ? t('memoryView.organize.waiting', { count: String(pendingDays) })
            : t('memoryView.organize.caughtUp');
  const lastRun = formatRelativeTime(status?.last_ingest_finished_at, locale);

  const recent = changes
    ? ([
        ...KIND_ORDER.filter((kind) => (changes.added[kind] ?? 0) > 0).map((kind) =>
          t(`memoryView.recent.added.${kind}`, { count: String(changes.added[kind]) })
        ),
        changes.revised.length > 0 &&
          t('memoryView.recent.revised', { count: String(changes.revised.length) }),
        changes.confirmed.length > 0 &&
          t('memoryView.recent.confirmed', { count: String(changes.confirmed.length) }),
      ].filter(Boolean) as string[])
    : [];

  return (
    <Group title={t('sidebar.memory.organize')} meta={lastRun || null}>
      <div className="space-y-0.5 text-[11px] text-neutral-700 dark:text-zinc-200">
        <div className="truncate">{headline}</div>
        {changes && (
          <div className="truncate text-[10.5px] text-neutral-400 dark:text-zinc-500">
            {t('memoryView.recent.title')} ·{' '}
            {recent.length > 0 ? recent.join(' · ') : t('memoryView.recent.quiet')}
          </div>
        )}
      </div>
    </Group>
  );
}

export function MemoryDetails({ section }: { section: MemorySection }): JSX.Element | null {
  const { t } = useI18n();
  if (!section.enabled) return null;
  const saved = section.activity?.saved ?? [];
  const totalMeta =
    saved.length > RECENT_SAVED
      ? t('sidebar.memory.savedTotal', { count: String(saved.length) })
      : null;

  return (
    <div>
      <Group title={t('sidebar.memory.savedHere')} meta={totalMeta}>
        {section.extracting && (
          <p className="py-0.5 text-[11px] text-neutral-500 dark:text-zinc-400">
            {t('sidebar.memory.saving')}
          </p>
        )}
        {saved.length === 0 && !section.extracting && (
          <p className="py-0.5 text-[11px] text-neutral-400 dark:text-zinc-500">
            {t('sidebar.memory.noneSaved')}
          </p>
        )}
        {saved.length > 0 && (
          <ul className="space-y-1.5">
            {saved.slice(0, RECENT_SAVED).map((fact) => {
              const key = savedFactKey(fact);
              const isFresh = section.fresh.has(key);
              return (
                <li
                  key={key}
                  className="flex items-start gap-2 text-[11px] leading-relaxed text-neutral-600 dark:text-zinc-300"
                >
                  <span
                    className={`mt-1.5 shrink-0 ${
                      isFresh
                        ? 'h-1.5 w-1.5 rounded-full bg-brutal-blue'
                        : 'text-[10px] leading-none text-neutral-400 dark:text-zinc-500'
                    }`}
                    aria-hidden="true"
                  >
                    {isFresh ? '' : '–'}
                  </span>
                  <span className="line-clamp-2 min-w-0 flex-1" title={fact.content}>
                    {isFresh && (
                      <span className="mr-1 font-medium text-brutal-blue">
                        {t('sidebar.memory.new')}
                      </span>
                    )}
                    {fact.revision && (
                      <span className="mr-1 text-neutral-400 dark:text-zinc-500">
                        {t('memoryView.recent.revisedLabel')}
                      </span>
                    )}
                    {fact.content}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </Group>
      <OrganizeHint />
    </div>
  );
}
