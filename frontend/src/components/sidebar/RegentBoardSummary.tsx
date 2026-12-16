import type { JSX } from 'react';
import { useChatStates } from '../../hooks/useChatStates';
import { useI18n } from '../../i18n';
import {
  CHAT_STATES,
  chatStateGroupMark,
  chatStateRowMark,
  isBlockingChatWait,
  type ChatStateRow,
} from '../../lib/chatStates';
import { ChatStatusMark } from '../ChatStatusMark';
import { OverviewList } from '../chat/SidebarOverview';

/** Regent's board in one line: how many chats stand where. */
export function RegentBoardCounts(): JSX.Element | null {
  const { t } = useI18n();
  const rows = useChatStates().states?.chats ?? [];
  if (rows.length === 0) return null;
  return (
    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral-500 dark:text-neutral-400">
      {CHAT_STATES.map((state) => {
        const group = rows.filter((row) => row.state === state);
        if (group.length === 0) return null;
        return (
          <span key={state} className="flex items-center gap-1.5 tabular-nums">
            <ChatStatusMark status={chatStateGroupMark(state, group)} decorative />
            {t(`chatBoard.groups.${state}`)} {group.length}
          </span>
        );
      })}
    </div>
  );
}

/** The chats that need the user or are moving; the full board has the rest. */
export function RegentBoardList({
  onOpenChat,
}: {
  onOpenChat: (chatId: string) => void;
}): JSX.Element {
  const { t } = useI18n();
  const rows = useChatStates().states?.chats ?? [];
  const waiting = rows
    .filter((row) => row.state === 'waiting')
    .sort((left, right) => Number(isBlockingChatWait(right)) - Number(isBlockingChatWait(left)));
  const live = [...waiting, ...rows.filter((row) => row.state === 'running')];
  return (
    <OverviewList<ChatStateRow>
      items={live}
      empty={t('chatBoard.allClear')}
      getKey={(row) => row.chatId}
      renderMarker={(row) => <ChatStatusMark status={chatStateRowMark(row)} />}
      renderLabel={(row) => row.title}
      onSelect={(row) => onOpenChat(row.chatId)}
    />
  );
}

export function RegentWaitingCount(): JSX.Element | null {
  const rows = useChatStates().states?.chats ?? [];
  const waiting = rows.filter((row) => row.state === 'waiting').length;
  return waiting > 0 ? <>{waiting}</> : null;
}
