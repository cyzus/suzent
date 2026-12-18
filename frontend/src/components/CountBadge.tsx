import type { ReactElement } from 'react';

type CountBadgeSize = 'sm' | 'xs';
type CountBadgeTone = 'ink' | 'inverted';

interface CountBadgeProps {
  count: number;
  /** `xs` fits a corner of a 16px icon; `sm` sits beside a line of text. */
  size?: CountBadgeSize;
  /**
   * `ink` is the universal notification count tile (black in light mode, light ink in dark mode);
   * `inverted` sits on an ink-filled active surface so the tile stays visible.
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
  inverted: 'bg-white text-neutral-900 dark:bg-neutral-900 dark:text-white',
};

function formatBadgeCount(count: number): string {
  return count > 99 ? '99+' : String(count);
}

/** The one notification count style: a small rounded ink tile, inverted in dark mode. */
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

interface UnreadDotProps {
  className?: string;
  'aria-label'?: string;
  'aria-hidden'?: boolean;
  title?: string;
}

/** The one unread mark: a small rounded ink square, inverted in dark mode. */
export function UnreadDot({ className = '', title, ...aria }: UnreadDotProps): ReactElement {
  return (
    <span
      {...aria}
      title={title}
      className={`inline-block h-2 w-2 shrink-0 rounded-[2px] bg-neutral-900 dark:bg-neutral-100 ${className}`}
    />
  );
}
