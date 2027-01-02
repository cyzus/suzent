import { createElement, type ComponentProps } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { GoalTasksProvider } from '../../hooks/useGoalTasks';
import { useChatBackgroundTasks } from '../../hooks/useBackgroundTasks';
import { ChatProvider } from '../../hooks/useChatStore';
import { ProjectProvider } from '../../hooks/useProjects';
import { I18nProvider } from '../../i18n';
import { FOCAL_CHAT_ID } from '../../lib/focalAgent';
import type { Task } from '../../types/api';
import {
  evaluateSidebarAutoOpen,
  resolveStatusDrawerAction,
  RightSidebar,
  type AutoOpenFlags,
  type StatusDrawerState,
} from './RightSidebar';

vi.mock('../../hooks/useBackgroundTasks', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../hooks/useBackgroundTasks')>()),
  useChatBackgroundTasks: vi.fn(),
}));
vi.mock('../sidebar/BrowserView', () => ({ BrowserView: () => null }));

describe('RightSidebar overview', () => {
  const task: Task = {
    id: 1,
    projectId: 'project-a',
    chatId: 'chat-a',
    title: 'Draft the plan',
    description: '',
    status: 'pending',
    blocks: [],
    blockedBy: [],
  };

  const renderSidebar = (props: Partial<ComponentProps<typeof RightSidebar>> = {}): string => {
    const sidebar = createElement(RightSidebar, {
      isOpen: true,
      onClose: () => {},
      onOpen: () => {},
      viewportWidthPx: 1280,
      currentChatId: 'chat-a',
      goal: null,
      tasks: [],
      kanban: null,
      ...props,
    });
    return renderToStaticMarkup(
      createElement(I18nProvider, {
        children: createElement(ProjectProvider, {
          children: createElement(ChatProvider, {
            enabled: false,
            children: createElement(GoalTasksProvider, { children: sidebar }),
          }),
        }),
      })
    );
  };

  it('omits both sections in a chat with no current or historical tasks', () => {
    vi.mocked(useChatBackgroundTasks).mockReturnValue({ tasks: [], loading: false });
    const html = renderSidebar();
    expect(html).not.toContain('>Tasks</span>');
    expect(html).not.toContain('>Background tasks</span>');
  });

  it('shows a current plan and historical background tasks', () => {
    vi.mocked(useChatBackgroundTasks).mockReturnValue({
      loading: false,
      tasks: [
        {
          task_id: 'shell_1',
          parent_chat_id: 'chat-a',
          chat_id: 'chat-a',
          description: 'Build the project',
          tools_allowed: [],
          status: 'completed',
          started_at: null,
        },
      ],
    });
    const html = renderSidebar({ tasks: [task] });
    expect(html).toContain('>Tasks</span>');
    expect(html).toContain('>Background tasks</span>');
    expect(html).toContain('>Build the project</span>');
  });

  it('omits the tasks section when only another chat in the project has tasks', () => {
    vi.mocked(useChatBackgroundTasks).mockReturnValue({ tasks: [], loading: false });
    const html = renderSidebar({ kanban: { goals: [], tasks: [{ ...task, chatId: 'chat-b' }] } });
    expect(html).not.toContain('>Tasks</span>');
  });

  it('omits the tasks section while the task list still belongs to the previous chat', () => {
    vi.mocked(useChatBackgroundTasks).mockReturnValue({ tasks: [], loading: false });
    const html = renderSidebar({ currentChatId: 'chat-b', goalChatId: 'chat-a', tasks: [task] });
    expect(html).not.toContain('>Tasks</span>');
  });

  it('orders Environment before Context, Tasks, and Background tasks without redundant fold toggles', () => {
    vi.mocked(useChatBackgroundTasks).mockReturnValue({
      loading: false,
      tasks: [
        {
          task_id: 'shell_1',
          parent_chat_id: 'chat-a',
          chat_id: 'chat-a',
          description: 'Run tests',
          tools_allowed: [],
          status: 'running',
          started_at: null,
        },
      ],
    });
    const html = renderSidebar({ tasks: [task] });
    const envIdx = html.indexOf('>Environment</span>');
    const ctxIdx = html.indexOf('>Context</span>');
    const tasksIdx = html.indexOf('>Tasks</span>');
    const bgIdx = html.indexOf('>Background tasks</span>');
    expect(envIdx).toBeGreaterThan(-1);
    expect(ctxIdx).toBeGreaterThan(envIdx);
    expect(tasksIdx).toBeGreaterThan(ctxIdx);
    expect(bgIdx).toBeGreaterThan(tasksIdx);
    // Only Context renders as a collapsible disclosure button; flat sections offer View all.
    expect((html.match(/aria-expanded=/g) ?? []).length).toBe(1);
    expect(html).toContain('View all');
  });
});

