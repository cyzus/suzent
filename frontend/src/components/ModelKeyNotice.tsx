import React, { useState } from 'react';
import { XMarkIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../i18n';
import { BrutalButton, BrutalIconButton } from './BrutalButton';
import type { SettingsCategory } from './settings/SettingsNavigation';
import type { ModelFallback } from '../types/api';

export interface ModelKeyNoticeCardProps {
  fallback: ModelFallback;
  onDismiss: () => void;
  onOpenSettings: (category: SettingsCategory) => void;
}

/** Settings synced from another computer chose a model this one has no key for. */
export function ModelKeyNoticeCard({
  fallback,
  onDismiss,
  onOpenSettings,
}: ModelKeyNoticeCardProps): React.ReactElement {
  const { t } = useI18n();
  return (
    <section
      role="status"
      aria-label={t('modelKeyNotice.title', { provider: fallback.provider })}
      className="shrink-0 border-b-2 border-brutal-black bg-neutral-100/90 px-4 py-3 text-brutal-black dark:border-zinc-700 dark:bg-zinc-800/95 dark:text-white md:px-6"
    >
      <div className="mx-auto flex max-w-4xl items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-2">
          <h2 className="text-sm font-bold leading-snug">
            {t('modelKeyNotice.title', { provider: fallback.provider })}
          </h2>
          <p className="text-xs leading-relaxed text-neutral-700 dark:text-zinc-300">
            {t('modelKeyNotice.body', { using: fallback.using })}
          </p>
          <BrutalButton
            type="button"
            size="xs"
            surface="flat"
            variant="dark"
            onClick={() => onOpenSettings('providers')}
          >
            {t('modelKeyNotice.addKey')}
          </BrutalButton>
        </div>
        <BrutalIconButton
          type="button"
          label={t('modelKeyNotice.close')}
          onClick={onDismiss}
          className="-mr-1 -mt-1 shrink-0 text-neutral-600 dark:text-zinc-300"
        >
          <XMarkIcon className="h-4 w-4 stroke-2" aria-hidden="true" />
        </BrutalIconButton>
      </div>
    </section>
  );
}

export function ModelKeyNotice({
  fallback,
  onOpenSettings,
}: {
  fallback?: ModelFallback | null;
  onOpenSettings: (category: SettingsCategory) => void;
}): React.ReactElement | null {
  const [dismissed, setDismissed] = useState<string | null>(null);
  if (!fallback || dismissed === fallback.wanted) return null;
  return (
    <ModelKeyNoticeCard
      fallback={fallback}
      onDismiss={() => setDismissed(fallback.wanted)}
      onOpenSettings={onOpenSettings}
    />
  );
}
