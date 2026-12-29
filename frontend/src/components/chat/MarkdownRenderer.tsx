import { ChatMarkdownImage } from '../ChatImageGallery';
import { openUrl } from '../../lib/desktop';
import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import { remarkCurrency } from '../../lib/remarkCurrency';
import { remarkLatexMath } from '../../lib/remarkLatexMath';
import { remarkTrimCjkAutolinks } from '../../lib/remarkTrimCjkAutolinks';
import rehypeKatex from 'rehype-katex';
import 'katex/dist/katex.min.css';
import { CodeBlockComponent } from './CodeBlockComponent';
import { InlineA2UIBlock } from '../a2ui/InlineA2UIBlock';
import { ClickableContent } from '../ClickableContent';
import { hasCitationMarker, renderTextWithCitations, useCitationSources } from './Citations';
import { FileExtensionIcon } from '../FileIcon';
import { isKnownExtensionlessFile } from '../../lib/fileUtils';
import { parseGitHubPullRequestUrl } from '../../lib/pullRequestStatus';
import { mentionKind } from './mentionChip';
import { PullRequestLinkChip } from './PullRequestChip';
import { useI18n } from '../../i18n';
import { getApiBase } from '../../lib/api';
import { splitStreamingBlocks } from '../../lib/streamingMarkdown';

export function sanitizeMarkdownCodeFenceLanguages(markdown: string): string {
  // Keep citation markers out of bare GFM autolinks (`https://...cite...`)
  // so remark-gfm closes the URL before the marker instead of percent-encoding
  // the marker into `href`.
  const separatedUrlCitations = markdown.replace(
    /(https?:\/\/[^\s<>()[\]\ue200\ufffc]+)(?=\ue200|\ufffc|\[\[[a-zA-Z]+:)/g,
    '$1 '
  );
  const repairedLooseUrlFences = separatedUrlCitations.replace(
    /^([ \t]{0,3})`{1,2}(https?:\/\/[^\n`]+)\n[ \t]*`{1,2}[ \t]*$/gm,
    '$1```\n$2\n$1```'
  );

  return repairedLooseUrlFences.replace(/^([ \t]{0,3}```)[ \t]*([^\n`]*)/gm, (_m, fence, info) => {
    const token =
      String(info || '')
        .trim()
        .split(/\s+/)[0] || '';
    if (!token) return fence;
    // A fence with an info string can never close a block, so dropping the info
    // string would turn an inner ```diff into the outer block's closing fence.
    const clean = token.replace(/[^a-zA-Z0-9_-]/g, '').toLowerCase();
    return `${fence}${clean || 'text'}`;
  });
}

interface MarkdownRendererProps {
  content: string;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  isStreaming?: boolean;
  compact?: boolean;
  /**
   * Draw a blinking caret after the last character while streaming.
   */
  caret?: boolean;
}

function encodePathSegments(path: string): string {
  return path
    .split('/')
    .filter(Boolean)
    .map((segment) => encodeURIComponent(segment))
    .join('/');
}

function fileUrlToPath(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'file:') return null;

    let pathname = decodeURIComponent(parsed.pathname).replace(/\\/g, '/');
    // Windows file URLs parse as /C:/path. Strip the leading slash.
    if (/^\/[a-zA-Z]:\//.test(pathname)) {
      pathname = pathname.slice(1);
    }
    return pathname;
  } catch {
    return null;
  }
}

function suzentSessionFileUrlToServeUrl(url: string): string | null {
  const path = fileUrlToPath(url);
  if (!path) return null;

  const normalized = path.replace(/\\/g, '/');
  const match = normalized.match(/(?:^|\/)sessions\/([^/]+)\/(.+)$/);
  if (!match) return null;

  const [, chatId, relativePath] = match;
  if (!chatId || !relativePath || relativePath.includes('..')) return null;

  return `${getApiBase()}/sandbox/serve/${encodeURIComponent(chatId)}/workspace/${encodePathSegments(relativePath)}`;
}

function normalizeMarkdownUrl(url: string): string {
  const trimmed = url.trim().replace(/(?:%EE%88%80|\ue200|%EF%BF%BC|\ufffc).*$/i, '');
  if (!trimmed) return '';

  if (/^file:/i.test(trimmed)) {
    // Session-workspace files are rewritten to a /sandbox/serve URL. Any other
    // file:// URL (e.g. an absolute repo path) is left intact so the `a`
    // renderer can turn it into a clickable FileButton (opened in the file view
    // via onFileClick) instead of being blanked into a dead href.
    return suzentSessionFileUrlToServeUrl(trimmed) || trimmed;
  }

  return trimmed;
}

