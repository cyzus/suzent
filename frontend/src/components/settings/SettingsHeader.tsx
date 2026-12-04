import React from 'react';

import { useI18n } from '../../i18n';
import { shownComputer } from '../../lib/api';

interface SettingsHeaderProps {
  title: string;
  subtitle?: string;
  /** Optional controls rendered on the right side of the header (e.g. a sync button). */
  actions?: React.ReactNode;
  /** Settings the app keeps on this computer even while another is shown. */
  localOnly?: boolean;
}

/** Marks settings that stay on this computer while another one is shown. */
export function LocalOnlyBadge(): React.ReactElement | null {
  const { t } = useI18n();
  if (!shownComputer()) return null;
  return (
    <span className="inline-flex items-center border-2 border-brutal-black bg-white px-1.5 py-0.5 align-middle font-sans text-[10px] font-bold normal-case tracking-normal text-brutal-black dark:border-zinc-500 dark:bg-zinc-800 dark:text-white">
      {t('account.localOnly')}
    </span>
  );
}

/**
 * Shared title and optional decision-relevant context for settings tabs.
 */
export function SettingsHeader({
  title,
  subtitle,
  actions,
  localOnly = false,
}: SettingsHeaderProps): React.ReactElement {
  return (
    <header className="relative flex flex-col gap-3 pb-2 text-brutal-black dark:text-white sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <h2 className="flex flex-wrap items-center gap-2 font-brutal text-xl uppercase leading-none tracking-tight sm:text-2xl">
          {title}
          {localOnly && <LocalOnlyBadge />}
        </h2>
        {subtitle && (
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-neutral-600 dark:text-neutral-400">
            {subtitle}
          </p>
        )}
      </div>
      {actions && (
        <div className="flex flex-wrap items-center gap-2 sm:shrink-0 sm:justify-end">
          {actions}
        </div>
      )}
    </header>
  );
}
