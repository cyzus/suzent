import type { ReactElement } from 'react';

type CountBadgeSize = 'sm' | 'xs';
type CountBadgeTone = 'ink' | 'attention' | 'inverted';

interface CountBadgeProps {
  count: number;
  /** `xs` fits a corner of a 16px icon; `sm` sits beside a line of text. */
  size?: CountBadgeSize;
  /**
   * `ink` for something new; `attention` (yellow) only when something waits on the user;
   * `inverted` on a dark (selected) surface in light mode, where the ink tile would vanish.
   */
  tone?: CountBadgeTone;
  className?: string;
  'aria-label'?: string;
  'aria-hidden'?: boolean;
  title?: string;
}

const SIZE_CLASS: Record<CountBadgeSize, string> = {
  sm: 'h-4 min-w-4 px-1 text-[9px]',
  xs: 'h-3.5 min-w-3.5 px-[3px] text-[8.5px]',
};

const TONE_CLASS: Record<CountBadgeTone, string> = {
  ink: 'bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-900',
  attention: 'bg-brutal-yellow text-brutal-black',
  inverted: 'bg-white text-neutral-900 dark:bg-neutral-900 dark:text-white',
};

function formatBadgeCount(count: number): string {
  return count > 99 ? '99+' : String(count);
}

/** The one notification count style: a small rounded tile, inverted in dark mode. */
export function CountBadge({
  count,
  size = 'sm',
  tone = 'ink',
  className = '',
  title,
  ...aria
}: CountBadgeProps): ReactElement {
  return (
    <span
      {...aria}
      title={title}
      className={`inline-flex shrink-0 items-center justify-center rounded-[3px] font-extrabold leading-none tabular-nums ${SIZE_CLASS[size]} ${TONE_CLASS[tone]} ${className}`}
    >
      {formatBadgeCount(count)}
    </span>
  );
}
