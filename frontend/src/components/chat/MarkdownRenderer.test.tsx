import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { MarkdownRenderer } from './MarkdownRenderer';

function render(
  content: string,
  props: Partial<React.ComponentProps<typeof MarkdownRenderer>> = {}
): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <MarkdownRenderer content={content} onFileClick={() => undefined} {...props} />
    </I18nProvider>
  );
}

vi.mock('dompurify', () => ({ default: { sanitize: (html: string) => html } }));

describe('MarkdownRenderer', () => {
  it('renders bracket-delimited display math from model replies', () => {
    const html = render(String.raw`渲染效果：
\[
(13-13)\times 11+4!=24
\]`);
    expect(html).toContain('class="katex-display"');
    expect(html).toContain('×');
  });

  it('renders parenthesized inline math', () => {
    const html = render(String.raw`Formula: \(\frac{a}{b}\) done.`);
    expect(html).toContain('<mfrac>');
    expect(html).not.toContain('class="katex-display"');
  });

  it('preserves LaTeX delimiters inside code and escaped delimiters', () => {
    const html = render('`\\(x\\)`\n\n```text\n\\[x\\]\n```\n\n\\\\(x\\\\)');
    expect(html).not.toContain('class="katex"');
    expect(html).toContain('\\(x\\)');
    expect(html).toContain('\\[x\\]');
  });

  it('renders inline and display math with accessible MathML', () => {
    const html = render('Energy: $E = mc^2$\n\n$$\n\\frac{a}{b}\n$$');

    expect(html).toContain('class="katex"');
    expect(html).toContain('class="katex-display"');
    expect(html).toContain('<math');
    expect(html).toContain('<mfrac>');
  });

  it('leaves math inside code and escaped dollar signs unchanged', () => {
    const html = render('`$x^2$`\n\n```text\n$$x^2$$\n```\n\nCost: \\$5');

    expect(html).not.toContain('class="katex"');
    expect(html).toContain('$x^2$');
    expect(html).toContain('Cost: $5');
  });

  it('keeps prices readable alongside inline math', () => {
    const html = render('Prices: $100 and $200. Formula: $x^2$. Also $123+4$.');
    const singlePrice = render('Price: $100.');

    expect(html).toContain('$100 and $200');
    expect(html).toContain('class="katex"');
    expect(html).not.toContain('100and');
    expect(singlePrice).toContain('$100');
    expect(singlePrice).not.toContain('class="katex"');
  });

  it('keeps invalid math readable without breaking the message', () => {
    const html = render('Before $\\invalidcommand{x}$ after');

    expect(html).toContain('\\invalidcommand');
    expect(html).toContain('Before');
    expect(html).toContain('after');
  });

  it('uses nested markdown link text for file buttons', () => {
    const html = render(
      '已完成深度调研，并整理成文档：[`docs/paper/RELATED_WORK_RESEARCH.md`](file:///D:/workspace/enoxian/docs/paper/RELATED_WORK_RESEARCH.md)'
    );

    expect(html).toContain('docs/paper/RELATED_WORK_RESEARCH.md');
    expect(html).not.toContain('[object Object]');
  });

  it('keeps a fence with an unlisted language inside an outer fence', () => {
    const html = render(
      '- wrapped as:\n  ```markdown\n  # Core Memory Update\n  ...\n  ```diff\n  {diff}\n  ```\n  ```'
    );

    expect(html).toContain('{diff}');
    expect(html).toContain('```diff');
    expect(html).not.toMatch(/<p[^>]*>\{diff\}<\/p>/);
    expect(html).not.toContain('[object Object]');
  });

  it('renders an empty code block as empty', () => {
    const html = render('```\n```');

    expect(html).toContain('<pre');
    expect(html).not.toContain('[object Object]');
  });

  it('uses sidebar-sized headings in compact streaming mode', () => {
    const html = render('# Project context', { isStreaming: true, compact: true });

    expect(html).toContain('markdown-compact');
    expect(html).toBe(render('# Project context', { compact: true }));
  });
  it.each([
    '# Heading\nBody without a blank line',
    '*emphasis* and **bold** and ~~deleted~~',
    '- parent\n  - child\n\n1. first\n2. second',
    '> quoted text\n\n---',
    '[website](https://example.com) and [file](file:///workspace/test.txt)',
    '| Left | Right |\n| :--- | ---: |\n| one | two |',
    '```python\nprint("hello")\n```',
    '```python\nprint("partial")',
    'Inline $x^2$ and display:\n\n$$\n\\sum_{i=1}^{n} i\n$$',
    'Partial $\\frac{x}{',
    String.raw`\[ (13-13)\times 11+4!=24 \]`,
    String.raw`Partial \(\frac{x}{`,
    '# Plan\n\nFirst paragraph.\n\n## Steps\n\n- a\n\n- b\n\nClosing **note**.',
    'Code:\n\n```ts\nconst a = 1;\n\nconst b = 2;\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nDone.',
  ])('keeps streaming and completed markup identical for %s', (content) => {
    expect(render(content, { isStreaming: true })).toBe(render(content));
  });

  it('defers HTML previews until streaming finishes', () => {
    const content = '```html\n<strong>Preview</strong>\n```';
    expect(render(content, { isStreaming: true })).toContain('&lt;strong&gt;');
    expect(render(content)).toContain('<strong>Preview</strong>');
  });

  it('stops bare GFM autolinks before trailing CJK punctuation and attached Chinese prose', () => {
    const html = render(
      '- **PR**：https://github.com/cyzus/suzent/pull/907（分支 `fix/composer-bottom-spacing`）\n' +
        '- 详情：https://github.com/cyzus/suzent/pull/907的说明\n' +
        '- 维基：https://zh.wikipedia.org/wiki/人工智能（简介）\n' +
        '- 显式：[查看](https://example.com/path?q=中文) 和 `https://example.com/code（不变）`'
    );

    expect(html).toMatch(
      /href="https:\/\/github\.com\/cyzus\/suzent\/pull\/907"[^>]*>https:\/\/github\.com\/cyzus\/suzent\/pull\/907<\/a>（分支/
    );
    expect(html).toMatch(
      /href="https:\/\/github\.com\/cyzus\/suzent\/pull\/907"[^>]*>https:\/\/github\.com\/cyzus\/suzent\/pull\/907<\/a>的说明/
    );
    expect(html).toMatch(
      /href="https:\/\/zh\.wikipedia\.org\/wiki\/%E4%BA%BA%E5%B7%A5%E6%99%BA%E8%83%BD"[^>]*>https:\/\/zh\.wikipedia\.org\/wiki\/人工智能<\/a>（简介）/
    );
    expect(html).toMatch(
      /href="https:\/\/example\.com\/path\?q=%E4%B8%AD%E6%96%87"[^>]*>查看<\/a>/
    );
    expect(html).toMatch(/<code[^>]*>https:\/\/example\.com\/code（不变）<\/code>/);
    expect(html).not.toContain('%EF%BC%88');
  });

  it('handles non-BMP Unicode characters (emoji and CJK Extension B) in bare URLs before CJK punctuation', () => {
    const html = render(
      'https://example.com/🚀（发布） 和 https://zh.wikipedia.org/wiki/𠮷野家（简介）'
    );

    expect(html).toMatch(
      /href="https:\/\/example\.com\/%F0%9F%9A%80"[^>]*>https:\/\/example\.com\/🚀<\/a>（发布）/
    );
    expect(html).toMatch(
      /href="https:\/\/zh\.wikipedia\.org\/wiki\/%F0%A0%AE%B7%E9%87%8E%E5%AE%B6"[^>]*>https:\/\/zh\.wikipedia\.org\/wiki\/𠮷野家<\/a>（简介）/
    );
  });

  it('renders inline code with subdued neutral surfaces and suppresses prose backticks', () => {
    const html = render('Use `session_search` in `context_injection.py`.');

    expect(html).toContain('<code');
    expect(html).toContain('bg-neutral-200/70');
    expect(html).toContain('dark:bg-zinc-800');
    expect(html).toContain('before:content-none');
    expect(html).toContain('after:content-none');
    expect(html).not.toContain('bg-brutal-yellow');
    expect(html).not.toContain('break-all');
  });

  it('renders markdown tables with subdued headers, subtle zebra rows, and preserved alignment', () => {
    const html = render('| Name | Value |\n| :--- | ---: |\n| alpha | 1 |\n| beta | 2 |');

    expect(html).toContain('<thead class="bg-neutral-100 dark:bg-zinc-800');
    expect(html).toContain('<tbody class="divide-y');
    expect(html).toContain('text-align:right');
    expect(html).not.toContain('bg-brutal-yellow');
    expect(html).not.toContain('border-3');
  });

  it('renders fenced code blocks with subdued headers and surfaces', () => {
    const html = render('```ts\nconst x = 1;\n```');

    expect(html).toContain('bg-neutral-100 dark:bg-zinc-800');
    expect(html).toContain('text-neutral-700 dark:text-neutral-300');
    expect(html).not.toContain('dark:text-brutal-yellow');
    expect(html).not.toContain('bg-brutal-black');
  });
});
