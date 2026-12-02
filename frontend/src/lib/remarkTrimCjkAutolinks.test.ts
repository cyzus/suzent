import { describe, expect, it } from 'vitest';
import { splitBareAutolink } from './remarkTrimCjkAutolinks';

describe('splitBareAutolink', () => {
  it('splits trailing full-width CJK punctuation and prose from bare URLs', () => {
    expect(splitBareAutolink('https://github.com/cyzus/suzent/pull/907（分支')).toEqual([
      'https://github.com/cyzus/suzent/pull/907',
      '（分支',
    ]);
    expect(splitBareAutolink('https://example.com/docs，见下文。')).toEqual([
      'https://example.com/docs',
      '，见下文。',
    ]);
    expect(splitBareAutolink('https://example.com/a/b【备注】')).toEqual([
      'https://example.com/a/b',
      '【备注】',
    ]);
    expect(splitBareAutolink('www.example.com（官网）')).toEqual(['www.example.com', '（官网）']);
  });

  it('splits directly attached CJK prose after an ASCII URL while preserving valid CJK path/query segments', () => {
    expect(splitBareAutolink('https://github.com/cyzus/suzent/pull/907的详情')).toEqual([
      'https://github.com/cyzus/suzent/pull/907',
      '的详情',
    ]);
    expect(splitBareAutolink('https://zh.wikipedia.org/wiki/人工智能（简称AI）')).toEqual([
      'https://zh.wikipedia.org/wiki/人工智能',
      '（简称AI）',
    ]);
    expect(splitBareAutolink('https://example.com/search?q=你好世界。')).toEqual([
      'https://example.com/search?q=你好世界',
      '。',
    ]);
    expect(splitBareAutolink('https://zh.wikipedia.org/wiki/人工智能')).toBeNull();
  });

  it('trims exposed trailing ASCII punctuation while keeping balanced parentheses', () => {
    expect(splitBareAutolink('https://example.com/pull/907).（注）')).toEqual([
      'https://example.com/pull/907',
      ').（注）',
    ]);
    expect(splitBareAutolink('https://example.com/a";]（注）')).toEqual([
      'https://example.com/a',
      '";]（注）',
    ]);
    expect(splitBareAutolink('https://example.com/rate50%的提升')).toEqual([
      'https://example.com/rate50%',
      '的提升',
    ]);
    expect(
      splitBareAutolink('https://en.wikipedia.org/wiki/Rust_(programming_language)（简介）')
    ).toEqual(['https://en.wikipedia.org/wiki/Rust_(programming_language)', '（简介）']);
  });

  it('leaves plain ASCII URLs untouched', () => {
    expect(splitBareAutolink('https://github.com/cyzus/suzent/pull/907')).toBeNull();
    expect(splitBareAutolink('https://example.com/foo%20bar')).toBeNull();
  });
});
