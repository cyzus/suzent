import { describe, expect, it } from 'vitest';
import {
  FILE_REFERENCE_MIME,
  formatQuote,
  ownsComposerInsert,
  quoteSeparator,
  readFileReference,
  writeFileReference,
} from './composerInsert';

function fakeTransfer(): DataTransfer {
  const store = new Map<string, string>();
  return {
    get types() {
      return Array.from(store.keys());
    },
    setData: (type: string, value: string) => void store.set(type, value),
    getData: (type: string) => store.get(type) ?? '',
    effectAllowed: 'all',
  } as unknown as DataTransfer;
}

function fakeWindow(kind: 'main' | 'embedded'): Element {
  const root = {
    getAttribute: () => kind,
    closest: () => root,
  } as unknown as Element;
  return root;
}

function inside(root: Element | null): Element {
  return { closest: () => root } as unknown as Element;
}

describe('formatQuote', () => {
  it('prefixes each line and leaves a blank line to type under', () => {
    expect(formatQuote('first\nsecond')).toBe('> first\n> second\n\n');
  });

  it('keeps inner blank lines inside the quote and trims the outer ones', () => {
    expect(formatQuote('\n\na\r\n\r\nb  \n\n')).toBe('> a\n>\n> b\n\n');
  });

  it('turns non-breaking spaces into plain ones', () => {
    expect(formatQuote('a b')).toBe('> a b\n\n');
  });

  it('returns nothing for a whitespace-only selection', () => {
    expect(formatQuote(' \n\t\n')).toBe('');
  });
});

describe('quoteSeparator', () => {
  it('starts the quote on its own paragraph', () => {
    expect(quoteSeparator('')).toBe('');
    expect(quoteSeparator('hello')).toBe('\n\n');
    expect(quoteSeparator('hello\n')).toBe('\n');
    expect(quoteSeparator('hello\n\n')).toBe('');
  });
});

describe('file reference drag data', () => {
  it('round-trips through a DataTransfer and offers the path as plain text', () => {
    const data = fakeTransfer();
    writeFileReference(data, { path: '/workspace/a.md', name: 'a.md', isDir: false });
    expect(data.getData('text/plain')).toBe('/workspace/a.md');
    expect(data.effectAllowed).toBe('copy');
    expect(readFileReference(data)).toEqual({
      path: '/workspace/a.md',
      name: 'a.md',
      isDir: false,
    });
  });

  it('ignores drags without a reference or with a malformed one', () => {
    const plain = fakeTransfer();
    plain.setData('text/plain', 'hi');
    expect(readFileReference(plain)).toBeNull();
    const broken = fakeTransfer();
    broken.setData(FILE_REFERENCE_MIME, '{not json');
    expect(readFileReference(broken)).toBeNull();
    expect(readFileReference(null)).toBeNull();
  });
});

describe('ownsComposerInsert', () => {
  it('routes a request to the chat window it came from', () => {
    const main = fakeWindow('main');
    const peek = fakeWindow('embedded');
    expect(ownsComposerInsert(inside(main), inside(main))).toBe(true);
    expect(ownsComposerInsert(inside(main), inside(peek))).toBe(false);
    expect(ownsComposerInsert(inside(peek), inside(peek))).toBe(true);
  });

  it('sends requests from outside any chat window to the main composer only', () => {
    const outside = inside(null);
    expect(ownsComposerInsert(inside(fakeWindow('main')), outside)).toBe(true);
    expect(ownsComposerInsert(inside(fakeWindow('embedded')), outside)).toBe(false);
  });
});
