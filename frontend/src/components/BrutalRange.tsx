import React, { useId } from 'react';

interface BrutalRangeProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  valueText: string;
  onChange: (value: number) => void;
  disabled?: boolean;
}

/**
 * Calm brutalist range slider: sharp 0px corners, thin monochrome ink track,
 * crisp 1px-bordered square thumb with subtle elevation and no hard offset shadow.
 */
export function BrutalRange({
  label,
  value,
  min,
  max,
  step,
  valueText,
  onChange,
  disabled = false,
}: BrutalRangeProps): React.ReactElement {
  const id = useId();
  const ratio = max > min ? Math.min(1, Math.max(0, (value - min) / (max - min))) : 0;
  const progress = ratio * 100;

  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-sm font-medium text-neutral-900 dark:text-neutral-100">
          {label}
        </label>
        <output
          htmlFor={id}
          className="font-mono text-xs font-medium tabular-nums text-neutral-500 dark:text-neutral-400"
        >
          {valueText}
        </output>
      </div>
      <input
        id={id}
        type="range"
        className="brutal-range"
        style={
          {
            '--range-progress': `${progress}%`,
            '--range-ratio': `${ratio}`,
          } as React.CSSProperties
        }
        min={min}
        max={max}
        step={step}
        value={value}
        aria-valuetext={valueText}
        disabled={disabled}
        onChange={(event) => onChange(Number(event.target.value))}
      />
    </div>
  );
}
