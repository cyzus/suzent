import React, { useEffect, useRef, useState } from 'react';
import { useChatCoreStore } from '../hooks/useChatStore';
import type { ChatSummary } from '../types/api';
import { useI18n } from '../i18n';
import { useHeartbeatRunning } from '../hooks/useHeartbeatRunning';
import { useHeartbeatPulse } from '../hooks/useHeartbeatPulse';
import { useSubAgentStatus } from '../hooks/useSubAgentStatus';
import { useDreamStatus } from '../hooks/useDreamStatus';
import { isChatRunning, useEventBus } from '../hooks/useEventBus';
import {
  fetchHeartbeatStatus,
  fetchServiceRuntimeStatus,
  triggerHeartbeat,
  type ServiceRuntimeStatus,
} from '../lib/api';
import { InformationPopover } from './InformationPopover';
import { isImeComposing } from '../lib/ime';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import { LiveRegentIdentity } from './regent/RegentHeader';
import { CountBadge } from './CountBadge';
import { RegentMark } from './regent/RegentMark';
import { ResolveChatButton } from './chat/ResolveChatButton';
import { forgetRegentReturnUnless, useOpenedFromRegent } from '../lib/regentReturn';
import { hoverText } from '../lib/hoverText';
import { pollWhileVisible } from '../lib/visiblePolling';

const SERVICE_STATUS_POLL_MS = 8_000;

