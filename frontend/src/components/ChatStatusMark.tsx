import React from 'react';
import { useEventBus } from '../hooks/useEventBus';
import { useChatStates } from '../hooks/useChatStates';
import { useI18n } from '../i18n';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import { useChatsNeedingInput, type InputNeeded } from '../lib/sidebarChatStatus';
import type { ChatSummary } from '../types/api';

type Mark = 'approval' | 'running' | 'question' | 'reply' | 'task';
const waitingOutline = 'border-2 border-neutral-500 dark:border-neutral-400';
const needsInput = 'bg-brutal-yellow ring-1 ring-inset ring-black/25';
const colors: Record<Mark, string> = {
  approval: needsInput,
  running: 'bg-brutal-blue motion-safe:animate-pulse dark:bg-blue-400',
  question: needsInput,
  reply: waitingOutline,
  task: waitingOutline,
};

export function ChatStatusMark({ status }: { status: Mark }): React.ReactElement {
  const { t } = useI18n();
  const label =
    status === 'running' ? t('chatList.labels.running') : t(`chatBoard.reason.${status}`);
  return (
    <span
      className={`inline-block h-2 w-2 shrink-0 rounded-sm ${colors[status]}`}
      role="img"
      aria-label={label}
      title={label}
    />
  );
}

export function CurrentChatStatusMark({
  chatId,
  fetched,
  chats,
}: {
  chatId?: string | null;
  fetched?: boolean;
  chats?: readonly Pick<ChatSummary, 'id' | 'isRunning' | 'platform' | 'archived'>[];
}): React.ReactElement | null {
  const { states } = useChatStates();
  const { isChatRunning } = useEventBus();
  const waits = useChatsNeedingInput();

  const currentMeta = chatId ? chats?.find((chat) => chat.id === chatId) : undefined;
  const currentPlatform = (currentMeta?.platform || '').toLowerCase();
  const eligibleCurrentChatId =
    chatId &&
    chatId !== FOCAL_CHAT_ID &&
    !currentMeta?.archived &&
    currentPlatform !== 'cron' &&
    currentPlatform !== 'focal'
      ? chatId
      : null;

  const anyWait: InputNeeded | null = Array.from(waits.values()).includes('approval')
    ? 'approval'
    : waits.size > 0
      ? 'question'
      : null;
  const anyRunning =
    (eligibleCurrentChatId ? isChatRunning(eligibleCurrentChatId, fetched) : false) ||
    (states?.chats ?? []).some(
      (row) => row.chatId !== FOCAL_CHAT_ID && isChatRunning(row.chatId, row.state === 'running')
    ) ||
    (chats ?? []).some((chat) => {
      const platform = (chat.platform || '').toLowerCase();
      return (
        chat.id !== FOCAL_CHAT_ID &&
        !chat.archived &&
        platform !== 'cron' &&
        platform !== 'focal' &&
        isChatRunning(chat.id, chat.isRunning)
      );
    });

  const status =
    (eligibleCurrentChatId ? waits.get(eligibleCurrentChatId) : undefined) ??
    anyWait ??
    (anyRunning ? 'running' : null);
  if (!status) return null;
  return (
    <span className="absolute bottom-1 right-1 flex rounded-sm ring-2 ring-white dark:ring-zinc-800">
      <ChatStatusMark status={status} />
    </span>
  );
}
