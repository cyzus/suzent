import React from 'react';
import {
  ArrowsUpDownIcon,
  CommandLineIcon,
  CursorArrowRaysIcon,
  GlobeAltIcon,
  PencilSquareIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import type { BrowserActionEvent } from '../../lib/browserPreview';

export interface BrowserActionStatusBarProps {
  action: BrowserActionEvent | null;
  acting: boolean;
  idleLabel: string;
  hint?: string;
}

function ActionGlyph({ command }: { command?: string }): React.ReactElement {
  const cls = 'h-3 w-3 shrink-0 text-neutral-500 dark:text-zinc-400';
  switch (command) {
    case 'click':
    case 'dblclick':
    case 'hover':
    case 'click_coords':
      return <CursorArrowRaysIcon className={cls} aria-hidden="true" />;
    case 'fill':
    case 'type':
      return <PencilSquareIcon className={cls} aria-hidden="true" />;
    case 'press':
      return <CommandLineIcon className={cls} aria-hidden="true" />;
    case 'scroll':
      return <ArrowsUpDownIcon className={cls} aria-hidden="true" />;
    default:
      return <GlobeAltIcon className={cls} aria-hidden="true" />;
  }
}

/**
 * Calm L0 26px telemetry bar showing what the agent is clicking, typing or
 * scrolling right now. Uses Suzent's semantic status mark (blue square for
 * active running work, neutral gray square at rest) and monochrome Heroicons.
 */
export function BrowserActionStatusBar({
  action,
  acting,
  idleLabel,
  hint,
}: BrowserActionStatusBarProps): React.ReactElement {
  const { t } = useI18n();
  const isActive = acting && action !== null;

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="browser-action-status-bar"
      data-acting={isActive ? 'true' : 'false'}
      className={`flex h-6.5 shrink-0 items-center justify-between gap-2 border-b border-neutral-200 px-2.5 font-mono text-[11px] transition-colors duration-150 dark:border-zinc-700 ${
        isActive
          ? 'bg-white text-brutal-black dark:bg-zinc-800 dark:text-zinc-100'
          : 'bg-neutral-50 text-neutral-500 dark:bg-zinc-900 dark:text-zinc-400'
      }`}
    >
      <div className="flex min-w-0 items-center gap-1.5">
        <span
          aria-hidden="true"
          className={
            isActive
              ? 'h-2 w-2 shrink-0 bg-brutal-blue motion-safe:animate-pulse dark:bg-blue-400'
              : 'h-2 w-2 shrink-0 bg-neutral-300 dark:bg-zinc-600'
          }
        />
        <ActionGlyph command={action?.command} />
        {isActive && action.step && (
          <span className="shrink-0 border border-neutral-300 bg-neutral-100 px-1 text-[9.5px] font-semibold leading-[13px] text-neutral-700 dark:border-zinc-600 dark:bg-zinc-700 dark:text-zinc-200">
            {action.step}
          </span>
        )}
        {isActive ? (
          <span className="truncate font-semibold tracking-tight" title={action.summary}>
            {action.summary}
          </span>
        ) : action ? (
          <span className="truncate" title={action.summary}>
            <span className="font-semibold uppercase text-neutral-400 dark:text-zinc-500">
              {t('browser.lastAction')}:
            </span>{' '}
            <span className="text-neutral-700 dark:text-zinc-300">{action.summary}</span>
          </span>
        ) : (
          <span className="truncate">{idleLabel}</span>
        )}
      </div>
      <span
        className={`shrink-0 text-[9.5px] uppercase tracking-wider ${
          isActive
            ? 'font-bold text-brutal-blue dark:text-blue-400'
            : 'text-neutral-400 dark:text-zinc-500'
        }`}
      >
        {isActive ? t('browser.agentActing') : (hint ?? '')}
      </span>
    </div>
  );
}