function useStatusHoverPopover() {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const closeTimerRef = useRef<number | null>(null);

  const clearCloseTimer = () => {
    if (closeTimerRef.current != null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  };

  const openPopover = () => {
    clearCloseTimer();
    setOpen(true);
  };

  const closePopover = () => {
    clearCloseTimer();
    setOpen(false);
  };

  const closePopoverWithDelay = () => {
    clearCloseTimer();
    closeTimerRef.current = window.setTimeout(() => {
      setOpen(false);
      closeTimerRef.current = null;
    }, 150);
  };

  const handleBlur = (event: React.FocusEvent<HTMLDivElement>) => {
    const nextTarget = event.relatedTarget;
    if (nextTarget instanceof Node && rootRef.current?.contains(nextTarget)) {
      return;
    }
    closePopoverWithDelay();
  };

  useEffect(() => {
    if (!open) return;

    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        closePopover();
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === 'Escape') {
        closePopover();
      }
    };

    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  useEffect(() => {
    return () => clearCloseTimer();
  }, []);

  return {
    handleBlur,
    open,
    openPopover,
    rootRef,
    closePopoverWithDelay,
  };
}

function HeartbeatWidget({ onOpenRegentHeartbeat }: { onOpenRegentHeartbeat?: () => void }) {
  const { t } = useI18n();
  const pulse = useHeartbeatPulse(FOCAL_CHAT_ID);
  const setChatStatus = useHeartbeatRunning((s) => s.setChatStatus);
  const [open, setOpen] = useState(false);
  const [triggering, setTriggering] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  const running = pulse.inFlightForChat;
  const failed = pulse.enabled && Boolean(pulse.failure) && !running;
  const paused = pulse.paused && !running;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  // Plan B: stay completely out of the top bar while idle/ok/skipped/off
  // (matching DreamWidget). Surface only when running, failing, or paused.
  if (!running && !failed && !paused && !open) return null;

  const label = running
    ? t('chatWindow.heartbeatRunningShort')
    : failed
      ? t('chatWindow.heartbeatFailed')
      : t('chatWindow.heartbeatPaused');

  const badgeClass = running
    ? 'rounded-sm bg-brutal-blue text-white animate-pulse'
    : failed
      ? 'rounded-sm bg-brutal-red text-white'
      : 'rounded-sm bg-neutral-200 text-neutral-700 dark:bg-zinc-700 dark:text-zinc-200';

  const handleRetry = async () => {
    if (triggering || running) return;
    setTriggering(true);
    setFeedback(null);
    try {
      const res = await triggerHeartbeat(FOCAL_CHAT_ID);
      if (res.status === 'busy') {
        setFeedback(t('chatWindow.heartbeatTriggerBusy'));
      } else if (res.status === 'already_running') {
        setFeedback(t('chatWindow.heartbeatTriggerAlreadyRunning'));
      } else if (!res.success) {
        setFeedback(res.error || t('chatWindow.heartbeatFailed'));
      } else {
        setFeedback(t('chatWindow.heartbeatTriggerStarted'));
        const fresh = await fetchHeartbeatStatus(FOCAL_CHAT_ID).catch(() => null);
        if (fresh) setChatStatus(FOCAL_CHAT_ID, fresh);
      }
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : t('chatWindow.heartbeatFailed'));
    } finally {
      setTriggering(false);
    }
  };

  return (
    <div ref={rootRef} className="relative ml-3 shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={label}
        title={failed ? hoverText(pulse.failure) || label : label}
        className={`flex items-center gap-1.5 px-1.5 py-0.5 font-bold uppercase tracking-wider transition-opacity hover:opacity-90 ${badgeClass}`}
      >
        <span className="text-[10px]" aria-hidden="true">
          {running ? '♥' : failed ? '!' : '⏸'}
        </span>
        <span className="hidden md:inline text-[9px]">{label}</span>
      </button>

      {open && (
        <InformationPopover
          role="dialog"
          aria-label={t('sidebar.regentPanel.heartbeat')}
          className="absolute top-full right-0 z-50 mt-1 w-64 space-y-2 font-sans normal-case tracking-normal font-normal"
        >
          <div className="font-bold text-neutral-900 dark:text-white" role="status">
            {running
              ? t('chatWindow.heartbeatRunning')
              : failed
                ? t('chatWindow.heartbeatFailed')
                : t('chatWindow.heartbeatPaused')}
          </div>

          {failed && pulse.failure && (
            <div
              role="alert"
              className="wrap-break-word border-l-2 border-red-600 bg-neutral-100 px-2 py-1 font-mono text-[10.5px] text-red-700 dark:bg-zinc-800 dark:text-red-400"
            >
              {pulse.failure}
            </div>
          )}

          {paused && (
            <div className="text-[11px] text-neutral-600 dark:text-zinc-300">
              {t('chatWindow.heartbeatPausedHint')}
            </div>
          )}

          {feedback && (
            <div className="text-[10.5px] text-neutral-600 dark:text-zinc-300">{feedback}</div>
          )}

          <div className="flex items-center justify-between gap-2 pt-0.5">
            {!running && pulse.enabled && (
              <button
                type="button"
                disabled={triggering}
                onClick={() => void handleRetry()}
                className="border border-neutral-800 bg-white px-2 py-0.5 text-[11px] font-semibold text-neutral-900 transition-colors hover:bg-neutral-900 hover:text-white disabled:opacity-40 dark:border-zinc-400 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:bg-zinc-100 dark:hover:text-zinc-900"
              >
                {failed ? t('chatWindow.heartbeatRetryNow') : t('chatWindow.heartbeatCheckNow')}
              </button>
            )}
            {onOpenRegentHeartbeat && (
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onOpenRegentHeartbeat();
                }}
                className="ml-auto text-[11px] underline hover:no-underline"
              >
                {t('chatWindow.heartbeatOpenSettings')}
              </button>
            )}
          </div>
        </InformationPopover>
      )}
    </div>
  );
}

function SubAgentWidget() {
  const { t } = useI18n();
  const { activeTasks } = useSubAgentStatus();
  if (activeTasks.length === 0) return null;

  return (
    <div
      className="flex items-center gap-1.5 shrink-0 ml-3 running-surface running-surface--generic shadow-none! dark:shadow-none! px-1.5 py-0.5 border border-neutral-300 dark:border-zinc-600 bg-neutral-50 dark:bg-zinc-800 text-neutral-800 dark:text-neutral-100 font-semibold"
      title={t('backgroundTasks.running', { count: activeTasks.length })}
    >
      <span className="text-[10px]">🤖</span>
      <span className="hidden md:inline text-[9px] font-bold uppercase tracking-wider">
        {t('backgroundTasks.running', { count: activeTasks.length })}
      </span>
    </div>
  );
}

