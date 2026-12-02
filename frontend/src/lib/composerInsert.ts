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

/** Turn selected text into a Markdown blockquote, followed by a blank line to type under. */
export function formatQuote(text: string): string {
  const lines = text
    .replace(/\r\n?/g, '\n')
    .replace(/\u00a0/g, ' ')
    .split('\n')
    .map((line) => line.trimEnd());
  while (lines.length && !lines[0]) lines.shift();
  while (lines.length && !lines[lines.length - 1]) lines.pop();
  if (!lines.length) return '';
  return `${lines.map((line) => (line ? `> ${line}` : '>')).join('\n')}\n\n`;
}

/** What to put before a quote so it starts on its own line after `current`. */
export function quoteSeparator(current: string): string {
  if (!current) return '';
  if (current.endsWith('\n\n')) return '';
  return current.endsWith('\n') ? '\n' : '\n\n';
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
