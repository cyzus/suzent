/**
 * Lets parts of the UI outside the chat composer (message selections, the
 * file tree) put a quote or a file reference into it.
 *
 * Requests travel as a bubbling DOM event so they reach the composer of the
 * chat window they came from. A request from outside any chat window (the
 * sidebar) goes to the main one, never to an embedded peek window.
 */

export const COMPOSER_INSERT_EVENT = 'suzent:composer-insert';
export const FILE_REFERENCE_MIME = 'application/x-suzent-file-reference';
export const CHAT_WINDOW_ATTR = 'data-chat-window';

export interface FileReference {
  path: string;
  name: string;
  isDir: boolean;
}

export type ComposerInsert =
  | { kind: 'quote'; text: string }
  | (FileReference & { kind: 'file'; point?: { x: number; y: number } });

export function requestComposerInsert(insert: ComposerInsert, origin: EventTarget | null): void {
  (origin ?? document).dispatchEvent(
    new CustomEvent<ComposerInsert>(COMPOSER_INSERT_EVENT, { detail: insert, bubbles: true })
  );
}

/** Whether the composer living in `composer` should take a request raised at `origin`. */
export function ownsComposerInsert(composer: Element, origin: EventTarget | null): boolean {
  const mine = composer.closest(`[${CHAT_WINDOW_ATTR}]`);
  if (!mine) return false;
  const from =
    origin && 'closest' in origin ? (origin as Element).closest(`[${CHAT_WINDOW_ATTR}]`) : null;
  return from ? from === mine : mine.getAttribute(CHAT_WINDOW_ATTR) === 'main';
}

/**
 * Tidy selected text for quoting. A selection across paragraphs carries blank
 * lines between them; a quote reads tighter without.
 */
export function cleanQuote(text: string): string {
  return text
    .replace(/\r\n?/g, '\n')
    .replace(/\u00a0/g, ' ')
    .split('\n')
    .map((line) => line.trimEnd())
    .filter((line) => line.trim())
    .join('\n');
}

/** Turn quoted text into a Markdown blockquote, followed by a blank line. */
export function formatQuote(text: string): string {
  const quote = cleanQuote(text);
  return quote ? `${quote.replace(/^/gm, '> ')}\n\n` : '';
}

export interface MessagePart {
  quote: boolean;
  text: string;
}

/** Split a message into its blockquotes (with the `>` markers removed) and the text around them. */
export function splitQuotes(content: string): MessagePart[] {
  const parts: MessagePart[] = [];
  for (const line of content.split('\n')) {
    const quoted = /^>( |$)/.test(line);
    const text = quoted ? line.replace(/^> ?/, '') : line;
    const last = parts[parts.length - 1];
    if (last && last.quote === quoted) last.text += `\n${text}`;
    else parts.push({ quote: quoted, text });
  }
  return parts
    .map((part) => ({
      ...part,
      text: part.quote ? part.text : part.text.replace(/^\n+|\n+$/g, ''),
    }))
    .filter((part) => part.text.trim());
}

export function writeFileReference(data: DataTransfer, reference: FileReference): void {
  data.setData(FILE_REFERENCE_MIME, JSON.stringify(reference));
  data.setData('text/plain', reference.path);
  data.effectAllowed = 'copy';
}

export function hasFileReference(data: DataTransfer | null): boolean {
  return !!data && Array.from(data.types).includes(FILE_REFERENCE_MIME);
}

export function readFileReference(data: DataTransfer | null): FileReference | null {
  if (!hasFileReference(data)) return null;
  try {
    const parsed: unknown = JSON.parse(data!.getData(FILE_REFERENCE_MIME));
    if (
      parsed &&
      typeof parsed === 'object' &&
      typeof (parsed as FileReference).path === 'string' &&
      typeof (parsed as FileReference).name === 'string'
    ) {
      const { path, name, isDir } = parsed as FileReference;
      return { path, name, isDir: isDir === true };
    }
  } catch {
    // Malformed payload from another source: treat it as no reference.
  }
  return null;
}

export type MathPart = { kind: 'text'; text: string } | { kind: 'inline' | 'display'; tex: string };

// `$$…$$`, or `$…$` that hugs its content so prices like "$5 and $10" stay text.
// An escaped `\$` is never a delimiter, inside a formula or out.
const MATH =
  /(?<!\\)\$\$((?:\\[\s\S]|[^\\$]|\$(?!\$))+?)\$\$|(?<!\\)\$(?=\S)((?:\\.|[^$\\\n])*?[^\s\\])\$(?!\d)/g;

/** Split quoted text into plain runs and the TeX formulas a quote carries over from a reply. */
export function splitMath(text: string): MathPart[] {
  const parts: MathPart[] = [];
  let last = 0;
  for (const match of text.matchAll(MATH)) {
    const index = match.index ?? 0;
    if (index > last) parts.push({ kind: 'text', text: text.slice(last, index) });
    parts.push(
      match[1] !== undefined
        ? { kind: 'display', tex: match[1].trim() }
        : { kind: 'inline', tex: match[2] }
    );
    last = index + match[0].length;
  }
  if (last < text.length) parts.push({ kind: 'text', text: text.slice(last) });
  return parts;
}
