import { describe, expect, it } from 'vitest';
import { tForLocale } from '../i18n';
import type { RecalledMemory } from '../types/memory';
import { isFromLastNight, lessonDate, lessonDay, turnMemoriesLabel } from './lessons';

const now = new Date(2026, 11, 26, 9, 0);
const at = (day: number, hour: number): string => new Date(2026, 11, day, hour).toISOString();
const t = (key: string): string => key;

describe('lesson dates', () => {
  it('names today and yesterday by the calendar, and older days by date', () => {
    expect(lessonDay(at(26, 1), 'en', t, now)).toBe('memoryCard.today');
    expect(lessonDay(at(25, 23), 'en', t, now)).toBe('memoryCard.yesterday');
    expect(lessonDay(at(20, 23), 'en', t, now)).toBe('December 20');
    expect(lessonDate(at(20, 23), 'zh-CN')).toBe('12月20日');
  });

  it('starts last night yesterday evening', () => {
    expect(isFromLastNight(at(26, 3), now)).toBe(true);
    expect(isFromLastNight(at(25, 20), now)).toBe(true);
    expect(isFromLastNight(at(25, 9), now)).toBe(false);
  });
});

describe('the memory count beside the sources', () => {
  const memory = (used: boolean, learned?: string): RecalledMemory => ({
    id: 'm',
    content: 'x',
    category: null,
    kind: null,
    page: null,
    editable: true,
    used,
    lesson: learned
      ? { id: 'l', content: 'x', detail: '', page: 'p.md', learned_at: learned, sources: [] }
      : null,
  });
  const label = (...memories: RecalledMemory[]): string =>
    turnMemoriesLabel(memories, 'en', (key, params) => tForLocale('en', key, params));

  it('claims use only where there is a sign of it', () => {
    expect(label(memory(false), memory(false, at(20, 3)))).toBe('2 Memories');
    expect(label(memory(true), memory(false))).toBe('2 Memories · drew on 1');
    expect(label(memory(true), memory(true, at(20, 3)))).toBe('2 Memories · drew on 2');
    expect(label(memory(true, at(20, 3)))).toBe(
      '1 Memory · drew on a lesson learned on December 20'
    );
  });
});
