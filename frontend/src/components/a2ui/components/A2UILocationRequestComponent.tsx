import React from 'react';
import { useI18n } from '../../../i18n';
import type { A2UILocationRequest } from '../../../types/a2ui';
import { BrutalButton } from '../../BrutalButton';

interface Props {
  component: A2UILocationRequest;
  onAction: (action: string, context: Record<string, unknown>) => void;
}

/** The phone answers this one; the desktop can only end the wait. */
export const A2UILocationRequestComponent: React.FC<Props> = ({ component, onAction }) => {
  const { t } = useI18n();
  return (
    <div className="flex flex-col gap-3 border border-neutral-300 bg-white p-3 dark:border-zinc-700 dark:bg-zinc-900">
      <div className="flex flex-col gap-1 text-sm">
        <span className="font-bold text-brutal-black dark:text-neutral-100">
          {t('a2uiSurface.locationTitle')}
        </span>
        {component.reason && (
          <span className="text-neutral-700 dark:text-neutral-300">{component.reason}</span>
        )}
        <span className="text-xs text-neutral-500 dark:text-neutral-400">
          {t('a2uiSurface.locationOnPhone')}
        </span>
      </div>
      <div>
        <BrutalButton size="sm" onClick={() => onAction('location', { status: 'declined' })}>
          {t('a2uiSurface.locationDecline')}
        </BrutalButton>
      </div>
    </div>
  );
};
