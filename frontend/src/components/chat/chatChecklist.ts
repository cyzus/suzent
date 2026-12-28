import type { Task } from '../../types/api';

export interface ChatChecklist {
  /** Waiting on the user, shown first because only they can move it on. */
  waiting: Task[];
  completed: Task[];
  current: Task | null;
  pending: Task[];
  /** Every counted item in creation order, for the progress bar. */
  all: Task[];
}

const needsUser = (task: Task): boolean =>
  task.status === 'blocked' && (task.waitingKind === 'user' || task.waitingKind === 'error');

/**
 * What the strip above the composer shows: this chat's own steps, plus any task
 * waiting on the user. Once every step is done only the waits are left, and
 * with neither there is nothing to show.
 */
export function buildChatChecklist(tasks: Task[]): ChatChecklist | null {
  const byAge = [...tasks].sort((a, b) => a.id - b.id);
  const waiting = byAge.filter(needsUser);
  const steps = byAge.filter((task) => task.kind === 'step' && task.status !== 'cancelled');
  const open = steps.filter((task) => task.status !== 'completed');
  if (open.length === 0) {
    return waiting.length > 0
      ? { waiting, completed: [], current: null, pending: [], all: waiting }
      : null;
  }
  const current = open.find((task) => task.status === 'in_progress') ?? null;
  return {
    waiting,
    completed: steps.filter((task) => task.status === 'completed'),
    current,
    pending: open.filter((task) => task !== current),
    all: byAge.filter((task) => steps.includes(task) || waiting.includes(task)),
  };
}
