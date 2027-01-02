import React, { useEffect, useRef, useState } from 'react';
import { BoltIcon, ChevronDownIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useChatCoreStore } from '../../hooks/useChatStore';
import { useHeartbeatPulse } from '../../hooks/useHeartbeatPulse';
import { useHeartbeatRunning } from '../../hooks/useHeartbeatRunning';
import { useHeartbeatToggle } from '../../hooks/useHeartbeatToggle';
import {
  fetchHeartbeatMd,
  fetchHeartbeatStatus,
  saveHeartbeatMd,
  setHeartbeatInterval,
  triggerHeartbeat,
  type HeartbeatOutcome,
} from '../../lib/api';
import { formatRelativeTime } from '../../lib/chatUtils';
import { FOCAL_CHAT_ID } from '../../lib/focalAgent';
import { BrutalOnOff } from '../BrutalOnOff';

const HEARTBEAT_INTERVAL_PRESETS = [5, 15, 30, 60, 120] as const;

function formatScheduledTime(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  return date.toLocaleString(locale, {
    ...(sameDay ? {} : { month: 'numeric', day: 'numeric' }),
    hour: '2-digit',
    minute: '2-digit',
  });
}

function outcomeLabel(
  outcome: HeartbeatOutcome | null,
  reason: string | null,
  t: ReturnType<typeof useI18n>['t']
): string {
  switch (outcome) {
    case 'ok':
      return t('chatWindow.heartbeatOutcomeOk');
    case 'alert':
      return t('chatWindow.heartbeatOutcomeAlert');
    case 'skipped':
      return reason === 'unchanged_findings'
        ? t('chatWindow.heartbeatOutcomeSkippedUnchanged')
        : t('chatWindow.heartbeatOutcomeSkipped');
    case 'busy':
      return t('chatWindow.heartbeatOutcomeBusy');
    case 'error':
      return t('chatWindow.heartbeatOutcomeError');
    default:
      return t('chatWindow.heartbeatOutcomeNone');
  }
}

