import React from 'react';
import type { Message } from '../../types/api';
import { useI18n } from '../../i18n';
import { MarkdownRenderer } from './MarkdownRenderer';
import { CompactionDivider } from './CompactionDivider';
import { messageDayLabel } from '../../lib/chatUtils';
import { compactionNoticeDetails } from '../../lib/compactionNotices';
import { NoteLine } from './NoteLine';
import { DisclosureChevron } from '../DisclosureChevron';
import { BrutalButton } from '../BrutalButton';
import {
  ArrowPathIcon,
  BellIcon,
  BoltIcon,
  ChatBubbleLeftRightIcon,
  ClockIcon,
  CommandLineIcon,
  FlagIcon,
  HeartIcon,
  InformationCircleIcon,
  PaperAirplaneIcon,
  UserGroupIcon,
} from '@heroicons/react/24/outline';
import {
  parseTrigger,
  type CommandResult,
  type ParsedTrigger,
  type TriggerEntry,
  type TriggerKind,
  type TriggerOutcome,
} from '../../lib/triggerRows';
import type { LinkedChat } from './chatToolLink';
import { useOpenChat } from './openChatContext';
import './CoreConnectionIndicator.css';

/**
 * Small, self-contained presentational rows used by the chat view: the drag-drop
 * overlay, the connecting indicator, and the two non-conversational message kinds
 * (system-triggered turns and notices). Extracted from ChatWindow so they can be
 * reused and unit-tested independently — none depend on ChatWindow state, only on
 * their props.
 */

export const DragOverlay: React.FC = () => {
  const { t } = useI18n();
  return (
    <div className="absolute inset-0 z-50 bg-neutral-900/10 dark:bg-black/30 backdrop-blur-[1px] border-2 border-dashed border-neutral-400 dark:border-zinc-500 flex items-center justify-center pointer-events-none">
      <div className="bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-700 shadow-lg px-8 py-6 flex flex-col items-center gap-3">
        <svg
          xmlns="http://www.w3.org/2000/svg"
          className="h-12 w-12 text-neutral-700 dark:text-neutral-200"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M15.172 7l-6.586 6.586a2 2 0 102.828 2.828l6.414-6.586a4 4 0 00-5.656-5.656l-6.415 6.585a6 6 0 108.486 8.486L20.5 13"
          />
        </svg>
        <span className="text-base font-bold text-neutral-900 dark:text-neutral-100 uppercase tracking-wide">
          {t('chatWindow.dragDropTitle')}
        </span>
        <span className="text-sm text-neutral-500 dark:text-neutral-400">
          {t('chatWindow.dragDropDesc')}
        </span>
      </div>
    </div>
  );
};

const KLOTSKI_VERTICES: ReadonlyArray<readonly [number, number, number]> = [
  [-1, -1, -1],
  [1, -1, -1],
  [1, 1, -1],
  [-1, 1, -1],
  [-1, -1, 1],
  [1, -1, 1],
  [1, 1, 1],
  [-1, 1, 1],
];

const KLOTSKI_NEIGHBORS: ReadonlyArray<readonly number[]> = KLOTSKI_VERTICES.map((c) =>
  KLOTSKI_VERTICES.reduce<number[]>((acc, o, j) => {
    if (Math.abs(c[0] - o[0]) + Math.abs(c[1] - o[1]) + Math.abs(c[2] - o[2]) === 2) {
      acc.push(j);
    }
    return acc;
  }, [])
);

export const ChatLoadFailed: React.FC<{ onRetry: () => void }> = ({ onRetry }) => {
  const { t } = useI18n();
  return (
    <div className="flex flex-col items-center gap-3 text-center">
      <p role="alert" className="text-sm text-neutral-600 dark:text-neutral-300">
        {t('chatWindow.chatLoadFailed')}
      </p>
      <BrutalButton size="sm" onClick={onRetry}>
        {t('chatWindow.chatLoadRetry')}
      </BrutalButton>
    </div>
  );
};

export const ChatLoadSlow: React.FC<{ onRetry: () => void }> = ({ onRetry }) => {
  const { t } = useI18n();
  return (
    <div className="flex flex-col items-center gap-3 text-center">
      <p className="text-sm text-neutral-600 dark:text-neutral-300">
        {t('chatWindow.chatLoadSlow')}
      </p>
      <BrutalButton size="sm" onClick={onRetry}>
        {t('chatWindow.chatLoadRetry')}
      </BrutalButton>
    </div>
  );
};

