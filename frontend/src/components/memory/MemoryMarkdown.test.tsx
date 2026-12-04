/**
 * Memory content is markdown and has to render as markdown — but the corpus it
 * renders is not clean markdown. Notebook chunks start with YAML frontmatter, carry
 * Obsidian wikilinks, and are read through a search box that highlights matches.
 * These pin the three places that intersect badly.
 */

import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { MemoryMarkdown, stripFrontmatter } from './MemoryMarkdown';

function render(content: string, searchQuery?: string): string {
  return renderToStaticMarkup(<MemoryMarkdown content={content} searchQuery={searchQuery} />);
}

describe('MemoryMarkdown', () => {
  it('renders markdown structure instead of its syntax', () => {
    const html = render('## Attention\n\n- one\n- two');

    expect(html).toContain('<h2');
    expect(html).toContain('<ul');
    expect(html).toContain('>one</li>');
    expect(html).not.toContain('## Attention');
  });

  it('drops frontmatter rather than rendering it as a rule and stray text', () => {
    const html = render('---\ntype: concept\ntags: [ai]\n---\n\nBody text.');

    expect(html).not.toContain('type: concept');
    expect(html).not.toContain('<hr');
    expect(html).toContain('Body text.');
  });

  it('leaves a mid-document thematic break alone', () => {
    // Only a *leading* fence is frontmatter; a `---` further down is a real rule.
    expect(stripFrontmatter('Intro\n\n---\n\nMore')).toBe('Intro\n\n---\n\nMore');
  });

  it('shows an Obsidian callout title instead of its marker', () => {
    const html = render('> [!info] Superseded snapshot\n> Read index instead.');

    expect(html).not.toContain('[!info]');
    expect(html).toContain('<strong>Superseded snapshot</strong>');
    expect(html).toMatch(/<p[^>]*>Read index instead\.<\/p>/);
  });

  it('names an untitled callout by its kind', () => {
    expect(render('> [!warning]\n> Careful.')).toContain('<strong>Warning</strong>');
  });

  it('makes every wikilink a page link when it can open pages but has no link map', () => {
    const html = renderToStaticMarkup(
      <MemoryMarkdown content="See [[3_Personal/Profile.md|Profile]]." onOpenPage={() => {}} />
    );

    expect(html).not.toContain('[[');
    expect(html).toContain('title="3_Personal/Profile.md"');
    expect(html).toContain('>Profile</button>');
  });

  it('shows a wikilink as the page it names, not as brackets', () => {
    const html = render('See [[2_Wiki/Attention|attention]] and [[Transformers]].');

    expect(html).toContain('attention');
    expect(html).toContain('Transformers');
    expect(html).not.toContain('[[');
  });

  it('highlights search matches', () => {
    const html = render('The **attention** mechanism.', 'attention');

    expect(html).toContain('<mark');
    expect(html).toContain('bg-brutal-yellow');
  });

  it('does not splice highlights into code, which must stay verbatim', () => {
    const html = render('```py\nattention = 1\n```', 'attention');

    expect(html).not.toContain('<mark');
  });

  it('cannot let a query change how the document parses', () => {
    // Highlighting the source string would turn this query into markdown syntax.
    const html = render('a # b', '#');

    expect(html).not.toContain('<h1');
  });

  it('renders a line break inside a table cell as a break, not as text', () => {
    // A markdown table row cannot contain a newline, so Obsidian writes `<br>`.
    const html = render(['| a | b |', '| --- | --- |', '| one<br>two | x |'].join('\n'));

    expect(html).toContain('<br');
    expect(html).not.toContain('&lt;br');
  });

  it('drops raw html that the content is not allowed to bring', () => {
    const html = render('<script>alert(1)</script><b onclick="x()">hi</b>');

    expect(html).not.toContain('<script');
    expect(html).not.toContain('onclick');
  });

  it('opens vault pages from links that resolve, in the vault browser', () => {
    const html = renderToStaticMarkup(
      <MemoryMarkdown
        content={'See [[Tea#Brewing|tea]], [[Nowhere]] and [Kai](../People/Kai.md).'}
        links={{ Tea: '2_Wiki/Tea.md', Nowhere: null, '../People/Kai.md': 'People/Kai.md' }}
        onOpenPage={() => undefined}
      />
    );

    expect(html).toContain('<button type="button" title="2_Wiki/Tea.md"');
    expect(html).toContain('>tea</button>');
    expect(html).toContain('title="People/Kai.md"');
    expect(html).toContain('Nowhere');
    expect(html).not.toContain('[[');
  });
});
