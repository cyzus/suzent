import { describe, expect, it } from 'vitest';

import { CELESTIAL_KINDS, celestialDigest, celestialSvg } from './celestialAvatar';

const withoutIds = (svg: string): string => svg.replace(/\b(ht|c|m|f)\d+\b/g, 'ID');

describe('celestial avatar', () => {
  it('draws the same picture for the same key', async () => {
    const key = '08011220' + 'ab'.repeat(32);
    const first = celestialSvg(await celestialDigest(key));
    const second = celestialSvg(await celestialDigest(key));

    expect(withoutIds(first)).toBe(withoutIds(second));
    expect(first.startsWith('<svg')).toBe(true);
  });

  it('draws different pictures for different keys', async () => {
    const a = celestialSvg(await celestialDigest('08011220' + '01'.repeat(32)));
    const b = celestialSvg(await celestialDigest('08011220' + '02'.repeat(32)));

    expect(withoutIds(a)).not.toBe(withoutIds(b));
  });

  it('renders every kind as well-formed SVG', async () => {
    const digest = await celestialDigest('08011220' + 'cd'.repeat(32));
    for (let kind = 0; kind < CELESTIAL_KINDS.length; kind++) {
      const svg = celestialSvg(digest, kind);
      expect(svg).not.toContain('NaN');
      expect(svg).not.toContain('undefined');
      expect(svg.match(/<svg/g)).toHaveLength(1);
      expect(svg.endsWith('</svg>')).toBe(true);
    }
  });

  it('hashes the key bytes with the "sky" prefix', async () => {
    const key = '08011220' + '00'.repeat(32);
    const bytes = new Uint8Array([
      ...new TextEncoder().encode('sky'),
      8,
      1,
      18,
      32,
      ...new Uint8Array(32),
    ]);
    const expected = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));

    expect(await celestialDigest(key)).toEqual(expected);
  });
});