const baseFlags = (overrides: Partial<AutoOpenFlags> = {}): AutoOpenFlags => ({
  chatId: 'chat-a',
  file: false,
  fileToPreview: null,
  canvas: false,
  canvasResolved: true,
  subAgent: false,
  viewingSubAgentTaskId: null,
  webContext: false,
  forcedWebContextId: null,
  goal: false,
  goalResolved: true,
  ...overrides,
});

describe('evaluateSidebarAutoOpen', () => {
  it('closes the Canvas pane when its surface moves back into chat, only once', () => {
    const before = baseFlags({
      activeTab: 'canvas',
      canvasSurfaceId: 'a',
      canvasLocation: 'canvas',
    });
    const after = { ...before, canvasLocation: 'inline' as const };
    expect(evaluateSidebarAutoOpen(before, after).shouldClose).toBe(true);
    expect(evaluateSidebarAutoOpen(after, after).shouldClose).toBeUndefined();
    expect(evaluateSidebarAutoOpen(after, before).shouldClose).toBeUndefined();
  });

  it('does not close other tabs or mistake surface/chat switches for a move', () => {
    const before = baseFlags({
      activeTab: 'canvas',
      canvasSurfaceId: 'a',
      canvasLocation: 'canvas',
    });
    const after = { ...before, canvasLocation: 'inline' as const };
    for (const flags of [
      { ...after, activeTab: 'files' as const },
      { ...after, canvasSurfaceId: 'b' },
      { ...after, chatId: 'chat-b' },
      { ...after, canvasResolved: false },
      { ...after, file: true, fileToPreview: { path: '/a', name: 'a' } },
    ]) {
      expect(evaluateSidebarAutoOpen(before, flags).shouldClose).toBeUndefined();
    }
  });

  it('does not switch tabs or open when switching from New Chat (null) to a chat with tasks', () => {
    // 1. User is on New Chat (chatId: null); goalChatId is null so goalResolved is true, goal is false
    const onNewChat = baseFlags({
      chatId: null,
      goal: false,
      goalResolved: true,
    });

    // 2. Render 1 after clicking Chat B: chatId is 'chat-b', but fetch hasn't landed yet
    // (goalChatId is still null, so goalResolved is false)
    const switchRender1 = baseFlags({
      chatId: 'chat-b',
      goal: false,
      goalResolved: false,
    });
    expect(evaluateSidebarAutoOpen(onNewChat, switchRender1)).toEqual({
      nextTab: null,
      shouldOpen: false,
    });

    // 3. Render 2 when fetch for Chat B lands with existing tasks:
    // goalResolved transitions false -> true and goal is true.
    // Must NOT treat this initial load as a same-chat rise!
    const switchRender2 = baseFlags({
      chatId: 'chat-b',
      goal: true,
      goalResolved: true,
    });
    expect(evaluateSidebarAutoOpen(switchRender1, switchRender2)).toEqual({
      nextTab: null,
      shouldOpen: false,
    });
  });

  it('does not switch tabs when switching between two existing chats where target has tasks or canvas', () => {
    const onChatA = baseFlags({
      chatId: 'chat-a',
      canvas: false,
      canvasResolved: true,
      goal: false,
      goalResolved: true,
    });

    // Render 1 on switch to Chat B: async state not yet resolved for Chat B
    const chatBUnresolved = baseFlags({
      chatId: 'chat-b',
      canvas: false,
      canvasResolved: false,
      goal: false,
      goalResolved: false,
    });
    expect(evaluateSidebarAutoOpen(onChatA, chatBUnresolved)).toEqual({
      nextTab: null,
      shouldOpen: false,
    });

    // Render 2 on Chat B: canvas and goal resolve with existing content
    const chatBResolved = baseFlags({
      chatId: 'chat-b',
      canvas: true,
      canvasResolved: true,
      goal: true,
      goalResolved: true,
    });
    expect(evaluateSidebarAutoOpen(chatBUnresolved, chatBResolved)).toEqual({
      nextTab: null,
      shouldOpen: false,
    });
  });

  it('leaves the sidebar alone when a chat gets its first tasks', () => {
    const before = baseFlags({ chatId: 'chat-b', activeTab: 'files' });
    expect(evaluateSidebarAutoOpen(before, { ...before, goal: true })).toEqual({
      nextTab: null,
      shouldOpen: false,
    });
  });

  it("opens Regent's board when its first tasks arrive", () => {
    const before = baseFlags({ chatId: FOCAL_CHAT_ID });
    expect(evaluateSidebarAutoOpen(before, { ...before, goal: true })).toEqual({
      nextTab: 'plan',
      shouldOpen: true,
    });
  });

  it('auto-switches to canvas when a surface genuinely rises within an already-resolved chat', () => {
    const beforeCanvas = baseFlags({
      chatId: 'chat-b',
      canvas: false,
      canvasResolved: true,
    });
    const afterCanvasCreated = baseFlags({
      chatId: 'chat-b',
      canvas: true,
      canvasResolved: true,
    });
    expect(evaluateSidebarAutoOpen(beforeCanvas, afterCanvasCreated)).toEqual({
      nextTab: 'canvas',
      shouldOpen: true,
    });
  });

  it('auto-switches to files, agents, or browser when explicitly clicked within the same chat', () => {
    const prev = baseFlags({ chatId: 'chat-b' });
    const fileClicked = baseFlags({
      chatId: 'chat-b',
      file: true,
      fileToPreview: { path: '/workspace/a.txt', name: 'a.txt', nonce: 1 },
    });
    expect(evaluateSidebarAutoOpen(prev, fileClicked)).toEqual({
      nextTab: 'files',
      shouldOpen: true,
    });

    const agentClicked = baseFlags({
      chatId: 'chat-b',
      subAgent: true,
      viewingSubAgentTaskId: 'task-123',
    });
    expect(evaluateSidebarAutoOpen(prev, agentClicked)).toEqual({
      nextTab: 'agents',
      shouldOpen: true,
    });

    const webClicked = baseFlags({
      chatId: 'chat-b',
      webContext: true,
      forcedWebContextId: 'web-ctx-1',
    });
    expect(evaluateSidebarAutoOpen(prev, webClicked)).toEqual({
      nextTab: 'browser',
      shouldOpen: true,
    });
  });

  it('switches to the canvas each time a chat surface is popped out', () => {
    const prev = baseFlags({ canvas: true, canvasRequestNonce: 1 });
    expect(evaluateSidebarAutoOpen(prev, { ...prev, canvasRequestNonce: 2 })).toEqual({
      nextTab: 'canvas',
      shouldOpen: true,
    });
    expect(evaluateSidebarAutoOpen(prev, prev)).toEqual({ nextTab: null, shouldOpen: false });
  });
});

