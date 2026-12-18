import React from 'react';
import type { BackgroundTaskSummary } from '../../hooks/useBackgroundTasks';
import { useSentSteers } from '../../hooks/useSubAgentSteer';
import { SubAgentSentSteers } from './SubAgentSentSteers';
import { isSubAgentTerminal } from './subAgentStatus';

export interface SubAgentChatFooterProps {
  taskId: string;
  task: Pick<BackgroundTaskSummary, 'status' | 'error'> | undefined;
  streamingForCurrentChat: boolean;
  /** Why the last redirect typed into the composer did not reach the run. */
  steerError?: string | null;
}

/**
 * Notes shown above the composer of a sub-agent conversation.
 *
 * The chat itself shows the run, and the composer redirects and stops it, so
 * no status badge is needed here. What stays is what the transcript cannot
 * say: redirects sent but not yet taken, one that failed to send, and why a
 * failed or cancelled run ended — until a follow-up turn starts.
 */
export const SubAgentChatFooter: React.FC<SubAgentChatFooterProps> = ({
  taskId,
  task,
  streamingForCurrentChat,
  steerError = null,
}) => {
  const sentSteers = useSentSteers(taskId);

  if (isSubAgentTerminal(task?.status) && streamingForCurrentChat) return null;

  const errorText = task?.status === 'completed' ? null : (task?.error ?? null);
  if (!errorText && !steerError && sentSteers.length === 0) return null;

  return (
    <div className="shrink-0 bg-neutral-50 px-2 pt-2 dark:bg-zinc-900">
      <div className="chat-transcript-column mx-auto space-y-2">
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
        <SubAgentSentSteers taskId={taskId} />
      </div>
    </div>
  );
};
