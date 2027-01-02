import { SidebarExpansionContext } from '../sidebar/SidebarExpansionContext';
import React, { useMemo, useState, useEffect, useLayoutEffect, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { useI18n } from '../../i18n';
import { FOCAL_CHAT_ID, readFocalBoardOpen } from '../../lib/focalAgent';
import { readStatusSidebarOpen, writeStatusSidebarOpen } from '../../lib/statusSidebar';
import { markOpenedFromRegent, unmarkOpenedFromRegent } from '../../lib/regentReturn';
import { TaskPanel } from '../sidebar/TaskPanel';
import { SandboxFiles } from '../sidebar/SandboxFiles';
import { WebActivitiesView } from '../sidebar/WebActivitiesView';
import { CanvasView } from '../sidebar/CanvasView';
import { useInlineSurfaceContext, useSurfaceEntry } from '../a2ui/InlineSurfaceContext';
import { BackgroundTaskView } from '../sidebar/BackgroundTaskView';
import { useChatBackgroundTasks } from '../../hooks/useBackgroundTasks';
import { BackgroundTaskList } from '../sidebar/BackgroundTaskList';
import { RepositoryContextView } from '../sidebar/RepositoryContextView';
import { ArtifactsPreview, ArtifactsView } from '../sidebar/ArtifactsView';
import { collectChatArtifacts } from '../../lib/chatArtifacts';
import type { Message, Goal, Task } from '../../types/api';
import type { KanbanData } from '../../hooks/useGoalTasks';
import type { CanvasState } from '../../hooks/useCanvas';
import { hasWebHistoryInMessages, useWebHistory } from '../../hooks/useWebHistory';
import {
  DESKTOP_BREAKPOINT_PX,
  MIN_RIGHT_SIDEBAR_WIDTH_PX,
  getRightSidebarMaxWidth,
  getCanvasSidebarWidth,
} from '../../lib/layout';
import {
  ArrowLeftIcon,
  ChevronDoubleRightIcon,
  ChevronRightIcon,
  CodeBracketIcon,
  FolderIcon,
  GlobeAltIcon,
  RectangleGroupIcon,
  CpuChipIcon,
  ClipboardDocumentListIcon,
  WrenchScrewdriverIcon,
  DocumentTextIcon,
  ListBulletIcon,
  ServerStackIcon,
  BookOpenIcon,
  EllipsisHorizontalIcon,
  RectangleStackIcon,
} from '@heroicons/react/24/outline';
import { PanelResizeHandle } from '../PanelResizeHandle';
import { SidebarToggleIcon } from '../SidebarToggleIcon';
import { ToolsPanel } from './ToolsPanel';
import { FocalToolsPanel } from './FocalToolsPanel';
import {
  HeaderMoreMenu,
  OverviewBackBar,
  OverviewList,
  PlanProgress,
  planStatusColor,
  SidebarOverview,
  type OverviewSection,
} from './SidebarOverview';
import { ContextUsageSummary } from '../sidebar/ContextUsageSummary';
import {
  ContextHeaderButton,
  ContextUsageHeadline,
  ContextWindowStats,
} from '../sidebar/ContextWindowStats';
import {
  EnvironmentSummary,
  GitStatusSection,
  useChatGitStatus,
} from '../sidebar/EnvironmentSummary';
import {
  LoadedContextBody,
  countLoadedContextItems,
  extractLoadedSkillNames,
  useLoadedContext,
} from '../sidebar/LoadedContextSummary';
import { useMemorySection } from '../../hooks/useMemorySection';
import { useContextUsageStats } from '../../hooks/useContextUsageStats';
import {
  RegentBoardCounts,
  RegentBoardList,
  RegentWaitingCount,
} from '../sidebar/RegentBoardSummary';
import { RegentRightPanel } from '../sidebar/RegentRightPanel';
import { formatPercent } from '../../lib/contextFormat';
import { isSubAgentActive } from './subAgentStatus';

export type TabId =
  | 'overview'
  | 'files'
  | 'artifacts'
  | 'context'
  | 'browser'
  | 'canvas'
  | 'agents'
  | 'plan'
  | 'project'
  | 'environment'
  | 'loadedContext'
  | 'git'
  | 'tools';

export interface AutoOpenFlags {
  chatId: string | null | undefined;
  file: boolean;
  fileToPreview:
    | {
        path: string;
        name: string;
        line?: number;
        nonce?: number;
        snapshot?: string;
        version?: string;
      }
    | null
    | undefined;
  canvas: boolean;
  canvasResolved: boolean;
  activeTab?: TabId;
  canvasSurfaceId?: string;
  canvasLocation?: 'inline' | 'canvas';
  subAgent: boolean;
  viewingSubAgentTaskId: string | null | undefined;
  webContext: boolean;
  forcedWebContextId: string | null | undefined;
  /** Bumped when the user pops a chat surface out to the side panel. */
  canvasRequestNonce?: number;
  goal: boolean;
  goalResolved: boolean;
  /** On the Focal Agent chat with room for its board: how the user last left it. */
  focalBoard?: 'open' | 'closed';
}

export function evaluateSidebarAutoOpen(
  prev: AutoOpenFlags,
  flags: AutoOpenFlags
): { nextTab: TabId | null; shouldOpen: boolean; shouldClose?: boolean } {
  if (prev.chatId !== flags.chatId) {
    if (flags.focalBoard === 'open') return { nextTab: 'plan', shouldOpen: true };
    if (flags.focalBoard === 'closed')
      return { nextTab: null, shouldOpen: false, shouldClose: true };
    return { nextTab: null, shouldOpen: false };
  }

  const fileTriggered = flags.file && prev.fileToPreview !== flags.fileToPreview;
  const subAgentTriggered =
    flags.subAgent && prev.viewingSubAgentTaskId !== flags.viewingSubAgentTaskId;
  const webContextTriggered =
    flags.webContext && prev.forcedWebContextId !== flags.forcedWebContextId;
  // Only treat canvas/goal as rising when it was already resolved for THIS
  // chat in the previous render (not transitioning from unresolved → resolved
  // after the initial fetch for the switched chat lands).
  const canvasRose = prev.canvasResolved && flags.canvasResolved && !prev.canvas && flags.canvas;
  const canvasRequested =
    !!flags.canvasRequestNonce && prev.canvasRequestNonce !== flags.canvasRequestNonce;
  // Only Regent's board opens for new tasks. Other chats show theirs above the
  // composer, so the sidebar stays as the user left it.
  const goalRose =
    flags.chatId === FOCAL_CHAT_ID &&
    prev.goalResolved &&
    flags.goalResolved &&
    !prev.goal &&
    flags.goal;

  let nextTab: TabId | null = null;
  if (fileTriggered) {
    nextTab = 'files';
  } else if (subAgentTriggered) {
    nextTab = 'agents';
  } else if (webContextTriggered) {
    nextTab = 'browser';
  } else if (canvasRequested) {
    nextTab = 'canvas';
  } else if (canvasRose && !flags.file) {
    nextTab = 'canvas';
  } else if (goalRose && !flags.file) {
    // Async task refreshes must not hide an explicitly requested output file.
    nextTab = 'plan';
  }

  const returnedToChat =
    flags.activeTab === 'canvas' &&
    flags.canvasResolved &&
    !!flags.canvasSurfaceId &&
    prev.canvasSurfaceId === flags.canvasSurfaceId &&
    prev.canvasLocation === 'canvas' &&
    flags.canvasLocation === 'inline';

  return {
    nextTab,
    ...(returnedToChat && !nextTab ? { shouldClose: true } : {}),
    shouldOpen:
      fileTriggered ||
      subAgentTriggered ||
      webContextTriggered ||
      canvasRequested ||
      canvasRose ||
      goalRose,
  };
}

export interface StatusDrawerState {
  isFocal: boolean;
  isNewChat: boolean;
  isOpen: boolean;
  activeTab: TabId;
  statusBaseOpen: boolean;
  overlayMode: 'overview' | 'context' | null;
  lastWorkspaceTab: TabId;
  regentStatusTab: 'overview' | 'context';
}

export type StatusDrawerAction =
  | { type: 'click_overview' }
  | { type: 'click_context'; contextExpandedInOverview?: boolean }
  | { type: 'click_workspace_tab'; tabId: TabId }
  | { type: 'toggle_workspace_drawer' };

export interface StatusDrawerOutcome {
  isOpen: boolean;
  activeTab: TabId;
  statusBaseOpen: boolean;
  overlayMode: 'overview' | 'context' | null;
  expandContext?: boolean;
}

/**
 * Pure Option A state machine for the Right Sidebar:
 * - Status Bar is the default docked base plate (`statusBaseOpen`).
 * - Workspace tabs (`Files`/`Web`/`Canvas`/`Tools`) act as a drawer on top of it:
 *   opening one never creates an overlay; closing it returns to docked Status Bar
 *   unless the user explicitly turned Status Bar off (`statusBaseOpen === false`).
 * - In normal agent chats only (`!isFocal`), clicking Status (`overview`) or Context
 *   while a workspace drawer is open toggles a compact floating overlay; closing the
 *   workspace drawer while that overlay is open docks Status back into the sidebar.
 */
export function resolveStatusDrawerAction(
  state: StatusDrawerState,
  action: StatusDrawerAction
): StatusDrawerOutcome {
  const isStatusTab = state.isFocal
    ? state.activeTab === 'overview' || state.activeTab === 'context'
    : state.activeTab === 'overview';
  const workspaceOpen = state.isOpen && !isStatusTab;

  const closeDrawer = (): StatusDrawerOutcome => {
    const returningFromContextOverlay = state.overlayMode === 'context';
    const returnToStatus = (state.statusBaseOpen || state.overlayMode !== null) && !state.isNewChat;
    if (returnToStatus) {
      return {
        isOpen: true,
        activeTab: state.isFocal ? state.regentStatusTab : 'overview',
        statusBaseOpen: true,
        overlayMode: null,
        expandContext: returningFromContextOverlay && !state.isFocal,
      };
    }
    return {
      isOpen: false,
      activeTab: state.activeTab,
      statusBaseOpen: state.statusBaseOpen,
      overlayMode: null,
    };
  };

  if (action.type === 'toggle_workspace_drawer') {
    if (workspaceOpen) return closeDrawer();
    return {
      isOpen: true,
      activeTab: state.lastWorkspaceTab,
      statusBaseOpen: state.statusBaseOpen,
      overlayMode: null,
    };
  }

  if (action.type === 'click_workspace_tab') {
    if (state.isOpen && state.activeTab === action.tabId) return closeDrawer();
    return {
      isOpen: true,
      activeTab: action.tabId,
      statusBaseOpen: state.statusBaseOpen,
      overlayMode: null,
    };
  }

  if (action.type === 'click_overview') {
    if (!state.isFocal && workspaceOpen) {
      return {
        isOpen: state.isOpen,
        activeTab: state.activeTab,
        statusBaseOpen: state.statusBaseOpen,
        overlayMode: state.overlayMode === 'overview' ? null : 'overview',
      };
    }
    if (state.isOpen && state.activeTab === 'overview') {
      return {
        isOpen: false,
        activeTab: state.activeTab,
        statusBaseOpen: false,
        overlayMode: null,
      };
    }
    return {
      isOpen: true,
      activeTab: 'overview',
      statusBaseOpen: true,
      overlayMode: null,
    };
  }

  // action.type === 'click_context'
  if (state.isFocal) {
    if (state.isOpen && state.activeTab === 'context') {
      return {
        isOpen: false,
        activeTab: state.activeTab,
        statusBaseOpen: false,
        overlayMode: null,
      };
    }
    return {
      isOpen: true,
      activeTab: 'context',
      statusBaseOpen: true,
      overlayMode: null,
    };
  }
  if (workspaceOpen) {
    return {
      isOpen: state.isOpen,
      activeTab: state.activeTab,
      statusBaseOpen: state.statusBaseOpen,
      overlayMode: state.overlayMode === 'context' ? null : 'context',
    };
  }
  if (state.isOpen && state.activeTab === 'overview' && action.contextExpandedInOverview) {
    return {
      isOpen: false,
      activeTab: state.activeTab,
      statusBaseOpen: false,
      overlayMode: null,
    };
  }
  return {
    isOpen: true,
    activeTab: 'overview',
    statusBaseOpen: true,
    overlayMode: null,
    expandContext: true,
  };
}

interface RightSidebarProps {
  isOpen: boolean;
  onClose: () => void;
  onOpen: () => void;
  /** Whether this chat's task progress is on screen here, so the composer need not repeat it. */
  onTaskProgressShown?: (shown: boolean) => void;
  onWidthChange?: (width: number | null) => void;
  maxWidthPx?: number;
  wideContentDefaultWidthPx?: number;
  viewportWidthPx?: number;
  forceFullView?: boolean;
  goal: Goal | null;
  tasks: Task[];
  goalChatId?: string | null;
  kanban: KanbanData | null;
  currentProjectName?: string | null;
  currentProjectId?: string | null;
  chatTitles?: Record<string, string>;
  onOpenTask?: (task: Task) => Promise<boolean>;
  taskNavigationError?: string | null;
  onDismissTaskError?: () => void;
  onTaskChat?: (chatId: string) => Promise<boolean>;
  fileToPreview?: {
    path: string;
    name: string;
    line?: number;
    nonce?: number;
    snapshot?: string;
    version?: string;
  } | null;
  onClearFileToPreview?: () => void;
  onMaximizeFile?: (
    filePath: string,
    fileName: string,
    anchor?: DOMRect,
    options?: { snapshot?: string; version?: string }
  ) => void;
  canvas?: CanvasState;
  onCanvasDispatch?: (action: string, context: Record<string, unknown>, surfaceId: string) => void;
  viewingSubAgentTaskId?: string | null;
  onCloseSubAgent?: () => void;
  onSelectSubAgent?: (taskId: string, chatId?: string) => void;
  currentChatId?: string | null;
  messages?: Message[];
  /** Opens a file the agent produced in the Files panel. */
  onOpenFile?: (path: string, name: string) => void;
  forcedWebContextId?: string | null;
  canvasRequestNonce?: number;
  canvasExpandNonce?: number;
  onClearForcedWebContext?: () => void;
  isNewChat?: boolean;
  /** App header node the tab buttons are portalled into. */
  headerSlot?: HTMLElement | null;
}

interface TabConfig {
  id: TabId;
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  labelKey: string;
  fallbackLabel: string;
  hasContent: boolean;
  hasActivity: boolean;
  activityClass?: string;
  /** Gets its own header button; the rest are reached from the overview. */
  pinned: boolean;
}

// Hidden tabs can start network requests and mount hundreds of controls.
// Keep their state (including file navigation) after the first visit.
function SidebarTabContent({
  visible,
  children,
}: {
  visible: boolean;
  children: React.ReactNode;
}): React.ReactNode {
  const [opened, setOpened] = useState(visible);
  if (visible && !opened) setOpened(true);
  return visible || opened ? children : null;
}

export const RightSidebar: React.FC<RightSidebarProps> = ({
  isOpen,
  onClose,
  onOpen,
  onTaskProgressShown,
  onWidthChange,
  maxWidthPx,
  wideContentDefaultWidthPx,
  viewportWidthPx,
  forceFullView = false,
  goal,
  tasks,
  goalChatId,
  kanban,
  currentProjectName,
  chatTitles = {},
  onTaskChat,
  taskNavigationError,
  onDismissTaskError,
  onOpenTask,
  fileToPreview,
  onClearFileToPreview,
  onMaximizeFile,
  canvas,
  onCanvasDispatch,
  viewingSubAgentTaskId,
  onCloseSubAgent,
  onSelectSubAgent,
  currentChatId,
  messages = [],
  onOpenFile,
  forcedWebContextId,
  canvasRequestNonce,
  canvasExpandNonce,
  onClearForcedWebContext,
  isNewChat = false,
  headerSlot,
}) => {
  const { t } = useI18n();
  const inlineSurfaces = useInlineSurfaceContext();
  const { tasks: backgroundTasks, loading: backgroundTasksLoading } =
    useChatBackgroundTasks(currentChatId);
  const hasBackgroundActivity = backgroundTasks.some(
    (task) => task.status === 'running' || task.status === 'queued'
  );
  const [activeTab, setActiveTab] = useState<TabId>(currentChatId ? 'overview' : 'tools');
  const selectedTabByChat = useRef<Map<string, TabId>>(new Map());
  const previousChatId = useRef(currentChatId);
  // Right-side panel architecture (Option A — Status Base Plate + Workspace Drawer):
  //   - statusBaseOpen (default true): Status Bar is the default docked base plate.
  //     Opening Files/Web/Canvas/Tools replaces the docked slot without an overlay;
  //     closing the workspace drawer returns cleanly to the docked Status Bar unless
  //     the user explicitly turned the Status Bar off (statusBaseOpen === false).
  //   - overlayMode (normal agent chats only): ONLY activated when a workspace drawer
  //     is ALREADY open and the user clicks Status (☰) or Context (11%). Closing the
  //     workspace drawer while the overlay is open docks Status back into the sidebar.
  const [statusBaseOpen, setStatusBaseOpen] = useState(readStatusSidebarOpen);
  const [overlayMode, setOverlayMode] = useState<'overview' | 'context' | null>(null);
  const autoOpenedChatRef = useRef<string | null>(null);
  const agentInspectorRef = useRef<HTMLDivElement>(null);
  const lastWorkspaceTabRef = useRef<TabId>('files');
  const regentStatusTabRef = useRef<'overview' | 'context'>('overview');
  useEffect(() => {
    if (
      activeTab === 'files' ||
      activeTab === 'browser' ||
      activeTab === 'canvas' ||
      activeTab === 'tools'
    ) {
      lastWorkspaceTabRef.current = activeTab;
    } else if (
      currentChatId === FOCAL_CHAT_ID &&
      (activeTab === 'overview' || activeTab === 'context')
    ) {
      regentStatusTabRef.current = activeTab;
    }
  }, [activeTab, currentChatId]);
  useEffect(() => {
    if (previousChatId.current !== currentChatId) {
      if (previousChatId.current) {
        selectedTabByChat.current.set(previousChatId.current, activeTab);
      }
      previousChatId.current = currentChatId;
      setOverlayMode(null);
      setActiveTab(
        currentChatId ? (selectedTabByChat.current.get(currentChatId) ?? 'overview') : 'tools'
      );
    } else if (currentChatId) {
      selectedTabByChat.current.set(currentChatId, activeTab);
    }
  }, [activeTab, currentChatId]);
  // Default-open the docked Status Bar on desktop when arriving at a normal agent chat,
  // unless the user closed it in one. Read back rather than kept, as Regent's panel
  // shares statusBaseOpen and closing that one says nothing about other chats.
  useEffect(() => {
    if (!currentChatId || currentChatId === FOCAL_CHAT_ID) {
      autoOpenedChatRef.current = null;
      return;
    }
    if (autoOpenedChatRef.current === currentChatId) return;
    autoOpenedChatRef.current = currentChatId;
    const openByDefault = readStatusSidebarOpen();
    setStatusBaseOpen(openByDefault);
    const width = viewportWidthPx ?? (typeof window !== 'undefined' ? window.innerWidth : 0);
    if (width >= DESKTOP_BREAKPOINT_PX && !isOpen && openByDefault) {
      setActiveTab('overview');
      onOpen();
    }
  }, [currentChatId, isOpen, onOpen, viewportWidthPx]);

  // If the sidebar closes completely from outside (e.g. drag-to-collapse), dismiss overlay.
  useEffect(() => {
    if (!isOpen) {
      setOverlayMode(null);
    }
  }, [isOpen]);
  const agentOverlayOpen =
    currentChatId !== FOCAL_CHAT_ID &&
    Boolean(currentChatId) &&
    isOpen &&
    activeTab !== 'overview' &&
    overlayMode !== null;
  useEffect(() => {
    if (!agentOverlayOpen) return;
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (agentInspectorRef.current?.contains(target)) return;
      if (headerSlot?.contains(target)) return;
      setOverlayMode(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOverlayMode(null);
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [agentOverlayOpen, headerSlot]);
  const [expandedSections, setExpandedSections] = useState<ReadonlySet<TabId>>(
    () => new Set<TabId>(['plan', 'agents'])
  );
  const [isFileExpanded, setIsFileExpanded] = useState(false);
  const [isBrowserStreamActive, setIsBrowserStreamActive] = useState(false);
  const [sidebarWidth, setSidebarWidth] = useState<number | null>(null);
  const [coveringChat, setCoveringChat] = useState(false);
  const previousCanvasExpand = useRef(canvasExpandNonce);
  // Fullscreen from chat borrows the sidebar; leaving it puts the sidebar back as it was.
  const beforeCanvasExpand = useRef<{
    open: boolean;
    tab: TabId;
    width: number | null;
  } | null>(null);
  const restoringFromExpand = useRef(false);
  useEffect(() => {
    if (canvasExpandNonce !== previousCanvasExpand.current) {
      previousCanvasExpand.current = canvasExpandNonce;
      beforeCanvasExpand.current ??= { open: isOpen, tab: activeTab, width: sidebarWidth };
      setCoverWidth(null);
      setCoveringChat(true);
    }
  }, [canvasExpandNonce, isOpen, activeTab, sidebarWidth]);

  const [coverWidth, setCoverWidth] = useState<number | null>(null);
  const [chatAreaWidth, setChatAreaWidth] = useState(0);
  const spacerRef = useRef<HTMLDivElement>(null);
  const sidebarRef = useRef<HTMLDivElement>(null);
  const dragState = useRef(false);

  const effectiveViewportWidth = viewportWidthPx ?? window.innerWidth;
  const isDesktop = effectiveViewportWidth >= DESKTOP_BREAKPOINT_PX;
  const isOverlayMode = forceFullView || !isDesktop;

  // Canvas surfaces load async on chat switch; only treat them as content once
  // the surfaces are stamped for the chat we're viewing (avoids the previous
  // chat's canvas being read as current mid-switch).
  const canvasMatchesChat = !canvas || canvas.surfacesChatId === currentChatId;
  const hasCanvasContent = canvasMatchesChat && !!canvas?.hasSurfaces;
  const canvasSurfaceId = canvasMatchesChat
    ? (
        canvas?.surfaces.find((surface) => surface.id === canvas.activeSurfaceId) ??
        canvas?.surfaces[0]
      )?.id
    : undefined;
  const canvasLocation = useSurfaceEntry(canvasSurfaceId ?? '')?.location;

  const isCanvasActive = activeTab === 'canvas' && hasCanvasContent;
  const isBrowserActive = activeTab === 'browser';
  const effectiveMaxWidth = Math.max(
    MIN_RIGHT_SIDEBAR_WIDTH_PX,
    maxWidthPx ?? getRightSidebarMaxWidth(effectiveViewportWidth)
  );

  const shouldBuildWebHistory = isOpen || isBrowserStreamActive || Boolean(forcedWebContextId);
  const webHistoryMessages = useMemo(
    () => (shouldBuildWebHistory ? messages : []),
    [messages, shouldBuildWebHistory]
  );
  const webHistory = useWebHistory(webHistoryMessages);
  const artifacts = useMemo(() => collectChatArtifacts(messages), [messages]);
  const hasArtifacts = Boolean(currentChatId) && artifacts.length > 0;
  const hasWebActivity =
    webHistory.length > 0 || (!shouldBuildWebHistory && hasWebHistoryInMessages(messages));
  // Goal/tasks load async on chat switch; only treat them as content once the
  // fetched data is stamped for the chat we're viewing (see canvas scoping above).
  const goalMatchesChat = goalChatId === undefined || goalChatId === currentChatId;
  const chatTasks = goalMatchesChat ? tasks : [];
  const hasChatTasks = chatTasks.length > 0;

  // ── Tab definitions ─────────────────────────────────────────────────
  const isFocal = currentChatId === FOCAL_CHAT_ID;
  const taskProgressShown =
    isOpen && !isFocal && hasChatTasks && (activeTab === 'overview' || activeTab === 'plan');
  useLayoutEffect(() => {
    onTaskProgressShown?.(taskProgressShown);
  }, [onTaskProgressShown, taskProgressShown]);
  const contextStats = useContextUsageStats(currentChatId);
  const memorySection = useMemorySection(isFocal ? null : currentChatId);
  const loadedContext = useLoadedContext(isFocal ? null : currentChatId);
  const { repositories: gitRepositories, pullRequests: gitPullRequests } =
    useChatGitStatus(!isFocal);
  const loadedSkills = useMemo(
    () => extractLoadedSkillNames(contextStats.breakdown),
    [contextStats.breakdown]
  );
  const loadedContextCount = countLoadedContextItems({
    repoContext: loadedContext.repoContext,
    skills: loadedSkills,
    memorySection,
  });
  const hasLoadedContextFiles =
    Boolean(loadedContext.repoContext?.project.content.trim()) ||
    Boolean(loadedContext.repoContext?.instructions.length);
  const tabs: TabConfig[] = [
    {
      id: 'overview',
      icon: ListBulletIcon,
      labelKey: isFocal ? 'sidebar.tabs.regentActivity' : 'sidebar.tabs.overview',
      fallbackLabel: isFocal ? 'To do' : 'Overview',
      hasContent: Boolean(currentChatId),
      hasActivity: hasBackgroundActivity,
      activityClass: 'bg-brutal-blue animate-pulse',
      pinned: true,
    },
    {
      id: 'files',
      icon: FolderIcon,
      labelKey: 'sidebar.tabs.files',
      fallbackLabel: 'Files',
      hasContent: true,
      hasActivity: !!fileToPreview,
      activityClass: 'bg-zinc-900 dark:bg-zinc-100',
      pinned: true,
    },
    {
      id: 'artifacts',
      icon: RectangleStackIcon,
      labelKey: 'sidebar.tabs.artifacts',
      fallbackLabel: 'Artifacts',
      hasContent: !isFocal && hasArtifacts,
      hasActivity: false,
      pinned: !isFocal && hasArtifacts,
    },
    {
      id: 'browser',
      icon: GlobeAltIcon,
      labelKey: 'sidebar.tabs.browser',
      fallbackLabel: 'Web',
      hasContent: Boolean(currentChatId),
      hasActivity: isBrowserStreamActive || hasWebActivity,
      activityClass: 'bg-emerald-600/80 dark:bg-emerald-400/80',
      pinned: true,
    },
    {
      id: 'plan',
      icon: ClipboardDocumentListIcon,
      labelKey: 'sidebar.tabs.plan',
      fallbackLabel: 'Tasks',
      hasContent: !isFocal && hasChatTasks,
      hasActivity: chatTasks.some(
        (task) => task.status !== 'completed' && task.status !== 'cancelled'
      ),
      activityClass: 'bg-zinc-900 dark:bg-zinc-100',
      pinned: false,
    },
    {
      id: 'canvas',
      icon: RectangleGroupIcon,
      labelKey: 'sidebar.tabs.canvas',
      fallbackLabel: 'Canvas',
      hasContent: hasCanvasContent,
      hasActivity: false,
      pinned: hasCanvasContent,
    },
    {
      id: 'agents',
      icon: CpuChipIcon,
      labelKey: 'sidebar.tabs.agents',
      fallbackLabel: 'Background tasks',
      hasContent: !isFocal && backgroundTasks.length > 0,
      hasActivity: hasBackgroundActivity,
      activityClass: 'bg-brutal-blue animate-pulse',
      pinned: false,
    },
    {
      id: 'context',
      icon: DocumentTextIcon,
      labelKey: isFocal ? 'sidebar.tabs.regentContext' : 'sidebar.tabs.context',
      fallbackLabel: isFocal ? 'Runtime & Context' : 'Context',
      hasContent: Boolean(currentChatId),
      hasActivity: false,
      pinned: false,
    },
    {
      id: 'environment',
      icon: ServerStackIcon,
      labelKey: 'sidebar.tabs.environment',
      fallbackLabel: 'Environment',
      hasContent: !isFocal && Boolean(currentChatId),
      hasActivity: false,
      pinned: false,
    },
    {
      id: 'loadedContext',
      icon: BookOpenIcon,
      labelKey: 'sidebar.loadedContext.label',
      fallbackLabel: 'Instructions & skills',
      hasContent: !isFocal && Boolean(currentChatId) && loadedContextCount > 0,
      hasActivity: memorySection.extracting,
      activityClass: 'bg-brutal-blue animate-pulse',
      pinned: false,
    },
    {
      id: 'git',
      icon: CodeBracketIcon,
      labelKey: 'status.gitHeaderOne',
      fallbackLabel: 'Git',
      hasContent: !isFocal && (gitRepositories.length > 0 || gitPullRequests.length > 0),
      hasActivity: gitRepositories.some((repo) => !repo.clean),
      activityClass: 'bg-amber-500',
      pinned: false,
    },
    {
      id: 'tools',
      icon: WrenchScrewdriverIcon,
      labelKey: 'sidebar.tabs.tools',
      fallbackLabel: 'Tools',
      hasContent: !isFocal,
      hasActivity: false,
      pinned: !isFocal,
    },
  ];

  // ── Auto-switch tab & open sidebar when content arrives ────────────
  // Only auto-switch or auto-open when content transitions absent → present
  // *within the same chat*. On a chat switch we re-baseline without popping
  // the sidebar; the selected tab is restored separately for that chat.
  //
  // Canvas and goal load asynchronously, so right after a switch their flags
  // read false simply because the fetch hasn't landed — baselining on that and
  // then seeing the data arrive would look like a rise. Each carries a
  // "resolved" signal (surfacesChatId / goalChatId stamped for the chat we're
  // viewing); a rise only counts if the flag was already resolved for this
  // chat while false.
  const taskReturnTab = useRef<'overview' | 'agents'>('agents');
  const autoOpenRef = useRef<AutoOpenFlags>({
    chatId: currentChatId,
    file: !!fileToPreview,
    fileToPreview,
    canvas: hasCanvasContent,
    canvasResolved: canvasMatchesChat,
    activeTab,
    canvasSurfaceId,
    canvasLocation,
    subAgent: !!viewingSubAgentTaskId,
    viewingSubAgentTaskId,
    webContext: !!forcedWebContextId,
    forcedWebContextId,
    canvasRequestNonce,
    goal: hasChatTasks,
    goalResolved: goalMatchesChat,
  });

  useEffect(() => {
    const prev = autoOpenRef.current;
    const flags: AutoOpenFlags = {
      chatId: currentChatId,
      file: !!fileToPreview,
      fileToPreview,
      canvas: hasCanvasContent,
      canvasResolved: canvasMatchesChat,
      activeTab,
      canvasSurfaceId,
      canvasLocation,
      subAgent: !!viewingSubAgentTaskId,
      viewingSubAgentTaskId,
      webContext: !!forcedWebContextId,
      forcedWebContextId,
      canvasRequestNonce,
      goal: hasChatTasks,
      goalResolved: goalMatchesChat,
      focalBoard:
        currentChatId === FOCAL_CHAT_ID &&
        (viewportWidthPx ?? window.innerWidth) >= DESKTOP_BREAKPOINT_PX
          ? readFocalBoardOpen()
            ? 'open'
            : 'closed'
          : undefined,
    };

    const { nextTab, shouldOpen, shouldClose } = evaluateSidebarAutoOpen(prev, flags);
    if (nextTab === 'agents' && !prev.viewingSubAgentTaskId) {
      taskReturnTab.current = activeTab === 'overview' ? 'overview' : 'agents';
    }
    if (prev.chatId !== flags.chatId) {
      externalFileReturn.current = null;
    } else if (nextTab === 'files') {
      // Remember where the sidebar was before the first external file preview took over,
      // so closing the preview returns to the previous tab or collapses the sidebar.
      externalFileReturn.current ??= { open: isOpen, tab: activeTab };
    } else if (nextTab) {
      externalFileReturn.current = null;
    }
    if (nextTab) {
      setActiveTab(nextTab);
    }
    if (!isOpen && shouldOpen) {
      onOpen();
    }
    // Leaving fullscreen already restored the sidebar; the surface going home must not close it.
    if (isOpen && shouldClose && !restoringFromExpand.current) {
      onClose();
    }
    restoringFromExpand.current = false;

    autoOpenRef.current = flags;
  }, [
    currentChatId,
    fileToPreview,
    hasCanvasContent,
    canvasMatchesChat,
    activeTab,
    canvasSurfaceId,
    canvasLocation,
    viewingSubAgentTaskId,
    forcedWebContextId,
    canvasRequestNonce,
    hasChatTasks,
    goalMatchesChat,
    viewportWidthPx,
    isOpen,
    onOpen,
    onClose,
  ]);

  // In a new chat only the Tools tab is usable — the rest have no chat context
  // yet, so they can't be selected (avoids opening an empty/collapsed panel).
  const isTabLocked = useCallback((tabId: TabId) => isNewChat && tabId !== 'tools', [isNewChat]);

  // Where the sidebar covers the chat, closing it is only how to get back to the chat.
  const remembersStatus = !isFocal && !isNewChat && !isOverlayMode;

  const applyStatusDrawerAction = useCallback(
    (action: StatusDrawerAction) => {
      const outcome = resolveStatusDrawerAction(
        {
          isFocal,
          isNewChat,
          isOpen,
          activeTab,
          statusBaseOpen,
          overlayMode,
          lastWorkspaceTab: lastWorkspaceTabRef.current,
          regentStatusTab: regentStatusTabRef.current,
        },
        action
      );
      setStatusBaseOpen(outcome.statusBaseOpen);
      if (remembersStatus) writeStatusSidebarOpen(outcome.statusBaseOpen);
      setOverlayMode(outcome.overlayMode);
      if (outcome.expandContext) {
        setExpandedSections((current) => new Set(current).add('context'));
      }
      if (outcome.activeTab !== activeTab) {
        setActiveTab(outcome.activeTab);
      }
      if (outcome.isOpen && !isOpen) onOpen();
      else if (!outcome.isOpen && isOpen) onClose();
    },
    [
      isFocal,
      isNewChat,
      isOpen,
      activeTab,
      statusBaseOpen,
      overlayMode,
      remembersStatus,
      onOpen,
      onClose,
    ]
  );

  // ── Header tab click: toggle panel or switch tab ───────────────────
  const handleTabClick = useCallback(
    (tabId: TabId) => {
      const targetTab = tabs.find((tab) => tab.id === tabId);
      if (!targetTab || !targetTab.hasContent || isTabLocked(tabId)) return;

      externalFileReturn.current = null;
      if (tabId === 'overview') {
        applyStatusDrawerAction({ type: 'click_overview' });
        return;
      }
      applyStatusDrawerAction({ type: 'click_workspace_tab', tabId });
    },
    [tabs, isTabLocked, applyStatusDrawerAction]
  );

  const doneTaskCount = chatTasks.filter((task) => task.status === 'completed').length;
  const currentTask = chatTasks.find((task) => task.status === 'in_progress');
  const runningAgentCount = backgroundTasks.filter(
    (task) => task.status === 'running' || task.status === 'queued'
  ).length;
  const activeAgents = backgroundTasks.filter((task) => isSubAgentActive(task.status));
  // The Files panel takes over once an external file is confirmed to exist;
  // closing that preview restores the sidebar state it interrupted.
  const externalFileReturn = useRef<{ open: boolean; tab: TabId } | null>(null);
  const openArtifact = (path: string, name: string): void => {
    externalFileReturn.current ??= { open: isOpen, tab: activeTab };
    onOpenFile?.(path, name);
  };
  const handleExternalFileClosed = (): void => {
    const target = externalFileReturn.current;
    externalFileReturn.current = null;
    onClearFileToPreview?.();
    if (!target) return;
    if (target.open) {
      setActiveTab(target.tab);
    } else {
      setCoveringChat(false);
      setCoverWidth(null);
      onClose();
    }
  };
  const overviewAgents = [
    ...activeAgents,
    ...backgroundTasks.filter((task) => !isSubAgentActive(task.status)),
  ].slice(0, 3);
  const dirtyRepoCount = gitRepositories.filter((repo) => !repo.clean).length;
  const hasDedicatedGitSection = gitRepositories.length > 0 || gitPullRequests.length > 0;
  const overviewContent: Partial<
    Record<
      TabId,
      Pick<OverviewSection, 'summary' | 'detail' | 'preview' | 'body' | 'fullView' | 'collapsible'>
    >
  > = {
    environment: {
      collapsible: false,
      fullView: false,
      body: (
        <EnvironmentSummary
          repositories={gitRepositories}
          pullRequests={gitPullRequests}
          onOpenFiles={() => setActiveTab('files')}
          showGitRow={!hasDedicatedGitSection}
        />
      ),
    },
    context: {
      collapsible: true,
      fullView: false,
      summary:
        contextStats.measuredPercent != null
          ? formatPercent(contextStats.measuredPercent)
          : undefined,
      preview: currentChatId ? <ContextUsageHeadline chatId={currentChatId} /> : null,
      body: currentChatId ? (
        <>
          <ContextWindowStats chatId={currentChatId} />
          <ContextUsageSummary chatId={currentChatId} plain />
        </>
      ) : null,
    },
    plan: isFocal
      ? {
          summary: <RegentWaitingCount />,
          detail: <RegentBoardCounts />,
          body: <RegentBoardList onOpenChat={(chatId) => void openChatFromBoard(chatId)} />,
        }
      : {
          collapsible: false,
          summary: `${doneTaskCount}/${chatTasks.length}`,
          detail: (
            <PlanProgress
              statuses={chatTasks.map((task) => task.status)}
              caption={currentTask?.title ?? goal?.objective}
            />
          ),
          body: (
            <OverviewList
              items={chatTasks.slice(0, 4)}
              empty={t('sidebar.overview.noPlan')}
              getKey={(task) => task.id}
              muted={(task) => task.status === 'completed' || task.status === 'cancelled'}
              renderMarker={(task) => (
                <span className={`h-1.5 w-1.5 rounded-full ${planStatusColor(task.status)}`} />
              )}
              renderLabel={(task) => task.title}
            />
          ),
        },
    agents: {
      collapsible: runningAgentCount === 0,
      summary: runningAgentCount
        ? t('sidebar.overview.running', { count: runningAgentCount })
        : backgroundTasks.length > 0
          ? String(backgroundTasks.length)
          : undefined,
      body: (
        <OverviewList
          items={overviewAgents}
          empty={t('backgroundTasks.empty')}
          getKey={(task) => task.task_id}
          muted={(task) => !isSubAgentActive(task.status)}
          renderMarker={(task) => (
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isSubAgentActive(task.status)
                  ? 'bg-brutal-blue animate-pulse'
                  : task.status === 'failed'
                    ? 'bg-brutal-red'
                    : 'bg-neutral-300 dark:bg-zinc-600'
              }`}
            />
          )}
          renderLabel={(task) => task.description.replace(/\*\*/g, '')}
          onSelect={(task) => onSelectSubAgent?.(task.task_id, task.chat_id)}
        />
      ),
    },
    artifacts: {
      collapsible: false,
      summary: artifacts.length > 0 ? artifacts.length : undefined,
      body: (
        <ArtifactsPreview
          artifacts={artifacts}
          onSelect={(artifact) => openArtifact(artifact.path, artifact.name)}
        />
      ),
    },
    loadedContext: {
      collapsible: true,
      fullView: hasLoadedContextFiles,
      summary: loadedContextCount > 0 ? loadedContextCount : undefined,
      body: (
        <LoadedContextBody
          repoContext={loadedContext.repoContext}
          skills={loadedSkills}
          memorySection={memorySection}
        />
      ),
    },
    git: {
      collapsible: false,
      fullView: false,
      summary:
        gitRepositories.length > 1 ? (
          dirtyRepoCount > 0 ? (
            <span className="font-sans text-amber-700 dark:text-amber-300">
              {t('status.gitDirtyCount', { count: String(dirtyRepoCount) })}
            </span>
          ) : (
            <span className="font-sans text-emerald-700 dark:text-emerald-400">
              {t('status.gitAllClean')}
            </span>
          )
        ) : undefined,
      body: <GitStatusSection repositories={gitRepositories} pullRequests={gitPullRequests} />,
    },
  };
  const OVERVIEW_ORDER: readonly TabId[] = [
    'environment',
    'context',
    'plan',
    'agents',
    'artifacts',
    'loadedContext',
    'git',
  ];
  const overviewSections: OverviewSection[] = OVERVIEW_ORDER.flatMap((sectionId) => {
    const tab = tabs.find((entry) => entry.id === sectionId);
    if (!tab || !tab.hasContent || isTabLocked(tab.id)) return [];
    const label =
      tab.id === 'git'
        ? gitRepositories.length > 1
          ? `Git (${gitRepositories.length})`
          : 'Git'
        : t(tab.labelKey) || tab.fallbackLabel;
    return [
      {
        id: tab.id,
        icon: tab.icon,
        label,
        activityClass:
          tab.id === 'git' ? undefined : tab.hasActivity ? tab.activityClass : undefined,
        body: null,
        ...overviewContent[tab.id],
      },
    ];
  });
  const headerTabs = tabs.filter((tab) => tab.pinned && tab.hasContent && !isTabLocked(tab.id));
  // Next to the overview, so the board never lands in the overflow menu.
  if (isFocal) {
    const board = headerTabs.findIndex((tab) => tab.id === 'plan');
    if (board > 1) headerTabs.splice(1, 0, ...headerTabs.splice(board, 1));
  }
  const maxHeaderTabs = chatAreaWidth > 0 && chatAreaWidth < 900 ? 3 : 4;
  const overflowing = headerTabs.length > maxHeaderTabs;
  const visibleHeaderTabs = overflowing ? headerTabs.slice(0, maxHeaderTabs - 1) : headerTabs;
  // The open panel keeps its button, so the header always shows where you are.
  const activeOverflowTab = overflowing
    ? headerTabs.slice(maxHeaderTabs - 1).find((tab) => tab.id === activeTab)
    : undefined;
  if (activeOverflowTab) visibleHeaderTabs.push(activeOverflowTab);
  const overflowTabs = headerTabs.filter((tab) => !visibleHeaderTabs.includes(tab));
  const openChatFromBoard = async (chatId: string): Promise<void> => {
    if (isFocal) markOpenedFromRegent(chatId);
    const opened = await onTaskChat?.(chatId);
    if (!opened && isFocal) unmarkOpenedFromRegent(chatId);
    if (opened) {
      if (isCoveringChat) dockSidebar(sidebarWidth ?? getDesktopDefaultWidth());
      if (isOverlayMode) onClose();
    }
  };
  const toggleSection = (tabId: TabId): void => {
    setExpandedSections((current) => {
      const next = new Set(current);
      if (!next.delete(tabId)) next.add(tabId);
      return next;
    });
  };
  const backToOverview = (
    <OverviewBackBar label={t('sidebar.tabs.overview')} onBack={() => setActiveTab('overview')} />
  );
  const backFromFocalFiles = isFocal ? (
    <div className="flex shrink-0 items-center border-b border-neutral-200/80 bg-white px-2.5 py-1.5 dark:border-zinc-800 dark:bg-zinc-900">
      <button
        type="button"
        onClick={() => {
          externalFileReturn.current = null;
          onClearFileToPreview?.();
          setActiveTab(regentStatusTabRef.current);
        }}
        className="inline-flex items-center gap-1.5 font-sans text-[11px] text-neutral-500 transition-colors hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white"
      >
        <ArrowLeftIcon className="h-3.5 w-3.5" aria-hidden="true" />
        <span>
          {regentStatusTabRef.current === 'context'
            ? t('sidebar.regentPanel.backToRuntime')
            : t('sidebar.tabs.regentActivity')}
        </span>
      </button>
    </div>
  ) : null;
  const agentInspectorVisible = agentOverlayOpen;
  const contextOpenInOverview = isFocal
    ? isOpen && !isNewChat && activeTab === 'context'
    : agentInspectorVisible
      ? overlayMode === 'context'
      : isOpen && !isNewChat && activeTab === 'overview' && expandedSections.has('context');
  const openContextSection = (): void => {
    externalFileReturn.current = null;
    applyStatusDrawerAction({
      type: 'click_context',
      contextExpandedInOverview: contextOpenInOverview,
    });
  };
  const closeSubAgent = (): void => {
    onCloseSubAgent?.();
    setActiveTab(taskReturnTab.current);
  };
  const openTabFromInspector = useCallback(
    (tab: TabId) => {
      setOverlayMode(null);
      setActiveTab(tab);
      if (!isOpen) onOpen();
    },
    [isOpen, onOpen]
  );
  const regentPanelVisible =
    isFocal && activeTab !== 'canvas' && activeTab !== 'files' && activeTab !== 'browser';
  const overviewPanel = isFocal ? (
    <div
      className={`flex-1 h-full flex-col min-h-0 overflow-hidden bg-neutral-50 dark:bg-zinc-900 ${regentPanelVisible ? 'flex' : 'hidden'}`}
    >
      <RegentRightPanel
        activeTab={activeTab === 'context' ? 'context' : 'overview'}
        onSelectTab={setActiveTab}
        onOpenChat={(chatId) => void openChatFromBoard(chatId)}
      />
    </div>
  ) : (
    <div
      // A reserved gutter keeps expanding a section from narrowing every row.
      className={`flex-1 h-full flex-col min-h-0 overflow-y-auto scrollbar-none bg-neutral-50 dark:bg-zinc-900 ${activeTab === 'overview' ? 'flex' : 'hidden'}`}
    >
      <SidebarOverview
        sections={overviewSections}
        expanded={expandedSections}
        onToggle={toggleSection}
        onOpenFull={(sectionId) =>
          setActiveTab(sectionId === 'loadedContext' ? 'context' : sectionId)
        }
        openFullLabel={t('sidebar.overview.viewAll')}
        emptyLabel={t('sidebar.overview.empty')}
      />
    </div>
  );

  useEffect(() => {
    const parent = sidebarRef.current?.parentElement;
    if (!parent) return;
    setChatAreaWidth(parent.clientWidth);
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setChatAreaWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(parent);
    return () => observer.disconnect();
  }, []);

  // ── Width calculation ───────────────────────────────────────────────
  const isAutoExpanded =
    (activeTab === 'files' && isFileExpanded) || (activeTab === 'browser' && isBrowserStreamActive);
  const hasCustomWidth = sidebarWidth !== null;
  const shouldUseCustomWidth = hasCustomWidth && !isOverlayMode;

  const getDesktopDefaultWidth = () => {
    if (isBrowserActive || isCanvasActive) {
      return wideContentDefaultWidthPx ?? getCanvasSidebarWidth(effectiveViewportWidth);
    }
    if (isAutoExpanded) return Math.round(effectiveViewportWidth * 0.5);
    return 384;
  };

  const desktopOpenWidth = Math.max(
    MIN_RIGHT_SIDEBAR_WIDTH_PX,
    Math.min(effectiveMaxWidth, shouldUseCustomWidth ? sidebarWidth! : getDesktopDefaultWidth())
  );

  // Tab buttons live in the app header, so a closed sidebar takes no width.
  // New chat: in overlay mode hide entirely; on desktop only the tools tab expands.
  const isNewChatOverlayHidden = isNewChat && isOverlayMode;
  const effectiveOpen = isOpen && (!isNewChat || activeTab === 'tools');
  const filesPanel = (
    <SidebarTabContent visible={effectiveOpen && activeTab === 'files'}>
      <SandboxFiles
        onViewModeChange={setIsFileExpanded}
        externalFilePath={fileToPreview?.path ?? null}
        externalFileName={fileToPreview?.name ?? null}
        externalLine={fileToPreview?.line}
        externalSnapshot={fileToPreview?.snapshot}
        externalVersion={fileToPreview?.version}
        externalFileNonce={fileToPreview?.nonce ?? null}
        onMaximize={onMaximizeFile}
        onExternalFileClosed={handleExternalFileClosed}
      />
    </SidebarTabContent>
  );
  const toolsPanel = (
    <SidebarTabContent visible={effectiveOpen && !isNewChatOverlayHidden && activeTab === 'tools'}>
      {isFocal ? <FocalToolsPanel /> : <ToolsPanel />}
    </SidebarTabContent>
  );
  const repositoryPanel = (
    <SidebarTabContent visible={effectiveOpen && !isFocal && activeTab === 'context'}>
      {currentChatId && <RepositoryContextView chatId={currentChatId} />}
    </SidebarTabContent>
  );
  const isCoveringChat = coveringChat && effectiveOpen && !isOverlayMode;
  const availableCoverWidth = Math.max(
    MIN_RIGHT_SIDEBAR_WIDTH_PX,
    chatAreaWidth || effectiveViewportWidth
  );
  const displayedCoverWidth = Math.min(coverWidth ?? availableCoverWidth, availableCoverWidth);
  const dockSidebar = (width: number = getDesktopDefaultWidth()): void => {
    setCoveringChat(false);
    setCoverWidth(null);
    setSidebarWidth(Math.min(effectiveMaxWidth, width));
  };
  const collapseSidebar = (): void => {
    setCoveringChat(false);
    setCoverWidth(null);
    if (remembersStatus) {
      setStatusBaseOpen(false);
      writeStatusSidebarOpen(false);
    }
    onClose();
  };
  // Match the 1px hairline shell divider used by the app header and left sidebar across every tab.
  const sidebarLeftBorder = 'border-l border-neutral-200 dark:border-zinc-800';
  const desktopWidth = effectiveOpen && !isNewChatOverlayHidden ? desktopOpenWidth : 0;

  // ── Report width via ResizeObserver ────────────────────────────────
  useEffect(() => {
    if (!onWidthChange) return;
    const element = sidebarRef.current;
    if (!element) return;

    const reportWidth = (measuredWidth: number): void => {
      // While dragging we drive width via direct DOM writes; don't push those
      // intermediate sizes up to App (it would re-render the layout per frame).
      // The final width is reported when setSidebarWidth commits on mouseup.
      if (dragState.current) return;
      const width = isCoveringChat ? 0 : Math.round(measuredWidth);
      onWidthChange(Number.isFinite(width) && width >= 0 ? width : null);
    };

    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      reportWidth(entry.borderBoxSize[0]?.inlineSize ?? element.getBoundingClientRect().width);
    });
    observer.observe(element, { box: 'border-box' });
    return () => {
      observer.disconnect();
    };
  }, [
    onWidthChange,
    isOpen,
    activeTab,
    isAutoExpanded,
    isCanvasActive,
    sidebarWidth,
    forceFullView,
    isCoveringChat,
  ]);

  const sidebarExpanded = (isOverlayMode ? coveringChat : isCoveringChat) && effectiveOpen;
  const wasSidebarExpanded = useRef(sidebarExpanded);
  useEffect(() => {
    const shrank = wasSidebarExpanded.current && !sidebarExpanded;
    wasSidebarExpanded.current = sidebarExpanded;
    const before = beforeCanvasExpand.current;
    if (!shrank || !before) return;
    beforeCanvasExpand.current = null;
    restoringFromExpand.current = true;
    inlineSurfaces?.workspace.returnToChat();
    setActiveTab(before.tab);
    setSidebarWidth(before.width);
    if (!before.open && isOpen) onClose();
  }, [sidebarExpanded, inlineSurfaces, isOpen, onClose]);

  return (
    <SidebarExpansionContext.Provider
      value={{
        expanded: sidebarExpanded,
        toggle: () => {
          if (coveringChat) {
            dockSidebar(sidebarWidth ?? getDesktopDefaultWidth());
          } else {
            setCoverWidth(null);
            setCoveringChat(true);
          }
        },
      }}
    >
      <div ref={spacerRef} className="h-full shrink-0" style={{ width: 0 }} aria-hidden="true" />
      <div
        ref={sidebarRef}
        style={
          isNewChatOverlayHidden
            ? { width: 0 }
            : isOverlayMode
              ? { width: 0, maxWidth: 0 }
              : isCoveringChat
                ? {
                    width: displayedCoverWidth,
                    maxWidth: availableCoverWidth,
                    position: 'absolute',
                    right: 0,
                    top: 0,
                  }
                : { width: desktopWidth, maxWidth: availableCoverWidth }
        }
        // Animating docked width reflows the transcript and reports intermediate sizes back to App.
        className={`
        z-20 flex flex-row shrink-0 min-h-0 h-full overflow-visible
        ${isNewChatOverlayHidden ? 'pointer-events-none' : `bg-white dark:bg-zinc-900 ${!isOverlayMode && effectiveOpen ? sidebarLeftBorder : ''}`}
        relative
      `}
      >
        {/* ── Content Panel ─────────────────────────────────────────── */}
        {/* In overlay mode: slides in from the right edge over the chat */}
        {isOverlayMode ? (
          <div
            className={`absolute inset-y-0 right-full transform-gpu will-change-transform transition-transform duration-300 ease-in-out ${sidebarLeftBorder} overflow-hidden bg-white dark:bg-zinc-900 ${isOpen ? 'translate-x-0' : 'translate-x-full pointer-events-none'}`}
            style={{
              width: isOpen
                ? isBrowserActive || coveringChat
                  ? availableCoverWidth
                  : desktopOpenWidth
                : 0,
            }}
          >
            <div className="flex flex-col h-full min-h-0 min-w-0 overflow-hidden">
              <div className="flex-1 overflow-y-auto bg-neutral-50/50 dark:bg-zinc-900 scrollbar-thin flex flex-col min-h-0">
                {overviewPanel}
                <div
                  className={`flex-1 h-full flex-col min-h-0 ${activeTab === 'files' ? 'flex' : 'hidden'}`}
                >
                  {backFromFocalFiles}
                  <div className="flex-1 min-h-0">{filesPanel}</div>
                </div>
                <div
                  className={`flex-1 h-full flex-col min-h-0 ${activeTab === 'artifacts' ? 'flex' : 'hidden'}`}
                >
                  {backToOverview}
                  <div className="flex-1 min-h-0 overflow-y-auto">
                    <ArtifactsView artifacts={artifacts} onOpen={openArtifact} />
                  </div>
                </div>
                <div
                  className={`flex-1 h-full flex-col min-h-0 ${!isFocal && activeTab === 'context' ? 'flex' : 'hidden'}`}
                >
                  {backToOverview}
                  <div className="flex-1 min-h-0">{repositoryPanel}</div>
                </div>
                <div
                  className={`flex-1 h-full flex flex-col ${activeTab === 'browser' ? 'flex' : 'hidden'}`}
                >
                  <WebActivitiesView
                    visible={effectiveOpen && activeTab === 'browser'}
                    history={webHistory}
                    isBrowserStreamActive={isBrowserStreamActive}
                    onBrowserStreamActive={setIsBrowserStreamActive}
                    forcedContextId={forcedWebContextId}
                    onClearForcedContext={onClearForcedWebContext}
                  />
                </div>
                <div
                  className={`flex-1 h-full flex flex-col min-h-0 ${activeTab === 'canvas' ? 'flex' : 'hidden'}`}
                >
                  {canvas && (
                    <CanvasView canvas={canvas} onDispatch={onCanvasDispatch ?? (() => {})} />
                  )}
                </div>
                <div
                  className={`flex-1 h-full flex flex-col min-h-0 ${activeTab === 'agents' ? 'flex' : 'hidden'}`}
                >
                  {viewingSubAgentTaskId ? (
                    <BackgroundTaskView taskId={viewingSubAgentTaskId} onClose={closeSubAgent} />
                  ) : currentChatId ? (
                    <>
                      {backToOverview}
                      <div className="flex-1 min-h-0">
                        <BackgroundTaskList
                          key={currentChatId}
                          tasks={backgroundTasks}
                          loading={backgroundTasksLoading}
                          onSelect={(taskId, chatId) => onSelectSubAgent?.(taskId, chatId)}
                        />
                      </div>
                    </>
                  ) : (
                    <div className="flex items-center justify-center h-full text-xs font-medium text-neutral-400 dark:text-zinc-500">
                      {t('backgroundTasks.empty')}
                    </div>
                  )}
                </div>

                <div
                  className={`flex-1 h-full flex flex-col min-h-0 ${activeTab === 'tools' ? 'flex' : 'hidden'}`}
                >
                  {toolsPanel}
                </div>
              </div>
            </div>
          </div>
        ) : (
          <>
            {!forceFullView && effectiveOpen && (
              <PanelResizeHandle
                panelRef={sidebarRef}
                side="right"
                width={isCoveringChat ? displayedCoverWidth : desktopOpenWidth}
                minWidth={MIN_RIGHT_SIDEBAR_WIDTH_PX}
                maxWidth={isCoveringChat ? availableCoverWidth : effectiveMaxWidth}
                defaultWidth={getDesktopDefaultWidth()}
                onWidthChange={isCoveringChat ? setCoverWidth : setSidebarWidth}
                onCollapse={collapseSidebar}
                onCover={() => {
                  setCoverWidth(null);
                  setCoveringChat(true);
                }}
                onDock={dockSidebar}
                dockMaxWidth={effectiveMaxWidth}
                coverWidth={availableCoverWidth}
                initiallyCovering={isCoveringChat}
                spacerRef={spacerRef}
                dockThreshold={Math.max(MIN_RIGHT_SIDEBAR_WIDTH_PX, effectiveMaxWidth - 48)}
                onReset={() => dockSidebar()}
                hint={t(isCoveringChat ? 'sidebar.resizeCoverHint' : 'sidebar.resizeRightHint')}
                onDraggingChange={(dragging) => {
                  dragState.current = dragging;
                }}
              />
            )}
            <div
              className={`flex flex-col min-h-0 min-w-0 flex-1 overflow-hidden transform-gpu will-change-transform transition-[opacity,transform] duration-200 ease-out ${effectiveOpen ? 'opacity-100 translate-x-0' : 'opacity-0 translate-x-3 pointer-events-none'}`}
            >
              <div className="flex-1 overflow-y-auto bg-neutral-50/50 dark:bg-zinc-900 scrollbar-thin flex flex-col min-h-0">
                {overviewPanel}
                <div
                  className={`flex-1 h-full flex-col min-h-0 ${activeTab === 'files' ? 'flex' : 'hidden'}`}
                >
                  {backFromFocalFiles}
                  <div className="flex-1 min-h-0">{filesPanel}</div>
                </div>
                <div
                  className={`flex-1 h-full flex-col min-h-0 ${activeTab === 'artifacts' ? 'flex' : 'hidden'}`}
                >
                  {backToOverview}
                  <div className="flex-1 min-h-0 overflow-y-auto">
                    <ArtifactsView artifacts={artifacts} onOpen={openArtifact} />
                  </div>
                </div>
                <div
                  className={`flex-1 h-full flex-col min-h-0 ${!isFocal && activeTab === 'context' ? 'flex' : 'hidden'}`}
                >
                  {backToOverview}
                  <div className="flex-1 min-h-0">{repositoryPanel}</div>
                </div>
                <div
                  className={`flex-1 h-full flex flex-col ${activeTab === 'browser' ? 'flex' : 'hidden'}`}
                >
                  <WebActivitiesView
                    visible={effectiveOpen && activeTab === 'browser'}
                    history={webHistory}
                    isBrowserStreamActive={isBrowserStreamActive}
                    onBrowserStreamActive={setIsBrowserStreamActive}
                    forcedContextId={forcedWebContextId}
                    onClearForcedContext={onClearForcedWebContext}
                  />
                </div>
                <div
                  className={`flex-1 h-full flex flex-col min-h-0 ${activeTab === 'canvas' ? 'flex' : 'hidden'}`}
                >
                  {canvas && (
                    <CanvasView canvas={canvas} onDispatch={onCanvasDispatch ?? (() => {})} />
                  )}
                </div>
                <div
                  className={`flex-1 h-full flex flex-col min-h-0 ${activeTab === 'agents' ? 'flex' : 'hidden'}`}
                >
                  {viewingSubAgentTaskId ? (
                    <BackgroundTaskView taskId={viewingSubAgentTaskId} onClose={closeSubAgent} />
                  ) : currentChatId ? (
                    <>
                      {backToOverview}
                      <div className="flex-1 min-h-0">
                        <BackgroundTaskList
                          key={currentChatId}
                          tasks={backgroundTasks}
                          loading={backgroundTasksLoading}
                          onSelect={(taskId, chatId) => onSelectSubAgent?.(taskId, chatId)}
                        />
                      </div>
                    </>
                  ) : (
                    <div className="flex items-center justify-center h-full text-xs font-medium text-neutral-400 dark:text-zinc-500">
                      {t('backgroundTasks.empty')}
                    </div>
                  )}
                </div>

                <div
                  className={`flex-1 h-full flex flex-col min-h-0 ${activeTab === 'tools' ? 'flex' : 'hidden'}`}
                >
                  {toolsPanel}
                </div>
              </div>
            </div>
          </>
        )}

        <div
          className={`absolute inset-y-0 z-10 overflow-hidden bg-white dark:bg-zinc-900 ${!isFocal && effectiveOpen && activeTab === 'plan' ? 'flex flex-col' : 'hidden'}`}
          style={
            isOverlayMode ? { right: '100%', width: availableCoverWidth } : { left: 0, right: 0 }
          }
        >
          {currentChatId !== FOCAL_CHAT_ID && backToOverview}
          <div className="flex-1 min-h-0">
            <SidebarTabContent visible={!isFocal && effectiveOpen && activeTab === 'plan'}>
              <TaskPanel
                navigationError={taskNavigationError}
                onDismissError={onDismissTaskError}
                goal={goalMatchesChat ? goal : null}
                tasks={goalMatchesChat ? tasks : []}
                kanban={kanban}
                projectName={currentProjectName}
                chatTitles={chatTitles}
                focal={currentChatId === FOCAL_CHAT_ID}
                onOpenTask={async (task) => {
                  // Marked before the switch, so the header sees the mark the moment
                  // the chat becomes current, and taken back if it never does.
                  const marked = currentChatId === FOCAL_CHAT_ID ? task.chatId : null;
                  if (marked) markOpenedFromRegent(marked);
                  const opened = (await onOpenTask?.(task)) ?? false;
                  if (!opened && marked) unmarkOpenedFromRegent(marked);
                  if (opened) {
                    if (isCoveringChat) dockSidebar(sidebarWidth ?? getDesktopDefaultWidth());
                    if (isOverlayMode) onClose();
                  }
                  return opened;
                }}
                onOpenChat={openChatFromBoard}
              />
            </SidebarTabContent>
          </div>
        </div>
      </div>
      {/* Compact floating Status & Context Inspector for normal Agent chats (!isFocal):
          strictly independent from the right workspace sidebar (Files / Web / Canvas). */}
      {agentInspectorVisible && currentChatId && (
        <div
          ref={agentInspectorRef}
          role="dialog"
          aria-label={t('sidebar.tabs.overview')}
          style={
            effectiveOpen && !isOverlayMode
              ? { right: `${Math.max(12, desktopWidth + 10)}px` }
              : undefined
          }
          className="scrollbar-thin scrollbar-stable fixed right-3 top-[50px] z-30 flex max-h-[min(500px,calc(100vh-76px))] w-[292px] max-w-[calc(100vw-24px)] flex-col overflow-y-auto border border-neutral-300 bg-white py-2.5 pl-2.5 pr-0.5 shadow-lg pointer-coarse:pr-2.5 dark:border-zinc-600 dark:bg-zinc-900"
        >
          {/* Compact Environment & Session flat rows */}
          <div className="mb-1 px-1 text-[11px] font-semibold text-neutral-500 dark:text-zinc-400">
            {t('sidebar.tabs.environment')}
          </div>
          <div className="space-y-0.5">
            <button
              type="button"
              onClick={() => openTabFromInspector('environment')}
              className="flex w-full items-center gap-2 px-1.5 py-1 text-left text-xs text-brutal-black transition-colors hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-800"
            >
              <ServerStackIcon
                className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                aria-hidden="true"
              />
              <span className="min-w-0 flex-1 truncate font-medium">
                {currentProjectName || t('sidebar.tabs.environment')}
              </span>
              <ChevronRightIcon className="h-3 w-3 shrink-0 text-neutral-400" aria-hidden="true" />
            </button>

            {hasLoadedContextFiles && (
              <button
                type="button"
                onClick={() => openTabFromInspector('context')}
                className="flex w-full items-center gap-2 px-1.5 py-1 text-left text-xs text-brutal-black transition-colors hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-800"
              >
                <BookOpenIcon
                  className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1 truncate font-medium">
                  {t('sidebar.loadedContext.label')}
                </span>
                {loadedContextCount > 0 && (
                  <span className="font-mono text-[10px] text-neutral-500 dark:text-zinc-400">
                    {loadedContextCount}
                  </span>
                )}
                <ChevronRightIcon
                  className="h-3 w-3 shrink-0 text-neutral-400"
                  aria-hidden="true"
                />
              </button>
            )}

            {hasChatTasks && (
              <button
                type="button"
                onClick={() => openTabFromInspector('plan')}
                className="flex w-full items-center gap-2 px-1.5 py-1 text-left text-xs text-brutal-black transition-colors hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-800"
              >
                <ClipboardDocumentListIcon
                  className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                  aria-hidden="true"
                />
                <span className="min-w-0 flex-1 truncate font-medium">
                  {t('sidebar.tabs.plan')}
                </span>
                <span className="font-mono text-[10px] tabular-nums text-neutral-500 dark:text-zinc-400">
                  {doneTaskCount}/{chatTasks.length}
                </span>
                <ChevronRightIcon
                  className="h-3 w-3 shrink-0 text-neutral-400"
                  aria-hidden="true"
                />
              </button>
            )}

            <button
              type="button"
              onClick={() => openTabFromInspector('tools')}
              className="flex w-full items-center gap-2 px-1.5 py-1 text-left text-xs text-brutal-black transition-colors hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-800"
            >
              <WrenchScrewdriverIcon
                className="h-3.5 w-3.5 shrink-0 text-neutral-500 dark:text-zinc-400"
                aria-hidden="true"
              />
              <span className="min-w-0 flex-1 truncate font-medium">{t('sidebar.tabs.tools')}</span>
              <ChevronRightIcon className="h-3 w-3 shrink-0 text-neutral-400" aria-hidden="true" />
            </button>
          </div>

          <div className="my-2 border-t border-neutral-200 dark:border-zinc-800" />

          {/* Compact Context usage breakdown */}
          <div className="mb-1 flex items-center justify-between px-1">
            <span className="text-[11px] font-semibold text-neutral-500 dark:text-zinc-400">
              {t('sidebar.tabs.context')}
            </span>
          </div>
          <div className="px-1">
            <ContextWindowStats chatId={currentChatId} />
          </div>
        </div>
      )}
      {headerSlot &&
        createPortal(
          <div className="flex items-center gap-0.5">
            {isCoveringChat && activeTab !== 'plan' && (
              <button
                type="button"
                onClick={() => dockSidebar()}
                title={t('sidebar.dock')}
                aria-label={t('sidebar.dock')}
                className="flex h-7 w-7 items-center justify-center text-brutal-black hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-700"
              >
                <ChevronDoubleRightIcon className="h-4 w-4" />
              </button>
            )}
            {currentChatId && !isTabLocked('context') && (
              <ContextHeaderButton
                chatId={currentChatId}
                active={contextOpenInOverview}
                onOpen={openContextSection}
              />
            )}
            {visibleHeaderTabs.map((tab) => {
              const Icon = tab.icon;
              const isActive =
                !isFocal && tab.id === 'overview'
                  ? agentInspectorVisible
                    ? overlayMode === 'overview'
                    : effectiveOpen && activeTab === 'overview' && !contextOpenInOverview
                  : effectiveOpen && activeTab === tab.id;
              const label = t(tab.labelKey) || tab.fallbackLabel;
              return (
                <React.Fragment key={tab.id}>
                  <button
                    type="button"
                    onClick={() => handleTabClick(tab.id)}
                    title={label}
                    aria-label={label}
                    aria-pressed={isActive}
                    className={`relative flex h-7 w-7 items-center justify-center rounded transition-colors ${
                      isActive
                        ? 'bg-neutral-200 text-brutal-black dark:bg-zinc-700 dark:text-white'
                        : 'text-neutral-500 hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white'
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {tab.hasActivity && !isActive && (
                      <span
                        className={`absolute top-1 right-1 h-1.5 w-1.5 rounded-full ${tab.activityClass ?? 'bg-zinc-900 dark:bg-zinc-100'}`}
                      />
                    )}
                  </button>
                  {tab.id === 'overview' && visibleHeaderTabs.length > 1 && (
                    <span
                      aria-hidden="true"
                      className="mx-0.5 h-3.5 w-px bg-neutral-200 dark:bg-zinc-700"
                    />
                  )}
                </React.Fragment>
              );
            })}
            {overflowTabs.length > 0 && (
              <HeaderMoreMenu
                items={overflowTabs.map((tab) => ({
                  id: tab.id,
                  icon: tab.icon,
                  label: t(tab.labelKey) || tab.fallbackLabel,
                  activityClass: tab.hasActivity
                    ? (tab.activityClass ?? 'bg-zinc-900 dark:bg-zinc-100')
                    : undefined,
                }))}
                label={t('sidebar.morePanels')}
                icon={EllipsisHorizontalIcon}
                onSelect={handleTabClick}
              />
            )}
            <span
              aria-hidden="true"
              className="mx-0.5 h-3.5 w-px bg-neutral-200 dark:bg-zinc-700"
            />
            {(() => {
              // ◫ exclusively controls the Workspace Sidebar drawer (Files / Web / Canvas / Tools):
              //   - ON when a workspace drawer is open; OFF when only the Status base plate (or nothing) is shown.
              //   - Closing the workspace drawer returns cleanly to the Status base plate when statusBaseOpen is true.
              const isStatusTab = isFocal
                ? activeTab === 'overview' || activeTab === 'context'
                : activeTab === 'overview';
              const workspaceSidebarOpen = effectiveOpen && !isStatusTab;
              return (
                <button
                  type="button"
                  onClick={() => applyStatusDrawerAction({ type: 'toggle_workspace_drawer' })}
                  title={t('sidebar.toggleRightSidebar')}
                  aria-label={t('sidebar.toggleRightSidebar')}
                  aria-pressed={workspaceSidebarOpen}
                  className="relative flex h-7 w-7 items-center justify-center rounded-sm text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-brutal-black dark:text-neutral-400 dark:hover:bg-zinc-700 dark:hover:text-white"
                >
                  <SidebarToggleIcon side="right" open={workspaceSidebarOpen} className="h-4 w-4" />
                </button>
              );
            })()}
          </div>,
          headerSlot
        )}
    </SidebarExpansionContext.Provider>
  );
};
