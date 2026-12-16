import React from 'react';
import { useI18n } from '../../i18n';
import { useSentSteers } from '../../hooks/useSubAgentSteer';
import type { BackgroundTaskSummary } from '../../hooks/useBackgroundTasks';
import { SubAgentSteerBox } from './SubAgentSteerBox';
import { isSubAgentActive, isSubAgentTerminal, SubAgentStatusBadge } from './subAgentStatus';

export interface SubAgentChatFooterProps {
  taskId: string;
  task: Pick<BackgroundTaskSummary, 'status' | 'error'> | undefined;
  streamingForCurrentChat: boolean;
  onStop: (taskId: string) => void;
}

/**
 * Footer controls shown above the composer for a sub-agent conversation.
 *
 * Active runs need their status badge, stop button, and redirect box because
 * the regular composer stays hidden until the delegated run settles. Once it
 * completes, the regular composer takes over and a static "Done" badge only
 * adds noise — especially after the user starts a follow-up turn. Failed or
 * cancelled runs still surface their error until a follow-up stream begins,
 * and redirects sent before settlement remain visible.
 */
export const SubAgentChatFooter: React.FC<SubAgentChatFooterProps> = ({
  taskId,
  task,
  streamingForCurrentChat,
  onStop,
}) => {
  const { t } = useI18n();
  const sentSteers = useSentSteers(taskId);

  const isTerminal = isSubAgentTerminal(task?.status);
  if (isTerminal && streamingForCurrentChat) return null;

  const isActive = isSubAgentActive(task?.status);
  const canSendSteer = !task || isActive;
  const errorText = task?.status === 'completed' ? null : (task?.error ?? null);
  const showBadge = Boolean(task && (isActive || Boolean(errorText)));
  const showSteerBox = canSendSteer || sentSteers.length > 0;

  if (!showBadge && !errorText && !showSteerBox) return null;

  return (
    <div className="shrink-0 space-y-2 border-t border-neutral-200 p-3 dark:border-zinc-700">
      {showBadge && task && (
        <div className="flex items-center justify-between">
          <SubAgentStatusBadge status={task.status} t={t} />
          {isActive && (
            <button
              type="button"
              className="px-2 py-1 text-xs font-bold text-red-600"
              onClick={() => onStop(taskId)}
            >
              {t('subAgents.stop')}
            </button>
          )}
        </div>
      )}
      {errorText && (
        <p className="max-h-24 overflow-y-auto wrap-break-word text-xs text-neutral-600 dark:text-neutral-300">
          {errorText}
        </p>
      )}
      {showSteerBox && <SubAgentSteerBox taskId={taskId} canSend={canSendSteer} />}
    </div>
  );
};
