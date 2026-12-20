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
 * Monochrome 12x12 linear action SVGs matching `ACTION_SVGS` in
 * `apps/desktop/src/desktopOverlayPage.ts` so browser and desktop CUA share
 * one unified visual icon language.
 */
function ActionGlyph({ command }: { command?: string }): React.ReactElement {
  const cls = 'h-3 w-3 shrink-0 text-neutral-500 dark:text-zinc-400';
  switch (command) {
    case 'dblclick':
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.4"
          aria-hidden="true"
        >
          <path d="M2 2L5.1 9.8L6.5 6.8L9.6 5.5L2 2Z" />
          <path d="M7.2 1.5H10.5V4.8" />
        </svg>
      );
    case 'click':
    case 'click_coords':
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          aria-hidden="true"
        >
          <path d="M2 1.8L5.3 10.2L6.8 6.9L10.2 5.5L2 1.8Z" />
        </svg>
      );
    case 'hover':
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          aria-hidden="true"
        >
          <line x1="6" y1="1.5" x2="6" y2="10.5" />
          <line x1="1.5" y1="6" x2="10.5" y2="6" />
        </svg>
      );
    case 'fill':
    case 'type':
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          aria-hidden="true"
        >
          <line x1="3.5" y1="2" x2="8.5" y2="2" />
          <line x1="6" y1="2" x2="6" y2="10" />
          <line x1="3.5" y1="10" x2="8.5" y2="10" />
        </svg>
      );
    case 'press':
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          aria-hidden="true"
        >
          <rect x="1.5" y="2.5" width="9" height="7" />
          <path d="M4 6.5H8V5" />
        </svg>
      );
    case 'scroll':
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          aria-hidden="true"
        >
          <path d="M4 4L6 2L8 4" />
          <path d="M4 8L6 10L8 8" />
          <line x1="6" y1="2.2" x2="6" y2="9.8" />
        </svg>
      );
    default:
      return (
        <svg
          className={cls}
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.4"
          aria-hidden="true"
        >
          <circle cx="6" cy="6" r="3.8" />
        </svg>
      );
  }
}

/**
 * Calm 1px monochrome telemetry footer aligned with Suzent's CUA / Skydive overlay
 * (`desktopOverlayPage.ts`): quiet neutral surfaces, 1px hairlines, and monochrome
 * linear glyphs with zero loud colored banners.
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
      className={`flex h-7 shrink-0 items-center justify-between gap-2 border-t border-neutral-200 px-2.5 text-[11px] transition-colors duration-150 dark:border-zinc-800 ${
        isActive
          ? 'bg-white text-zinc-900 dark:bg-zinc-900 dark:text-zinc-100'
          : 'bg-neutral-50/80 text-neutral-500 dark:bg-zinc-950/70 dark:text-zinc-400'
      }`}
    >
      <div className="flex min-w-0 items-center gap-1.5">
        <span
          aria-hidden="true"
          className={
            isActive
              ? 'h-1.5 w-1.5 shrink-0 bg-zinc-900 motion-safe:animate-pulse dark:bg-zinc-100'
              : 'h-1.5 w-1.5 shrink-0 bg-neutral-300 dark:bg-zinc-600'
          }
        />
        <ActionGlyph command={action?.command} />
        {isActive && action.step && (
          <span className="shrink-0 border border-neutral-300 bg-neutral-100 px-1 font-mono text-[9.5px] font-medium leading-[14px] tabular-nums text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
            {action.step}
          </span>
        )}
        {isActive ? (
          <span className="truncate font-mono text-[10.5px] font-medium" title={action.summary}>
            {action.summary}
          </span>
        ) : action ? (
          <span className="truncate font-sans" title={action.summary}>
            <span className="text-neutral-400 dark:text-zinc-500">{t('browser.lastAction')}:</span>{' '}
            <span className="font-mono text-[10.5px] text-neutral-700 dark:text-zinc-300">
              {action.summary}
            </span>
          </span>
        ) : (
          <span className="truncate font-sans">{idleLabel}</span>
        )}
      </div>
      <span
        className={`shrink-0 font-sans text-[10.5px] ${
          isActive
            ? 'font-medium text-zinc-700 dark:text-zinc-200'
            : 'text-neutral-400 dark:text-zinc-500'
        }`}
      >
        {isActive ? t('browser.agentActing') : (hint ?? '')}
      </span>
    </div>
  );
}
