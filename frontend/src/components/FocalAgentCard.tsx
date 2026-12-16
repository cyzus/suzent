import React, { useEffect, useState } from 'react';
import { ArrowLeftIcon, ChevronDownIcon, ChevronUpIcon } from '@heroicons/react/24/outline';
import { RegentCube } from './regent/RegentCube';
import { RegentMark } from './regent/RegentMark';
import { resolveRegentActivity } from './regent/regentMotion';
import { regentState, useRegentNod } from './regent/regentState';
import { useI18n } from '../i18n';
import { useFocalStatus } from '../hooks/useFocalStatus';
import { FOCAL_CHAT_ID, type FocalAgentStatus } from '../lib/focalAgent';
import { hoverText } from '../lib/hoverText';

interface FocalAgentCardProps {
  active: boolean;
  onOpen: (chatId: string) => void;
  /** Leaves Regent; shown as a quiet back button on the open card. */
  onExit?: () => void;
  /** Set while another page fills the main area: the open card leads back to Regent's chat. */
  onReturn?: () => void;
  /** Smoothly folds the pinned 3D hero in place into a slim bar while scrolling. */
  collapsed?: boolean;
  /** Manual toggle for folding/expanding the pinned 3D hero. */
  onToggleCollapsed?: () => void;
}

export function FocalAgentCard({ active, onOpen }: FocalAgentCardProps): React.ReactElement {
  const status = useFocalStatus();
  return (
    <FocalAgentCardView
      status={status}
      active={active}
      onOpen={onOpen}
      nod={useRegentNod(status)}
    />
  );
}

interface FocalAgentCardViewProps extends FocalAgentCardProps {
  status: FocalAgentStatus | null;
  /** Bumped when Regent has something new to say; replays the mark's nod. */
  nod?: number;
}

/** "14:05" today, "Yesterday" for yesterday, a short date before that. */
function lastMessageTime(
  iso: string | null | undefined,
  locale: string,
  yesterday: string,
  now = new Date()
): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return null;
  const day = (date: Date): number =>
    new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const daysAgo = Math.round((day(now) - day(at)) / 86_400_000);
  if (daysAgo <= 0) return at.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
  if (daysAgo === 1) return yesterday;
  return at.toLocaleDateString(locale, { month: 'numeric', day: 'numeric' });
}

