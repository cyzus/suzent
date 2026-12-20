import React, { useState } from 'react';
import type { Goal } from '../../types/api';
import { useI18n } from '../../i18n';
import { useGoalTasks } from '../../hooks/useGoalTasks';

export function GoalSummary({ goal: currentGoal }: { goal: Goal }): React.ReactElement {
  const { t } = useI18n();
  const { goalAction } = useGoalTasks();
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const action = async (value: 'pause' | 'resume'): Promise<void> => {
    setBusy(true);
    setFeedback(null);
    try {
      await goalAction(value);
      setFeedback(t(`taskFlow.${value === 'pause' ? 'paused' : 'resumed'}`));
    } catch {
      setFeedback(t('taskFlow.actionError'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="task-goal space-y-3 p-1">
      <div className="text-xs text-neutral-600 dark:text-zinc-300">
        {t(`goal.status.${currentGoal.status}`)}
      </div>
      <h3 className="text-sm font-semibold text-neutral-900 dark:text-zinc-100 wrap-break-word">
        {currentGoal.objective}
      </h3>
      {(currentGoal.subgoals.length > 0 || currentGoal.maxTurns != null) && (
        <details className="text-xs">
          <summary className="cursor-pointer text-neutral-600 dark:text-zinc-300">
            {t('taskFlow.details')}
          </summary>
          <ul className="mt-2 space-y-1">
            {currentGoal.subgoals.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
          {currentGoal.maxTurns != null && (
            <p className="mt-2">
              {t('taskFlow.budget', {
                elapsed: String(currentGoal.turnsElapsed),
                max: String(currentGoal.maxTurns),
              })}
            </p>
          )}
        </details>
      )}
      {(currentGoal.status === 'active' || currentGoal.status === 'paused') && (
        <button
          disabled={busy}
          onClick={() => void action(currentGoal.status === 'active' ? 'pause' : 'resume')}
          className="border border-neutral-300 bg-white px-3 py-1.5 text-xs font-medium text-zinc-800 transition-colors hover:border-neutral-400 hover:bg-neutral-50 disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800"
        >
          {busy
            ? t('taskFlow.working')
            : t(`goal.${currentGoal.status === 'active' ? 'pause' : 'resume'}`)}
        </button>
      )}
      {feedback && (
        <p role="status" className="text-xs">
          {feedback}
        </p>
      )}
    </section>
  );
}
