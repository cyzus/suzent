import React from 'react';

export type RegentState = 'idle' | 'working' | 'waiting';

interface RegentMarkProps {
  /** Head size in px; the circlet rises above it, so a slot keeps the plain robot's size. */
  size: number;
  state?: RegentState;
  className?: string;
}

const BODY_TOP = 9.6;
const VIEW_HEIGHT = 33.6;

/**
 * Regent's flat mark: the Suzent head wearing a circlet that floats just above
 * it. Uses solid adaptive ink (black on light, crisp light-ink on dark, matching
 * mobile RegentViews) so small sizes stay razor-sharp without a muddy rim stroke.
 */
export function RegentMark({
  size,
  state = 'idle',
  className = '',
}: RegentMarkProps): React.ReactElement {
  const unit = size / 24;
  return (
    <svg
      className={`regent-mark block shrink-0 overflow-visible ${className}`}
      data-regent-state={state}
      width={size}
      height={VIEW_HEIGHT * unit}
      viewBox={`0 0 24 ${VIEW_HEIGHT}`}
      style={{ marginTop: -BODY_TOP * unit }}
      aria-hidden="true"
    >
      <g className="regent-mark-circlet regent-circlet">
        <path d="M3 3.6 Q12 0 21 3.6 L21 6.6 Q12 10.2 3 6.6 Z" fill="var(--regent-ink, #0a0a0a)" />
        <rect
          className="regent-gem"
          x="10.3"
          y="5.3"
          width="3.4"
          height="3.4"
          rx=".8"
          transform="rotate(45 12 7)"
          fill="var(--regent-face, #fff)"
        />
      </g>
      <g className="regent-mark-head">
        <rect x="0" y={BODY_TOP} width="24" height="24" rx="4" fill="var(--regent-ink, #0a0a0a)" />
        <g className="regent-eyes">
          <rect x="5" y="17.6" width="5" height="5" rx="1.5" fill="var(--regent-face, #fff)" />
          <rect x="14" y="17.6" width="5" height="5" rx="1.5" fill="var(--regent-face, #fff)" />
        </g>
      </g>
    </svg>
  );
}