export const RegentHeartbeatSection: React.FC = () => {
  const { t, locale } = useI18n();
  const { currentChatId, setConfig } = useChatCoreStore();
  const pulse = useHeartbeatPulse(FOCAL_CHAT_ID);
  const chatStatus = useHeartbeatRunning((s) => s.chatStatus[FOCAL_CHAT_ID]);
  const setChatStatus = useHeartbeatRunning((s) => s.setChatStatus);
  const { enabled, toggling, error: toggleError, toggle } = useHeartbeatToggle(FOCAL_CHAT_ID);

  const [expanded, setExpanded] = useState(false);
  const [triggering, setTriggering] = useState(false);
  const [feedback, setFeedback] = useState<{
    text: string;
    tone: 'neutral' | 'warn' | 'ok';
  } | null>(null);
  const [intervalInput, setIntervalInput] = useState<string>('');
  const [intervalSaved, setIntervalSaved] = useState(false);

  const [mdOpen, setMdOpen] = useState(false);
  const [mdDraft, setMdDraft] = useState('');
  const [mdLoading, setMdLoading] = useState(false);
  const [mdSaving, setMdSaving] = useState(false);
  const [mdSaved, setMdSaved] = useState(false);
  const mdLoadedRef = useRef(false);

  const intervalMinutes = chatStatus?.interval_minutes || 30;

  useEffect(() => {
    setIntervalInput(String(intervalMinutes));
  }, [intervalMinutes]);

  // Ensure Regent's heartbeat status is loaded when the panel mounts.
  useEffect(() => {
    if (chatStatus !== undefined) return;
    void fetchHeartbeatStatus(FOCAL_CHAT_ID)
      .then((next) => setChatStatus(FOCAL_CHAT_ID, next))
      .catch(() => {});
  }, [chatStatus, setChatStatus]);

  // Auto-expand when there is a failure so the user immediately sees why.
  useEffect(() => {
    if (pulse.failure && enabled) {
      setExpanded(true);
    }
  }, [pulse.failure, enabled]);

  // Load heartbeat.md lazily when the checklist editor is opened.
  useEffect(() => {
    if (!expanded || !mdOpen || mdLoadedRef.current) return;
    const polled = chatStatus?.heartbeat_instructions;
    if (polled !== undefined) {
      setMdDraft(polled);
      mdLoadedRef.current = true;
      return;
    }
    let cancelled = false;
    setMdLoading(true);
    fetchHeartbeatMd(FOCAL_CHAT_ID)
      .then(({ content }) => {
        if (cancelled) return;
        setMdDraft(content || '');
        mdLoadedRef.current = true;
      })
      .catch(() => {
        if (!cancelled) setMdDraft('');
      })
      .finally(() => {
        if (!cancelled) setMdLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [expanded, mdOpen, chatStatus?.heartbeat_instructions]);

  useEffect(() => {
    if (!expanded) {
      mdLoadedRef.current = false;
    }
  }, [expanded]);

  // Clear stale "checking..." feedback once the run finishes.
  useEffect(() => {
    if (!pulse.inFlightForChat && feedback?.tone === 'neutral') {
      setFeedback(null);
    }
  }, [pulse.inFlightForChat, feedback?.tone]);

  const handleRunNow = async () => {
    if (triggering || pulse.inFlightForChat || !enabled) return;
    setTriggering(true);
    setFeedback(null);
    try {
      const res = await triggerHeartbeat(FOCAL_CHAT_ID);
      if (res.status === 'busy') {
        setFeedback({ text: t('chatWindow.heartbeatTriggerBusy'), tone: 'warn' });
      } else if (res.status === 'already_running') {
        setFeedback({ text: t('chatWindow.heartbeatTriggerAlreadyRunning'), tone: 'neutral' });
      } else if (!res.success) {
        setFeedback({ text: res.error || t('chatWindow.heartbeatFailed'), tone: 'warn' });
      } else {
        setFeedback({ text: t('chatWindow.heartbeatTriggerStarted'), tone: 'neutral' });
        const fresh = await fetchHeartbeatStatus(FOCAL_CHAT_ID).catch(() => null);
        if (fresh) setChatStatus(FOCAL_CHAT_ID, fresh);
      }
    } catch (err) {
      setFeedback({
        text: err instanceof Error ? err.message : t('chatWindow.heartbeatFailed'),
        tone: 'warn',
      });
    } finally {
      setTriggering(false);
    }
  };

  const handleSetInterval = async (mins: number) => {
    if (!Number.isFinite(mins) || mins < 1) return;
    const rounded = Math.max(1, Math.floor(mins));
    setIntervalInput(String(rounded));
    if (currentChatId === FOCAL_CHAT_ID) {
      setConfig((prev) => ({ ...prev, heartbeat_interval_minutes: rounded }));
    }
    if (chatStatus) {
      setChatStatus(FOCAL_CHAT_ID, { ...chatStatus, interval_minutes: rounded });
    }
    try {
      await setHeartbeatInterval(rounded, FOCAL_CHAT_ID);
      setIntervalSaved(true);
      window.setTimeout(() => setIntervalSaved(false), 1500);
      const fresh = await fetchHeartbeatStatus(FOCAL_CHAT_ID).catch(() => null);
      if (fresh) setChatStatus(FOCAL_CHAT_ID, fresh);
    } catch {
      setFeedback({ text: t('chatWindow.heartbeatSaveFailed'), tone: 'warn' });
    }
  };

  const handleSaveMd = async () => {
    if (mdSaving) return;
    setMdSaving(true);
    try {
      const ok = await saveHeartbeatMd(mdDraft, FOCAL_CHAT_ID);
      if (!ok) {
        setFeedback({ text: t('chatWindow.heartbeatSaveFailed'), tone: 'warn' });
        return;
      }
      if (currentChatId === FOCAL_CHAT_ID) {
        setConfig((prev) => ({ ...prev, heartbeat_instructions: mdDraft }));
      }
      if (chatStatus) {
        setChatStatus(FOCAL_CHAT_ID, { ...chatStatus, heartbeat_instructions: mdDraft });
      }
      setMdSaved(true);
      window.setTimeout(() => setMdSaved(false), 1500);
    } catch {
      setFeedback({ text: t('chatWindow.heartbeatSaveFailed'), tone: 'warn' });
    } finally {
      setMdSaving(false);
    }
  };

  const intervalBadge =
    intervalMinutes >= 60 && intervalMinutes % 60 === 0
      ? t('chatWindow.heartbeatHours', { hours: intervalMinutes / 60 })
      : t('chatWindow.heartbeatMinutes', { minutes: intervalMinutes });

  const statusPill = pulse.inFlightForChat
    ? { label: t('chatWindow.heartbeatRunningShort'), cls: 'text-brutal-blue font-medium' }
    : pulse.failure && enabled
      ? {
          label: t('chatWindow.heartbeatFailed'),
          cls: 'text-red-600 dark:text-red-400 font-medium',
        }
      : pulse.paused
        ? { label: t('chatWindow.heartbeatPaused'), cls: 'text-amber-700 dark:text-amber-400' }
        : enabled
          ? {
              label: intervalBadge,
              cls: 'font-mono text-[10.5px] tabular-nums text-neutral-500 dark:text-zinc-400',
            }
          : { label: t('sidebar.memory.off'), cls: 'text-neutral-400 dark:text-zinc-500' };

  const lastRel = formatRelativeTime(pulse.lastRunAt, locale);
  const lastOutcomeText = outcomeLabel(pulse.lastOutcome, pulse.lastOutcomeReason, t);
  const lastLine = pulse.inFlightForChat
    ? t('chatWindow.heartbeatRunning')
    : lastRel
      ? `${lastRel} · ${lastOutcomeText}`
      : lastOutcomeText;

  const nextLine = !enabled
    ? '—'
    : pulse.paused
      ? t('chatWindow.heartbeatPaused')
      : pulse.nextRunAt
        ? formatScheduledTime(pulse.nextRunAt, locale)
        : '—';

  const alertPreview =
    pulse.lastOutcome === 'alert' && !pulse.failure
      ? (pulse.lastOutcomeReason || chatStatus?.last_result || '').trim()
      : '';

  return (
    <div>
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center gap-2.5 px-2 py-1.5 text-left transition-colors hover:bg-neutral-200/60 dark:hover:bg-zinc-800"
      >
        <BoltIcon
          className={`h-4 w-4 shrink-0 ${
            pulse.inFlightForChat
              ? 'text-brutal-blue animate-pulse'
              : pulse.failure && enabled
                ? 'text-red-600 dark:text-red-400'
                : expanded
                  ? 'text-neutral-800 dark:text-zinc-100'
                  : 'text-neutral-500 dark:text-zinc-400'
          }`}
          aria-hidden="true"
        />
        <span
          className={`truncate text-xs ${
            expanded
              ? 'font-semibold text-neutral-900 dark:text-white'
              : 'text-neutral-800 dark:text-zinc-200'
          }`}
        >
          {t('sidebar.regentPanel.heartbeat')}
        </span>
        <span className={`ml-auto shrink-0 text-[11px] ${statusPill.cls}`}>{statusPill.label}</span>
        {expanded ? (
          <ChevronDownIcon className="h-3.5 w-3.5 shrink-0 text-neutral-400" aria-hidden="true" />
        ) : (
          <ChevronRightIcon className="h-3.5 w-3.5 shrink-0 text-neutral-400" aria-hidden="true" />
        )}
      </button>

      {expanded && (
        <div className="space-y-2.5 px-2 pb-1 pt-1.5 text-[11px]">
          {toggleError && (
            <div
              role="alert"
              className="border-l-2 border-red-600 bg-neutral-50 px-2 py-1 text-red-700 dark:bg-zinc-800/70 dark:text-red-400"
            >
              {toggleError}
            </div>
          )}

          {/* Auto check-in switch */}
          <div className="flex items-center justify-between gap-2">
            <span className="text-neutral-500 dark:text-zinc-400">
              {t('chatWindow.heartbeatAutoCheckIn')}
            </span>
            <BrutalOnOff
              size="sm"
              checked={enabled}
              disabled={toggling}
              aria-label={t('sidebar.regentPanel.heartbeat')}
              onChange={() => void toggle()}
            />
          </div>

          {/* Last / next check-in status */}
          <div className="space-y-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className="shrink-0 text-neutral-500 dark:text-zinc-400">
                {t('chatWindow.heartbeatLastLabel')}
              </span>
              <span
                className={`min-w-0 truncate text-right tabular-nums ${
                  pulse.failure && enabled
                    ? 'font-medium text-red-600 dark:text-red-400'
                    : 'text-neutral-800 dark:text-zinc-200'
                }`}
                title={lastLine}
              >
                {lastLine}
              </span>
            </div>
            <div className="flex items-baseline justify-between gap-2">
              <span className="shrink-0 text-neutral-500 dark:text-zinc-400">
                {t('chatWindow.heartbeatNextLabel')}
              </span>
              <span className="min-w-0 truncate text-right font-mono text-[10.5px] tabular-nums text-neutral-500 dark:text-zinc-400">
                {nextLine}
              </span>
            </div>
          </div>

          {pulse.failure && enabled && (
            <div
              role="alert"
              className="wrap-break-word border-l-2 border-red-600 bg-neutral-50 px-2 py-1 font-mono text-[10.5px] text-red-700 dark:bg-zinc-800/70 dark:text-red-400"
            >
              {pulse.failure}
            </div>
          )}

          {alertPreview && (
            <div
              className="line-clamp-2 border-l-2 border-neutral-300 bg-neutral-50 px-2 py-1 text-[10.5px] text-neutral-700 dark:border-zinc-600 dark:bg-zinc-800/70 dark:text-zinc-300"
              title={alertPreview}
            >
              {alertPreview}
            </div>
          )}

          {pulse.paused && (
            <div className="border-l-2 border-amber-500 bg-neutral-50 px-2 py-1 text-[10.5px] text-neutral-700 dark:bg-zinc-800/70 dark:text-zinc-300">
              {t('chatWindow.heartbeatPausedHint')}
            </div>
          )}

          {/* Compact single-row interval presets + inline custom minutes */}
          <div className={`space-y-1.5 ${enabled ? '' : 'pointer-events-none opacity-45'}`}>
            <div className="flex items-center justify-between text-[10px]">
              <span className="uppercase tracking-wide text-neutral-400 dark:text-zinc-500">
                {t('chatWindow.heartbeatInterval')}
              </span>
              {intervalSaved && (
                <span className="text-emerald-700 dark:text-emerald-400">
                  {t('chatWindow.heartbeatSaved')}
                </span>
              )}
            </div>
            <div className="flex items-center gap-1">
              {HEARTBEAT_INTERVAL_PRESETS.map((mins) => (
                <button
                  key={mins}
                  type="button"
                  onClick={() => void handleSetInterval(mins)}
                  className={`flex-1 whitespace-nowrap border px-1 py-0.5 font-mono text-[10px] transition-colors ${
                    intervalMinutes === mins
                      ? 'border-neutral-900 bg-neutral-900 font-semibold text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
                      : 'border-neutral-200 bg-white text-neutral-600 hover:border-neutral-400 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-500'
                  }`}
                >
                  {mins >= 60
                    ? t('chatWindow.heartbeatHours', { hours: mins / 60 })
                    : t('chatWindow.heartbeatMinutes', { minutes: mins })}
                </button>
              ))}
              <input
                type="number"
                min={1}
                value={intervalInput}
                title={t('chatWindow.heartbeatMinutesUnit')}
                aria-label={t('chatWindow.heartbeatMinutesUnit')}
                onChange={(e) => setIntervalInput(e.target.value)}
                onBlur={() => {
                  const parsed = parseInt(intervalInput, 10);
                  if (Number.isFinite(parsed) && parsed >= 1 && parsed !== intervalMinutes) {
                    void handleSetInterval(parsed);
                  } else {
                    setIntervalInput(String(intervalMinutes));
                  }
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    const parsed = parseInt(intervalInput, 10);
                    if (Number.isFinite(parsed) && parsed >= 1) {
                      void handleSetInterval(parsed);
                    }
                  }
                }}
                className="w-11 border border-neutral-200 bg-white px-1 py-0.5 text-center font-mono text-[10px] tabular-nums focus:border-neutral-500 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-white"
              />
            </div>
          </div>

          {/* Lightweight side-by-side actions: Check now + Instructions toggle */}
          <div className="space-y-1">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => void handleRunNow()}
                disabled={!enabled || triggering || pulse.inFlightForChat}
                className="flex-1 border border-neutral-300 bg-white px-2 py-1 text-center text-[11px] font-medium text-neutral-800 transition-colors hover:border-neutral-500 hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-40 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-zinc-500 dark:hover:bg-zinc-800"
              >
                {pulse.inFlightForChat || triggering
                  ? t('chatWindow.heartbeatRunning')
                  : pulse.failure
                    ? t('chatWindow.heartbeatRetryNow')
                    : t('chatWindow.heartbeatCheckNow')}
              </button>
              <button
                type="button"
                aria-expanded={mdOpen}
                onClick={() => setMdOpen((v) => !v)}
                className="inline-flex shrink-0 items-center gap-1 px-2 py-1 text-[11px] text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-neutral-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
              >
                <span>{t('chatWindow.heartbeatInstructions')}</span>
                {mdOpen ? (
                  <ChevronDownIcon className="h-3 w-3" aria-hidden="true" />
                ) : (
                  <ChevronRightIcon className="h-3 w-3" aria-hidden="true" />
                )}
              </button>
            </div>
            {feedback && (
              <div
                role={feedback.tone === 'warn' ? 'alert' : 'status'}
                className={`text-[10.5px] ${
                  feedback.tone === 'warn'
                    ? 'text-amber-700 dark:text-amber-400'
                    : feedback.tone === 'ok'
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-neutral-500 dark:text-zinc-400'
                }`}
              >
                {feedback.text}
              </div>
            )}
          </div>

          {/* Collapsible heartbeat.md checklist editor */}
          {mdOpen && (
            <div className="space-y-1.5">
              {mdLoading ? (
                <div className="py-1 text-neutral-400">{t('common.loading')}</div>
              ) : (
                <>
                  <textarea
                    value={mdDraft}
                    onChange={(e) => setMdDraft(e.target.value)}
                    rows={5}
                    placeholder={t('chatWindow.heartbeatInstructionsPlaceholder')}
                    className="w-full resize-y border border-neutral-300 bg-white px-1.5 py-1 font-mono text-[10.5px] leading-relaxed focus:border-neutral-600 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500"
                  />
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] text-emerald-700 dark:text-emerald-400">
                      {mdSaved ? t('chatWindow.heartbeatSaved') : ''}
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleSaveMd()}
                      disabled={mdSaving}
                      className="border border-neutral-900 bg-neutral-900 px-2 py-0.5 text-[10.5px] font-medium text-white transition-opacity hover:opacity-85 disabled:opacity-40 dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900"
                    >
                      {mdSaving ? t('common.saving') : t('common.save')}
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
