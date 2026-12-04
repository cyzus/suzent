/**
 * Plain-text citation marker stripping for short non-interactive surfaces
 * (OS notifications, preview snippets) that cannot render citation chips or a
 * Sources footer.
 */

const ASCII_MARKER = /\[\[([a-zA-Z]+):\s*([^\]\n]+?)\s*\]\]/;
const PUA_MARKER = /\ue200([a-zA-Z]+)\ue202([^\ue201]+)\ue201/;
const OBJ_MARKER = /\ufffc([a-zA-Z]+)\ufffc([a-zA-Z0-9_,\s]+(?:\ufffc[a-zA-Z0-9_,\s]+)*)\ufffc/;
const LOOSE_OR_JOINED_CITE_MARKER =
  /\bcite[-:]?((?:[a-zA-Z0-9_]+_src_\d+)(?:\s*,\s*[a-zA-Z0-9_]+_src_\d+)*)\b/;
const BRACKET_CITE_MARKER = /\[((?:[a-zA-Z0-9_]+_src_\d+)(?:\s*,\s*[a-zA-Z0-9_]+_src_\d+)*)\]/;

const ALL_MARKERS_RE = new RegExp(
  `${ASCII_MARKER.source}|${PUA_MARKER.source}|${OBJ_MARKER.source}|${LOOSE_OR_JOINED_CITE_MARKER.source}|${BRACKET_CITE_MARKER.source}`,
  'g'
);

const PARTIAL_MARKER_RE = /(?:\[\[|\ue200|\ufffc)[a-zA-Z]*(?:[:\ue202\ufffc][^\]\ue201\ufffc]*)?$/;
const PROTOCOL_PARTIAL_MARKER_RE = /(?:\ue200|\ufffc)[a-zA-Z]*(?:[\ue202\ufffc][^\ue201\ufffc]*)?$/;
const RESERVED_DELIMITERS_RE = /[\ue200-\ue202\ufffc]/g;
const SPACE_BEFORE_PUNCT_RE = /[ \t]+([.,;:!?，。；：！？)\]】])/g;
const MULTI_HSPACE_RE = /[ \t]{2,}/g;

type Span = readonly [number, number];

function markdownCodeSpans(text: string): Span[] {
  const spans: Span[] = [];
  const n = text.length;
  let i = 0;

  while (i < n) {
    if (i === 0 || text[i - 1] === '\n') {
      let j = i;
      while (j < n && j - i < 3 && text[j] === ' ') j += 1;
      if (j < n && (text[j] === '`' || text[j] === '~')) {
        const fenceChar = text[j];
        let k = j;
        while (k < n && text[k] === fenceChar) k += 1;
        const fenceLen = k - j;
        if (fenceLen >= 3) {
          const lineEnd = text.indexOf('\n', k);
          const info = lineEnd === -1 ? text.slice(k) : text.slice(k, lineEnd);
          if (fenceChar !== '`' || !info.includes('`')) {
            if (lineEnd === -1) {
              spans.push([i, n]);
              break;
            }
            let pos = lineEnd + 1;
            let blockEnd = n;
            while (pos < n) {
              const nextNl = text.indexOf('\n', pos);
              const sliceEnd = nextNl === -1 ? n : nextNl;
              let c = pos;
              while (c < sliceEnd && c - pos < 3 && text[c] === ' ') c += 1;
              let cEnd = c;
              while (cEnd < sliceEnd && text[cEnd] === fenceChar) cEnd += 1;
              if (
                cEnd - c >= fenceLen &&
                text.slice(cEnd, sliceEnd).replace(/[ \t\r]/g, '') === ''
              ) {
                blockEnd = nextNl === -1 ? n : nextNl + 1;
                break;
              }
              if (nextNl === -1) break;
              pos = nextNl + 1;
            }
            spans.push([i, blockEnd]);
            i = blockEnd;
            continue;
          }
        }
      }
    }

    if (text[i] === '`') {
      let tickEnd = i;
      while (tickEnd < n && text[tickEnd] === '`') tickEnd += 1;
      const tickLen = tickEnd - i;
      let search = tickEnd;
      let closedEnd = -1;
      while (search < n) {
        const nxt = text.indexOf('`', search);
        if (nxt === -1) break;
        let runEnd = nxt;
        while (runEnd < n && text[runEnd] === '`') runEnd += 1;
        if (runEnd - nxt === tickLen) {
          closedEnd = runEnd;
          break;
        }
        search = runEnd;
      }
      if (closedEnd !== -1) {
        spans.push([i, closedEnd]);
        i = closedEnd;
        continue;
      }
      i = tickEnd;
      continue;
    }

    i += 1;
  }

  return spans;
}

function inSpans(pos: number, spans: Span[]): boolean {
  for (const [start, end] of spans) {
    if (pos >= start && pos < end) return true;
    if (pos < start) return false;
  }
  return false;
}

/**
 * Strip inline citation markers and reserved protocol glyphs so OS notifications
 * and short previews never show raw `t{turn}_src_{n}` ids.
 */
export function stripCitationMarkers(text: string): string {
  if (!text) return text;

  let codeSpans = markdownCodeSpans(text);
  let changed = false;

  let cleaned = inSpans(text.length - 1, codeSpans)
    ? text.replace(PROTOCOL_PARTIAL_MARKER_RE, '')
    : text.replace(PARTIAL_MARKER_RE, '');
  if (cleaned !== text) {
    changed = true;
    codeSpans = markdownCodeSpans(cleaned);
  }

  cleaned = cleaned.replace(ALL_MARKERS_RE, (...args: unknown[]) => {
    const full = String(args[0] ?? '');
    const puaType = args[3];
    const objType = args[5];
    const offset = Number(args[args.length - 2] ?? 0);
    const isProtocol = Boolean(puaType || objType);
    if (!isProtocol && inSpans(offset, codeSpans)) {
      return full;
    }
    changed = true;
    return '';
  });

  const strippedDelims = cleaned.replace(RESERVED_DELIMITERS_RE, '');
  if (strippedDelims !== cleaned) {
    changed = true;
    cleaned = strippedDelims;
  }

  if (!changed) return text;

  return cleaned
    .replace(SPACE_BEFORE_PUNCT_RE, '$1')
    .replace(MULTI_HSPACE_RE, ' ')
    .trim();
}
