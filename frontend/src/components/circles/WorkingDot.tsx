import React from 'react';

/** A small pulsing ink dot: an agent is at work. */
export function WorkingDot(): React.ReactElement {
  return (
    <span aria-hidden="true" className="relative flex h-1.5 w-1.5 shrink-0">
      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-zinc-900 opacity-50 dark:bg-zinc-100" />
      <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-zinc-900 dark:bg-zinc-100" />
    </span>
  );
}
