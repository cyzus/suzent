import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RegentRightPanel } from './RegentRightPanel';
import { setRegentConsoleProjectFilter } from '../../lib/regentReturn';
import type { ChatStateRow } from '../../lib/chatStates';

const mockRows: ChatStateRow[] = [
  {
    chatId: 'chat-wait-1',
    title: 'Fix desktop minimap',
    projectId: 'proj-suzent',
    projectName: 'Suzent',
    state: 'waiting',
    waitingKind: 'approval',
    waitingReason: 'Waiting on approval for PR #999',
    summary: 'Ready to merge after confirmation',
    lastActiveAt: '2026-12-11T10:00:00Z',
    resolvedAt: null,
    openTasks: 1,
    doneTasks: 2,
  },
  {
    chatId: 'chat-idle-2',
    title: 'Research paper outline',
    projectId: 'proj-research',
    projectName: 'Research',
    state: 'idle',
    waitingKind: null,
    waitingReason: null,
    summary: 'Draft outline complete',
    lastActiveAt: '2026-12-10T10:00:00Z',
    resolvedAt: null,
    openTasks: 0,
    doneTasks: 3,
  },
];

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    locale: 'en-US',
    t: (key: string, values?: Record<string, string | number>) => {
      if (!values) return key;
      return `${key}:${Object.values(values).join(',')}`;
    },
  }),
}));

vi.mock('../../hooks/useChatStore', () => ({
  useChatCoreStore: () => ({
    switchToView: vi.fn(),
  }),
}));

vi.mock('../../hooks/useFocalStatus', () => ({
  useFocalStatus: () => ({
    status: {
      active: true,
      watching: 2,
      waiting: 1,
      running: 0,
      stalled: 0,
      unreadMailbox: 1,
      pendingWakeups: 1,
      nextWakeup: '2026-12-11T18:00:00Z',
      nextWakeupLabel: 'Evening check-in',
    },
    refresh: vi.fn(),
  }),
}));

vi.mock('../../hooks/useChatStates', () => ({
  useChatStates: () => ({
    states: {
      chats: mockRows,
      counts: { waiting: 1, running: 0, idle: 1, resolved: 0 },
    },
  }),
  resolveChat: vi.fn(),
}));

vi.mock('../../hooks/useArtifactIndex', () => ({
  useArtifactIndex: () => ({
    data: {
      projects: [{ id: 'proj-suzent', name: 'Suzent', count: 1 }],
      items: [
        {
          name: 'regent-design.png',
          path: 'artifacts/regent-design.png',
          project_id: 'proj-suzent',
          chat_id: 'chat-wait-1',
          chat_title: 'Fix desktop minimap',
          serve_chat_id: 'chat-wait-1',
          kind: 'image',
          size: 4096,
          modified: 1700000000,
        },
      ],
    },
    byChatId: new Map(),
    failed: false,
    refresh: vi.fn(),
  }),
}));

vi.mock('../../hooks/useProjects', () => ({
  useProjects: () => ({
    projects: [
      { id: 'proj-suzent', name: 'Suzent' },
      { id: 'proj-research', name: 'Research' },
    ],
  }),
}));

vi.mock('../../hooks/useMemorySection', () => ({
  useMemorySection: () => ({
    items: [],
    usedCount: 3,
    loading: false,
  }),
}));

vi.mock('../FileViewer', () => ({
  FileViewer: () => null,
}));
vi.mock('./ContextUsageSummary', () => ({
  ContextUsageSummary: () => React.createElement('div', null, 'context-usage-summary'),
}));
vi.mock('./ContextWindowStats', () => ({
  ContextWindowStats: () => React.createElement('div', null, 'context-window-stats'),
}));
vi.mock('./MemorySummary', () => ({
  MemoryDetails: () => React.createElement('div', null, 'memory-details'),
}));
vi.mock('./RepositoryContextView', () => ({
  RepositoryContextView: () => React.createElement('div', null, 'repo-context-view'),
}));

describe('RegentRightPanel', () => {
  beforeEach(() => {
    setRegentConsoleProjectFilter('');
  });

  it('renders Activity & Assets with Watching scope, status pills, and cross-project artifacts', () => {
    const html = renderToStaticMarkup(
      React.createElement(RegentRightPanel, {
        activeTab: 'overview',
        onSelectTab: vi.fn(),
        onOpenChat: vi.fn(),
      })
    );
    expect(html).toContain('sidebar.tabs.regentActivity');
    expect(html).toContain('sidebar.tabs.regentContext');
    expect(html).toContain('sidebar.regentPanel.watching');
    expect(html).toContain('sidebar.regentPanel.projectsCount:2');
    expect(html).toContain('chatBoard.groups.waiting');
    expect(html).toContain('regent-design.png');
  });

  it('scopes Watching rows and project label to the selected project filter', () => {
    setRegentConsoleProjectFilter('proj-research');
    const html = renderToStaticMarkup(
      React.createElement(RegentRightPanel, {
        activeTab: 'overview',
        onSelectTab: vi.fn(),
      })
    );
    expect(html).toContain('>Research</span>');
    expect(html).toContain('sidebar.regentPanel.clearProjectFilter');
    // Under proj-research, waiting count drops from 1 to 0 while idle stays 1.
    expect(html).toContain(
      'chatBoard.groups.waiting</span><span class="tabular-nums opacity-85">0'
    );
    expect(html).toContain('chatBoard.groups.idle</span><span class="tabular-nums opacity-85">1');
  });

  it('renders Runtime & Context flat rows without bordered inner cards', () => {
    const html = renderToStaticMarkup(
      React.createElement(RegentRightPanel, {
        activeTab: 'context',
        onSelectTab: vi.fn(),
      })
    );
    expect(html).toContain('sidebar.regentPanel.workspaceRow');
    expect(html).toContain('sidebar.regentPanel.instructionsRow');
    expect(html).toContain('context.md');
    expect(html).toContain('sidebar.regentPanel.memoryRow');
    expect(html).toContain('sidebar.regentPanel.wakeupsRow');
    expect(html).toContain('sidebar.regentPanel.contextSection');
    expect(html).toContain('sidebar.regentPanel.fixedTools:0');
    expect(html).toContain('context-window-stats');
    expect(html).toContain('context-usage-summary');
    expect(html.indexOf('context-window-stats')).toBeLessThan(
      html.indexOf('context-usage-summary')
    );
  });
});
