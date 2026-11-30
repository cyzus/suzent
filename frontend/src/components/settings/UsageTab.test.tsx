import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  CompactSummaryStrip,
  TrendChart,
  computePeriodDelta,
  formatCost,
  formatTokens,
  localDateKey,
} from './UsageTab';
import { tForLocale } from '../../i18n';

let activeLocale: 'en' | 'zh-CN' = 'zh-CN';

vi.mock('../../i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../i18n')>()),
  useI18n: () => ({
    locale: activeLocale,
    t: (key: string, params?: Record<string, unknown>) => tForLocale(activeLocale, key, params),
  }),
}));

describe('UsageTab helpers, CompactSummaryStrip & TrendChart', () => {
  it('formats costs and token counts accurately across scales', () => {
    expect(formatCost(0)).toBe('$0.00');
    expect(formatCost(0.0042)).toBe('$0.0042');
    expect(formatCost(0.48)).toBe('$0.480');
    expect(formatCost(18.42)).toBe('$18.42');

    expect(formatTokens(850)).toBe('850');
    expect(formatTokens(12_400)).toBe('12.4K');
    expect(formatTokens(42_800_000)).toBe('42.8M');
    expect(formatTokens(1_500_000_000)).toBe('1.50B');
  });

  it('computes period-over-period deltas and handles missing or zero baselines', () => {
    expect(computePeriodDelta(10, null)).toBeNull();
    expect(computePeriodDelta(10, 0)).toBeNull();
    expect(computePeriodDelta(10, 10.02)).toEqual({ text: '0%', direction: 'flat' });
    expect(computePeriodDelta(8.8, 10)).toEqual({ text: '-12%', direction: 'down' });
    expect(computePeriodDelta(12.5, 10)).toEqual({ text: '+25%', direction: 'up' });
  });

  it('formats local date keys using local calendar fields', () => {
    const dt = new Date(2026, 10, 5, 2, 15, 0);
    expect(localDateKey(dt)).toBe('2026-11-05');
  });

  it('renders localized zh-CN compact summary strip with actual all-time span_days and cache savings', () => {
    activeLocale = 'zh-CN';
    const html = renderToStaticMarkup(
      <CompactSummaryStrip
        range="all"
        global={{
          total_cost_usd: 18.0,
          total_input_tokens: 1_000_000,
          total_output_tokens: 200_000,
          total_cache_read_tokens: 800_000,
          total_cache_write_tokens: 50_000,
          estimated_cache_savings_usd: 6.5,
          total_calls: 120,
          active_days: 15,
          span_days: 18,
          days: 0,
          previous: null,
        }}
        stats={{
          cumulative_tokens: 1_200_000,
          peak_tokens: 300_000,
          current_streak: 5,
          longest_streak: 9,
          active_days: 15,
        }}
      />
    );

    expect(html).toContain('总花费');
    expect(html).toContain('跨度 18 天 · 日均 $1.00');
    expect(html).toContain('80.0%');
    expect(html).toContain('省 ≈$6.50');
    expect(html).toContain('连续 5 天');
    expect(html).toContain('最长 9天');
    expect(html).not.toContain(' max');
  });

  it('renders TrendChart with fixed h-36 viewport across all ranges and metrics', () => {
    activeLocale = 'zh-CN';
    const todayKey = localDateKey(new Date());
    const sampleDaily = [
      {
        date: todayKey,
        cost_usd: 12.5,
        input_tokens: 400_000,
        output_tokens: 20_000,
        cache_read_tokens: 320_000,
        calls: 45,
      },
    ];
    const sampleHourly = [
      {
        date: new Date().toISOString(),
        cost_usd: 4.2,
        input_tokens: 120_000,
        output_tokens: 8_000,
        cache_read_tokens: 90_000,
        calls: 12,
      },
    ];

    for (const r of [1, 7, 30, 90, 'all'] as const) {
      for (const m of ['cost', 'tokens', 'calls'] as const) {
        const html = renderToStaticMarkup(
          <TrendChart
            daily={sampleDaily}
            hourly={sampleHourly}
            range={r}
            spanDays={30}
            metric={m}
            onMetricChange={() => {}}
          />
        );
        expect(html).toContain('h-36');
        expect(html).toContain('均值');
        expect(html).not.toContain('settings.usage.');
      }
    }
  });

  it('has matching i18n keys in English without raw fallback keys', () => {
    activeLocale = 'en';
    const html = renderToStaticMarkup(
      <CompactSummaryStrip
        range={30}
        global={{
          total_cost_usd: 9.0,
          total_input_tokens: 500_000,
          total_output_tokens: 100_000,
          total_cache_read_tokens: 250_000,
          total_cache_write_tokens: 0,
          estimated_cache_savings_usd: 1.25,
          total_calls: 42,
          days: 30,
          previous: {
            total_cost_usd: 10.0,
            total_tokens: 500_000,
            total_calls: 40,
          },
        }}
        stats={null}
      />
    );

    expect(html).toContain('Total Spend');
    expect(html).toContain('-10%');
    expect(html).toContain('$0.300/day');
    expect(html).toContain('saved ≈$1.25');
    expect(html).not.toContain('settings.usage.');
  });
});
