import React from 'react';

import { CubeLoadingIndicator } from './CubeLoadingIndicator';
import { LoadingIndicator } from './chat/StatusMessages';
import './PageLoading.css';

export type PageLoadingVariant = 'settings' | 'plugins' | 'chat';

interface PageLoadingProps {
  variant: PageLoadingVariant;
  /** Shown under the cube; the chat cube brings its own. */
  label?: string;
  className?: string;
}

/**
 * Page-sized loading state: a skeleton of the page that is about to appear,
 * with the page's cube animation over it. The skeleton shows first so a quick
 * load only ever looks like the page settling in; the cube joins if it drags on.
 */
export function PageLoading({
  variant,
  label = '',
  className = '',
}: PageLoadingProps): React.ReactElement {
  const mark = <LoadingMark variant={variant} label={label} />;
  return (
    <div
      className={`page-loading page-loading-${variant} ${className}`}
      role="status"
      aria-label={label || undefined}
    >
      {variant === 'settings' && <SettingsSkeleton mark={mark} />}
      {variant === 'plugins' && <ListSkeleton rows={6} mark={mark} />}
      {variant === 'chat' && <ChatSkeleton mark={mark} />}
    </div>
  );
}

/** The page's cube at half size, sitting in the skeleton where content will start. */
function LoadingMark({
  variant,
  label,
}: {
  variant: PageLoadingVariant;
  label: string;
}): React.ReactElement {
  return (
    <div className="page-loading-mark">
      <span className={`page-loading-mark-cube page-loading-mark-${variant}`} aria-hidden="true">
        {variant === 'chat' ? (
          <LoadingIndicator bare />
        ) : (
          <CubeLoadingIndicator variant={variant === 'plugins' ? 'skills' : 'settings'} bare />
        )}
      </span>
      {label && <span className="page-loading-mark-label">{label}</span>}
    </div>
  );
}

function Bar({
  className = '',
  row = 0,
}: {
  className?: string;
  row?: number;
}): React.ReactElement {
  return (
    <span className={`skeleton-bar ${className}`} style={{ '--row': row } as React.CSSProperties} />
  );
}

function SettingsSkeleton({ mark }: { mark: React.ReactNode }): React.ReactElement {
  return (
    <div className="space-y-6">
      <div className="space-y-2 pb-2">
        <Bar className="h-6 w-44" />
        {mark}
      </div>
      {[0, 1, 2].map((section) => (
        <div
          key={section}
          className="space-y-3 border-t border-neutral-200 pt-5 dark:border-zinc-700"
        >
          <div className="flex items-start gap-3">
            <Bar className="h-9 w-9 shrink-0" row={section * 3 + 1} />
            <div className="flex-1 space-y-2 pt-0.5">
              <Bar className="h-4 w-40" row={section * 3 + 1} />
              <Bar className="h-3 w-64 max-w-full" row={section * 3 + 2} />
            </div>
          </div>
          <Bar className="h-10 w-full" row={section * 3 + 3} />
        </div>
      ))}
    </div>
  );
}

/** Rows shaped like the plugin and connection lists: icon, name, meta line, switch. */
export function ListSkeleton({
  rows,
  mark,
}: {
  rows: number;
  mark?: React.ReactNode;
}): React.ReactElement {
  return (
    <div className="divide-y divide-neutral-200 dark:divide-zinc-800">
      {mark && <div className="px-3 pb-2">{mark}</div>}
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="flex items-center gap-4 px-3 py-4">
          <Bar className="h-10 w-10 shrink-0" row={row} />
          <div className="min-w-0 flex-1 space-y-2">
            <Bar className="h-3.5 w-36 max-w-full" row={row} />
            <Bar className="h-2.5 w-56 max-w-full" row={row} />
          </div>
          <Bar className="h-5 w-9 shrink-0" row={row} />
        </div>
      ))}
    </div>
  );
}

function ChatSkeleton({ mark }: { mark: React.ReactNode }): React.ReactElement {
  // Repeated so the skeleton fills a tall chat column; the overlay clips the rest.
  // The cube leads the first reply, where the conversation will pick up.
  return (
    <div className="mx-auto w-full max-w-4xl space-y-8 px-4 pt-6 md:px-6">
      {[0, 1, 2].map((turn) => (
        <React.Fragment key={turn}>
          <div className="flex justify-end">
            <Bar className={`h-10 max-w-[70%] ${turn % 2 ? 'w-72' : 'w-56'}`} row={turn * 6} />
          </div>
          <div className="space-y-2.5">
            {turn === 0 && mark}
            <Bar className="h-3 w-[88%]" row={turn * 6 + 1} />
            <Bar className="h-3 w-[94%]" row={turn * 6 + 2} />
            <Bar className="h-3 w-[72%]" row={turn * 6 + 3} />
            {turn % 2 === 0 && <Bar className="mt-3 h-9 w-[60%]" row={turn * 6 + 4} />}
          </div>
        </React.Fragment>
      ))}
    </div>
  );
}