describe('Focal Agent session board', () => {
  it('opens the board when arriving on the Focal chat with room for it', () => {
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: 'chat-a' }),
        baseFlags({ chatId: 'focal-suzent', focalBoard: 'open' })
      )
    ).toEqual({ nextTab: 'plan', shouldOpen: true });
  });

  it('closes the board on arrival when the user closed it there last time', () => {
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: 'chat-a' }),
        baseFlags({ chatId: 'focal-suzent', focalBoard: 'closed' })
      )
    ).toEqual({ nextTab: null, shouldOpen: false, shouldClose: true });
  });

  it('leaves the sidebar alone on narrow screens and once already on the Focal chat', () => {
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: 'chat-a' }),
        baseFlags({ chatId: 'focal-suzent' })
      )
    ).toEqual({ nextTab: null, shouldOpen: false });
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: 'focal-suzent', focalBoard: 'open' }),
        baseFlags({ chatId: 'focal-suzent', focalBoard: 'open' })
      )
    ).toEqual({ nextTab: null, shouldOpen: false });
  });
});

describe('RightSidebar Option A (status base plate + workspace drawer)', () => {
  const baseState = (overrides: Partial<StatusDrawerState> = {}): StatusDrawerState => ({
    isFocal: false,
    isNewChat: false,
    isOpen: true,
    activeTab: 'overview',
    statusBaseOpen: true,
    overlayMode: null,
    lastWorkspaceTab: 'files',
    regentStatusTab: 'overview',
    ...overrides,
  });

  it('switches cleanly from default Status Bar to Files without popping an overlay', () => {
    const next = resolveStatusDrawerAction(baseState(), {
      type: 'click_workspace_tab',
      tabId: 'files',
    });
    expect(next).toEqual({
      isOpen: true,
      activeTab: 'files',
      statusBaseOpen: true,
      overlayMode: null,
    });
  });

  it('returns to the docked Status Bar when closing a workspace drawer while status base is on', () => {
    const onFiles = baseState({ activeTab: 'files' });
    expect(resolveStatusDrawerAction(onFiles, { type: 'toggle_workspace_drawer' })).toEqual({
      isOpen: true,
      activeTab: 'overview',
      statusBaseOpen: true,
      overlayMode: null,
      expandContext: false,
    });
    expect(
      resolveStatusDrawerAction(onFiles, { type: 'click_workspace_tab', tabId: 'files' })
    ).toEqual({
      isOpen: true,
      activeTab: 'overview',
      statusBaseOpen: true,
      overlayMode: null,
      expandContext: false,
    });
  });

  it('pops a compact overlay only when Status/Context is clicked over an open workspace drawer, and docks back on drawer close', () => {
    const onFiles = baseState({ activeTab: 'files' });
    const withOverlay = resolveStatusDrawerAction(onFiles, { type: 'click_overview' });
    expect(withOverlay).toEqual({
      isOpen: true,
      activeTab: 'files',
      statusBaseOpen: true,
      overlayMode: 'overview',
    });

    const dockedBack = resolveStatusDrawerAction(
      { ...onFiles, overlayMode: 'overview' },
      { type: 'toggle_workspace_drawer' }
    );
    expect(dockedBack).toEqual({
      isOpen: true,
      activeTab: 'overview',
      statusBaseOpen: true,
      overlayMode: null,
      expandContext: false,
    });

    const withContextOverlay = resolveStatusDrawerAction(onFiles, { type: 'click_context' });
    expect(withContextOverlay.overlayMode).toBe('context');
    const contextDockedBack = resolveStatusDrawerAction(
      { ...onFiles, overlayMode: 'context' },
      { type: 'toggle_workspace_drawer' }
    );
    expect(contextDockedBack).toEqual({
      isOpen: true,
      activeTab: 'overview',
      statusBaseOpen: true,
      overlayMode: null,
      expandContext: true,
    });
  });

  it('turns status base off when closing docked Status Bar, and keeps sidebar closed after workspace drawer closes', () => {
    const turnedOff = resolveStatusDrawerAction(baseState(), { type: 'click_overview' });
    expect(turnedOff).toEqual({
      isOpen: false,
      activeTab: 'overview',
      statusBaseOpen: false,
      overlayMode: null,
    });

    const openedFilesWhileOff = resolveStatusDrawerAction(
      baseState({ isOpen: false, statusBaseOpen: false }),
      { type: 'click_workspace_tab', tabId: 'files' }
    );
    expect(openedFilesWhileOff).toEqual({
      isOpen: true,
      activeTab: 'files',
      statusBaseOpen: false,
      overlayMode: null,
    });

    const closedFilesWhileOff = resolveStatusDrawerAction(
      baseState({ isOpen: true, activeTab: 'files', statusBaseOpen: false }),
      { type: 'toggle_workspace_drawer' }
    );
    expect(closedFilesWhileOff).toEqual({
      isOpen: false,
      activeTab: 'files',
      statusBaseOpen: false,
      overlayMode: null,
    });
  });

  it('never creates an overlay in Regent mode and returns to the last Regent status tab on drawer close', () => {
    const regentOnFiles = baseState({
      isFocal: true,
      activeTab: 'files',
      regentStatusTab: 'context',
    });
    expect(resolveStatusDrawerAction(regentOnFiles, { type: 'click_overview' })).toEqual({
      isOpen: true,
      activeTab: 'overview',
      statusBaseOpen: true,
      overlayMode: null,
    });
    expect(resolveStatusDrawerAction(regentOnFiles, { type: 'toggle_workspace_drawer' })).toEqual({
      isOpen: true,
      activeTab: 'context',
      statusBaseOpen: true,
      overlayMode: null,
      expandContext: false,
    });
  });

  it('honors pendingFocalTab over focalBoard defaults on chat switch and initial mount', () => {
    const baseFlags = (overrides: Partial<AutoOpenFlags> = {}): AutoOpenFlags => ({
      chatId: 'chat-a',
      file: false,
      fileToPreview: null,
      canvas: false,
      canvasResolved: false,
      canvasSurfaceId: undefined,
      canvasLocation: undefined,
      subAgent: false,
      viewingSubAgentTaskId: null,
      webContext: false,
      forcedWebContextId: null,
      goal: false,
      goalResolved: false,
      ...overrides,
    });

    // Switching from another chat to Regent while focalBoard is open: pendingFocalTab wins over 'plan'.
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: 'chat-a' }),
        baseFlags({
          chatId: FOCAL_CHAT_ID,
          focalBoard: 'open',
          pendingFocalTab: 'context',
        })
      )
    ).toEqual({ nextTab: 'context', shouldOpen: true });

    // Switching from another chat to Regent while focalBoard is closed: pendingFocalTab opens instead of closing.
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: 'chat-a' }),
        baseFlags({
          chatId: FOCAL_CHAT_ID,
          focalBoard: 'closed',
          pendingFocalTab: 'context',
        })
      )
    ).toEqual({ nextTab: 'context', shouldOpen: true });

    // Mounting directly on Regent (e.g. returning from Memory view): pendingFocalTab still applies.
    expect(
      evaluateSidebarAutoOpen(
        baseFlags({ chatId: FOCAL_CHAT_ID }),
        baseFlags({
          chatId: FOCAL_CHAT_ID,
          focalBoard: 'open',
          pendingFocalTab: 'context',
        })
      )
    ).toEqual({ nextTab: 'context', shouldOpen: true });
  });
});
