import React from 'react';
import { CheckIcon } from '@heroicons/react/24/outline';
import { useEventBus } from '../hooks/useEventBus';
import { useChatStates } from '../hooks/useChatStates';
import { useI18n } from '../i18n';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import type { ChatStatusMarkKind } from '../lib/chatStates';
import { useChatsNeedingInput, type InputNeeded } from '../lib/sidebarChatStatus';
import type { ChatSummary } from '../types/api';

const waitingOutline = 'border-2 border-neutral-500 dark:border-neutral-400';
const needsInput = 'bg-brutal-yellow ring-1 ring-inset ring-black/25';
const dotColors: Record<Exclude<ChatStatusMarkKind, 'resolved'>, string> = {
  approval: needsInput,
  running: 'bg-brutal-blue motion-safe:animate-pulse dark:bg-blue-400',
  question: needsInput,
  reply: waitingOutline,
  task: waitingOutline,
  idle: 'bg-neutral-300 dark:bg-zinc-600',
};

export function ChatStatusMark({
  status,
  decorative = false,
}: {
  status: ChatStatusMarkKind;
  /** Hide from assistive tech when the status label is already shown beside the mark. */
  decorative?: boolean;
}): React.ReactElement {
  const { t } = useI18n();
  const label = decorative
    ? undefined
    : status === 'running'
      ? t('chatList.labels.running')
      : status === 'idle' || status === 'resolved'
        ? t(`chatBoard.groups.${status}`)
        : t(`chatBoard.reason.${status}`);
  const accessibility = decorative
    ? { 'aria-hidden': true as const }
    : { role: 'img' as const, 'aria-label': label, title: label };

  if (status === 'resolved') {
    return (
      <span
        className="inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center text-neutral-500 dark:text-zinc-400"
        {...accessibility}
      >
        <CheckIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
      </span>
    );
  }

  const className = `inline-block h-2 w-2 shrink-0 rounded-xs ${dotColors[status]}`;
  return <span className={className} {...accessibility} />;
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
    <span className="absolute bottom-1 right-1 flex rounded-xs ring-2 ring-white dark:ring-zinc-800">
      <ChatStatusMark status={status} />
    </span>
  );
}
