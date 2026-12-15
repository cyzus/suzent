import React, { useMemo, useState } from 'react';
import { UserGroupIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useSubAgentStatus } from '../../hooks/useSubAgentStatus';
import type { AGUIPart } from '../../types/agui';
import { DisclosureChevron } from '../DisclosureChevron';
import { parseSubAgentArgs } from './SubAgentCallBlock';
import { parseSubAgentResult } from './subAgentResult';
import { SubAgentStatusIcon, subAgentStatusLabel } from './subAgentStatus';

interface SubChat {
  taskId: string;
  title: string;
  status?: string;
}

const TITLE_MAX = 60;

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
        title: shortTitle(parseSubAgentArgs(part.args).description, t('subAgents.title')),
        status: taskStates[taskId]?.status ?? persisted.status,
      });
    }
    return result;
  }, [parts, taskStates, t]);

  if (!onOpen || subChats.length === 0) return null;

  const single = subChats.length === 1 ? subChats[0] : null;
  const label = single
    ? t('subAgents.referenceOne', { title: single.title })
    : t('subAgents.referenceMany', { count: subChats.length });
  const rowClass =
    'group/ref flex max-w-full min-w-0 items-center gap-1.5 py-0.5 text-left text-[12px] text-neutral-400 hover:text-neutral-700 dark:text-neutral-500 dark:hover:text-neutral-200';

  return (
    <div className="chat-subagent-reference w-full max-w-3xl">
      <button
        type="button"
        className={rowClass}
        onClick={() => (single ? onOpen(single.taskId) : setExpanded((value) => !value))}
        aria-expanded={single ? undefined : expanded}
        title={single ? `${t('subAgents.openChat')} · ${single.title}` : label}
      >
        <UserGroupIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span className="min-w-0 truncate">{label}</span>
        {single && <SubAgentStatusIcon status={single.status} className="h-3 w-3" />}
        {!single && (
          <DisclosureChevron
            expanded={expanded}
            className={`h-3 w-3 transition-[transform,opacity] ${expanded ? '' : 'opacity-0 group-hover/ref:opacity-100 group-focus-visible/ref:opacity-100'}`}
          />
        )}
      </button>
      {expanded && !single && (
        <div className="mt-0.5 max-h-60 overflow-y-auto border-l-2 border-neutral-200 pl-3 dark:border-zinc-700">
          {subChats.map((chat) => (
            <button
              key={chat.taskId}
              type="button"
              className={rowClass}
              onClick={() => onOpen(chat.taskId)}
              title={`${t('subAgents.openChat')} · ${chat.title}`}
            >
              <SubAgentStatusIcon status={chat.status} className="h-3 w-3" />
              <span className="sr-only">{subAgentStatusLabel(chat.status, t)}</span>
              <span className="min-w-0 truncate">{chat.title}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
