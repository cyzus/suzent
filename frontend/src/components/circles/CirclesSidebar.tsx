import React from 'react';
import { ChevronLeftIcon, PlusIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import type { CircleMessage } from '../../lib/circlesApi';
import { CountBadge } from '../CountBadge';
import { useCircles } from './CirclesProvider';
import { WorkingDot } from './WorkingDot';

function preview(
  message: CircleMessage | undefined,
  self: string | undefined,
  you: string
): string {
  if (!message) return '';
  const text = message.text.replace(/\s+/g, ' ').trim();
  if (message.author === 'system') return text;
  const who = message.author === 'human' && message.agent_id === self ? you : message.agent_id;
  return `${who}: ${text}`;
}

/** Replaces the chat list while Circles is open, so the app keeps one left sidebar. */
export function CirclesSidebar({ onBack }: { onBack: () => void }): React.ReactElement {
  const { t } = useI18n();
  const {
    circles,
    selectedId,
    select,
    unread,
    lastMessage,
    phase,
    setSetupOpen,
    selfNames,
    working,
  } = useCircles();

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-1 px-1.5 pt-1 pb-1">
        <button
          type="button"
          onClick={onBack}
          aria-label={t('circles.backToChats')}
          title={t('circles.backToChats')}
          className="flex min-w-0 flex-1 items-center gap-1 px-2 py-1.5 text-left text-xs font-semibold text-brutal-black transition-colors hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-700"
        >
          <ChevronLeftIcon className="h-4 w-4 shrink-0 stroke-2" aria-hidden="true" />
          <span className="truncate">{t('circles.back')}</span>
        </button>
        {phase === 'ready' && (
          <button
            type="button"
            onClick={() => setSetupOpen(true)}
            aria-label={t('circles.newCircle')}
            title={t('circles.newCircle')}
            className="flex h-8 w-8 shrink-0 items-center justify-center text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white"
          >
            <PlusIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>
      <nav
        aria-label={t('nav.circles')}
        className="min-h-0 flex-1 overflow-y-auto border-t border-neutral-200 px-1.5 py-1 dark:border-zinc-700"
      >
        {phase === 'ready' && circles.length === 0 && (
          <p className="px-2 py-3 text-xs text-neutral-500 dark:text-zinc-400">
            {t('circles.empty')}
          </p>
        )}
        {circles.map((circle) => {
          const selected = circle.circle_id === selectedId;
          const count = unread[circle.circle_id] ?? 0;
          return (
            <button
              key={circle.circle_id}
              type="button"
              aria-current={selected ? 'page' : undefined}
              onClick={() => select(circle.circle_id)}
              className={`flex w-full items-start gap-2 px-2 py-1.5 text-left transition-colors ${
                selected
                  ? 'bg-neutral-200/70 text-brutal-black dark:bg-zinc-700 dark:text-white'
                  : 'text-neutral-700 hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-300 dark:hover:bg-zinc-700 dark:hover:text-white'
              }`}
            >
              <span
                aria-hidden="true"
                className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center bg-zinc-900 text-[11px] font-bold text-white dark:bg-zinc-100 dark:text-zinc-900"
              >
                {circle.circle_name.slice(0, 1).toUpperCase()}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex min-w-0 items-center gap-1.5">
                  <span
                    className={`truncate text-xs ${selected || count > 0 ? 'font-semibold' : ''}`}
                  >
                    {circle.circle_name}
                  </span>
                  {working[circle.circle_id] && (
                    <span title={t('circles.workingNow')} className="flex items-center">
                      <WorkingDot />
                      <span className="sr-only">{t('circles.workingNow')}</span>
                    </span>
                  )}
                </span>
                <span className="block truncate text-[11px] text-neutral-500 dark:text-zinc-400">
                  {preview(
                    lastMessage[circle.circle_id],
                    selfNames[circle.circle_id],
                    t('circles.you')
                  )}
                </span>
              </span>
              {count > 0 && (
                <CountBadge
                  count={count}
                  className="mt-0.5"
                  aria-label={t('circles.unread', { count: String(count) })}
                />
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
}