function DreamWidget({ onOpenMemorySettings }: { onOpenMemorySettings?: () => void }) {
  const { status, loading, error } = useDreamStatus();
  const { memoryChats } = useEventBus();
  const extracting = memoryChats.size > 0;
  const { t } = useI18n();
  const { handleBlur, open, openPopover, rootRef, closePopoverWithDelay } = useStatusHoverPopover();

  if (!extracting && ((loading && !status) || !status?.active)) return null;

  const pending = status?.pending_count ?? 0;
  const failed = !!error || status?.last_result?.advanced === false;
  const running = extracting || !!status?.running;
  // Idle memory is shown in the overview's memory section, not the header.
  if (!running && !failed && pending === 0 && !open) return null;

  const label = extracting
    ? t('backgroundTasks.memoryProcessing')
    : running
      ? status?.phase === 'finalizing'
        ? t('settings.memoryConfig.dreamStatus.finalizing')
        : t('settings.memoryConfig.dreamStatus.running')
      : failed
        ? t('settings.memoryConfig.statusBarNeedsReview')
        : pending > 0
          ? t('settings.memoryConfig.statusBarPending', { count: String(pending) })
          : t('settings.memoryConfig.statusBarIdle');

  const badgeClass = running
    ? 'rounded-sm bg-brutal-blue text-white animate-pulse'
    : failed
      ? 'rounded-sm bg-brutal-red text-white'
      : pending > 0
        ? 'rounded-sm bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900'
        : 'text-neutral-600 dark:text-neutral-300';

  const title =
    error ||
    (status?.active && status.reason) ||
    (status?.watermark
      ? t('settings.memoryConfig.statusBarWatermark', { watermark: status?.watermark })
      : t('settings.memoryConfig.dreamTitle'));

  return (
    <div
      ref={rootRef}
      className="relative ml-3 shrink-0"
      onBlur={handleBlur}
      onMouseEnter={openPopover}
      onMouseLeave={closePopoverWithDelay}
    >
      <button
        type="button"
        onClick={openPopover}
        onFocus={openPopover}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={label}
        className={`flex items-center gap-1.5 px-1.5 py-0.5 font-bold uppercase tracking-wider ${badgeClass}`}
        title={title}
      >
        <span className="text-[10px]" aria-hidden="true">
          {running ? '◐' : failed ? '!' : '◌'}
        </span>
        <span className="hidden md:inline text-[9px]">{label}</span>
      </button>
      {open && (
        <InformationPopover
          role="dialog"
          aria-label={t('settings.memoryConfig.dreamTitle')}
          className="absolute top-full right-0 z-50 w-64 space-y-2"
        >
          <div className="font-bold" role="status">
            {label}
          </div>
          {status?.active && (
            <div>{t('settings.memoryConfig.statusBarPending', { count: String(pending) })}</div>
          )}
          {status?.active && status.watermark && (
            <div>
              {t('settings.memoryConfig.statusBarWatermark', { watermark: status.watermark })}
            </div>
          )}
          {(error || (status?.active && status.reason)) && (
            <div role={error ? 'alert' : undefined} className="wrap-break-word">
              {error || status?.reason}
            </div>
          )}
          {onOpenMemorySettings && (
            <button
              type="button"
              onClick={onOpenMemorySettings}
              className="underline hover:no-underline"
            >
              {t('settings.memoryConfig.openMemorySettings')}
            </button>
          )}
        </InformationPopover>
      )}
    </div>
  );
}

