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
  /** Why the last redirect typed into the composer did not reach the run. */
  steerError?: string | null;
}

/**
 * Run status shown above the composer for a sub-agent conversation.
 *
 * Typing, redirecting and stopping all happen in the regular composer, so this
 * only says what the run is doing and keeps redirects already sent readable.
 * Once it completes a static "Done" badge only adds noise — especially after
 * the user starts a follow-up turn. Failed or cancelled runs still surface
 * their error until a follow-up stream begins.
 */
export const SubAgentChatFooter: React.FC<SubAgentChatFooterProps> = ({
  taskId,
  task,
  streamingForCurrentChat,
  steerError = null,
}) => {
  const { t } = useI18n();
  const sentSteers = useSentSteers(taskId);

  const isTerminal = isSubAgentTerminal(task?.status);
  if (isTerminal && streamingForCurrentChat) return null;

  const isActive = isSubAgentActive(task?.status);
  const errorText = task?.status === 'completed' ? null : (task?.error ?? null);
  const showBadge = Boolean(task && (isActive || Boolean(errorText)));
  const showSent = sentSteers.length > 0;

  if (!showBadge && !errorText && !steerError && !showSent) return null;

  return (
    <div className="shrink-0 bg-neutral-50 px-2 pt-2 dark:bg-zinc-900">
      <div className="chat-transcript-column mx-auto space-y-2 px-2">
        {showBadge && task && <SubAgentStatusBadge status={task.status} t={t} />}
        {errorText && (
          <p className="max-h-24 overflow-y-auto wrap-break-word text-xs text-neutral-600 dark:text-neutral-300">
            {errorText}
          </p>
        )}
        {steerError && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400">
            {steerError}
          </p>
        )}
        {showSent && <SubAgentSteerBox taskId={taskId} canSend={false} />}
      </div>
    </div>
  );
};
