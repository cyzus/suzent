/**
 * Markdown rendering for memory content.
 *
 * Memories are stored as markdown and the notebook chunks are markdown documents —
 * headings, fenced code, tables, blockquotes. Stripping the markers (what the cards
 * used to do) turned a code block into a run-on paragraph and a heading into a
 * sentence fragment, which is most of why the list read as noise.
 *
 * Deliberately not the chat `MarkdownRenderer`: that one carries citations, file
 * navigation and Prism highlighting, none of which apply to a memory card, and its
 * type scale is sized for a chat column rather than a card footer.
 */

import React, { useMemo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import type { PluggableList } from 'unified';
import remarkGfm from 'remark-gfm';
import rehypeRaw from 'rehype-raw';
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize';

/**
 * `card` is an excerpt in a scrolling list, where an `h1` must not shout over the
 * card beside it. `document` is a whole file on its own — there the headings are
 * the only structure the reader has, so they get their real size back.
 */
type MemoryMarkdownVariant = 'card' | 'document';

interface MemoryMarkdownProps {
  content: string;
  /** Highlights every occurrence of this string, the way search results do. */
  searchQuery?: string;
  variant?: MemoryMarkdownVariant;
  className?: string;
  /**
   * In the vault browser: each link target the page writes, mapped to the vault
   * file it opens (null when no file matches). With `onOpenPage`, links that
   * resolve open that page in place instead of rendering as plain names. With
   * `onOpenPage` alone, every wikilink opens its target as written.
   */
  links?: Record<string, string | null>;
  onOpenPage?: (path: string) => void;
}

const PAGE_HREF = '#vault-page:';

/**
 * Frontmatter is metadata, not prose. It is part of a page's first chunk, and
 * rendering it leaves a rule and a run of `key: value` lines above the actual text.
 */
export function stripFrontmatter(raw: string): string {
  return raw.replace(/^\uFEFF?---\s*\n[\s\S]*?\n---\s*(\n|$)/, '').trimStart();
}

/**
 * `[[Page]]` and `[[Page|label]]` are Obsidian's link syntax, which markdown does
 * not know. There is nowhere to navigate to from a card, so they render as the name
 * they refer to rather than as raw brackets.
 */
function renderWikiLinks(raw: string): string {
  return raw.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_m, target, label) =>
    String(label || target).trim()
  );
}

/**
 * `[[Page#Heading|label]]` as a link the `a` renderer opens in the browser. Without
 * a `links` map (a core memory file), the target goes through as written and the
 * vault browser resolves it against its file list.
 */
function linkWikiLinks(raw: string, links?: Record<string, string | null>): string {
  return raw.replace(/(!?)\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_m, embed, target, label) => {
    const text = String(label || target).trim();
    const name = String(target).split('#')[0].trim();
    const resolved = links ? links[name] : name;
    if (embed || !resolved) return text;
    return `[${text.replace(/[[\]]/g, '\\$&')}](${PAGE_HREF}${encodeURIComponent(resolved)})`;
  });
}

/**
 * `> [!info] Title` opens an Obsidian callout. Markdown would show the marker as
 * text, so the title (or the callout's kind) becomes the quote's bold first line.
 */
