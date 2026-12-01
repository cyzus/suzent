import { useMemo } from 'react';
import { useChatStates } from '../hooks/useChatStates';
import type { ChatStateRow } from './chatStates';
import { FOCAL_CHAT_ID } from './focalAgent';
import type { ChatSummary, Project } from '../types/api';

export function clearChatUnread(chats: ChatSummary[], chatId: string): ChatSummary[] {
  const index = chats.findIndex((chat) => chat.id === chatId && (chat.unreadCount ?? 0) > 0);
  if (index === -1) return chats;
  const next = chats.slice();
  next[index] = { ...chats[index], unreadCount: 0 };
  return next;
}

export function sortProjectsByName<T extends Pick<Project, 'id' | 'name'> & { slug?: string }>(
  projects: readonly T[]
): T[] {
  const isHome = (project: T): boolean => project.slug === 'default';
  return [...projects].sort(
    (a, b) =>
      Number(isHome(b)) - Number(isHome(a)) ||
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }) ||
      a.id.localeCompare(b.id)
  );
}

export interface ChatDisplayGroup {
  lead: ChatSummary;
  rows: ChatSummary[];
  time: number;
}

export function buildChatDisplayGroups(
  chats: readonly ChatSummary[],
  subagentsByParent: ReadonlyMap<string, readonly ChatSummary[]>,
  expandedSubagentParents: ReadonlySet<string>,
  runningTimes?: ReadonlyMap<string, number>
): ChatDisplayGroup[] {
  const time = (chat: ChatSummary): number =>
    runningTimes?.get(chat.id) ?? (Date.parse(chat.updatedAt) || 0);
  const presentIds = new Set(chats.map((chat) => chat.id));
  const attachedChildIds = new Set<string>();
  for (const chat of chats) {
    if (
      (chat.platform || '').toLowerCase() === 'subagent' &&
      chat.parentChatId &&
      presentIds.has(chat.parentChatId)
    ) {
      attachedChildIds.add(chat.id);
    }
  }

  const groups: ChatDisplayGroup[] = [];
  for (const chat of chats) {
    if ((chat.platform || '').toLowerCase() === 'cron') continue;
    if (attachedChildIds.has(chat.id)) continue;
    const children = expandedSubagentParents.has(chat.id)
      ? [...(subagentsByParent.get(chat.id) ?? [])].sort(
          (a, b) => time(b) - time(a) || a.id.localeCompare(b.id)
        )
      : [];
    groups.push({
      lead: chat,
      rows: [chat, ...children],
      time: time(chat),
    });
  }

  return groups.sort((a, b) => b.time - a.time || a.lead.id.localeCompare(b.lead.id));
}

export type InputNeeded = 'approval' | 'question';
export type ActiveChatStatus = InputNeeded | 'running';

const STATUS_PRIORITY: Record<ActiveChatStatus, number> = {
  approval: 3,
  question: 2,
  running: 1,
};

export function pickHigherChatStatus(
  a: ActiveChatStatus | null | undefined,
  b: ActiveChatStatus | null | undefined
): ActiveChatStatus | null {
  if (!a) return b ?? null;
  if (!b) return a;
  return STATUS_PRIORITY[b] > STATUS_PRIORITY[a] ? b : a;
}

export function useChatsNeedingInput(): ReadonlyMap<string, InputNeeded> {
  const { states } = useChatStates();
  return useMemo(() => {
    const waits = new Map<string, InputNeeded>();
    for (const row of states?.chats ?? []) {
      if (
        row.state === 'waiting' &&
        (row.waitingKind === 'approval' || row.waitingKind === 'question')
      ) {
        waits.set(row.chatId, row.waitingKind);
      }
    }
    for (const id of states?.questionChatIds ?? []) {
      if (id !== FOCAL_CHAT_ID) waits.set(id, 'question');
    }
    for (const id of states?.approvalChatIds ?? []) {
      if (id !== FOCAL_CHAT_ID) waits.set(id, 'approval');
    }
    return waits;
  }, [states]);
}

type TrackedChatRow = Pick<
  ChatStateRow,
  'chatId' | 'title' | 'projectId' | 'projectName' | 'state' | 'waitingKind' | 'lastActiveAt'
>;

