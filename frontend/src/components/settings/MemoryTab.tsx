import React from 'react';

import { useI18n } from '../../i18n';
import { NotebookSection } from './NotebookSection';
import { SettingsHeader } from './SettingsHeader';
import { SettingsPage } from './SettingsCard';

export function MemoryTab(): React.ReactElement {
  const { t } = useI18n();

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.memoryConfig.title')} />
      <NotebookSection />
    </SettingsPage>
  );
}
