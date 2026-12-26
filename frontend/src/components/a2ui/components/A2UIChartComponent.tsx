import React, { useId, useLayoutEffect, useMemo, useState } from 'react';
import type { A2UIChart, A2UIChartSeries } from '../../../types/a2ui';
import { useI18n } from '../../../i18n';

interface Props {
  component: A2UIChart;
}

type SeriesColorKey = NonNullable<A2UIChartSeries['color']>;

const DEFAULT_PLOT_WIDTH = 520;
const MAX_LABELED_BARS = 8;

/** Draws one SVG unit per pixel, so axis text keeps its size in narrow columns. */
function usePlotWidth(): [(node: HTMLDivElement | null) => void, number] {
  const [node, setNode] = useState<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(DEFAULT_PLOT_WIDTH);
  useLayoutEffect(() => {
    if (!node) return;
    const measure = (): void => {
      if (node.clientWidth > 0) setWidth(Math.max(200, node.clientWidth));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [node]);
  return [setNode, width];
}

const COLOR_MAP: Record<SeriesColorKey, string> = {
  accent: 'var(--chart-ink, #18181b)',
  info: '#2563eb',
  success: '#10b981',
  warning: '#d97706',
  error: '#e11d48',
  muted: '#94a3b8',
};

const COLOR_SEQUENCE: SeriesColorKey[] = ['info', 'success', 'warning', 'error', 'accent', 'muted'];

function resolveColor(series: A2UIChartSeries, index: number): string {
  const key = series.color ?? COLOR_SEQUENCE[index % COLOR_SEQUENCE.length];
  return COLOR_MAP[key] ?? COLOR_MAP.info;
}

function formatChartValue(value: number, unit?: string): string {
  const sign = value < 0 ? '-' : '';
  const absVal = Math.abs(value);
  const formatted =
    absVal >= 1000
      ? absVal.toLocaleString(undefined, { maximumFractionDigits: 1 })
      : Number(absVal.toFixed(2)).toString();
  if (!unit) return `${sign}${formatted}`;
  const trimmed = unit.trim();
  if (['$', '€', '£', '¥'].includes(trimmed)) return `${sign}${trimmed}${formatted}`;
  if (trimmed === '%') return `${sign}${formatted}%`;
  return `${sign}${formatted} ${trimmed}`;
}

/** Round axis values (0, 500, 1000...) that enclose the data and always include zero. */
export function niceAxisTicks(min: number, max: number): number[] {
  const low = Math.min(0, min);
  const high = Math.max(0, max) || (low < 0 ? 0 : 1);
  const rough = (high - low || 1) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= rough * 0.999)!;
  const first = Math.floor(low / step + 1e-9);
  const last = Math.max(first + 1, Math.ceil(high / step - 1e-9));
  return Array.from({ length: last - first + 1 }, (_, i) =>
    Number(((first + i) * step).toPrecision(12))
  );
}

function formatAxisTick(value: number): string {
  const sign = value < 0 ? '-' : '';
  const absVal = Math.abs(value);
  if (absVal >= 1_000_000) return `${sign}${Number((absVal / 1_000_000).toFixed(2))}M`;
  if (absVal >= 1000) return `${sign}${Number((absVal / 1000).toFixed(2))}k`;
  return `${sign}${Number(absVal.toPrecision(3))}`;
}

function visualCharLength(text: string): number {
  let len = 0;
  for (let i = 0; i < text.length; i++) {
    len += text.charCodeAt(i) > 0x7f ? 1.85 : 1;
  }
  return len;
}

export function pickVisibleAxisIndices(
  labels: ReadonlyArray<string>,
  plotWidth: number
): Set<number> {
  const count = labels.length;
  if (count === 0) return new Set();
  if (count <= 2) return new Set(labels.map((_, i) => i));

  const maxChars = Math.max(2, ...labels.map((l) => visualCharLength(l.trim())));
  const minSpacingPx = Math.max(44, maxChars * 6.5 + 14);
  const maxTicks = Math.max(2, Math.floor(plotWidth / minSpacingPx));
  if (count <= maxTicks) {
    return new Set(labels.map((_, i) => i));
  }

  const step = Math.ceil((count - 1) / (maxTicks - 1));
  const visible = new Set<number>([0, count - 1]);
  const minEndGap = Math.max(1, Math.ceil(step * 0.6));
  for (let i = step; i < count - 1; i += step) {
    if (count - 1 - i >= minEndGap) {
      visible.add(i);
    }
  }
  return visible;
}

export const A2UIChartComponent: React.FC<Props> = ({ component }) => {
  const chartId = useId();
  const { t } = useI18n();
  const [plotRef, vbWidth] = usePlotWidth();
  const chartType = component.chart_type ?? 'bar';
  const labels = component.labels ?? [];
  const series = useMemo(() => component.series ?? [], [component.series]);
  const unit = component.unit;
  const [hiddenSeries, setHiddenSeries] = useState<Set<number>>(() => new Set());
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const visibleSeries = useMemo(
    () =>
      series
        .map((s, originalIndex) => ({
          series: s,
          originalIndex,
          color: resolveColor(s, originalIndex),
        }))
        .filter((entry) => !hiddenSeries.has(entry.originalIndex)),
    [series, hiddenSeries]
  );

  const toggleSeries = (index: number) => {
    setHiddenSeries((prev) => {
      const next = new Set(prev);
      if (next.has(index)) {
        next.delete(index);
      } else if (series.length - next.size > 1) {
        next.add(index);
      }
      return next;
    });
  };

  if (labels.length === 0 || series.length === 0) return null;

  // ── Donut Chart ──────────────────────────────────────────────────────
  if (chartType === 'donut') {
    const primary = series[0];
    const slices = labels.map((label, i) => ({
      label,
      value: Math.max(0, Number(primary.values[i] ?? 0)),
      color: COLOR_MAP[COLOR_SEQUENCE[i % COLOR_SEQUENCE.length]],
    }));
    const total = slices.reduce((sum, s) => sum + s.value, 0) || 1;
    const radius = 56;
    const circumference = 2 * Math.PI * radius;
    let offset = 0;
    const hovered = activeIndex !== null ? slices[activeIndex] : null;

    return (
      <div className="flex flex-col gap-3 border border-neutral-200 bg-white p-3.5 dark:border-zinc-700 dark:bg-zinc-900">
        {component.title && (
          <div className="text-xs font-bold tracking-wide text-brutal-black dark:text-neutral-100">
            {component.title}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-5">
          <div className="relative h-36 w-36 shrink-0">
            <svg
              viewBox="0 0 144 144"
              className="h-full w-full -rotate-90"
              role="img"
              aria-label={component.title ?? 'Donut chart'}
            >
              <circle
                cx="72"
                cy="72"
                r={radius}
                fill="none"
                stroke="currentColor"
                strokeWidth="18"
                className="text-neutral-100 dark:text-zinc-800"
              />
              {slices.map((slice, i) => {
                const len = (slice.value / total) * circumference;
                const dashArray = `${Math.max(0, len - 1.5)} ${circumference}`;
                const dashOffset = -offset;
                offset += len;
                const dimmed = activeIndex !== null && activeIndex !== i;
                return (
                  <circle
                    key={slice.label}
                    cx="72"
                    cy="72"
                    r={radius}
                    fill="none"
                    stroke={slice.color}
                    strokeWidth={activeIndex === i ? 21 : 18}
                    strokeDasharray={dashArray}
                    strokeDashoffset={dashOffset}
                    className="cursor-pointer transition-all duration-150"
                    style={{ opacity: dimmed ? 0.35 : 1 }}
                    onMouseEnter={() => setActiveIndex(i)}
                    onMouseLeave={() => setActiveIndex(null)}
                  />
                );
              })}
            </svg>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
              <span className="max-w-[82px] truncate text-[10px] font-semibold uppercase tracking-wider text-neutral-500 dark:text-zinc-400">
                {hovered ? hovered.label : t('a2uiCommon.total')}
              </span>
              <span className="mt-0.5 text-sm font-bold text-brutal-black tabular-nums dark:text-white">
                {formatChartValue(hovered ? hovered.value : total, unit)}
              </span>
            </div>
          </div>

          <div className="flex min-w-[180px] flex-1 flex-col gap-1.5">
            {slices.map((slice, i) => {
              const pct = Math.round((slice.value / total) * 100);
              const isActive = activeIndex === i;
              return (
                <button
                  key={slice.label}
                  type="button"
                  onMouseEnter={() => setActiveIndex(i)}
                  onMouseLeave={() => setActiveIndex(null)}
                  onFocus={() => setActiveIndex(i)}
                  onBlur={() => setActiveIndex(null)}
                  className={`flex items-center justify-between gap-3 px-2 py-1 text-left text-xs transition-colors ${
                    isActive
                      ? 'bg-neutral-100 dark:bg-zinc-800'
                      : 'hover:bg-neutral-50 dark:hover:bg-zinc-800/60'
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <span
                      className="h-2.5 w-2.5 shrink-0"
                      style={{ backgroundColor: slice.color }}
                      aria-hidden="true"
                    />
                    <span className="truncate font-medium text-neutral-700 dark:text-zinc-200">
                      {slice.label}
                    </span>
                  </span>
                  <span className="shrink-0 font-mono text-[11px] text-neutral-600 tabular-nums dark:text-zinc-400">
                    {formatChartValue(slice.value, unit)}{' '}
                    <span className="text-neutral-400 dark:text-zinc-500">({pct}%)</span>
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  // ── Cartesian Charts (Bar / Line / Area) ─────────────────────────────
  const allValues = visibleSeries
    .flatMap((entry) => entry.series.values)
    .filter((v) => typeof v === 'number' && Number.isFinite(v));
  const rawMin = allValues.length > 0 ? Math.min(...allValues) : 0;
  const rawMax = allValues.length > 0 ? Math.max(...allValues) : 0;
  const ticks = niceAxisTicks(rawMin, rawMax);
  const domainMin = ticks[0];
  const domainMax = ticks[ticks.length - 1];
  const domainSpan = domainMax - domainMin;
  const vbHeight = Math.max(150, Math.min(340, component.height ?? 220));
  const padLeft = 48;
  const padRight = 14;
  const padTop = 18;
  const padBottom = 28;
  const plotW = vbWidth - padLeft - padRight;
  const plotH = vbHeight - padTop - padBottom;
  const count = labels.length;

  const yTicks = ticks.map((value) => ({
    y: padTop + plotH * (1 - (value - domainMin) / domainSpan),
    value,
  }));

  const xForIndex = (i: number): number => {
    if (chartType === 'bar') {
      const slot = plotW / count;
      return padLeft + slot * i + slot / 2;
    }
    return count === 1 ? padLeft + plotW / 2 : padLeft + (i / (count - 1)) * plotW;
  };

  const yForValue = (v: number): number => padTop + plotH - ((v - domainMin) / domainSpan) * plotH;
  const zeroBaseline = Math.min(domainMax, Math.max(domainMin, 0));
  const yZero = yForValue(zeroBaseline);
  const hasSignedDomain = domainMin < 0 && domainMax > 0;
  const visibleXIndices = pickVisibleAxisIndices(labels, plotW);
  const denseSeries = count > 20;
  const labelBars =
    chartType === 'bar' && visibleSeries.length === 1 && count <= MAX_LABELED_BARS && rawMin >= 0;

  return (
    <div className="flex flex-col gap-2.5 border border-neutral-200 bg-white p-3.5 dark:border-zinc-700 dark:bg-zinc-900">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {component.title ? (
          <div className="text-xs font-bold tracking-wide text-brutal-black dark:text-neutral-100">
            {component.title}
          </div>
        ) : (
          <span />
        )}

        {activeIndex !== null && labels[activeIndex] !== undefined ? (
          <div className="flex flex-wrap items-center gap-2 border border-neutral-200 bg-neutral-50 px-2 py-0.5 font-mono text-[11px] text-neutral-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
            <span className="font-bold">{labels[activeIndex]}</span>
            {visibleSeries.map(({ series: s, color }) => (
              <span key={s.name} className="inline-flex items-center gap-1">
                <span className="h-2 w-2" style={{ backgroundColor: color }} aria-hidden="true" />
                <span>{s.name}:</span>
                <span className="font-semibold">
                  {formatChartValue(Number(s.values[activeIndex] ?? 0), unit)}
                </span>
              </span>
            ))}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-1.5">
            {(series.length > 1 || !component.title ? series : []).map((s, idx) => {
              const hidden = hiddenSeries.has(idx);
              const color = resolveColor(s, idx);
              return (
                <button
                  key={s.name}
                  type="button"
                  aria-pressed={!hidden}
                  onClick={() => toggleSeries(idx)}
                  className={`inline-flex items-center gap-1.5 border px-2 py-0.5 text-[11px] font-medium transition-opacity ${
                    hidden
                      ? 'border-neutral-200 text-neutral-400 opacity-50 line-through dark:border-zinc-700 dark:text-zinc-500'
                      : 'border-neutral-200 bg-neutral-50 text-neutral-700 hover:border-neutral-300 dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-200'
                  }`}
                >
                  <span
                    className="h-2 w-2 shrink-0"
                    style={{ backgroundColor: color }}
                    aria-hidden="true"
                  />
                  <span>{s.name}</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div ref={plotRef} className="min-w-0">
        <svg
          viewBox={`0 0 ${vbWidth} ${vbHeight}`}
          className="w-full overflow-visible select-none"
          role="img"
          aria-label={component.title ?? `${chartType} chart`}
          onMouseLeave={() => setActiveIndex(null)}
        >
          <defs>
            {visibleSeries.map(({ originalIndex, color }) => (
              <linearGradient
                key={originalIndex}
                id={`${chartId}-grad-${originalIndex}`}
                x1="0"
                y1="0"
                x2="0"
                y2="1"
              >
                <stop offset="0%" stopColor={color} stopOpacity="0.22" />
                <stop offset="100%" stopColor={color} stopOpacity="0.01" />
              </linearGradient>
            ))}
          </defs>

          {/* Horizontal gridlines + Y labels */}
          {yTicks.map((tick, idx) => (
            <g key={idx}>
              <line
                x1={padLeft}
                y1={tick.y}
                x2={vbWidth - padRight}
                y2={tick.y}
                stroke="currentColor"
                strokeWidth="1"
                className="text-neutral-100 dark:text-zinc-800"
              />
              <text
                x={padLeft - 6}
                y={tick.y + 3}
                textAnchor="end"
                fontSize="11"
                className="fill-neutral-400 dark:fill-zinc-500 font-mono"
              >
                {formatAxisTick(tick.value)}
              </text>
            </g>
          ))}

          {/* Zero baseline for signed/negative domains */}
          {hasSignedDomain && (
            <line
              x1={padLeft}
              y1={yZero}
              x2={vbWidth - padRight}
              y2={yZero}
              stroke="currentColor"
              strokeWidth="1.2"
              className="text-neutral-300 dark:text-zinc-600"
            />
          )}

          {/* Active hover column guide */}
          {activeIndex !== null && (
            <line
              x1={xForIndex(activeIndex)}
              y1={padTop}
              x2={xForIndex(activeIndex)}
              y2={padTop + plotH}
              stroke="currentColor"
              strokeDasharray="3 3"
              strokeWidth="1"
              className="text-neutral-300 dark:text-zinc-600"
            />
          )}

          {/* Bar rendering */}
          {chartType === 'bar' &&
            labels.map((_, i) => {
              const slot = plotW / count;
              const groupW = Math.min(slot * 0.72, 64);
              const gap = visibleSeries.length > 1 ? 3 : 0;
              const barW = Math.max(
                4,
                (groupW - gap * (visibleSeries.length - 1)) / visibleSeries.length
              );
              const startX = padLeft + slot * i + (slot - groupW) / 2;
              const dimmed = activeIndex !== null && activeIndex !== i;
              return (
                <g
                  key={i}
                  style={{ opacity: dimmed ? 0.5 : 1 }}
                  className="transition-opacity duration-150"
                >
                  {visibleSeries.map(({ series: s, color }, sIdx) => {
                    const val = Number(s.values[i] ?? 0);
                    const yVal = yForValue(val);
                    const y = Math.min(yVal, yZero);
                    const h = Math.max(2, Math.abs(yVal - yZero));
                    const x = startX + sIdx * (barW + gap);
                    return (
                      <React.Fragment key={s.name}>
                        <rect x={x} y={y} width={barW} height={h} rx="1.5" fill={color} />
                        {labelBars && (
                          <text
                            x={x + barW / 2}
                            y={y - 6}
                            textAnchor="middle"
                            fontSize="12"
                            className="fill-neutral-700 font-semibold tabular-nums dark:fill-zinc-200"
                          >
                            {formatChartValue(val, unit)}
                          </text>
                        )}
                      </React.Fragment>
                    );
                  })}
                </g>
              );
            })}

          {/* Line / Area rendering */}
          {(chartType === 'line' || chartType === 'area') &&
            visibleSeries.map(({ series: s, originalIndex, color }) => {
              const pts = labels.map((_, i) => ({
                x: xForIndex(i),
                y: yForValue(Number(s.values[i] ?? 0)),
              }));
              const lineStr = pts.map((pt) => `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(' ');
              const areaStr = `${pts[0].x.toFixed(1)},${yZero.toFixed(1)} ${lineStr} ${pts[pts.length - 1].x.toFixed(1)},${yZero.toFixed(1)}`;
              return (
                <g key={s.name}>
                  {chartType === 'area' && (
                    <polygon points={areaStr} fill={`url(#${chartId}-grad-${originalIndex})`} />
                  )}
                  <polyline
                    fill="none"
                    stroke={color}
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    points={lineStr}
                  />
                  {pts.map((pt, i) => {
                    if (denseSeries && activeIndex !== i) return null;
                    return (
                      <circle
                        key={i}
                        cx={pt.x}
                        cy={pt.y}
                        r={activeIndex === i ? 4.2 : 2.5}
                        fill={color}
                        stroke="#ffffff"
                        strokeWidth={activeIndex === i ? 1.5 : 0}
                      />
                    );
                  })}
                </g>
              );
            })}

          {/* X-axis labels (thinned automatically for dense series) + full-resolution hover hit zones */}
          {labels.map((label, i) => {
            const slot = plotW / count;
            const hitX = chartType === 'bar' ? padLeft + slot * i : xForIndex(i) - slot / 2;
            const showLabel = visibleXIndices.has(i);
            const anchor =
              chartType !== 'bar' && i === 0
                ? 'start'
                : chartType !== 'bar' && i === count - 1
                  ? 'end'
                  : 'middle';
            return (
              <g key={`${label}-${i}`}>
                {showLabel && (
                  <text
                    x={xForIndex(i)}
                    y={vbHeight - 7}
                    textAnchor={anchor}
                    fontSize="12"
                    className={
                      activeIndex === i
                        ? 'fill-neutral-900 dark:fill-white font-semibold'
                        : 'fill-neutral-500 dark:fill-zinc-400'
                    }
                  >
                    {label}
                  </text>
                )}
                <rect
                  x={Math.max(padLeft, hitX)}
                  y={padTop}
                  width={Math.max(slot, 6)}
                  height={plotH + padBottom}
                  fill="transparent"
                  className="cursor-pointer"
                  onMouseEnter={() => setActiveIndex(i)}
                />
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
};
