import React from 'react';
import { ArrowPathIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import type { AcpNotice } from '../../types/agui';
import { NoteLine } from './NoteLine';

/**
 * Tells the user that resuming an ACP session started a fresh one instead.
 *
 * Without this the agent simply appears to have forgotten the conversation.
 */
export const AcpSessionResetNotice: React.FC<{ notice: AcpNotice }> = ({ notice }) => {
  const { t } = useI18n();
  return (
    <NoteLine icon={ArrowPathIcon} className="my-1.5">
      <span className="font-medium text-neutral-700 dark:text-zinc-200">
        {t('acp.sessionReset.header')}
      </span>{' '}
      {t('acp.sessionReset.body', { agent: notice.agentId || 'agent' })}
    </NoteLine>
  );
};
