import React from 'react';

import { useI18n } from '../../i18n';
import { SettingsHeader } from './SettingsHeader';
import { SettingsCard, SettingsPage } from './SettingsCard';
import { BrutalOnOff } from '../BrutalOnOff';
import { NotebookSection } from './NotebookSection';

interface MemoryTabProps {
  memoryEnabled: boolean;
  onMemoryEnabledChange: (enabled: boolean) => void;
}

export function MemoryTab({
  memoryEnabled,
  onMemoryEnabledChange,
}: MemoryTabProps): React.ReactElement {
  const { t } = useI18n();

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.memoryConfig.title')} />

      <NotebookSection />

      {/* Global memory enable toggle */}
      <SettingsCard>
        <div className="flex items-center justify-between gap-4">
          <div>
            <h3 className="text-base font-bold uppercase">
              {t('settings.memoryConfig.globalMemory')}
            </h3>
            <p className="text-sm text-neutral-600 dark:text-neutral-400 mt-1">
              {memoryEnabled ? t('config.memory.enabledDesc') : t('config.memory.disabledDesc')}
            </p>
          </div>
          <BrutalOnOff checked={memoryEnabled} onChange={onMemoryEnabledChange} />
        </div>
      </SettingsCard>
    </SettingsPage>
  );
}
