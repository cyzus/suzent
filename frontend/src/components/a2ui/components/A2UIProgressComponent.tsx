import React from 'react';
import type { A2UIProgress } from '../../../types/a2ui';

interface Props {
  component: A2UIProgress;
}

export const A2UIProgressComponent: React.FC<Props> = ({ component }) => {
  const clamped = Math.min(100, Math.max(0, component.value));
  return (
    <div className="flex flex-col gap-1.5">
      {component.label && (
        <div className="flex items-center justify-between text-xs font-medium text-neutral-700 dark:text-neutral-200">
          <span>{component.label}</span>
          <span className="font-mono font-semibold text-brutal-black tabular-nums dark:text-white">
            {clamped.toFixed(0)}%
          </span>
        </div>
      )}
      <div className="h-2 overflow-hidden border border-neutral-200 bg-neutral-100 dark:border-zinc-700 dark:bg-zinc-800">
        <div
          className="h-full bg-neutral-900 transition-all duration-300 dark:bg-neutral-100"
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
};
