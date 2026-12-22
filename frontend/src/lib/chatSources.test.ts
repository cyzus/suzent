import { describe, expect, it } from 'vitest';
import type { ChatSummary } from '../types/api';
import { chatSourceKindLabel, chatSourceName, groupBySource } from './chatSources';

const chat = (id: string, source: ChatSummary['source']): ChatSummary =>
  ({ id, title: id, createdAt: '', updatedAt: '', messageCount: 0, source }) as ChatSummary;

const t = (key: string): string => key;

describe('groupBySource', () => {
  it('keeps one group per circle, editor or app, in first-seen order', () => {
    const groups = groupBySource(
      [
        chat('a', { kind: 'circle', group: '读书会', group_id: 'c1' }),
        chat('b', { kind: 'chat_app', group: 'telegram' }),
        chat('c', { kind: 'circle', group: '读书会 (renamed)', group_id: 'c1' }),
        chat('d', null),
      ],
      (c) => c
    );

    expect(groups.map((g) => [g.key, g.items.map((c) => c.id)])).toEqual([
      ['circle:c1', ['a', 'c']],
      ['chat_app:telegram', ['b']],
      ['other', ['d']],
    ]);
  });
});

describe('labels', () => {
  it('names each kind of source', () => {
    expect(chatSourceName({ kind: 'chat_app', group: 'telegram' }, t)).toBe('Telegram');
    expect(chatSourceName({ kind: 'suzent', group: '' }, t)).toBe('chatList.sources.suzent');
    expect(chatSourceName(null, t)).toBe('chatList.sources.other');
    expect(chatSourceKindLabel({ kind: 'circle', group: 'x' }, t)).toBe('chatList.sources.circle');
    expect(chatSourceKindLabel({ kind: 'a2a', group: '' }, t)).toBeNull();
  });
});
