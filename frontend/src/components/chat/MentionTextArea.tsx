import React from 'react';
import { isImeComposing } from '../../lib/ime';
import {
  COMMAND_CHIP_CLASS,
  COMMAND_ICON_CLASS,
  COMMAND_ICON_PATH,
  COMMAND_LABEL_CLASS,
  MENTION_CHIP_CLASS,
  MENTION_LABEL_CLASS,
  MENTION_ICON_CLASS,
  MENTION_ICON_PATHS,
  MENTION_ICON_STROKE,
  commandLabel,
  mentionKind,
} from './mentionChip';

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
 *
 * A slash command the message starts with can be a chip too. It serializes to
 * the command as typed, so nothing downstream sees a difference.
 */

const CHIP_SELECTOR = '[data-mention-path], [data-command]';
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
  /** Replace everything with `value`, a picked command, and put the caret after it. */
  insertCommand: (value: string) => void;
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
  dictationPreview?: string;
  disabled?: boolean;
  className?: string;
  style?: React.CSSProperties;
  /** How to display a mention path inside its chip (e.g. show full path). */
  renderChipLabel?: (path: string) => string;
  /** The command `value` starts with, to show as a chip, or null. */
  findCommand?: (value: string) => string | null;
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
      return `${title.length > CHIP_LABEL_MAX ? `${title.slice(0, CHIP_LABEL_MAX)}…` : title}`;
    } catch {
      return path;
    }
  }
  const name = basename(path.replace(/\\/g, '/')) || path;
  return name.length > CHIP_LABEL_MAX ? `…${name.slice(name.length - CHIP_LABEL_MAX + 1)}` : name;
}

const noCommand = (): null => null;

function chipIcon(path: string, className: string): SVGSVGElement {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', MENTION_ICON_STROKE);
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', className);
  const shape = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  shape.setAttribute('stroke-linecap', 'round');
  shape.setAttribute('stroke-linejoin', 'round');
  shape.setAttribute('d', path);
  svg.appendChild(shape);
  return svg;
}

/**
 * Build DOM children for a serialized string: plain text nodes interleaved
 * with atomic chip spans. Chips are `contentEditable=false` so the browser
 * treats them as a single deletable unit.
 */
function buildNodes(
  value: string,
  renderChipLabel: (path: string) => string,
  findCommand: (value: string) => string | null
): Node[] {
  const nodes: Node[] = [];
  const command = findCommand(value);
  if (command) nodes.push(makeCommandChip(command));
  let lastIndex = command?.length ?? 0;
  let match: RegExpExecArray | null;
  MENTION_TOKEN.lastIndex = lastIndex;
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
  chip.className = `${MENTION_CHIP_CLASS} select-none cursor-default`;
  const text = document.createElement('span');
  text.className = MENTION_LABEL_CLASS;
  text.textContent = renderChipLabel(path);
  const kind = mentionKind(path);
  chip.append(chipIcon(MENTION_ICON_PATHS[kind], MENTION_ICON_CLASS[kind]), text);
  return chip;
}

function makeCommandChip(command: string): HTMLSpanElement {
  const chip = document.createElement('span');
  chip.setAttribute('data-command', command);
  chip.setAttribute('contenteditable', 'false');
  chip.setAttribute('title', command);
  chip.className = `${COMMAND_CHIP_CLASS} bg-[#ececec] select-none cursor-default`;
  const text = document.createElement('span');
  text.className = COMMAND_LABEL_CLASS;
  text.textContent = commandLabel(command);
  chip.append(chipIcon(COMMAND_ICON_PATH, COMMAND_ICON_CLASS), text);
  return chip;
}

/**
 * Keep a command chip true to the text around it. Text typed right against its
 * end gets the space it needs, and the chip turns back into text once the
 * message no longer starts with the command, or has become a sentence.
 */
function settleCommandChip(root: HTMLElement, findCommand: (value: string) => string | null): void {
  const chip = root.querySelector<HTMLElement>('[data-command]');
  if (!chip) return;
  const command = chip.getAttribute('data-command') ?? '';
  let value = serialize(root);
  if (value.startsWith(command) && /^\S/.test(value.slice(command.length))) {
    chip.after(document.createTextNode(' '));
    value = serialize(root);
  }
  if (value.startsWith(command) && findCommand(value) != null) return;
  chip.replaceWith(document.createTextNode(command));
}

