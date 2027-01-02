import { useMobileNavigation } from './hooks/useMobileNavigation';
import { WorkspacePanelHost, WorkspacePanelProvider } from './components/WorkspacePanel';
import { ImageContextMenu } from './components/ImageContextMenu';
import { DesktopContextMenu } from './components/DesktopContextMenu';
import { SetupGate } from './components/settings/SetupGate';
import React, { useState } from 'react';
import { isImeComposing } from './lib/ime';
import {
  desktopShell,
  desktopWindow,
  hasNativeWindowsControls,
  invoke,
  listen,
  openDialog,
} from './lib/desktop';
import {
  ArrowLeftIcon,
  ArrowPathIcon,
  CheckCircleIcon,
  ExclamationTriangleIcon,
} from '@heroicons/react/24/outline';

import { CurrentChatStatusMark } from './components/ChatStatusMark';
import { ChatList } from './components/ChatList';
import { GlobalSearchModal } from './components/GlobalSearchModal';
import { ChatWindow, hasUnsentComposerWork } from './components/ChatWindow';
import { BackendLoadingScreen } from './components/BackendLoadingScreen';
import { ClosePrompt } from './components/ClosePrompt';
import { ErrorBoundary } from './components/ErrorBoundary';
import { MigrationNoticeBanner } from './components/MigrationNoticeBanner';
import { ModelKeyNotice } from './components/ModelKeyNotice';
import { RobotAvatar } from './components/chat/RobotAvatar';
import { SidebarToggleIcon } from './components/SidebarToggleIcon';
import { BrutalButton } from './components/BrutalButton';
import { SuzentLogo } from './components/SuzentLogo';
import { RobotShowcase } from './components/chat/RobotShowcase';
import { MemoryView, type MemoryTab } from './components/memory/MemoryView';
import { SettingsModal } from './components/settings/SettingsModal';
import type { SettingsCategory } from './components/settings/SettingsNavigation';
import { Sidebar } from './components/sidebar/Sidebar';
import { PluginsView } from './components/plugins/PluginsView';
import { ArtifactsPage } from './components/artifacts/ArtifactsPage';
import { MailboxView, type MailboxFocusRequest } from './components/mailbox/MailboxView';
import { ConversationIdentity, StatusBar } from './components/StatusBar';
import { RegentLogoSlot } from './components/regent/RegentHeader';
import { ChatProvider, useChatCoreStore } from './hooks/useChatStore';
import { isChatRunning } from './hooks/useEventBus';
import { GoalTasksProvider, useGoalTasks } from './hooks/useGoalTasks';
import { ProjectProvider } from './hooks/useProjects';
import { useNativeNotification } from './hooks/useNativeNotification';
import { MAILBOX_VIEW, usePresence } from './hooks/usePresence';
import {
  BackendVersionTimeoutError,
  drainCronNotifications,
  type CronNotification,
  fetchHeartbeatStatus,
  fetchSystemVersion,
  confirmShownComputer,
  getLocalApiBase,
  getBackendCompatibilityIssue,
  MAILBOX_UNREAD_EVENT,
  resolveAcpPermissionIfPending,
  resolveChatApprovals,
} from './lib/api';
import {
  applyStagedUpdateNow,
  checkDesktopUpdate,
  fetchAgentsIdle,
  getStagedUpdate,
  startDesktopUpdateAndRestart,
  takeUpdatedVersion,
  type UpdateStatus,
} from './lib/desktopUpdates';
import { isBusStreaming, subscribeToBusPayloads } from './hooks/useEventBus';
import {
  backgroundNotificationTarget,
  batchNotificationTarget,
  buildAcpApprovalNotificationId,
  buildToolApprovalNotificationId,
  dismissDesktopNotification,
  extractAcpPermissionsFromChunk,
  forgetReply,
  formatApprovalNotificationBody,
  notifyDesktop,
  parseNotificationAction,
  parseNotificationTarget,
  bindReplyRun,
  recordReplyChunk,
  selectAcpAllowOnceOptionId,
  summarizeAcpPermission,
  takeReplyResult,
  watchForReply,
  type ReplyOutcome,
} from './lib/desktopNotifications';
import {
  readNotificationPreferences,
  shouldNotifyForCompletion,
} from './lib/notificationPreferences';
import { playNotificationSound } from './lib/notificationSound';
import { isDesktop } from './lib/runtime';
import { useHeartbeatRunning } from './hooks/useHeartbeatRunning';
import {
  DESKTOP_BREAKPOINT_PX,
  LEFT_SIDEBAR_WIDTH_PX,
  MIN_LEFT_SIDEBAR_WIDTH_PX,
  MIN_RIGHT_SIDEBAR_WIDTH_PX,
  MAX_LEFT_SIDEBAR_WIDTH_PX,
  SQUEEZED_MIN_CHAT_WIDTH_PX,
  getCanvasSidebarWidth,
  getDrawerSidebarWidth,
  getRightSidebarMaxWidth,
  getSidebarLayoutMode,
  shouldCollapseLeftSidebarOnRightOpen,
  shouldUseFullWidthRightSidebar,
} from './lib/layout';
import { MacTrafficLightsSpacer, TitleBar, WindowControls } from './components/TitleBar';
import { detectDesktopPlatform } from './lib/titleBarPlatform';
import { useI18n, getInitialLocale, tForLocale } from './i18n';
import { isWeb } from './lib/runtime';
import { readWindowLayout, rememberSidebar, rememberWindowChat } from './lib/windowLayout';
import { ALL_PROJECTS_KANBAN_ID, FOCAL_CHAT_ID, writeFocalBoardOpen } from './lib/focalAgent';
import {
  CHAT_PATH,
  categoryForPath,
  offlineCategoryForPath,
  pathForCategory,
} from './shells/webRoutes';
import { OfflineConsole } from './shells/OfflineConsole';
import { useLocation } from 'wouter';

interface HeaderTitleProps {
  text?: string;
  onUnlock?: () => void;
}

interface BootstrapStatus {
  required: boolean;
  workspace_dir: string;
  installer_available: boolean;
  installer_path?: string | null;
}

interface BootstrapStage {
  name: string;
  title: string;
  category: string;
  needs_user_input: boolean;
}

interface BootstrapManifest {
  protocol_version: number;
  stages: BootstrapStage[];
}

interface BootstrapStageResult {
  stage: string;
  ok: boolean;
  skipped: boolean;
  reason?: string | null;
  duration_ms: number;
}

type BootstrapStageState = 'pending' | 'running' | 'succeeded' | 'skipped' | 'failed';

function HeaderTitle({ text, onUnlock }: HeaderTitleProps): React.ReactElement {
  const { backendConfig } = useChatCoreStore();
  const [clicks, setClicks] = React.useState(0);
  const timerRef = React.useRef<NodeJS.Timeout | null>(null);

  function handleClick(): void {
    setClicks((c) => c + 1);

    if (timerRef.current) {
      clearTimeout(timerRef.current);
    }

    timerRef.current = setTimeout(() => {
      setClicks(0);
    }, 500);
  }

  React.useEffect(() => {
    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
    };
  }, []);

  React.useEffect(() => {
    if (clicks >= 5 && onUnlock) {
      onUnlock();
      setClicks(0);
    }
  }, [clicks, onUnlock]);

  function handleKeyDown(event: React.KeyboardEvent<HTMLDivElement>): void {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      handleClick();
    }
  }

  return (
    <div
      className="app-header-title flex min-w-0 items-center gap-2 md:gap-3 cursor-pointer select-none"
      onClick={handleClick}
      onKeyDown={handleKeyDown}
      role="button"
      tabIndex={0}
      aria-label={text || backendConfig?.title || 'SUZENT'}
    >
      <div className="w-3 h-3 shrink-0 bg-brutal-black dark:bg-brutal-yellow"></div>
      <h1 className="min-w-0 truncate whitespace-nowrap font-brutal text-2xl md:text-3xl text-brutal-black dark:text-white uppercase leading-none md:leading-9">
        {text || backendConfig?.title || 'SUZENT'}
      </h1>
      <div className="hidden h-3 w-3 shrink-0 bg-brutal-black dark:bg-brutal-yellow sm:block"></div>
    </div>
  );
}

type MainView = 'chat' | 'mailbox' | 'memory' | 'skills' | 'artifacts' | 'emotes';

const STAGED_UPDATE_POLL_MS = 5 * 60_000;
// Matches the backend's agent idle window, so an untouched window and quiet
// agents both mean nobody is mid-task.
const AUTO_RESTART_IDLE_MS = 30 * 60_000;

