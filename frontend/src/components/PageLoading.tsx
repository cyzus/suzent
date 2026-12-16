import React from 'react';

import './PageLoading.css';

export type PageLoadingVariant = 'settings' | 'plugins' | 'chat';

interface PageLoadingProps {
  variant: PageLoadingVariant;
  /** Read out by screen readers; the skeleton itself says "loading" visually. */
  label?: string;
  className?: string;
}

/**
 * Page-sized loading state: a skeleton of the page that is about to appear.
 * Each page's cube animation is taken apart into the skeleton's own blocks:
 * settings tiles shuffle like the slab stack, plugin icons roll down the list
 * like the conveyor, and the first chat reply slides like the cube puzzle.
 */
export function PageLoading({
  variant,
  label = '',
  className = '',
}: PageLoadingProps): React.ReactElement {
  return (
    <div
      className={`page-loading page-loading-${variant} ${className}`}
      role="status"
      aria-label={label || undefined}
    >
      {variant === 'settings' && <SettingsSkeleton />}
      {variant === 'plugins' && <ListSkeleton rows={6} rolling />}
      {variant === 'chat' && <ChatSkeleton />}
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

function SettingsSkeleton(): React.ReactElement {
  return (
    <div className="space-y-6" aria-hidden="true">
      <div className="space-y-2.5 pb-2">
        <Bar className="h-6 w-44" />
        <Bar className="h-3 w-80 max-w-full" />
      </div>
      <div className="relative">
        {[0, 1, 2].map((section) => (
          <div key={section} className="skeleton-settings-section">
            <div className="flex items-start gap-3">
              <span className="skeleton-tile-slot" />
              <div className="flex-1 space-y-2 pt-0.5">
                <Bar className="h-4 w-40" row={section * 3 + 1} />
                <Bar className="h-3 w-64 max-w-full" row={section * 3 + 2} />
              </div>
            </div>
            <Bar className="h-10 w-full" row={section * 3 + 3} />
          </div>
        ))}
        {/* The slab stack, laid flat: each tile lifts out, passes over the others
            to the bottom section, and climbs back up as the next one leaves. */}
        <div className="skeleton-pieces">
          {[0, 1, 2].map((index) => (
            <span
              key={index}
              className={`skeleton-piece skeleton-shuffle-tile${index === 1 ? ' skeleton-piece-accent' : ''}`}
              style={{ '--index': index } as React.CSSProperties}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

/**
 * Rows shaped like the plugin and connection lists: icon, name, meta line, switch.
 * The rolling cubes are timed for six rows.
 */
export function ListSkeleton({
  rows,
  rolling = false,
}: {
  rows: number;
  /** Conveyor cubes roll down the icon column, one row per step. */
  rolling?: boolean;
}): React.ReactElement {
  return (
    <div
      className="skeleton-list relative divide-y divide-neutral-200 dark:divide-zinc-800"
      style={{ '--rows': rows } as React.CSSProperties}
      aria-hidden="true"
    >
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="skeleton-list-row flex items-center gap-4 px-3">
          <span className="skeleton-tile-slot skeleton-tile-slot-lg" />
          <div className="min-w-0 flex-1 space-y-2">
            <Bar className="h-3.5 w-36 max-w-full" row={row} />
            <Bar className="h-2.5 w-56 max-w-full" row={row} />
          </div>
          <Bar className="h-5 w-9 shrink-0" row={row} />
        </div>
      ))}
      {rolling && (
        <div className="skeleton-pieces">
          {[0, 1, 2].map((index) => (
            <span
              key={index}
              className={`skeleton-piece skeleton-roll-cube${index === 2 ? ' skeleton-piece-accent' : ''}`}
              style={{ '--index': index } as React.CSSProperties}
            />
          ))}
        </div>
      )}
    </div>
  );
}

const PUZZLE_COLS = 5;
const PUZZLE_ROWS = 3;
const PUZZLE_SLOTS = PUZZLE_COLS * PUZZLE_ROWS;
const PUZZLE_ACCENT = 7;

function puzzleNeighbors(slot: number): number[] {
  const row = Math.floor(slot / PUZZLE_COLS);
  const col = slot % PUZZLE_COLS;
  const out: number[] = [];
  if (row > 0) out.push(slot - PUZZLE_COLS);
  if (row < PUZZLE_ROWS - 1) out.push(slot + PUZZLE_COLS);
  if (col > 0) out.push(slot - 1);
  if (col < PUZZLE_COLS - 1) out.push(slot + 1);
  return out;
}

function motionReduced(): boolean {
  return (
    document.documentElement.dataset.motion === 'reduced' ||
    !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  );
}

/**
 * The first reply's text lines, cut into word blocks with one gap, sliding the
 * way the chat cube's parts do.
 */
function SlidingReply(): React.ReactElement {
  const [slots, setSlots] = React.useState<number[]>(() =>
    Array.from({ length: PUZZLE_SLOTS - 1 }, (_, i) => i)
  );
  const gapRef = React.useRef({ current: PUZZLE_SLOTS - 1, prev: -1 });

  React.useEffect(() => {
    const timer = window.setInterval(() => {
      if (motionReduced()) return;
      const { current: gap, prev } = gapRef.current;
      const candidates = puzzleNeighbors(gap).filter((n) => n !== prev);
      const picked = candidates[Math.floor(Math.random() * candidates.length)];
      gapRef.current = { current: picked, prev: gap };
      setSlots((previous) => previous.map((s) => (s === picked ? gap : s)));
    }, 420);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="skeleton-puzzle">
      {slots.map((slot, index) => (
        <span
          key={index}
          className={`skeleton-puzzle-piece ${index === PUZZLE_ACCENT ? 'skeleton-piece skeleton-piece-accent' : 'skeleton-bar'}`}
          style={
            {
              '--col': slot % PUZZLE_COLS,
              '--line': Math.floor(slot / PUZZLE_COLS),
              '--row': index,
            } as React.CSSProperties
          }
        />
      ))}
    </div>
  );
}

function ChatSkeleton(): React.ReactElement {
  // Repeated so the skeleton fills a tall chat column; the overlay clips the rest.
  return (
    <div className="mx-auto w-full max-w-4xl space-y-8 px-4 pt-6 md:px-6" aria-hidden="true">
      {[0, 1, 2].map((turn) => (
        <React.Fragment key={turn}>
          <div className="flex justify-end">
            <Bar className={`h-10 max-w-[70%] ${turn % 2 ? 'w-72' : 'w-56'}`} row={turn * 6} />
          </div>
          {turn === 0 ? (
            <SlidingReply />
          ) : (
            <div className="space-y-2.5">
              <Bar className="h-3 w-[88%]" row={turn * 6 + 1} />
              <Bar className="h-3 w-[94%]" row={turn * 6 + 2} />
              <Bar className="h-3 w-[72%]" row={turn * 6 + 3} />
              {turn % 2 === 0 && <Bar className="mt-3 h-9 w-[60%]" row={turn * 6 + 4} />}
            </div>
          )}
        </React.Fragment>
      ))}
    </div>
  );
}
