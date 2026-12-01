import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { CurrentChatStatusMark } from './ChatStatusMark';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import {
  buildChatDisplayGroups,
  collectCollapsedProjectRows,
  sortProjectsByName,
  type ActiveChatStatus,
} from '../lib/sidebarChatStatus';
import type { ChatSummary } from '../types/api';

const live = vi.hoisted(() => ({
  approvalChatIds: ['chat'] as string[],
  questionChatIds: [] as string[],
  chats: [] as Array<{
    chatId: string;
    title: string;
    projectId: string;
    projectName: string | null;
    state: 'running' | 'waiting' | 'idle' | 'resolved';
    waitingKind: 'approval' | 'question' | 'reply' | 'task' | null;
    waitingReason: string | null;
    summary: string | null;
    lastActiveAt: string | null;
    resolvedAt: string | null;
    openTasks: number;
    doneTasks: number;
  }>,
  runningIds: new Set<string>(['chat']),
}));
vi.mock('../hooks/useChatStates', () => ({ useChatStates: () => ({ states: live }) }));
vi.mock('../hooks/useEventBus', () => ({
  useEventBus: () => ({
    isChatRunning: (id: string, fetched?: boolean) => live.runningIds.has(id) || Boolean(fetched),
  }),
}));
vi.mock('../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));

it('keeps approval visible while running, then follows the stream after the decision', () => {
  live.approvalChatIds = ['chat'];
  live.questionChatIds = [];
  live.chats = [];
  live.runningIds = new Set(['chat']);

  const render = (): string => renderToStaticMarkup(<CurrentChatStatusMark chatId="chat" />);
  expect(render()).toContain('chatBoard.reason.approval');
  live.runningIds.clear();
  expect(render()).toContain('chatBoard.reason.approval');
  live.approvalChatIds = [];
  expect(render()).toBe('');
  live.runningIds.add('chat');
  expect(render()).toContain('chatList.labels.running');
});

it('surfaces streaming and input-needed chats from other projects while ignoring focal and archived', () => {
  live.approvalChatIds = [];
  live.questionChatIds = [];
  live.chats = [];
  live.runningIds = new Set(['proj-a-stream']);

  const render = (chatId: string | null): string =>
    renderToStaticMarkup(
      <CurrentChatStatusMark
        chatId={chatId}
        chats={[
          { id: 'proj-a-stream', isRunning: false },
          { id: 'proj-b-idle', isRunning: false },
        ]}
      />
    );

  expect(render('proj-b-idle')).toContain('chatList.labels.running');
  expect(render(null)).toContain('chatList.labels.running');
  expect(render(FOCAL_CHAT_ID)).toContain('chatList.labels.running');

  live.questionChatIds = ['proj-a-stream'];
  expect(render('proj-b-idle')).toContain('chatBoard.reason.question');

  // Focal or archived chats alone must not light up the collapsed sidebar mark.
  live.questionChatIds = [FOCAL_CHAT_ID];
  live.runningIds = new Set([FOCAL_CHAT_ID, 'archived-chat']);
  expect(
    renderToStaticMarkup(
      <CurrentChatStatusMark
        chatId={FOCAL_CHAT_ID}
        chats={[{ id: 'archived-chat', isRunning: true, archived: true }]}
      />
    )
  ).toBe('');
});

it('rolls status onto collapsed project headers unless the project is open or its chat is selected', () => {
  const chatAStreaming: ChatSummary = {
    id: 'a-stream',
    title: 'Streaming in A',
    createdAt: '2026-11-29T10:00:00Z',
    updatedAt: '2026-11-29T10:05:00Z',
    messageCount: 2,
    projectId: 'proj-a',
    projectName: 'Project A',
  };
  const chatAArchived: ChatSummary = {
    id: 'a-archived',
    title: 'Archived in A',
    createdAt: '2026-11-29T08:00:00Z',
    updatedAt: '2026-11-29T10:07:00Z',
    messageCount: 3,
    projectId: 'proj-a',
    projectName: 'Project A',
    archived: true,
  };
  const chatBStreaming: ChatSummary = {
    id: 'b-stream',
    title: 'Streaming in B',
    createdAt: '2026-11-29T10:04:00Z',
    updatedAt: '2026-11-29T10:04:00Z',
    messageCount: 2,
    projectId: 'proj-b',
    projectName: 'Project B',
  };
  const chatBOpen: ChatSummary = {
    id: 'b-open',
    title: 'Open in B',
    createdAt: '2026-11-29T10:06:00Z',
    updatedAt: '2026-11-29T10:06:00Z',
    messageCount: 1,
    projectId: 'proj-b',
    projectName: 'Project B',
  };

  const statuses = new Map<string, ActiveChatStatus>([
    ['a-stream', 'running'],
    ['a-archived', 'approval'],
    ['b-stream', 'running'],
  ]);

  // Viewing Project B: collapsed Project A shows status on its header, NOT as a kept chat row.
  const inProjectB = collectCollapsedProjectRows({
    knownChats: [chatAStreaming, chatAArchived, chatBStreaming, chatBOpen],
    openProjectId: 'proj-b',
    currentChatId: 'b-open',
    expandedSubagentParents: new Set(),
    getChatStatus: (chat) => statuses.get(chat.id) ?? null,
  });
  expect(inProjectB.keptRowsByProject.get('proj-a')).toBeUndefined();
  expect(inProjectB.projectStatuses.get('proj-a')).toBe('running');
  // Open project B shows statuses on its rows, never on its header.
  expect(inProjectB.projectStatuses.get('proj-b')).toBeUndefined();

  // Approval/question overrides running on a collapsed project header.
  statuses.set('a-stream', 'approval');
  const awaitingApproval = collectCollapsedProjectRows({
    knownChats: [chatAStreaming, chatBOpen],
    openProjectId: 'proj-b',
    currentChatId: 'b-open',
    expandedSubagentParents: new Set(),
    getChatStatus: (chat) => statuses.get(chat.id) ?? null,
  });
  expect(awaitingApproval.projectStatuses.get('proj-a')).toBe('approval');

  // When Project A is collapsed BUT its chat is selected, the row stays visible and the header omits the duplicate mark.
  const selectedInCollapsedA = collectCollapsedProjectRows({
    knownChats: [chatAStreaming, chatBOpen],
    openProjectId: 'proj-b',
    currentChatId: 'a-stream',
    expandedSubagentParents: new Set(),
    getChatStatus: (chat) => statuses.get(chat.id) ?? null,
  });
  expect(selectedInCollapsedA.keptRowsByProject.get('proj-a')?.map((c) => c.id)).toEqual([
    'a-stream',
  ]);
  expect(selectedInCollapsedA.projectStatuses.get('proj-a')).toBeUndefined();
});

it('pins Home first and sorts remaining projects alphabetically by name', () => {
  const ordered = sortProjectsByName([
    { id: '1', name: 'worldreasoner', slug: 'worldreasoner' },
    { id: '2', name: 'SUZENT', slug: 'suzent' },
    { id: '3', name: 'Enoxian', slug: 'enoxian' },
    { id: '4', name: 'Home', slug: 'default' },
    { id: '5', name: 'Cambridge', slug: 'cambridge' },
  ]);
  expect(ordered.map((p) => p.name)).toEqual([
    'Home',
    'Cambridge',
    'Enoxian',
    'SUZENT',
    'worldreasoner',
  ]);
});

it('keeps expanded subagents attached right beneath their parent regardless of older timestamps', () => {
  const parentNewer: ChatSummary = {
    id: 'parent-1',
    title: '继续未完成的对话',
    createdAt: '2026-11-29T01:00:00Z',
    updatedAt: '2026-11-29T02:54:00Z',
    messageCount: 10,
  };
  const siblingBetween: ChatSummary = {
    id: 'sibling-2',
    title: 'Orca调研及借鉴分析',
    createdAt: '2026-11-29T02:00:00Z',
    updatedAt: '2026-11-29T02:51:00Z',
    messageCount: 6,
  };
  const childOlder: ChatSummary = {
    id: 'sub-1',
    title: 'Sidebar Project Streaming Fix Verification',
    createdAt: '2026-11-29T01:50:00Z',
    updatedAt: '2026-11-29T01:52:00Z',
    messageCount: 2,
    platform: 'subagent',
    parentChatId: 'parent-1',
  };
  const orphanSubagent: ChatSummary = {
    id: 'sub-orphan',
    title: 'Orphan Subagent',
    createdAt: '2026-11-29T00:30:00Z',
    updatedAt: '2026-11-29T00:40:00Z',
    messageCount: 1,
    platform: 'subagent',
    parentChatId: 'missing-parent',
  };

  const subagentsByParent = new Map<string, ChatSummary[]>([['parent-1', [childOlder]]]);

  const collapsed = buildChatDisplayGroups(
    [siblingBetween, childOlder, parentNewer, orphanSubagent],
    subagentsByParent,
    new Set()
  );
  expect(collapsed.flatMap((g) => g.rows.map((r) => r.id))).toEqual([
    'parent-1',
    'sibling-2',
    'sub-orphan',
  ]);

  const expanded = buildChatDisplayGroups(
    [siblingBetween, childOlder, parentNewer, orphanSubagent],
    subagentsByParent,
    new Set(['parent-1'])
  );
  expect(expanded[0]?.time).toBe(Date.parse(parentNewer.updatedAt));
  expect(expanded.flatMap((g) => g.rows.map((r) => r.id))).toEqual([
    'parent-1',
    'sub-1',
    'sibling-2',
    'sub-orphan',
  ]);
});

it('keeps three streaming chats in order across sidebar refreshes', () => {
  const chats = ['a', 'b', 'c'].map((id, i) => ({
    id,
    title: id,
    createdAt: '',
    updatedAt: new Date(3000 - i * 1000).toISOString(),
    messageCount: 1,
  }));
  const times = new Map(chats.map((chat) => [chat.id, Date.parse(chat.updatedAt)]));
  for (const chat of chats) {
    chat.updatedAt = new Date(9000).toISOString();
    const groups = buildChatDisplayGroups([...chats].reverse(), new Map(), new Set(), times);
    expect(groups.map((group) => group.lead.id)).toEqual(['a', 'b', 'c']);
  }
});
