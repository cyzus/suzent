import React, { useEffect, useState } from 'react';
import { ExclamationTriangleIcon, XMarkIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../i18n';
import { dismissMigrationNotice, getMigrationNotice, type MigrationNotice } from '../lib/desktop';
import { BrutalButton, BrutalIconButton } from './BrutalButton';
import { CopyButton } from './settings/CopyButton';
import type { SettingsCategory } from './settings/SettingsNavigation';
import { migrationWarningKind } from '../lib/migrationWarnings';

export interface MigrationNoticeCardProps {
  notice: MigrationNotice;
  onDismiss: () => void;
  onOpenSettings: (category: SettingsCategory) => void;
}

export function MigrationNoticeCard({
  notice,
  onDismiss,
  onOpenSettings,
}: MigrationNoticeCardProps): React.ReactElement {
  const { t } = useI18n();
  const oldRoot = notice.old_root.trim();
  const targetTag = notice.target_tag.trim();
  const hasWarnings = notice.warnings.length > 0;
  const warningKinds = [...new Set(notice.warnings.map(migrationWarningKind))];

  return (
    <section
      role="status"
      aria-label={t('migrationNotice.title')}
      data-testid="migration-notice-banner"
      className="shrink-0 border-b-2 border-brutal-black bg-neutral-100/90 px-4 py-3 text-brutal-black dark:border-zinc-700 dark:bg-zinc-800/95 dark:text-white md:px-6"
    >
      <div className="mx-auto flex max-w-4xl items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-bold leading-snug">{t('migrationNotice.title')}</h2>
            {targetTag && (
              <span className="border border-brutal-black/30 px-1.5 py-0.5 font-mono text-[11px] font-bold leading-none text-neutral-700 dark:border-zinc-600 dark:text-zinc-300">
                {targetTag}
              </span>
            )}
          </div>

          <p className="text-xs leading-relaxed text-neutral-700 dark:text-zinc-300">
            {t('migrationNotice.body')}
          </p>

          {oldRoot && (
            <div className="space-y-1">
              <p className="text-xs text-neutral-600 dark:text-zinc-400">
                {t(
                  hasWarnings
                    ? 'migrationNotice.oldDirHintWithWarnings'
                    : 'migrationNotice.oldDirHint'
                )}
              </p>
              <div className="flex items-center gap-2">
                <code className="min-w-0 flex-1 select-all break-all border border-neutral-300 bg-white px-2 py-1 font-mono text-xs text-neutral-800 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-200">
                  {oldRoot}
                </code>
                <CopyButton value={oldRoot} label={t('migrationNotice.copyOldPath')} />
              </div>
            </div>
          )}

          {hasWarnings && (
            <div className="space-y-2 border-l-4 border-amber-500 bg-amber-50/70 px-3 py-2 dark:bg-amber-950/30">
              <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900 dark:text-amber-200">
                <ExclamationTriangleIcon className="h-4 w-4 shrink-0 stroke-2" aria-hidden="true" />
                <span>{t('migrationNotice.warningsTitle')}</span>
              </div>
              <ul className="list-disc space-y-1 pl-4 text-xs text-amber-900 dark:text-amber-100">
                {warningKinds.map((kind) => (
                  <li key={kind}>{t(`migrationNotice.warning.${kind}`)}</li>
                ))}
              </ul>
              <details className="text-[11px] text-amber-900/80 dark:text-amber-100/80">
                <summary className="cursor-pointer select-none">
                  {t('migrationNotice.warningDetails')}
                </summary>
                <ul className="mt-1 space-y-1 break-all pl-1 font-mono">
                  {notice.warnings.map((warning, index) => (
                    <li key={`${index}-${warning}`}>{warning}</li>
                  ))}
                </ul>
              </details>
              {warningKinds.includes('service') && (
                <div>
                  <BrutalButton
                    type="button"
                    size="xs"
                    surface="flat"
                    variant="default"
                    data-action="open-service-settings"
                    onClick={() => onOpenSettings('service')}
                  >
                    {t('migrationNotice.openServiceSettings')}
                  </BrutalButton>
                </div>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <BrutalButton
              type="button"
              size="xs"
              surface="flat"
              variant="dark"
              data-action="dismiss-migration-notice"
              onClick={onDismiss}
            >
              {t('migrationNotice.dismiss')}
            </BrutalButton>
          </div>
        </div>

        <BrutalIconButton
          type="button"
          label={t('migrationNotice.close')}
          data-action="close-migration-notice"
          onClick={onDismiss}
          className="-mr-1 -mt-1 shrink-0 text-neutral-600 dark:text-zinc-300"
        >
          <XMarkIcon className="h-4 w-4 stroke-2" aria-hidden="true" />
        </BrutalIconButton>
      </div>
    </section>
  );
}

export interface MigrationNoticeBannerProps {
  onOpenSettings: (category: SettingsCategory) => void;
}

/**
 * Shows a one-time notice after a Git checkout install migrates to the
 * packaged Electron desktop app. Dismissing removes the marker file so it
 * never appears again.
 */
export function MigrationNoticeBanner({
  onOpenSettings,
}: MigrationNoticeBannerProps): React.ReactElement | null {
  const [notice, setNotice] = useState<MigrationNotice | null>(null);

  useEffect(() => {
    let active = true;
    void getMigrationNotice()
      .then((loaded) => {
        if (active) setNotice(loaded);
      })
      .catch(() => {
        if (active) setNotice(null);
      });
    return () => {
      active = false;
    };
  }, []);

  if (!notice) return null;

  const handleDismiss = (): void => {
    setNotice(null);
    void dismissMigrationNotice().catch(() => undefined);
  };

  return (
    <MigrationNoticeCard
      notice={notice}
      onDismiss={handleDismiss}
      onOpenSettings={onOpenSettings}
    />
  );
}
