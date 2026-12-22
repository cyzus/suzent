import { useMemo } from 'react';
import { useChatStates } from '../hooks/useChatStates';
import type { ChatStateRow } from './chatStates';
import { FOCAL_CHAT_ID } from './focalAgent';
import type { ChatSummary, Project } from '../types/api';

/**
 * Maximum visual indentation depth (0-based).
 * 0 = root, 1 = L2, 2 = L3; deeper nodes (L4+) keep their real logical depth
 * and parent relation but clamp visually at depth 2 so narrow sidebars stay readable.
 */
export const MAX_CHAT_TREE_VISUAL_DEPTH = 2;

export type ChatTreeRelation = 'root' | 'fork' | 'subagent';
export type TreeExpansionState = ReadonlySet<string> | ReadonlyMap<string, boolean>;

export function isSubagentChat(chat: Pick<ChatSummary, 'platform'>): boolean {
  return (chat.platform || '').toLowerCase() === 'subagent';
}

export function isScheduledChat(chat: Pick<ChatSummary, 'platform'>): boolean {
  return (chat.platform || '').toLowerCase() === 'cron';
}

export function isForkChat(chat: Pick<ChatSummary, 'platform' | 'forkedFromChatId'>): boolean {
  return !isSubagentChat(chat) && Boolean(chat.forkedFromChatId);
}

export function clearChatUnread(chats: ChatSummary[], chatId: string): ChatSummary[] {
  const index = chats.findIndex((chat) => chat.id === chatId && (chat.unreadCount ?? 0) > 0);
  if (index === -1) return chats;
  const next = chats.slice();
  next[index] = { ...chats[index], unreadCount: 0 };
  return next;
}

/** Chats started from outside (chat apps, ACP clients, circles, other people's Suzents). */
export const EXTERNAL_PROJECT_SLUG = 'social';

export function sortProjectsByName<T extends Pick<Project, 'id' | 'name'> & { slug?: string }>(
  projects: readonly T[]
): T[] {
  const isHome = (project: T): boolean => project.slug === 'default';
  const isExternal = (project: T): boolean => project.slug === EXTERNAL_PROJECT_SLUG;
  return [...projects].sort(
    (a, b) =>
      Number(isHome(b)) - Number(isHome(a)) ||
      Number(isExternal(a)) - Number(isExternal(b)) ||
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }) ||
      a.id.localeCompare(b.id)
  );
}

export interface ChatTreeRow {
  chat: ChatSummary;
  /** Real logical depth in the tree (0 = root). */
  depth: number;
  /** Visual indentation depth, clamped to MAX_CHAT_TREE_VISUAL_DEPTH. */
  visualDepth: number;
  /** True when logical depth exceeds MAX_CHAT_TREE_VISUAL_DEPTH. */
  clamped: boolean;
  relation: ChatTreeRelation;
  parentId: string | null;
  parentTitle: string | null;
  rootId: string;
  hasChildren: boolean;
  directChildCount: number;
  descendantCount: number;
  hasForkDescendant: boolean;
  isExpanded: boolean;
  isLastSibling: boolean;
  /** For each ancestor level 0..visualDepth-2, whether that ancestor has following siblings. */
  ancestorHasNext: boolean[];
}

export interface ChatDisplayGroup {
  lead: ChatSummary;
  rows: ChatSummary[];
  treeRows: ChatTreeRow[];
  time: number;
}

function hasScheduledAncestor(chat: ChatSummary, byId: ReadonlyMap<string, ChatSummary>): boolean {
  const seen = new Set<string>();
  let current: ChatSummary | undefined = chat;
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    if (isScheduledChat(current)) return true;
    current =
      isSubagentChat(current) && current.parentChatId ? byId.get(current.parentChatId) : undefined;
  }
  return false;
}

