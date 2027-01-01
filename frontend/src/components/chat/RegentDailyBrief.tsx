import React, { useEffect } from 'react';
import { useChatStates } from '../../hooks/useChatStates';
import { useI18n } from '../../i18n';
import { plainSummary, type ChatStateRow } from '../../lib/chatStates';
import {
  briefReach,
  briefTitle,
  dailyBrief,
  formatDay,
  keepBrief,
  type DailyBrief,
  type DatedTurn,
} from '../../lib/dailyBrief';
import { ChatStatusMark } from '../ChatStatusMark';
import { ChatPrStatus } from '../sidebar/ChatPrStatus';
import { useOpenChat } from './openChatContext';

/**
 * The day's first look at Regent: what happened while the user was away. Once
 * they write, it moves to the to-do panel.
 */
export function RegentDailyBrief({ turns }: { turns: DatedTurn[] }): React.ReactElement | null {
  const { states } = useChatStates();
  const openChat = useOpenChat();
  const now = new Date();
  const { since, talkedToday } = briefReach(turns, now);
  const sinceTime = since.getTime();
  useEffect(() => keepBrief(talkedToday ? new Date(sinceTime) : null), [talkedToday, sinceTime]);
  const brief = states && !talkedToday && dailyBrief(states.chats, since, now);
  if (!brief) return null;
  return <DailyBriefView brief={brief} onOpenChat={(chatId) => void openChat?.(chatId)} />;
}

interface DailyBriefViewProps {
  brief: DailyBrief;
  onOpenChat: (chatId: string) => void;
}

export function DailyBriefView({ brief, onOpenChat }: DailyBriefViewProps): React.ReactElement {
  const { t, locale } = useI18n();

  return (
    <section
      aria-label={t('dailyBrief.title')}
      className="w-full border border-neutral-200 bg-white text-left dark:border-zinc-700 dark:bg-zinc-800"
    >
      <header className="flex flex-wrap items-baseline gap-x-2 px-4 pt-3 pb-1.5">
        <h2 className="text-[13px] font-semibold text-neutral-900 dark:text-white">
          {briefTitle(brief, t, locale)}
        </h2>
        <span className="ml-auto text-[11.5px] text-neutral-500 dark:text-zinc-400">
          {formatDay(new Date(), locale)}
        </span>
      </header>
      <div className="px-2">
        <DailyBriefItems brief={brief} onOpenChat={onOpenChat} />
      </div>
    </section>
  );
}

export function DailyBriefItems({ brief, onOpenChat }: DailyBriefViewProps): React.ReactElement {
  const { t } = useI18n();
  const rest = [
    brief.more > 0 && t('dailyBrief.more', { count: brief.more }),
    brief.running > 0 && t('dailyBrief.running', { count: brief.running }),
    brief.waiting > 0 && t('dailyBrief.waiting', { count: brief.waiting }),
  ].filter(Boolean);
  return (
    <>
      <ul>
        {brief.items.map((row) => (
          <BriefItem key={row.chatId} row={row} onOpen={() => onOpenChat(row.chatId)} />
        ))}
      </ul>
      <p className="px-2 pt-1.5 pb-3 text-[11.5px] text-neutral-500 empty:pb-1 dark:text-zinc-400">
        {rest.join(' · ')}
      </p>
    </>
  );
}

function BriefItem({ row, onOpen }: { row: ChatStateRow; onOpen: () => void }): React.ReactElement {
  const summary = row.todo?.outcome || (row.summary && plainSummary(row.summary));
  const finished = row.state === 'resolved' || row.todo?.kind === 'review';
  return (
    <li className="relative">
      <button
        type="button"
        onClick={onOpen}
        className={`flex w-full gap-2 rounded-xs px-2 py-1.5 text-left hover:bg-neutral-50 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:hover:bg-zinc-700/40 ${row.pr ? 'pr-28' : ''}`}
      >
        <span className="flex h-5 w-3.5 shrink-0 items-center justify-center">
          <ChatStatusMark status={finished ? 'resolved' : 'idle'} decorative />
        </span>
        <span className="min-w-0">
          <span className="block truncate text-[13px] leading-5 text-neutral-900 dark:text-white">
            {row.title}
          </span>
          {summary && (
            <span className="line-clamp-2 text-[12px] leading-relaxed text-neutral-500 dark:text-zinc-400">
              {summary}
            </span>
          )}
        </span>
      </button>
      {row.pr && <ChatPrStatus pr={row.pr} className="absolute top-2 right-2 text-[11.5px]" />}
    </li>
  );
}
