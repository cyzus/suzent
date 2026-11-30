import { describe, expect, it } from 'vitest';
import { ComposerDraftStore, NEW_CHAT_DRAFT_KEY } from './composerDrafts';

describe('ComposerDraftStore', () => {
  it('keeps each chat draft apart', () => {
    const store = new ComposerDraftStore<string>();
    store.write('a', { input: 'hello a' });
    store.write('b', { input: 'hello b', mentions: ['x'] });

    expect(store.read('a').input).toBe('hello a');
    expect(store.read('b')).toEqual({ input: 'hello b', mentions: ['x'], files: [] });
    expect(store.read('c')).toEqual({ input: '', mentions: [], files: [] });
  });

  it('forgets a draft once it is emptied', () => {
    const store = new ComposerDraftStore<string>();
    store.write('a', { input: 'draft' });
    expect(store.hasUnsentWork()).toBe(true);

    store.write('a', { input: '   ' });
    expect(store.hasUnsentWork()).toBe(false);
  });

  it('moves the new-chat draft in front of the created chat', () => {
    const store = new ComposerDraftStore<string>();
    const file = new File(['x'], 'shot.png', { type: 'image/png' });
    store.write(NEW_CHAT_DRAFT_KEY, { input: 'first', files: [file] });
    store.write('chat-1', { input: 'second' });

    store.move(NEW_CHAT_DRAFT_KEY, 'chat-1');

    expect(store.read(NEW_CHAT_DRAFT_KEY).input).toBe('');
    expect(store.read('chat-1')).toEqual({ input: 'first\n\nsecond', mentions: [], files: [file] });
  });

  it('does not prepend blank lines when moving a file-only draft onto text', () => {
    const store = new ComposerDraftStore<string>();
    const file = new File(['x'], 'shot.png', { type: 'image/png' });
    store.write(NEW_CHAT_DRAFT_KEY, { files: [file] });
    store.write('chat-1', { input: 'second' });

    store.move(NEW_CHAT_DRAFT_KEY, 'chat-1');

    expect(store.read('chat-1')).toEqual({ input: 'second', mentions: [], files: [file] });
  });
});
