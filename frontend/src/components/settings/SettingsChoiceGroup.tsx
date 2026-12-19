import React from 'react';
import { CheckIcon } from '@heroicons/react/24/outline';

interface SettingsChoice<T extends string> {
  value: T;
  label: string;
  preview?: React.ReactNode;
}

interface SettingsChoiceGroupProps<T extends string> {
  label: string;
  value: T;
  options: readonly SettingsChoice<T>[];
  onChange: (value: T) => void;
}

export function SettingsChoiceGroup<T extends string>({
  label,
  value,
  options,
  onChange,
}: SettingsChoiceGroupProps<T>): React.ReactElement {
  return (
    <div className="flex flex-wrap gap-3" role="group" aria-label={label}>
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={selected}
            onClick={() => onChange(option.value)}
            className={`overflow-hidden border text-sm font-semibold transition-colors shadow-none focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-500 dark:focus-visible:outline-zinc-300 ${selected ? 'border-neutral-900 bg-neutral-900 text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900' : 'border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800'}`}
          >
            {option.preview && (
              <div
                className="h-24 w-36 border-b border-neutral-200 dark:border-zinc-700"
                aria-hidden="true"
              >
                {option.preview}
              </div>
            )}
            <span className="flex items-center justify-center gap-1.5 px-3.5 py-2">
              {selected && <CheckIcon className="h-4 w-4 shrink-0 stroke-2" aria-hidden="true" />}
              {option.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}
