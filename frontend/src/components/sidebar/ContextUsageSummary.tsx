import type { JSX } from 'react';
import { ChevronRightIcon } from '@heroicons/react/24/outline';
import { useContextUsageStats } from '../../hooks/useContextUsageStats';
import { useI18n } from '../../i18n';
import { formatTokens } from '../../lib/contextFormat';
import type { ContextCategory, ContextCategoryId } from '../../types/contextUsage';

const COLORS: Record<ContextCategoryId, string> = {
  messages: 'bg-brutal-blue',
  tool_results: 'bg-violet-400',
  system_tools: 'bg-orange-400',
  mcp_tools: 'bg-brutal-green',
  skills: 'bg-brutal-yellow',
  system_prompt: 'bg-neutral-500',
  memory: 'bg-pink-300',
  repository: 'bg-cyan-300',
  other: 'bg-neutral-400',
};
const GRID = 'grid grid-cols-[minmax(0,1fr)_auto_3rem] items-center gap-2 text-xs tabular-nums';

function CategoryRow({
  row,
  limit,
  deferred = false,
}: {
  row: ContextCategory;
  limit?: number;
  deferred?: boolean;
}): JSX.Element {
  const { t } = useI18n();
  const expandable =
    row.items.length > 0 &&
    ['system_tools', 'mcp_tools', 'skills', 'memory', 'repository'].includes(row.id);
  const content = (
    <>
      <span className="flex min-w-0 items-center gap-2 text-neutral-600 dark:text-neutral-300">
        <span
          aria-hidden="true"
          className={`h-2.5 w-2.5 shrink-0 border border-black/15 dark:border-white/15 ${COLORS[row.id]}`}
        />
        <span>
          {t(`contextPanel.categories.${row.id}`)}
          {deferred ? ` ${t('contextPanel.deferred')}` : ''}
        </span>
        {expandable && (
          <ChevronRightIcon
            aria-hidden="true"
            className="h-3 w-3 shrink-0 transition-transform group-open:rotate-90"
            strokeWidth={2.5}
          />
        )}
      </span>
      <span className="font-mono text-neutral-500 dark:text-neutral-400">
        ≈{formatTokens(row.tokens)}
      </span>
      <span className="text-right font-mono text-neutral-900 dark:text-neutral-100">
        {!deferred && limit ? `${((row.tokens / limit) * 100).toFixed(1)}%` : '—'}
      </span>
    </>
  );
  if (!expandable) return <div className={`${GRID} py-1.5`}>{content}</div>;
  return (
    <details className="group">
      <summary
        className={`${GRID} cursor-pointer list-none py-1.5 hover:bg-neutral-100 dark:hover:bg-zinc-700 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue [&::-webkit-details-marker]:hidden`}
      >
        {content}
      </summary>
      <ul className="my-2 ml-1.5 space-y-2 border-l border-neutral-200 pl-4 font-mono text-[10px] dark:border-zinc-700">
        {row.items.map((item) => {
          const key = `contextPanel.sources.${item.name}`;
          const translated = t(key);
          return (
            <li
              key={item.name}
              className="flex items-baseline justify-between gap-3 text-neutral-500 dark:text-neutral-400"
            >
              <span className="min-w-0 wrap-break-word">
                {translated === key ? item.name : translated}
              </span>
              <span className="shrink-0 tabular-nums">≈{formatTokens(item.tokens)}</span>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function UsageBar({
  stats,
  className,
}: {
  stats: ReturnType<typeof useContextUsageStats>;
  className: string;
}): JSX.Element {
  const { t } = useI18n();
  const { breakdown, categories, used, reserve, denominator, known, percent } = stats;
  return (
    <div
      role="progressbar"
      aria-label={t('contextPanel.usage')}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={known ? Math.min(percent, 100) : undefined}
      className={`flex overflow-hidden ${className}`}
    >
      {(breakdown ? categories : [{ id: 'messages' as const, tokens: used }]).map((row) => (
        <div
          key={row.id}
          title={t(`contextPanel.categories.${row.id}`)}
          className={`h-full shrink-0 ${COLORS[row.id]}`}
          style={{ width: `${(row.tokens / denominator) * 100}%` }}
        />
      ))}
      {reserve > 0 && (
        <div
          title={t('contextPanel.reserve')}
          className="h-full shrink-0 bg-neutral-400"
          style={{ width: `${(reserve / denominator) * 100}%` }}
        />
      )}
    </div>
  );
}

export function ContextUsageSummary({
  chatId,
  plain = false,
}: {
  chatId: string;
  /** Drop the card chrome and estimated headline when embedded under measured stats. */
  plain?: boolean;
}): JSX.Element {
  const { t } = useI18n();
  const stats = useContextUsageStats(chatId);
  const { breakdown, known, limit, used, percent, reserve, free, categories } = stats;
  const extraRows = [
    ...(!breakdown ? [{ key: 'usedContext', tokens: used, color: COLORS.messages }] : []),
    ...(breakdown ? [{ key: 'reserve', tokens: reserve, color: 'bg-neutral-400' }] : []),
    { key: 'freeSpace', tokens: free, color: 'bg-neutral-100 dark:bg-zinc-700' },
  ];

  return (
    <section
      aria-label={t('contextPanel.usage')}
      className={
        plain
          ? 'space-y-3'
          : 'space-y-3 border border-neutral-200 bg-white p-3 dark:border-zinc-800 dark:bg-zinc-900'
      }
    >
      {!plain && (
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 tabular-nums">
          <span className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            {known
              ? `≈ ${t('contextPanel.percentUsed', { percent: Math.round(percent) })}`
              : t('contextPanel.noUsage')}
          </span>
          <span className="font-mono text-[10.5px] text-neutral-500 dark:text-neutral-400">
            {known ? `≈${formatTokens(used)} / ${formatTokens(limit!)}` : '—'}
          </span>
        </div>
      )}
      <UsageBar
        stats={stats}
        className={
          plain
            ? 'h-2 bg-neutral-200 dark:bg-zinc-700'
            : 'h-2.5 border border-neutral-200 bg-neutral-100 dark:border-zinc-700 dark:bg-zinc-800'
        }
      />
      <div className="space-y-0.5">
        {categories.map((row) => (
          <CategoryRow key={row.id} row={row} limit={limit} />
        ))}
        {extraRows.map((row) => (
          <div key={row.key} className={`${GRID} py-1.5`}>
            <span className="flex items-center gap-2 text-neutral-600 dark:text-neutral-300">
              <span
                aria-hidden="true"
                className={`h-2.5 w-2.5 shrink-0 border border-black/15 dark:border-white/15 ${row.color}`}
              />
              {t(`contextPanel.${row.key}`)}
            </span>
            <span className="font-mono text-neutral-500 dark:text-neutral-400">
              {known ? formatTokens(row.tokens) : '—'}
            </span>
            <span className="text-right font-mono text-neutral-900 dark:text-neutral-100">
              {known ? `${((row.tokens / limit!) * 100).toFixed(1)}%` : '—'}
            </span>
          </div>
        ))}
      </div>
      {!!breakdown?.deferred.length && (
        <div className="space-y-0.5 border-t border-neutral-200 pt-2 dark:border-zinc-700">
          {breakdown.deferred.map((row) => (
            <CategoryRow key={row.id} row={row} deferred />
          ))}
        </div>
      )}
      <p className="border-t border-neutral-200 pt-3 text-[11px] leading-relaxed text-neutral-500 dark:border-zinc-700 dark:text-neutral-400">
        {t(breakdown ? 'contextPanel.estimateNote' : 'contextPanel.breakdownUnavailable')}
      </p>
      {breakdown?.has_unmeasured_media && (
        <p className="font-mono text-[10px] text-amber-600 dark:text-amber-400">
          {t('contextPanel.unmeasured')}
        </p>
      )}
      {breakdown?.measured_input_tokens != null && (
        <p className="flex justify-between gap-3 font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
          <span>{t('contextPanel.measuredInput')}</span>
          <span className="tabular-nums">{formatTokens(breakdown.measured_input_tokens)}</span>
        </p>
      )}
    </section>
  );
}
