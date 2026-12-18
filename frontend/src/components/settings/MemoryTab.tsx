import React, { useEffect, useState } from 'react';
import { MagnifyingGlassIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { saveVectorMemory } from '../../lib/api';
import { BrutalOnOff } from '../BrutalOnOff';
import { NotebookSection } from './NotebookSection';
import { SettingsHeader } from './SettingsHeader';
import { SectionCardHeader, SettingsCard, SettingsPage } from './SettingsCard';

interface MemoryTabProps {
  vectorMemoryEnabled?: boolean;
  onVectorMemorySaved?: () => void | Promise<void>;
}

export function MemoryTab({
  vectorMemoryEnabled = false,
  onVectorMemorySaved,
}: MemoryTabProps): React.ReactElement {
  const { t } = useI18n();
  const [vectorSearch, setVectorSearch] = useState(vectorMemoryEnabled);
  const [vectorError, setVectorError] = useState<string | null>(null);

  useEffect(() => {
    setVectorSearch(vectorMemoryEnabled);
  }, [vectorMemoryEnabled]);

  const handleVectorSearchChange = async (enabled: boolean): Promise<void> => {
    setVectorSearch(enabled);
    setVectorError(null);
    try {
      await saveVectorMemory(enabled);
      await onVectorMemorySaved?.();
    } catch (error) {
      setVectorSearch(!enabled);
      setVectorError(
        t('settings.memoryConfig.vectorSearchFailed', {
          error: error instanceof Error ? error.message : String(error),
        })
      );
    }
  };

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.memoryConfig.title')} />
      <NotebookSection />
      <SettingsCard>
        <SectionCardHeader
          iconTone="blue"
          icon={<MagnifyingGlassIcon className="h-5 w-5" />}
          title={t('settings.memoryConfig.vectorSearchTitle')}
          description={t('settings.memoryConfig.vectorSearchDesc')}
          actions={
            <BrutalOnOff
              checked={vectorSearch}
              onChange={(enabled) => void handleVectorSearchChange(enabled)}
              aria-label={t('settings.memoryConfig.vectorSearchTitle')}
            />
          }
        />
        {vectorError && (
          <p className="text-xs font-bold text-red-700 dark:text-red-400">{vectorError}</p>
        )}
      </SettingsCard>
    </SettingsPage>
  );
}
