/**
 * SubAgentSteerBox — redirect one running sub-agent, in place.
 *
 * Shared by the transcript card and the sidebar panel so a sub-agent can be
 * redirected wherever it is shown: a blocking child from the card its parent is
 * waiting on, a background one from the sidebar that is its only home.
 *
 * The message is injected into the child's live run rather than steering it —
 * steering cancels and replays, which for a blocking child would cancel the
 * coroutine its parent's tool call is awaiting and kill the agent being
 * redirected. Injection lands at the child's next model request instead, so
 * each redirect shows as queued until the run reports having taken it.
 */
import React, { useCallback, useState } from 'react';
import { ArrowUturnRightIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { sendSubAgentSteer, useSentSteers } from '../../hooks/useSubAgentSteer';
import { isImeComposing } from '../../lib/ime';
import { subAgentSteerDrafts } from '../../lib/composerDrafts';

interface SubAgentSteerBoxProps {
  taskId: string;
  /**
   * Whether the sub-agent can still take a message. False hides the input but
   * keeps what was already sent on screen: a redirect delivered moments before
   * the run ended is precisely the one you want to reread afterwards, and it
   * used to disappear along with the box.
   */
  canSend: boolean;
}

export const SubAgentSteerBox: React.FC<SubAgentSteerBoxProps> = ({ taskId, canSend }) => {
  const { t } = useI18n();
  const sent = useSentSteers(taskId);
  // Kept per task, so a half-written redirect survives the box unmounting
  // (a chat switch, a collapsed card) and never shows under another task.
  const [draft, setDraft] = useState(() => ({
    taskId,
    text: subAgentSteerDrafts.get(taskId) ?? '',
  }));
  const text = draft.taskId === taskId ? draft.text : (subAgentSteerDrafts.get(taskId) ?? '');
  const setText = useCallback(
    (next: string) => {
      if (next) subAgentSteerDrafts.set(taskId, next);
      else subAgentSteerDrafts.delete(taskId);
      setDraft({ taskId, text: next });
    },
    [taskId]
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = useCallback(async () => {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (await sendSubAgentSteer(taskId, message)) {
        setText('');
      } else {
        setError(t('subAgents.steerFailed'));
      }
    } catch {
      setError(t('subAgents.steerFailed'));
    } finally {
      setBusy(false);
    }
  }, [taskId, text, busy, t, setText]);

  if (!canSend && sent.length === 0) return null;

  return (
    <div className="min-w-0">
      {canSend && (
        <div className="flex items-center gap-1 bg-white dark:bg-zinc-800 border-2 border-brutal-black p-1">
          <input
            type="text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (isImeComposing(e)) return;
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void send();
              }
            }}
            placeholder={t('subAgents.steerPlaceholder')}
            aria-label={t('subAgents.steerPlaceholder')}
            disabled={busy}
            className="flex-1 min-w-0 px-1.5 py-1 font-sans text-sm font-medium bg-transparent text-brutal-black dark:text-white placeholder:text-neutral-400 dark:placeholder:text-neutral-500 border-none focus:outline-hidden disabled:opacity-50"
          />
          <button
            type="button"
            onClick={() => void send()}
            disabled={busy || !text.trim()}
            title={t('subAgents.steer')}
            aria-label={t('subAgents.steer')}
            className="w-7 h-7 shrink-0 inline-flex items-center justify-center border-2 border-brutal-black bg-brutal-yellow text-brutal-black hover:brightness-95 disabled:opacity-40 disabled:cursor-not-allowed focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue"
          >
            <ArrowUturnRightIcon className="w-4 h-4 stroke-[2.5]" aria-hidden="true" />
          </button>
        </div>
      )}
      {error && <div className="mt-1 text-[10px] text-red-600 dark:text-red-400">{error}</div>}
      {/* Sent is not the same as heard: an injected message waits for the
          child's next model request, which cannot happen until whatever tool
          it is running returns. Showing only "queued" left people hunting for
          a message that had in fact arrived, so say what each one is waiting
          on, and keep the text readable rather than truncated to a stub. */}
      {sent.length > 0 && (
        <div className="mt-1.5 space-y-1">
          {sent.map((steer) => (
            <div key={steer.enqueueId} className="flex items-start gap-1.5 min-w-0">
              <span
                className={`shrink-0 mt-px font-mono text-[11px] leading-none ${
                  steer.absorbed
                    ? 'text-neutral-300 dark:text-neutral-600'
                    : 'text-brutal-black dark:text-white'
                }`}
                aria-hidden
              >
                &rarr;
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-[11px] text-neutral-600 dark:text-neutral-300 wrap-break-word leading-snug">
                  {steer.text}
                </div>
                <div
                  className={`text-[9px] font-mono font-bold uppercase tracking-wide ${
                    steer.absorbed
                      ? 'text-neutral-400 dark:text-neutral-500'
                      : 'text-neutral-500 dark:text-neutral-400'
                  }`}
                >
                  {steer.absorbed
                    ? t('subAgents.steerTaken')
                    : `${t('subAgents.steerQueued')} \u00b7 ${t('subAgents.steerQueuedHint')}`}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
