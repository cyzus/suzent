import React from 'react';
import { useI18n } from '../../i18n';
import type { BrowserActionEvent } from '../../lib/browserPreview';

export interface BrowserActionStatusBarProps {
  action: BrowserActionEvent | null;
  acting: boolean;
  idleLabel: string;
  hint?: string;
}

/**
 * Compact 24px NeoBrutalist ticker showing what the agent is clicking, typing
 * or scrolling right now. Placed outside native WebContentsView bounds so
 * desktop and preview surfaces share identical crisp action feedback.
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
      className={`flex h-6 shrink-0 items-center justify-between gap-2 border-b-2 border-brutal-black px-2.5 font-mono text-[10px] transition-colors duration-150 ${
        isActive
          ? 'bg-brutal-yellow font-bold text-brutal-black'
          : 'bg-neutral-50 text-neutral-600 dark:bg-zinc-900 dark:text-zinc-400'
      }`}
    >
      <div className="flex min-w-0 items-center gap-1.5">
        <span
          aria-hidden="true"
          className={
            isActive
              ? 'h-2 w-2 shrink-0 border border-brutal-black bg-brutal-black animate-pulse'
              : 'h-1.5 w-1.5 shrink-0 border border-brutal-black bg-brutal-yellow dark:border-zinc-500'
          }
        />
        {isActive && action.step && (
          <span className="shrink-0 border border-brutal-black bg-white px-1 text-[9px] font-black leading-[13px] text-brutal-black">
            {action.step}
          </span>
        )}
        {isActive ? (
          <span className="truncate font-extrabold tracking-tight" title={action.summary}>
            {action.summary}
          </span>
        ) : action ? (
          <span className="truncate" title={action.summary}>
            <span className="font-bold uppercase opacity-75">{t('browser.lastAction')}:</span>{' '}
            {action.summary}
          </span>
        ) : (
          <span className="truncate">{idleLabel}</span>
        )}
      </div>
      <span
        className={`shrink-0 text-[9px] uppercase tracking-wider ${
          isActive ? 'font-black text-brutal-black' : 'text-neutral-400 dark:text-zinc-500'
        }`}
      >
        {isActive ? t('browser.agentActing') : (hint ?? '')}
      </span>
    </div>
  );
}
