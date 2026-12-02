import type { Link, PhrasingContent, Root, RootContent, Text } from 'mdast';
import type { Plugin } from 'unified';

// Full-width & CJK punctuation that terminates a bare GFM autolink literal.
// Includes CJK symbols/punctuation (、。「」『』【】《》), fullwidth forms
// （（），；：！？～）, and common typographic quotes/dashes (— ‘’ “” …).
const CJK_STOP_PUNCT_RE = /[\u3000-\u303F\uFF00-\uFFEF\u2014\u2018-\u201F\u2026]/;

// CJK ideographs (including Extension B–G), Japanese Kana, and Korean Hangul.
const CJK_SCRIPT_RE =
  /[\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\uAC00-\uD7AF\u{20000}-\u{323AF}]/u;

// URL structural delimiters after which a CJK path/query segment can legitimately begin
// (e.g. `https://zh.wikipedia.org/wiki/人工智能` or `?q=你好`).
const CJK_SEGMENT_STARTERS = new Set(['/', '=', '?', '&', '#']);

// Trailing ASCII punctuation that GFM strips from the end of autolink literals.
const TRAILING_ASCII_PUNCT_RE = /[?!.,:*_~'";]$/;

const BARE_URL_PREFIX_RE = /^(?:https?:\/\/|www\.)/i;

function encodeNonAscii(url: string): string {
  // Use the Unicode `u` flag so surrogate pairs (emoji, CJK Extension B+) are matched as
  // whole code points rather than lone surrogates, and guard against stray surrogates.
  return url.replace(/[^\x20-\x7E]/gu, (ch) => {
    try {
      return encodeURIComponent(ch);
    } catch {
      return ch;
    }
  });
}

function countChar(str: string, ch: string): number {
  let count = 0;
  for (let i = 0; i < str.length; i++) {
    if (str[i] === ch) count++;
  }
  return count;
}

/**
 * Split trailing CJK punctuation or attached CJK prose off a bare GFM autolink.
 * Returns `[cleanUrl, trailingText]` if trimming occurred, otherwise `null`.
 */
export function splitBareAutolink(raw: string): [string, string] | null {
  const prefixMatch = BARE_URL_PREFIX_RE.exec(raw);
  if (!prefixMatch) return null;

  let splitAt = -1;
  let inCjkSegment = false;

  for (let i = prefixMatch[0].length; i < raw.length;) {
    const codePoint = raw.codePointAt(i)!;
    const ch = String.fromCodePoint(codePoint);
    if (CJK_STOP_PUNCT_RE.test(ch)) {
      splitAt = i;
      break;
    }
    if (CJK_SCRIPT_RE.test(ch)) {
      const prev = raw[i - 1];
      if (!inCjkSegment && !CJK_SEGMENT_STARTERS.has(prev)) {
        splitAt = i;
        break;
      }
      inCjkSegment = true;
    } else if (CJK_SEGMENT_STARTERS.has(ch)) {
      inCjkSegment = false;
    }
    i += ch.length;
  }

  if (splitAt < 0) return null;

  let cleanUrl = raw.slice(0, splitAt);
  let suffix = raw.slice(splitAt);

  // Re-apply GFM's trailing ASCII punctuation trimming now that the CJK tail is removed.
  while (cleanUrl.length > prefixMatch[0].length) {
    if (TRAILING_ASCII_PUNCT_RE.test(cleanUrl)) {
      suffix = cleanUrl[cleanUrl.length - 1] + suffix;
      cleanUrl = cleanUrl.slice(0, -1);
      continue;
    }
    if (cleanUrl.endsWith(')') && countChar(cleanUrl, ')') > countChar(cleanUrl, '(')) {
      suffix = ')' + suffix;
      cleanUrl = cleanUrl.slice(0, -1);
      continue;
    }
    if (cleanUrl.endsWith(']') && countChar(cleanUrl, ']') > countChar(cleanUrl, '[')) {
      suffix = ']' + suffix;
      cleanUrl = cleanUrl.slice(0, -1);
      continue;
    }
    break;
  }

  // Ensure a real host remains after the scheme/prefix.
  if (cleanUrl.length <= prefixMatch[0].length) return null;

  return [cleanUrl, suffix];
}

function isBareAutolink(node: Link, source: string): string | null {
  if (node.children.length !== 1) return null;
  const first = node.children[0];
  if (first.type !== 'text') return null;

  const start = node.position?.start.offset;
  const end = node.position?.end.offset;
  if (start !== undefined && end !== undefined && end > start) {
    const raw = source.slice(start, end);
    // Explicit `[label](url)` links and `<https://...>` angle autolinks must not be altered.
    if (raw.startsWith('[') || raw.startsWith('<')) return null;
    if (raw !== first.value) return null;
    return raw;
  }

  // Fallback when AST nodes lack source positions.
  const text = first.value;
  if (!BARE_URL_PREFIX_RE.test(text)) return null;
  const isWww = /^www\./i.test(text);
  const rawUrl = isWww ? `http://${text}` : text;
  const encodedUrl = isWww ? `http://${encodeNonAscii(text)}` : encodeNonAscii(text);
  return node.url === text || node.url === rawUrl || node.url === encodedUrl ? text : null;
}

/**
 * Remark plugin that runs after `remark-gfm` to stop bare URL autolinks before
 * trailing CJK punctuation or directly attached CJK prose (e.g. `https://...（分支`),
 * moving the trailing text into a sibling text node without inserting extra spaces.
 */
export const remarkTrimCjkAutolinks: Plugin<[], Root> = function () {
  return (tree, file) => {
    const source = String(file.value ?? '');

    function visit(node: Root | RootContent): void {
      if (!('children' in node) || !Array.isArray(node.children)) return;

      const nextChildren: RootContent[] = [];
      let changed = false;

      for (const child of node.children) {
        if (child.type === 'link') {
          const raw = isBareAutolink(child, source);
          const split = raw ? splitBareAutolink(raw) : null;
          if (split) {
            const [cleanUrl, suffix] = split;
            const textChild = child.children[0] as Text;
            textChild.value = cleanUrl;
            const needsHttpPrefix = /^www\./i.test(cleanUrl) && /^https?:\/\//i.test(child.url);
            child.url = (needsHttpPrefix ? 'http://' : '') + encodeNonAscii(cleanUrl);
            nextChildren.push(child);
            if (suffix) {
              const trailingNode: PhrasingContent = { type: 'text', value: suffix };
              nextChildren.push(trailingNode);
            }
            changed = true;
            continue;
          }
        }
        visit(child);
        nextChildren.push(child);
      }

      if (changed) {
        (node as { children: RootContent[] }).children = nextChildren;
      }
    }

    visit(tree);
  };
};
