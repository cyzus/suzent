import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { moveQueuedItem } from './moveQueuedItem';
import { QueuedMessages, type QueuedMessage } from './QueuedMessages';

beforeAll(() => vi.stubGlobal('navigator', { language: 'en', languages: ['en'] }));
afterAll(() => vi.unstubAllGlobals());

const ids = (items: { id: string }[]) => items.map((item) => item.id).join('');
const list = ['a', 'b', 'c', 'd'].map((id) => ({ id }));

describe('moveQueuedItem', () => {
  it('moves an item up', () => {
    expect(ids(moveQueuedItem(list, 'c', 0))).toBe('cabd');
    expect(ids(moveQueuedItem(list, 'c', 1))).toBe('acbd');
  });

  it('moves an item down, counting slots before the move', () => {
    expect(ids(moveQueuedItem(list, 'a', 2))).toBe('bacd');
    expect(ids(moveQueuedItem(list, 'a', 4))).toBe('bcda');
  });

  it('returns the same list when the slot leaves the item in place', () => {
    expect(moveQueuedItem(list, 'b', 1)).toBe(list);
    expect(moveQueuedItem(list, 'b', 2)).toBe(list);
    expect(moveQueuedItem(list, 'z', 0)).toBe(list);
  });

  it('clamps slots outside the list', () => {
    expect(ids(moveQueuedItem(list, 'b', -3))).toBe('bacd');
    expect(ids(moveQueuedItem(list, 'b', 99))).toBe('acdb');
  });
});

describe('QueuedMessages', () => {
  const item = (id: string): QueuedMessage => ({ id, text: id, fileMentions: [], files: [] });
  const render = (items: QueuedMessage[]) =>
    renderToStaticMarkup(
      <I18nProvider>
        <QueuedMessages
          items={items}
          onSteer={vi.fn()}
          onRemove={vi.fn()}
          onClear={vi.fn()}
          onMove={vi.fn()}
          onEdit={vi.fn()}
        />
      </I18nProvider>
    );

  it('shows a drag handle only when there is something to reorder', () => {
    expect(render([item('a')])).not.toContain('draggable');
    const markup = render([item('a'), item('b')]);
    expect(markup.match(/draggable="true"/g)).toHaveLength(2);
    expect(markup).toContain('Reorder message 2 of 2');
  });

  it('offers an edit action on every queued message', () => {
    const markup = render([item('a'), item('b')]);
    expect(markup.match(/aria-label="Edit this message"/g)).toHaveLength(2);
  });
});
