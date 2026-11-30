import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowPathIcon } from '@heroicons/react/24/outline';
import {
  fetchGlobalCost,
  fetchDailyCost,
  fetchHourlyCost,
  fetchUsageBreakdowns,
  fetchActivityStats,
  fetchActivityGrid,
} from '../../lib/api';
import type {
  CostGlobal,
  CostDaily,
  UsageBreakdowns,
  ActivityStats,
} from '../../lib/api';
import { useI18n } from '../../i18n';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { SettingsHeader } from './SettingsHeader';
import { SettingsCard, SettingsPage } from './SettingsCard';

export type TimeRange = 1 | 7 | 30 | 90 | 'all';
export type TrendMetric = 'cost' | 'tokens' | 'calls';
export type BreakdownDim = 'models' | 'projects' | 'chats' | 'roles' | 'providers';
export type SortField = 'cost' | 'tokens';

const DAY_MS = 86_400_000;
const ACTIVITY_LEVEL_STRENGTH = [0, 25, 48, 72, 100];

export function formatCost(usd: number): string {
  if (usd <= 0) return '$0.00';
  if (usd < 0.01) return `$${usd.toFixed(4)}`;
  if (usd < 1) return `$${usd.toFixed(3)}`;
  return `$${usd.toFixed(2)}`;
}

