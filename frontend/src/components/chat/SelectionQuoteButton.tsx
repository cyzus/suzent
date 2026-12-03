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

const BUTTON_WIDTH = 104;
const BUTTON_HEIGHT = 34;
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
      className="fixed z-[9999] flex animate-brutal-drop items-center justify-center gap-2 border-2 border-brutal-black bg-white px-3 font-mono text-xs font-extrabold uppercase tracking-wider text-brutal-black shadow-brutal-overlay transition-colors hover:bg-brutal-yellow focus:outline-none focus-visible:bg-brutal-yellow dark:bg-zinc-800 dark:text-white dark:hover:bg-brutal-yellow dark:hover:text-brutal-black"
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
        className="h-4 w-4 shrink-0 stroke-[2.5]"
        aria-hidden="true"
      />
      {t('chat.quoteSelection')}
    </button>,
    document.body
  );
}
