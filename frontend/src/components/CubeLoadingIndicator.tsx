import React from 'react';
import './CubeLoadingIndicator.css';

interface CubeLoadingIndicatorProps {
  variant: 'settings' | 'skills';
  label?: string;
  /** Only the cube, for a page skeleton that places and labels it itself. */
  bare?: boolean;
}

const FACE_ROTATIONS = [
  '',
  'rotateY(180deg)',
  'rotateY(90deg)',
  'rotateY(-90deg)',
  'rotateX(90deg)',
  'rotateX(-90deg)',
];

export function CubeLoadingIndicator({
  variant,
  label = '',
  bare = false,
}: CubeLoadingIndicatorProps): React.ReactElement {
  const count = variant === 'settings' ? 3 : 4;
  const scene = (
    <div className={`cube-loading cube-loading-${variant}`} aria-hidden="true">
      <div className="cube-loading-rig">
        {Array.from({ length: count }, (_, index) => (
          <div
            className="cube-loading-unit"
            key={index}
            style={{ '--index': index } as React.CSSProperties}
          >
            <div className="cube-loading-solid">
              {FACE_ROTATIONS.map((rotation) => (
                <span
                  key={rotation}
                  style={{ transform: `${rotation} translateZ(calc(var(--edge) / 2))` }}
                />
              ))}
            </div>
          </div>
        ))}
        {variant === 'skills' && <div className="cube-loading-belt" />}
      </div>
    </div>
  );
  if (bare) return scene;
  return (
    <div
      className="flex h-full w-full flex-col items-center justify-center gap-6 p-8"
      role="status"
    >
      {scene}
      <span className="text-xs font-medium tracking-wide text-neutral-500 dark:text-neutral-400">
        {label}
      </span>
    </div>
  );
}
