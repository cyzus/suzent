import { ArrowPathIcon } from '@heroicons/react/24/outline';
import React from 'react';
import { useI18n } from '../../i18n';
import type { ModelRecoveryNotice as Notice } from '../../types/agui';
import { NoteLine } from './NoteLine';

const REASONS = new Set(['timeout', 'connection', 'rate_limit', 'overloaded', 'output_limit']);

/** Says that a model request failed and was sent again, and why. */
export const ModelRecoveryNotice: React.FC<{ notice: Notice }> = ({ notice }) => {
  const { t } = useI18n();
  const reason = REASONS.has(notice.reason) ? notice.reason : 'other';
  return (
    <NoteLine icon={ArrowPathIcon} role="status" className="my-1.5">
      {t('modelRecovery.retried', {
        reason: t(`modelRecovery.reasons.${reason}`),
        attempt: notice.attempt,
        max: notice.maxAttempts,
      })}
      {notice.detail && (
        <span className="ml-1 font-mono text-[11px] text-neutral-500">({notice.detail})</span>
      )}
    </NoteLine>
  );
};
