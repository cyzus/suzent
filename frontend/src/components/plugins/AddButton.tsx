import React from 'react';
import { CheckIcon, PlusIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { BrutalButton } from '../BrutalButton';

interface AddButtonProps {
  /** What gets added, for screen readers once the label hides on narrow screens. */
  name: string;
  added: boolean;
  busy?: boolean;
  onClick: () => void;
}

/** The one add action every Browse list uses, whatever kind of thing it adds. */
export function AddButton({
  name,
  added,
  busy = false,
  onClick,
}: AddButtonProps): React.ReactElement {
  const { t } = useI18n();
  if (added) {
    return (
      <span className="flex shrink-0 items-center gap-1 font-mono text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
        <CheckIcon className="h-3.5 w-3.5 stroke-[2.5]" aria-hidden="true" />
        <span className="sr-only sm:not-sr-only">{t('pluginsView.browse.installed')}</span>
      </span>
    );
  }
  return (
    <BrutalButton
      size="xs"
      surface="flat"
      disabled={busy}
      onClick={onClick}
      aria-label={t('pluginsView.browse.installNamed', { name })}
      className="shrink-0"
    >
      <PlusIcon className="h-3.5 w-3.5 stroke-[2.5]" aria-hidden="true" />
      <span className="hidden sm:inline">
        {busy ? t('pluginsView.browse.installing') : t('pluginsView.browse.install')}
      </span>
    </BrutalButton>
  );
}