function BackendServiceWidget() {
  const { t } = useI18n();
  const [service, setService] = useState<ServiceRuntimeStatus | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let active = true;

    const refresh = async () => {
      try {
        const next = await fetchServiceRuntimeStatus();
        if (!active) return;
        setService(next);
        setUnavailable(false);
      } catch {
        if (!active) return;
        setUnavailable(true);
      }
    };

    refresh();
    const stopPolling = pollWhileVisible(() => void refresh(), SERVICE_STATUS_POLL_MS);
    return () => {
      active = false;
      stopPolling();
    };
  }, []);

  const state = unavailable
    ? 'offline'
    : service?.ready
      ? 'online'
      : service
        ? 'starting'
        : 'checking';
  const label =
    state === 'online'
      ? t('status.backgroundOnline')
      : state === 'starting'
        ? t('status.backgroundStarting')
        : state === 'offline'
          ? t('status.backgroundOffline')
          : t('status.backgroundChecking');
  const dotClass =
    state === 'online'
      ? 'bg-brutal-green'
      : state === 'offline'
        ? 'bg-brutal-red'
        : 'bg-brutal-yellow animate-pulse';
  const details =
    service && !unavailable
      ? t('status.backgroundDetails', {
          scheduler: service.schedulerRunning ? t('common.on') : t('common.off'),
          heartbeat: service.heartbeatRunning ? t('common.on') : t('common.off'),
          channels: String(service.channelsConfigured),
        })
      : label;

  return (
    <div
      className="flex min-w-0 items-center gap-2 text-neutral-500 dark:text-neutral-400"
      title={details}
    >
      <span className={`h-2 w-2 shrink-0 rounded-full ${dotClass}`} aria-hidden="true" />
      <span className={state === 'online' ? 'sr-only' : 'hidden truncate lg:inline'}>{label}</span>
    </div>
  );
}

/**
 * The open chat's summary and title. The chat list holds only its loaded page
 * and leaves pinned chats out, so a pinned or older chat is looked up there too.
 */
function useOpenChat(): { summary?: ChatSummary; title?: string } {
  const { currentChatId, chats, pinnedChats, loadedChatMetadata } = useChatCoreStore();
  if (!currentChatId) return {};
  const summary =
    chats.find((chat) => chat.id === currentChatId) ??
    pinnedChats.find((chat) => chat.id === currentChatId);
  const title = summary?.title?.trim() || loadedChatMetadata[currentChatId]?.title?.trim();
  return { summary, title: title || undefined };
}

function ActiveChatTitle() {
  const activeTitle = useOpenChat().title;

  if (!activeTitle) return null;

  return (
    <div
      className="flex h-5 max-w-full min-w-0 items-center gap-2 border border-neutral-400/80 bg-white/70 px-2.5 text-neutral-700 dark:border-neutral-600 dark:bg-zinc-900/80 dark:text-neutral-200"
      title={activeTitle}
    >
      <span
        className="relative flex h-3 w-3 shrink-0 items-center justify-center border border-current/50"
        aria-hidden="true"
      >
        <span className="h-1 w-1 bg-current" />
      </span>
      <span className="truncate text-[11px] font-semibold normal-case tracking-normal" dir="auto">
        {activeTitle}
      </span>
    </div>
  );
}

/**
 * Who the header is about: Regent as a contact, or a chat with its project.
 * Returns null on a new, unsaved chat, where the header keeps the brand title.
 */
export function ConversationIdentity(): React.ReactElement | null {
  const { currentChatId, loadChat } = useChatCoreStore();
  const openChat = useOpenChat();
  const openedFromRegent = useOpenedFromRegent();
  useEffect(() => {
    forgetRegentReturnUnless(currentChatId);
  }, [currentChatId]);
  if (!currentChatId) return null;
  if (currentChatId === FOCAL_CHAT_ID) return <LiveRegentIdentity />;
  return (
    <ChatIdentity
      chatId={currentChatId}
      title={openChat.title}
      projectName={openChat.summary?.projectName}
      onBackToRegent={
        openedFromRegent === currentChatId
          ? () =>
              void loadChat(
                FOCAL_CHAT_ID,
                isChatRunning(FOCAL_CHAT_ID) ? { force: true } : { authoritative: true }
              )
          : undefined
      }
    />
  );
}

interface ChatIdentityProps {
  chatId: string;
  title?: string | null;
  projectName?: string | null;
  /** Given for a chat reached from Regent: the way back, and the resolve box. */
  onBackToRegent?: () => void;
  /** To-dos waiting on Regent's panel, shown on the way back to it. */
  todoCount?: number;
}