function UpdateButton(): React.ReactElement | null {
  const { t } = useI18n();
  const notify = useNativeNotification();
  const [updateStatus, setUpdateStatus] = React.useState<UpdateStatus | null>(null);
  const [stagedTag, setStagedTag] = React.useState<string | null>(null);
  const [isStartingUpdate, setIsStartingUpdate] = React.useState(false);
  const lastInteractionRef = React.useRef(Date.now());
  const applyingRef = React.useRef(false);

  React.useEffect(() => {
    let cancelled = false;

    checkDesktopUpdate()
      .then((status) => {
        if (cancelled) return;
        setUpdateStatus(status);
        const updated = takeUpdatedVersion(status.current_version);
        if (updated) {
          notify(t('updates.updatedTo', { version: updated.replace(/^v?/, 'v') }));
        }
      })
      .catch(() => {
        if (!cancelled) setUpdateStatus(null);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  React.useEffect(() => {
    if (isWeb()) return;
    const markInteraction = (): void => {
      lastInteractionRef.current = Date.now();
    };
    const events = ['keydown', 'pointerdown', 'wheel', 'focus'] as const;
    events.forEach((name) => window.addEventListener(name, markInteraction, { passive: true }));

    let cancelled = false;
    const tick = async (): Promise<void> => {
      try {
        const tag = await getStagedUpdate();
        if (cancelled) return;
        setStagedTag(tag);
        const userAway = (): boolean =>
          !applyingRef.current &&
          !document.hasFocus() &&
          Date.now() - lastInteractionRef.current >= AUTO_RESTART_IDLE_MS &&
          !hasUnsentComposerWork();
        if (!tag || !userAway()) return;
        if (!(await fetchAgentsIdle()) || cancelled || !userAway()) return;
        applyingRef.current = true;
        await applyStagedUpdateNow(true);
      } catch {
        applyingRef.current = false;
      }
    };
    void tick();
    const interval = window.setInterval(() => void tick(), STAGED_UPDATE_POLL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(interval);
      events.forEach((name) => window.removeEventListener(name, markInteraction));
    };
  }, []);

  if (!stagedTag && !updateStatus?.update_available) {
    return null;
  }

  const latest = stagedTag || updateStatus?.latest_version || t('updates.latestVersion');

  async function handleUpdate(): Promise<void> {
    const ok = window.confirm(
      t(stagedTag ? 'updates.confirmRestartStaged' : 'updates.confirmRestart', {
        version: latest,
      })
    );
    if (!ok) return;

    setIsStartingUpdate(true);
    applyingRef.current = true;
    try {
      if (stagedTag) {
        await applyStagedUpdateNow();
      } else {
        await startDesktopUpdateAndRestart();
      }
    } catch (error) {
      setIsStartingUpdate(false);
      applyingRef.current = false;
      const message = error instanceof Error ? error.message : String(error);
      notify(t('updates.startFailed', { error: message }));
    }
  }

  return (
    <button
      onClick={handleUpdate}
      disabled={isStartingUpdate}
      className="h-10 w-10 flex items-center justify-center rounded-md hover:bg-neutral-200 dark:hover:bg-zinc-700 transition-colors text-brutal-black dark:text-white disabled:opacity-50 disabled:cursor-wait"
      aria-label={t('updates.available')}
      title={t(stagedTag ? 'updates.readyTitle' : 'updates.availableTitle', { version: latest })}
    >
      <ArrowPathIcon className={`h-5 w-5 ${isStartingUpdate ? 'animate-spin' : ''}`} />
    </button>
  );
}

function AppInner(): React.ReactElement {
  const [mainView, setMainView] = useState<MainView>('chat');
  const [sidebarSearchOpen, setSidebarSearchOpen] = useState(false);
  const [memoryEntry, setMemoryEntry] = useState<{ tab?: MemoryTab; note?: string }>({});
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [settingsNavigationHost, setSettingsNavigationHost] = useState<HTMLDivElement | null>(null);
  const sidebarOpenBeforeSettings = React.useRef(false);
  const [settingsInitialCategory, setSettingsInitialCategory] =
    useState<SettingsCategory>('providers');
  // In a browser the address decides whether settings is open and which
  // category it shows; on the desktop that is state here.
  const [location, navigate] = useLocation();
  const routeCategory = isWeb() ? categoryForPath(location) : null;
  const openSettingsPanel = (category: SettingsCategory) => {
    setSettingsInitialCategory(category);
    if (!isSettingsOpen) sidebarOpenBeforeSettings.current = isLeftSidebarOpen;
    setIsSettingsOpen(true);
    setIsLeftSidebarOpen(window.innerWidth >= DESKTOP_BREAKPOINT_PX);
  };
  const closeSettingsPanel = () => {
    setIsSettingsOpen(false);
    setIsLeftSidebarOpen(
      window.innerWidth >= DESKTOP_BREAKPOINT_PX ? sidebarOpenBeforeSettings.current : false
    );
  };
  const openSettings = (category: SettingsCategory = 'providers') => {
    if (isWeb()) {
      navigate(pathForCategory(category));
      return;
    }
    openSettingsPanel(category);
  };
  const closeSettings = () => {
    if (isWeb()) {
      navigate(CHAT_PATH);
      return;
    }
    closeSettingsPanel();
  };
  const [layout] = useState(readWindowLayout);
  const [isLeftSidebarOpen, setIsLeftSidebarOpen] = useState(
    window.innerWidth >= DESKTOP_BREAKPOINT_PX && layout.sidebarOpen
  );
  const [isRightSidebarOpen, setIsRightSidebarOpen] = useState(false);
  const [rightSidebarHeaderSlot, setRightSidebarHeaderSlot] = useState<HTMLDivElement | null>(null);
  const [preferredLeftWidth, setPreferredLeftWidth] = useState(LEFT_SIDEBAR_WIDTH_PX);
  const [rightSidebarWidth, setRightSidebarWidth] = useState<number | null>(null);
  const [viewportWidth, setViewportWidth] = useState(window.innerWidth);

  // Follow the address: a link, the back button or a reload opens and closes
  // settings in a browser, so the panel tracks the route rather than a click.
  React.useEffect(() => {
    if (!isWeb()) return;
    if (routeCategory && !isSettingsOpen) openSettingsPanel(routeCategory);
    else if (!routeCategory && isSettingsOpen) closeSettingsPanel();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeCategory]);

  // A browser draws its own chrome: every window-control affordance below is
  // desktop-only, or it renders buttons that cannot do anything.
  const desktop = !isWeb();
  const sidebarMode = getSidebarLayoutMode(viewportWidth, { isDesktopShell: desktop });
  const isDockedSidebar = sidebarMode === 'docked';
  const mobile = sidebarMode === 'mobile-home';
  const mobileNavigation = useMobileNavigation(mobile);

  // The left sidebar only ever closes itself under layout pressure -- too narrow
  // for three panes, or the window crossing into drawer width. That's a loan,
  // not a state change: we remember that *we* closed it (not the user) and
  // re-open it the moment there's room again.
  const leftCollapsedByLayoutRef = React.useRef(false);
  const leftSidebarMaxWidth = Math.max(
    MIN_LEFT_SIDEBAR_WIDTH_PX,
    Math.min(
      MAX_LEFT_SIDEBAR_WIDTH_PX,
      viewportWidth -
        SQUEEZED_MIN_CHAT_WIDTH_PX -
        (isRightSidebarOpen ? (rightSidebarWidth ?? 384) : 0)
    )
  );
  const leftSidebarWidth = Math.max(
    MIN_LEFT_SIDEBAR_WIDTH_PX,
    Math.min(
      preferredLeftWidth,
      MAX_LEFT_SIDEBAR_WIDTH_PX,
      viewportWidth -
        SQUEEZED_MIN_CHAT_WIDTH_PX -
        (isRightSidebarOpen ? MIN_RIGHT_SIDEBAR_WIDTH_PX : 0)
    )
  );
  const effectiveLeftSidebarWidth = isDockedSidebar
    ? leftSidebarWidth
    : getDrawerSidebarWidth(preferredLeftWidth, viewportWidth);
  const panesCannotShareViewport = shouldCollapseLeftSidebarOnRightOpen(
    viewportWidth,
    leftSidebarWidth
  );
  const leftSidebarReservedWidthPx = isDockedSidebar && isLeftSidebarOpen ? leftSidebarWidth : 0;

  const rightSidebarMaxWidthPx = getRightSidebarMaxWidth(viewportWidth, leftSidebarReservedWidthPx);
  // Wide content has its own starting width, but shares the manual resize limit.
  const rightSidebarWideDefaultWidthPx = getCanvasSidebarWidth(
    viewportWidth,
    leftSidebarReservedWidthPx
  );
  const rightSidebarForceFullView = shouldUseFullWidthRightSidebar(
    viewportWidth,
    leftSidebarReservedWidthPx
  );

  const { refresh: refreshGoalTasks, refreshKanban } = useGoalTasks();
  const {
    currentChatId,
    setViewSwitcher,
    updateChatTitleLocally,
    refreshChatList,
    refreshChatListSilently,
    chats,
    currentChatProjectId,
    loadChat,
    beginNewChat,
    backendConfig,
  } = useChatCoreStore();
  const setHeartbeatStatus = useHeartbeatRunning((s) => s.setStatus);
  const setChatHeartbeatStatus = useHeartbeatRunning((s) => s.setChatStatus);
  const { t } = useI18n();
  const [mailboxFocus, setMailboxFocus] = useState<MailboxFocusRequest | null>(null);

  const desktopPlatform = React.useMemo(
    () => detectDesktopPlatform(navigator.userAgent, navigator.platform),
    []
  );
  const showStandaloneTitleBar =
    desktop && desktopPlatform !== 'windows' && desktopPlatform !== 'macos';
  const isWindowsDesktop = desktop && desktopPlatform === 'windows';
  const nativeWindowsControls = hasNativeWindowsControls();
  const showWindowsWindowControls = isWindowsDesktop && !nativeWindowsControls;
  const showMacWindowControls = desktop && desktopPlatform === 'macos';
  const [mainWindowHidden, setMainWindowHidden] = useState(false);
  React.useEffect(() => {
    if (!layout.secondary || desktopShell() !== 'electron') return;
    let active = true;
    let changed = false;
    const subscription = listen<boolean>('main-window-visible', (visible) => {
      changed = true;
      if (active) setMainWindowHidden(!visible);
    });
    void invoke<boolean>('main_window_visible')
      .then((visible) => {
        if (active && !changed) setMainWindowHidden(!visible);
      })
      .catch(() => {
        // Older desktop shells do not expose main window visibility.
      });
    return () => {
      active = false;
      void subscription.then((stop) => stop());
    };
  }, [layout.secondary]);
  const chatTitle = chats.find((chat) => chat.id === currentChatId)?.title;
  React.useEffect(() => {
    if (!desktop && !layout.secondary) return;
    document.title = layout.secondary && chatTitle ? `${chatTitle} · Suzent` : 'Suzent';
  }, [desktop, layout.secondary, chatTitle]);

  // Use refs so the interval callback always sees the latest values without re-creating the interval.
  const refreshChatListRef = React.useRef(refreshChatList);
  const refreshChatListSilentRef = React.useRef(refreshChatListSilently);
  const loadChatRef = React.useRef(loadChat);
  const currentChatIdRef = React.useRef(currentChatId);
  const chatsRef = React.useRef(chats);
  const setChatHeartbeatStatusRef = React.useRef(setChatHeartbeatStatus);
  React.useEffect(() => {
    refreshChatListRef.current = refreshChatList;
  }, [refreshChatList]);
  React.useEffect(() => {
    refreshChatListSilentRef.current = refreshChatListSilently;
  }, [refreshChatListSilently]);
  React.useEffect(() => {
    loadChatRef.current = loadChat;
  }, [loadChat]);
  const handleSidebarNavigate = () => {
    if (mobile) {
      mobileNavigation.open();
    } else if (!isDockedSidebar) {
      closeLeftSidebar();
    }
  };
  // The window may have been hidden on Memory, Skills or Settings; a tray
  // click should land on the conversation itself.
  const openChatFromTray = (chatId: string) => {
    if (isSettingsOpen) closeSettings();
    setMainView('chat');
    handleSidebarNavigate();
    void loadChat(chatId, { force: true });
  };
  const openFromNotification = (payload: unknown) => {
    const target = parseNotificationTarget(payload);
    if (!target) return;
    if ('chatId' in target) {
      openChatFromTray(target.chatId);
      return;
    }
    if (isSettingsOpen) closeSettings();
    setMailboxFocus((prev) => ({
      seq: (prev?.seq ?? 0) + 1,
      filter: target.filter,
      itemId: target.mailboxItemId,
    }));
    setMainView(target.view);
    handleSidebarNavigate();
  };
  type PendingNotificationApprovalAction =
    | {
        kind: 'tool';
        chatId: string;
        approvals: Array<{ approvalId: string; toolCallId: string }>;
      }
    | {
        kind: 'acp';
        chatId: string;
        requestId: string;
        allowOptionId?: string;
      };
  const pendingNotificationActionsRef = React.useRef<
    Map<string, PendingNotificationApprovalAction>
  >(new Map());
  const notifiedAcpPermissionIdsRef = React.useRef<Set<string>>(new Set());

  const trackPendingNotificationAction = React.useCallback(
    (notificationId: string, entry: PendingNotificationApprovalAction) => {
      const map = pendingNotificationActionsRef.current;
      map.delete(notificationId);
      map.set(notificationId, entry);
      while (map.size > 100) {
        const oldest = map.keys().next().value;
        if (oldest === undefined) break;
        map.delete(oldest);
      }
    },
    []
  );

  const dismissPendingApprovalNotifications = React.useCallback(
    (chatId: string, kind: 'tool' | 'acp') => {
      for (const [notificationId, entry] of pendingNotificationActionsRef.current.entries()) {
        if (entry.chatId === chatId && entry.kind === kind) {
          pendingNotificationActionsRef.current.delete(notificationId);
          void dismissDesktopNotification(notificationId);
        }
      }
    },
    []
  );

  const handleNotificationAction = React.useCallback((payload: unknown) => {
    const action = parseNotificationAction(payload);
    if (!action) return;
    if (action.actionId !== 'allow' && action.actionId !== 'deny') return;
    const entry = pendingNotificationActionsRef.current.get(action.notificationId);
    if (!entry) return;
    pendingNotificationActionsRef.current.delete(action.notificationId);
    const approved = action.actionId === 'allow';
    if (entry.kind === 'tool') {
      const armedWatcher = !isBusStreaming(entry.chatId);
      if (armedWatcher) {
        watchForReply(entry.chatId);
      }
      void resolveChatApprovals(entry.chatId, approved, entry.approvals)
        .then((result) => {
          if (armedWatcher && result.status !== 'resolved') {
            forgetReply(entry.chatId);
          }
        })
        .catch((err) => {
          if (armedWatcher) {
            forgetReply(entry.chatId);
          }
          console.warn('[notifications] failed to resolve tool approval from notification:', err);
        });
      return;
    }
    if (approved && !entry.allowOptionId) return;
    void resolveAcpPermissionIfPending(
      entry.requestId,
      approved,
      approved ? entry.allowOptionId : undefined
    ).catch((err) => {
      console.warn('[notifications] failed to resolve ACP permission from notification:', err);
    });
  }, []);

  const openChatFromTrayRef = React.useRef(openChatFromTray);
  React.useEffect(() => {
    const url = new URL(window.location.href);
    const chatId = layout.chatId;
    if (!chatId) return;
    rememberWindowChat(chatId);
    url.searchParams.delete('openChat');
    window.history.replaceState(window.history.state, '', url.href);
    openChatFromTrayRef.current(chatId);
  }, [layout]);
  React.useEffect(() => {
    if (layout.secondary && currentChatId) {
      rememberWindowChat(currentChatId);
    }
  }, [layout.secondary, currentChatId]);
  const openFromNotificationRef = React.useRef(openFromNotification);
  const handleNotificationActionRef = React.useRef(handleNotificationAction);
  React.useEffect(() => {
    openChatFromTrayRef.current = openChatFromTray;
    openFromNotificationRef.current = openFromNotification;
    handleNotificationActionRef.current = handleNotificationAction;
  });
  React.useEffect(() => {
    if (isWeb()) return;
    const stops: Array<() => void> = [];
    let cancelled = false;
    const keep = (stop: () => void) => {
      if (cancelled) stop();
      else stops.push(stop);
    };
    void listen<string>('tray-open-chat', (chatId) => {
      openChatFromTrayRef.current(chatId);
    }).then(keep);
    void listen<unknown>('notification-clicked', (target) => {
      openFromNotificationRef.current(target);
    }).then(keep);
    void listen<unknown>('notification-action', (payload) => {
      handleNotificationActionRef.current(payload);
    }).then(keep);
    return () => {
      cancelled = true;
      stops.forEach((stop) => stop());
    };
  }, []);
  React.useEffect(() => {
    currentChatIdRef.current = currentChatId;
  }, [currentChatId]);
  React.useEffect(() => {
    chatsRef.current = chats;
  }, [chats]);
  React.useEffect(() => {
    setChatHeartbeatStatusRef.current = setChatHeartbeatStatus;
  }, [setChatHeartbeatStatus]);

  const tRef = React.useRef(t);
  React.useEffect(() => {
    tRef.current = t;
  }, [t]);

  // Announce the outcome of a reply the user asked for.
  React.useEffect(
    () =>
      subscribeToBusPayloads((msg) => {
        if (typeof msg?.chat_id !== 'string') return;
        if (msg.event === 'heartbeat_status' && msg.status && typeof msg.status === 'object') {
          setChatHeartbeatStatusRef.current(msg.chat_id, msg.status);
          return;
        }
        if (msg.event === 'chat_title_updated' && typeof msg.title === 'string') {
          updateChatTitleLocally(msg.chat_id, msg.title);
          return;
        }
        const runId = typeof msg.run_id === 'string' ? msg.run_id : undefined;
        if (msg.event === 'stream_started') {
          dismissPendingApprovalNotifications(msg.chat_id, 'tool');
          bindReplyRun(msg.chat_id, runId);
          return;
        }
        if (msg.event === 'chunk' && typeof msg.data === 'string') {
          recordReplyChunk(msg.chat_id, msg.data, runId);
          const acpEvents = extractAcpPermissionsFromChunk(msg.data);
          for (const { request, resolved } of acpEvents) {
            const notificationId = buildAcpApprovalNotificationId(request.requestId);
            if (resolved) {
              pendingNotificationActionsRef.current.delete(notificationId);
              void dismissDesktopNotification(notificationId);
              continue;
            }
            if (notifiedAcpPermissionIdsRef.current.has(request.requestId)) continue;
            notifiedAcpPermissionIdsRef.current.add(request.requestId);
            if (notifiedAcpPermissionIdsRef.current.size > 200) {
              const oldest = notifiedAcpPermissionIdsRef.current.values().next().value;
              if (oldest !== undefined) notifiedAcpPermissionIdsRef.current.delete(oldest);
            }
            const preferences = readNotificationPreferences();
            if (!shouldNotifyForCompletion(preferences.when)) continue;
            const tr = tRef.current;
            const chat = chatsRef.current.find((c) => c.id === msg.chat_id);
            const title = tr('backgroundNotifications.title', {
              name: chat?.title || tr('backgroundNotifications.untitledChat'),
            });
            const body = formatApprovalNotificationBody(
              [
                {
                  toolName: request.toolCall?.title || request.toolCall?.kind || 'tool',
                  args: {},
                  summaryOverride: summarizeAcpPermission(request),
                },
              ],
              tr
            );
            const allowOptionId = selectAcpAllowOnceOptionId(request);
            trackPendingNotificationAction(notificationId, {
              kind: 'acp',
              chatId: msg.chat_id,
              requestId: request.requestId,
              allowOptionId,
            });
            const actions = [
              ...(allowOptionId
                ? [{ id: 'allow', label: tr('backgroundNotifications.allow') }]
                : []),
              { id: 'deny', label: tr('backgroundNotifications.deny') },
            ];
            void notifyDesktop(
              title,
              body,
              { chatId: msg.chat_id },
              {
                id: notificationId,
                actions,
              }
            );
            playNotificationSound(preferences.sound, 'approval');
          }
          return;
        }
        if (msg.event !== 'stream_ended') return;
        dismissPendingApprovalNotifications(msg.chat_id, 'acp');
        const reply = takeReplyResult(msg.chat_id, runId);
        if (!reply || reply.outcome === 'stopped') return;
        const { outcome, preview, approvals } = reply;
        const preferences = readNotificationPreferences();
        if (!shouldNotifyForCompletion(preferences.when)) return;
        const messageKeys: Record<Exclude<ReplyOutcome, 'stopped'>, string> = {
          ready: 'backgroundNotifications.replyReady',
          approval: 'backgroundNotifications.replyNeedsApproval',
          failed: 'backgroundNotifications.replyFailed',
        };
        const tr = tRef.current;
        const chat = chatsRef.current.find((c) => c.id === msg.chat_id);
        const title = tr('backgroundNotifications.title', {
          name: chat?.title || tr('backgroundNotifications.untitledChat'),
        });
        if (outcome === 'approval' && approvals.length > 0) {
          const notificationId = buildToolApprovalNotificationId(msg.chat_id, approvals);
          const body = formatApprovalNotificationBody(approvals, tr);
          const multiple = approvals.length > 1;
          trackPendingNotificationAction(notificationId, {
            kind: 'tool',
            chatId: msg.chat_id,
            approvals: approvals.map((item) => ({
              approvalId: item.approvalId,
              toolCallId: item.toolCallId,
            })),
          });
          void notifyDesktop(
            title,
            body,
            { chatId: msg.chat_id },
            {
              id: notificationId,
              actions: [
                {
                  id: 'allow',
                  label: tr(
                    multiple ? 'backgroundNotifications.allowAll' : 'backgroundNotifications.allow'
                  ),
                },
                {
                  id: 'deny',
                  label: tr(
                    multiple ? 'backgroundNotifications.denyAll' : 'backgroundNotifications.deny'
                  ),
                },
              ],
            }
          );
          playNotificationSound(preferences.sound, outcome);
          return;
        }
        void notifyDesktop(
          title,
          outcome === 'ready' && preview ? preview : tr(messageKeys[outcome]),
          { chatId: msg.chat_id }
        );
        playNotificationSound(preferences.sound, outcome);
      }),
    [dismissPendingApprovalNotifications, trackPendingNotificationAction, updateChatTitleLocally]
  );

  // Poll every 8 s: drain cron notifications + heartbeat status + refresh sidebar + reload open chat.
  React.useEffect(() => {
    const announceBackgroundNotifications = (notifications: CronNotification[]): void => {
      if (notifications.length === 0) return;
      if (notifications.some((n) => n.source === 'mailbox')) {
        window.dispatchEvent(new CustomEvent(MAILBOX_UNREAD_EVENT));
      }
      const tr = tRef.current;
      const preferences = readNotificationPreferences();
      if (!shouldNotifyForCompletion(preferences.when)) return;
      if (notifications.length === 1) {
        const [only] = notifications;
        void notifyDesktop(
          tr('backgroundNotifications.title', { name: only.job_name }),
          only.result,
          backgroundNotificationTarget(only)
        );
      } else {
        const summary = tr('backgroundNotifications.manyUpdates', {
          count: String(notifications.length),
        });
        void notifyDesktop(tr('app.title'), summary, batchNotificationTarget(notifications));
      }
      playNotificationSound(preferences.sound);
    };

    // The summary the open platform chat was last reloaded at. Reloading pulls
    // the whole message history, so it waits until the sidebar list shows the
    // chat moved on.
    let reloadedSummary: { chatId: string; version: string } | null = null;

    // Seed Regent's heartbeat status immediately so top-bar alerts appear without waiting for the first 8s tick.
    void fetchHeartbeatStatus(FOCAL_CHAT_ID)
      .then((s) => setChatHeartbeatStatusRef.current(FOCAL_CHAT_ID, s))
      .catch(() => {});

    const interval = setInterval(async () => {
      const hidden = typeof document !== 'undefined' && document.visibilityState === 'hidden';
      // Draining marks results delivered. A minimized desktop window can still
      // show them as system notifications; a hidden browser tab cannot, so it
      // leaves them queued until the user comes back.
      if (!hidden || isDesktop()) {
        announceBackgroundNotifications(await drainCronNotifications());
      }
      if (hidden) {
        return;
      }
      const chatId = currentChatIdRef.current;
      await Promise.all([
        fetchHeartbeatStatus()
          .then(setHeartbeatStatus)
          .catch(() => {}),
        fetchHeartbeatStatus(FOCAL_CHAT_ID)
          .then((s) => setChatHeartbeatStatusRef.current(FOCAL_CHAT_ID, s))
          .catch(() => {}),
      ]);
      // If a platform chat (cron/social) is open, reload its messages from DB.
      // Skip if a live background stream is active — the SSE connection already delivers events.
      const openChat = chatsRef.current.find((c) => c.id === chatId);
      const isLiveStreamRunning = chatId ? isBusStreaming(chatId) : false;

      // Avoid redundant sidebar refreshes while SSE is already updating the active chat.
      if (!isLiveStreamRunning) {
        refreshChatListSilentRef.current();
      }

      if (
        chatId &&
        openChat &&
        (openChat.platform || openChat.heartbeatEnabled) &&
        !openChat.isRunning
      ) {
        const version = `${openChat.updatedAt}|${openChat.messageCount}|${openChat.lastResultAt ?? ''}`;
        if (reloadedSummary?.chatId !== chatId || reloadedSummary.version !== version) {
          const attempt = { chatId, version };
          reloadedSummary = attempt;
          // A failed reload forgets the version so the next tick retries it.
          loadChatRef.current(chatId, { force: true, throwOnError: true }).catch(() => {
            if (reloadedSummary === attempt) reloadedSummary = null;
          });
        }
      }
    }, 8000);
    return () => clearInterval(interval);
  }, [setHeartbeatStatus]); // stable Zustand actions

  function handleRightSidebarToggle(isOpen: boolean): void {
    setIsRightSidebarOpen(isOpen);
    if (currentChatId === FOCAL_CHAT_ID) writeFocalBoardOpen(isOpen);
    // Closing gives the space back -- the restore effect below re-docks the
    // left sidebar if layout pressure was the only reason it went away.
    if (!isOpen) {
      return;
    }

    const currentWidth = window.innerWidth;
    if (currentWidth < DESKTOP_BREAKPOINT_PX) {
      setIsLeftSidebarOpen(false);
      return;
    }

    if (
      currentChatId !== FOCAL_CHAT_ID &&
      shouldCollapseLeftSidebarOnRightOpen(currentWidth, leftSidebarWidth)
    ) {
      if (isLeftSidebarOpen) {
        leftCollapsedByLayoutRef.current = true;
      }
      setIsLeftSidebarOpen(false);
    }
  }

  function closeLeftSidebar(): void {
    if (isDockedSidebar && !isSettingsOpen) rememberSidebar(false);
    // Closing it by hand settles the question -- nothing to restore later.
    leftCollapsedByLayoutRef.current = false;
    setIsLeftSidebarOpen(false);
  }

  function toggleLeftSidebar(): void {
    if (isLeftSidebarOpen) {
      closeLeftSidebar();
      return;
    }

    // Opening it by hand likewise: this is the user's choice now, not a loan.
    if (isDockedSidebar && !isSettingsOpen) rememberSidebar(true);
    leftCollapsedByLayoutRef.current = false;
    setIsLeftSidebarOpen(true);
  }

  function handleHeaderMouseDown(event: React.MouseEvent<HTMLElement>): void {
    if (!isWindowsDesktop && !showMacWindowControls) {
      return;
    }

    const target = event.target as HTMLElement;
    const interactiveSelector = 'button, a, input, textarea, select, [role="button"]';
    if (target.closest(interactiveSelector)) {
      return;
    }

    desktopWindow.startDragging().catch(() => {
      // No-op: dragging is best-effort for custom titlebars.
    });
  }

  React.useEffect(() => {
    setViewSwitcher?.(
      setMainView as (view: 'chat' | 'memory' | 'mailbox' | 'artifacts' | 'skills') => void
    );
  }, [setViewSwitcher, setMainView]);

  const taskProjectId = currentChatProjectId;
  usePresence(mainView === 'chat' ? currentChatId : mainView === 'mailbox' ? MAILBOX_VIEW : null);
  const regentHeader = mainView === 'chat' && currentChatId === FOCAL_CHAT_ID;
  const kanbanProjectId = currentChatId === FOCAL_CHAT_ID ? ALL_PROJECTS_KANBAN_ID : taskProjectId;

  React.useEffect(() => {
    refreshGoalTasks(taskProjectId, currentChatId ?? null);
    refreshKanban(kanbanProjectId);

    // Auto-collapse right sidebar on new chat
    if (!currentChatId) {
      setIsRightSidebarOpen(false);
    }

    if (window.innerWidth < DESKTOP_BREAKPOINT_PX) {
      setIsLeftSidebarOpen(false);
    }
  }, [currentChatId, taskProjectId, kanbanProjectId, refreshGoalTasks, refreshKanban]);

  // Both open and the room ran out: the left one steps aside, on loan.
  React.useEffect(() => {
    if (!isLeftSidebarOpen || !isRightSidebarOpen || currentChatId === FOCAL_CHAT_ID) {
      return;
    }

    if (panesCannotShareViewport) {
      leftCollapsedByLayoutRef.current = true;
      setIsLeftSidebarOpen(false);
    }
  }, [isLeftSidebarOpen, isRightSidebarOpen, panesCannotShareViewport, currentChatId]);

  // Room came back -- the right sidebar closed, or the window grew back past
  // mobile width. Repay the loan.
  React.useEffect(() => {
    if (viewportWidth < DESKTOP_BREAKPOINT_PX) {
      return;
    }
    if (isRightSidebarOpen && panesCannotShareViewport && currentChatId !== FOCAL_CHAT_ID) {
      return;
    }

    if (leftCollapsedByLayoutRef.current) {
      leftCollapsedByLayoutRef.current = false;
      setIsLeftSidebarOpen(true);
    }
  }, [isRightSidebarOpen, panesCannotShareViewport, viewportWidth, currentChatId]);

  // Track previous width to only auto-close when crossing the threshold
  const prevWidthRef = React.useRef(window.innerWidth);

  React.useEffect(() => {
    const handleResize = () => {
      const currentWidth = window.innerWidth;
      // Close sidebar only when crossing the threshold from desktop to mobile --
      // on loan, so widening the window back hands it over again.
      if (prevWidthRef.current >= DESKTOP_BREAKPOINT_PX && currentWidth < DESKTOP_BREAKPOINT_PX) {
        setIsLeftSidebarOpen((prev) => {
          if (prev) leftCollapsedByLayoutRef.current = true;
          return false;
        });
      }
      setViewportWidth(currentWidth);
      prevWidthRef.current = currentWidth;
    };

    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (isImeComposing(e)) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSidebarSearchOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <WorkspacePanelProvider navigationKey={`${currentChatId}:${mainView}`}>
      <div
        className={`h-full w-full bg-neutral-50 dark:bg-zinc-900 text-brutal-black dark:text-white font-sans ${
          showMacWindowControls && desktopShell() === 'tauri' ? 'macos-tauri-webview' : ''
        }`}
      >
        <ImageContextMenu />
        {isDesktop() && <DesktopContextMenu onSettings={() => openSettings()} />}
        <TitleBar />
        <div className={`flex h-full relative ${showStandaloneTitleBar ? 'pt-8' : ''}`}>
          <Sidebar
            width={effectiveLeftSidebarWidth}
            maxWidth={leftSidebarMaxWidth}
            mode={sidebarMode}
            topOffset={showStandaloneTitleBar}
            onWidthChange={setPreferredLeftWidth}
            chatsContent={
              <>
                <div className={isSettingsOpen ? 'hidden' : 'flex min-h-0 flex-1 flex-col'}>
                  <ChatList
                    mobile={mobile}
                    onOpenChat={handleSidebarNavigate}
                    searchOpen={sidebarSearchOpen}
                    onSearchOpenChange={setSidebarSearchOpen}
                    onOpenAutomation={() => openSettings('automation')}
                    activeView={mainView}
                    chatVisible={
                      mainView === 'chat' && !isSettingsOpen && (!mobile || mobileNavigation.detail)
                    }
                    onOpenView={(view) => {
                      setMemoryEntry({});
                      setMainView(view);
                      handleSidebarNavigate();
                    }}
                  />
                </div>
                <div
                  ref={setSettingsNavigationHost}
                  className={isSettingsOpen ? 'min-h-0 flex-1' : 'hidden'}
                />
              </>
            }
            showSettingsButton={!isSettingsOpen}
            isOpen={mobile ? !mobileNavigation.detail && !isSettingsOpen : isLeftSidebarOpen}
            onOpenSettings={() => openSettings()}
            onClose={closeLeftSidebar}
            titlebarControls={
              showMacWindowControls && isLeftSidebarOpen ? <MacTrafficLightsSpacer /> : null
            }
          />
          <div
            className={`${mobile && !mobileNavigation.detail && !isSettingsOpen ? 'hidden' : 'flex'} app-main flex-1 min-w-0 flex-col overflow-hidden w-full`}
          >
            <header
              className={`app-header relative border-b border-neutral-200 dark:border-zinc-700 px-4 md:px-6 flex items-center justify-between gap-4 md:gap-6 bg-brutal-white dark:bg-zinc-800 shrink-0 h-12`}
              onMouseDown={handleHeaderMouseDown}
              data-window-drag={isWindowsDesktop || showMacWindowControls ? '' : undefined}
            >
              <div className="flex min-w-0 flex-1 items-center gap-2 md:gap-0">
                {showMacWindowControls && (!isLeftSidebarOpen || !isDockedSidebar) ? (
                  <MacTrafficLightsSpacer />
                ) : null}
                {mobile ? (
                  <button
                    type="button"
                    onClick={mobileNavigation.back}
                    className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl hover:bg-neutral-100 dark:hover:bg-zinc-700"
                    aria-label={t('sidebar.backToChats')}
                  >
                    <svg
                      className="h-6 w-6"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={2}
                    >
                      <path d="m14 6-6 6 6 6" />
                    </svg>
                  </button>
                ) : isDockedSidebar && isLeftSidebarOpen ? (
                  <div className="h-10 w-10 mr-3" aria-hidden="true" />
                ) : (
                  <button
                    type="button"
                    className="relative app-sidebar-trigger mr-3 shrink-0 group h-10 w-10 cursor-pointer rounded-md transition-colors hover:bg-neutral-200 dark:hover:bg-zinc-700"
                    onClick={toggleLeftSidebar}
                    aria-label={t('sidebar.open')}
                    title={t('sidebar.open')}
                  >
                    <div className="flex h-full w-full items-center justify-center group-hover:hidden">
                      {/* On Regent's chat the collapsed sidebar hands its cube to this slot. */}
                      <RegentLogoSlot regent={regentHeader}>
                        <SuzentLogo className="h-7 w-7" interactive />
                      </RegentLogoSlot>
                    </div>
                    <div className="hidden h-full w-full items-center justify-center group-hover:flex">
                      <SidebarToggleIcon
                        side="left"
                        open={false}
                        className="h-6 w-6 text-brutal-black dark:text-white"
                      />
                    </div>
                    {!regentHeader && (
                      <CurrentChatStatusMark
                        chatId={currentChatId}
                        fetched={chats.find((chat) => chat.id === currentChatId)?.isRunning}
                        chats={chats}
                      />
                    )}
                  </button>
                )}
                {mainWindowHidden && (
                  <BrutalButton
                    variant="ghost"
                    size="xs"
                    className="mr-2 shrink-0"
                    onClick={() => void invoke('show_main_window')}
                  >
                    {t('titlebar.openMainWindow')}
                  </BrutalButton>
                )}
                {isSettingsOpen ? (
                  <HeaderTitle text={t('settings.title')} />
                ) : mainView !== 'chat' ? (
                  <div className="flex min-w-0 items-center gap-2.5">
                    {!mobile && (
                      <>
                        <button
                          type="button"
                          onClick={() => setMainView('chat')}
                          className="-ml-2 inline-flex h-7 shrink-0 items-center gap-1.5 rounded-sm px-2 text-xs font-bold text-neutral-700 transition-colors hover:bg-neutral-100 hover:text-brutal-black dark:text-zinc-200 dark:hover:bg-zinc-700 dark:hover:text-white"
                          aria-label={
                            currentChatId === FOCAL_CHAT_ID
                              ? t('chatList.focal.back')
                              : t('sidebar.backToChats')
                          }
                        >
                          <ArrowLeftIcon
                            className="h-3.5 w-3.5 shrink-0 stroke-2"
                            aria-hidden="true"
                          />
                          <span>
                            {currentChatId === FOCAL_CHAT_ID
                              ? t('chatList.focal.back')
                              : t('sidebar.backToChats')}
                          </span>
                        </button>
                        <span
                          aria-hidden="true"
                          className="h-3.5 w-px shrink-0 bg-neutral-200 dark:bg-zinc-700"
                        />
                      </>
                    )}
                    <span className="truncate text-xs font-semibold text-neutral-500 dark:text-zinc-400">
                      {mainView === 'artifacts'
                        ? t('nav.artifacts')
                        : mainView === 'mailbox'
                          ? t('nav.mailbox')
                          : mainView === 'memory'
                            ? t('nav.memory')
                            : mainView === 'skills'
                              ? t('nav.plugins')
                              : 'SUZENT'}
                    </span>
                  </div>
                ) : currentChatId ? (
                  <ConversationIdentity />
                ) : (
                  <HeaderTitle text="SUZENT" onUnlock={() => setMainView('emotes')} />
                )}
              </div>

              <div
                className={`app-header-actions flex shrink-0 items-center gap-3 ${
                  nativeWindowsControls ? 'windows-titlebar-inset' : ''
                } ${showWindowsWindowControls ? 'pr-[138px]' : ''}`}
              >
                <StatusBar
                  inline
                  onOpenMemorySettings={() => {
                    setMemoryEntry({ tab: 'organize' });
                    setMainView('memory');
                  }}
                  onOpenRegentHeartbeat={() => {
                    useHeartbeatRunning.getState().requestRegentHeartbeatNav();
                    setMainView('chat');
                    if (currentChatId !== FOCAL_CHAT_ID) {
                      void loadChat(
                        FOCAL_CHAT_ID,
                        isChatRunning(FOCAL_CHAT_ID) ? { force: true } : { authoritative: true }
                      ).catch(() => {
                        useHeartbeatRunning.getState().clearRegentHeartbeatNav();
                      });
                    }
                    handleRightSidebarToggle(true);
                  }}
                />
                <UpdateButton />

                <div
                  ref={setRightSidebarHeaderSlot}
                  className={
                    mainView === 'chat' && !isSettingsOpen ? 'flex items-center' : 'hidden'
                  }
                />

                {showWindowsWindowControls && (
                  <WindowControls className="absolute inset-y-0 right-0" />
                )}
              </div>
            </header>
            <MigrationNoticeBanner onOpenSettings={(category) => openSettings(category)} />
            <ModelKeyNotice
              fallback={backendConfig?.modelFallback}
              onOpenSettings={(category) => openSettings(category)}
            />
            <WorkspacePanelHost />
            {mainView === 'chat' && (
              <div
                key="chat"
                className="workspace-base-view flex-1 flex flex-col min-h-0 animate-view-fade"
              >
                <ChatWindow
                  onOpenNote={(note) => {
                    setMemoryEntry({ note });
                    setMainView('memory');
                  }}
                  isRightSidebarOpen={isRightSidebarOpen}
                  rightSidebarHeaderSlot={rightSidebarHeaderSlot}
                  onRightSidebarToggle={handleRightSidebarToggle}
                  onRightSidebarWidthChange={setRightSidebarWidth}
                  rightSidebarMaxWidthPx={rightSidebarMaxWidthPx}
                  rightSidebarWideDefaultWidthPx={rightSidebarWideDefaultWidthPx}
                  viewportWidthPx={viewportWidth}
                  rightSidebarForceFullView={rightSidebarForceFullView}
                />
              </div>
            )}
            {mainView === 'mailbox' && (
              <div
                key="mailbox"
                className="workspace-base-view flex-1 flex flex-col min-h-0 animate-view-fade"
              >
                <MailboxView
                  focusRequest={mailboxFocus}
                  onOpenChat={(chatId) => {
                    void loadChat(
                      chatId,
                      isChatRunning(chatId) ? { force: true } : { authoritative: true }
                    );
                    setMainView('chat');
                  }}
                  onOpenSettings={() => openSettings('automation')}
                />
              </div>
            )}
            {mainView === 'memory' && (
              <div
                key="memory"
                className="workspace-base-view flex-1 flex flex-col min-h-0 animate-view-fade"
              >
                <MemoryView initialTab={memoryEntry.tab} initialNote={memoryEntry.note} />
              </div>
            )}
            {mainView === 'skills' && (
              <div
                key="skills"
                className="workspace-base-view flex-1 flex flex-col min-h-0 animate-view-fade"
              >
                <PluginsView chatId={currentChatId} onOpenSettings={openSettings} />
              </div>
            )}
            {mainView === 'artifacts' && (
              <div
                key="artifacts"
                className="workspace-base-view flex-1 flex flex-col min-h-0 animate-view-fade"
              >
                <ArtifactsPage
                  onOpenChat={(chatId) => {
                    void loadChat(
                      chatId,
                      isChatRunning(chatId) ? { force: true } : { authoritative: true }
                    );
                    setMainView('chat');
                  }}
                />
              </div>
            )}
            {mainView === 'emotes' && (
              <div
                key="emotes"
                className="workspace-base-view flex-1 flex flex-col min-h-0 animate-view-fade"
              >
                <RobotShowcase />
              </div>
            )}
          </div>
        </div>
        <SettingsModal
          isOpen={isSettingsOpen}
          onClose={closeSettings}
          initialCategory={settingsInitialCategory}
          category={routeCategory ?? undefined}
          onCategoryChange={isWeb() ? (next) => navigate(pathForCategory(next)) : undefined}
          navigationHost={settingsNavigationHost}
          showInlineNavigation={!isLeftSidebarOpen || !isDockedSidebar}
        />
        <GlobalSearchModal
          open={sidebarSearchOpen}
          onClose={() => setSidebarSearchOpen(false)}
          onOpenChat={(chatId) => {
            void loadChat(
              chatId,
              isChatRunning(chatId) ? { force: true } : { authoritative: true }
            );
            setMainView('chat');
            handleSidebarNavigate();
          }}
          onNewChat={() => {
            beginNewChat();
            setMainView('chat');
            handleSidebarNavigate();
          }}
          onOpenView={(view) => {
            setMemoryEntry({});
            setMainView(view);
            handleSidebarNavigate();
          }}
          onOpenAutomation={() => openSettings('automation')}
        />
      </div>
    </WorkspacePanelProvider>
  );
}

function BootstrapInstallScreen({
  status,
  onComplete,
}: {
  status: BootstrapStatus;
  onComplete: () => void;
}) {
  const locale = getInitialLocale();
  const t = (key: string, params?: Record<string, string>) => tForLocale(locale, key, params);
  const [stages, setStages] = React.useState<BootstrapStage[]>([]);
  const [stageStates, setStageStates] = React.useState<Record<string, BootstrapStageState>>({});
  const [activeStage, setActiveStage] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [running, setRunning] = React.useState(false);
  const [details, setDetails] = React.useState<string[]>([]);
  const [installDir, setInstallDir] = React.useState(status.workspace_dir);

  const completedCount = stages.filter((stage) => {
    const state = stageStates[stage.name];
    return state === 'succeeded' || state === 'skipped';
  }).length;
  const progress = stages.length > 0 ? Math.round((completedCount / stages.length) * 100) : 0;
  const stageTitle = React.useCallback(
    (stage: BootstrapStage): string => {
      const translated = t(`bootstrap.stages.${stage.name}`);
      return translated === `bootstrap.stages.${stage.name}` ? stage.title : translated;
    },
    [t]
  );

  const loadManifest = React.useCallback(async () => {
    const raw = await invoke<string>('bootstrap_manifest');
    const manifest = JSON.parse(raw) as BootstrapManifest;
    setStages(manifest.stages);
    setStageStates(Object.fromEntries(manifest.stages.map((stage) => [stage.name, 'pending'])));
  }, []);

  React.useEffect(() => {
    loadManifest().catch((err) => {
      setError(err instanceof Error ? err.message : String(err));
    });
  }, [loadManifest]);

  React.useEffect(() => {
    setInstallDir(status.workspace_dir);
  }, [status.workspace_dir]);

  const chooseInstallDir = React.useCallback(async () => {
    if (running) return;
    try {
      const selected = await openDialog({
        directory: true,
        multiple: false,
        title: t('bootstrap.chooseInstallDir'),
        defaultPath: installDir,
      });
      if (typeof selected === 'string' && selected.trim()) {
        setInstallDir(selected);
        setError(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [installDir, running, t]);

  const runInstall = React.useCallback(async () => {
    if (running || stages.length === 0) return;
    setRunning(true);
    setError(null);
    setDetails([]);

    try {
      await invoke('set_install_workspace', { request: { dir: installDir } });
      for (const stage of stages) {
        setActiveStage(stage.name);
        setStageStates((prev) => ({ ...prev, [stage.name]: 'running' }));
        const raw = await invoke<string>('run_bootstrap_stage', {
          request: { stage: stage.name, dir: installDir },
        });
        const result = JSON.parse(raw) as BootstrapStageResult;

        if (!result.ok) {
          const reason = result.reason || t('bootstrap.stageFailed', { stage: stageTitle(stage) });
          setStageStates((prev) => ({ ...prev, [stage.name]: 'failed' }));
          setError(reason);
          setDetails((prev) => [...prev, `${stageTitle(stage)}: ${reason}`]);
          return;
        }

        setStageStates((prev) => ({
          ...prev,
          [stage.name]: result.skipped ? 'skipped' : 'succeeded',
        }));
        if (result.reason) {
          setDetails((prev) => [...prev, `${stageTitle(stage)}: ${result.reason}`]);
        }
      }

      setActiveStage(null);
      await invoke('retry_backend_start');
      onComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  }, [installDir, onComplete, running, stageTitle, stages, t]);

  return (
    <div className="h-screen overflow-hidden bg-neutral-100 font-sans text-brutal-black flex flex-col">
      <TitleBar startup title={t('bootstrap.windowTitle')} />
      <div className="flex-1 min-h-0 flex items-center justify-center p-6">
        <div className="w-full max-w-3xl max-h-full min-h-0 bg-white border border-neutral-300 shadow-[0_18px_48px_rgba(0,0,0,0.12)] p-6 flex flex-col">
          <div className="flex items-start gap-5">
            <div className="w-24 h-24 shrink-0">
              <RobotAvatar
                variant={error ? 'ghost' : running ? 'scanner' : 'idle'}
                className="w-full h-full"
              />
            </div>
            <div className="min-w-0 flex-1">
              <h1 className="text-3xl font-brutal font-black uppercase text-brutal-black">
                {t('bootstrap.title')}
              </h1>
              <div className="mt-2 flex items-center gap-2">
                <p className="font-mono text-xs text-neutral-500 truncate" title={installDir}>
                  {installDir}
                </p>
                <button
                  type="button"
                  disabled={running}
                  onClick={chooseInstallDir}
                  className="shrink-0 px-2 py-1 text-xs font-bold uppercase border border-neutral-300 hover:bg-neutral-100 disabled:opacity-50"
                >
                  {t('bootstrap.changeDir')}
                </button>
              </div>
              {!status.installer_available && (
                <p className="mt-3 text-sm font-bold text-brutal-red">
                  {t('bootstrap.installerMissing')}
                </p>
              )}
            </div>
          </div>

          <div className="mt-6 h-3 bg-neutral-200 border border-neutral-300 overflow-hidden">
            <div
              className="h-full bg-blue-500 transition-all duration-300"
              style={{ width: `${progress}%` }}
            />
          </div>
          <p className="text-right text-xs font-mono mt-1 text-neutral-500">{progress}%</p>

          <div className="mt-5 min-h-0 flex-1 overflow-y-auto pr-2 grid gap-2 content-start">
            {stages.map((stage) => {
              const state = stageStates[stage.name] || 'pending';
              const isActive = activeStage === stage.name;
              return (
                <div
                  key={stage.name}
                  className={`flex items-center justify-between border px-3 py-2 ${
                    isActive ? 'border-blue-400 bg-blue-50' : 'border-neutral-200 bg-neutral-50'
                  }`}
                >
                  <div className="min-w-0">
                    <p className="font-bold uppercase text-sm truncate">{stageTitle(stage)}</p>
                  </div>
                  <div className="ml-3 flex items-center gap-2 font-mono text-xs uppercase">
                    {state === 'running' && <ArrowPathIcon className="w-4 h-4 animate-spin" />}
                    {state === 'succeeded' && <CheckCircleIcon className="w-4 h-4" />}
                    {state === 'failed' && (
                      <ExclamationTriangleIcon className="w-4 h-4 text-brutal-red" />
                    )}
                    <span>{t(`bootstrap.state.${state}`)}</span>
                  </div>
                </div>
              );
            })}
          </div>

          {details.length > 0 && (
            <div className="mt-4 shrink-0 bg-neutral-100 border border-neutral-300 p-3 max-h-28 overflow-auto text-left">
              {details.map((line, idx) => (
                <p key={`${line}-${idx}`} className="font-mono text-xs text-neutral-700">
                  {line}
                </p>
              ))}
            </div>
          )}

          {error && (
            <p className="mt-4 text-sm font-bold text-brutal-red border-2 border-brutal-red p-3">
              {error}
            </p>
          )}

          <div className="mt-6 shrink-0 flex justify-end gap-3">
            <button
              type="button"
              disabled={running || !status.installer_available || stages.length === 0}
              onClick={runInstall}
              className="px-5 py-3 bg-blue-500 text-white font-bold uppercase border border-blue-600 hover:bg-blue-600 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {running ? t('bootstrap.running') : error ? t('common.retry') : t('bootstrap.start')}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// Session storage only: it survives a reload of this window but not a relaunch
// of the app, whose backend gets a new port. A port kept across launches sent
// the new window to the previous backend, still answering /health while it
// shut down or while it was wedged (issue #1087).
function hasPersistedBackendPort(): boolean {
  try {
    return !!sessionStorage.getItem('SUZENT_PORT');
  } catch {
    return false;
  }
}

function rememberBackendPort(port: number): void {
  (window as any).__SUZENT_BACKEND_PORT__ = port;
  try {
    sessionStorage.setItem('SUZENT_PORT', String(port));
  } catch {
    // ignore
  }
  try {
    // Older versions kept the port here across launches.
    localStorage.removeItem('SUZENT_PORT');
  } catch {
    // ignore
  }
}

function getRememberedBackendPort(): number | null {
  try {
    const injected = (window as any).__SUZENT_BACKEND_PORT__;
    if (typeof injected === 'number' && Number.isFinite(injected)) return injected;
    const stored = sessionStorage.getItem('SUZENT_PORT');
    if (!stored) return null;
    const parsed = Number.parseInt(stored, 10);
    return Number.isFinite(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

async function isBackendPortReachable(port: number): Promise<boolean> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 1500);
  try {
    const res = await fetch(`http://127.0.0.1:${port}/health`, { signal: controller.signal });
    return res.ok;
  } catch {
    return false;
  } finally {
    window.clearTimeout(timeout);
  }
}

interface StartupFailure {
  message: string;
  /** False when starting again cannot succeed until the user acts on `message`. */
  recoverable: boolean;
}

class BackendStartupError extends Error {
  constructor(readonly failure: StartupFailure) {
    super(failure.message);
  }
}

function toStartupFailure(error: unknown): StartupFailure {
  if (error instanceof BackendStartupError) return error.failure;
  return { message: String(error), recoverable: true };
}

async function isBackendStarting(): Promise<boolean> {
  try {
    return await invoke<boolean>('is_backend_starting');
  } catch {
    return false;
  }
}

async function waitForBackendPort(options?: {
  attempts?: number;
  isCancelled?: () => boolean;
}): Promise<number | null> {
  // A first start on Windows can take minutes while dependencies compile under
  // antivirus scanning. After the attempt budget, keep polling for as long as
  // Tauri still reports an attempt in flight: giving up early would offer a
  // retry that only discards that progress.
  const attempts = options?.attempts ?? 24;
  for (let attempt = 0; ; attempt += 1) {
    if (options?.isCancelled?.()) return null;
    try {
      const tauriPort = await invoke<number>('get_backend_port');
      if (Number.isFinite(tauriPort) && tauriPort > 0) {
        // Rust only stores the BackendProcess after its /health check passes,
        // so this port is authoritative. This also makes WebView refreshes
        // recover without a second browser-side request that can race startup.
        rememberBackendPort(tauriPort);
        return tauriPort;
      }
    } catch {
      // A dev backend may only be discoverable from storage after a WebView refresh.
    }

    const remembered = getRememberedBackendPort();
    if (remembered && (await isBackendPortReachable(remembered))) {
      rememberBackendPort(remembered);
      return remembered;
    }

    let startupError: StartupFailure | null = null;
    try {
      startupError = await invoke<StartupFailure | null>('get_backend_startup_error');
    } catch {
      // Older/dev shells may not expose startup error persistence yet.
    }
    if (startupError) throw new BackendStartupError(startupError);

    if (attempt >= attempts - 1 && !(await isBackendStarting())) return null;

    await new Promise((resolve) =>
      window.setTimeout(resolve, Math.min(500 * Math.pow(1.35, attempt), 2500))
    );
  }
}

// Web mode has no Tauri port handshake: the backend is simply already there, at
// the origin serving this bundle. Poll /health so a browser opened against a
// still-starting backend waits instead of erroring, mirroring the desktop wait.
async function waitForBackendHealth(options?: { attempts?: number }): Promise<boolean> {
  const attempts = options?.attempts ?? 12;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      const response = await fetch(`${getLocalApiBase()}/health`);
      if (response.ok) return true;
    } catch {
      // Backend not listening yet.
    }
    await new Promise((resolve) =>
      window.setTimeout(resolve, Math.min(500 * Math.pow(1.35, attempt), 2500))
    );
  }
  return false;
}

function StartupDecisionScreen(): React.ReactElement {
  return <BackendLoadingScreen />;
}

// A healthy host answers well inside this; one that has not is what the
// troubleshooting pages are for, and the loading screen would hide them.
const OFFLINE_PAGES_DELAY_MS = 3000;

export default function App(): React.ReactElement {
  const locale = getInitialLocale();
  const t = (key: string, params?: Record<string, string>) => tForLocale(locale, key, params);

  React.useEffect(() => {
    if (isWeb()) return;
    invoke('frontend_ready').catch(() => {
      // Older/dev shells may not expose this command yet.
    });
  }, []);

  // `backendReady` is driven by the Tauri `backend-ready` event emitted after the backend
  // is confirmed healthy. We never trust stale localStorage here — localStorage may hold
  // a port from a previous session while the backend is still starting up.
  // Gate rendering until bootstrap_status answers, so the chat UI cannot flash
  // before the installer/onboarding decision is known.
  const [backendReady, setBackendReady] = React.useState<boolean>(false);
  const [backendError, setBackendError] = React.useState<StartupFailure | null>(null);
  const [backendCompatible, setBackendCompatible] = React.useState(false);
  const [bootstrapStatusState, setBootstrapStatusState] = React.useState<BootstrapStatus | null>(
    null
  );
  const [bootstrapChecked, setBootstrapChecked] = React.useState(false);
  const [backendStartingAtStartup, setBackendStartingAtStartup] = React.useState(false);
  const [backendStartingAfterInstall, setBackendStartingAfterInstall] = React.useState(false);

  const waitForDesktopBackend = React.useCallback((isCancelled: () => boolean) => {
    setBackendStartingAtStartup(true);
    waitForBackendPort({ isCancelled })
      .then((port) => {
        if (isCancelled()) return;
        setBackendStartingAtStartup(false);
        if (port === null) {
          setBackendError({
            message: tForLocale(getInitialLocale(), 'app.backendStartTimeout'),
            recoverable: true,
          });
          return;
        }
        setBackendReady(true);
        setBackendError(null);
      })
      .catch((error: unknown) => {
        if (isCancelled()) return;
        setBackendStartingAtStartup(false);
        setBackendError(toStartupFailure(error));
      });
  }, []);

  const retryBackendStart = React.useCallback(async () => {
    await invoke('retry_backend_start');
    setBackendError(null);
    // Dropping readiness re-runs the compatibility check once the port is back.
    setBackendReady(false);
    waitForDesktopBackend(() => false);
  }, [waitForDesktopBackend]);

  React.useEffect(() => {
    let cancelled = false;

    // Web mode: there is no installer to run and no port to negotiate — the
    // backend either answers at this origin or it does not.
    if (isWeb()) {
      setBackendStartingAtStartup(true);
      waitForBackendHealth()
        .then((healthy) => {
          if (cancelled) return;
          setBackendStartingAtStartup(false);
          setBootstrapChecked(true);
          if (healthy) {
            setBackendReady(true);
            setBackendError(null);
          } else {
            setBackendError({
              message: tForLocale(getInitialLocale(), 'app.backendStartTimeout'),
              recoverable: true,
            });
          }
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          setBackendStartingAtStartup(false);
          setBootstrapChecked(true);
          setBackendError(toStartupFailure(error));
        });
      return () => {
        cancelled = true;
      };
    }

    invoke<BootstrapStatus>('bootstrap_status')
      .then((status) => {
        if (cancelled) return;
        if (status.required) {
          setBackendReady(false);
          setBackendError(null);
          setBackendStartingAtStartup(false);
          setBootstrapStatusState(status);
        } else if ((window as any).__SUZENT_BACKEND_PORT__) {
          setBackendReady(true);
          setBackendStartingAtStartup(false);
        } else {
          waitForDesktopBackend(() => cancelled);
        }
        setBootstrapChecked(true);
      })
      .catch(() => {
        // The backend-error event handles startup failures.
        if (!cancelled) setBootstrapChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, [waitForDesktopBackend]);

  React.useEffect(() => {
    if (backendReady || isWeb()) return;
    let unlisten: (() => void) | undefined;
    let unlistenErr: (() => void) | undefined;
    let unlistenBootstrap: (() => void) | undefined;
    let cancelled = false;

    // Handle WebView refresh race: backend-ready may have been emitted before listeners attach.
    // If we have a persisted port, probe backend health and continue without waiting forever.
    if (hasPersistedBackendPort()) {
      waitForBackendPort({ attempts: 8, isCancelled: () => cancelled })
        .then((port) => {
          if (!cancelled && port !== null) {
            setBackendReady(true);
            setBackendError(null);
            setBackendStartingAtStartup(false);
            setBackendStartingAfterInstall(false);
          }
        })
        .catch((error: unknown) => {
          if (!cancelled) {
            setBackendStartingAtStartup(false);
            setBackendStartingAfterInstall(false);
            setBackendError(toStartupFailure(error));
          }
        });
    }

    void (async () => {
      unlisten = await listen<number>('backend-ready', (port) => {
        rememberBackendPort(port);
        setBackendReady(true);
        setBackendError(null);
        setBackendStartingAtStartup(false);
        setBackendStartingAfterInstall(false);
        setBootstrapStatusState(null);
      });
      unlistenErr = await listen<StartupFailure>('backend-error', (failure) => {
        setBackendStartingAtStartup(false);
        setBackendStartingAfterInstall(false);
        setBackendError(failure);
      });
      unlistenBootstrap = await listen<BootstrapStatus>('bootstrap-required', (status) => {
        setBootstrapChecked(true);
        setBackendError(null);
        setBackendReady(false);
        setBackendStartingAtStartup(false);
        setBackendStartingAfterInstall(false);
        setBootstrapStatusState(status);
      });
      if (cancelled) {
        unlisten?.();
        unlistenErr?.();
        unlistenBootstrap?.();
      }
    })();
    return () => {
      cancelled = true;
      unlisten?.();
      unlistenErr?.();
      unlistenBootstrap?.();
    };
  }, [backendReady]);

  React.useEffect(() => {
    if (!backendReady) {
      setBackendCompatible(false);
      return;
    }
    let cancelled = false;
    confirmShownComputer()
      .then(() => fetchSystemVersion())
      .then((identity) => {
        if (cancelled) return;
        const compatibilityIssue = getBackendCompatibilityIssue(identity);
        if (compatibilityIssue) {
          setBackendError({
            message: tForLocale(
              getInitialLocale(),
              `app.backendCompatibility.${compatibilityIssue.kind}`,
              compatibilityIssue
            ),
            // The desktop shell reattaches to the same backend; a browser reload
            // fetches the bundle the backend now serves.
            recoverable: isWeb(),
          });
          setBackendCompatible(false);
          return;
        }
        setBackendError(null);
        setBackendCompatible(true);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setBackendError({
            message: tForLocale(
              getInitialLocale(),
              error instanceof BackendVersionTimeoutError
                ? 'app.backendCompatibility.verifyTimeout'
                : 'app.backendCompatibility.verifyFailed',
              error instanceof BackendVersionTimeoutError ? undefined : { error: String(error) }
            ),
            recoverable: true,
          });
          setBackendCompatible(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [backendReady]);

  const [location] = useLocation();
  const offlineCategory = isWeb() ? offlineCategoryForPath(location) : null;
  const backendUp = backendReady && backendCompatible && backendError === null;
  const [slowToAnswer, setSlowToAnswer] = React.useState(false);
  React.useEffect(() => {
    setSlowToAnswer(false);
    if (!isWeb() || backendUp) return;
    const timer = window.setTimeout(() => setSlowToAnswer(true), OFFLINE_PAGES_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [backendUp]);
  const showOfflinePage =
    offlineCategory !== null && !backendUp && (slowToAnswer || backendError !== null);

  return (
    <ErrorBoundary>
      {showOfflinePage && offlineCategory ? (
        <OfflineConsole category={offlineCategory} />
      ) : !bootstrapChecked ? (
        <StartupDecisionScreen />
      ) : bootstrapStatusState ? (
        <BootstrapInstallScreen
          status={bootstrapStatusState}
          onComplete={() => {
            setBootstrapStatusState(null);
            setBackendError(null);
            setBackendStartingAfterInstall(true);
          }}
        />
      ) : backendError ? (
        <BackendLoadingScreen
          error={backendError.message}
          recoverable={backendError.recoverable}
          onRetry={isWeb() ? undefined : retryBackendStart}
          troubleshootHref={isWeb() ? `#${pathForCategory('ops')}` : undefined}
        />
      ) : backendStartingAfterInstall || backendStartingAtStartup ? (
        <BackendLoadingScreen status={t('app.startingBackend')} progressHint={45} />
      ) : !backendReady ? (
        <StartupDecisionScreen />
      ) : !backendCompatible ? (
        <BackendLoadingScreen status={t('app.verifyingBackend')} progressHint={85} />
      ) : (
        <ProjectProvider>
          <ChatProvider>
            <GoalTasksProvider>
              <SetupGate>
                <AppInner />
              </SetupGate>
            </GoalTasksProvider>
          </ChatProvider>
        </ProjectProvider>
      )}
      <ClosePrompt />
    </ErrorBoundary>
  );
}
