import { useSyncExternalStore } from 'react';
import type { useI18n } from '../i18n';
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

/** The day the brief starts from, and whether the user has written since today began. */
export interface BriefReach {
  since: Date;
  talkedToday: boolean;
}

/** From the last day before today on which the user talked to Regent. */
export function briefReach(turns: readonly DatedTurn[], now: Date): BriefReach {
  const today = dayStart(now);
  let talkedToday = false;
  // Stored user messages carry no time of their own; the reply that follows does.
  let following: string | undefined;
  for (let index = turns.length - 1; index >= 0; index -= 1) {
    const turn = turns[index];
    following = turn.timestamp ?? following;
    if (turn.role !== 'user') continue;
    const talkedAt = following ? Date.parse(following) : NaN;
    if (talkedAt < today.getTime()) {
      const since = Math.max(
        dayStart(new Date(talkedAt)).getTime(),
        today.getTime() - MAX_DAYS * DAY_MS
      );
      return { since: new Date(since), talkedToday };
    }
    talkedToday = true;
  }
  return { since: dayStart(new Date(today.getTime() - 1)), talkedToday };
}

/** What happened since then, or null when nothing moved. */
export function dailyBrief(
  rows: readonly ChatStateRow[],
  since: Date,
  now: Date
): DailyBrief | null {
  const yesterday = dayStart(new Date(dayStart(now).getTime() - 1));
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

export function formatDay(moment: Date, locale: string): string {
  return moment.toLocaleDateString(locale, { month: 'long', day: 'numeric', weekday: 'short' });
}

/** "Since yesterday", or the date the brief reaches back to. */
export function briefTitle(
  brief: DailyBrief,
  t: ReturnType<typeof useI18n>['t'],
  locale: string
): string {
  return brief.sinceYesterday
    ? t('dailyBrief.sinceYesterday')
    : t('dailyBrief.since', { date: formatDay(brief.since, locale) });
}

// Only the open chat knows its turns, while the to-do panel beside it keeps the
// brief once the user has written.
let kept: Date | null = null;
const listeners = new Set<() => void>();

export function keepBrief(since: Date | null): void {
  if (since?.getTime() === kept?.getTime()) return;
  kept = since;
  listeners.forEach((listener) => listener());
}

const getKept = (): Date | null => kept;

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Where today's brief starts once it has left the chat, or null while it is still there. */
export function useKeptBrief(): Date | null {
  return useSyncExternalStore(subscribe, getKept, getKept);
}
