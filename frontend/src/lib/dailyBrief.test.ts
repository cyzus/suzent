import { describe, expect, it } from 'vitest';
import type { ChatStateRow } from './chatStates';
import { briefReach, dailyBrief, type DailyBrief, type DatedTurn } from './dailyBrief';

const now = new Date(2026, 11, 25, 9, 0);

function at(day: number, hour: number): string {
  return new Date(2026, 11, day, hour).toISOString();
}

function row(chatId: string, change: Partial<ChatStateRow>): ChatStateRow {
  return {
    chatId,
    title: chatId,
    projectId: 'p',
    projectName: null,
    state: 'idle',
    waitingKind: null,
    waitingReason: null,
    summary: null,
    lastActiveAt: at(24, 15),
    resolvedAt: null,
    openTasks: 0,
    doneTasks: 0,
    ...change,
  };
}

/** The brief as the chat shows it: gone once the user has written. */
function inChat(rows: ChatStateRow[], turns: DatedTurn[], moment: Date): DailyBrief | null {
  const { since, talkedToday } = briefReach(turns, moment);
  return talkedToday ? null : dailyBrief(rows, since, moment);
}

describe('dailyBrief', () => {
  it('lists finished work first and counts what is still open', () => {
    const brief = inChat(
      [
        row('moved', { lastActiveAt: at(24, 20) }),
        row('done', { state: 'resolved', resolvedAt: at(24, 10) }),
        row('old', { lastActiveAt: at(22, 10) }),
        row('busy', { state: 'running' }),
        row('asks', { state: 'waiting' }),
      ],
      [],
      now
    );
    expect(brief?.items.map((item) => item.chatId)).toEqual(['done', 'moved']);
    expect(brief).toMatchObject({ sinceYesterday: true, more: 0, running: 1, waiting: 1 });
  });

  it('goes away once the user has written today', () => {
    const rows = [row('moved', {})];
    expect(inChat(rows, [{ role: 'user', timestamp: at(25, 8) }], now)).toBeNull();
    expect(inChat(rows, [{ role: 'user' }], now)).toBeNull();
    expect(inChat(rows, [{ role: 'user', timestamp: at(24, 8) }], now)).not.toBeNull();
  });

  it('dates an undated message by the reply that followed it', () => {
    const talk = (day: number) => [
      { role: 'user' as const },
      { role: 'assistant' as const, timestamp: at(day, 8) },
      { role: 'system_triggered' as const, timestamp: at(25, 8) },
    ];
    expect(inChat([row('moved', {})], talk(24), now)).not.toBeNull();
    expect(inChat([row('moved', {})], talk(25), now)).toBeNull();
  });

  it('counts the small hours as the day before', () => {
    const late = new Date(2026, 11, 25, 1, 0);
    expect(inChat([row('moved', {})], [{ role: 'user', timestamp: at(24, 23) }], late)).toBeNull();
  });

  it('reaches back to the last day the user was here, at most a week', () => {
    const rows = [row('weekend', { lastActiveAt: at(22, 10) })];
    const brief = inChat(rows, [{ role: 'user', timestamp: at(21, 18) }], now);
    expect(brief?.items).toHaveLength(1);
    expect(brief?.sinceYesterday).toBe(false);
    expect(brief?.since).toEqual(new Date(2026, 11, 21, 5));

    const capped = inChat(rows, [{ role: 'user', timestamp: at(1, 18) }], now);
    expect(capped?.since).toEqual(new Date(2026, 11, 18, 5));
  });

  it('stays away when nothing moved', () => {
    expect(inChat([row('busy', { state: 'running' })], [], now)).toBeNull();
  });

  it('keeps reaching back to the last visit after the user writes today', () => {
    const turns = [
      { role: 'user', timestamp: at(22, 18) },
      { role: 'user', timestamp: at(25, 8) },
      { role: 'user' },
    ];
    expect(briefReach(turns, now)).toEqual({
      since: new Date(2026, 11, 22, 5),
      talkedToday: true,
    });
    expect(briefReach([{ role: 'user' }], now).since).toEqual(new Date(2026, 11, 24, 5));
  });
});