function renderCallouts(raw: string): string {
  return raw.replace(
    /^(>\s*)\[!([\w-]+)\][+-]?[ \t]*(.*)$/gm,
    (_m, quote: string, kind: string, title: string) =>
      `${quote}**${(title.trim() || kind.charAt(0).toUpperCase() + kind.slice(1)).replace(/\*/g, '\\*')}**\n>`
  );
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

type HastNode = {
  type: string;
  value?: string;
  tagName?: string;
  properties?: Record<string, unknown>;
  children?: HastNode[];
};

/**
 * Wrap search matches in `<mark>` at the tree level rather than in the source.
 *
 * Highlighting the markdown string before parsing would let a query like `#` or `*`
 * inject syntax and change how the document renders. Doing it on the parsed tree
 * means a match can only ever become a `mark` around the text that matched.
 */
function rehypeHighlight(query?: string) {
  return () => (tree: HastNode) => {
    const needle = query?.trim();
    if (!needle) return;
    const pattern = new RegExp(`(${escapeRegExp(needle)})`, 'gi');

    const walk = (node: HastNode) => {
      if (!node.children) return;
      const next: HastNode[] = [];
      for (const child of node.children) {
        if (child.type === 'text' && child.value && pattern.test(child.value)) {
          pattern.lastIndex = 0;
          for (const part of child.value.split(pattern)) {
            if (!part) continue;
            next.push(
              part.toLowerCase() === needle.toLowerCase()
                ? {
                    type: 'element',
                    tagName: 'mark',
                    properties: {
                      className: ['bg-brutal-yellow', 'text-brutal-black', 'font-bold', 'px-0.5'],
                    },
                    children: [{ type: 'text', value: part }],
                  }
                : { type: 'text', value: part }
            );
          }
          continue;
        }
        // Never descend into code: a query matching a keyword would otherwise
        // splice an element into a block that is supposed to be verbatim.
        if (child.tagName !== 'code' && child.tagName !== 'pre') walk(child);
        next.push(child);
      }
      node.children = next;
    };

    walk(tree);
  };
}

/**
 * Obsidian tables use `<br>` for a line break inside a cell — a markdown table row
 * cannot contain a newline, so there is no other way to write one. Without raw HTML
 * enabled those tags render as the literal text "<br>" mid-sentence.
 *
 * Raw HTML in indexed content is not automatically the user's own writing: vault
 * pages are built from web research and pasted material. So it is sanitized, and the
 * highlight plugin runs *after* the sanitizer — otherwise its `<mark>` would be
 * stripped along with everything else the content might have tried to inject.
 */
const SANITIZE_SCHEMA = {
  ...defaultSchema,
  attributes: {
    ...defaultSchema.attributes,
    // Class names come from the component map below, never from the content.
    '*': (defaultSchema.attributes?.['*'] || []).filter((a) => a !== 'className'),
  },
};

/** Heading sizes are the only thing the two variants disagree about. */
const HEADINGS: Record<MemoryMarkdownVariant, string[]> = {
  card: [
    'mb-1 mt-3 font-brutal text-[15px] uppercase tracking-tight first:mt-0',
    'mb-1 mt-3 font-bold text-[14px] tracking-tight first:mt-0',
    'mb-1 mt-2 font-bold text-[13px] uppercase tracking-wide text-neutral-600 dark:text-neutral-400 first:mt-0',
    'mb-1 mt-2 font-bold text-[13px] first:mt-0',
  ],
  document: [
    'mb-2 mt-5 font-brutal text-xl uppercase tracking-tight first:mt-0',
    'mb-2 mt-5 border-b border-neutral-200 pb-1 font-bold text-base tracking-tight dark:border-zinc-700 first:mt-0',
    'mb-1 mt-4 font-bold text-[15px] tracking-tight first:mt-0',
    'mb-1 mt-3 font-bold text-xs uppercase tracking-wide text-neutral-600 dark:text-neutral-400 first:mt-0',
  ],
};

/** Everything that renders the same at either scale. */
const SHARED: Components = {
  p: ({ children }) => <p className="mb-2 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="mb-2 list-disc space-y-0.5 pl-5 last:mb-0">{children}</ul>,
  ol: ({ children }) => (
    <ol className="mb-2 list-decimal space-y-0.5 pl-5 last:mb-0">{children}</ol>
  ),
  li: ({ children }) => <li className="leading-6">{children}</li>,
  a: ({ children, href }) => (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="underline decoration-neutral-400 underline-offset-2 hover:decoration-brutal-black dark:hover:decoration-white"
    >
      {children}
    </a>
  ),
  blockquote: ({ children }) => (
    <blockquote className="mb-2 border-l-3 border-brutal-black pl-3 text-neutral-600 dark:border-white/40 dark:text-neutral-400 last:mb-0">
      {children}
    </blockquote>
  ),
  code: ({ className, children }) => {
    // react-markdown gives inline code no language class and no `pre` parent.
    const isBlock = /language-/.test(className || '');
    if (isBlock) {
      return <code className="font-mono text-[12px] leading-5">{children}</code>;
    }
    return (
      <code className="border border-neutral-300 bg-neutral-100 px-1 font-mono text-[12px] dark:border-zinc-600 dark:bg-zinc-900">
        {children}
      </code>
    );
  },
  pre: ({ children }) => (
    <pre className="mb-2 overflow-x-auto border border-neutral-200 bg-neutral-50 p-2 dark:border-zinc-700 dark:bg-zinc-900 last:mb-0">
      {children}
    </pre>
  ),
  // Wide tables scroll inside the card instead of stretching it.
  table: ({ children }) => (
    <div className="mb-2 overflow-x-auto last:mb-0">
      <table className="w-full border-collapse text-[12px]">{children}</table>
    </div>
  ),
  th: ({ children }) => (
    <th className="border border-neutral-200 px-1.5 py-0.5 text-left font-bold dark:border-zinc-700">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="border border-neutral-300 px-1.5 py-0.5 dark:border-zinc-700">{children}</td>
  ),
  hr: () => <hr className="my-3 border-t-2 border-neutral-200 dark:border-zinc-700" />,
  img: ({ src, alt }) => (
    <img
      src={src}
      alt={alt}
      className="my-2 max-w-full border border-neutral-200 dark:border-zinc-700"
    />
  ),
};

function componentsFor(variant: MemoryMarkdownVariant): Components {
  const [h1, h2, h3, h4] = HEADINGS[variant];
  return {
    ...SHARED,
    h1: ({ children }) => <h1 className={h1}>{children}</h1>,
    h2: ({ children }) => <h2 className={h2}>{children}</h2>,
    h3: ({ children }) => <h3 className={h3}>{children}</h3>,
    // Anything deeper than h4 is rare enough that it shares h4's treatment.
    h4: ({ children }) => <h4 className={h4}>{children}</h4>,
    h5: ({ children }) => <h5 className={h4}>{children}</h5>,
    h6: ({ children }) => <h6 className={h4}>{children}</h6>,
  };
}

export const MemoryMarkdown: React.FC<MemoryMarkdownProps> = ({
  content,
  searchQuery,
  variant = 'card',
  className = '',
  links,
  onOpenPage,
}) => {
  const prepared = useMemo(() => {
    const body = renderCallouts(stripFrontmatter(content));
    return onOpenPage ? linkWikiLinks(body, links) : renderWikiLinks(body);
  }, [content, links, onOpenPage]);
  // Order matters: raw -> sanitize -> highlight. The highlighter's `<mark>` is
  // added after sanitizing, or its classNames would be stripped with the rest.
  const plugins: PluggableList = useMemo(
    () => [rehypeRaw, [rehypeSanitize, SANITIZE_SCHEMA], rehypeHighlight(searchQuery)],
    [searchQuery]
  );
  const components = useMemo(() => {
    const base = componentsFor(variant);
    if (!onOpenPage) return base;
    const external = SHARED.a as React.FC<{ href?: string; children?: React.ReactNode }>;
    return {
      ...base,
      a: ({ href, children }: { href?: string; children?: React.ReactNode }) => {
        const target = href?.startsWith(PAGE_HREF)
          ? decodeURIComponent(href.slice(PAGE_HREF.length))
          : href
            ? links?.[href]
            : null;
        if (!target) return external({ href, children });
        return (
          <button
            type="button"
            onClick={() => onOpenPage(target)}
            title={target}
            className="font-medium text-brutal-blue underline decoration-brutal-blue/50 underline-offset-2 hover:decoration-brutal-blue dark:text-sky-300"
          >
            {children}
          </button>
        );
      },
    } as Components;
  }, [variant, links, onOpenPage]);

  return (
    <div
      className={`memory-md wrap-break-word ${variant === 'document' ? 'text-[14px] leading-6' : 'text-[15px] leading-7'} ${className}`}
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={plugins} components={components}>
        {prepared}
      </ReactMarkdown>
    </div>
  );
};
