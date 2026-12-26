import React, { useId } from 'react';
import type { A2UIMetric } from '../../../types/a2ui';

interface Props {
  component: A2UIMetric;
}

const TREND_STYLES: Record<
  'up' | 'down' | 'neutral',
  { pill: string; stroke: string; arrow: string }
> = {
  up: {
    pill: 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800/70',
    stroke: '#10b981',
    arrow: '↗',
  },
  down: {
    pill: 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950/60 dark:text-rose-300 dark:border-rose-800/70',
    stroke: '#f43f5e',
    arrow: '↘',
  },
  neutral: {
    pill: 'bg-neutral-100 text-neutral-600 border-neutral-200 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700',
    stroke: '#71717a',
    arrow: '→',
  },
};

export const A2UIMetricComponent: React.FC<Props> = ({ component }) => {
  const gradId = useId();
  const trend = component.trend ?? 'neutral';
  const style = TREND_STYLES[trend] ?? TREND_STYLES.neutral;
  const spark = (component.sparkline ?? []).filter(
    (n) => typeof n === 'number' && Number.isFinite(n)
  );

  let sparkPolyline = '';
  let sparkArea = '';
  let lastPoint: { x: number; y: number } | null = null;
  if (spark.length >= 2) {
    const min = Math.min(...spark);
    const max = Math.max(...spark);
    const span = max - min || 1;
    const width = 76;
    const height = 26;
    const padY = 4;
    const coords = spark.map((v, idx) => {
      const x = (idx / (spark.length - 1)) * width;
      const y = height - padY - ((v - min) / span) * (height - padY * 2);
      return { x: Number(x.toFixed(1)), y: Number(y.toFixed(1)) };
    });
    sparkPolyline = coords.map((pt) => `${pt.x},${pt.y}`).join(' ');
    sparkArea = `0,${height} ${sparkPolyline} ${width},${height}`;
    lastPoint = coords[coords.length - 1];
  }

  return (
    <div className="flex h-full min-w-0 flex-col justify-between gap-2 border border-neutral-200 bg-white px-3.5 py-3 dark:border-zinc-700 dark:bg-zinc-900">
      <div className="flex min-w-0 items-center justify-between gap-2">
        <span className="truncate text-[11px] font-semibold uppercase tracking-wider text-neutral-500 dark:text-zinc-400">
          {component.label}
        </span>
        {component.delta && (
          <span
            className={`inline-flex shrink-0 items-center gap-0.5 border px-1.5 py-0.5 font-mono text-[11px] font-semibold leading-none ${style.pill}`}
          >
            <span aria-hidden="true">{style.arrow}</span>
            <span>{component.delta}</span>
          </span>
        )}
      </div>

      <div className="flex min-w-0 flex-wrap items-end justify-between gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <div className="text-xl font-bold leading-tight tracking-tight text-brutal-black tabular-nums wrap-break-word sm:text-2xl dark:text-white">
            {component.value}
          </div>
          {component.caption && (
            <p className="mb-0! mt-1! text-xs leading-snug text-neutral-500 wrap-break-word dark:text-zinc-400">
              {component.caption}
            </p>
          )}
        </div>

        {sparkPolyline && (
          <svg
            viewBox="0 0 76 26"
            className="h-[26px] w-[76px] shrink-0 overflow-visible"
            aria-hidden="true"
          >
            <defs>
              <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={style.stroke} stopOpacity="0.24" />
                <stop offset="100%" stopColor={style.stroke} stopOpacity="0" />
              </linearGradient>
            </defs>
            <polygon points={sparkArea} fill={`url(#${gradId})`} />
            <polyline
              fill="none"
              stroke={style.stroke}
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={sparkPolyline}
            />
            {lastPoint && <circle cx={lastPoint.x} cy={lastPoint.y} r="2.2" fill={style.stroke} />}
          </svg>
        )}
      </div>
    </div>
  );
};
