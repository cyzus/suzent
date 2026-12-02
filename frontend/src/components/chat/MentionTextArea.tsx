import React from 'react';
import { isImeComposing } from '../../lib/ime';

/**
 * A contenteditable input that renders `@[path]` file mentions as atomic,
 * non-editable chips (Slack / Linear / Claude Code style).
 *
 * Why contenteditable instead of a <textarea> + highlight overlay:
 *  - Backspace on a chip deletes the WHOLE mention, never leaving a
 *    half-deleted `@"Multi Agents` fragment behind.
 *  - The caret cannot drift, because text and chips live in a single layer
 *    (a transparent-overlay textarea has two layers that desync whenever a
 *    chip's rendered width differs from its raw text width).
 *  - Chips can have real borders/padding and show the full path.
 *
 * External contract mirrors a plain textarea: `value` is the serialized
 * string where each mention is `@[<path>]`, and `onChange(value)` fires with
 * that serialized string. The parent stays string-based and unaware of chips.
 */

const MENTION_TOKEN = /@\[([^\]]+)\]/g;

export interface MentionTextAreaHandle {
  focus: () => void;
  blur: () => void;
  /** Replace the `@…` query currently under the caret with a mention chip. */
  insertMention: (path: string, label: string) => void;
  /** Put a mention chip at the editor point under `point`, or at the end. */
  insertReference: (path: string, label: string, point?: { x: number; y: number }) => void;
  /** The `@…` query text immediately before the caret, or null. */
  getActiveQuery: () => { query: string } | null;
  /** True when the caret is collapsed after all of the content. */
  isCaretAtEnd: () => boolean;
  /** Type `text` at the end of the content, as the user would (undoable). */
  appendText: (text: string) => void;
  /** DOM rect of the caret, for positioning popups (unused for now). */
  element: HTMLDivElement | null;
}

interface MentionTextAreaProps {
  value: string;
  onChange: (value: string) => void;
  onKeyDown?: (e: React.KeyboardEvent<HTMLDivElement>) => void;
  onPaste?: (e: React.ClipboardEvent<HTMLDivElement>) => void;
  onCompositionStart?: () => void;
  onCompositionEnd?: () => void;
  /** Fired whenever the caret's active `@` query changes (or clears). */
  onQueryChange?: (query: string | null) => void;
  onScroll?: (e: React.UIEvent<HTMLDivElement>) => void;
  placeholder?: string;
  disabled?: boolean;
  className?: string;
  style?: React.CSSProperties;
  /** How to display a mention path inside its chip (e.g. show full path). */
  renderChipLabel?: (path: string) => string;
}

/**
 * Chip label: the file or folder name. The full path stays on the chip's data
 * attribute for serialization and shows on hover.
 */
const CHIP_LABEL_MAX = 40;

function defaultChipLabel(path: string): string {
  if (path.startsWith('chat://')) {
    try {
      const title = decodeURIComponent(path.split('/').slice(3).join('/'));
      return `💬 ${title.length > CHIP_LABEL_MAX ? `${title.slice(0, CHIP_LABEL_MAX)}…` : title}`;
    } catch {
      return path;
    }
  }
  const name = basename(path.replace(/\\/g, '/')) || path;
  return name.length > CHIP_LABEL_MAX ? `…${name.slice(name.length - CHIP_LABEL_MAX + 1)}` : name;
}

const ICON_PATHS = {
  file: 'M19.5 14.25v-2.625a3.375 3.375 0 0 0-3.375-3.375h-1.5A1.125 1.125 0 0 1 13.5 7.125v-1.5a3.375 3.375 0 0 0-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 0 0-9-9Z',
  folder:
    'M2.25 12.75V12A2.25 2.25 0 0 1 4.5 9.75h15A2.25 2.25 0 0 1 21.75 12v.75m-8.69-6.44-2.12-2.12a1.5 1.5 0 0 0-1.061-.44H4.5A2.25 2.25 0 0 0 2.25 6v12a2.25 2.25 0 0 0 2.25 2.25h15A2.25 2.25 0 0 0 21.75 18V9a2.25 2.25 0 0 0-2.25-2.25h-5.379a1.5 1.5 0 0 1-1.06-.44Z',
};

