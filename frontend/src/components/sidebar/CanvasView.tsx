import { useSidebarExpansion } from './SidebarExpansionContext';
import { ExpandedSurfaceCard } from '../ExpandedSurfaceCard';
import { BrutalButton } from '../BrutalButton';
import { FullscreenButton } from '../FullscreenButton';
import { BrutalSelect } from '../BrutalSelect';
/**
 * CanvasView — renders active A2UI surfaces in the sidebar canvas panel.
 *
 * Shows a page dropdown when multiple surfaces are active. User interactions
 * (button clicks, form submits) are dispatched via the /canvas/{chatId}/action
 * endpoint and inject a lightweight "action message" into the chat.
 */

import React, { useCallback, useLayoutEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import type { CanvasState } from '../../hooks/useCanvas';
import { A2UIRenderer } from '../a2ui/A2UIRenderer';
import { A2UIHtmlComponent } from '../a2ui/components/A2UIHtmlComponent';
import { htmlContentHeight } from '../../lib/a2uiHtml';
import {
  useInlineSurfaceContext,
  useSurfaceEntry,
  useSurfaceSlot,
} from '../a2ui/InlineSurfaceContext';
import { WorkspacePanel } from '../WorkspacePanel';
import { SaveSurfaceButton } from '../a2ui/SaveSurfaceButton';
import { useI18n } from '../../i18n';

interface CanvasViewProps {
  canvas: CanvasState;
  onDispatch: (action: string, context: Record<string, unknown>, surfaceId: string) => void;
}

export const CanvasView: React.FC<CanvasViewProps> = ({ canvas, onDispatch }) => {
  const { t } = useI18n();
  const sidebarExpansion = useSidebarExpansion();
  const { surfaces, activeSurfaceId, setActiveSurface } = canvas;
  const hasMultipleSurfaces = surfaces.length > 1;
  const activeSurface = surfaces.find((s) => s.id === activeSurfaceId) ?? surfaces[0] ?? null;
  const ctx = useInlineSurfaceContext();
  const entry = useSurfaceEntry(activeSurface?.id ?? '');
  const workspace = ctx?.workspace;
  const shownInChat = entry?.location === 'inline';
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [host] = useState(() => document.createElement('div'));
  const [inlineSlot, setInlineSlot] = useState<HTMLDivElement | null>(null);
  const [expandedSlot, setExpandedSlot] = useState<HTMLDivElement | null>(null);
  const fixedHtml =
    activeSurface?.component.type === 'html' &&
    htmlContentHeight(activeSurface.component.height) !== null;
  useLayoutEffect(() => {
    host.style.height = fixedHtml ? '100%' : '';
  }, [host, fixedHtml]);
  useLayoutEffect(() => {
    if (workspace) return;
    const slot = isFullscreen ? expandedSlot : inlineSlot;
    if (slot && host.parentNode !== slot) slot.appendChild(host);
  }, [isFullscreen, inlineSlot, expandedSlot, host, workspace]);
  useLayoutEffect(() => {
    if (workspace && activeSurface) workspace.upsert(activeSurface);
  }, [workspace, activeSurface]);
  const sharedCanvas = useSurfaceSlot(activeSurface?.id ?? '', 'canvas', Boolean(activeSurface));
  const sharedFullscreen = useSurfaceSlot(
    activeSurface?.id ?? '',
    'fullscreen',
    Boolean(activeSurface) && isFullscreen && !shownInChat
  );
  const attachCanvas = useCallback(
    (node: HTMLDivElement | null) => {
      sharedCanvas(node);
      setInlineSlot(node);
    },
    [sharedCanvas]
  );
  const attachFullscreen = useCallback(
    (node: HTMLDivElement | null) => {
      sharedFullscreen(node);
      setExpandedSlot(node);
    },
    [sharedFullscreen]
  );
  useLayoutEffect(() => {
    if (shownInChat) setIsFullscreen(false);
  }, [shownInChat]);

  const dispatchAction = useCallback(
    (action: string, context: Record<string, unknown>) => {
      onDispatch(action, context, activeSurface?.id ?? '');
    },
    [onDispatch, activeSurface]
  );

  if (!activeSurface) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-1.5 bg-white px-6 py-12 text-center font-sans dark:bg-zinc-900">
        <p className="font-sans text-xs font-semibold text-neutral-600 dark:text-zinc-300">
          {t('a2uiSurface.emptyCanvas')}
        </p>
        <p className="max-w-xs font-sans text-xs text-neutral-400 dark:text-zinc-500">
          {t('a2uiSurface.emptyCanvasHint')}
        </p>
      </div>
    );
  }

  const activeTitle = activeSurface.title ?? activeSurface.id;
  const surfaceNav = hasMultipleSurfaces ? (
    <BrutalSelect
      value={activeSurface.id}
      onChange={setActiveSurface}
      options={surfaces.map((s) => ({ value: s.id, label: s.title ?? s.id }))}
      variant="ghost"
      menuSize="compact"
      className="min-w-0 max-w-full"
      buttonClassName="h-8! gap-2! px-2.5! py-0! font-sans text-xs! font-semibold! normal-case! tracking-normal! text-neutral-800! dark:text-zinc-100! hover:bg-neutral-100! dark:hover:bg-zinc-800! [&>svg]:h-3.5! [&>svg]:w-3.5! [&>svg]:shrink-0"
      dropdownClassName="min-w-[200px] font-sans [&_button]:font-sans! [&_button]:text-xs!"
    />
  ) : (
    <span
      title={activeTitle}
      className="block truncate px-3 font-sans text-xs font-semibold text-neutral-800 dark:text-zinc-100"
    >
      {activeTitle}
    </span>
  );

  const content = (
    <div className={`min-w-0 ${fixedHtml ? 'h-full' : 'px-4 py-3 sm:px-5'}`}>
      {activeSurface.component.type === 'html' ? (
        <A2UIHtmlComponent
          component={activeSurface.component}
          onAction={dispatchAction}
          framed={false}
        />
      ) : (
        <A2UIRenderer
          component={activeSurface.component}
          onAction={dispatchAction}
          unboxRoot
          surfaceTitle={activeSurface.title ?? activeSurface.id}
        />
      )}
    </div>
  );

  return (
    <>
      <div className="flex h-full min-h-0 min-w-0 flex-col bg-neutral-50 font-sans dark:bg-zinc-900">
        <div className="flex shrink-0 items-center border-b border-neutral-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
          <div className="min-w-0 flex-1 pl-1">{surfaceNav}</div>
          <div className="flex shrink-0 items-center justify-center gap-1.5 px-3 py-2">
            <SaveSurfaceButton surface={activeSurface} />
            <FullscreenButton
              expanded={sidebarExpansion?.expanded}
              onClick={() => (sidebarExpansion ? sidebarExpansion.toggle() : setIsFullscreen(true))}
              disabled={shownInChat}
            />
          </div>
        </div>
        {shownInChat && (
          <div className="flex items-center justify-between gap-3 border-b border-neutral-200 bg-neutral-50 px-4 py-3 font-sans text-xs text-neutral-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
            <span>{t('a2uiSurface.inChat')}</span>
            <BrutalButton
              type="button"
              surface="flat"
              size="xs"
              onClick={() => ctx?.openInCanvas(activeSurface)}
            >
              {t('a2uiSurface.showHere')}
            </BrutalButton>
          </div>
        )}
        <div
          ref={attachCanvas}
          className={`min-h-0 flex-1 ${fixedHtml ? 'overflow-hidden' : 'scrollbar-thin scrollbar-stable overflow-y-auto'}`}
        />
      </div>
      {!workspace && createPortal(content, host)}

      <WorkspacePanel open={isFullscreen} onClose={() => setIsFullscreen(false)}>
        <ExpandedSurfaceCard
          title={activeTitle}
          navigation={
            hasMultipleSurfaces ? (
              surfaceNav
            ) : (
              <h2
                title={activeTitle}
                className="truncate font-sans text-sm font-semibold leading-snug text-neutral-900 dark:text-zinc-100"
              >
                {activeTitle}
              </h2>
            )
          }
          onShrink={() => setIsFullscreen(false)}
        >
          <div
            ref={attachFullscreen}
            className={`min-h-0 flex-1 ${fixedHtml ? 'overflow-hidden' : 'scrollbar-thin scrollbar-stable overflow-y-auto'}`}
          />
        </ExpandedSurfaceCard>
      </WorkspacePanel>
    </>
  );
};
