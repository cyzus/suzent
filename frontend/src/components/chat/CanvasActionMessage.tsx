import React, { useState } from 'react';
import { ArrowTurnDownRightIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import {
  formatCanvasActionSummary,
  formatCanvasFieldValue,
  type ParsedCanvasAction,
} from '../../lib/canvasAction';

const COLLAPSED_FIELD_LIMIT = 6;

interface CanvasActionMessageProps {
  action: ParsedCanvasAction;
}

/**
 * Quiet user-side receipt for a Canvas button click or form submission.
 *
 * Aligns right like UserMessage and the mobile CanvasActionPill, using calm L0
 * hairline framing so structured selections read clearly without the raw
 * `[canvas: ...]` prefix, `surface_id`, or monospace JSON dump.
 */
export const CanvasActionMessage: React.FC<CanvasActionMessageProps> = ({ action }) => {
  const { t } = useI18n();
  const [expanded, setExpanded] = useState(false);

  const boolLabels = {
    yes: t('chatMessage.canvasAction.yes'),
    no: t('chatMessage.canvasAction.no'),
  };
  const title = action.title || t('chatMessage.canvasAction.fallbackTitle');
  const summary = formatCanvasActionSummary({ ...action, title }, boolLabels);
  const ariaLabel = t('chatMessage.canvasAction.chose', { label: summary || title });

  const hasDetails = action.fields.length > 0 || Boolean(action.fallbackText);
  const hasOverflowFields = action.fields.length > COLLAPSED_FIELD_LIMIT;
  const visibleFields =
    hasOverflowFields && !expanded ? action.fields.slice(0, COLLAPSED_FIELD_LIMIT) : action.fields;
  const remainingCount = action.fields.length - COLLAPSED_FIELD_LIMIT;

  if (!hasDetails) {
    return (
      <div className="flex w-full max-w-3xl min-w-0 justify-end pl-8 md:pl-16">
        <div
          className="inline-flex max-w-full min-w-0 items-center gap-1.5 border border-neutral-200 bg-neutral-50 px-3 py-1.5 text-xs text-neutral-600 select-text dark:border-zinc-700/80 dark:bg-zinc-800/70 dark:text-zinc-300"
          aria-label={ariaLabel}
        >
          <ArrowTurnDownRightIcon
            className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-zinc-500"
            aria-hidden="true"
          />
          <span className="min-w-0 font-medium leading-snug text-neutral-800 wrap-break-word dark:text-zinc-100">
            {title}
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="flex w-full max-w-3xl min-w-0 justify-end pl-8 md:pl-16">
      <div
        className="max-w-full min-w-0 border border-neutral-200 bg-neutral-50 px-3.5 py-2.5 text-xs text-neutral-700 select-text dark:border-zinc-700/80 dark:bg-zinc-800/70 dark:text-zinc-300"
        aria-label={ariaLabel}
      >
        <div className="flex min-w-0 items-start gap-1.5">
          <ArrowTurnDownRightIcon
            className="mt-0.5 h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-zinc-500"
            aria-hidden="true"
          />
          <span className="min-w-0 font-semibold leading-snug text-neutral-800 wrap-break-word dark:text-zinc-100">
            {title}
          </span>
        </div>

        {visibleFields.length > 0 && (
          <dl className="mt-2 flex flex-wrap gap-1.5 border-t border-neutral-200/80 pt-2 dark:border-zinc-700/70">
            {visibleFields.map((field) => {
              const valueText = formatCanvasFieldValue(field.value, boolLabels);
              const isFalseBool = field.value.kind === 'boolean' && !field.value.value;
              return (
                <div
                  key={field.rawKey}
                  className="inline-flex max-w-full min-w-0 flex-wrap items-baseline gap-x-1.5 gap-y-0.5 border border-neutral-200/90 bg-white px-2 py-0.5 dark:border-zinc-700 dark:bg-zinc-900/70"
                >
                  <dt className="min-w-0 text-[11px] text-neutral-500 wrap-break-word dark:text-zinc-400">
                    {field.label}
                  </dt>
                  <dd
                    className={`min-w-0 whitespace-pre-wrap font-medium wrap-break-word ${
                      isFalseBool
                        ? 'text-neutral-500 dark:text-zinc-400'
                        : 'text-neutral-800 dark:text-zinc-100'
                    }`}
                  >
                    {valueText}
                  </dd>
                </div>
              );
            })}
          </dl>
        )}

        {hasOverflowFields && (
          <button
            type="button"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
            className="mt-1.5 inline-flex items-center text-[11px] font-medium text-neutral-500 transition-colors hover:text-brutal-black dark:text-zinc-400 dark:hover:text-zinc-100"
          >
            {expanded
              ? t('chatMessage.canvasAction.showLess')
              : t('chatMessage.canvasAction.showMore', { count: remainingCount })}
          </button>
        )}

        {action.fallbackText && (
          <div className="mt-2 whitespace-pre-wrap border-t border-neutral-200/80 pt-2 text-xs leading-relaxed text-neutral-600 wrap-break-word dark:border-zinc-700/70 dark:text-zinc-300">
            {action.fallbackText}
          </div>
        )}
      </div>
    </div>
  );
};