export function FocalAgentCardView({
  status,
  active,
  onOpen,
  onExit,
  onReturn,
  collapsed = false,
  onToggleCollapsed,
  nod = 0,
}: FocalAgentCardViewProps): React.ReactElement {
  const { t, locale } = useI18n();
  // Background check-ins, wake-ups and events land here as new messages, so the
  // card shows them instead of the sidebar listing Regent's schedule as tasks.
  const unread = Math.max(0, status?.unread ?? 0);
  const waiting = Math.max(0, status?.waiting ?? 0);
  const running = Math.max(0, status?.states?.running ?? 0);
  const working = Boolean(status?.running);
  const hasNews = unread > 0 && !active && Boolean(status?.lastMessage);
  const time = lastMessageTime(status?.lastMessageAt, locale, t('chatMessage.yesterday'));
  // Leaving Regent, however it happens, folds the profile back into its row.
  const [wasActive, setWasActive] = useState(active);
  const [retreating, setRetreating] = useState(false);
  if (wasActive !== active) {
    setWasActive(active);
    setRetreating(!active);
  }
  useEffect(() => {
    if (!retreating) return;
    const timer = setTimeout(() => setRetreating(false), 500);
    return () => clearTimeout(timer);
  }, [retreating]);

  const counts = [
    waiting > 0 ? t('chatList.focal.waitingCount', { count: waiting }) : null,
    running > 0 ? t('chatList.focal.runningCount', { count: running }) : null,
  ].filter(Boolean);
  const statusLine = hasNews
    ? status?.lastMessage
    : working
      ? [t('chatList.focal.working'), ...counts].join(' · ')
      : counts.length > 0
        ? counts.join(' · ')
        : t('chatList.focal.allClear');

  // Opening Regent turns its row into a pinned hero profile: the big 3D cube
  // stays pinned at the top of the sidebar and smoothly morphs in place into a
  // compact single-row header as the user scrolls down through threads.
  if (active) {
    return (
      <section
        aria-current={onReturn ? undefined : 'page'}
        aria-label={t('chatList.focal.name')}
        className={`group/regent regent-card-hero relative w-full overflow-hidden bg-white text-brutal-black transition-[height] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] dark:bg-zinc-800 dark:text-white ${
          collapsed ? 'h-[44px]' : 'h-[164px]'
        } ${onReturn ? 'hover:bg-neutral-50 dark:hover:bg-zinc-700/60' : ''}`}
      >
        {/* Full-card click target when collapsed (expands back) or returning from another view. */}
        {(onReturn || (collapsed && onToggleCollapsed)) && (
          <button
            type="button"
            onClick={onReturn ?? onToggleCollapsed}
            aria-label={onReturn ? t('chatList.focal.open') : t('chatList.regentQueue.backToTop')}
            title={onReturn ? t('chatList.focal.open') : t('chatList.regentQueue.backToTop')}
            className="absolute inset-0 z-10 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue"
          />
        )}

        {/* Back button stays pinned at top-left in both states. */}
        {onExit && (
          <button
            type="button"
            onClick={onExit}
            aria-label={t('chatList.focal.exit')}
            title={`${t('chatList.focal.exit')} (Esc)`}
            className={`absolute left-1 z-20 flex h-6 items-center gap-1 px-1 text-neutral-400 transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] hover:bg-neutral-100 hover:text-brutal-black group-hover/regent:text-neutral-600 focus-visible:text-brutal-black focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:text-zinc-500 dark:hover:bg-zinc-700 dark:hover:text-white dark:group-hover/regent:text-neutral-300 ${
              collapsed ? 'top-1/2 -translate-y-1/2' : 'top-1.5'
            }`}
          >
            <ArrowLeftIcon className="h-3.5 w-3.5 shrink-0 stroke-2" aria-hidden="true" />
            {!collapsed && (
              <span className="max-w-0 overflow-hidden whitespace-nowrap text-[11px] font-bold opacity-0 transition-all duration-200 group-hover/regent:max-w-16 group-hover/regent:opacity-100 group-focus-within/regent:max-w-16 group-focus-within/regent:opacity-100">
                {t('chatList.focal.exitShort')}
              </span>
            )}
          </button>
        )}

        {/* Collapse / expand toggle pinned at top-right. */}
        {onToggleCollapsed && (
          <button
            type="button"
            onClick={onToggleCollapsed}
            aria-label={
              collapsed
                ? t('chatList.regentQueue.backToTop')
                : t('chatList.regentQueue.collapseCard')
            }
            title={
              collapsed
                ? t('chatList.regentQueue.backToTop')
                : t('chatList.regentQueue.collapseCard')
            }
            className={`absolute right-1 z-20 flex h-6 w-6 items-center justify-center text-neutral-400 transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] hover:bg-neutral-100 hover:text-brutal-black dark:text-zinc-500 dark:hover:bg-zinc-700 dark:hover:text-white ${
              collapsed
                ? 'top-1/2 -translate-y-1/2 opacity-100'
                : 'top-1.5 opacity-0 group-hover/regent:opacity-100 focus-visible:opacity-100'
            }`}
          >
            {collapsed ? (
              <ChevronDownIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
            ) : (
              <ChevronUpIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
            )}
          </button>
        )}

        {/* The 3D RegentCube stays mounted and glides + scales smoothly in place. */}
        <span
          key={nod}
          className={`regent-hero-avatar pointer-events-none absolute flex origin-center transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            nod > 0 ? 'regent-nod' : ''
          } ${
            collapsed
              ? 'left-[44px] top-[20px] -translate-x-1/2 -translate-y-1/2 scale-[0.36]'
              : 'left-1/2 top-[6px] -translate-x-1/2 translate-y-0 scale-100'
          }`}
        >
          <RegentCube
            size={56}
            state={regentState(status)}
            activity={resolveRegentActivity(working, waiting > 0, unread > 0 && !active)}
          />
        </span>

        {/* Brand + Name glides smoothly from centered hero to left-aligned compact title. */}
        <span
          className={`regent-hero-text pointer-events-none absolute flex items-center gap-1.5 whitespace-nowrap transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            collapsed
              ? 'left-[66px] top-[22px] translate-x-0 -translate-y-1/2'
              : 'left-1/2 top-[92px] max-w-[calc(100%-16px)] -translate-x-1/2 translate-y-0'
          }`}
        >
          <span
            className={`font-mono text-[10px] font-bold uppercase tracking-wider text-neutral-500 transition-all duration-300 dark:text-neutral-400 ${
              collapsed ? 'max-w-0 overflow-hidden opacity-0' : 'max-w-[72px] shrink-0 opacity-100'
            }`}
          >
            {t('chatList.focal.brand')}
          </span>
          <span
            className={`truncate font-brutal font-black leading-none tracking-[-0.04em] transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
              collapsed ? 'text-[15px]' : 'text-lg [-webkit-text-stroke:0.6px_currentColor]'
            }`}
          >
            {t('chatList.focal.name')}
          </span>
        </span>

        {/* Role + live counts fade gently upward when folding in place. */}
        <div
          className={`pointer-events-none absolute inset-x-3 top-[116px] flex flex-col items-center gap-0.5 text-center transition-all duration-200 ease-out ${
            collapsed ? '-translate-y-2 opacity-0' : 'translate-y-0 opacity-100'
          }`}
        >
          <span className="regent-hero-text text-[11px] text-neutral-500 dark:text-neutral-400">
            {working ? t('chatList.focal.working') : t('chatList.focal.role')}
          </span>
          <span
            className={`regent-hero-text max-w-full truncate text-[11px] font-bold ${
              waiting > 0
                ? 'text-brutal-black dark:text-white'
                : 'text-neutral-500 dark:text-neutral-400'
            }`}
            title={hoverText(statusLine)}
          >
            {counts.length > 0 ? counts.join(' · ') : t('chatList.focal.allClear')}
          </span>
        </div>

        {/* Compact waiting badge fades in smoothly on the right when folded. */}
        {waiting > 0 && (
          <span
            aria-hidden={!collapsed}
            className={`pointer-events-none absolute right-[32px] top-1/2 -translate-y-1/2 rounded-xs bg-neutral-100 px-1.5 py-0.5 font-mono text-[10px] font-bold tabular-nums text-neutral-700 transition-all duration-200 dark:bg-zinc-700 dark:text-zinc-200 ${
              collapsed ? 'scale-100 opacity-100' : 'scale-90 opacity-0'
            }`}
          >
            {waiting}
          </span>
        )}
      </section>
    );
  }

  return (
    <button
      type="button"
      onClick={() => onOpen(status?.chatId ?? FOCAL_CHAT_ID)}
      aria-current={active ? 'page' : undefined}
      aria-label={t('chatList.focal.open')}
      className={`regent-crown-on-hover w-full px-2 py-2 min-h-9 flex items-center gap-2 text-left transition-colors text-brutal-black dark:text-white focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue ${active ? 'bg-neutral-200/70 dark:bg-zinc-700' : 'hover:bg-neutral-100 dark:hover:bg-zinc-700'}`}
    >
      {/* The mark itself shows Regent's state: scanning, a lit gem, or a nod. */}
      <span
        key={nod}
        className={`flex w-7 h-7 shrink-0 items-end justify-center ${retreating ? 'regent-row-mark-retreat' : nod > 0 ? 'regent-nod' : ''}`}
        aria-hidden="true"
      >
        <RegentMark size={26} state={regentState(status)} />
      </span>
      <span className={`min-w-0 flex-1 ${retreating ? 'regent-row-text-retreat' : ''}`}>
        <span className="flex items-baseline gap-1.5 min-w-0">
          <span className="font-mono text-xs font-bold tracking-wide shrink-0">
            {t('chatList.focal.name')}
          </span>
          {hasNews && time && (
            <span className="ml-auto shrink-0 text-[10px] tabular-nums text-neutral-400 dark:text-neutral-500">
              {time}
            </span>
          )}
        </span>
        <span className="mt-0.5 flex items-center gap-2 min-w-0">
          <span
            className={`min-w-0 flex-1 truncate text-[11px] ${hasNews || waiting > 0 ? 'text-brutal-black dark:text-white' : 'text-neutral-500 dark:text-neutral-400'}`}
            title={hoverText(statusLine)}
          >
            {statusLine}
          </span>
          {hasNews && (
            <span className="inline-flex h-4 min-w-4 shrink-0 items-center justify-center rounded-[3px] bg-neutral-900 px-1 text-[9px] font-extrabold tabular-nums text-white dark:bg-neutral-100 dark:text-neutral-900">
              {unread > 99 ? '99+' : unread}
            </span>
          )}
        </span>
      </span>
    </button>
  );
}