/**
 * A chat's title line: `Regent / title PROJECT [resolve]` when it was reached
 * from Regent, used by the app header and Regent's side panel alike.
 */
export function ChatIdentity({
  chatId,
  title: rawTitle,
  projectName,
  onBackToRegent,
  todoCount = 0,
}: ChatIdentityProps): React.ReactElement | null {
  const { t } = useI18n();
  const title = rawTitle?.trim();
  const backLabel = todoCount > 0 ? t('sidebar.regentTodo.back') : t('chatList.focal.back');
  const backToRegent = onBackToRegent && (
    <span className="flex shrink-0 items-center gap-1.5 self-center">
      <button
        type="button"
        onClick={onBackToRegent}
        title={backLabel}
        aria-label={backLabel}
        className="regent-back -ml-1 inline-flex items-center gap-1.5 px-1 py-0.5 text-sm font-bold text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-neutral-900 dark:text-neutral-400 dark:hover:bg-zinc-800 dark:hover:text-neutral-100 focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue"
      >
        <RegentMark size={14} />
        <span className="hidden sm:inline">
          {todoCount > 0 ? backLabel : t('chatList.focal.name')}
        </span>
        {todoCount > 0 && <CountBadge count={todoCount} />}
      </button>
      <span aria-hidden="true" className="text-sm text-neutral-300 dark:text-zinc-600">
        /
      </span>
    </span>
  );
  if (!title) return backToRegent || null;
  return (
    <div className="flex min-w-0 items-baseline gap-2">
      {backToRegent}
      <span
        className="truncate text-sm font-extrabold text-brutal-black dark:text-white"
        dir="auto"
        title={title}
      >
        {title}
      </span>
      {projectName && (
        <span className="hidden shrink-0 truncate font-mono text-[10px] font-bold uppercase tracking-wider text-neutral-500 sm:inline dark:text-neutral-400">
          {projectName}
        </span>
      )}
      {onBackToRegent && <ResolveChatButton chatId={chatId} />}
    </div>
  );
}

interface StatusBarProps {
  onOpenMemorySettings?: () => void;
  onOpenRegentHeartbeat?: () => void;
  showActiveChatTitle?: boolean;
  /** Render just the status marks, to sit inside the app header. */
  inline?: boolean;
}

export const StatusBar: React.FC<StatusBarProps> = ({
  onOpenMemorySettings,
  onOpenRegentHeartbeat,
  showActiveChatTitle = false,
  inline = false,
}) => {
  if (inline) {
    return (
      <div className="hidden sm:flex min-w-0 items-center font-mono text-[10px] font-bold uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
        <BackendServiceWidget />
        <DreamWidget onOpenMemorySettings={onOpenMemorySettings} />
        <HeartbeatWidget onOpenRegentHeartbeat={onOpenRegentHeartbeat} />
      </div>
    );
  }
  return (
    <div
      className={`
      w-full h-8 flex items-center px-3 md:px-5
      border-b border-neutral-200 dark:border-zinc-700
      font-mono text-[10px] md:text-xs font-bold uppercase tracking-wider
      transition-colors duration-200
      bg-neutral-200 dark:bg-zinc-800 text-neutral-500 dark:text-neutral-400
    `}
    >
      {/* Left: service followed by the selected conversation. */}
      <div className="flex min-w-0 flex-1 items-center gap-4 pr-4">
        <div className="flex min-w-0 shrink-0 items-center gap-2.5">
          <BackendServiceWidget />
        </div>

        <div className="flex min-w-0 flex-1 justify-start overflow-hidden">
          {showActiveChatTitle && <ActiveChatTitle />}
        </div>
      </div>

      {/* Right: context usage + sub-agent indicator + heartbeat */}
      <div className="flex shrink-0 items-center justify-end">
        <SubAgentWidget />
        <DreamWidget onOpenMemorySettings={onOpenMemorySettings} />
        <HeartbeatWidget onOpenRegentHeartbeat={onOpenRegentHeartbeat} />
      </div>
    </div>
  );
};
