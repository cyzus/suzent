import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ChatBubbleBottomCenterTextIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { requestComposerInsert } from '../../lib/composerInsert';
import { isImeComposing } from '../../lib/ime';

interface QuoteAnchor {
  x: number;
  y: number;
  text: string;
}

const BUTTON_WIDTH = 96;
const EDGE_GAP = 8;

/** The selection inside `container` worth quoting, with where to show the button. */
function quotableSelection(container: HTMLElement | null): QuoteAnchor | null {
  const selection = window.getSelection();
  if (!container || !selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const text = selection.toString();
  if (!text.trim()) return null;
  const range = selection.getRangeAt(0);
  const common = range.commonAncestorContainer;
  if (!container.contains(common)) return null;
  const element = common instanceof Element ? common : common.parentElement;
  if (element?.closest('input, textarea, [contenteditable="true"]')) return null;
  const rects = range.getClientRects();
  const last = rects.length ? rects[rects.length - 1] : range.getBoundingClientRect();
  return { x: last.right, y: last.bottom, text };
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
    container.addEventListener('pointerup', show);
    container.addEventListener('keyup', onKeyUp);
    container.addEventListener('scroll', hide, { passive: true });
    document.addEventListener('selectionchange', hideIfCleared);
    window.addEventListener('resize', hide);
    return () => {
      container.removeEventListener('pointerup', show);
      container.removeEventListener('keyup', onKeyUp);
      container.removeEventListener('scroll', hide);
      document.removeEventListener('selectionchange', hideIfCleared);
      window.removeEventListener('resize', hide);
    };
  }, [containerRef]);

  if (!anchor) return null;

  const left = Math.min(
    Math.max(EDGE_GAP, anchor.x - BUTTON_WIDTH / 2),
    window.innerWidth - BUTTON_WIDTH - EDGE_GAP
  );
  const top = Math.min(anchor.y + 6, window.innerHeight - 40);

  return createPortal(
    <button
      type="button"
      data-testid="selection-quote-button"
      style={{ left, top, minWidth: BUTTON_WIDTH }}
      className="fixed z-[9999] flex items-center justify-center gap-1.5 px-2.5 py-1 border-2 border-brutal-black bg-white dark:bg-zinc-800 dark:text-zinc-100 text-xs font-bold shadow-brutal-overlay hover:bg-brutal-yellow hover:text-brutal-black"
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
      <ChatBubbleBottomCenterTextIcon className="h-4 w-4 stroke-[2.5]" />
      {t('chat.quoteSelection')}
    </button>,
    document.body
  );
}
