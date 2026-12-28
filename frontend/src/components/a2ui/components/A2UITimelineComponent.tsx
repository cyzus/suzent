import React from 'react';
import type { A2UITimeline } from '../../../types/a2ui';

interface Props {
  component: A2UITimeline;
}

const NODE_STYLES: Record<
  'done' | 'active' | 'pending' | 'error',
  { dot: string; badge?: string }
> = {
  done: {
    dot: 'border-emerald-600 bg-emerald-600 text-white dark:border-emerald-400 dark:bg-emerald-400 dark:text-zinc-950',
  },
  active: {
    dot: 'border-sky-600 bg-white ring-4 ring-sky-100 dark:border-sky-400 dark:bg-zinc-900 dark:ring-sky-950/70',
  },
  pending: {
    dot: 'border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-900',
  },
  error: {
    dot: 'border-rose-600 bg-rose-600 text-white dark:border-rose-400 dark:bg-rose-400 dark:text-zinc-950',
  },
};

export const A2UITimelineComponent: React.FC<Props> = ({ component }) => {
  const events = component.events ?? [];
  if (events.length === 0) return null;

  return (
    <ol className="flex flex-col">
      {events.map((item, idx) => {
        const status = item.status ?? 'done';
        const style = NODE_STYLES[status] ?? NODE_STYLES.done;
        const isLast = idx === events.length - 1;
        return (
          <li key={idx} className="relative flex gap-3 pb-4 last:pb-0">
            {!isLast && (
              <span
                aria-hidden="true"
                className="absolute left-[7px] top-4 bottom-0 w-px bg-neutral-200 dark:bg-zinc-700"
              />
            )}
            <span
              aria-hidden="true"
              className={`relative z-10 mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-[1.5px] ${style.dot}`}
            >
              {status === 'done' && (
                <svg
                  className="h-2.5 w-2.5"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                >
                  <path
                    d="M3.5 8.5 6.5 11.5 12.5 4.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              )}
              {status === 'active' && (
                <span className="h-1.5 w-1.5 rounded-full bg-sky-600 dark:bg-sky-400" />
              )}
              {status === 'error' && (
                <svg
                  className="h-2.5 w-2.5"
                  viewBox="0 0 16 16"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                >
                  <path d="M4.5 4.5 11.5 11.5M11.5 4.5 4.5 11.5" strokeLinecap="round" />
                </svg>
              )}
            </span>

            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
                <span
                  className={`text-[13px] font-semibold leading-snug ${
                    status === 'pending'
                      ? 'text-neutral-500 dark:text-zinc-400'
                      : 'text-brutal-black dark:text-neutral-100'
                  }`}
                >
                  {item.title}
                </span>
                {item.time && (
                  <span className="shrink-0 font-mono text-[11px] text-neutral-400 dark:text-zinc-500">
                    {item.time}
                  </span>
                )}
              </div>
              {item.description && (
                <p className="mb-0! mt-0.5! text-xs leading-relaxed text-neutral-600 dark:text-zinc-400">
                  {item.description}
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
};