function resolveCandidateParent(
  chat: ChatSummary,
  byId: ReadonlyMap<string, ChatSummary>
): { parentId: string; relation: 'subagent' | 'fork' } | null {
  if (isSubagentChat(chat) && chat.parentChatId) {
    const parent = byId.get(chat.parentChatId);
    if (!parent || parent.id === chat.id) return null;
    if (chat.projectId && parent.projectId && chat.projectId !== parent.projectId) return null;
    return { parentId: parent.id, relation: 'subagent' };
  }
  if (chat.forkedFromChatId) {
    const parent = byId.get(chat.forkedFromChatId);
    if (!parent || parent.id === chat.id) return null;
    // Never nest a regular forked chat inside an excluded cron chat or its subagent descendants.
    if (hasScheduledAncestor(parent, byId)) return null;
    if (chat.projectId && parent.projectId && chat.projectId !== parent.projectId) return null;
    return { parentId: parent.id, relation: 'fork' };
  }
  return null;
}

/**
 * Resolve acyclic parent links across a set of chats.
 * Breaks any cycles deterministically so every chat remains reachable.
 */
export function resolveChatTreeParents(
  byId: ReadonlyMap<string, ChatSummary>,
  timeOf: (chat: ChatSummary) => number
): Map<string, { parentId: string; relation: 'subagent' | 'fork' }> {
  const parents = new Map<string, { parentId: string; relation: 'subagent' | 'fork' }>();
  for (const chat of byId.values()) {
    const candidate = resolveCandidateParent(chat, byId);
    if (candidate) parents.set(chat.id, candidate);
  }

  // Detect and break cycles deterministically by promoting the newest node in a cycle.
  const state = new Map<string, 'visiting' | 'done'>();
  for (const startId of parents.keys()) {
    if (state.get(startId) === 'done') continue;
    const path: string[] = [];
    const indexInPath = new Map<string, number>();
    let curr: string | undefined = startId;
    while (curr && parents.has(curr) && state.get(curr) !== 'done') {
      const cycleStart = indexInPath.get(curr);
      if (cycleStart !== undefined) {
        const cycleIds = path.slice(cycleStart);
        cycleIds.sort((a, b) => {
          const ca = byId.get(a);
          const cb = byId.get(b);
          const ta = ca ? timeOf(ca) : 0;
          const tb = cb ? timeOf(cb) : 0;
          return tb - ta || a.localeCompare(b);
        });
        parents.delete(cycleIds[0]);
        break;
      }
      indexInPath.set(curr, path.length);
      path.push(curr);
      state.set(curr, 'visiting');
      curr = parents.get(curr)?.parentId;
    }
    for (const id of path) state.set(id, 'done');
  }

  return parents;
}

/** Return ancestor chat IDs from direct parent up to root (cycle-safe). */
export function getChatAncestorIds(
  chatId: string,
  byId: ReadonlyMap<string, ChatSummary>
): string[] {
  const ancestors: string[] = [];
  const seen = new Set<string>([chatId]);
  let current = byId.get(chatId);
  while (current) {
    const candidate = resolveCandidateParent(current, byId);
    if (!candidate || seen.has(candidate.parentId)) break;
    seen.add(candidate.parentId);
    ancestors.push(candidate.parentId);
    current = byId.get(candidate.parentId);
  }
  return ancestors;
}

/**
 * Return whether a parent node is expanded given its direct children and user overrides.
 * Nodes with at least one direct Fork child default to expanded so independent branches
 * remain immediately visible; subagent-only parents default to collapsed.
 */
export function isChatTreeNodeExpanded(
  chatId: string,
  directChildren: readonly ChatSummary[],
  expansion: TreeExpansionState
): boolean {
  const defaultExpanded = directChildren.some((child) => isForkChat(child));
  if (expansion instanceof Map) {
    const override = expansion.get(chatId);
    return override !== undefined ? override : defaultExpanded;
  }
  if (expansion.has(chatId)) return true;
  return defaultExpanded;
}

/**
 * Recursively collect all subagent descendant chat IDs for cascade deletion.
 * Deliberately follows ONLY subagent `parentChatId` links and NEVER `forkedFromChatId`.
 * A selected ID that is itself a subagent descendant of another selected ID is included
 * so cascading bulk deletes can prune redundant child DELETE calls.
 */
