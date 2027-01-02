import { describe, expect, it } from 'vitest';
import type { CircleMessage } from './circlesApi';
import { countUnread, inMainChannel, mergeCircleMessages } from './circlesChat';

const msg = (id: string, ts: number, extra: Partial<CircleMessage> = {}): CircleMessage => ({
  id,
  agent_id: 'alice',
  text: id,
  ts,
  author: 'human',
  ...extra,
});

describe('circles chat helpers', () => {
  it('merges stream and catch-up messages once each, oldest first', () => {
    const list = [msg('a', 1), msg('c', 3)];
    const merged = mergeCircleMessages(list, [msg('b', 2), msg('c', 3)]);
    expect(merged.map((m) => m.id)).toEqual(['a', 'b', 'c']);
  });

  it('keeps the same array when nothing is new', () => {
    const list = [msg('a', 1)];
    expect(mergeCircleMessages(list, [msg('a', 1)])).toBe(list);
  });

  it('counts only other people and agents after the last read time', () => {
    const messages = [
      msg('old', 1, { agent_id: 'bob' }),
      msg('mine', 5, { agent_id: 'me' }),
      msg('bob', 6, { agent_id: 'bob' }),
      msg('agent', 7, { agent_id: 'me', author: 'agent' }),
      msg('joined', 8, { author: 'system' }),
    ];
    expect(countUnread(messages, 'me', 2)).toBe(2);
  });

  it('keeps side channels out of the main chat', () => {
    expect(inMainChannel(msg('a', 1))).toBe(true);
    expect(inMainChannel(msg('b', 1, { channel: 'design' }))).toBe(false);
  });
});
