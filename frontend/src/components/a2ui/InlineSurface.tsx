import { ExpandedSurfaceCard } from '../ExpandedSurfaceCard';
import { FullscreenButton } from '../FullscreenButton';
/**
 * InlineSurface — an A2UI surface as it sits in a chat message.
 *
 * Inline surfaces get a slim header for popping them out to the side panel or
 * fullscreen. A canvas-target surface leaves only a pointer here, since its
 * content lives in the side panel. Either collapses once a later render of the
 * same surface id lands further down the chat.
 */

import React, { useCallback, useLayoutEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { ViewColumnsIcon } from '@heroicons/react/24/outline';
import type { A2UISurface } from '../../types/a2ui';
import { useI18n } from '../../i18n';
import { A2UIRenderer } from './A2UIRenderer';
import {
  isAnsweredQuestion,
  isQuestionSurface,
  questionLabel,
  surfaceRendererKey,
} from '../../lib/questionAnswer';
import { WorkspacePanel } from '../WorkspacePanel';
import { SaveSurfaceButton } from './SaveSurfaceButton';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import {
  useInlineSurfaceContext,
  useIsSuperseded,
  useSurfaceEntry,
  useSurfaceSlot,
} from './InlineSurfaceContext';

interface InlineSurfaceProps {
  surface: A2UISurface;
  onAction: (action: string, context?: Record<string, unknown>) => void;
  /** The user has written since this surface; a question form on it is answered. */
  answered?: boolean;
}

const noAction = (): void => {};

const labelClass =
  'text-[10px] font-bold uppercase tracking-widest font-mono text-neutral-500 dark:text-neutral-400 truncate';

export const InlineSurface: React.FC<InlineSurfaceProps> = ({
  surface,
  onAction,
  answered = false,
}) => {
  const { t } = useI18n();
  const ctx = useInlineSurfaceContext();
  // ask_question forms are answered once and removed; nothing to pop out.
  const interactive = !surface.deferred;
  const superseded = useIsSuperseded(surface, interactive);
  const entry = useSurfaceEntry(surface.id);
  const workspace = ctx?.workspace;
  const shared = Boolean(
    workspace && interactive && !superseded && !isAnsweredQuestion(surface, answered)
  );
  const [showOld, setShowOld] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  // The body is portaled into one host node that moves between the inline
  // slot and the fullscreen slot, so form input survives the switch instead
  // of living in two independent renderers.
  const [host] = useState(() =>
    typeof document !== 'undefined' ? document.createElement('div') : null
  );
  const [inlineSlot, setInlineSlot] = useState<HTMLDivElement | null>(null);
  const [fullscreenSlot, setFullscreenSlot] = useState<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    if (shared || !host) return;
    const slot = fullscreen ? fullscreenSlot : inlineSlot;
    if (slot && host.parentNode !== slot) slot.appendChild(host);
  }, [fullscreen, inlineSlot, fullscreenSlot, host, shared]);
  useLayoutEffect(() => {
    if (shared && workspace) workspace.upsert(surface);
  }, [shared, workspace, surface]);
  const sharedInline = useSurfaceSlot(surface.id, 'inline', shared);
  const sharedFullscreen = useSurfaceSlot(surface.id, 'fullscreen', shared && fullscreen);
  const attachInline = useCallback(
    (node: HTMLDivElement | null) => {
      sharedInline(node);
      setInlineSlot(node);
    },
    [sharedInline]
  );
  const attachFullscreen = useCallback(
    (node: HTMLDivElement | null) => {
      sharedFullscreen(node);
      setFullscreenSlot(node);
    },
    [sharedFullscreen]
  );
  const title = surface.title || surface.id;
  // When no explicit human-readable title was set (only the technical surface_id slug),
  // omit the permanent header row so the visual blends seamlessly into surrounding prose,
  // revealing pop-out/save/fullscreen actions in a floating toolbar on hover or focus.
  const hasExplicitTitle = Boolean(
    surface.title?.trim() && surface.title.trim().toLowerCase() !== surface.id.trim().toLowerCase()
  );

  const body = (
    <A2UIRenderer
      key={surfaceRendererKey(surface)}
      component={surface.component}
      onAction={onAction}
      unboxRoot={interactive}
      surfaceTitle={title}
    />
  );

  if (!interactive) return <div className="my-2">{body}</div>;

  // A saved question form that the user has since replied to: Regent's forms
  // outlive their turn, so without this a reload would offer it again.
  if (isAnsweredQuestion(surface, answered)) {
    return (
      <div className="my-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="truncate text-xs font-medium text-neutral-600 dark:text-neutral-300">
            {hasExplicitTitle ? title : (questionLabel(surface) ?? title)}
          </span>
          <span className="text-[10px] font-mono text-neutral-400 dark:text-neutral-500 shrink-0">
            {t('a2uiSurface.answered')}
          </span>
          <BrutalButton
            size="xs"
            surface="flat"
            type="button"
            onClick={() => setShowOld((v) => !v)}
            className="shrink-0"
          >
            {showOld ? t('a2uiSurface.hide') : t('a2uiSurface.show')}
          </BrutalButton>
        </div>
        {showOld && (
          <div className="mt-2 opacity-70 pointer-events-none" aria-disabled="true">
            <A2UIRenderer component={surface.component} onAction={noAction} />
          </div>
        )}
      </div>
    );
  }

  if (superseded) {
    return (
      <div className="my-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className={labelClass}>{title}</span>
          <span className="text-[10px] font-mono text-neutral-400 dark:text-neutral-500 shrink-0">
            {t('a2uiSurface.updatedLater')}
          </span>
          <BrutalButton
            size="xs"
            surface="flat"
            type="button"
            onClick={() => setShowOld((v) => !v)}
            className="shrink-0"
          >
            {showOld ? t('a2uiSurface.hide') : t('a2uiSurface.show')}
          </BrutalButton>
        </div>
        {showOld && <div className="mt-2 opacity-70">{body}</div>}
      </div>
    );
  }

  const questionSurface = isQuestionSurface(surface);
  const inCanvas = !questionSurface && (entry?.location ?? surface.target) === 'canvas';
  const sidePanelPointer = (
    <div className="my-2 flex flex-wrap items-center gap-x-3 gap-y-1 border-l-2 border-neutral-300 py-1 pl-3 font-sans text-xs text-neutral-500 dark:border-zinc-700 dark:text-neutral-400">
      <span className="inline-flex min-w-0 items-center gap-1.5">
        <ViewColumnsIcon className="h-3.5 w-3.5 shrink-0" />
        <span className="truncate font-semibold text-brutal-black dark:text-neutral-200">
          {title}
        </span>
        <span>· {t('a2uiSurface.inSidePanel')}</span>
      </span>
      {ctx && (
        <span className="inline-flex shrink-0 items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => ctx.workspace.place(surface.id, 'inline')}
            className="font-medium text-neutral-600 underline decoration-neutral-300 underline-offset-2 transition-colors hover:text-brutal-black hover:decoration-brutal-black dark:text-neutral-300 dark:decoration-zinc-600 dark:hover:text-white"
          >
            {t('a2uiSurface.showHere')}
          </button>
          <span aria-hidden="true" className="text-neutral-300 dark:text-zinc-700">
            /
          </span>
          <button
            type="button"
            onClick={() => ctx.openInCanvas(surface)}
            className="font-medium text-neutral-600 underline decoration-neutral-300 underline-offset-2 transition-colors hover:text-brutal-black hover:decoration-brutal-black dark:text-neutral-300 dark:decoration-zinc-600 dark:hover:text-white"
          >
            {t('a2uiSurface.open')}
          </button>
        </span>
      )}
    </div>
  );

  const toolbarActions = (
    <>
      {ctx && !questionSurface && (
        <BrutalIconButton
          type="button"
          className="shrink-0"
          onClick={() => ctx.openInCanvas(surface)}
          label={t('a2uiSurface.openInSidePanel')}
        >
          <ViewColumnsIcon className="w-4 h-4 stroke-2" />
        </BrutalIconButton>
      )}
      {!questionSurface && <SaveSurfaceButton surface={surface} />}
      {!questionSurface && <FullscreenButton onClick={() => setFullscreen(true)} />}
    </>
  );

  return (
    <div className="group/surface relative my-2 min-w-0">
      {inCanvas ? (
        sidePanelPointer
      ) : hasExplicitTitle ? (
        <div className="flex items-center gap-2 min-w-0 py-1">
          <span className={`${labelClass} flex-1 min-h-7 flex items-center`}>{title}</span>
          <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover/surface:opacity-100 focus-within:opacity-100">
            {toolbarActions}
          </div>
        </div>
      ) : (
        !questionSurface && (
          <div className="absolute -top-3 right-2 z-10 flex shrink-0 items-center gap-0.5 border border-neutral-200 bg-white/95 p-0.5 shadow-sm backdrop-blur-xs opacity-0 transition-opacity group-hover/surface:opacity-100 focus-within:opacity-100 dark:border-zinc-700 dark:bg-zinc-900/95">
            {toolbarActions}
          </div>
        )
      )}
      <div ref={attachInline} className={inCanvas ? 'hidden' : undefined} />
      {!shared && host && createPortal(body, host)}

      <WorkspacePanel open={fullscreen} onClose={() => setFullscreen(false)}>
        <ExpandedSurfaceCard
          title={title}
          actions={<SaveSurfaceButton surface={surface} />}
          onShrink={() => setFullscreen(false)}
        >
          <div
            ref={attachFullscreen}
            className="flex-1 min-h-0 overflow-y-auto scrollbar-thin px-4 py-4 sm:px-6"
          />
        </ExpandedSurfaceCard>
      </WorkspacePanel>
    </div>
  );
};