/** The <br> a browser leaves behind a command chip once the text after it is deleted. */
function isCommandFiller(node: Node | null): boolean {
  if (node?.nodeName !== 'BR' || node.nextSibling) return false;
  let previous = node.previousSibling;
  while (previous?.nodeType === Node.TEXT_NODE && previous.textContent === '') {
    previous = previous.previousSibling;
  }
  return previous instanceof HTMLElement && previous.hasAttribute('data-command');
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
    const command = el.getAttribute('data-command');
    if (command != null) {
      out += command;
      return;
    }
    if (isCommandFiller(el)) return;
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
    (node as HTMLElement).matches(CHIP_SELECTOR)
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
      dictationPreview,
      disabled,
      className,
      style,
      renderChipLabel = defaultChipLabel,
      findCommand = noCommand,
    },
    ref
  ) => {
    const divRef = React.useRef<HTMLDivElement | null>(null);
    // Guard against reconciling the DOM from `value` while the user is
    // actively typing (which would blow away the caret). We only rebuild
    // the DOM when `value` changes from OUTSIDE (e.g. programmatic clear).
    const lastSerializedRef = React.useRef<string>('');
    const lastFindCommandRef = React.useRef(findCommand);
    const isComposingRef = React.useRef(false);

    const emitChange = React.useCallback(() => {
      const el = divRef.current;
      if (!el) return;
      if (!isComposingRef.current) settleCommandChip(el, findCommand);
      // Clearing the editor leaves a lone <br> behind; it is empty, not a newline.
      const cleared = el.textContent === '' && !el.querySelector(CHIP_SELECTOR);
      const next = cleared ? '' : serialize(el);
      lastSerializedRef.current = next;
      onChange(next);
      onQueryChange?.(readActiveQuery(el));
    }, [onChange, onQueryChange, findCommand]);

    // Reconcile DOM when `value` is changed externally (clear, restore,
    // programmatic edits). Skip when it already matches what we serialized,
    // so ordinary typing never triggers a caret-destroying rebuild.
    React.useEffect(() => {
      const el = divRef.current;
      if (!el) return;
      // Commands can arrive after a draft was restored. Show its chip then, but
      // not under a user who is typing.
      const commandsArrived =
        lastFindCommandRef.current !== findCommand &&
        document.activeElement !== el &&
        !el.querySelector('[data-command]') &&
        findCommand(value) != null;
      lastFindCommandRef.current = findCommand;
      if (value === lastSerializedRef.current && !commandsArrived) return;
      // Never rebuild mid-IME-composition; it would abort the composition
      // and drop the in-flight characters.
      if (isComposingRef.current) return;
      const nodes = buildNodes(value, renderChipLabel, findCommand);
      el.replaceChildren(...nodes);
      lastSerializedRef.current = value;
      onQueryChange?.(readActiveQuery(el));
    }, [value, renderChipLabel, findCommand, onQueryChange]);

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
        const chipAtPoint = at()?.closest(CHIP_SELECTOR);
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

    const insertCommand = React.useCallback(
      (next: string) => {
        const el = divRef.current;
        const sel = window.getSelection();
        if (!el || !sel) return;
        el.replaceChildren(...buildNodes(next, renderChipLabel, findCommand));
        el.focus({ preventScroll: true });
        sel.removeAllRanges();
        sel.addRange(endOfContent(el));
        emitChange();
      },
      [emitChange, findCommand, renderChipLabel]
    );

    // Turn a chip back into an editable `@name` query (or `/command`), caret at the end, so
    // the search dropdown reopens and the user can fix a typo and re-pick.
    const decomposeChip = React.useCallback(
      (chip: HTMLElement) => {
        const el = divRef.current;
        if (!el) return;
        const textNode = document.createTextNode(
          chip.getAttribute('data-command') ?? `@${chip.getAttribute('data-mention-name') ?? ''}`
        );
        if (isCommandFiller(el.lastChild)) el.lastChild?.remove();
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
        insertCommand,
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
          // Clearing contentEditable leaves a lone <br> behind; strip it before
          // placing the caret at the end so appended text starts on line 1.
          if (el.textContent === '' && !el.querySelector(CHIP_SELECTOR)) {
            el.replaceChildren();
          }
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
      [insertMention, insertReference, insertCommand]
    );

    const isEmpty = value.length === 0;

    return (
      <div
        ref={divRef}
        role="textbox"
        aria-multiline="true"
        contentEditable={!disabled}
        suppressContentEditableWarning
        data-placeholder={dictationPreview ? undefined : placeholder}
        data-dictation-preview={dictationPreview || undefined}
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