export function collectSubagentDescendantIds(
  rootIds: Iterable<string>,
  chats: Iterable<ChatSummary>
): Set<string> {
  const rootSet = new Set<string>(rootIds);
  const parentById = new Map<string, string>();
  const allIds: string[] = [];
  for (const chat of chats) {
    allIds.push(chat.id);
    if (isSubagentChat(chat) && chat.parentChatId && chat.parentChatId !== chat.id) {
      parentById.set(chat.id, chat.parentChatId);
    }
  }
  const descendants = new Set<string>();
  for (const id of allIds) {
    const seen = new Set<string>([id]);
    let curr = parentById.get(id);
    while (curr && !seen.has(curr)) {
      if (rootSet.has(curr)) {
        descendants.add(id);
        break;
      }
      seen.add(curr);
      curr = parentById.get(curr);
    }
  }
  return descendants;
}

/**
 * Filter selected delete targets when cascading subagents so a selected subagent
 * already covered by a selected ancestor is not deleted twice (avoiding 404 rollbacks).
 * Preserves one target per cycle if selected chats form a subagent cycle.
 */
export function selectCascadeDeleteTargets(
  selectedIds: readonly string[],
  chats: Iterable<ChatSummary>
): string[] {
  const selectedSet = new Set(selectedIds);
  const parentById = new Map<string, string>();
  for (const chat of chats) {
    if (isSubagentChat(chat) && chat.parentChatId && chat.parentChatId !== chat.id) {
      parentById.set(chat.id, chat.parentChatId);
    }
  }
  const kept = new Set<string>();
  const targets: string[] = [];
  for (const id of selectedIds) {
    const seen = new Set<string>([id]);
    let curr = parentById.get(id);
    let coveredBySelectedAncestor = false;
    let partOfSelectedCycle = false;
    while (curr) {
      if (curr === id) {
        partOfSelectedCycle = true;
        break;
      }
      if (seen.has(curr)) break;
      if (selectedSet.has(curr)) {
        coveredBySelectedAncestor = true;
        if (kept.has(curr)) {
          partOfSelectedCycle = false;
          break;
        }
      }
      seen.add(curr);
      curr = parentById.get(curr);
    }
    if (!coveredBySelectedAncestor || partOfSelectedCycle) {
      kept.add(id);
      targets.push(id);
    }
  }
  return targets;
}