// Reusable clickable file button component
const FileButton: React.FC<{
  path: string;
  displayName: string;
  onFileClick: (path: string, fileName: string, shiftKey?: boolean) => void;
}> = ({ path, displayName, onFileClick }) => {
  const { t } = useI18n();
  const normalizedPath = path.replace(/\\/g, '/').replace(/\/+$/, '');
  const fileName = normalizedPath.split('/').pop() || displayName;
  const isFolder = mentionKind(path) === 'folder' && !isKnownExtensionlessFile(path);

  return (
    <button
      type="button"
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onFileClick(path, fileName, e.shiftKey);
      }}
      className="group/file inline-flex max-w-full items-center gap-1 mx-[0.15em] px-1.5 py-[0.06em] align-[-0.18em] border border-neutral-300/85 dark:border-zinc-700 bg-white dark:bg-zinc-800/90 hover:border-neutral-400 hover:bg-neutral-100 dark:hover:border-zinc-500 dark:hover:bg-zinc-700/80 font-mono text-[0.84em] font-medium leading-[1.35] text-neutral-800 hover:text-neutral-950 dark:text-zinc-200 dark:hover:text-white transition-colors cursor-pointer whitespace-nowrap"
      title={t('fileLink.clickToView', { path })}
    >
      <FileExtensionIcon
        path={path}
        isFolder={isFolder}
        className="h-[1.05em] w-[1.05em] shrink-0"
      />
      <span className="min-w-0 truncate">{displayName}</span>
    </button>
  );
};

function extractCodeText(children: React.ReactNode): string {
  if (typeof children === 'string') return children;
  if (Array.isArray(children)) return children.map(extractCodeText).join('');
  if (React.isValidElement(children)) {
    return extractCodeText((children.props as { children?: React.ReactNode }).children);
  }
  return children == null || typeof children === 'boolean' ? '' : String(children);
}

function extractNodeText(children: React.ReactNode): string {
  if (typeof children === 'string' || typeof children === 'number') return String(children);
  if (Array.isArray(children)) return children.map(extractNodeText).join('');
  if (React.isValidElement(children)) {
    const props = children.props as { children?: React.ReactNode };
    return extractNodeText(props.children);
  }
  return '';
}

const MarkdownStreamingContext = React.createContext(false);
const MarkdownCompactContext = React.createContext(false);

const MarkdownCodeBlock: React.FC<{ lang: string; content: string }> = (props) => {
  const isStreaming = React.useContext(MarkdownStreamingContext);
  const isCompact = React.useContext(MarkdownCompactContext);
  const codeBlock = <CodeBlockComponent {...props} isStreaming={isStreaming} showCursor={false} />;
  if (!isCompact && (props.lang === 'a2ui' || props.lang === 'suzent-ui')) {
    return (
      <InlineA2UIBlock content={props.content} isStreaming={isStreaming} fallback={codeBlock} />
    );
  }
  return codeBlock;
};

const REMARK_PLUGINS = [
  remarkGfm,
  remarkTrimCjkAutolinks,
  remarkMath,
  remarkCurrency,
  remarkLatexMath,
];
const REHYPE_PLUGINS = [rehypeKatex];

/**
 * Block dangerous protocols while allowing standard ones. Pure, so it lives at
 * module scope: a fresh identity each render would re-run react-markdown's URL
 * pass for nothing.
 */
function safeUrlTransform(url: string): string {
  const normalizedUrl = normalizeMarkdownUrl(url);
  const urlLower = normalizedUrl.toLowerCase().trim();

  // Allow safe protocols. `file:` is permitted because the `a` renderer
  // intercepts file:// hrefs into a FileButton (opened in the in-app file
  // view via onFileClick) rather than letting the browser navigate to them —
  // so it must survive this transform instead of being stripped to ''.
  const safeProtocols = ['http:', 'https:', 'mailto:', 'tel:', 'file:'];
  const hasProtocol = urlLower.includes(':');

  if (urlLower.startsWith('data:image/')) {
    return /^data:image\/(?:png|jpe?g|gif|webp|svg\+xml);base64,/i.test(normalizedUrl)
      ? normalizedUrl
      : '';
  }

  if (hasProtocol) {
    const isAllowed = safeProtocols.some((protocol) => urlLower.startsWith(protocol));
    if (!isAllowed) {
      // Block dangerous protocols like javascript:, unsupported data:, vbscript:, etc.
      return '';
    }
  }

  // Allow relative URLs and fragment links
  return normalizedUrl;
}

