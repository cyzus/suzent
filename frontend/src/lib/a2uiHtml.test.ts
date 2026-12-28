import { describe, expect, it } from 'vitest';
import { A2UI_HTML_CSP, buildHtmlDocument, htmlContentHeight } from './a2uiHtml';

describe('HTML canvas documents', () => {
  it('accepts long articles without the old 4000px cutoff', () => {
    expect(htmlContentHeight(7200.2)).toBe(7201);
    expect(htmlContentHeight(12)).toBe(40);
  });

  it.each([NaN, Infinity, -Infinity, 0, -1, '600', null, undefined])(
    'rejects invalid resize data: %s',
    (height) => expect(htmlContentHeight(height)).toBeNull()
  );

  it('keeps fixed-height applications in their own document mode', () => {
    const html = '<main style="height:100vh;overflow:auto">App</main>';
    const doc = buildHtmlDocument(html, false);
    expect(doc).not.toMatch(/<!doctype/i);
    expect(doc.endsWith(html)).toBe(true);
  });

  it('injects strict CSP, design tokens, and scrollbar styles right after the doctype', () => {
    const doc = buildHtmlDocument('<!DOCTYPE html><html><body>News</body></html>', false);
    expect(doc).toMatch(
      /^<!DOCTYPE html>\n<meta http-equiv="Content-Security-Policy" content="[^"]*connect-src 'none'[^"]*">\n<style>[^]*--suzent-fg:[^]*::-webkit-scrollbar-thumb/
    );
    expect(doc).toContain(`content="${A2UI_HTML_CSP}"`);
    expect(buildHtmlDocument('<p>News</p>', true)).toMatch(
      /^<!DOCTYPE html>\n<meta http-equiv="Content-Security-Policy"/
    );
  });

  it('embeds the initial host theme and listens for live a2ui:theme updates', () => {
    const darkDoc = buildHtmlDocument('<p>Hi</p>', true, 'dark');
    expect(darkDoc).toContain("applyTheme('dark')");
    expect(darkDoc).toContain(':root[data-theme="dark"]');
    expect(darkDoc).toContain("data.type === 'a2ui:theme'");
  });

  it('uses standards mode for fragments without duplicating an existing doctype', () => {
    expect(buildHtmlDocument('<p>News</p>', true)).toMatch(/^<!DOCTYPE html>/);
    expect(
      buildHtmlDocument('<!DOCTYPE html><html><body>News</body></html>', true).match(/<!doctype/gi)
    ).toHaveLength(1);
  });
});