export function buildChatDisplayGroups(
  chats: readonly ChatSummary[],
  subagentsByParent?: ReadonlyMap<string, readonly ChatSummary[]>,
  expandedParents: TreeExpansionState = new Set<string>(),
  runningTimes?: ReadonlyMap<string, number>
): ChatDisplayGroup[] {
  const time = (chat: ChatSummary): number =>
    runningTimes?.get(chat.id) ?? (Date.parse(chat.updatedAt) || 0);

  // Merge input chats with any nested subagents supplied via subagentsByParent
  // (e.g. agentBuckets passes top-level chats + a separate subagentsByParent map).
  const byId = new Map<string, ChatSummary>();
  for (const chat of chats) {
    byId.set(chat.id, chat);
  }
  if (subagentsByParent && subagentsByParent.size > 0) {
    const queue = [...byId.keys()];
    while (queue.length > 0) {
      const parentId = queue.shift()!;
      for (const child of subagentsByParent.get(parentId) ?? []) {
        if (!byId.has(child.id)) {
          byId.set(child.id, child);
          queue.push(child.id);
        }
      }
    }
  }

  const parentLinks = resolveChatTreeParents(byId, time);

  // Build parent -> direct children adjacency list.
  const childrenByParent = new Map<string, ChatSummary[]>();
  for (const [childId, link] of parentLinks.entries()) {
    const child = byId.get(childId);
    if (!child) continue;
    const list = childrenByParent.get(link.parentId) ?? [];
    list.push(child);
    childrenByParent.set(link.parentId, list);
  }

  // Compute recursive subtree stats (max activity time, descendant count, fork presence).
  interface SubtreeStats {
    maxTime: number;
    descendantCount: number;
    hasForkDescendant: boolean;
  }
  const statsCache = new Map<string, SubtreeStats>();
  const getStats = (chat: ChatSummary): SubtreeStats => {
    const cached = statsCache.get(chat.id);
    if (cached) return cached;
    let maxTime = time(chat);
    let descendantCount = 0;
    let hasForkDescendant = false;
    for (const child of childrenByParent.get(chat.id) ?? []) {
      const childStats = getStats(child);
      if (childStats.maxTime > maxTime) maxTime = childStats.maxTime;
      descendantCount += 1 + childStats.descendantCount;
      if (parentLinks.get(child.id)?.relation === 'fork' || childStats.hasForkDescendant) {
        hasForkDescendant = true;
      }
    }
    const result = { maxTime, descendantCount, hasForkDescendant };
    statsCache.set(chat.id, result);
    return result;
  };

  for (const chat of byId.values()) {
    getStats(chat);
  }

  for (const list of childrenByParent.values()) {
    list.sort(
      (a, b) =>
        (statsCache.get(b.id)?.maxTime ?? time(b)) - (statsCache.get(a.id)?.maxTime ?? time(a)) ||
        a.id.localeCompare(b.id)
    );
  }

  const groups: ChatDisplayGroup[] = [];
  for (const chat of byId.values()) {
    if (isScheduledChat(chat)) continue;
    if (parentLinks.has(chat.id)) continue;

    const treeRows: ChatTreeRow[] = [];
    const walk = (
      node: ChatSummary,
      depth: number,
      relation: ChatTreeRelation,
      parentId: string | null,
      parentTitle: string | null,
      isLastSibling: boolean,
      ancestorHasNext: boolean[]
    ): void => {
      const kids = childrenByParent.get(node.id) ?? [];
      const stats = statsCache.get(node.id) ?? {
        maxTime: time(node),
        descendantCount: 0,
        hasForkDescendant: false,
      };
      const isExpanded = kids.length > 0 && isChatTreeNodeExpanded(node.id, kids, expandedParents);
      const visualDepth = Math.min(depth, MAX_CHAT_TREE_VISUAL_DEPTH);
      treeRows.push({
        chat: node,
        depth,
        visualDepth,
        clamped: depth > MAX_CHAT_TREE_VISUAL_DEPTH,
        relation,
        parentId,
        parentTitle,
        rootId: chat.id,
        hasChildren: kids.length > 0,
        directChildCount: kids.length,
        descendantCount: stats.descendantCount,
        hasForkDescendant: stats.hasForkDescendant,
        isExpanded,
        isLastSibling,
        ancestorHasNext,
      });

      if (kids.length > 0 && isExpanded) {
        kids.forEach((child, idx) => {
          const childRelation = parentLinks.get(child.id)?.relation ?? 'subagent';
          const childIsLast = idx === kids.length - 1;
          const nextAncestors = depth === 0 ? [] : [...ancestorHasNext, !isLastSibling];
          walk(
            child,
            depth + 1,
            childRelation,
            node.id,
            node.title || null,
            childIsLast,
            nextAncestors
          );
        });
      }
    };

    walk(chat, 0, 'root', null, null, true, []);
    groups.push({
      lead: chat,
      rows: treeRows.map((row) => row.chat),
      treeRows,
      time: statsCache.get(chat.id)?.maxTime ?? time(chat),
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

/**
 * Recursively roll up the highest-priority active status across all descendants of `chatId`.
 */
export function getCollapsedTreeStatus(
  chatId: string,
  childrenByParent: ReadonlyMap<string, readonly ChatSummary[]>,
  getChatStatus: (chat: ChatSummary) => ActiveChatStatus | null
): ActiveChatStatus | null {
  let highest: ActiveChatStatus | null = null;
  const visited = new Set<string>([chatId]);
  const queue = [...(childrenByParent.get(chatId) ?? [])];
  while (queue.length > 0) {
    const node = queue.shift()!;
    if (visited.has(node.id)) continue;
    visited.add(node.id);
    highest = pickHigherChatStatus(highest, getChatStatus(node));
    if (highest === 'approval') return highest;
    for (const child of childrenByParent.get(node.id) ?? []) {
      if (!visited.has(child.id)) queue.push(child);
    }
  }
  return highest;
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
  expandedSubagentParents: TreeExpansionState;
  getChatStatus: (chat: ChatSummary) => ActiveChatStatus | null;
}): {
  byId: Map<string, ChatSummary>;
  subagentsByParent: Map<string, ChatSummary[]>;
  treeChildrenByParent: Map<string, ChatSummary[]>;
  keptRowsByProject: Map<string, ChatSummary[]>;
  keptTreeRowsByProject: Map<string, ChatTreeRow[]>;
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
  const activeById = new Map<string, ChatSummary>();
  for (const chat of byId.values()) {
    if (chat.archived) continue;
    activeById.set(chat.id, chat);
    if (isSubagentChat(chat) && chat.parentChatId) {
      const list = subagentsByParent.get(chat.parentChatId) ?? [];
      list.push(chat);
      subagentsByParent.set(chat.parentChatId, list);
    }
  }
  for (const list of subagentsByParent.values()) {
    list.sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0));
  }

  const parentLinks = resolveChatTreeParents(activeById, (chat) => Date.parse(chat.updatedAt) || 0);
  const treeChildrenByParent = new Map<string, ChatSummary[]>();
  for (const [childId, link] of parentLinks.entries()) {
    const child = activeById.get(childId);
    if (!child) continue;
    const list = treeChildrenByParent.get(link.parentId) ?? [];
    list.push(child);
    treeChildrenByParent.set(link.parentId, list);
  }
  for (const list of treeChildrenByParent.values()) {
    list.sort((a, b) => (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0));
  }

  // Only the currently selected chat's tree stays rendered beneath a collapsed project.
  const keptRowsByProject = new Map<string, ChatSummary[]>();
  const keptTreeRowsByProject = new Map<string, ChatTreeRow[]>();
  const coveredByKept = new Set<string>();
  const selected = currentChatId ? activeById.get(currentChatId) : undefined;
  if (selected && selected.id !== FOCAL_CHAT_ID && selected.projectId) {
    const selectedPlatform = (selected.platform || '').toLowerCase();
    if (
      selectedPlatform !== 'cron' &&
      selectedPlatform !== 'focal' &&
      selected.projectId !== openProjectId
    ) {
      const ancestors = getChatAncestorIds(selected.id, activeById);
      const rootId = ancestors.length > 0 ? ancestors[ancestors.length - 1] : selected.id;
      const projectChats = [...activeById.values()].filter(
        (c) => c.projectId === selected.projectId
      );
      const groups = buildChatDisplayGroups(projectChats, undefined, expandedSubagentParents);
      const group = groups.find((g) => g.lead.id === rootId);
      if (group) {
        keptRowsByProject.set(selected.projectId, group.rows);
        keptTreeRowsByProject.set(selected.projectId, group.treeRows);
        // Mark the entire subtree (even collapsed descendants) as covered by the kept root,
        // since collapsed descendants roll their status onto the visible root/parent row.
        const stack = [group.lead.id];
        while (stack.length > 0) {
          const id = stack.pop()!;
          if (coveredByKept.has(id)) continue;
          coveredByKept.add(id);
          for (const child of treeChildrenByParent.get(id) ?? []) {
            stack.push(child.id);
          }
        }
      }
    }
  }

  // Unselected chats inside collapsed projects roll their status onto the project header.
  const projectStatuses = new Map<string, ActiveChatStatus>();
  for (const chat of activeById.values()) {
    const platform = (chat.platform || '').toLowerCase();
    if (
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

  return {
    byId,
    subagentsByParent,
    treeChildrenByParent,
    keptRowsByProject,
    keptTreeRowsByProject,
    projectStatuses,
  };
}