export const LoadingIndicator: React.FC = () => {
  const { t } = useI18n();
  const [slots, setSlots] = React.useState<number[]>(() => [0, 1, 2, 3, 4, 5, 7]);
  const emptyRef = React.useRef<{ current: number; prev: number }>({ current: 6, prev: -1 });

  React.useEffect(() => {
    const timer = window.setInterval(() => {
      if (
        document.documentElement.dataset.motion === 'reduced' ||
        window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
      ) {
        return;
      }
      const { current: emptySlot, prev: prevEmpty } = emptyRef.current;
      const candidates = KLOTSKI_NEIGHBORS[emptySlot].filter((n) => n !== prevEmpty);
      const pickedSlot = candidates[Math.floor(Math.random() * candidates.length)];
      emptyRef.current = { current: pickedSlot, prev: emptySlot };
      setSlots((prev) => prev.map((s) => (s === pickedSlot ? emptySlot : s)));
    }, 165);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="flex flex-col items-center justify-center gap-4 px-4 py-8" role="status">
      <div className="core-connection-scene" aria-hidden="true">
        <div className="core-connection-cluster">
          {slots.map((slotIndex, index) => {
            const [x, y, z] = KLOTSKI_VERTICES[slotIndex];
            const isAccent = index === 5;
            return (
              <div
                key={index}
                className={`core-connection-part${isAccent ? ' core-connection-part-accent' : ''}`}
                style={
                  {
                    '--x': x,
                    '--y': y,
                    '--z': z,
                  } as React.CSSProperties
                }
              >
                <div className="core-connection-cube">
                  {[
                    '',
                    'rotateY(180deg)',
                    'rotateY(90deg)',
                    'rotateY(-90deg)',
                    'rotateX(90deg)',
                    'rotateX(-90deg)',
                  ].map((rotation) => (
                    <div
                      key={rotation}
                      className="core-connection-face"
                      style={{ transform: `${rotation} translateZ(11px)` }}
                    />
                  ))}
                </div>
              </div>
            );
          })}
        </div>
        <div className="core-connection-shadow" />
      </div>
      <span className="text-xs font-medium tracking-wide text-neutral-500 dark:text-neutral-400">
        {t('chatWindow.connecting')}
      </span>
    </div>
  );
};

const TRIGGER_ICONS: Record<TriggerKind, React.ComponentType<React.SVGProps<SVGSVGElement>>> = {
  agent: ChatBubbleLeftRightIcon,
  scheduled: ClockIcon,
  heartbeat: HeartIcon,
  goal: FlagIcon,
  restart: ArrowPathIcon,
  command: CommandLineIcon,
  subagent: UserGroupIcon,
  subagentReply: UserGroupIcon,
  batch: BoltIcon,
  other: BoltIcon,
};

function triggerSourceLabel(
  trigger: ParsedTrigger,
  t: (key: string, params?: Record<string, string | number>) => string
): string {
  if (trigger.kind === 'heartbeat') return t('chatMessage.trigger.heartbeat');
  if (trigger.kind === 'batch')
    return t('chatMessage.trigger.batch', { count: trigger.count ?? 0 });
  if (trigger.kind === 'goal') return t('chatMessage.trigger.goal');
  if (trigger.kind === 'restart') return t('chatMessage.trigger.restart');
  return trigger.source || t('chatMessage.trigger.other');
}

// More hand-offs than this fold into a count.
const MAX_DISPATCH_LINES = 3;

function linkedTriggerChatId(trigger: ParsedTrigger): string | null {
  if (trigger.kind !== 'agent') return null;
  const ref = trigger.reference?.trim();
  if (!ref || ref === 'system' || ref.startsWith('peer:')) return null;
  return ref;
}

function hasTriggerDetails(entries: TriggerEntry[]): boolean {
  return entries.some((entry) => entry.trigger.body || entry.trigger.command);
}

function outcomeSummary(
  outcome: TriggerOutcome,
  t: (key: string, params?: Record<string, string>) => string
): string {
  const failed = outcome.status === 'failed';
  if (failed && outcome.exitCode) {
    return outcome.elapsed
      ? t('chatMessage.trigger.command.failedExitAfter', {
          code: outcome.exitCode,
          elapsed: outcome.elapsed,
        })
      : t('chatMessage.trigger.command.failedExit', { code: outcome.exitCode });
  }
  const key = failed ? 'failed' : 'completed';
  return outcome.elapsed
    ? t(`chatMessage.trigger.command.${key}After`, { elapsed: outcome.elapsed })
    : t(`chatMessage.trigger.command.${key}`);
}

function triggerSummary(
  trigger: ParsedTrigger,
  t: (key: string, params?: Record<string, string>) => string,
  includeDetail = false
): string | undefined {
  if (trigger.outcome) return outcomeSummary(trigger.outcome, t);
  if (trigger.notice) {
    if (!includeDetail && trigger.notice.status === 'finished') return undefined;
    const status = t(`chatMessage.trigger.session.${trigger.notice.status}`);
    return includeDetail && trigger.notice.detail ? `${status} · ${trigger.notice.detail}` : status;
  }
  return undefined;
}

function hasFailed(trigger: ParsedTrigger): boolean {
  return trigger.outcome?.status === 'failed' || trigger.notice?.status === 'failed';
}

const CommandResultDetails: React.FC<{ command: CommandResult; showSummary: boolean }> = ({
  command,
  showSummary,
}) => {
  const { t } = useI18n();
  return (
    <div className="min-w-0 space-y-1.5">
      {showSummary && (
        <div
          className={`text-[12px] ${command.status === 'failed' ? 'text-red-600 dark:text-red-400' : 'text-neutral-500 dark:text-neutral-400'}`}
        >
          {outcomeSummary(command, t)}
        </div>
      )}
      {command.error && (
        <div className="text-[12px] text-red-600 dark:text-red-400 break-words">
          {command.error}
        </div>
      )}
      <pre className="m-0 max-h-60 overflow-auto overscroll-contain whitespace-pre-wrap break-all rounded-xs bg-neutral-100 px-2 py-1.5 font-mono text-[11.5px] leading-[1.55] text-neutral-700 dark:bg-zinc-800 dark:text-neutral-200">
        {command.output || t('chatMessage.trigger.command.noOutput')}
      </pre>
    </div>
  );
};

function formatTriggerTime(timestamp: string | undefined, locale: string): string | null {
  if (!timestamp) return null;
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
}

const TriggerDetails: React.FC<{ entries: TriggerEntry[]; summaryShown?: boolean }> = ({
  entries,
  summaryShown = false,
}) => {
  const { t, locale } = useI18n();
  const showState = entries.length > 1;
  return (
    <div className="mt-1 max-h-80 space-y-3 overflow-x-hidden overflow-y-auto overscroll-contain">
      {entries.map((entry) => {
        const time = summaryShown && !showState ? null : formatTriggerTime(entry.timestamp, locale);
        return (
          <div key={entry.index} className="min-w-0">
            {(time || showState) && (
              <div className="mb-0.5 flex items-center gap-2 text-[11px] text-neutral-400 dark:text-neutral-500">
                {time && <time dateTime={entry.timestamp}>{time}</time>}
                {showState && <span>{t(`chatMessage.trigger.state.${entry.state}`)}</span>}
              </div>
            )}
            {entry.trigger.command ? (
              <CommandResultDetails
                command={entry.trigger.command}
                showSummary={!summaryShown || showState}
              />
            ) : (
              entry.trigger.body && (
                <div className="text-[12px] leading-relaxed text-neutral-600 dark:text-neutral-300">
                  <MarkdownRenderer content={entry.trigger.body} />
                </div>
              )
            )}
          </div>
        );
      })}
    </div>
  );
};

/** Splits a one-placeholder label, so the name in it can stand out from the verb. */
function labelParts(label: (subject: string) => string): [string, string] {
  const [before, after = ''] = label('\u0000').split('\u0000');
  return [before, after];
}

interface EventLineProps {
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  /** The line's wording around its subject, such as "Sent to {name}". */
  label: (subject: string) => string;
  subject: string;
  subjectTitle?: string;
  /** Says what kind of event this is, for a pointer or a screen reader. */
  kind?: string;
  preview?: string;
  failed?: boolean;
  count?: number;
  timestamp?: string;
  /** Keep the full row clickable, including the space after the disclosure. */
  fullWidth?: boolean;
  /** Opens the chat the subject names. */
  onOpen?: () => void;
  /** Shown under the line once it is unfolded. */
  details?: React.ReactNode;
  alwaysShowChevron?: boolean;
}

const LINE_BUTTON_CLASS =
  'rounded-xs text-left focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue';

/**
 * One line for anything that happened around a reply: work handed out, a
 * message that came in, a wake-up, a background result. They share one size,
 * icon slot and left edge, so a run of them reads as a quiet log. The name
 * opens its chat; the rest of the line unfolds the details.
 */
export const EventLine: React.FC<EventLineProps> = ({
  icon: Icon,
  label,
  subject,
  subjectTitle,
  kind,
  preview,
  failed = false,
  count = 1,
  timestamp,
  fullWidth = false,
  onOpen,
  details,
  alwaysShowChevron = false,
}) => {
  const { t, locale } = useI18n();
  const [expanded, setExpanded] = React.useState(false);
  const [before, after] = labelParts(label);
  const time = formatTriggerTime(timestamp, locale);
  const day = messageDayLabel(timestamp, locale, {
    today: '',
    yesterday: t('chatMessage.yesterday'),
  })?.label;
  const toggle = (): void => setExpanded((value) => !value);

  const name = (
    <>
      {before}
      <span
        title={subjectTitle}
        className={`font-medium text-neutral-700 dark:text-zinc-200 ${onOpen ? 'group-hover/name:underline' : ''}`}
      >
        {subject}
      </span>
      {after}
    </>
  );
  const rest = (
    <>
      {preview && (
        <span
          className={`min-w-0 shrink-[4] truncate ${failed ? 'text-red-600 dark:text-red-400' : ''}`}
        >
          {preview}
        </span>
      )}
      {count > 1 && (
        <span className="shrink-0 tabular-nums">{t('chatMessage.trigger.count', { count })}</span>
      )}
      {time && (
        <time dateTime={timestamp} className="shrink-0 text-[11px] tabular-nums">
          {day ? `${day} ${time}` : time}
        </time>
      )}
      {details && (
        <DisclosureChevron
          expanded={expanded}
          className={`h-3 w-3 transition-[opacity,transform,rotate] ${alwaysShowChevron ? '' : 'trigger-chevron'}`}
        />
      )}
    </>
  );
  const nameClass = preview ? 'max-w-[50%] shrink-0 truncate' : 'min-w-0 truncate';
  // A long preview gives way before the name does.
  const restClass = `flex items-center gap-2 ${fullWidth && !preview ? 'shrink-0' : 'shrink-[4]'} ${onOpen && details ? 'min-w-6' : 'min-w-0'} ${fullWidth ? 'grow' : ''}`;

  return (
    <>
      <div
        title={kind}
        className="chat-event-line flex min-h-6 max-w-full min-w-0 items-center gap-2 text-[12px] leading-5 text-neutral-500 dark:text-zinc-400"
      >
        <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {onOpen ? (
          <>
            <button
              type="button"
              className={`group/name ${LINE_BUTTON_CLASS} ${nameClass}`}
              onClick={onOpen}
              title={`${t('toolCallBlock.openChat')} · ${subject}`}
            >
              {name}
            </button>
            {details ? (
              <button
                type="button"
                className={`${LINE_BUTTON_CLASS} ${restClass} min-h-6 pr-1 hover:text-neutral-800 dark:hover:text-zinc-100`}
                onClick={toggle}
                aria-expanded={expanded}
                aria-label={kind}
              >
                {rest}
              </button>
            ) : (
              <span className={restClass}>{rest}</span>
            )}
          </>
        ) : details ? (
          <button
            type="button"
            className={`${LINE_BUTTON_CLASS} flex min-w-0 items-center gap-2 pr-1 hover:text-neutral-800 dark:hover:text-zinc-100 ${fullWidth ? 'flex-1' : ''}`}
            onClick={toggle}
            aria-expanded={expanded}
          >
            <span className={nameClass}>{name}</span>
            {rest}
          </button>
        ) : (
          <>
            <span className={nameClass}>{name}</span>
            <span className={restClass}>{rest}</span>
          </>
        )}
      </div>
      {details && expanded && <div className="pb-1 pl-[22px]">{details}</div>}
    </>
  );
};

/** The wording for what woke the agent; a reply says which message it answers. */
function triggerLabel(
  trigger: ParsedTrigger,
  answered: boolean,
  t: (key: string, params?: Record<string, string>) => string
): (subject: string) => string {
  switch (trigger.kind) {
    case 'agent':
      return (source) => t(`chatMessage.trigger.${answered ? 'repliesTo' : 'from'}`, { source });
    case 'subagentReply':
      return (source) => t('chatMessage.trigger.subagentReply', { source });
    case 'heartbeat':
    case 'scheduled':
      return (source) => t('chatMessage.trigger.wokenBy', { source });
    default:
      return (source) => source;
  }
}

function useOpenTriggerChat(trigger: ParsedTrigger | undefined): (() => void) | undefined {
  const openChat = useOpenChat();
  const chatId = trigger && linkedTriggerChatId(trigger);
  return openChat && chatId ? () => void openChat(chatId) : undefined;
}

/**
 * What started an agent turn without the user: another chat's message, a
 * scheduled task, goal mode or a background result. Repeats that got no reply
 * arrive here merged as one row.
 */
export const TriggerRow: React.FC<{
  entries: TriggerEntry[];
  className?: string;
  stacked?: boolean;
}> = ({ entries, className = '', stacked }) => {
  const { t } = useI18n();
  const last = entries[entries.length - 1];
  const onOpen = useOpenTriggerChat(last?.trigger);
  if (!last) return null;

  const { trigger } = last;
  return (
    <div className={`w-full max-w-3xl ${className}`}>
      <EventLine
        icon={TRIGGER_ICONS[trigger.kind]}
        // In a list of messages the icon says it; "From" on every line is noise.
        label={
          stacked && trigger.kind === 'agent' ? (source) => source : triggerLabel(trigger, false, t)
        }
        subject={triggerSourceLabel(trigger, t)}
        subjectTitle={trigger.reference}
        kind={t(`chatMessage.trigger.kind.${trigger.kind}`)}
        preview={triggerSummary(trigger, t)}
        failed={hasFailed(trigger)}
        count={entries.length}
        timestamp={last.timestamp}
        fullWidth
        onOpen={onOpen}
        details={
          hasTriggerDetails(entries) ? <TriggerDetails entries={entries} summaryShown /> : undefined
        }
      />
    </div>
  );
};

/** Consecutive standalone events share one disclosure, with attention states still visible. */
export const TriggerBlock: React.FC<{
  runs: TriggerEntry[][];
  /** The `data-message-index` a run is jumped to by. */
  rowIndex: (index: number) => number;
}> = ({ runs, rowIndex }) => {
  const { t, locale } = useI18n();
  const [expanded, setExpanded] = React.useState(false);
  const folded = runs.length > 1 && !expanded;
  const alerts = new Map<string, number>();
  const latest = runs.at(-1)?.at(-1)?.timestamp;
  if (folded) {
    for (const run of runs) {
      const trigger = run.at(-1)?.trigger;
      if (!trigger) continue;
      const status = hasFailed(trigger) ? 'failed' : trigger.notice?.status;
      if (status && status !== 'finished') alerts.set(status, (alerts.get(status) ?? 0) + 1);
    }
  }
  return (
    <div className="relative w-full max-w-3xl space-y-1">
      {runs.length > 1 && (
        <button
          type="button"
          className={`${LINE_BUTTON_CLASS} flex min-h-6 w-full items-center gap-2 pr-1 text-[12px] text-neutral-500 hover:text-neutral-800 dark:text-zinc-400 dark:hover:text-zinc-100`}
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
        >
          <BellIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2">
            {t('chatMessage.trigger.events', { count: runs.length })}
            {[...alerts].map(([status, count]) => (
              <span
                key={status}
                className={status === 'failed' ? 'text-red-600 dark:text-red-400' : ''}
              >
                {t('chatMessage.trigger.statusCount', {
                  count,
                  status: t(`chatMessage.trigger.session.${status}`),
                })}
              </span>
            ))}
            {folded && latest && (
              <time dateTime={latest} className="text-[11px] tabular-nums">
                {formatTriggerTime(latest, locale)}
              </time>
            )}
          </span>
          <DisclosureChevron expanded={expanded} className="h-3 w-3 transition-transform" />
        </button>
      )}
      {runs.map((run) => {
        const index = run[run.length - 1].index;
        // Keep minimap jumps anchored to the group while its rows are unmounted.
        if (folded)
          return (
            <span key={index} className="absolute top-0" data-message-index={rowIndex(index)} />
          );
        return (
          <div key={index} data-message-index={rowIndex(index)}>
            <TriggerRow entries={run} stacked={runs.length > 1} />
          </div>
        );
      })}
    </div>
  );
};

/** The trigger a reply answers, shown as one line at the top of that reply. */
export const TriggerReference: React.FC<{ entries: TriggerEntry[]; className?: string }> = ({
  entries,
  className = '',
}) => {
  const { t } = useI18n();
  const last = entries[entries.length - 1];
  const onOpen = useOpenTriggerChat(last?.trigger);
  if (!last) return null;

  const { trigger } = last;
  return (
    <div className={`chat-trigger-reference w-full max-w-3xl ${className}`}>
      <EventLine
        icon={TRIGGER_ICONS[trigger.kind]}
        label={triggerLabel(trigger, true, t)}
        subject={triggerSourceLabel(trigger, t)}
        subjectTitle={trigger.reference}
        kind={t(`chatMessage.trigger.kind.${trigger.kind}`)}
        preview={triggerSummary(trigger, t, true)}
        failed={hasFailed(trigger)}
        count={entries.length}
        onOpen={onOpen}
        details={hasTriggerDetails(entries) ? <TriggerDetails entries={entries} /> : undefined}
      />
    </div>
  );
};

/** The sessions a Regent reply handed work to, one line each, under the bubble. */
export const DispatchReference: React.FC<{ chats: LinkedChat[] }> = ({ chats }) => {
  const { t } = useI18n();
  const openChat = useOpenChat();
  if (!openChat || chats.length === 0) return null;

  const line = (chat: LinkedChat): React.ReactElement => (
    <EventLine
      key={chat.id}
      icon={PaperAirplaneIcon}
      label={(target) => t('chatMessage.dispatch.sentTo', { target })}
      subject={chat.title ?? chat.id}
      onOpen={() => void openChat(chat.id)}
    />
  );
  return (
    <div className="chat-dispatch-reference w-full max-w-3xl">
      {chats.length <= MAX_DISPATCH_LINES ? (
        chats.map(line)
      ) : (
        <EventLine
          icon={PaperAirplaneIcon}
          label={() => t('chatMessage.dispatch.sentToMany', { count: chats.length })}
          subject=""
          alwaysShowChevron
          details={<div className="max-h-60 overflow-y-auto">{chats.map(line)}</div>}
        />
      )}
    </div>
  );
};

/** A single trigger row, for a trigger that arrives in the middle of a turn. */
export const SystemTriggeredMessage: React.FC<{ message: Message; className?: string }> = ({
  message,
  className,
}) => {
  const trigger = parseTrigger(message.content);
  if (!trigger.source && !trigger.body && trigger.kind === 'other') return null;
  return (
    <TriggerRow
      entries={[{ index: 0, trigger, timestamp: message.timestamp, state: 'replied' }]}
      className={className}
    />
  );
};

export const NoticeMessage: React.FC<{ message: Message; resolved?: boolean }> = ({
  message,
  resolved = false,
}) => {
  const { t, locale } = useI18n();
  const content = message.content?.trim() ?? '';
  if (!content) {
    return null;
  }
  const compaction = compactionNoticeDetails(message);
  if (compaction) {
    return <CompactionDivider message={message} details={compaction} resolved={resolved} />;
  }
  const time = formatTriggerTime(message.timestamp, locale);

  return (
    <NoteLine
      icon={InformationCircleIcon}
      className="max-w-3xl"
      aside={
        time && (
          <time
            dateTime={message.timestamp}
            title={message.timestamp && new Date(message.timestamp).toLocaleString(locale)}
            className="shrink-0 text-[11px] tabular-nums"
          >
            {time}
          </time>
        )
      }
    >
      <span className="sr-only">{t('chatMessage.notice')}</span>
      <div className="[&_.prose]:text-[12px] [&_.prose]:leading-5 [&_.prose>:first-child]:mt-0! [&_.prose>:last-child]:mb-0!">
        <MarkdownRenderer content={content} />
      </div>
    </NoteLine>
  );
};