export function formatTokens(n: number): string {
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(2)}B`;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

export function localDateKey(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function addLocalDays(base: Date, deltaDays: number): Date {
  const next = new Date(base.getFullYear(), base.getMonth(), base.getDate());
  next.setDate(next.getDate() + deltaDays);
  return next;
}

export function computePeriodDelta(
  current: number,
  previous?: number | null
): { text: string; direction: 'up' | 'down' | 'flat' } | null {
  if (previous == null || previous <= 0) return null;
  const pct = ((current - previous) / previous) * 100;
  if (Math.abs(pct) < 0.5) return { text: '0%', direction: 'flat' };
  const rounded = Math.abs(pct) >= 100 ? Math.round(pct) : Number(pct.toFixed(0));
  return {
    text: `${rounded > 0 ? '+' : ''}${rounded}%`,
    direction: pct > 0 ? 'up' : 'down',
  };
}

interface TrendBucket {
  key: string;
  label: string;
  shortAxis: string;
  costUsd: number;
  inputTokens: number;
  outputTokens: number;
  cacheReadTokens: number;
  calls: number;
  isCurrent: boolean;
}

/** Slim single-strip summary bar replacing bulky multi-row KPI cards. */
export function CompactSummaryStrip({
  global,
  stats,
  range,
}: {
  global: CostGlobal;
  stats: ActivityStats | null;
  range: TimeRange;
}): React.ReactElement {
  const { t } = useI18n();
  const totalIn = global.total_input_tokens || 0;
  const totalOut = global.total_output_tokens || 0;
  const totalTokens = totalIn + totalOut;
  const cacheRead = global.total_cache_read_tokens || 0;
  const cacheWrite = global.total_cache_write_tokens || 0;
  const cacheSaved = global.estimated_cache_savings_usd || 0;
  const cacheHitPct = totalIn > 0 ? Math.min(100, (cacheRead / totalIn) * 100) : 0;

  const spanDays = Math.max(
    1,
    range === 'all' ? global.span_days || global.active_days || 1 : range
  );
  const avgDailyCost = global.total_cost_usd / spanDays;

  const costDelta = computePeriodDelta(
    global.total_cost_usd,
    global.previous?.total_cost_usd
  );
  const tokenDelta = computePeriodDelta(totalTokens, global.previous?.total_tokens);

  const avgSub =
    range === 'all'
      ? t('settings.usage.spanDaysInline', {
          days: spanDays,
          cost: formatCost(avgDailyCost),
        })
      : t('settings.usage.dailyAvgInline', { cost: formatCost(avgDailyCost) });

  const callsSub = stats
    ? t('settings.usage.streakAndPeak', {
        streak: stats.current_streak,
        peak: formatTokens(stats.peak_tokens),
      })
    : t('settings.usage.apiCalls');

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 border-2 border-brutal-black bg-white dark:border-zinc-600 dark:bg-zinc-900 divide-y lg:divide-y-0 divide-x-0 sm:divide-x divide-neutral-200 dark:divide-zinc-800">
      {/* 1. Spend */}
      <div className="px-3 py-2 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-1.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400 truncate">
            {t('settings.usage.totalSpend')}
          </span>
          {costDelta && (
            <span
              className={`font-mono text-[10px] font-bold px-1 border ${
                costDelta.direction === 'down'
                  ? 'border-emerald-600/40 text-emerald-700 bg-emerald-50 dark:text-emerald-300 dark:bg-emerald-950/40'
                  : 'border-neutral-300 text-neutral-600 bg-neutral-100 dark:border-zinc-700 dark:text-neutral-300 dark:bg-zinc-800'
              }`}
            >
              {costDelta.text}
            </span>
          )}
        </div>
        <div className="flex items-baseline justify-between gap-2 mt-0.5">
          <span className="font-mono text-base sm:text-lg font-black tabular-nums text-brutal-black dark:text-white leading-tight">
            {formatCost(global.total_cost_usd)}
          </span>
          <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-400 truncate">
            {avgSub}
          </span>
        </div>
      </div>

      {/* 2. Tokens */}
      <div className="px-3 py-2 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-1.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400 truncate">
            {t('settings.usage.totalTokens')}
          </span>
          {tokenDelta && (
            <span className="font-mono text-[10px] font-bold px-1 border border-neutral-300 text-neutral-600 bg-neutral-100 dark:border-zinc-700 dark:text-neutral-300 dark:bg-zinc-800">
              {tokenDelta.text}
            </span>
          )}
        </div>
        <div className="flex items-baseline justify-between gap-2 mt-0.5">
          <span className="font-mono text-base sm:text-lg font-black tabular-nums text-brutal-black dark:text-white leading-tight">
            {formatTokens(totalTokens)}
          </span>
          <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-400 truncate">
            ↓{formatTokens(totalIn)} · ↑{formatTokens(totalOut)}
          </span>
        </div>
      </div>

      {/* 3. Prompt Cache */}
      <div className="px-3 py-2 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-1.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400 truncate">
            {t('settings.usage.cacheHit')}
          </span>
          {cacheSaved > 0 && (
            <span className="font-mono text-[10px] font-bold px-1 border border-emerald-600/40 text-emerald-700 bg-emerald-50 dark:text-emerald-300 dark:bg-emerald-950/40">
              {t('settings.usage.savedInline', { cost: formatCost(cacheSaved) })}
            </span>
          )}
        </div>
        <div className="flex items-baseline justify-between gap-2 mt-0.5">
          <span className="font-mono text-base sm:text-lg font-black tabular-nums text-brutal-black dark:text-white leading-tight">
            {totalIn > 0 ? `${cacheHitPct.toFixed(1)}%` : '—'}
          </span>
          <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-400 truncate">
            {t('settings.usage.cacheReadShort', {
              read: formatTokens(cacheRead),
              write: formatTokens(cacheWrite),
            })}
          </span>
        </div>
      </div>

      {/* 4. Calls & Streak */}
      <div className="px-3 py-2 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-1.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400 truncate">
            {t('settings.usage.totalCalls')}
          </span>
          {stats && stats.longest_streak > 0 && (
            <span
              className="font-mono text-[10px] text-neutral-400 dark:text-neutral-500 truncate"
              title={t('settings.usage.longestStreakSub', {
                longest: stats.longest_streak,
                active: stats.active_days ?? 0,
              })}
            >
              {t('settings.usage.longestStreakBadge', { count: stats.longest_streak })}
            </span>
          )}
        </div>
        <div className="flex items-baseline justify-between gap-2 mt-0.5">
          <span className="font-mono text-base sm:text-lg font-black tabular-nums text-brutal-black dark:text-white leading-tight">
            {global.total_calls.toLocaleString()}
          </span>
          <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-400 truncate">
            {callsSub}
          </span>
        </div>
      </div>
    </div>
  );
}

/** Trend bar chart supporting Spend / Tokens (stacked) / Calls in local timezone. */
function TrendChart({
  daily,
  hourly,
  range,
  spanDays,
  metric,
  onMetricChange,
}: {
  daily: CostDaily[];
  hourly: CostDaily[];
  range: TimeRange;
  spanDays: number;
  metric: TrendMetric;
  onMetricChange: (m: TrendMetric) => void;
}): React.ReactElement {
  const { locale, t } = useI18n();
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const buckets: TrendBucket[] = useMemo(() => {
    if (range === 1) {
      const now = new Date();
      now.setMinutes(0, 0, 0);
      const firstHour = new Date(now.getTime() - 23 * 3_600_000);
      const out: TrendBucket[] = Array.from({ length: 24 }, (_, idx) => {
        const dt = new Date(firstHour.getTime() + idx * 3_600_000);
        const hh = String(dt.getHours()).padStart(2, '0');
        return {
          key: dt.toISOString(),
          label: dt.toLocaleString(locale, {
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            hour12: false,
          }),
          shortAxis: `${hh}:00`,
          costUsd: 0,
          inputTokens: 0,
          outputTokens: 0,
          cacheReadTokens: 0,
          calls: 0,
          isCurrent: idx === 23,
        };
      });
      for (const item of hourly) {
        const ts = new Date(item.date);
        const idx = Math.floor((ts.getTime() - firstHour.getTime()) / 3_600_000);
        if (idx < 0 || idx >= 24) continue;
        out[idx].costUsd += item.cost_usd;
        out[idx].inputTokens += item.input_tokens;
        out[idx].outputTokens += item.output_tokens;
        out[idx].cacheReadTokens += item.cache_read_tokens ?? 0;
        out[idx].calls += item.calls;
      }
      return out;
    }

    const today = new Date();
    const map = new Map(daily.map((d) => [d.date.slice(0, 10), d]));
    const count =
      range === 'all' ? Math.min(90, Math.max(14, spanDays || 30)) : range;
    const out: TrendBucket[] = [];
    for (let i = count - 1; i >= 0; i--) {
      const dt = addLocalDays(today, -i);
      const key = localDateKey(dt);
      const item = map.get(key);
      out.push({
        key,
        label: dt.toLocaleDateString(locale, {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        }),
        shortAxis: key.slice(5),
        costUsd: item?.cost_usd ?? 0,
        inputTokens: item?.input_tokens ?? 0,
        outputTokens: item?.output_tokens ?? 0,
        cacheReadTokens: item?.cache_read_tokens ?? 0,
        calls: item?.calls ?? 0,
        isCurrent: i === 0,
      });
    }
    return out;
  }, [daily, hourly, locale, range, spanDays]);

  const values = useMemo(
    () =>
      buckets.map((b) =>
        metric === 'cost'
          ? b.costUsd
          : metric === 'tokens'
            ? b.inputTokens + b.outputTokens
            : b.calls
      ),
    [buckets, metric]
  );

  const maxVal = useMemo(() => Math.max(...values, metric === 'cost' ? 0.0001 : 1), [values, metric]);
  const avgVal = useMemo(
    () => (values.length > 0 ? values.reduce((a, b) => a + b, 0) / values.length : 0),
    [values]
  );
  const avgPct = maxVal > 0 && avgVal > 0 ? Math.min(94, Math.max(4, (avgVal / maxVal) * 100)) : 0;

  const avgFormatted =
    metric === 'cost'
      ? formatCost(avgVal)
      : metric === 'tokens'
        ? formatTokens(Math.round(avgVal))
        : String(Math.round(avgVal));

  const inspected = hoveredIdx != null ? buckets[hoveredIdx] : null;

  const metricTabs = useMemo(
    () => [
      { id: 'cost' as const, label: t('settings.usage.metricSpend') },
      { id: 'tokens' as const, label: t('settings.usage.metricTokens') },
      { id: 'calls' as const, label: t('settings.usage.metricCalls') },
    ],
    [t]
  );

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <span className="text-xs font-bold uppercase text-neutral-600 dark:text-neutral-300">
            {range === 1 ? t('settings.usage.hourlyTrendTitle') : t('settings.usage.trendTitle')}
          </span>
          <span className="font-mono text-[10px] text-neutral-400 dark:text-neutral-500">
            {t('settings.usage.localTime')}
          </span>
        </div>
        <BrutalSegmentedTabs
          tabs={metricTabs}
          value={metric}
          onChange={onMetricChange}
          tabClassName="px-2.5 py-0.5 text-[10px] font-bold"
        />
      </div>

      {/* Inline inspector bar */}
      <div className="flex flex-wrap items-baseline justify-between gap-2 min-h-[1.25rem] font-mono text-[11px]">
        {inspected ? (
          <div className="flex flex-wrap items-baseline gap-x-2 text-brutal-black dark:text-white">
            <span className="font-bold">{inspected.label}</span>
            <span>· {formatCost(inspected.costUsd)}</span>
            <span>
              · {formatTokens(inspected.inputTokens + inspected.outputTokens)}{' '}
              {t('settings.usage.tokensLowercase')}
            </span>
            <span className="text-neutral-500 dark:text-neutral-400">
              · {t('settings.usage.tooltipCalls', { count: String(inspected.calls) })}
            </span>
          </div>
        ) : (
          <span className="text-neutral-400 dark:text-neutral-500 text-[10px]">
            {t('settings.usage.hoverHint')}
          </span>
        )}
        <span className="font-mono text-[10px] font-bold text-neutral-500 dark:text-neutral-400">
          {t('settings.usage.avgLabel', { value: avgFormatted })}
        </span>
      </div>

      {/* Bars */}
      <div className="relative flex items-end gap-[2px] h-32 pt-2 border-b-2 border-brutal-black dark:border-zinc-500">
        {avgPct > 0 && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute left-0 right-0 border-t border-dashed border-neutral-400/70 dark:border-zinc-600 z-0"
            style={{ bottom: `${avgPct}%` }}
          />
        )}

        {buckets.map((b, i) => {
          const val = values[i];
          const pct = maxVal > 0 && val > 0 ? Math.max((val / maxVal) * 100, 3) : 0;
          const isHovered = hoveredIdx === i;

          if (metric === 'tokens' && val > 0) {
            const totalTok = Math.max(1, b.inputTokens + b.outputTokens);
            const cacheTok = Math.min(b.inputTokens, b.cacheReadTokens);
            const uncachedTok = Math.max(0, b.inputTokens - cacheTok);
            const cacheShare = (cacheTok / totalTok) * 100;
            const uncachedShare = (uncachedTok / totalTok) * 100;
            const outShare = Math.max(0, 100 - cacheShare - uncachedShare);

            return (
              <div
                key={b.key}
                className="relative z-10 flex-1 flex flex-col justify-end h-full cursor-crosshair"
                onMouseEnter={() => setHoveredIdx(i)}
                onMouseLeave={() => setHoveredIdx(null)}
              >
                <div
                  className={`w-full flex flex-col justify-end overflow-hidden transition-opacity duration-150 ${
                    isHovered ? 'ring-1 ring-brutal-black dark:ring-white opacity-100' : 'opacity-90'
                  }`}
                  style={{ height: `${pct}%`, minHeight: '2px' }}
                >
                  {outShare > 0 && (
                    <div
                      className={
                        b.isCurrent ? 'bg-brutal-yellow' : 'bg-brutal-black dark:bg-white'
                      }
                      style={{ height: `${outShare}%` }}
                    />
                  )}
                  {uncachedShare > 0 && (
                    <div
                      className="bg-neutral-500 dark:bg-zinc-400"
                      style={{ height: `${uncachedShare}%` }}
                    />
                  )}
                  {cacheShare > 0 && (
                    <div
                      className="bg-neutral-300 dark:bg-zinc-600"
                      style={{ height: `${cacheShare}%` }}
                    />
                  )}
                </div>
              </div>
            );
          }

          return (
            <div
              key={b.key}
              className="relative z-10 flex-1 flex flex-col justify-end h-full cursor-crosshair"
              onMouseEnter={() => setHoveredIdx(i)}
              onMouseLeave={() => setHoveredIdx(null)}
            >
              <div
                className={[
                  'w-full transition-opacity duration-150',
                  b.isCurrent ? 'bg-brutal-yellow' : 'bg-brutal-black dark:bg-neutral-200',
                  isHovered
                    ? 'opacity-100 ring-1 ring-brutal-black dark:ring-white'
                    : 'opacity-80 hover:opacity-100',
                ].join(' ')}
                style={{ height: `${pct}%`, minHeight: val > 0 ? '2px' : '0' }}
              />
            </div>
          );
        })}
      </div>

      {/* X-axis & legend */}
      <div className="flex items-center justify-between text-[9px] font-mono text-neutral-400 dark:text-neutral-500">
        <span>{buckets[0]?.shortAxis}</span>
        {buckets.length > 6 && (
          <span>{buckets[Math.floor(buckets.length / 2)]?.shortAxis}</span>
        )}
        <span>
          {range === 1 ? t('settings.usage.now') : t('settings.usage.today')}
        </span>
      </div>

      {metric === 'tokens' && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-0.5 font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 border border-brutal-black bg-neutral-300 dark:bg-zinc-600" />
            {t('settings.usage.legendCacheRead')}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 border border-brutal-black bg-neutral-500 dark:bg-zinc-400" />
            {t('settings.usage.legendUncachedInput')}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 border border-brutal-black bg-brutal-black dark:bg-white" />
            {t('settings.usage.outputTokens')}
          </span>
        </div>
      )}
    </div>
  );
}

/** Segmented horizontal bar showing Cache Read / Cache Write / Uncached Input / Output. */
function TokenCacheComposition({ global }: { global: CostGlobal }): React.ReactElement {
  const { t } = useI18n();
  const totalIn = global.total_input_tokens || 0;
  const totalOut = global.total_output_tokens || 0;
  const cacheRead = Math.min(totalIn, global.total_cache_read_tokens || 0);
  const cacheWrite = Math.min(Math.max(0, totalIn - cacheRead), global.total_cache_write_tokens || 0);
  const uncachedIn = Math.max(0, totalIn - cacheRead - cacheWrite);
  const denom = Math.max(1, totalIn + totalOut);
  const saved = global.estimated_cache_savings_usd || 0;

  const segments = [
    {
      key: 'cacheRead',
      label: t('settings.usage.cacheReadTokens'),
      tokens: cacheRead,
      pct: (cacheRead / denom) * 100,
      color: 'bg-neutral-300 dark:bg-zinc-600',
    },
    {
      key: 'uncachedIn',
      label: t('settings.usage.uncachedInput'),
      tokens: uncachedIn,
      pct: (uncachedIn / denom) * 100,
      color: 'bg-neutral-500 dark:bg-zinc-400',
    },
    {
      key: 'cacheWrite',
      label: t('settings.usage.cacheWriteTokens'),
      tokens: cacheWrite,
      pct: (cacheWrite / denom) * 100,
      color: 'bg-neutral-400 dark:bg-zinc-500',
    },
    {
      key: 'output',
      label: t('settings.usage.outputTokens'),
      tokens: totalOut,
      pct: (totalOut / denom) * 100,
      color: 'bg-brutal-black dark:bg-white',
    },
  ];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-bold uppercase text-neutral-600 dark:text-neutral-300">
          {t('settings.usage.tokenBreakdown')}
        </span>
        {saved > 0 && (
          <span className="font-mono text-[11px] font-bold text-emerald-700 dark:text-emerald-400">
            {t('settings.usage.cacheSavedBanner', { cost: formatCost(saved) })}
          </span>
        )}
      </div>

      <div className="h-3 border-2 border-brutal-black dark:border-zinc-500 bg-neutral-100 dark:bg-zinc-800 flex overflow-hidden">
        {segments.map((seg) =>
          seg.tokens > 0 ? (
            <div
              key={seg.key}
              className={`h-full ${seg.color} transition-all duration-300`}
              style={{ width: `${seg.pct}%` }}
              title={`${seg.label}: ${formatTokens(seg.tokens)} (${seg.pct.toFixed(1)}%)`}
            />
          ) : null
        )}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono text-xs">
        {segments.map((seg) => (
          <div
            key={seg.key}
            className="flex items-center justify-between gap-2 px-2.5 py-1.5 border border-neutral-200 dark:border-zinc-800 bg-neutral-50/70 dark:bg-zinc-800/50"
          >
            <span className="flex items-center gap-1.5 min-w-0 text-[11px] text-neutral-600 dark:text-neutral-300 truncate">
              <span
                aria-hidden="true"
                className={`h-2.5 w-2.5 shrink-0 border border-brutal-black ${seg.color}`}
              />
              <span className="truncate">{seg.label}</span>
            </span>
            <span className="shrink-0 font-bold tabular-nums text-brutal-black dark:text-white">
              {formatTokens(seg.tokens)}
              <span className="ml-1 font-normal text-[10px] text-neutral-400">
                {totalIn + totalOut > 0 ? `${seg.pct.toFixed(0)}%` : '0%'}
              </span>
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

interface NormalizedRow {
  id: string;
  title: string;
  badge?: string;
  subBadge?: string;
  costUsd: number;
  inputTokens: number;
  outputTokens: number;
  cacheReadTokens: number;
  calls: number;
}

/** 5-dimension link-free breakdown table (Models / Projects / Top Chats / Roles / Providers). */
function MultiDimensionBreakdown({
  breakdowns,
  totalCostUsd,
  totalTokens,
}: {
  breakdowns: UsageBreakdowns;
  totalCostUsd: number;
  totalTokens: number;
}): React.ReactElement {
  const { t } = useI18n();
  const [dim, setDim] = useState<BreakdownDim>('models');
  const [sortBy, setSortBy] = useState<SortField>('cost');

  const effectiveSort: SortField = totalCostUsd <= 0 ? 'tokens' : sortBy;

  const dimTabs = useMemo(
    () => [
      { id: 'models' as const, label: t('settings.usage.dimModels') },
      { id: 'projects' as const, label: t('settings.usage.dimProjects') },
      { id: 'chats' as const, label: t('settings.usage.dimChats') },
      { id: 'roles' as const, label: t('settings.usage.dimRoles') },
      { id: 'providers' as const, label: t('settings.usage.dimProviders') },
    ],
    [t]
  );

  const rows: NormalizedRow[] = useMemo(() => {
    let raw: NormalizedRow[] = [];
    if (dim === 'models') {
      raw = breakdowns.models.map((m) => {
        const shortName = m.model.includes('/') ? m.model.split('/').slice(1).join('/') : m.model;
        return {
          id: m.model,
          title: shortName || m.model,
          badge: m.provider && m.provider !== 'other' ? m.provider : undefined,
          costUsd: m.cost_usd,
          inputTokens: m.input_tokens,
          outputTokens: m.output_tokens,
          cacheReadTokens: m.cache_read_tokens ?? 0,
          calls: m.calls,
        };
      });
    } else if (dim === 'projects') {
      raw = breakdowns.projects.map((p) => {
        const displayName =
          p.kind === 'system'
            ? t('settings.usage.systemProject')
            : p.kind === 'deleted'
              ? t('settings.usage.deletedProject')
              : p.project_name;
        return {
          id: p.project_id,
          title: displayName,
          badge:
            p.chat_count > 0
              ? t('settings.usage.sessionsCount', { count: p.chat_count })
              : undefined,
          costUsd: p.cost_usd,
          inputTokens: p.input_tokens,
          outputTokens: p.output_tokens,
          cacheReadTokens: p.cache_read_tokens,
          calls: p.calls,
        };
      });
    } else if (dim === 'chats') {
      raw = breakdowns.chats.map((c) => {
        let subBadge: string | undefined;
        if (c.deleted) subBadge = t('settings.usage.deletedTag');
        else if (c.kind === 'subagent') subBadge = t('settings.usage.kindSubagent');
        else if (c.kind === 'cron') subBadge = t('settings.usage.kindCron');
        else if (c.kind === 'dream') subBadge = t('settings.usage.kindDream');
        else if (c.kind === 'focal') subBadge = t('settings.usage.kindFocal');
        return {
          id: c.chat_id,
          title: c.title,
          badge: c.project_name ?? undefined,
          subBadge,
          costUsd: c.cost_usd,
          inputTokens: c.input_tokens,
          outputTokens: c.output_tokens,
          cacheReadTokens: c.cache_read_tokens,
          calls: c.calls,
        };
      });
    } else if (dim === 'roles') {
      raw = breakdowns.roles.map((r) => {
        const key = `settings.usage.roles.${r.role}`;
        const translated = t(key);
        return {
          id: r.role,
          title: translated === key ? r.role : translated,
          badge: r.role,
          costUsd: r.cost_usd,
          inputTokens: r.input_tokens,
          outputTokens: r.output_tokens,
          cacheReadTokens: r.cache_read_tokens,
          calls: r.calls,
        };
      });
    } else {
      raw = breakdowns.providers.map((p) => ({
        id: p.provider,
        title: p.provider,
        badge: t('settings.usage.modelsCount', { count: p.model_count }),
        costUsd: p.cost_usd,
        inputTokens: p.input_tokens,
        outputTokens: p.output_tokens,
        cacheReadTokens: p.cache_read_tokens,
        calls: p.calls,
      }));
    }

    return [...raw].sort((a, b) => {
      if (effectiveSort === 'cost') {
        if (b.costUsd !== a.costUsd) return b.costUsd - a.costUsd;
      }
      return b.inputTokens + b.outputTokens - (a.inputTokens + a.outputTokens);
    });
  }, [breakdowns, dim, effectiveSort, t]);

  const maxRowTokens = useMemo(
    () => Math.max(...rows.map((r) => r.inputTokens + r.outputTokens), 1),
    [rows]
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-bold uppercase text-neutral-600 dark:text-neutral-300">
          {t('settings.usage.breakdownTitle')}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {totalCostUsd > 0 && (
            <BrutalSegmentedTabs
              tabs={[
                { id: 'cost' as const, label: t('settings.usage.sortByCost') },
                { id: 'tokens' as const, label: t('settings.usage.sortByTokens') },
              ]}
              value={effectiveSort}
              onChange={setSortBy}
              tabClassName="px-2 py-0.5 text-[10px] font-bold"
            />
          )}
          <BrutalSegmentedTabs
            tabs={dimTabs}
            value={dim}
            onChange={setDim}
            tabClassName="px-2 py-0.5 text-[10px] font-bold"
          />
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="border-2 border-dashed border-neutral-300 dark:border-zinc-700 p-5 text-center font-mono text-xs text-neutral-500 dark:text-neutral-400">
          {t('settings.usage.emptyBreakdown')}
        </div>
      ) : (
        <div className="border-2 border-brutal-black dark:border-zinc-600 bg-white dark:bg-zinc-900 divide-y divide-neutral-200 dark:divide-zinc-800">
          {rows.map((row) => {
            const rowTok = row.inputTokens + row.outputTokens;
            const sharePct =
              effectiveSort === 'cost' && totalCostUsd > 0
                ? (row.costUsd / totalCostUsd) * 100
                : totalTokens > 0
                  ? (rowTok / totalTokens) * 100
                  : 0;
            const cacheHit =
              row.inputTokens > 0 && row.cacheReadTokens > 0
                ? Math.min(100, (row.cacheReadTokens / row.inputTokens) * 100)
                : 0;

            return (
              <div key={row.id} className="px-3 py-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-3 text-xs">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="font-bold text-brutal-black dark:text-white truncate"
                      title={row.title}
                    >
                      {row.title}
                    </span>
                    {row.badge && (
                      <span className="shrink-0 font-mono text-[10px] px-1.5 py-0.2 border border-neutral-300 dark:border-zinc-700 bg-neutral-100 dark:bg-zinc-800 text-neutral-600 dark:text-neutral-300">
                        {row.badge}
                      </span>
                    )}
                    {row.subBadge && (
                      <span className="shrink-0 font-mono text-[10px] px-1.5 py-0.2 border border-brutal-black/40 dark:border-zinc-500 text-neutral-600 dark:text-neutral-300">
                        {row.subBadge}
                      </span>
                    )}
                  </div>
                  <div className="shrink-0 font-mono tabular-nums font-bold text-brutal-black dark:text-white">
                    {formatCost(row.costUsd)}
                    <span className="ml-1.5 font-normal text-[10px] text-neutral-400 dark:text-neutral-500">
                      {sharePct.toFixed(0)}%
                    </span>
                  </div>
                </div>

                <div className="h-1.5 bg-neutral-100 dark:bg-zinc-800 flex overflow-hidden">
                  <div
                    className="h-full bg-neutral-400 dark:bg-zinc-500 transition-all duration-300"
                    style={{ width: `${(row.inputTokens / maxRowTokens) * 100}%` }}
                  />
                  <div
                    className="h-full bg-brutal-black dark:bg-white transition-all duration-300"
                    style={{ width: `${(row.outputTokens / maxRowTokens) * 100}%` }}
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-neutral-500 dark:text-neutral-400 tabular-nums">
                  <div className="flex items-center gap-2">
                    <span>
                      {t('settings.usage.tooltipCalls', { count: row.calls.toLocaleString() })}
                    </span>
                    {cacheHit > 0 && (
                      <span className="text-emerald-700 dark:text-emerald-400">
                        · {t('settings.usage.cacheHitInline', { rate: `${cacheHit.toFixed(0)}%` })}
                      </span>
                    )}
                  </div>
                  <span>
                    {formatTokens(rowTok)} {t('settings.usage.tokensLowercase')} (↓
                    {formatTokens(row.inputTokens)} · ↑{formatTokens(row.outputTokens)})
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

interface ActivityCell {
  key: string;
  label: string;
  inputTokens: number;
  outputTokens: number;
  calls: number;
}

function activityLevel(tokens: number, thresholds: number[]): number {
  if (tokens === 0) return 0;
  const level = thresholds.findIndex((threshold) => tokens <= threshold);
  return level === -1 ? 4 : level + 1;
}

function getActivityThresholds(cells: ActivityCell[]): number[] {
  const nonZero = cells
    .map((cell) => cell.inputTokens + cell.outputTokens)
    .filter((tokens) => tokens > 0)
    .sort((a, b) => a - b);

  if (nonZero.length === 0) return [1, 1, 1];
  return [0.25, 0.5, 0.75].map((quantile) => {
    const index = Math.min(Math.floor((nonZero.length - 1) * quantile), nonZero.length - 1);
    return nonZero[index];
  });
}

function ActivitySquare({
  cell,
  thresholds,
  onInspect,
  sizeClass,
}: {
  cell: ActivityCell;
  thresholds: number[];
  onInspect: (cell: ActivityCell | null) => void;
  sizeClass: string;
}) {
  const { locale, t } = useI18n();
  const level = activityLevel(cell.inputTokens + cell.outputTokens, thresholds);
  const backgroundColor =
    level === 0
      ? undefined
      : `color-mix(in srgb, currentColor ${ACTIVITY_LEVEL_STRENGTH[level]}%, transparent)`;

  return (
    <button
      type="button"
      className={`${sizeClass} ${level === 0 ? 'bg-neutral-100 dark:bg-zinc-800' : ''} border border-brutal-black dark:border-zinc-600 transition-shadow duration-100 hover:ring-2 hover:ring-inset focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset ring-brutal-black dark:ring-white`}
      style={{ backgroundColor }}
      aria-label={t('settings.usage.activityCellLabel', {
        date: cell.label,
        tokens: (cell.inputTokens + cell.outputTokens).toLocaleString(locale),
        calls: cell.calls.toLocaleString(locale),
      })}
      onMouseEnter={() => onInspect(cell)}
      onMouseLeave={() => onInspect(null)}
      onFocus={() => onInspect(cell)}
      onBlur={() => onInspect(null)}
    />
  );
}

/** Local-timezone activity heatmap across 24H / 7D / 30D / 90D / All. */
function TokenActivity({ data, range }: { data: CostDaily[]; range: TimeRange }) {
  const { locale, t } = useI18n();
  const [inspected, setInspected] = useState<ActivityCell | null>(null);
  const today = useMemo(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), now.getDate());
  }, []);

  const calendar = useMemo(() => {
    if (range !== 30 && range !== 90 && range !== 'all') return null;

    const dayCount = range === 'all' ? 365 : range;
    const firstDay = addLocalDays(today, -(dayCount - 1));
    const firstKey = localDateKey(firstDay);
    const todayKey = localDateKey(today);
    const totals = new Map<string, ActivityCell>();

    for (const item of data) {
      const key = item.date.slice(0, 10);
      if (key < firstKey || key > todayKey) continue;
      const [y, m, d] = key.split('-').map(Number);
      const dt = new Date(y, (m || 1) - 1, d || 1);
      const current = totals.get(key) ?? {
        key,
        label: dt.toLocaleDateString(locale, {
          month: 'short',
          day: 'numeric',
          year: 'numeric',
        }),
        inputTokens: 0,
        outputTokens: 0,
        calls: 0,
      };
      current.inputTokens += item.input_tokens;
      current.outputTokens += item.output_tokens;
      current.calls += item.calls;
      totals.set(key, current);
    }

    const gridStart = addLocalDays(firstDay, -firstDay.getDay());
    const gridEnd = addLocalDays(today, 6 - today.getDay());
    const weeks: Array<Array<ActivityCell | null>> = [];
    for (
      let cursor = gridStart;
      cursor.getTime() <= gridEnd.getTime();
      cursor = addLocalDays(cursor, 7)
    ) {
      const week: Array<ActivityCell | null> = [];
      for (let day = 0; day < 7; day += 1) {
        const date = addLocalDays(cursor, day);
        const key = localDateKey(date);
        if (key < firstKey || key > todayKey) {
          week.push(null);
          continue;
        }
        week.push(
          totals.get(key) ?? {
            key,
            label: date.toLocaleDateString(locale, {
              month: 'short',
              day: 'numeric',
              year: 'numeric',
            }),
            inputTokens: 0,
            outputTokens: 0,
            calls: 0,
          }
        );
      }
      weeks.push(week);
    }

    const cells = weeks.flat().filter((cell): cell is ActivityCell => cell !== null);
    return { weeks, cells, thresholds: getActivityThresholds(cells) };
  }, [data, locale, range, today]);

  const hourly = useMemo(() => {
    if (range !== 1 && range !== 7) return null;

    if (range === 1) {
      const currentHour = new Date();
      currentHour.setMinutes(0, 0, 0);
      const firstHour = new Date(currentHour.getTime() - 23 * 3_600_000);
      const cells = Array.from({ length: 4 }, (_, quarter) =>
        Array.from({ length: 24 }, (_, hourOffset) => {
          const hour = new Date(firstHour.getTime() + hourOffset * 3_600_000);
          const start = new Date(hour.getTime() + quarter * 15 * 60_000);
          return {
            key: start.toISOString(),
            label: start.toLocaleString(locale, {
              month: 'short',
              day: 'numeric',
              hour: '2-digit',
              minute: '2-digit',
              hour12: false,
            }),
            inputTokens: 0,
            outputTokens: 0,
            calls: 0,
          };
        })
      );
      for (const item of data) {
        const timestamp = new Date(item.date);
        const hourOffset = Math.floor((timestamp.getTime() - firstHour.getTime()) / 3_600_000);
        if (hourOffset < 0 || hourOffset >= 24) continue;
        const quarter = Math.min(Math.floor(timestamp.getMinutes() / 15), 3);
        const cell = cells[quarter][hourOffset];
        cell.inputTokens += item.input_tokens;
        cell.outputTokens += item.output_tokens;
        cell.calls += item.calls;
      }
      return {
        cells,
        columnLabels: Array.from({ length: 24 }, (_, index) => {
          const hour = new Date(firstHour.getTime() + index * 3_600_000).getHours();
          return index % 4 === 0 ? `${String(hour).padStart(2, '0')}:00` : '';
        }),
        rowLabels: ['00', '15', '30', '45'],
        thresholds: getActivityThresholds(cells.flat()),
      };
    }

    const firstDay = addLocalDays(today, -6);
    const cells = Array.from({ length: 7 }, (_, dayOffset) => {
      const date = addLocalDays(firstDay, dayOffset);
      return Array.from({ length: 24 }, (_, hour) => ({
        key: `${localDateKey(date)}-${hour}`,
        label: new Date(
          date.getFullYear(),
          date.getMonth(),
          date.getDate(),
          hour
        ).toLocaleString(locale, {
          weekday: 'short',
          month: 'short',
          day: 'numeric',
          hour: '2-digit',
          hour12: false,
        }),
        inputTokens: 0,
        outputTokens: 0,
        calls: 0,
      }));
    });
    for (const item of data) {
      const timestamp = new Date(item.date);
      const localDayStart = new Date(
        timestamp.getFullYear(),
        timestamp.getMonth(),
        timestamp.getDate()
      );
      const dayOffset = Math.round((localDayStart.getTime() - firstDay.getTime()) / DAY_MS);
      if (dayOffset < 0 || dayOffset >= 7) continue;
      const cell = cells[dayOffset][timestamp.getHours()];
      cell.inputTokens += item.input_tokens;
      cell.outputTokens += item.output_tokens;
      cell.calls += item.calls;
    }
    return {
      cells,
      columnLabels: Array.from({ length: 24 }, (_, hour) =>
        hour % 4 === 0 ? `${String(hour).padStart(2, '0')}:00` : ''
      ),
      rowLabels: cells.map((_, idx) =>
        addLocalDays(firstDay, idx).toLocaleDateString(locale, { weekday: 'short' })
      ),
      thresholds: getActivityThresholds(cells.flat()),
    };
  }, [data, locale, range, today]);

  const allCells = calendar?.cells ?? hourly?.cells.flat() ?? [];
  const activeCells = allCells.filter((cell) => cell.inputTokens + cell.outputTokens > 0).length;
  const totalTokens = allCells.reduce((sum, cell) => sum + cell.inputTokens + cell.outputTokens, 0);
  const rangeLabel =
    range === 1
      ? t('settings.usage.last24Hours')
      : t('settings.usage.lastNDays', { count: range === 'all' ? 365 : range });
  const thresholds = calendar?.thresholds ?? hourly?.thresholds ?? [1, 1, 1];

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="text-xs font-bold uppercase text-neutral-600 dark:text-neutral-300">
            {t('settings.usage.tokenActivity')}
          </div>
          <div className="mt-0.5 text-[10px] font-mono text-neutral-400 dark:text-neutral-500">
            {rangeLabel} · {t('settings.usage.localTime')}
          </div>
        </div>
        <div className="min-h-8 text-left sm:text-right font-mono">
          {inspected ? (
            <>
              <div className="text-xs font-bold text-brutal-black dark:text-white">
                {inspected.label}
              </div>
              <div className="text-[10px] text-neutral-500 dark:text-neutral-400">
                {(inspected.inputTokens + inspected.outputTokens).toLocaleString(locale)}{' '}
                {t('settings.usage.tokensLowercase')} ·{' '}
                {t('settings.usage.tooltipCalls', {
                  count: inspected.calls.toLocaleString(locale),
                })}
              </div>
            </>
          ) : (
            <>
              <div className="text-xs font-bold text-brutal-black dark:text-white">
                {formatTokens(totalTokens)} {t('settings.usage.tokensLowercase')}
              </div>
              <div className="text-[10px] text-neutral-500 dark:text-neutral-400">
                {t('settings.usage.activePeriods', { count: activeCells })}
              </div>
            </>
          )}
        </div>
      </div>

      {calendar && (range === 'all' || range === 90) && (
        <div className="w-full min-w-0 pb-1">
          <div
            className="grid gap-[2px] sm:gap-[3px]"
            style={{
              gridTemplateColumns: `1.5rem repeat(${calendar.weeks.length}, minmax(0, 1fr))`,
            }}
          >
            <div />
            {calendar.weeks.map((week, weekIndex) => {
              const firstVisible = week.find((cell): cell is ActivityCell => cell !== null);
              const previousWeek = weekIndex > 0 ? calendar.weeks[weekIndex - 1] : [];
              const previousVisible = previousWeek.find(
                (cell): cell is ActivityCell => cell !== null
              );
              const month = firstVisible?.key.slice(5, 7);
              const showMonth =
                firstVisible && (weekIndex === 0 || month !== previousVisible?.key.slice(5, 7));
              const [y, m, d] = (firstVisible?.key ?? '2026-01-01').split('-').map(Number);
              return (
                <div
                  key={`month-${weekIndex}`}
                  className="h-4 overflow-visible whitespace-nowrap text-[9px] font-mono text-neutral-400 dark:text-neutral-500"
                >
                  {showMonth
                    ? new Date(y, (m || 1) - 1, d || 1).toLocaleDateString(locale, {
                        month: 'short',
                      })
                    : ''}
                </div>
              );
            })}
            <div className="grid grid-rows-7 gap-[2px] sm:gap-[3px] text-[9px] font-mono leading-none text-neutral-400 dark:text-neutral-500">
              {Array.from({ length: 7 }, (_, day) => (
                <div key={day} className="flex items-center">
                  {day % 2 === 1
                    ? new Date(2024, 0, 7 + day).toLocaleDateString(locale, {
                        weekday: 'short',
                      })
                    : ''}
                </div>
              ))}
            </div>
            {calendar.weeks.map((week, weekIndex) => (
              <div key={`week-${weekIndex}`} className="grid grid-rows-7 gap-[2px] sm:gap-[3px]">
                {week.map((cell, dayIndex) =>
                  cell ? (
                    <ActivitySquare
                      key={cell.key}
                      cell={cell}
                      thresholds={thresholds}
                      onInspect={setInspected}
                      sizeClass="w-full aspect-square"
                    />
                  ) : (
                    <div key={`empty-${dayIndex}`} className="w-full aspect-square" />
                  )
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {calendar && range === 30 && (
        <div className="overflow-x-auto pb-1 scrollbar-thin scrollbar-thumb-brutal-black dark:scrollbar-thumb-neutral-600">
          <div className="grid min-w-[540px] grid-cols-[repeat(30,minmax(14px,1fr))] gap-1">
            {calendar.cells.map((cell) => (
              <ActivitySquare
                key={cell.key}
                cell={cell}
                thresholds={thresholds}
                onInspect={setInspected}
                sizeClass="h-6 w-full"
              />
            ))}
            {calendar.cells.map((cell, index) => {
              const [y, m, d] = cell.key.split('-').map(Number);
              return (
                <div
                  key={`label-${cell.key}`}
                  className={`overflow-visible whitespace-nowrap text-[8px] font-mono text-neutral-400 dark:text-neutral-500 ${index === calendar.cells.length - 1 ? 'text-right' : ''}`}
                >
                  {index % 5 === 0 || index === calendar.cells.length - 1
                    ? new Date(y, (m || 1) - 1, d || 1).toLocaleDateString(locale, {
                        month: 'short',
                        day: 'numeric',
                      })
                    : ''}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {hourly && (
        <div className="overflow-x-auto pb-1 scrollbar-thin scrollbar-thumb-brutal-black dark:scrollbar-thumb-neutral-600">
          <div
            className="grid min-w-[540px] gap-1"
            style={{ gridTemplateColumns: '2.5rem repeat(24, minmax(14px, 1fr))' }}
          >
            <div />
            {hourly.columnLabels.map((label, index) => (
              <div
                key={`hour-${index}`}
                className="text-[8px] font-mono text-neutral-400 dark:text-neutral-500"
              >
                {label}
              </div>
            ))}
            {hourly.cells.map((row, rowIndex) => (
              <React.Fragment key={`row-${rowIndex}`}>
                <div className="flex items-center text-[9px] font-mono text-neutral-400 dark:text-neutral-500">
                  {hourly.rowLabels[rowIndex]}
                </div>
                {row.map((cell) => (
                  <ActivitySquare
                    key={cell.key}
                    cell={cell}
                    thresholds={thresholds}
                    onInspect={setInspected}
                    sizeClass="w-full h-3.5"
                  />
                ))}
              </React.Fragment>
            ))}
          </div>
        </div>
      )}

      <div className="flex items-center justify-end gap-1.5 text-[9px] font-mono text-neutral-400 dark:text-neutral-500">
        <span>{t('settings.usage.less')}</span>
        {[0, 1, 2, 3, 4].map((level) => (
          <span
            key={level}
            className={`h-2.5 w-2.5 border border-brutal-black dark:border-zinc-600 ${level === 0 ? 'bg-neutral-100 dark:bg-zinc-800' : ''}`}
            style={{
              backgroundColor:
                level === 0
                  ? undefined
                  : `color-mix(in srgb, currentColor ${ACTIVITY_LEVEL_STRENGTH[level]}%, transparent)`,
            }}
          />
        ))}
        <span>{t('settings.usage.more')}</span>
      </div>
    </div>
  );
}

export function UsageTab(): React.ReactElement {
  const { t } = useI18n();
  const [range, setRange] = useState<TimeRange>(30);
  const [metricOverride, setMetricOverride] = useState<TrendMetric | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [global, setGlobal] = useState<CostGlobal | null>(null);
  const [daily, setDaily] = useState<CostDaily[]>([]);
  const [hourly, setHourly] = useState<CostDaily[]>([]);
  const [breakdowns, setBreakdowns] = useState<UsageBreakdowns | null>(null);
  const [stats, setStats] = useState<ActivityStats | null>(null);
  const [heatmap, setHeatmap] = useState<CostDaily[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback((selectedRange: TimeRange) => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      fetchGlobalCost(selectedRange),
      selectedRange === 1 ? Promise.resolve([] as CostDaily[]) : fetchDailyCost(selectedRange),
      selectedRange === 1 ? fetchHourlyCost(2) : Promise.resolve([] as CostDaily[]),
      fetchUsageBreakdowns(selectedRange),
      fetchActivityStats(),
      fetchActivityGrid(String(selectedRange)),
    ])
      .then(([g, d, h, b, s, grid]) => {
        if (cancelled) return;
        setGlobal(g);
        setDaily(d);
        setHourly(h);
        setBreakdowns(b);
        setStats(s);
        setHeatmap(grid);
      })
      .catch((e) => {
        if (cancelled) return;
        setError(String(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    return loadData(range);
  }, [range, refreshTick, loadData]);

  // Default to Tokens chart automatically if spend is $0 (e.g. local or unpriced proxy models)
  const effectiveMetric: TrendMetric = useMemo(() => {
    if (metricOverride) return metricOverride;
    if (
      global &&
      global.total_cost_usd <= 0 &&
      global.total_input_tokens + global.total_output_tokens > 0
    ) {
      return 'tokens';
    }
    return 'cost';
  }, [global, metricOverride]);

  const rangeTabs = useMemo(
    () => [
      { id: '1' as const, label: t('settings.usage.range24h') },
      { id: '7' as const, label: t('settings.usage.range7d') },
      { id: '30' as const, label: t('settings.usage.range30d') },
      { id: '90' as const, label: t('settings.usage.range90d') },
      { id: 'all' as const, label: t('settings.usage.rangeAll') },
    ],
    [t]
  );

  const handleRangeChange = (id: '1' | '7' | '30' | '90' | 'all') => {
    setRange(id === 'all' ? 'all' : (Number(id) as TimeRange));
  };

  const totalTokens = (global?.total_input_tokens || 0) + (global?.total_output_tokens || 0);

  return (
    <SettingsPage>
      <SettingsHeader
        title={t('settings.usage.title')}
        actions={
          <div className="flex items-center gap-2">
            <BrutalSegmentedTabs
              tabs={rangeTabs}
              value={String(range) as '1' | '7' | '30' | '90' | 'all'}
              onChange={handleRangeChange}
              tabClassName="px-2.5 py-1 text-[11px] font-bold"
            />
            <button
              type="button"
              onClick={() => setRefreshTick((n) => n + 1)}
              disabled={loading}
              title={t('settings.usage.refresh')}
              aria-label={t('settings.usage.refresh')}
              className="flex h-[30px] w-[30px] items-center justify-center border-2 border-brutal-black bg-white text-brutal-black transition-colors hover:bg-neutral-100 disabled:opacity-50 dark:border-zinc-600 dark:bg-zinc-800 dark:text-white dark:hover:bg-zinc-700"
            >
              <ArrowPathIcon className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        }
      />

      {loading && !global ? (
        <div className="flex justify-center items-center py-16">
          <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-brutal-black dark:border-white" />
        </div>
      ) : error ? (
        <div className="border-2 border-brutal-black bg-red-50 p-4 dark:bg-red-950">
          <p className="text-sm text-red-700 dark:text-red-400 font-mono">{error}</p>
        </div>
      ) : global ? (
        <>
          {/* Slim single-row summary status strip */}
          <CompactSummaryStrip global={global} stats={stats} range={range} />

          {global.total_calls === 0 && (stats?.cumulative_calls ?? 0) === 0 ? (
            <div className="border-2 border-dashed border-neutral-300 p-6 text-center dark:border-zinc-700">
              <p className="text-sm text-neutral-500 dark:text-neutral-400 font-mono">
                {t('settings.usage.noUsageYet')}
              </p>
            </div>
          ) : (
            <>
              {/* Trend Chart */}
              <SettingsCard>
                <TrendChart
                  daily={daily}
                  hourly={hourly}
                  range={range}
                  spanDays={global.span_days || 30}
                  metric={effectiveMetric}
                  onMetricChange={setMetricOverride}
                />
              </SettingsCard>

              {/* Prompt Cache & Token Composition */}
              <SettingsCard>
                <TokenCacheComposition global={global} />
              </SettingsCard>

              {/* 5-Dimension Breakdown */}
              {breakdowns && (
                <SettingsCard>
                  <MultiDimensionBreakdown
                    breakdowns={breakdowns}
                    totalCostUsd={global.total_cost_usd}
                    totalTokens={totalTokens}
                  />
                </SettingsCard>
              )}

              {/* Activity Heatmap */}
              <SettingsCard>
                <TokenActivity data={heatmap} range={range} />
              </SettingsCard>
            </>
          )}
        </>
      ) : null}
    </SettingsPage>
  );
}
