import { useChatCoreStore } from './useChatStore';
import { useHeartbeatRunning } from './useHeartbeatRunning';
import { useI18n } from '../i18n';
import { FOCAL_CHAT_ID } from '../lib/focalAgent';
import type { HeartbeatOutcome } from '../lib/api';

const HEARTBEAT_HEALTHY_WINDOW_MS = 90_000;

export type EkgMode = 'fast' | 'active' | 'slow' | 'flat';

export interface HeartbeatPulse {
  enabled: boolean;
  runnerEnabled: boolean;
  paused: boolean;
  inFlightForChat: boolean;
  chatBusy: boolean;
  failure: string | null;
  lastRunAt: string | null;
  nextRunAt: string | null;
  lastOutcome: HeartbeatOutcome | null;
  lastOutcomeReason: string | null;
  ekg: EkgMode;
  heartClass: string;
  text: string;
}

export function formatHeartbeatRelativeTime(iso: string | null): string | null {
  if (!iso) return null;
  const ts = new Date(iso).getTime();
  if (Number.isNaN(ts)) return null;
  const deltaMs = Date.now() - ts;
  if (deltaMs < 0) return null;
  const deltaSec = Math.floor(deltaMs / 1000);
  if (deltaSec < 10) return 'just now';
  if (deltaSec < 60) return `${deltaSec}s ago`;
  const deltaMin = Math.floor(deltaSec / 60);
  if (deltaMin < 60) return `${deltaMin}m ago`;
  const deltaHours = Math.floor(deltaMin / 60);
  if (deltaHours < 24) return `${deltaHours}h ago`;
  return `${Math.floor(deltaHours / 24)}d ago`;
}

/** Regent's heartbeat status (or a specific chat's if explicitly requested). */
export function useHeartbeatPulse(chatId: string = FOCAL_CHAT_ID): HeartbeatPulse {
  const { currentChatId, config } = useChatCoreStore();
  const { t } = useI18n();
  const { inFlight, inFlightChatId } = useHeartbeatRunning();
  const chatStatus = useHeartbeatRunning((s) => s.chatStatus[chatId]);

  const enabled =
    chatStatus !== undefined
      ? Boolean(chatStatus.enabled)
      : Boolean(currentChatId === chatId && config?.heartbeat_enabled);
  const runnerEnabled = chatStatus?.runner_enabled ?? true;
  const paused = enabled && !runnerEnabled;
  const inFlightForChat =
    Boolean(chatStatus?.is_running) || (enabled && inFlight && inFlightChatId === chatId);
  const chatBusy = Boolean(chatStatus?.chat_busy);

  const failure = chatStatus?.last_error ?? null;
  const lastRunAt = chatStatus?.last_run_at ?? null;
  const nextRunAt = chatStatus?.next_run_at ?? null;
  const lastOutcome = chatStatus?.last_outcome ?? null;
  const lastOutcomeReason = chatStatus?.last_outcome_reason ?? null;

  const lastRunMs = lastRunAt ? new Date(lastRunAt).getTime() : 0;
  const fresh = enabled && lastRunMs > 0 && Date.now() - lastRunMs <= HEARTBEAT_HEALTHY_WINDOW_MS;
  const relative = formatHeartbeatRelativeTime(lastRunAt);

  const base = {
    enabled,
    runnerEnabled,
    paused,
    inFlightForChat,
    chatBusy,
    failure,
    lastRunAt,
    nextRunAt,
    lastOutcome,
    lastOutcomeReason,
  };
  if (!enabled) return { ...base, ekg: 'flat', heartClass: '', text: t('chatWindow.heartbeatOff') };
  if (inFlightForChat)
    return {
      ...base,
      ekg: 'fast',
      heartClass: 'pixel-heart-beat-fast',
      text: t('chatWindow.heartbeatRunning'),
    };
  if (paused)
    return { ...base, ekg: 'flat', heartClass: '', text: t('chatWindow.heartbeatPaused') };
  if (failure)
    return { ...base, ekg: 'slow', heartClass: '', text: t('chatWindow.heartbeatFailed') };
  if (fresh)
    return {
      ...base,
      ekg: 'active',
      heartClass: 'pixel-heart-beat',
      text: t('chatWindow.heartbeatHealthy'),
    };
  if (relative)
    return {
      ...base,
      ekg: 'slow',
      heartClass: '',
      text: t('chatWindow.heartbeatLastRun', { time: relative }),
    };
  return { ...base, ekg: 'slow', heartClass: '', text: t('chatWindow.heartbeatEnabled') };
}
