import type { RecalledMemory } from '../types/memory';

type Translate = (key: string, params?: Record<string, unknown>) => string;

const DAY_MS = 24 * 60 * 60 * 1000;
/** A tidy-up runs whenever the computer is on, so "last night" starts in the evening. */
const EVENING_HOUR = 18;

function startOfDay(moment: Date): number {
  return new Date(moment.getFullYear(), moment.getMonth(), moment.getDate()).getTime();
}

/** "December 25", in the reader's language. */
export function lessonDate(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, { month: 'long', day: 'numeric' }).format(new Date(iso));
}

/** The day a lesson was learned: today, yesterday, or its date. */
export function lessonDay(iso: string, locale: string, t: Translate, now = new Date()): string {
  const days = Math.round((startOfDay(now) - startOfDay(new Date(iso))) / DAY_MS);
  if (days === 0) return t('memoryCard.today');
  if (days === 1) return t('memoryCard.yesterday');
  return lessonDate(iso, locale);
}

/** Whether something was learned since yesterday evening. */
export function isFromLastNight(iso: string, now = new Date()): boolean {
  const evening = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, EVENING_HOUR);
  return new Date(iso).getTime() >= evening.getTime();
}

/** The count beside a reply's sources, with what its work shows signs of. */
export function turnMemoriesLabel(
  memories: RecalledMemory[],
  locale: string,
  t: Translate
): string {
  const count = t(`chatMessage.memories.${memories.length === 1 ? 'countOne' : 'count'}`, {
    count: String(memories.length),
  });
  const used = memories.filter((memory) => memory.used);
  if (used.length === 0) return count;
  const lesson = used.length === 1 ? used[0].lesson : null;
  const drawnOn = lesson
    ? t('chatMessage.memories.usedLesson', { date: lessonDate(lesson.learned_at, locale) })
    : t('chatMessage.memories.used', { count: String(used.length) });
  return `${count} · ${drawnOn}`;
}