/**
 * Slim sticky Regent header revealed when the user scrolls past the full 3D
 * Regent hero card in the left sidebar. Clicking it scrolls smoothly back up
 * to reveal the 3D cube again.
 */
export function FocalCollapsedStickyBar({
  status,
  onExpand,
  onExit,
}: {
  status: FocalAgentStatus | null;
  onExpand: () => void;
  onExit?: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const waiting = Math.max(0, status?.waiting ?? 0);
  return (
    <div className="flex items-center gap-1.5 border-b border-neutral-200 px-2 py-1.5 dark:border-zinc-700">
      {onExit && (
        <button
          type="button"
          onClick={onExit}
          aria-label={t('chatList.focal.exit')}
          title={`${t('chatList.focal.exit')} (Esc)`}
          className="flex h-6 w-6 shrink-0 items-center justify-center text-neutral-500 hover:bg-neutral-100 hover:text-brutal-black dark:text-zinc-400 dark:hover:bg-zinc-700 dark:hover:text-white"
        >
          <ArrowLeftIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
        </button>
      )}
      <button
        type="button"
        onClick={onExpand}
        title={t('chatList.regentQueue.backToTop')}
        className="flex min-w-0 flex-1 items-center gap-1.5 text-left hover:opacity-80"
      >
        <span className="flex h-5 w-5 shrink-0 items-end justify-center" aria-hidden="true">
          <RegentMark size={19} state={regentState(status)} />
        </span>
        <span className="truncate font-mono text-xs font-extrabold tracking-tight text-brutal-black dark:text-white">
          {t('chatList.focal.name')}
        </span>
        {waiting > 0 && (
          <span className="ml-auto shrink-0 border border-brutal-black bg-brutal-yellow px-1 font-mono text-[9.5px] font-extrabold tabular-nums text-brutal-black">
            {waiting}
          </span>
        )}
      </button>
    </div>
  );
}
