import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChatBubbleBottomCenterTextIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { requestComposerInsert } from '../../lib/composerInsert';
import { isImeComposing } from '../../lib/ime';
import { quoteTextFromRange } from '../../lib/quoteSelection';

interface QuoteAnchor {
  /** Horizontal centre of the selection. */
  x: number;
  top: number;
  bottom: number;
  text: string;
}

const BUTTON_WIDTH = 92;
const BUTTON_HEIGHT = 30;
const GAP = 8;

/** The selection inside `container` worth quoting, with where to show the button. */
function quotableSelection(container: HTMLElement | null): QuoteAnchor | null {
  const selection = window.getSelection();
  if (!container || !selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  if (!selection.toString().trim()) return null;
  const range = selection.getRangeAt(0);
  const common = range.commonAncestorContainer;
  if (!container.contains(common)) return null;
  const element = common instanceof Element ? common : common.parentElement;
  if (element?.closest('input, textarea, [contenteditable="true"]')) return null;
  const text = quoteTextFromRange(range);
  if (!text.trim()) return null;
  const box = range.getBoundingClientRect();
  return { x: box.left + box.width / 2, top: box.top, bottom: box.bottom, text };
}

/** Floating "Quote" action shown under a text selection in the message list. */
export function SelectionQuoteButton({
  containerRef,
}: {
  containerRef: React.RefObject<HTMLElement | null>;
}): React.ReactElement | null {
  const { t } = useI18n();
  const [anchor, setAnchor] = useState<QuoteAnchor | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    // Show once the user lets go, so the button does not chase a drag.
    const show = (): void => {
      window.setTimeout(() => setAnchor(quotableSelection(containerRef.current)), 0);
    };
    const hideIfCleared = (): void => {
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed) setAnchor(null);
    };
    const hide = (): void => setAnchor(null);
    const onKeyUp = (event: KeyboardEvent): void => {
      if (isImeComposing(event)) return;
      if (event.shiftKey || event.key === 'Shift') show();
    };
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape' && !isImeComposing(event)) hide();
    };
    container.addEventListener('pointerup', show);
    container.addEventListener('keyup', onKeyUp);
    document.addEventListener('keydown', onKeyDown);
    container.addEventListener('scroll', hide, { passive: true });
    document.addEventListener('selectionchange', hideIfCleared);
    window.addEventListener('resize', hide);
    return () => {
      container.removeEventListener('pointerup', show);
      container.removeEventListener('keyup', onKeyUp);
      document.removeEventListener('keydown', onKeyDown);
      container.removeEventListener('scroll', hide);
      document.removeEventListener('selectionchange', hideIfCleared);
      window.removeEventListener('resize', hide);
    };
  }, [containerRef]);

  if (!anchor) return null;

  const left = Math.min(
    Math.max(GAP, anchor.x - BUTTON_WIDTH / 2),
    window.innerWidth - BUTTON_WIDTH - GAP
  );
  // Above the selection so it never covers the next line; below when there is no room.
  const above = anchor.top - BUTTON_HEIGHT - GAP;
  const top =
    above >= GAP ? above : Math.min(anchor.bottom + GAP, window.innerHeight - BUTTON_HEIGHT - GAP);

  return createPortal(
    <button
      type="button"
      data-testid="selection-quote-button"
      style={{ left, top, minWidth: BUTTON_WIDTH, height: BUTTON_HEIGHT }}
      className="fixed z-9999 flex animate-brutal-drop items-center justify-center gap-1.5 border border-neutral-300 bg-white px-2.5 text-xs font-medium text-neutral-700 shadow-md transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black focus:outline-hidden focus-visible:border-neutral-400 focus-visible:bg-neutral-50 focus-visible:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-white"
      // Keep the selection alive through the click.
      onPointerDown={(event) => event.preventDefault()}
      onMouseDown={(event) => event.preventDefault()}
      onClick={() => {
        // Clear first: the composer places its caret through the same selection.
        window.getSelection()?.removeAllRanges();
        setAnchor(null);
        requestComposerInsert({ kind: 'quote', text: anchor.text }, containerRef.current);
      }}
    >
      <ChatBubbleBottomCenterTextIcon
        className="h-3.5 w-3.5 shrink-0 stroke-[1.75]"
        aria-hidden="true"
      />
      {t('chat.quoteSelection')}
    </button>,
    document.body
  );
}
