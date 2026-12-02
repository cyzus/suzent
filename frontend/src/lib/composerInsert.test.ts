import { describe, expect, it } from 'vitest';
import {
  FILE_REFERENCE_MIME,
  formatQuote,
  ownsComposerInsert,
  splitMath,
  splitQuotes,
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

  it('drops blank lines and trailing spaces', () => {
    expect(formatQuote('\n\na\r\n\r\nb  \n\n')).toBe('> a\n> b\n\n');
  });

  it('turns non-breaking spaces into plain ones', () => {
    expect(formatQuote('a\u00a0b')).toBe('> a b\n\n');
  });

  it('returns nothing for a whitespace-only selection', () => {
    expect(formatQuote(' \n\t\n')).toBe('');
  });
});

describe('splitQuotes', () => {
  it('separates leading quotes from the question under them', () => {
    expect(splitQuotes('> a\n> b\n\nWhy?')).toEqual([
      { quote: true, text: 'a\nb' },
      { quote: false, text: 'Why?' },
    ]);
  });

  it('keeps several quotes apart and leaves plain messages alone', () => {
    expect(splitQuotes('> a\n\n> b\n\nok')).toEqual([
      { quote: true, text: 'a' },
      { quote: true, text: 'b' },
      { quote: false, text: 'ok' },
    ]);
    expect(splitQuotes('a > b\nc')).toEqual([{ quote: false, text: 'a > b\nc' }]);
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

describe('splitMath', () => {
  it('finds inline and display formulas', () => {
    expect(splitMath('so $E = mc^2$ and $$\\sqrt{\\pi}$$.')).toEqual([
      { kind: 'text', text: 'so ' },
      { kind: 'inline', tex: 'E = mc^2' },
      { kind: 'text', text: ' and ' },
      { kind: 'display', tex: '\\sqrt{\\pi}' },
      { kind: 'text', text: '.' },
    ]);
  });

  it('keeps escaped dollar signs inside a formula and outside one', () => {
    expect(splitMath('see $\\text{cost: \\$5}$ now')).toEqual([
      { kind: 'text', text: 'see ' },
      { kind: 'inline', tex: '\\text{cost: \\$5}' },
      { kind: 'text', text: ' now' },
    ]);
    expect(splitMath('$$a \\$ b$$')).toEqual([{ kind: 'display', tex: 'a \\$ b' }]);
    expect(splitMath('pay \\$5 or \\$6')).toEqual([{ kind: 'text', text: 'pay \\$5 or \\$6' }]);
  });

  it('leaves prices and lone dollar signs as text', () => {
    expect(splitMath('costs $5 and $10 today')).toEqual([
      { kind: 'text', text: 'costs $5 and $10 today' },
    ]);
    expect(splitMath('plain')).toEqual([{ kind: 'text', text: 'plain' }]);
  });
});
