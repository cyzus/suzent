import React from 'react';

interface NoteLineProps extends React.HTMLAttributes<HTMLDivElement> {
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  /** Trails the text, such as a time. */
  aside?: React.ReactNode;
}

/**
 * Something the app itself says in the conversation: a notice, a retry, a
 * pause. Same size, icon slot and left edge as the event lines, but its text
 * wraps instead of being cut.
 */
export function NoteLine({
  icon: Icon,
  aside,
  className = '',
  children,
  ...rest
}: NoteLineProps): React.ReactElement {
  return (
    <div
      {...rest}
      className={`flex w-full min-w-0 items-start gap-2 text-[12px] leading-5 text-neutral-500 dark:text-zinc-400 ${className}`}
    >
      <Icon className="mt-[3px] h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 wrap-break-word">{children}</div>
      {aside}
    </div>
  );
}
