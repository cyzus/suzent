import React, { useMemo, useState } from 'react';
import { UserGroupIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useSubAgentStatus } from '../../hooks/useSubAgentStatus';
import { useEventBus } from '../../hooks/useEventBus';
import {
  pickHigherChatStatus,
  useChatsNeedingInput,
  type ActiveChatStatus,
} from '../../lib/sidebarChatStatus';
import { ChatStatusMark } from '../ChatStatusMark';
import type { AGUIPart } from '../../types/agui';
import { parseSubAgentArgs } from './SubAgentCallBlock';
import { parseSubAgentResult } from './subAgentResult';
import { isSubAgentActive, subAgentStatusLabel } from './subAgentStatus';

interface SubChat {
  taskId: string;
  chatId: string;
  title: string;
  status?: string;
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
 * from the conversation. One child opens directly; several fold into a list.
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
  const endNote = (chat: SubChat): string | null =>
    chat.status === 'failed' || chat.status === 'cancelled'
      ? subAgentStatusLabel(chat.status, t)
      : null;

  if (!onOpen || subChats.length === 0) return null;

  const single = subChats.length === 1 ? subChats[0] : null;
  const rowClass =
    'group/ref flex max-w-full min-w-0 items-center gap-1.5 py-0.5 text-left text-[12px] text-neutral-400 hover:text-neutral-700 dark:text-neutral-500 dark:hover:text-neutral-200';

  if (single) {
    const mark = markFor(single);
    const note = endNote(single);
    return (
      <div className="chat-subagent-reference w-full max-w-3xl">
        <button
          type="button"
          className={rowClass}
          onClick={() => onOpen(single.taskId)}
          title={`${t('subAgents.openChat')} · ${single.title}`}
        >
          <UserGroupIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 truncate">
            {t('subAgents.referenceOne', { title: single.title })}
          </span>
          {mark && <ChatStatusMark status={mark} />}
          {note && <span className="shrink-0 text-[11px]">· {note}</span>}
        </button>
      </div>
    );
  }

  // Shown open: the point of the line is seeing which one is still running
  // without a click. Past a few, the rest fold behind a count that still
  // carries their most urgent mark.
  const shown = expanded ? subChats : subChats.slice(0, VISIBLE_SUB_CHATS);
  const hidden = subChats.slice(shown.length);
  const hiddenMark = hidden.reduce<ActiveChatStatus | null>(
    (highest, chat) => pickHigherChatStatus(highest, markFor(chat)),
    null
  );

  return (
    <div className="chat-subagent-reference w-full max-w-3xl">
      <div className="flex items-center gap-1.5 py-0.5 text-[12px] text-neutral-400 dark:text-neutral-500">
        <UserGroupIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{t('subAgents.referenceMany', { count: subChats.length })}</span>
      </div>
      <div className="mt-0.5 max-h-60 overflow-y-auto border-l-2 border-neutral-200 pl-3 dark:border-zinc-700">
        {shown.map((chat) => {
          const mark = markFor(chat);
          const note = endNote(chat);
          return (
            <button
              key={chat.taskId}
              type="button"
              className={rowClass}
              onClick={() => onOpen(chat.taskId)}
              title={`${t('subAgents.openChat')} · ${chat.title}`}
            >
              <span className="min-w-0 truncate">{chat.title}</span>
              {mark && <ChatStatusMark status={mark} />}
              {note && <span className="shrink-0 text-[11px]">· {note}</span>}
            </button>
          );
        })}
        {hidden.length > 0 && (
          <button
            type="button"
            className={rowClass}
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