export function collectCollapsedProjectRows({
  knownChats,
  trackedChats = [],
  openProjectId,
  currentChatId,
  expandedSubagentParents,
  getChatStatus,
}: {
  knownChats: Iterable<ChatSummary>;
  trackedChats?: readonly TrackedChatRow[];
  openProjectId: string;
  currentChatId: string | null;
  expandedSubagentParents: ReadonlySet<string>;
  getChatStatus: (chat: ChatSummary) => ActiveChatStatus | null;
}): {
  byId: Map<string, ChatSummary>;
  subagentsByParent: Map<string, ChatSummary[]>;
  keptRowsByProject: Map<string, ChatSummary[]>;
  projectStatuses: Map<string, ActiveChatStatus>;
} {
  const byId = new Map<string, ChatSummary>();
  for (const row of trackedChats) {
    if (row.chatId === FOCAL_CHAT_ID) continue;
    byId.set(row.chatId, {
      id: row.chatId,
      title: row.title,
      createdAt: row.lastActiveAt ?? '',
      updatedAt: row.lastActiveAt ?? '',
      messageCount: 0,
      projectId: row.projectId,
      projectName: row.projectName,
      isRunning: row.state === 'running',
    });
  }
  for (const chat of knownChats) {
    if (chat.id === FOCAL_CHAT_ID) continue;
    const prev = byId.get(chat.id);
    if (!prev) {
      byId.set(chat.id, chat);
    } else {
      byId.set(chat.id, {
        ...prev,
        ...chat,
        projectId: chat.projectId ?? prev.projectId ?? null,
        projectName: chat.projectName ?? prev.projectName ?? null,
      });
    }
  }

  const subagentsByParent = new Map<string, ChatSummary[]>();
  for (const chat of byId.values()) {
    if (chat.archived || (chat.platform || '').toLowerCase() !== 'subagent' || !chat.parentChatId) {
      continue;
    }
    const list = subagentsByParent.get(chat.parentChatId) ?? [];
    list.push(chat);
    subagentsByParent.set(chat.parentChatId, list);
  }
  for (const list of subagentsByParent.values()) {
    list.sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0));
  }

  // Only the currently selected chat (or its parent when a subagent is selected)
  // stays rendered as a row beneath a collapsed project.
  const keptRowsByProject = new Map<string, ChatSummary[]>();
  const coveredByKept = new Set<string>();
  const selected = currentChatId ? byId.get(currentChatId) : undefined;
  if (selected && !selected.archived && selected.id !== FOCAL_CHAT_ID && selected.projectId) {
    const selectedPlatform = (selected.platform || '').toLowerCase();
    if (
      selectedPlatform !== 'cron' &&
      selectedPlatform !== 'focal' &&
      selected.projectId !== openProjectId
    ) {
      const parent =
        selectedPlatform === 'subagent' && selected.parentChatId
          ? byId.get(selected.parentChatId)
          : undefined;
      if (parent && !parent.archived) {
        const children = subagentsByParent.get(parent.id) ?? [];
        const rows = [parent, ...(expandedSubagentParents.has(parent.id) ? children : [])];
        keptRowsByProject.set(selected.projectId, rows);
        coveredByKept.add(parent.id);
        for (const child of children) coveredByKept.add(child.id);
      } else {
        const children = subagentsByParent.get(selected.id) ?? [];
        const rows = [selected, ...(expandedSubagentParents.has(selected.id) ? children : [])];
        keptRowsByProject.set(selected.projectId, rows);
        coveredByKept.add(selected.id);
        for (const child of children) coveredByKept.add(child.id);
      }
    }
  }

  // Unselected chats inside collapsed projects roll their status onto the project header.
  const projectStatuses = new Map<string, ActiveChatStatus>();
  for (const chat of byId.values()) {
    const platform = (chat.platform || '').toLowerCase();
    if (
      chat.archived ||
      chat.id === FOCAL_CHAT_ID ||
      platform === 'cron' ||
      platform === 'focal' ||
      !chat.projectId ||
      chat.projectId === openProjectId ||
      coveredByKept.has(chat.id)
    ) {
      continue;
    }
    const status = getChatStatus(chat);
    if (!status) continue;
    const merged = pickHigherChatStatus(projectStatuses.get(chat.projectId), status);
    if (merged) projectStatuses.set(chat.projectId, merged);
  }

  return { byId, subagentsByParent, keptRowsByProject, projectStatuses };
}
