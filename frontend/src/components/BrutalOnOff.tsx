import React from 'react';

import { useI18n } from '../i18n';

interface BrutalOnOffProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  /** 'md' for card headers (default), 'sm' for dense list rows. */
  size?: 'sm' | 'md';
  disabled?: boolean;
  className?: string;
  'aria-label'?: string;
}

/**
 * Calm brutalist switch: sharp 0px corners, 1px border, clean sliding square
 * knob and current state label on the opposite side.
 */
export function BrutalOnOff({
  checked,
  onChange,
  size = 'md',
  disabled = false,
  className = '',
  'aria-label': ariaLabel,
}: BrutalOnOffProps): React.ReactElement {
  const { t } = useI18n();
  const sm = size === 'sm';

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      onClick={() => onChange(!checked)}
      disabled={disabled}
      className={`relative shrink-0 border shadow-none transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${sm ? 'w-11 h-5' : 'w-14 h-6'} ${
        checked
          ? 'border-neutral-800 bg-neutral-900 hover:bg-neutral-800 dark:border-zinc-300 dark:bg-zinc-200 dark:hover:bg-white'
          : 'border-neutral-300 bg-neutral-100 hover:border-neutral-400 hover:bg-neutral-200/70 dark:border-zinc-600 dark:bg-zinc-800 dark:hover:border-zinc-500 dark:hover:bg-zinc-700'
      } ${className}`}
    >
      {/* State label, opposite the knob */}
      <span
        className={`absolute inset-y-0 flex items-center uppercase ${sm ? 'text-[8px]' : 'text-[10px]'} ${
          checked
            ? `font-semibold text-white dark:text-zinc-900 ${sm ? 'left-1.5' : 'left-2'}`
            : `font-medium text-neutral-500 dark:text-neutral-400 ${sm ? 'right-1.5' : 'right-2'}`
        }`}
      >
        {checked ? t('common.on') : t('common.off')}
      </span>
      {/* Sliding square knob */}
      <span
        className={`absolute top-1/2 -translate-y-1/2 transition-transform duration-150 ${
          sm ? 'left-0.5 w-3.5 h-3.5' : 'left-[3px] w-4 h-4'
        } ${
          checked
            ? `${sm ? 'translate-x-6' : 'translate-x-8'} bg-white shadow-xs dark:bg-zinc-900`
            : 'translate-x-0 border border-neutral-300 bg-white shadow-xs dark:border-zinc-500 dark:bg-zinc-400'
        }`}
      />
    </button>
  );
}