/** A path with no extension is most likely a folder; the chip only uses this to pick an icon. */
function looksLikeFolder(path: string): boolean {
  return path.endsWith('/') || !basename(path.replace(/\\/g, '/')).includes('.');
}

function chipIcon(kind: keyof typeof ICON_PATHS): SVGSVGElement {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '2');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', 'h-[1em] w-[1em] shrink-0 text-neutral-500 dark:text-zinc-400');
  const shape = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  shape.setAttribute('stroke-linecap', 'round');
  shape.setAttribute('stroke-linejoin', 'round');
  shape.setAttribute('d', ICON_PATHS[kind]);
  svg.appendChild(shape);
  return svg;
}

/**
 * Build DOM children for a serialized string: plain text nodes interleaved
 * with atomic chip spans. Chips are `contentEditable=false` so the browser
 * treats them as a single deletable unit.
 */
function buildNodes(value: string, renderChipLabel: (path: string) => string): Node[] {
  const nodes: Node[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  MENTION_TOKEN.lastIndex = 0;
  while ((match = MENTION_TOKEN.exec(value)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(document.createTextNode(value.slice(lastIndex, match.index)));
    }
    nodes.push(makeChip(match[1], renderChipLabel));
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < value.length) {
    nodes.push(document.createTextNode(value.slice(lastIndex)));
  }
  return nodes;
}

/** Basename of a virtual path, used as the fallback decompose query. */
function basename(path: string): string {
  if (path.startsWith('chat://')) {
    try {
      return decodeURIComponent(path.split('/').slice(3).join('/'));
    } catch {
      return path;
    }
  }
  const trimmed = path.replace(/\/+$/, '');
  const idx = trimmed.lastIndexOf('/');
  return idx >= 0 ? trimmed.slice(idx + 1) : trimmed;
}

function makeChip(
  path: string,
  renderChipLabel: (path: string) => string,
  name?: string
): HTMLSpanElement {
  const chip = document.createElement('span');
  chip.setAttribute('data-mention-path', path);
  // The name the user picked, so backspacing a chip can decompose it back to
  // an editable `@name` query. Falls back to the path basename when a chip is
  // rebuilt from the serialized `@[path]` form (which carries no name).
  chip.setAttribute('data-mention-name', name ?? basename(path));
  chip.setAttribute('contenteditable', 'false');
  // Full path on hover, since the label is only the name.
  chip.setAttribute('title', path);
  chip.className =
    'inline-flex items-center gap-1 align-[-0.15em] rounded-[3px] border-2 border-brutal-black dark:border-zinc-400 ' +
    'bg-white dark:bg-zinc-900 text-brutal-black dark:text-zinc-100 font-semibold px-1.5 mx-px leading-snug ' +
    'whitespace-nowrap select-none cursor-default text-[0.88em]';
  const label = renderChipLabel(path);
  if (path.startsWith('chat://')) {
    chip.textContent = label;
  } else {
    chip.append(
      chipIcon(looksLikeFolder(path) ? 'folder' : 'file'),
      document.createTextNode(label)
    );
  }
  return chip;
}

/**
 * Serialize the editor DOM back to the `@[path]` string form. Chips become
 * `@[path]`; everything else contributes its text. Block boundaries (from
 * contenteditable inserting <div>/<br> on Enter) become newlines.
 */
function serialize(root: HTMLElement): string {
  let out = '';
  const walk = (node: Node, isBlockStart: boolean) => {
    if (node.nodeType === Node.TEXT_NODE) {
      out += node.textContent ?? '';
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const el = node as HTMLElement;
    const path = el.getAttribute('data-mention-path');
    if (path != null) {
      out += `@[${path}]`;
      return;
    }
    if (el.tagName === 'BR') {
      out += '\n';
      return;
    }
    // A DIV/P block that isn't the very first line starts on a new line.
    const isBlock = el.tagName === 'DIV' || el.tagName === 'P';
    if (isBlock && !isBlockStart && out !== '' && !out.endsWith('\n')) {
      out += '\n';
    }
    let first = true;
    el.childNodes.forEach((child) => {
      walk(child, first && isBlock);
      first = false;
    });
  };
  let first = true;
  root.childNodes.forEach((child) => {
    walk(child, first);
    first = false;
  });
  return out;
}

/** The `@query` immediately before the caret within a text node, if any. */
function readActiveQuery(root: HTMLElement): string | null {
  const sel = window.getSelection();
  if (!sel || sel.rangeCount === 0 || !sel.isCollapsed) return null;
  const range = sel.getRangeAt(0);
  if (!root.contains(range.startContainer)) return null;
  if (range.startContainer.nodeType !== Node.TEXT_NODE) return null;

  const text = range.startContainer.textContent ?? '';
  const before = text.slice(0, range.startOffset);
  // `@` must start the input, follow whitespace, and the query has no `@`.
  const m = before.match(/(^|\s)@([^@]*)$/);
  if (!m) return null;
  return m[2];
}

/** The collapsed caret position under a viewport point, where the browser can tell. */
function caretRangeAtPoint(x: number, y: number): Range | null {
  if (typeof document.caretPositionFromPoint === 'function') {
    const position = document.caretPositionFromPoint(x, y);
    if (!position) return null;
    const range = document.createRange();
    range.setStart(position.offsetNode, position.offset);
    range.collapse(true);
    return range;
  }
  return typeof document.caretRangeFromPoint === 'function'
    ? document.caretRangeFromPoint(x, y)
    : null;
}

/** Move a caret that sits inside a word to the end of that word. */
function snapOutOfWord(range: Range): void {
  const node = range.startContainer;
  if (node.nodeType !== Node.TEXT_NODE) return;
  const text = node.textContent ?? '';
  let offset = range.startOffset;
  if (offset === 0 || /\s/.test(text[offset - 1])) return;
  while (offset < text.length && !/\s/.test(text[offset])) offset += 1;
  range.setStart(node, offset);
  range.collapse(true);
}

/** A caret at the end of the last line, inside its block rather than after it. */
function endOfContent(root: HTMLElement): Range {
  let line: Node = root;
  while (line.lastChild && ['DIV', 'P'].includes(line.lastChild.nodeName)) line = line.lastChild;
  const range = document.createRange();
  if (line.lastChild?.nodeName === 'BR') {
    range.setStartBefore(line.lastChild);
  } else {
    range.selectNodeContents(line);
    range.collapse(false);
  }
  range.collapse(true);
  return range;
}

function isChip(node: Node | null): node is HTMLElement {
  return (
    node != null &&
    node.nodeType === Node.ELEMENT_NODE &&
    (node as HTMLElement).hasAttribute('data-mention-path')
  );
}

/**
 * The node immediately to the LEFT of a collapsed caret, or null if there is
 * editable content (text) to delete first. Normalizes the several ways a
 * browser can report a caret adjacent to a non-editable chip:
 *  - text node, offset > 0  -> a char precedes the caret; not a chip boundary
 *  - text node, offset 0    -> look at the node's previous sibling
 *  - element container      -> look at childNodes[offset - 1]
 */
function nodeBeforeCollapsedCaret(root: HTMLElement): Node | null {
  const sel = window.getSelection();
  if (!sel || sel.rangeCount === 0 || !sel.isCollapsed) return null;
  const range = sel.getRangeAt(0);
  const { startContainer, startOffset } = range;
  if (!root.contains(startContainer)) return null;

  if (startContainer.nodeType === Node.TEXT_NODE) {
    if (startOffset > 0) return null; // a character precedes the caret
    return startContainer.previousSibling;
  }
  // Element container: the caret is between childNodes.
  if (startContainer.nodeType === Node.ELEMENT_NODE) {
    if (startOffset === 0) return null;
    return (startContainer as Element).childNodes[startOffset - 1] ?? null;
  }
  return null;
}

/**
 * If the caret sits immediately after a mention chip (collapsed selection),
 * return that chip — including when an empty text node was left between them
 * (which happens after the trailing space is deleted).
 */
function chipBeforeCollapsedCaret(root: HTMLElement): HTMLElement | null {
  let prev = nodeBeforeCollapsedCaret(root);
  // Skip over an empty text node the browser may leave adjacent to the chip.
  while (prev && prev.nodeType === Node.TEXT_NODE && (prev.textContent ?? '') === '') {
    prev = prev.previousSibling;
  }
  return isChip(prev) ? prev : null;
}

export const MentionTextArea = React.forwardRef<MentionTextAreaHandle, MentionTextAreaProps>(
  (
    {
      value,
      onChange,
      onKeyDown,
      onPaste,
      onCompositionStart,
      onCompositionEnd,
      onQueryChange,
      onScroll,
      placeholder,
      disabled,
      className,
      style,
      renderChipLabel = defaultChipLabel,
    },
    ref
  ) => {
    const divRef = React.useRef<HTMLDivElement | null>(null);
    // Guard against reconciling the DOM from `value` while the user is
    // actively typing (which would blow away the caret). We only rebuild
    // the DOM when `value` changes from OUTSIDE (e.g. programmatic clear).
    const lastSerializedRef = React.useRef<string>('');
    const isComposingRef = React.useRef(false);

    const emitChange = React.useCallback(() => {
      const el = divRef.current;
      if (!el) return;
      // Clearing the editor leaves a lone <br> behind; it is empty, not a newline.
      const cleared = el.textContent === '' && !el.querySelector('[data-mention-path]');
      const next = cleared ? '' : serialize(el);
      lastSerializedRef.current = next;
      onChange(next);
      onQueryChange?.(readActiveQuery(el));
    }, [onChange, onQueryChange]);

    // Reconcile DOM when `value` is changed externally (clear, restore,
    // programmatic edits). Skip when it already matches what we serialized,
    // so ordinary typing never triggers a caret-destroying rebuild.
    React.useEffect(() => {
      const el = divRef.current;
      if (!el) return;
      if (value === lastSerializedRef.current) return;
      // Never rebuild mid-IME-composition; it would abort the composition
      // and drop the in-flight characters.
      if (isComposingRef.current) return;
      const nodes = buildNodes(value, renderChipLabel);
      el.replaceChildren(...nodes);
      lastSerializedRef.current = value;
      onQueryChange?.(readActiveQuery(el));
    }, [value, renderChipLabel, onQueryChange]);

    const insertChipAt = React.useCallback(
      (sel: Selection, range: Range, path: string, label: string) => {
        const chip = makeChip(path, renderChipLabel, label);
        const space = document.createTextNode(' ');
        range.insertNode(space);
        range.insertNode(chip);

        // Place caret after the trailing space.
        const after = document.createRange();
        after.setStartAfter(space);
        after.collapse(true);
        sel.removeAllRanges();
        sel.addRange(after);

        emitChange();
      },
      [emitChange, renderChipLabel]
    );

    const insertMention = React.useCallback(
      (path: string, label: string) => {
        const el = divRef.current;
        if (!el) return;
        const sel = window.getSelection();
        if (!sel || sel.rangeCount === 0) return;
        const range = sel.getRangeAt(0);
        if (!el.contains(range.startContainer)) return;

        // Delete the `@query` text just before the caret.
        if (range.startContainer.nodeType === Node.TEXT_NODE) {
          const textNode = range.startContainer as Text;
          const before = (textNode.textContent ?? '').slice(0, range.startOffset);
          const m = before.match(/(^|\s)@([^@]*)$/);
          if (m) {
            const queryStart = range.startOffset - m[2].length - 1; // include '@'
            const delRange = document.createRange();
            delRange.setStart(textNode, queryStart);
            delRange.setEnd(textNode, range.startOffset);
            delRange.deleteContents();
            sel.removeAllRanges();
            sel.addRange(delRange);
          }
        }

        insertChipAt(sel, sel.getRangeAt(0), path, label);
      },
      [insertChipAt]
    );

    const insertReference = React.useCallback(
      (path: string, label: string, point?: { x: number; y: number }) => {
        const el = divRef.current;
        const sel = window.getSelection();
        if (!el || !sel) return;
        let range = point ? caretRangeAtPoint(point.x, point.y) : null;
        if (range && !el.contains(range.startContainer)) range = null;
        if (range) snapOutOfWord(range);
        range ??= endOfContent(el);
        const at = (): Element | null =>
          range.startContainer instanceof Element
            ? range.startContainer
            : range.startContainer.parentElement;
        // A point over a chip resolves inside its label; drop after the chip instead.
        const chipAtPoint = at()?.closest('[data-mention-path]');
        if (chipAtPoint && el.contains(chipAtPoint)) {
          range.setStartAfter(chipAtPoint);
          range.collapse(true);
        }
        el.focus({ preventScroll: true });
        const line = at()?.closest('div, p');
        const before = document.createRange();
        before.selectNodeContents(line && el.contains(line) ? line : el);
        before.setEnd(range.startContainer, range.startOffset);
        const text = before.toString();
        if (text && !/\s$/.test(text)) {
          const space = document.createTextNode(' ');
          range.insertNode(space);
          range.setStartAfter(space);
          range.collapse(true);
        }
        insertChipAt(sel, range, path, label);
      },
      [insertChipAt]
    );

    // Turn a chip back into an editable `@name` query, caret at the end, so
    // the search dropdown reopens and the user can fix a typo and re-pick.
    const decomposeChip = React.useCallback(
      (chip: HTMLElement) => {
        const el = divRef.current;
        if (!el) return;
        const name = chip.getAttribute('data-mention-name') ?? '';
        const textNode = document.createTextNode(`@${name}`);
        chip.replaceWith(textNode);

        const sel = window.getSelection();
        if (sel) {
          const caret = document.createRange();
          caret.setStart(textNode, textNode.length);
          caret.collapse(true);
          sel.removeAllRanges();
          sel.addRange(caret);
        }
        emitChange();
      },
      [emitChange]
    );

    React.useImperativeHandle(
      ref,
      () => ({
        focus: () => divRef.current?.focus(),
        blur: () => divRef.current?.blur(),
        insertMention,
        insertReference,
        isCaretAtEnd: () => {
          const el = divRef.current;
          const sel = window.getSelection();
          if (!el || !sel || sel.rangeCount === 0 || !sel.isCollapsed) return false;
          const caret = sel.getRangeAt(0);
          if (!el.contains(caret.endContainer)) return false;
          const rest = document.createRange();
          rest.selectNodeContents(el);
          rest.setStart(caret.endContainer, caret.endOffset);
          return rest.toString() === '';
        },
        appendText: (text: string) => {
          const el = divRef.current;
          const sel = window.getSelection();
          if (!el || !sel) return;
          el.focus();
          const end = document.createRange();
          end.selectNodeContents(el);
          end.collapse(false);
          sel.removeAllRanges();
          sel.addRange(end);
          // execCommand keeps the edit on the native undo stack and fires
          // `input`, so the value flows back through emitChange.
          document.execCommand('insertText', false, text);
        },
        getActiveQuery: () => {
          const q = divRef.current ? readActiveQuery(divRef.current) : null;
          return q == null ? null : { query: q };
        },
        get element() {
          return divRef.current;
        },
      }),
      [insertMention, insertReference]
    );

    const isEmpty = value.length === 0;

    return (
      <div
        ref={divRef}
        role="textbox"
        aria-multiline="true"
        contentEditable={!disabled}
        suppressContentEditableWarning
        data-placeholder={placeholder}
        style={style}
        className={`${className ?? ''} ${isEmpty ? 'is-empty' : ''}`.trim()}
        onInput={emitChange}
        onScroll={onScroll}
        onKeyDown={(e) => {
          // Backspace onto a chip decomposes it to an editable `@name`
          // query (and reopens search) instead of deleting it whole.
          if (e.key === 'Backspace' && !isImeComposing(e) && divRef.current) {
            const chip = chipBeforeCollapsedCaret(divRef.current);
            if (chip) {
              e.preventDefault();
              decomposeChip(chip);
              return;
            }
          }
          onKeyDown?.(e);
        }}
        onKeyUp={() => onQueryChange?.(divRef.current ? readActiveQuery(divRef.current) : null)}
        onClick={() => onQueryChange?.(divRef.current ? readActiveQuery(divRef.current) : null)}
        onPaste={(e) => {
          // Let the parent handle files first; if it doesn't consume,
          // fall back to inserting plain text (never rich HTML).
          onPaste?.(e);
          if (e.defaultPrevented) return;
          const text = e.clipboardData?.getData('text/plain');
          if (text != null) {
            e.preventDefault();
            document.execCommand('insertText', false, text);
          }
        }}
        onCompositionStart={() => {
          isComposingRef.current = true;
          onCompositionStart?.();
        }}
        onCompositionEnd={() => {
          isComposingRef.current = false;
          onCompositionEnd?.();
          // Composition committed characters via the DOM; resync value.
          emitChange();
        }}
      />
    );
  }
);

MentionTextArea.displayName = 'MentionTextArea';
