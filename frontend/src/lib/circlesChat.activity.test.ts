import { describe, expect, it } from 'vitest';
import type { CircleActivity } from './circlesApi';
import { mergeCircleActivity, visibleActivity } from './circlesChat';

const act = (id: string, extra: Partial<CircleActivity> = {}): CircleActivity => ({
  activity_id: id,
  actor_id: 'claude',
  peer_id: 'p1',
  kind: 'working',
  updated_at: 10,
  expires_at: 100,
  ...extra,
});

describe('circle activity', () => {
  it('replaces an activity with its newer version and drops expired ones', () => {
    const merged = mergeCircleActivity(
      [act('a'), act('b', { expires_at: 40 })],
      [act('a', { updated_at: 20, detail: 'new' }), act('a', { updated_at: 5, detail: 'old' })],
      50
    );
    expect(merged.map((a) => [a.activity_id, a.detail])).toEqual([['a', 'new']]);
  });

  it('shows agents at work first and hides my own typing, seen marks and side channels', () => {
    const shown = visibleActivity(
      [
        act('t1', { kind: 'typing', actor_id: 'bob' }),
        act('t2', { kind: 'typing', actor_id: 'me' }),
        act('s', { kind: 'seen' }),
        act('c', { channel: 'design' }),
        act('w'),
      ],
      'me',
      50
    );
    expect(shown.map((a) => a.activity_id)).toEqual(['w', 't1']);
  });
});
