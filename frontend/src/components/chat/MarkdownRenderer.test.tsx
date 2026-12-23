import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import { usePullRequestStatusStore } from '../../lib/pullRequestStatus';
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

  afterEach(() => {
    usePullRequestStatusStore.getState().clear();
  });

  it('stops bare GFM autolinks before trailing CJK punctuation and attached Chinese prose', () => {
    const html = render(
      '- **PR**：https://github.com/cyzus/suzent/pull/907（分支 `fix/composer-bottom-spacing`）\n' +
        '- 详情：https://github.com/cyzus/suzent/pull/907的说明\n' +
        '- 维基：https://zh.wikipedia.org/wiki/人工智能（简介）\n' +
        '- 显式：[查看](https://example.com/path?q=中文) 和 `https://example.com/code（不变）`'
    );

    expect(html).toMatch(
      /href="https:\/\/github\.com\/cyzus\/suzent\/pull\/907"[^>]*>.*?suzent#907.*?<\/a>（分支/
    );
    expect(html).toMatch(
      /href="https:\/\/github\.com\/cyzus\/suzent\/pull\/907"[^>]*>.*?suzent#907.*?<\/a>的说明/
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

  it('renders GitHub pull request links as inline chips enriched with existing PR status', () => {
    usePullRequestStatusStore.getState().upsertPullRequests([
      {
        number: 1182,
        title: 'feat(acp): add Antigravity ACP agent',
        state: 'MERGED',
        url: 'https://github.com/cyzus/suzent/pull/1182',
        owner: 'cyzus',
        repo: 'suzent',
      },
      {
        number: 1190,
        title: 'fix: polish inline file chips',
        state: 'OPEN',
        url: 'https://github.com/cyzus/suzent/pull/1190',
        owner: 'cyzus',
        repo: 'suzent',
        ci_status: 'PASSING',
        ci_passed: 4,
        ci_total: 4,
      },
      {
        number: 1191,
        title: 'chore: superseded experiment',
        state: 'CLOSED',
        url: 'https://github.com/cyzus/suzent/pull/1191',
        owner: 'cyzus',
        repo: 'suzent',
      },
    ]);

    const html = render(
      '- 已合入：https://github.com/cyzus/suzent/pull/1182\n' +
        '- 进行中：[查看 PR #1190](https://github.com/cyzus/suzent/pull/1190)\n' +
        '- 已关闭：https://github.com/cyzus/suzent/pull/1191\n' +
        '- 未知状态：https://github.com/cyzus/suzent/pull/9999/files\n' +
        '- 行内代码：`https://github.com/cyzus/suzent/pull/1182`'
    );

    expect(html).toContain('data-pr-chip="cyzus/suzent#1182"');
    expect(html).toContain('data-pr-state="merged"');
    expect(html).toContain('data-pr-icon="merged"');
    expect(html).toContain('bg-purple-50/75');
    expect(html).toContain('#1182');
    expect(html).toContain('feat(acp): add Antigravity ACP agent');

    expect(html).toContain('data-pr-chip="cyzus/suzent#1190"');
    expect(html).toContain('data-pr-state="open"');
    expect(html).toContain('bg-emerald-50/75');
    expect(html).toContain('查看 PR #1190');
    expect(html).toContain('bg-emerald-600');

    expect(html).toContain('data-pr-chip="cyzus/suzent#1191"');
    expect(html).toContain('data-pr-state="closed"');
    expect(html).toContain('bg-rose-50/75');

    expect(html).toContain('data-pr-chip="cyzus/suzent#9999"');
    expect(html).toContain('data-pr-state="unknown"');
    expect(html).toContain('suzent#9999/files');

    expect(html).toMatch(/<code[^>]*>https:\/\/github\.com\/cyzus\/suzent\/pull\/1182<\/code>/);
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
    expect(html).toContain('bg-neutral-200/55');
    expect(html).toContain('dark:bg-zinc-800/90');
    expect(html).toContain('before:content-none');
    expect(html).toContain('after:content-none');
    expect(html).not.toContain('bg-brutal-yellow');
    expect(html).not.toContain('break-all');
  });

  it('renders inline file and folder links as calm hairline chips with extension-specific icons', () => {
    const html = render(
      '修改了 [registry.py](file:///d:/workspace/suzent/src/suzent/acp/registry.py)、[McpServeCard.tsx](file:///d:/workspace/suzent/frontend/src/McpServeCard.tsx)、[en.ts](file:///d:/workspace/suzent/frontend/src/en.ts) 和 [acp](file:///d:/workspace/suzent/src/suzent/acp/)。'
    );

    expect(html).toContain('<button type="button"');
    expect(html).toContain('registry.py');
    expect(html).toContain('data-file-icon="python"');
    expect(html).toContain('data-file-icon="react"');
    expect(html).toContain('data-file-icon="typescript"');
    expect(html).toContain('data-file-icon="folder"');
    expect(html).toContain('align-[-0.18em]');
    expect(html).not.toContain('bg-brutal-yellow');
    expect(html).not.toContain('border-brutal-black');
    expect(html).not.toContain('shadow-brutal-sm');
  });

  it('keeps external links calm and preserves original heading casing', () => {
    const html = render(
      '## 2. 外部 CLI 对话支持（本地 transcript 导入）\n\n查看 [文档](https://example.com/docs)。\n\n> 引用说明'
    );

    expect(html).toContain('<h2');
    expect(html).not.toContain('uppercase');
    expect(html).not.toContain('font-brutal');
    expect(html).toContain('dark:text-sky-400');
    expect(html).not.toContain('hover:bg-brutal-yellow');
    expect(html).toContain('border-l-2 border-neutral-300 dark:border-zinc-600');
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

  it('renders inline ```a2ui blocks seamlessly inside prose without tool calls', () => {
    const md = [
      'Here is the comparison:',
      '',
      '```a2ui',
      JSON.stringify({
        type: 'columns',
        children: [
          { type: 'metric', label: 'Seattle', value: '53°F' },
          { type: 'metric', label: 'Portland', value: '56°F', delta: '+3°F', trend: 'up' },
        ],
      }),
      '```',
      '',
      'Portland wins for sunshine.',
    ].join('\n');

    const html = render(md);

    expect(html).toContain('Here is the comparison:');
    expect(html).toContain('53°F');
    expect(html).toContain('+3°F');
    expect(html).toContain('Portland wins for sunshine.');
    expect(html).not.toContain('&quot;type&quot;:&quot;columns&quot;');
  });

  it('progressively renders partial ```a2ui blocks while streaming and falls back when broken after stream ends', () => {
    const partialMd = [
      'Streaming live:',
      '',
      '```a2ui',
      '{"type":"columns","children":[{"type":"metric","label":"Seattle","value":"53°F"},{"type":"metric","label":"Portla',
    ].join('\n');

    const streamingHtml = renderToStaticMarkup(
      <I18nProvider>
        <MarkdownRenderer content={partialMd} isStreaming />
      </I18nProvider>
    );
    expect(streamingHtml).toContain('Seattle');
    expect(streamingHtml).toContain('53°F');

    const brokenFinishedHtml = render('```a2ui\n{not valid json\n```');
    expect(brokenFinishedHtml).toContain('{not valid json');
  });
});
