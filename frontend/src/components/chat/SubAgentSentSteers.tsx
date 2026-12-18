/**
 * SubAgentSentSteers — the redirects already sent to one sub-agent.
 *
 * Redirects are typed into the sub-agent's own chat composer. This list keeps
 * them readable wherever the sub-agent is shown, and says whether the run has
 * taken each one yet: an injected message waits for the child's next model
 * request, so "sent" and "picked up" are different moments.
 */
import React from 'react';
import { useI18n } from '../../i18n';
import { useSentSteers } from '../../hooks/useSubAgentSteer';

export const SubAgentSentSteers: React.FC<{ taskId: string }> = ({ taskId }) => {
  const { t } = useI18n();
  const sent = useSentSteers(taskId);
  if (sent.length === 0) return null;

  return (
    // Laid out like the main chat's queued messages, since these are the same
    // thing to the user: a message waiting for the agent. Sent is not the same
    // as heard: an injected message waits for the child's next model request,
    // which cannot happen until whatever tool it is running returns, so each
    // row says whether the run has taken it yet.
    <div className="flex flex-col gap-1.5" role="list">
      {sent.map((steer) => (
        <div
          key={steer.enqueueId}
          role="listitem"
          className="flex items-start gap-2 min-w-0 pl-1.5 pr-2 py-1 bg-white dark:bg-zinc-800 border-2 border-neutral-300 dark:border-zinc-600"
        >
          <span
            className="shrink-0 inline-flex h-6 w-6 items-center justify-center font-mono text-xs text-neutral-400"
            aria-hidden
          >
            &rarr;
          </span>
          <div
            className={`min-w-0 flex-1 py-0.5 text-sm leading-5 whitespace-pre-wrap wrap-break-word line-clamp-3 ${
              steer.absorbed
                ? 'text-neutral-400 dark:text-neutral-500'
                : 'text-neutral-700 dark:text-neutral-200'
            }`}
          >
            {steer.text}
          </div>
          <span
            className="shrink-0 text-[10px] leading-6 font-mono font-bold uppercase tracking-wide text-neutral-500 dark:text-neutral-400"
            title={steer.absorbed ? undefined : t('subAgents.steerQueuedHint')}
          >
            {steer.absorbed ? t('subAgents.steerTaken') : t('subAgents.steerQueued')}
          </span>
        </div>
      ))}
    </div>
  );
};