/**
 * One parsed run of markdown. Memoized on its text, so while a reply streams
 * the blocks that are already finished are not parsed again every frame.
 */
const MarkdownBlock = React.memo<{ content: string; components: object }>(
  ({ content, components }) => {
    const RM: any = ReactMarkdown;
    return (
      <RM
        remarkPlugins={REMARK_PLUGINS}
        rehypePlugins={REHYPE_PLUGINS}
        urlTransform={safeUrlTransform}
        components={components}
      >
        {content}
      </RM>
    );
  }
);
MarkdownBlock.displayName = 'MarkdownBlock';

export const MarkdownRenderer = React.memo<MarkdownRendererProps>(
  ({ content, onFileClick, isStreaming = false, compact = false, caret = false }) => {
    const sourcesMap = useCitationSources();
    // Every reload of the chat hands each message a fresh sources map, even when
    // its sources are unchanged. Keying the components map on that identity
    // remounted every paragraph of the history, losing the reader's place.
    // Rebuild only when the set of sources changes; read the map through a ref.
    const sourcesMapRef = React.useRef(sourcesMap);
    sourcesMapRef.current = sourcesMap;
    const sourcesSignature = React.useMemo(
      () => (sourcesMap ? Array.from(sourcesMap.keys()).join('\u0000') : ''),
      [sourcesMap]
    );
    const openingLinksRef = React.useRef(new Map<string, number>());

    // The `components` map below is keyed into React's element type. A fresh
    // identity for any entry makes React unmount and remount that entire subtree
    // instead of reconciling it, which destroys any selection the user is holding
    // — so every value the map closes over has to be identity-stable. `onFileClick`
    // arrives fresh from the parent on most renders, so route it through a ref.
    const onFileClickRef = React.useRef(onFileClick);
    React.useEffect(() => {
      onFileClickRef.current = onFileClick;
    });

    const hasFileClick = Boolean(onFileClick);
    const handleFileClick = React.useMemo(
      () =>
        hasFileClick
          ? (filePath: string, fileName: string, shiftKey?: boolean) =>
              onFileClickRef.current?.(filePath, fileName, shiftKey)
          : undefined,
      [hasFileClick]
    );

    const isExternalLink = React.useCallback((href: string): boolean => {
      // Includes file: so renderers without an onFileClick handler still open the
      // link (via openExternalLink -> Tauri shell.open) instead of letting the
      // browser navigate to an http -> file:// URL and bounce back to the app root.
      return /^(https?:|mailto:|tel:|file:)/i.test(href.trim());
    }, []);

    const openExternalLink = React.useCallback(async (href: string) => {
      const link = href.trim();
      if (!link) return;

      // Guard against duplicate click events firing close together.
      const now = Date.now();
      const lastOpen = openingLinksRef.current.get(link);
      if (lastOpen && now - lastOpen < 750) {
        return;
      }
      openingLinksRef.current.set(link, now);

      try {
        await openUrl(link);
      } catch (err) {
        console.warn('Failed to open external link', err);
      } finally {
        // Keep a short cooldown to suppress accidental double opens.
        window.setTimeout(() => {
          openingLinksRef.current.delete(link);
        }, 750);
      }
    }, []);

    // Walk rendered children, splitting string nodes that contain a citation
    // marker into text + <CitationBadge> nodes. This is recursive because
    // react-markdown may wrap text in <strong>, <em>, links, etc.
    const applyCitations = React.useCallback(
      (children: React.ReactNode, keyPrefix: string, linkFiles = false): React.ReactNode => {
        const linkText = (text: string, key: string, link: boolean): React.ReactNode =>
          link && handleFileClick ? (
            <ClickableContent key={key} content={text} onFileClick={handleFileClick} />
          ) : (
            text
          );
        const walk = (child: React.ReactNode, key: string, link: boolean): React.ReactNode => {
          if (typeof child === 'string') {
            if (!hasCitationMarker(child)) return linkText(child, key, link);
            // Route even when sourcesMap is null/empty so unresolvable markers are
            // stripped rather than leaking their raw protocol glyphs.
            return renderTextWithCitations(child, sourcesMapRef.current ?? null, key).map(
              (node, i) => (typeof node === 'string' ? linkText(node, `${key}-t${i}`, link) : node)
            );
          }
          if (
            React.isValidElement<{ children?: React.ReactNode; node?: { tagName?: string } }>(
              child
            ) &&
            child.props?.children
          ) {
            if (child.type === 'code' || child.props?.node?.tagName === 'code') {
              return child;
            }
            // Custom `a` component already calls applyCitations on its children.
            // Do not clone `<a onClick={...}>` with transformed children or when
            // `child.type` is the custom `a` renderer (whose props only carry
            // `{ href, children }`, not `onClick`).
            if (child.type === 'a' || child.props?.node?.tagName === 'a') {
              return child;
            }
            // Links and other custom renderers read their children as text, so
            // file paths are only linked inside plain emphasis.
            const nestedLink = link && (child.type === 'strong' || child.type === 'em');
            const nextChildren = React.Children.map(child.props.children, (nested, i) =>
              walk(nested, `${key}-${i}`, nestedLink)
            );
            return React.cloneElement(child as React.ReactElement<any>, undefined, nextChildren);
          }
          return child;
        };

        const arr = React.Children.toArray(children);
        if (
          !arr.some((c) =>
            typeof c === 'string'
              ? hasCitationMarker(c) || (linkFiles && handleFileClick)
              : React.isValidElement(c)
          )
        ) {
          return children;
        }
        return arr.map((child, i) => walk(child, `${keyPrefix}-${i}`, linkFiles));
      },
      // eslint-disable-next-line react-hooks/exhaustive-deps -- the signature tracks the map's contents
      [sourcesSignature, handleFileClick]
    );

    // Normalize content
    const normalized = String(content)
      .replace(/\r\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .replace(/^\n+/, '')
      .replace(/\n+$/, '');

    // Sanitize code block languages
    const sanitized = sanitizeMarkdownCodeFenceLanguages(normalized);
    // react-markdown renders no wrapper, so the blocks land as siblings in the
    // same container and the result looks like one parse. Once the stream ends
    // the text is parsed whole, so anything that spans blocks comes out right.
    const blocks = React.useMemo(
      () => (isStreaming ? splitStreamingBlocks(sanitized) : [sanitized]),
      [isStreaming, sanitized]
    );

    const components = React.useMemo(
      () => ({
        pre: (p: any) => {
          if (p.node?.children?.length === 1 && p.node.children[0].tagName === 'code') {
            const child = React.Children.toArray(p.children)[0];
            const className = React.isValidElement(child)
              ? String((child.props as { className?: string }).className || '')
              : '';
            const match = /language-([a-zA-Z0-9_-]+)/.exec(className);
            const codeContent = extractCodeText(p.children).replace(/\n$/, '');

            return <MarkdownCodeBlock lang={match?.[1] || 'text'} content={codeContent} />;
          }
          return (
            <div className="my-3 border border-neutral-300/90 dark:border-white/15 bg-white dark:bg-black/25 p-3.5 overflow-x-auto">
              <pre className="font-mono text-xs text-neutral-800 dark:text-neutral-200 leading-relaxed whitespace-pre-wrap wrap-break-word m-0">
                {p.children}
              </pre>
            </div>
          );
        },
        code: (codeProps: any) => {
          const { inline, className, children, ...rest } = codeProps;
          const match = /language-([a-zA-Z0-9_-]+)/.exec(className || '');
          const lang = match ? match[1] : null;

          const codeContent = extractCodeText(children).replace(/\n$/, '');

          // Detect if this is inline code (no language and not in a <pre> parent).
          // Some models wrap multi-line ASCII diagrams in a single backtick span;
          // render those as blocks so they don't become a stack of inline chips.
          const isMultilineInlineCode = !lang && codeContent.includes('\n');
          const isInline = inline !== false && !lang && !isMultilineInlineCode;

          if (isInline && hasCitationMarker(codeContent)) {
            return (
              <>{renderTextWithCitations(codeContent, sourcesMapRef.current ?? null, 'code')}</>
            );
          }

          // Check if inline code contains a file path pattern
          if (isInline && handleFileClick) {
            // Pattern 1: Markdown file:// link in backticks: `[text](file:///path)`
            const fileLinkMatch = codeContent.match(/^\[([^\]]+)\]\(file:\/\/([^)]+)\)$/);
            if (fileLinkMatch) {
              const [, displayName, path] = fileLinkMatch;
              return (
                <FileButton path={path} displayName={displayName} onFileClick={handleFileClick} />
              );
            }

            // Pattern 2: Plain absolute path in backticks: `/workspace/file.txt`
            const absolutePathMatch = codeContent.match(
              /^\/(workspace|shared|mnt)\/[\w\-./]+\.\w{2,5}$/
            );
            if (absolutePathMatch) {
              const path = codeContent.trim();
              return <FileButton path={path} displayName={path} onFileClick={handleFileClick} />;
            }
          }

          if (isMultilineInlineCode || !isInline) {
            return <MarkdownCodeBlock lang={lang || 'text'} content={codeContent} />;
          }
          return (
            <code
              className="bg-neutral-200/55 dark:bg-zinc-800/90 mx-[0.06em] px-[0.35em] py-[0.06em] border border-neutral-200/90 dark:border-white/10 text-[0.85em] font-mono text-neutral-800 dark:text-neutral-200 font-medium wrap-anywhere whitespace-pre-wrap box-decoration-clone before:content-none after:content-none"
              {...rest}
            >
              {children}
            </code>
          );
        },
        a: (props: any) => {
          const { href, children } = props;
          const hrefStr = href || '';

          // Handle file:// links and absolute paths as clickable file buttons
          if (
            handleFileClick &&
            (hrefStr.startsWith('file://') ||
              hrefStr.startsWith('/workspace/') ||
              hrefStr.startsWith('/shared/') ||
              hrefStr.startsWith('/mnt/'))
          ) {
            // file:// hrefs are percent-encoded (CJK, spaces, etc.) — decode via
            // fileUrlToPath rather than a naive replace, otherwise the encoded
            // bytes get double-encoded downstream and the file is never found.
            const path = hrefStr.startsWith('file://')
              ? (fileUrlToPath(hrefStr) ?? hrefStr.replace('file://', ''))
              : hrefStr;
            const displayName = extractNodeText(children) || path;
            return (
              <FileButton path={path} displayName={displayName} onFileClick={handleFileClick} />
            );
          }

          const prUrl = parseGitHubPullRequestUrl(hrefStr);
          if (prUrl) {
            return (
              <PullRequestLinkChip
                parsed={prUrl}
                href={hrefStr}
                rawText={extractNodeText(children)}
                onClick={(e) => {
                  if (!isExternalLink(hrefStr)) return;
                  e.preventDefault();
                  e.stopPropagation();
                  void openExternalLink(hrefStr);
                }}
              >
                {applyCitations(children, 'a')}
              </PullRequestLinkChip>
            );
          }

          // Regular external links
          return (
            <a
              href={hrefStr}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(e) => {
                if (!isExternalLink(hrefStr)) return;
                e.preventDefault();
                e.stopPropagation();
                void openExternalLink(hrefStr);
              }}
              className="text-brutal-blue dark:text-sky-400 underline decoration-brutal-blue/40 dark:decoration-sky-400/40 underline-offset-[3px] hover:decoration-brutal-blue dark:hover:decoration-sky-400 hover:bg-brutal-blue/8 dark:hover:bg-sky-400/10 font-medium wrap-break-word transition-colors duration-100"
            >
              {applyCitations(children, 'a')}
            </a>
          );
        },
        img: (props: any) => {
          const src = safeUrlTransform(String(props.src || ''));
          if (!src) {
            return <span className="text-neutral-500">{props.alt || ''}</span>;
          }

          return (
            <ChatMarkdownImage
              src={src}
              alt={props.alt || ''}
              title={props.title}
              className="block max-w-full max-h-[60vh] object-contain border border-neutral-200 bg-neutral-50 transition-colors hover:border-neutral-400 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-zinc-500"
              loading="lazy"
            />
          );
        },
        table: (p: any) => (
          <div className="my-3 overflow-x-auto border border-neutral-300/90 dark:border-white/15 bg-white dark:bg-white/2">
            <table className="m-0 w-full border-collapse text-xs">{p.children}</table>
          </div>
        ),
        thead: (p: any) => (
          <thead className="bg-neutral-100 dark:bg-zinc-800 border-b border-neutral-300/90 dark:border-white/15">
            {p.children}
          </thead>
        ),
        tbody: (p: any) => (
          <tbody className="divide-y divide-neutral-200 dark:divide-white/8 [&_tr:nth-child(even)]:bg-neutral-50/80 dark:[&_tr:nth-child(even)]:bg-white/3">
            {p.children}
          </tbody>
        ),
        tr: (p: any) => <tr className="border-0">{p.children}</tr>,
        th: (p: any) => (
          <th
            style={p.style}
            className="border-r last:border-r-0 border-neutral-200 dark:border-white/10 px-2.5 py-1.5 text-left font-semibold text-neutral-800 dark:text-neutral-200 break-normal"
          >
            {applyCitations(p.children, 'th')}
          </th>
        ),
        td: (p: any) => (
          <td
            style={p.style}
            className="border-r last:border-r-0 border-neutral-200/80 dark:border-white/8 px-2.5 py-1.5 align-top text-neutral-800 dark:text-neutral-200 break-normal"
          >
            {applyCitations(p.children, 'td')}
          </td>
        ),
        ul: (p: any) => <ul className="list-disc pl-5">{p.children}</ul>,
        ol: (p: any) => <ol className="list-decimal pl-5">{p.children}</ol>,
        li: (p: any) => <li>{applyCitations(p.children, 'li', true)}</li>,
        h1: (p: any) => (
          <h1 className="text-xl font-bold tracking-tight mb-2 wrap-break-word">
            {applyCitations(p.children, 'h1')}
          </h1>
        ),
        h2: (p: any) => (
          <h2 className="text-lg font-bold tracking-tight mb-2 wrap-break-word">
            {applyCitations(p.children, 'h2')}
          </h2>
        ),
        h3: (p: any) => (
          <h3 className="text-base font-semibold tracking-tight mb-1 wrap-break-word">
            {applyCitations(p.children, 'h3')}
          </h3>
        ),
        p: (pArg: any) => {
          const text = String(pArg.children?.[0] || '');
          if (text.startsWith('Step: ') && text.includes('tokens')) {
            return (
              <p className="flex items-center gap-2.5 text-xs text-neutral-700 dark:text-neutral-300 border border-neutral-200 dark:border-zinc-700 py-2 mt-4 font-mono font-semibold wrap-break-word whitespace-pre-wrap m-0 bg-neutral-50 dark:bg-zinc-800/60 px-3 uppercase tracking-wider">
                <span
                  aria-hidden="true"
                  className="text-sm leading-none text-neutral-400 dark:text-neutral-500"
                >
                  ▣
                </span>
                <span className="flex-1">{pArg.children}</span>
              </p>
            );
          }

          // Link file paths in the text leaves rather than flattening the
          // paragraph: flattening dropped bold/italic and left citation markers
          // nested inside them as raw private-use glyphs.
          return (
            <p className="leading-relaxed wrap-break-word whitespace-pre-wrap m-0">
              {applyCitations(pArg.children, 'p', true)}
            </p>
          );
        },
        blockquote: (p: any) => (
          <blockquote className="border-l-2 border-neutral-300 dark:border-zinc-600 pl-3.5 italic text-neutral-600 dark:text-zinc-400 wrap-break-word bg-neutral-50/70 dark:bg-zinc-800/50 py-1.5 pr-3">
            {p.children}
          </blockquote>
        ),
      }),
      // eslint-disable-next-line react-hooks/exhaustive-deps -- the signature tracks the map's contents
      [applyCitations, handleFileClick, isExternalLink, openExternalLink, sourcesSignature]
    );

    return (
      <MarkdownStreamingContext.Provider value={isStreaming}>
        <MarkdownCompactContext.Provider value={compact}>
          <div
            className={`prose dark:prose-invert tight-lists prose-sm max-w-none wrap-break-word select-text${compact ? ' markdown-compact' : ''}${isStreaming && caret ? ' streaming-caret' : ''}`}
          >
            {blocks.map((block, index) => (
              <React.Fragment key={index}>
                {/* The newline one parse leaves between top-level blocks. */}
                {index > 0 && '\n'}
                <MarkdownBlock content={block} components={components} />
              </React.Fragment>
            ))}
          </div>
        </MarkdownCompactContext.Provider>
      </MarkdownStreamingContext.Provider>
    );
  }
);

MarkdownRenderer.displayName = 'MarkdownRenderer';
