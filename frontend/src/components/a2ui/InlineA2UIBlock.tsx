/**
 * InlineA2UIBlock — renders a ```a2ui fenced block streamed directly inside
 * assistant prose with zero tool-call round-trips.
 *
 * - While streaming, repairs partial JSON to progressively assemble cards,
 *   metrics, tables, charts, and timelines as tokens arrive.
 * - While an `html` escape-hatch block is still incomplete mid-stream, shows a
 *   calm shimmer placeholder instead of reloading an unfinished iframe every frame.
 * - Once complete, delegates interactive actions (`onAction`) and pop-out to
 *   Canvas to `InlineSurfaceContext` when available.
 * - If the finished block is not valid A2UI JSON, falls back cleanly to a
 *   standard code block so content is never lost.
 */

import React, { useMemo } from 'react';
import { ViewColumnsIcon } from '@heroicons/react/24/outline';
import { parseInlineA2UI } from '../../lib/a2uiInlineParser';
import { useI18n } from '../../i18n';
import { BrutalIconButton } from '../BrutalButton';
import { A2UIRenderer } from './A2UIRenderer';
import { useInlineSurfaceContext } from './InlineSurfaceContext';

interface Props {
  content: string;
  isStreaming: boolean;
  fallback: React.ReactNode;
}

const noopAction = (): void => {};

export const InlineA2UIBlock: React.FC<Props> = ({ content, isStreaming, fallback }) => {
  const { t } = useI18n();
  const ctx = useInlineSurfaceContext();

  const parsed = useMemo(() => parseInlineA2UI(content, isStreaming), [content, isStreaming]);

  if (!parsed) {
    if (isStreaming) {
      return (
        <div
          aria-busy="true"
          className="my-2.5 flex items-center gap-2.5 border border-neutral-200 bg-neutral-50/80 px-3.5 py-3 text-xs text-neutral-500 dark:border-zinc-700 dark:bg-zinc-900/70 dark:text-zinc-400"
        >
          <span className="h-2 w-2 animate-pulse bg-neutral-400 dark:bg-zinc-500" />
          <span>{t('a2uiSurface.buildingVisual')}</span>
        </div>
      );
    }
    return <>{fallback}</>;
  }

  const { surface, partial, pendingHtml } = parsed;

  if (pendingHtml) {
    return (
      <div
        aria-busy="true"
        className="my-2.5 flex flex-col gap-2.5 border border-neutral-200 bg-neutral-50/70 p-4 dark:border-zinc-700 dark:bg-zinc-900/70"
      >
        <div className="flex items-center gap-2 text-xs font-medium text-neutral-500 dark:text-zinc-400">
          <span className="h-2 w-2 animate-pulse bg-neutral-500 dark:bg-zinc-400" />
          <span>{surface.title || t('a2uiSurface.buildingVisual')}</span>
        </div>
        <div className="h-24 w-full animate-pulse bg-neutral-200/70 dark:bg-zinc-800/80" />
      </div>
    );
  }

  const handleAction = ctx
    ? (action: string, context: Record<string, unknown>) =>
        ctx.onAction(surface.id, action, context)
    : noopAction;

  return (
    <div className="group/inline-a2ui not-prose relative my-3 min-w-0">
      {!partial && ctx && (
        <div className="absolute -top-3 right-2 z-10 flex items-center gap-0.5 border border-neutral-200 bg-white/95 p-0.5 shadow-sm backdrop-blur-xs opacity-0 transition-opacity group-hover/inline-a2ui:opacity-100 focus-within:opacity-100 dark:border-zinc-700 dark:bg-zinc-900/95">
          <BrutalIconButton
            type="button"
            className="shrink-0"
            onClick={() => ctx.openInCanvas(surface)}
            label={t('a2uiSurface.openInSidePanel')}
          >
            <ViewColumnsIcon className="h-4 w-4 stroke-2" />
          </BrutalIconButton>
        </div>
      )}
      {surface.title && (
        <div className="mb-1.5 text-xs font-bold tracking-wide text-brutal-black dark:text-neutral-100">
          {surface.title}
        </div>
      )}
      <A2UIRenderer
        component={surface.component}
        onAction={handleAction}
        unboxRoot
        surfaceTitle={surface.title}
      />
    </div>
  );
};
