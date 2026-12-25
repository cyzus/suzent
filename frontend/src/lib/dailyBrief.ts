import type { ChatStateRow } from './chatStates';

const DAY_MS = 24 * 60 * 60 * 1000;
// Someone still working after midnight hasn't started a new day yet.
const DAY_START_HOUR = 5;
// Quiet chats leave the board after a week, so nothing older can be listed.
const MAX_DAYS = 7;
const MAX_ITEMS = 5;

export interface DailyBrief {
  since: Date;
  sinceYesterday: boolean;
  /** Finished chats first, then ones that moved on, newest first. */
  items: ChatStateRow[];
  more: number;
  running: number;
  waiting: number;
}

/** Any turn of the conversation, loaded or known only from its outline. */
export interface DatedTurn {
  role: string;
  timestamp?: string;
}

function dayStart(moment: Date): Date {
  const start = new Date(moment);
  start.setHours(DAY_START_HOUR, 0, 0, 0);
  if (start > moment) start.setDate(start.getDate() - 1);
  return start;
}

function isFinished(row: ChatStateRow): boolean {
  return row.state === 'resolved' || row.todo?.kind === 'review';
}

function movedAt(row: ChatStateRow): number {
  const moment = row.state === 'resolved' ? row.resolvedAt : row.lastActiveAt;
  return moment ? Date.parse(moment) : NaN;
}

/**
 * What happened since the day the user last talked to Regent, or null once they
 * have said something today or when nothing moved.
 */
export function dailyBrief(
  rows: readonly ChatStateRow[],
  turns: readonly DatedTurn[],
  now: Date
): DailyBrief | null {
  const today = dayStart(now);
  const yesterday = dayStart(new Date(today.getTime() - 1));
  let since = yesterday;

  const last = turns.map((turn) => turn.role).lastIndexOf('user');
  if (last !== -1) {
    // Stored user messages carry no time of their own; the reply that follows does.
    const dated = turns.slice(last).find((turn) => turn.timestamp);
    const talkedAt = dated?.timestamp ? new Date(dated.timestamp) : now;
    if (Number.isNaN(talkedAt.getTime()) || talkedAt >= today) return null;
    since = new Date(Math.max(dayStart(talkedAt).getTime(), today.getTime() - MAX_DAYS * DAY_MS));
  }

  const moved = rows
    .filter((row) => (isFinished(row) || row.state === 'idle') && movedAt(row) >= since.getTime())
    .sort(
      (left, right) =>
        Number(isFinished(right)) - Number(isFinished(left)) || movedAt(right) - movedAt(left)
    );
  if (moved.length === 0) return null;
  return {
    since,
    sinceYesterday: since.getTime() === yesterday.getTime(),
    items: moved.slice(0, MAX_ITEMS),
    more: Math.max(0, moved.length - MAX_ITEMS),
    running: rows.filter((row) => row.state === 'running').length,
    waiting: rows.filter((row) => row.state === 'waiting').length,
  };
}
