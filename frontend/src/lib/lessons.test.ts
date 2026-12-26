import { describe, expect, it } from 'vitest';
import { isFromLastNight, lessonDate, lessonDay } from './lessons';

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
