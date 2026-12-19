import React, { useMemo, useState } from 'react';
import { ChevronRightIcon, UserGroupIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useSubAgentStatus } from '../../hooks/useSubAgentStatus';
import { useEventBus } from '../../hooks/useEventBus';
import {
  pickHigherChatStatus,
  useChatsNeedingInput,
  type ActiveChatStatus,
} from '../../lib/sidebarChatStatus';
import { ChatStatusMark } from '../ChatStatusMark';
import { AgentAvatar } from '../sidebar/subAgentDisplay';
import type { AGUIPart } from '../../types/agui';
import { parseSubAgentArgs } from './SubAgentCallBlock';
import { parseSubAgentResult } from './subAgentResult';
import { isSubAgentActive, subAgentStatusLabel } from './subAgentStatus';

interface SubChat {
  taskId: string;
  chatId: string;
  title: string;
  status?: string;
  model?: string;
}

const TITLE_MAX = 60;
/** Past this many, the rest fold behind a count. */
const VISIBLE_SUB_CHATS = 3;

function shortTitle(description: string | undefined, fallback: string): string {
  const compact = (description ?? '').replace(/\s+/g, ' ').trim();
  if (!compact) return fallback;
  return compact.length <= TITLE_MAX ? compact : `${compact.slice(0, TITLE_MAX - 1)}…`;
}

/**
 * The sub-chats a reply spawned, under the bubble. Their cards sit inside the
 * folded activity rail, so without this a delegated run had no visible way in
 * from the conversation. One framed list, a row per child; past a few, the
 * rest fold behind a count.
 */
export const SubAgentReference: React.FC<{
  parts: AGUIPart[] | undefined;
  onOpen?: (taskId: string) => void;
}> = ({ parts, onOpen }) => {
  const { t } = useI18n();
  const { taskStates } = useSubAgentStatus();
  const [expanded, setExpanded] = useState(false);

  const subChats = useMemo<SubChat[]>(() => {
    if (!parts) return [];
    const seen = new Set<string>();
    const result: SubChat[] = [];
    for (const part of parts) {
      if (part.type !== 'tool' || part.toolName !== 'agent') continue;
      const persisted = parseSubAgentResult(part.output);
      // A blocking call names its task only once it returns; until then the
      // spawn event's tool call id is how its child is found.
      const taskId =
        persisted.taskId ??
        (part.toolCallId
          ? Object.values(taskStates).find((task) => task.tool_call_id === part.toolCallId)?.task_id
          : undefined);
      if (!taskId || seen.has(taskId)) continue;
      seen.add(taskId);
      result.push({
        taskId,
        chatId: taskStates[taskId]?.chat_id || `subagent-${taskId}`,
        title: shortTitle(parseSubAgentArgs(part.args).description, t('subAgents.title')),
        status: taskStates[taskId]?.status ?? persisted.status,
        model: taskStates[taskId]?.model_override ?? persisted.model,
      });
    }
    return result;
  }, [parts, taskStates, t]);

  const { isChatRunning } = useEventBus();
  const waits = useChatsNeedingInput();
  // The same marks the chat list puts on these chats' rows: waiting on you,
  // running, or nothing once settled. Only a run that ended badly says so,
  // since the list has no mark for that.
  const markFor = (chat: SubChat): ActiveChatStatus | null =>
    waits.get(chat.chatId) ??
    (isSubAgentActive(chat.status) || isChatRunning(chat.chatId) ? 'running' : null);
  const statusText = (chat: SubChat, mark: ActiveChatStatus | null): string =>
    mark === 'running'
      ? subAgentStatusLabel('running', t)
      : subAgentStatusLabel(chat.status ?? 'completed', t);

  if (!onOpen || subChats.length === 0) return null;

  const shown = expanded ? subChats : subChats.slice(0, VISIBLE_SUB_CHATS);
  const hidden = subChats.slice(shown.length);
  const hiddenMark = hidden.reduce<ActiveChatStatus | null>(
    (highest, chat) => pickHigherChatStatus(highest, markFor(chat)),
    null
  );
  const rowClass =
    'group/row flex w-full min-w-0 items-center gap-2.5 border-t border-neutral-200 px-3 py-2 text-left transition-colors hover:bg-neutral-50 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brutal-blue dark:border-zinc-700 dark:hover:bg-zinc-800';

  return (
    <div className="chat-subagent-reference w-full max-w-3xl pt-1">
      <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-900">
        <div className="flex items-center gap-2 px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
          <UserGroupIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {subChats.length === 1
            ? t('subAgents.referenceOneHeader')
            : t('subAgents.referenceMany', { count: subChats.length })}
        </div>
        {shown.map((chat) => {
          const mark = markFor(chat);
          return (
            <button
              key={chat.taskId}
              type="button"
              className={rowClass}
              onClick={() => onOpen(chat.taskId)}
              title={`${t('subAgents.openChat')} · ${chat.title}`}
            >
              <AgentAvatar model={chat.model} className="h-5 w-5 text-[7px]" />
              <span className="min-w-0 flex-1 truncate text-[13px] text-brutal-black dark:text-neutral-100">
                {chat.title}
              </span>
              {mark && <ChatStatusMark status={mark} decorative />}
              <span
                className={`shrink-0 text-[11px] ${chat.status === 'failed' ? 'text-red-600 dark:text-red-400' : 'text-neutral-500 dark:text-neutral-400'}`}
              >
                {statusText(chat, mark)}
              </span>
              <ChevronRightIcon
                className="h-3.5 w-3.5 shrink-0 text-neutral-300 transition-colors group-hover/row:text-neutral-600 dark:text-zinc-600 dark:group-hover/row:text-neutral-300"
                aria-hidden="true"
              />
            </button>
          );
        })}
        {hidden.length > 0 && (
          <button
            type="button"
            className={`${rowClass} text-[12px] text-neutral-500 dark:text-neutral-400`}
            onClick={() => setExpanded(true)}
            aria-expanded={false}
          >
            <span>{t('subAgents.referenceMore', { count: hidden.length })}</span>
            {hiddenMark && <ChatStatusMark status={hiddenMark} />}
          </button>
        )}
      </div>
    </div>
  );
};
