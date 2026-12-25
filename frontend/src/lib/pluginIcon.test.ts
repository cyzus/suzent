import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { isDarkMonochromeIcon } from './pluginIcon';

const uri = (svg: string): string => `data:image/svg+xml;base64,${btoa(svg)}`;
const bundled = (id: string): string =>
  uri(readFileSync(new URL(`../../../plugins/${id}/icon.svg`, import.meta.url), 'latin1'));

describe('isDarkMonochromeIcon', () => {
  it.each(['github', 'notion'])('finds the near-black %s mark', (id) => {
    expect(isDarkMonochromeIcon(bundled(id))).toBe(true);
  });

  it.each(['cloudflare', 'discord', 'feishu', 'linear', 'stripe', 'telegram'])(
    'leaves the coloured %s mark alone',
    (id) => {
      expect(isDarkMonochromeIcon(bundled(id))).toBe(false);
    }
  );

  it('treats an SVG with no colour of its own as black', () => {
    expect(isDarkMonochromeIcon(uri('<svg><path d="M0 0h1"/></svg>'))).toBe(true);
    expect(isDarkMonochromeIcon(uri('<svg fill="none" stroke="currentColor"/>'))).toBe(true);
  });

  it('leaves mixed colours, gradients and other formats alone', () => {
    expect(isDarkMonochromeIcon(uri('<svg fill="#000"><path fill="#fff"/></svg>'))).toBe(false);
    expect(isDarkMonochromeIcon(uri('<svg fill="url(#a)"/>'))).toBe(false);
    expect(isDarkMonochromeIcon('data:image/png;base64,AAAA')).toBe(false);
  });
});
