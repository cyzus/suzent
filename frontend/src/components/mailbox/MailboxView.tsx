import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowPathIcon,
  BellIcon,
  ChatBubbleLeftRightIcon,
  ChevronRightIcon,
  ClipboardDocumentIcon,
  CodeBracketIcon,
  ComputerDesktopIcon,
  EnvelopeIcon,
  QueueListIcon,
  ArrowTopRightOnSquareIcon,
  CheckIcon,
  ClockIcon,
  Cog6ToothIcon,
  HeartIcon,
  InboxStackIcon,
  KeyIcon,
  LinkIcon,
  PlayIcon,
  TrashIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { openUrl } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import {
  deleteMailboxItem,
  deleteMailboxRule,
  disableHeartbeat,
  fetchCronJobs,
  fetchHeartbeatStatus,
  fetchMailboxItem,
  fetchMailboxItems,
  MAILBOX_UNREAD_EVENT,
  markMailboxRead,
  markMailboxUnread,
  rotateMailboxEndpoint,
  fetchMailboxRules,
  routeMailboxItem,
  triggerCronJob,
  triggerHeartbeat,
  updateCronJob,
  updateMailboxRule,
  webhookUrl,
  type CronJob,
  type HeartbeatStatus,
  type MailboxItem,
  type MailboxCadence,
  type MailboxRule,
  type MailboxDestination,
  type WebhookUrls,
} from '../../lib/api';
import {
  categoryQueryParams,
  groupMailboxItems,
  mergeMailboxItems,
  type InboxCategory,
} from '../../lib/mailboxThreads';
import { inspectMailboxPayload, type BadgeTone } from '../../lib/mailboxPayload';
import { FOCAL_CHAT_ID } from '../../lib/focalAgent';
import { formatRelativeTime } from '../../lib/chatUtils';
import { getScheduledTaskChat } from '../../lib/scheduledTaskChat';
import { BrutalIconButton } from '../BrutalButton';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { BrutalSelect } from '../BrutalSelect';
import { RefreshButton } from '../RefreshButton';
import { CountBadge, UnreadDot } from '../CountBadge';

interface RuleInstructionsProps {
  value: string | null;
  onSave: (value: string) => Promise<void>;
}

/** A rule's instructions: shown inline, edited in place, saved explicitly. */
function RuleInstructions({ value, onSave }: RuleInstructionsProps): React.ReactElement {
  const { t } = useI18n();
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const save = async () => {
    if (draft === null) return;
    setSaving(true);
    try {
      await onSave(draft.trim());
      setDraft(null);
    } finally {
      setSaving(false);
    }
  };

  if (draft !== null) {
    return (
      <div className="mt-2 space-y-1.5">
        <textarea
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (isImeComposing(e)) return;
            if (e.key === 'Escape') {
              e.preventDefault();
              setDraft(null);
            } else if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
              e.preventDefault();
              void save();
            }
          }}
          placeholder={t('mailboxRules.instructionsPlaceholder')}
          aria-label={t('mailboxRules.instructions')}
          rows={3}
          className="w-full border border-neutral-300 bg-white p-2 text-xs leading-relaxed focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:focus:border-zinc-400"
        />
        <div className="flex items-center justify-between gap-2">
          <span className="font-mono text-[10px] text-neutral-400">
            {t('mailboxRules.instructionsHint')}
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setDraft(null)}
              className="h-7 px-2.5 font-mono text-[11px] text-neutral-600 hover:text-brutal-black dark:text-neutral-300 dark:hover:text-white"
            >
              {t('mailboxRules.cancel')}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => void save()}
              className="h-7 border border-neutral-900 bg-neutral-900 px-3 font-sans text-xs font-semibold text-white hover:bg-neutral-800 disabled:opacity-50 dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900"
            >
              {t('mailboxRules.save')}
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (value) {
    return (
      <button
        type="button"
        onClick={() => setDraft(value)}
        title={t('mailboxRules.editInstructions')}
        className="mt-1.5 block w-full border-l-2 border-brutal-yellow py-0.5 pl-2 text-left text-xs leading-relaxed text-neutral-600 hover:text-brutal-black dark:text-neutral-300 dark:hover:text-white"
      >
        <span className="font-mono text-[10px] uppercase tracking-wide text-neutral-400">
          {t('mailboxRules.instructions')}
        </span>{' '}
        <span className="line-clamp-2 whitespace-pre-wrap">{value}</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={() => setDraft('')}
      className="mt-1 font-mono text-[10px] text-neutral-400 hover:text-brutal-black dark:hover:text-white"
    >
      {t('mailboxRules.addInstructions')}
    </button>
  );
}

// GitHub's mark, from Octicons (MIT).
const GITHUB_MARK =
  'M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 3.58-8 8-8Z';

/** What sent an inbox thread: a known mark, an icon, or the source's initials. */
function SourceMark({ item, muted }: { item: MailboxItem; muted: boolean }) {
  const KindIcon =
    item.source_kind === 'schedule'
      ? ClockIcon
      : item.source_kind === 'agent_inbox'
        ? ChatBubbleLeftRightIcon
        : item.source_kind === 'peer'
          ? ComputerDesktopIcon
          : item.source_kind === 'email'
            ? EnvelopeIcon
            : null;
  return (
    <span
      aria-hidden="true"
      className={`flex h-8 w-8 shrink-0 items-center justify-center ${
        muted ? 'text-neutral-300 dark:text-zinc-600' : 'text-neutral-600 dark:text-neutral-300'
      }`}
    >
      {KindIcon ? (
        <KindIcon className="h-4 w-4 stroke-[1.75]" />
      ) : item.source_name === 'github' ? (
        <svg viewBox="0 0 16 16" className="h-4 w-4" fill="currentColor">
          <path d={GITHUB_MARK} />
        </svg>
      ) : (
        <span className="font-brutal text-[11px] uppercase leading-none tracking-tight">
          {(item.source_name || '?').replace(/[^a-z0-9]/gi, '').slice(0, 2) || '?'}
        </span>
      )}
    </span>
  );
}

interface StatusPillProps {
  status: MailboxItem['route_status'];
  isUnrouted: boolean;
  targetLabel: string;
  unread?: boolean;
  unreadLabel?: string;
  onOpen?: () => void;
}

const PILL = 'flex h-7 w-full items-center gap-1.5 px-2 font-mono text-[11px]';

/** Where an inbox thread went, styled by what happened to it. */
export function StatusPill({
  status,
  isUnrouted,
  targetLabel,
  unread = false,
  unreadLabel,
  onOpen,
}: StatusPillProps) {
  const { t } = useI18n();
  if (status === 'error') {
    return (
      <span className={`${PILL} border border-brutal-red text-brutal-red`}>
        <span className="h-1.5 w-1.5 shrink-0 bg-brutal-red" />
        <span className="truncate">{t('mailboxView.status.error')}</span>
        {unread && <UnreadDot className="ml-auto" aria-label={unreadLabel} />}
      </span>
    );
  }
  if (status === 'queued') {
    return (
      <span
        className={`${PILL} border border-amber-400 bg-amber-50 text-amber-800 dark:border-amber-500/60 dark:bg-amber-500/10 dark:text-amber-200`}
      >
        <QueueListIcon className="h-3 w-3 shrink-0 stroke-2" />
        <span className="truncate">{t('mailboxRules.queued')}</span>
        {unread && <UnreadDot className="ml-auto" aria-label={unreadLabel} />}
      </span>
    );
  }
  if (status === 'notified') {
    return (
      <span
        className={`${PILL} border ${
          unread
            ? 'border-neutral-300 bg-neutral-100 font-semibold text-brutal-black dark:border-zinc-500 dark:bg-zinc-800 dark:text-white'
            : 'border-neutral-300 bg-white text-neutral-500 dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-400'
        }`}
      >
        <BellIcon className="h-3 w-3 shrink-0 stroke-2" />
        <span className="truncate">{t('mailboxRules.notified')}</span>
        {unread && <UnreadDot className="ml-auto" aria-label={unreadLabel} />}
      </span>
    );
  }
  if (isUnrouted || !onOpen) {
    return (
      <span
        className={`${PILL} border border-dashed border-neutral-300 text-neutral-400 dark:border-zinc-600 dark:text-zinc-500`}
      >
        <span className="truncate">{t('mailboxView.status.unrouted')}</span>
        {unread && <UnreadDot className="ml-auto" aria-label={unreadLabel} />}
      </span>
    );
  }
  return (
    <button
      type="button"
      onClick={onOpen}
      title={targetLabel}
      className={`${PILL} border border-neutral-300 bg-white text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-300`}
    >
      <span
        className={`h-1.5 w-1.5 shrink-0 ${
          targetLabel === 'Regent'
            ? 'bg-neutral-900 dark:bg-neutral-100'
            : 'bg-neutral-400 dark:bg-zinc-500'
        }`}
      />
      <span className="truncate">{targetLabel}</span>
      {unread && <UnreadDot className="ml-auto" aria-label={unreadLabel} />}
      <ArrowTopRightOnSquareIcon
        className={`${unread ? '' : 'ml-auto'} h-3 w-3 shrink-0 text-neutral-400`}
      />
    </button>
  );
}

const COMPACT_SELECT =
  'h-7! gap-1! px-2! py-0! text-[11px]! font-medium! font-mono border border-neutral-300 bg-white hover:border-neutral-400! hover:bg-neutral-50! dark:border-zinc-600 dark:bg-zinc-900 dark:hover:border-zinc-500! [&>svg]:h-3! [&>svg]:w-3! [&>svg]:shrink-0 [&>svg]:text-neutral-400';

export type MailboxTabId = 'inbox' | 'rules' | 'schedules';
export type { InboxCategory };
type HeartbeatSessionItem = NonNullable<HeartbeatStatus['active_sessions']>[number];

export interface MailboxFocusRequest {
  seq: number;
  filter?: InboxCategory;
  itemId?: number;
}

const PAGE_LIMIT = 150;

function buildMailboxThreads(list: MailboxItem[]): MailboxThread[] {
  const map = groupMailboxItems(list);
  const result: MailboxThread[] = [];
  for (const [key, group] of map.entries()) {
    const latest = group[0];
    const isAgent = latest.source_kind === 'agent_inbox';
    const isUnrouted = latest.route_status === 'unrouted';

    let fromLabel =
      latest.presentation?.context || latest.presentation?.source || latest.source_name;
    let primaryChatId = latest.target_chat_id;
    const targetLabel = shortParticipantLabel(latest.target_label || 'Regent');

    if (isAgent) {
      const senders = new Set(group.map((g) => shortParticipantLabel(g.source_name)));
      const receivers = new Set(
        group.map((g) => shortParticipantLabel(g.target_label || 'Regent'))
      );
      const allParticipants = Array.from(new Set([...senders, ...receivers]));
      if (allParticipants.length === 2 && senders.size > 1) {
        const other = allParticipants.find((p) => p !== 'Regent') || allParticipants[1];
        fromLabel = `Regent ⇄ ${other}`;
      } else {
        fromLabel = shortParticipantLabel(latest.source_name);
      }
      const nonRegentChatId = group
        .map((g) =>
          g.target_chat_id !== FOCAL_CHAT_ID
            ? g.target_chat_id
            : g.headers?.from &&
                g.headers.from !== FOCAL_CHAT_ID &&
                !g.headers.from.startsWith('system')
              ? g.headers.from
              : null
        )
        .find(Boolean);
      primaryChatId = nonRegentChatId || latest.target_chat_id;
    }

    result.push({
      key,
      category: isAgent ? 'agent' : 'external',
      isUnrouted,
      fromLabel,
      latest,
      items: group,
      primaryChatId,
      targetLabel,
      isNotification: group.some((g) => g.route_status === 'notified'),
      unreadIds: group.filter((g) => g.route_status === 'notified' && !g.read_at).map((g) => g.id),
    });
  }
  return result;
}

interface MailboxThread {
  key: string;
  category: 'external' | 'agent';
  isUnrouted: boolean;
  fromLabel: string;
  latest: MailboxItem;
  items: MailboxItem[];
  primaryChatId: string | null;
  targetLabel: string;
  isNotification: boolean;
  unreadIds: number[];
}

function plainPreview(text?: string | null): string {
  return (text || '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/\[Agent message from [^\]]+\]/g, '')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/\*\*([^*]*)\*\*/g, '$1')
    .replace(/\*([^*]*)\*/g, '$1')
    .replace(/^#+\s*/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function shortParticipantLabel(label: string): string {
  if (label.startsWith('sub_')) return 'subagent';
  if (label.includes(' · ')) {
    return label.split(' · ')[0].trim();
  }
  return label;
}

function compactRelativeTime(iso: string | null | undefined, locale: string): string {
  if (!iso) return '';
  return formatRelativeTime(iso, locale)
    .replace(/\s+ago$/i, '')
    .replace(/^just now$/i, 'now');
}

interface MailboxViewProps {
  onOpenChat: (chatId: string) => void;
  onOpenSettings?: () => void;
  initialTab?: MailboxTabId;
  focusRequest?: MailboxFocusRequest | null;
}

const BADGE_TONE_CLASSES: Record<BadgeTone, string> = {
  success:
    'border-emerald-500/70 bg-emerald-50 text-emerald-800 dark:border-emerald-500/50 dark:bg-emerald-500/15 dark:text-emerald-200',
  danger:
    'border-brutal-red/80 bg-rose-50 text-brutal-red dark:border-rose-500/60 dark:bg-rose-500/15 dark:text-rose-200',
  warning:
    'border-amber-400 bg-amber-50 text-amber-800 dark:border-amber-500/60 dark:bg-amber-500/15 dark:text-amber-200',
  info: 'border-sky-400 bg-sky-50 text-sky-800 dark:border-sky-500/60 dark:bg-sky-500/15 dark:text-sky-200',
  neutral:
    'border-neutral-300 bg-neutral-100 text-neutral-700 dark:border-zinc-600 dark:bg-zinc-800 dark:text-neutral-200',
};

const BODY_PREVIEW_LIMIT = 560;

/** An event's structured summary card + optional raw payload inspector. */
function MailboxPayload({ item }: { item: MailboxItem }): React.ReactElement | null {
  const { t } = useI18n();
  const [full, setFull] = useState<string | null>(null);
  const [loadingFull, setLoadingFull] = useState(false);
  const [showRaw, setShowRaw] = useState(false);
  const [bodyExpanded, setBodyExpanded] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!item.payload_truncated) return;
    let alive = true;
    setLoadingFull(true);
    void fetchMailboxItem(item.id)
      .then((loaded) => {
        if (alive) setFull(loaded.payload);
      })
      .catch(() => undefined)
      .finally(() => {
        if (alive) setLoadingFull(false);
      });
    return () => {
      alive = false;
    };
  }, [item.id, item.payload_truncated]);

  const parsed = useMemo(() => inspectMailboxPayload(item, full), [item, full]);
  const hasRawToggle =
    Boolean(parsed.rawBody) &&
    (parsed.isJson || parsed.headers.length > 0) &&
    parsed.hasStructuredSummary;
  const displayingRaw = showRaw || (!parsed.hasStructuredSummary && Boolean(parsed.rawBody));

  const eventChip =
    item.event_type && item.event_type !== 'event' && item.event_type !== 'message'
      ? item.event_type
      : null;

  const handleCopy = async () => {
    const text = parsed.rawBody || item.summary;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Best-effort clipboard copy
    }
  };

  const bodyText = parsed.bodyText;
  const isLongBody = Boolean(
    bodyText && (bodyText.length > BODY_PREVIEW_LIMIT || bodyText.split('\n').length > 8)
  );
  const visibleBody =
    bodyText && isLongBody && !bodyExpanded
      ? `${bodyText.split('\n').slice(0, 8).join('\n').slice(0, BODY_PREVIEW_LIMIT).trimEnd()}…`
      : bodyText;

  return (
    <div className="space-y-2">
      {(eventChip || item.reason || parsed.externalUrl || hasRawToggle) && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2 font-mono text-[11px]">
            {eventChip && (
              <span className="shrink-0 border border-neutral-300 bg-white px-1.5 py-0.5 text-[10px] text-neutral-600 dark:border-zinc-600 dark:bg-zinc-800 dark:text-neutral-300">
                {eventChip}
              </span>
            )}
            {item.reason && (
              <span
                className={`min-w-0 wrap-break-word ${
                  item.route_status === 'error'
                    ? 'text-brutal-red'
                    : 'text-neutral-500 dark:text-neutral-400'
                }`}
              >
                {item.reason}
              </span>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-1.5 font-mono text-[11px]">
            {parsed.externalUrl && (
              <button
                type="button"
                onClick={() => void openUrl(parsed.externalUrl!)}
                className="inline-flex h-6 items-center gap-1 border border-neutral-300 bg-white px-2 text-[11px] font-medium text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-300"
              >
                {parsed.isGithub
                  ? t('mailboxView.payload.openOnGithub')
                  : t('mailboxView.payload.openExternal')}
                <ArrowTopRightOnSquareIcon className="h-3 w-3 shrink-0" />
              </button>
            )}
            {hasRawToggle && (
              <button
                type="button"
                aria-pressed={showRaw}
                onClick={() => setShowRaw((prev) => !prev)}
                className={`inline-flex h-6 items-center gap-1 border px-2 text-[11px] transition-colors ${
                  showRaw
                    ? 'border-brutal-black bg-brutal-black text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
                    : 'border-neutral-300 bg-white text-neutral-600 hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-300 dark:hover:border-zinc-300'
                }`}
              >
                <CodeBracketIcon className="h-3 w-3 shrink-0" />
                {showRaw
                  ? t('mailboxView.payload.structuredView')
                  : t('mailboxView.payload.rawPayload')}
              </button>
            )}
          </div>
        </div>
      )}

      {!displayingRaw && parsed.hasStructuredSummary && (
        <div className="space-y-2.5 border border-neutral-200 bg-white p-3 dark:border-zinc-700 dark:bg-zinc-900">
          {parsed.badges.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {parsed.badges.map((badge, idx) => (
                <span
                  key={`${badge.label}-${idx}`}
                  className={`inline-flex items-center border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                    badge.mono ? 'font-mono normal-case' : 'font-mono'
                  } ${BADGE_TONE_CLASSES[badge.tone ?? 'neutral']}`}
                >
                  {badge.label}
                </span>
              ))}
            </div>
          )}

          {parsed.facts.length > 0 && (
            <dl className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
              {parsed.facts.map((fact, idx) => (
                <div
                  key={`${fact.label}-${idx}`}
                  className="flex min-w-0 items-baseline gap-2 text-xs"
                >
                  <dt className="shrink-0 font-mono text-[10px] uppercase tracking-wide text-neutral-400 dark:text-neutral-500">
                    {fact.rawLabel ? fact.label : t(`mailboxView.payload.fields.${fact.label}`)}
                  </dt>
                  <dd
                    className={`min-w-0 truncate text-neutral-800 dark:text-neutral-100 ${
                      fact.mono ? 'font-mono text-[11px]' : 'text-xs'
                    }`}
                    title={fact.value}
                  >
                    {fact.value}
                  </dd>
                </div>
              ))}
            </dl>
          )}

          {parsed.commits.length > 0 && (
            <div className="space-y-1 border-t border-dashed border-neutral-200 pt-2 dark:border-zinc-800">
              {parsed.commits.map((commit, idx) => (
                <div
                  key={`${commit.sha}-${idx}`}
                  className="flex min-w-0 items-baseline gap-2 text-xs"
                >
                  {commit.sha && (
                    <span className="shrink-0 border border-neutral-200 bg-neutral-50 px-1 font-mono text-[10px] text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-300">
                      {commit.sha}
                    </span>
                  )}
                  <span className="min-w-0 flex-1 truncate text-neutral-800 dark:text-neutral-200">
                    {commit.message}
                  </span>
                  {commit.author && (
                    <span className="shrink-0 font-mono text-[10px] text-neutral-400">
                      @{commit.author}
                    </span>
                  )}
                </div>
              ))}
              {parsed.moreCommitsCount > 0 && (
                <p className="font-mono text-[10px] text-neutral-400">
                  {t('mailboxView.payload.moreCommits', {
                    count: String(parsed.moreCommitsCount),
                  })}
                </p>
              )}
            </div>
          )}

          {visibleBody && (
            <div
              className={
                parsed.badges.length > 0 || parsed.facts.length > 0 || parsed.commits.length > 0
                  ? 'border-t border-dashed border-neutral-200 pt-2 dark:border-zinc-800'
                  : ''
              }
            >
              <p className="whitespace-pre-wrap wrap-break-word text-xs leading-relaxed text-neutral-700 dark:text-neutral-200">
                {visibleBody}
              </p>
              {isLongBody && (
                <button
                  type="button"
                  onClick={() => setBodyExpanded((prev) => !prev)}
                  className="mt-1 font-mono text-[10px] font-semibold text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
                >
                  {bodyExpanded
                    ? t('mailboxView.payload.collapseBody')
                    : t('mailboxView.payload.expandBody')}
                </button>
              )}
            </div>
          )}

          {loadingFull && !full && (
            <p className="font-mono text-[10px] text-neutral-400">
              {t('mailboxView.payload.loadingFull')}
            </p>
          )}
        </div>
      )}

      {displayingRaw && (
        <div className="border border-neutral-300 bg-neutral-950 text-neutral-100 dark:border-zinc-700">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-800 bg-neutral-900 px-2.5 py-1.5 font-mono text-[10px] text-neutral-400">
            <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
              {parsed.headers.length > 0 ? (
                parsed.headers.map((h) => (
                  <span key={h.key} className="truncate">
                    <span className="text-neutral-500">{h.key}:</span>{' '}
                    <span className="text-neutral-300">{h.value}</span>
                  </span>
                ))
              ) : (
                <span>{parsed.isJson ? 'JSON' : item.source_kind}</span>
              )}
            </div>
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="inline-flex shrink-0 items-center gap-1 text-neutral-300 hover:text-white"
            >
              {copied ? (
                <>
                  <CheckIcon className="h-3 w-3" /> {t('mailboxView.payload.copied')}
                </>
              ) : (
                <>
                  <ClipboardDocumentIcon className="h-3 w-3" /> {t('mailboxView.payload.copy')}
                </>
              )}
            </button>
          </div>
          <pre className="max-h-64 overflow-auto p-3 font-mono text-[11px] leading-relaxed text-neutral-100">
            {parsed.rawBody || item.summary}
          </pre>
        </div>
      )}
    </div>
  );
}

// The view remounts on every open; show the last data at once and refresh behind it.
interface MailboxCache {
  items?: MailboxItem[];
  hasMore?: boolean;
  unread?: number;
  endpoint?: WebhookUrls;
  rules?: MailboxRule[];
  destinations?: MailboxDestination[];
  jobs?: CronJob[];
  heartbeatSessions?: HeartbeatSessionItem[];
}

const mailboxCache: MailboxCache = {};

export function MailboxView({
  onOpenChat,
  onOpenSettings,
  initialTab = 'inbox',
  focusRequest = null,
}: MailboxViewProps): React.ReactElement {
  const { t, locale } = useI18n();
  const [activeTab, setActiveTab] = useState<MailboxTabId>(initialTab);
  const [category, setCategory] = useState<InboxCategory>(focusRequest?.filter ?? 'all');
  const [items, setItems] = useState<MailboxItem[]>(() => mailboxCache.items ?? []);
  const [allHasMore, setAllHasMore] = useState<boolean>(() => mailboxCache.hasMore ?? false);
  const [serverUnreadCount, setServerUnreadCount] = useState<number | null>(
    () => mailboxCache.unread ?? null
  );
  const [filteredSlice, setFilteredSlice] = useState<{
    category: InboxCategory;
    items: MailboxItem[];
    hasMore: boolean;
  } | null>(null);
  const [itemsLoaded, setItemsLoaded] = useState(() => mailboxCache.items !== undefined);
  const [rules, setRules] = useState<MailboxRule[]>(() => mailboxCache.rules ?? []);
  const [jobs, setJobs] = useState<CronJob[]>(() => mailboxCache.jobs ?? []);
  const [heartbeatSessions, setHeartbeatSessions] = useState<HeartbeatSessionItem[]>(
    () => mailboxCache.heartbeatSessions ?? []
  );
  const [destinations, setDestinations] = useState<MailboxDestination[]>(
    () => mailboxCache.destinations ?? []
  );
  const [endpoint, setEndpoint] = useState<WebhookUrls>(() => mailboxCache.endpoint ?? {});
  const [expandedThreads, setExpandedThreads] = useState<Set<string>>(new Set());
  const [expandedSteps, setExpandedSteps] = useState<Set<number>>(new Set());
  const [highlightedThreadKey, setHighlightedThreadKey] = useState<string | null>(null);
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busyId, setBusyId] = useState<number | string | null>(null);

  const inFlight = useRef<Promise<void> | null>(null);
  const activeCategoryRef = useRef<InboxCategory>(category);
  activeCategoryRef.current = category;
  const handledFocusSeqRef = useRef<number>(0);
  const threadRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const highlightTimerRef = useRef<number | null>(null);

  const syncUnreadCount = useCallback((nextUnread: number) => {
    mailboxCache.unread = nextUnread;
    setServerUnreadCount(nextUnread);
    window.dispatchEvent(new CustomEvent(MAILBOX_UNREAD_EVENT, { detail: nextUnread }));
  }, []);

  const fetchFilteredCategory = useCallback(
    async (targetCategory: InboxCategory): Promise<void> => {
      if (targetCategory === 'all') return;
      const res = await fetchMailboxItems({
        ...categoryQueryParams(targetCategory),
        limit: PAGE_LIMIT,
      });
      syncUnreadCount(res.counts.unread);
      setFilteredSlice((prev) => ({
        category: targetCategory,
        items:
          prev?.category === targetCategory && prev.items.length > PAGE_LIMIT
            ? mergeMailboxItems(prev.items, res.items)
            : res.items,
        hasMore: Boolean(res.has_more),
      }));
    },
    [syncUnreadCount]
  );

  // Each source renders as soon as it arrives, so a slow one never holds back the list.
  const fetchAll = useCallback(async (): Promise<void> => {
    const loadItems = fetchMailboxItems({ limit: PAGE_LIMIT }).then((res) => {
      const nextEndpoint = res.endpoint || {};
      mailboxCache.items = res.items;
      mailboxCache.hasMore = Boolean(res.has_more);
      mailboxCache.endpoint = nextEndpoint;
      setItems((prev) =>
        prev.length > PAGE_LIMIT ? mergeMailboxItems(prev, res.items) : res.items
      );
      setAllHasMore(Boolean(res.has_more));
      setEndpoint(nextEndpoint);
      syncUnreadCount(res.counts.unread);
      setItemsLoaded(true);
    });
    const loadFiltered =
      activeCategoryRef.current !== 'all'
        ? fetchFilteredCategory(activeCategoryRef.current)
        : Promise.resolve();
    const loadRules = fetchMailboxRules().then((res) => {
      const nextDestinations = res.destinations ?? [];
      mailboxCache.rules = res.rules;
      mailboxCache.destinations = nextDestinations;
      setRules(res.rules);
      setDestinations(nextDestinations);
    });
    const loadJobs = fetchCronJobs().then((jobList) => {
      const nextJobs = jobList.filter(
        (j) => j.source !== 'heartbeat' && j.schedule_kind !== 'webhook'
      );
      mailboxCache.jobs = nextJobs;
      setJobs(nextJobs);
    });
    const loadHeartbeats = fetchHeartbeatStatus().then((hbStatus) => {
      const sessions = hbStatus?.active_sessions || [];
      mailboxCache.heartbeatSessions = sessions;
      setHeartbeatSessions(sessions);
    });
    const results = await Promise.allSettled([
      loadItems,
      loadFiltered,
      loadRules,
      loadJobs,
      loadHeartbeats,
    ]);
    for (const result of results) {
      if (result.status === 'rejected') {
        console.error('Failed to load mailbox data:', result.reason);
      }
    }
  }, [fetchFilteredCategory, syncUnreadCount]);

  const loadAll = useCallback(
    async (silent = false): Promise<void> => {
      // A poll that lands while a load is still running would only pile up behind it.
      if (silent && inFlight.current) return;
      if (!silent) setLoading(true);
      const run = (inFlight.current ?? Promise.resolve()).then(fetchAll);
      inFlight.current = run;
      try {
        await run;
      } finally {
        if (inFlight.current === run) inFlight.current = null;
        if (!silent) setLoading(false);
      }
    },
    [fetchAll]
  );

  useEffect(() => {
    // With cached data on screen, refresh it quietly rather than spinning.
    void loadAll(mailboxCache.items !== undefined);
    const refresh = () => {
      if (document.visibilityState === 'visible') void loadAll(true);
    };
    const timer = window.setInterval(refresh, 10_000);
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('focus', refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refresh);
      window.removeEventListener('focus', refresh);
    };
  }, [loadAll]);

  useEffect(() => {
    if (category === 'all') return;
    void fetchFilteredCategory(category).catch((err) => {
      console.error('Failed to load filtered mailbox items:', err);
    });
  }, [category, fetchFilteredCategory]);

  useEffect(
    () => () => {
      if (highlightTimerRef.current !== null) window.clearTimeout(highlightTimerRef.current);
    },
    []
  );

  useEffect(() => {
    if (!focusRequest || focusRequest.seq === handledFocusSeqRef.current) return;
    handledFocusSeqRef.current = focusRequest.seq;
    setActiveTab('inbox');
    const targetCategory: InboxCategory = focusRequest.filter ?? 'notifications';
    setCategory(targetCategory);

    if (!focusRequest.itemId) return;
    const itemId = focusRequest.itemId;
    let cancelled = false;

    const focusItem = async () => {
      try {
        const existing = items.find((i) => i.id === itemId);
        const loaded = existing ?? (await fetchMailboxItem(itemId));
        if (cancelled) return;
        setItems((prev) => mergeMailboxItems(prev, [loaded]));
        setFilteredSlice((prev) =>
          prev && prev.category === targetCategory
            ? { ...prev, items: mergeMailboxItems(prev.items, [loaded]) }
            : prev
        );
        const threadKey = loaded.presentation?.threadKey || `item:${loaded.id}`;
        setExpandedThreads((prev) => new Set(prev).add(threadKey));
        setExpandedSteps((prev) => new Set(prev).add(loaded.id));
        setHighlightedThreadKey(threadKey);
        if (highlightTimerRef.current !== null) window.clearTimeout(highlightTimerRef.current);
        highlightTimerRef.current = window.setTimeout(() => {
          setHighlightedThreadKey(null);
        }, 3000);

        if (loaded.route_status === 'notified' && !loaded.read_at) {
          await markMailboxRead([loaded.id]).catch(() => undefined);
        }
        void loadAll(true);
        window.requestAnimationFrame(() => {
          threadRefs.current.get(threadKey)?.scrollIntoView({
            behavior: 'smooth',
            block: 'nearest',
          });
        });
      } catch (err) {
        console.error('Failed to focus mailbox notification:', err);
      }
    };
    void focusItem();
    return () => {
      cancelled = true;
    };
  }, [focusRequest, items, loadAll]);

  const threads = useMemo<MailboxThread[]>(() => buildMailboxThreads(items), [items]);
  const filteredThreads = useMemo<MailboxThread[] | null>(
    () =>
      category !== 'all' && filteredSlice?.category === category
        ? buildMailboxThreads(filteredSlice.items)
        : null,
    [category, filteredSlice]
  );

  const categoryCounts = useMemo(() => {
    let external = 0;
    let agent = 0;
    let unrouted = 0;
    let notifications = 0;
    for (const th of threads) {
      if (th.isUnrouted) unrouted++;
      if (th.isNotification) notifications++;
      if (th.category === 'agent') agent++;
      else external++;
    }
    const base = { all: threads.length, notifications, external, agent, unrouted };
    if (category !== 'all' && filteredThreads) {
      base[category] = Math.max(base[category], filteredThreads.length);
    }
    return base;
  }, [threads, category, filteredThreads]);

  const visibleThreads = useMemo(() => {
    if (category === 'all') return threads;
    if (filteredThreads) return filteredThreads;
    if (category === 'unrouted') return threads.filter((t) => t.isUnrouted);
    if (category === 'notifications') return threads.filter((t) => t.isNotification);
    return threads.filter((t) => t.category === category);
  }, [threads, category, filteredThreads]);

  const activeHasMore =
    category === 'all'
      ? allHasMore
      : filteredSlice?.category === category
        ? filteredSlice.hasMore
        : false;

  const handleLoadMore = async () => {
    if (loadingMore) return;
    setLoadingMore(true);
    try {
      const currentLength =
        category === 'all'
          ? items.length
          : filteredSlice?.category === category
            ? filteredSlice.items.length
            : 0;
      const res = await fetchMailboxItems({
        ...categoryQueryParams(category),
        offset: currentLength,
        limit: PAGE_LIMIT,
      });
      syncUnreadCount(res.counts.unread);
      if (category === 'all') {
        setItems((prev) => mergeMailboxItems(prev, res.items));
        setAllHasMore(Boolean(res.has_more));
      } else {
        setFilteredSlice((prev) => ({
          category,
          items: mergeMailboxItems(prev?.category === category ? prev.items : [], res.items),
          hasMore: Boolean(res.has_more),
        }));
      }
    } catch (err) {
      console.error('Failed to load older mailbox items:', err);
    } finally {
      setLoadingMore(false);
    }
  };

  const publicOrLocalUrl = endpoint.webhook_relay_url
    ? endpoint.webhook_relay_url
    : endpoint.webhook_path
      ? webhookUrl(endpoint.webhook_path)
      : '';

  const handleCopyEndpoint = async () => {
    if (!publicOrLocalUrl) return;
    try {
      await navigator.clipboard.writeText(publicOrLocalUrl);
      setCopiedUrl(true);
      setTimeout(() => setCopiedUrl(false), 1500);
    } catch {
      // Best-effort clipboard copy
    }
  };

  const handleRotateEndpoint = async () => {
    if (!window.confirm(t('mailboxView.rotateConfirm'))) return;
    try {
      setEndpoint(await rotateMailboxEndpoint());
    } catch (err) {
      console.error('Failed to issue a new Mailbox address:', err);
    }
  };

  const unreadCount =
    serverUnreadCount ?? threads.reduce((sum, th) => sum + th.unreadIds.length, 0);

  const markRead = async (ids?: number[]) => {
    try {
      const nextUnread = await markMailboxRead(ids);
      setServerUnreadCount(nextUnread);
      mailboxCache.unread = nextUnread;
      await loadAll(true);
    } catch (err) {
      console.error('Failed to mark notifications read:', err);
    }
  };

  const markUnread = async (ids: number[], collapseThreadKey?: string) => {
    if (ids.length === 0) return;
    if (collapseThreadKey) {
      setExpandedThreads((prev) => {
        const next = new Set(prev);
        next.delete(collapseThreadKey);
        return next;
      });
    }
    try {
      const nextUnread = await markMailboxUnread(ids);
      setServerUnreadCount(nextUnread);
      mailboxCache.unread = nextUnread;
      await loadAll(true);
    } catch (err) {
      console.error('Failed to mark notifications unread:', err);
    }
  };

  const toggleThread = (thread: MailboxThread) => {
    const { key } = thread;
    if (!expandedThreads.has(key) && thread.unreadIds.length > 0) {
      void markRead(thread.unreadIds);
    }
    setExpandedThreads((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const handleItemRouteChange = async (item: MailboxItem, selectValue: string, pinRule = true) => {
    setBusyId(item.id);
    try {
      if (selectValue === '__none__') {
        await routeMailboxItem(item.id, {
          action: 'none',
          target_chat_id: null,
          pin_rule: pinRule,
        });
      } else {
        await routeMailboxItem(item.id, {
          action: 'route',
          target_chat_id: selectValue,
          pin_rule: pinRule,
        });
      }
      await loadAll(true);
    } catch (err) {
      console.error('Failed to update item route:', err);
    } finally {
      setBusyId(null);
    }
  };

  const handleDeleteItem = async (id: number) => {
    try {
      await deleteMailboxItem(id);
      await loadAll(true);
    } catch (err) {
      console.error('Failed to delete mailbox item:', err);
    }
  };

  const toggleStep = (id: number) =>
    setExpandedSteps((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const projectOnceOptions = useMemo(
    () =>
      destinations
        .filter((dest) => dest.kind === 'project')
        .map((dest) => ({
          value: dest.value,
          label: dest.project ?? dest.value,
        })),
    [destinations]
  );

  /** One event's reason, payload and actions; threads show it per step so grouping hides nothing. */
  const renderEventDetail = (item: MailboxItem, openChatId: string | null, threadKey?: string) => {
    const canHandOff = item.source_kind !== 'agent_inbox';
    const alreadyWithRegent =
      item.route_status === 'routed' && item.target_chat_id === FOCAL_CHAT_ID;
    const isReadNotification = item.route_status === 'notified' && item.read_at !== null;
    const actionBtn =
      'inline-flex h-7 items-center gap-1 border border-neutral-300 bg-white px-2 text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black disabled:opacity-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-300';

    return (
      <div className="space-y-2.5">
        <MailboxPayload item={item} />
        <div className="flex flex-wrap items-center justify-end gap-2 font-mono text-[11px]">
          {isReadNotification && (
            <button
              type="button"
              disabled={busyId === item.id}
              onClick={() => void markUnread([item.id], threadKey)}
              className={actionBtn}
            >
              <EnvelopeIcon className="h-3 w-3" /> {t('mailboxView.actions.markUnread')}
            </button>
          )}
          {canHandOff && !alreadyWithRegent && (
            <button
              type="button"
              disabled={busyId === item.id}
              onClick={() => void handleItemRouteChange(item, 'regent', false)}
              className={actionBtn}
            >
              <ChatBubbleLeftRightIcon className="h-3 w-3" />{' '}
              {t('mailboxView.actions.sendToRegent')}
            </button>
          )}
          {canHandOff && projectOnceOptions.length > 0 && (
            <div className="w-auto">
              <BrutalSelect
                value=""
                ariaLabel={t('mailboxView.actions.sendToProject')}
                variant="ghost"
                options={projectOnceOptions}
                selectedLabel={t('mailboxView.actions.sendToProject')}
                disabled={busyId === item.id}
                onChange={(val) => {
                  if (val) void handleItemRouteChange(item, val, false);
                }}
                buttonClassName={COMPACT_SELECT}
                menuSize="compact"
                menuMinWidth={200}
                menuAlign="end"
              />
            </div>
          )}
          {canHandOff && item.route_status !== 'unrouted' && item.target_chat_id && (
            <button
              type="button"
              disabled={busyId === item.id}
              onClick={() => void handleItemRouteChange(item, item.target_chat_id!, false)}
              className={actionBtn}
            >
              <ArrowPathIcon className="h-3 w-3" /> {t('mailboxView.actions.replay')}
            </button>
          )}
          <button
            type="button"
            onClick={() => void handleDeleteItem(item.id)}
            className="inline-flex h-7 items-center gap-1 px-2 text-neutral-500 transition-colors hover:text-brutal-red"
          >
            <TrashIcon className="h-3 w-3" /> {t('mailboxView.actions.delete')}
          </button>
          {openChatId && (
            <button
              type="button"
              onClick={() => onOpenChat(openChatId)}
              className="inline-flex h-7 items-center gap-1 border border-brutal-black bg-brutal-black px-2.5 font-semibold text-white transition-colors hover:bg-neutral-800 dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900 dark:hover:bg-white"
            >
              {t('mailboxView.actions.openChat')} <ArrowTopRightOnSquareIcon className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>
    );
  };

  const cadenceOptions = (rule: MailboxRule) => {
    const digestMinutes = [15, 60, 1440];
    if (rule.cadence === 'digest' && !digestMinutes.includes(rule.digest_minutes)) {
      digestMinutes.push(rule.digest_minutes);
    }
    return [
      { value: 'now', label: t('mailboxRules.cadenceNow') },
      ...digestMinutes.map((minutes) => ({
        value: `digest:${minutes}`,
        label:
          minutes === 60
            ? t('mailboxRules.digestHourly')
            : minutes === 1440
              ? t('mailboxRules.digestDaily')
              : t('mailboxRules.digestEvery', { minutes: String(minutes) }),
      })),
    ];
  };

  const saveRule = async (
    rule: MailboxRule,
    change: Partial<{
      destination: string;
      cadence: MailboxCadence;
      digest_minutes: number;
      prompt: string;
    }>
  ) => {
    try {
      await updateMailboxRule(rule.id, {
        destination: change.destination ?? rule.destination,
        cadence: change.cadence ?? rule.cadence,
        digest_minutes: change.digest_minutes ?? rule.digest_minutes,
        prompt: change.prompt ?? rule.prompt,
      });
      await loadAll();
    } catch (err) {
      console.error('Failed to update rule:', err);
    }
  };

  const handleDeleteRule = async (id: number) => {
    try {
      await deleteMailboxRule(id);
      await loadAll();
    } catch (err) {
      console.error('Failed to delete rule:', err);
    }
  };

  const handleToggleJobActive = async (job: CronJob) => {
    setBusyId(`job-${job.id}`);
    try {
      await updateCronJob(job.id, { active: !job.active });
      await loadAll();
    } catch (err) {
      console.error('Failed to toggle scheduled task:', err);
    } finally {
      setBusyId(null);
    }
  };

  const handleRunJobNow = async (job: CronJob) => {
    setBusyId(`job-${job.id}`);
    try {
      await triggerCronJob(job.id);
      await loadAll();
    } catch (err) {
      console.error('Failed to trigger scheduled task:', err);
    } finally {
      setBusyId(null);
    }
  };

  const handleRunHeartbeatNow = async (chatId: string) => {
    setBusyId(`hb-${chatId}`);
    try {
      const res = await triggerHeartbeat(chatId);
      if (!res.success && res.error) {
        console.warn('Heartbeat trigger did not start:', res.status, res.error);
      }
      await loadAll();
    } catch (err) {
      console.error('Failed to trigger heartbeat:', err);
    } finally {
      setBusyId(null);
    }
  };

  const handleDisableHeartbeat = async (chatId: string) => {
    setBusyId(`hb-${chatId}`);
    try {
      await disableHeartbeat(chatId);
      await loadAll();
    } catch (err) {
      console.error('Failed to disable heartbeat:', err);
    } finally {
      setBusyId(null);
    }
  };

  const destinationOptions = (rule: MailboxRule) => {
    const options: { value: string; label: string; group: string; hint?: string }[] = [];
    for (const dest of destinations) {
      switch (dest.kind) {
        case 'regent':
          options.push({
            value: dest.value,
            label: 'Regent',
            hint: t('mailboxRules.regentHint'),
            group: t('mailboxRules.groupAgents'),
          });
          break;
        case 'project':
          options.push({
            value: dest.value,
            label: dest.project ?? dest.value,
            group: t('mailboxRules.groupProjects'),
          });
          break;
        case 'user':
          options.push({
            value: dest.value,
            label: t('mailboxRules.destUser'),
            hint: t('mailboxRules.destUserHint'),
            group: t('mailboxRules.groupOther'),
          });
          break;
        case 'none':
          options.push({
            value: dest.value,
            label: t('mailboxRules.destNone'),
            group: t('mailboxRules.groupOther'),
          });
          break;
      }
    }
    if (!options.some((option) => option.value === rule.destination)) {
      options.unshift({
        value: rule.destination,
        label: rule.target_label || rule.destination,
        group: t('mailboxRules.groupCurrent'),
      });
    }
    return options;
  };

  /** What a rule's destination trigger reads, short enough for its column. */
  const destinationLabel = (rule: MailboxRule): string => {
    const dest = destinations.find((candidate) => candidate.value === rule.destination);
    switch (dest?.kind) {
      case 'regent':
        return 'Regent';
      case 'project':
        return t('mailboxRules.newSessionIn', { project: dest.project ?? '' });
      case 'user':
        return t('mailboxRules.destUser');
      case 'none':
        return t('mailboxRules.destNone');
      default:
        return rule.target_label || rule.destination;
    }
  };

  const formatScheduleBadge = (job: CronJob): string => {
    if (job.schedule_kind === 'interval' && job.interval_minutes) {
      return `${job.interval_minutes}m`;
    }
    if (job.schedule_kind === 'once' && job.run_at) {
      return new Date(job.run_at).toLocaleDateString();
    }
    return job.cron_expr || 'cron';
  };

  const totalScheduledChats = jobs.length + heartbeatSessions.length;

  return (
    <div className="mx-auto h-full w-full max-w-5xl space-y-5 overflow-y-auto px-4 py-8 scrollbar-thin md:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center border border-neutral-200 bg-neutral-100 text-neutral-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-200">
            <InboxStackIcon className="h-6 w-6 stroke-2 text-brutal-black" />
          </span>
          <div>
            <h2 className="font-brutal text-2xl uppercase leading-none tracking-tighter">
              {t('nav.mailbox')}
            </h2>
            <p className="mt-1 font-mono text-[11px] text-neutral-500 dark:text-neutral-400">
              {threads.length} threads · {rules.length} rules · {totalScheduledChats} scheduled
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {publicOrLocalUrl && (
            <BrutalIconButton
              onClick={() => void handleCopyEndpoint()}
              label={copiedUrl ? 'Copied webhook URL' : `Copy webhook URL (${publicOrLocalUrl})`}
            >
              {copiedUrl ? (
                <CheckIcon className="h-4 w-4 stroke-2" />
              ) : (
                <LinkIcon className="h-4 w-4 stroke-2" />
              )}
            </BrutalIconButton>
          )}
          {publicOrLocalUrl && (
            <BrutalIconButton
              onClick={() => void handleRotateEndpoint()}
              label={t('mailboxView.rotate')}
            >
              <KeyIcon className="h-4 w-4 stroke-2" />
            </BrutalIconButton>
          )}
          <RefreshButton onClick={() => void loadAll()} spinning={loading} />
          {onOpenSettings && (
            <BrutalIconButton onClick={onOpenSettings} label="Automation settings">
              <Cog6ToothIcon className="h-4 w-4 stroke-2" />
            </BrutalIconButton>
          )}
        </div>
      </header>

      <BrutalSegmentedTabs<MailboxTabId>
        tabs={[
          {
            id: 'inbox',
            label: 'Inbox',
            trailing: (
              <span className="font-mono text-[10px] font-normal tabular-nums opacity-60">
                {threads.length}
              </span>
            ),
          },
          {
            id: 'rules',
            label: 'Rules',
            trailing: (
              <span className="font-mono text-[10px] font-normal tabular-nums opacity-60">
                {rules.length}
              </span>
            ),
          },
          {
            id: 'schedules',
            label: 'Scheduled',
            trailing: (
              <span className="font-mono text-[10px] font-normal tabular-nums opacity-60">
                {totalScheduledChats}
              </span>
            ),
          },
        ]}
        value={activeTab}
        onChange={setActiveTab}
        tabClassName="flex-1 gap-1.5 px-3 py-2 text-xs font-semibold"
      />

      {activeTab === 'inbox' && (
        <section className="border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 dark:border-zinc-700 bg-neutral-50/90 px-3.5 py-2 dark:bg-zinc-900">
            <h3 className="font-brutal text-xs uppercase tracking-tight">
              {t('mailboxView.messages')}
            </h3>
            <div className="flex flex-wrap items-center gap-1.5">
              {unreadCount > 0 && (
                <button
                  type="button"
                  onClick={() => void markRead()}
                  className="mr-1 flex h-6 items-center gap-1 px-1.5 font-mono text-[11px] text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
                >
                  <CheckIcon className="h-3 w-3 stroke-2" />
                  {t('mailboxView.markAllRead')}
                </button>
              )}
              {(['all', 'notifications', 'external', 'agent', 'unrouted'] as const).map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setCategory(id)}
                  aria-pressed={category === id}
                  className={`flex h-6 items-center gap-1.5 border px-2 font-mono text-[11px] transition-colors ${
                    category === id
                      ? 'border-brutal-black bg-brutal-black text-white dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900'
                      : 'border-neutral-300 bg-white text-neutral-600 hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-800 dark:text-neutral-300 dark:hover:border-zinc-300 dark:hover:text-white'
                  }`}
                >
                  {t(`mailboxView.filter.${id}`)}
                  {id === 'notifications' && unreadCount > 0 ? (
                    <CountBadge count={unreadCount} tone={category === id ? 'inverted' : 'ink'} />
                  ) : (
                    <span className="tabular-nums opacity-60">{categoryCounts[id]}</span>
                  )}
                </button>
              ))}
            </div>
          </header>

          {visibleThreads.length === 0 ? (
            <div className="flex flex-col items-center gap-2 p-12 text-center">
              <InboxStackIcon className="h-6 w-6 text-neutral-300 dark:text-zinc-600" />
              <p className="font-mono text-xs text-neutral-400">
                {itemsLoaded ? t('mailboxView.empty') : t('mailboxView.loading')}
              </p>
            </div>
          ) : (
            <div className="divide-y divide-neutral-200 dark:divide-zinc-700">
              {visibleThreads.map((thread) => {
                const { latest } = thread;
                const isOpen = expandedThreads.has(thread.key);
                const isHighlighted = highlightedThreadKey === thread.key;
                const readNotifiedIds = thread.items
                  .filter((g) => g.route_status === 'notified' && g.read_at !== null)
                  .map((g) => g.id);

                return (
                  <div
                    key={thread.key}
                    ref={(el) => {
                      if (el) threadRefs.current.set(thread.key, el);
                      else threadRefs.current.delete(thread.key);
                    }}
                    className={
                      isHighlighted
                        ? 'bg-neutral-100 shadow-[inset_3px_0_0_#171717] transition-colors dark:bg-zinc-700/50 dark:shadow-[inset_3px_0_0_#f5f5f5]'
                        : ''
                    }
                  >
                    <div
                      role="button"
                      tabIndex={0}
                      aria-expanded={isOpen}
                      onClick={() => toggleThread(thread)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          toggleThread(thread);
                        }
                      }}
                      className={`grid cursor-pointer grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 gap-y-2 px-3.5 py-2.5 transition-colors hover:bg-neutral-50 sm:grid-cols-[auto_minmax(0,1fr)_8.5rem] dark:hover:bg-zinc-700/40 ${
                        isOpen ? 'bg-neutral-50 dark:bg-zinc-700/30' : ''
                      }`}
                    >
                      <SourceMark item={latest} muted={thread.isUnrouted} />

                      <div className="min-w-0">
                        <div
                          className={`flex items-center gap-1.5 truncate text-[13px] leading-snug ${
                            thread.isUnrouted
                              ? 'text-neutral-500 dark:text-neutral-400'
                              : thread.unreadIds.length > 0
                                ? 'font-semibold text-brutal-black dark:text-white'
                                : 'font-medium text-brutal-black dark:text-neutral-100'
                          }`}
                        >
                          <span className="truncate">
                            {plainPreview(latest.presentation?.title || latest.summary)}
                          </span>
                        </div>
                        <div className="mt-0.5 flex min-w-0 items-center gap-1.5 font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
                          <span className="truncate" title={thread.fromLabel}>
                            {thread.fromLabel}
                          </span>
                          {thread.items.length > 1 && (
                            <span className="shrink-0 tabular-nums">×{thread.items.length}</span>
                          )}
                          <span className="shrink-0 text-neutral-300 dark:text-zinc-600">·</span>
                          <span className="shrink-0 tabular-nums">
                            {compactRelativeTime(latest.created_at, locale)}
                          </span>
                        </div>
                      </div>

                      <div
                        className="col-span-2 flex justify-end sm:col-span-1"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <StatusPill
                          status={latest.route_status}
                          isUnrouted={thread.isUnrouted || !thread.primaryChatId}
                          targetLabel={thread.targetLabel}
                          unread={thread.unreadIds.length > 0}
                          unreadLabel={t('mailboxView.unread')}
                          onOpen={
                            thread.primaryChatId
                              ? () => onOpenChat(thread.primaryChatId!)
                              : undefined
                          }
                        />
                      </div>
                    </div>

                    {isOpen && (
                      <div className="border-t border-neutral-200 bg-neutral-50/75 px-4 py-3 dark:border-zinc-700 dark:bg-zinc-900/50">
                        {thread.items.length > 1 ? (
                          <div className="space-y-2">
                            <div className="ml-3.5 space-y-1.5 border-l border-neutral-300 pl-3.5 dark:border-zinc-700">
                              {thread.items.slice(0, 12).map((step, index) => {
                                const stepOpen = expandedSteps.has(step.id);
                                const stepUnread =
                                  step.route_status === 'notified' && step.read_at === null;
                                const stepTarget =
                                  step.route_status === 'error'
                                    ? t('mailboxView.status.error')
                                    : step.route_status === 'notified'
                                      ? t('mailboxRules.notified')
                                      : step.route_status === 'queued'
                                        ? t('mailboxRules.queued')
                                        : step.target_label
                                          ? shortParticipantLabel(step.target_label)
                                          : null;

                                return (
                                  <div key={step.id} className="relative">
                                    <span
                                      aria-hidden="true"
                                      className={`absolute left-[-1.1rem] top-2 h-2 w-2 border ${
                                        stepUnread
                                          ? 'rounded-[2px] border-neutral-900 bg-neutral-900 dark:border-neutral-100 dark:bg-neutral-100'
                                          : step.route_status === 'error'
                                            ? 'border-brutal-red bg-brutal-red'
                                            : index === 0
                                              ? 'border-brutal-black bg-white dark:border-zinc-200 dark:bg-zinc-900'
                                              : 'border-neutral-400 bg-white dark:border-zinc-500 dark:bg-zinc-900'
                                      }`}
                                    />
                                    <button
                                      type="button"
                                      aria-expanded={stepOpen}
                                      onClick={() => toggleStep(step.id)}
                                      className="flex w-full items-center gap-2 rounded-none py-0.5 text-left transition-colors hover:text-brutal-black dark:hover:text-white"
                                    >
                                      <ChevronRightIcon
                                        className={`h-3 w-3 shrink-0 text-neutral-400 transition-transform ${
                                          stepOpen
                                            ? 'rotate-90 text-brutal-black dark:text-white'
                                            : ''
                                        }`}
                                      />
                                      <span
                                        className={`min-w-0 flex-1 truncate text-xs ${
                                          stepUnread
                                            ? 'font-semibold text-brutal-black dark:text-white'
                                            : 'font-medium text-neutral-800 dark:text-neutral-200'
                                        }`}
                                      >
                                        {step.presentation?.activity
                                          ? t(`mailboxView.activity.${step.presentation.activity}`)
                                          : plainPreview(step.presentation?.title || step.summary)}
                                        {step.presentation?.detail && (
                                          <span className="font-mono text-[11px] font-normal text-neutral-500 dark:text-neutral-400">
                                            {` · ${step.presentation.detail}`}
                                          </span>
                                        )}
                                      </span>
                                      {stepTarget && (
                                        <span
                                          className={`hidden shrink-0 font-mono text-[10px] sm:inline ${
                                            step.route_status === 'error'
                                              ? 'text-brutal-red'
                                              : 'text-neutral-400 dark:text-neutral-500'
                                          }`}
                                        >
                                          {stepTarget}
                                        </span>
                                      )}
                                      <span className="shrink-0 font-mono text-[10px] tabular-nums text-neutral-400">
                                        {step.created_at
                                          ? compactRelativeTime(step.created_at, locale)
                                          : ''}
                                      </span>
                                    </button>
                                    {stepOpen && (
                                      <div className="pb-2 pl-5 pt-2">
                                        {renderEventDetail(step, step.target_chat_id, thread.key)}
                                      </div>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                            {(readNotifiedIds.length > 0 || thread.primaryChatId) && (
                              <div className="flex items-center justify-end gap-2 pt-1 font-mono text-[11px]">
                                {readNotifiedIds.length > 0 && (
                                  <button
                                    type="button"
                                    onClick={() => void markUnread(readNotifiedIds, thread.key)}
                                    className="inline-flex h-7 items-center gap-1 border border-neutral-300 bg-white px-2 text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-300"
                                  >
                                    <EnvelopeIcon className="h-3 w-3" />{' '}
                                    {t('mailboxView.actions.markUnread')}
                                  </button>
                                )}
                                {thread.primaryChatId && (
                                  <button
                                    type="button"
                                    onClick={() => onOpenChat(thread.primaryChatId!)}
                                    className="inline-flex h-7 items-center gap-1 border border-brutal-black bg-brutal-black px-2.5 font-semibold text-white transition-colors hover:bg-neutral-800 dark:border-zinc-200 dark:bg-zinc-200 dark:text-zinc-900 dark:hover:bg-white"
                                  >
                                    {t('mailboxView.actions.openChat')}{' '}
                                    <ArrowTopRightOnSquareIcon className="h-3 w-3" />
                                  </button>
                                )}
                              </div>
                            )}
                          </div>
                        ) : (
                          <div className="sm:pl-11">
                            {renderEventDetail(latest, thread.primaryChatId, thread.key)}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
              {activeHasMore && (
                <div className="flex justify-center p-3">
                  <button
                    type="button"
                    disabled={loadingMore}
                    onClick={() => void handleLoadMore()}
                    className="border border-neutral-300 bg-white px-3 py-1 font-mono text-[11px] text-neutral-700 hover:border-neutral-400 hover:bg-neutral-50 hover:text-brutal-black disabled:opacity-50 dark:border-zinc-600 dark:bg-zinc-900 dark:text-neutral-200 dark:hover:border-zinc-300"
                  >
                    {loadingMore ? t('mailboxView.loading') : t('mailboxView.loadMore')}
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {activeTab === 'rules' && (
        <section className="border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800">
          <header className="flex items-center justify-between border-b border-neutral-200 dark:border-zinc-700 bg-neutral-50/90 px-3.5 py-2 dark:bg-zinc-900">
            <h3 className="font-brutal text-xs uppercase tracking-tight">Routing Rules</h3>
            <span className="font-mono text-[10px] text-neutral-500">{rules.length}</span>
          </header>

          {rules.length === 0 ? (
            <div className="p-10 text-center">
              <p className="font-mono text-xs text-neutral-400">No rules</p>
            </div>
          ) : (
            <div className="divide-y divide-neutral-200 dark:divide-zinc-700">
              {rules.map((rule) => {
                const routes = rule.destination !== 'none';
                const takesInstructions = routes && rule.destination !== 'user';
                const cadenceValue =
                  rule.cadence === 'digest' ? `digest:${rule.digest_minutes}` : 'now';

                return (
                  <div
                    key={rule.id}
                    className="px-3.5 py-2 hover:bg-neutral-50 dark:hover:bg-zinc-700/40"
                  >
                    <div className="grid grid-cols-1 items-center gap-x-2 gap-y-1.5 sm:grid-cols-[minmax(0,1fr)_11rem_9.5rem_1.75rem]">
                      <div className="min-w-0" title={rule.signature}>
                        <div className="truncate font-mono text-xs font-semibold text-brutal-black dark:text-neutral-100">
                          {rule.name || rule.signature}
                        </div>
                        <div className="truncate font-mono text-[10px] text-neutral-500">
                          {rule.origin === 'pinned'
                            ? t('mailboxRules.originPinned')
                            : t('mailboxRules.originLearned')}
                          {' · '}
                          {t('mailboxRules.hits', { count: String(rule.hit_count) })}
                        </div>
                      </div>

                      <BrutalSelect
                        value={rule.destination}
                        ariaLabel={t('mailboxRules.destinationLabel')}
                        variant="ghost"
                        options={destinationOptions(rule)}
                        selectedLabel={destinationLabel(rule)}
                        onChange={(val) => void saveRule(rule, { destination: val })}
                        buttonClassName={COMPACT_SELECT}
                        menuSize="compact"
                        menuMinWidth={280}
                        menuAlign="end"
                      />

                      {routes ? (
                        <BrutalSelect
                          value={cadenceValue}
                          ariaLabel={t('mailboxRules.cadenceLabel')}
                          variant="ghost"
                          options={cadenceOptions(rule)}
                          menuSize="compact"
                          onChange={(val) => {
                            const [cadence, minutes] = val.split(':');
                            void saveRule(rule, {
                              cadence: cadence as MailboxCadence,
                              ...(minutes ? { digest_minutes: Number(minutes) } : {}),
                            });
                          }}
                          buttonClassName={COMPACT_SELECT}
                        />
                      ) : (
                        <span className="hidden text-center font-mono text-[11px] text-neutral-300 sm:block dark:text-zinc-600">
                          —
                        </span>
                      )}

                      <button
                        type="button"
                        onClick={() => void handleDeleteRule(rule.id)}
                        title={t('mailboxRules.delete')}
                        className="flex h-7 w-7 items-center justify-center text-neutral-400 hover:text-brutal-red"
                      >
                        <TrashIcon className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    {takesInstructions && (
                      <RuleInstructions
                        value={rule.prompt}
                        onSave={(prompt) => saveRule(rule, { prompt })}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {activeTab === 'schedules' && (
        <section className="border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800">
          <header className="flex items-center justify-between border-b border-neutral-200 dark:border-zinc-700 bg-neutral-50/90 px-3.5 py-2 dark:bg-zinc-900">
            <h3 className="font-brutal text-xs uppercase tracking-tight">Scheduled Chats</h3>
            <span className="font-mono text-[10px] text-neutral-500">{totalScheduledChats}</span>
          </header>

          {totalScheduledChats === 0 ? (
            <div className="p-10 text-center">
              <p className="font-mono text-xs text-neutral-400">No scheduled chats</p>
            </div>
          ) : (
            <div className="divide-y divide-neutral-200 dark:divide-zinc-700">
              {jobs.map((job) => {
                const { chatId } = getScheduledTaskChat(job);
                const subtitle = plainPreview(job.last_error || job.last_result || job.prompt);

                return (
                  <div
                    key={`job-${job.id}`}
                    role="button"
                    tabIndex={0}
                    onClick={() => onOpenChat(chatId)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onOpenChat(chatId);
                      }
                    }}
                    className={`group flex cursor-pointer items-center justify-between gap-3 px-3.5 py-2.5 transition-colors hover:bg-neutral-50 dark:hover:bg-zinc-700/50 ${
                      !job.active ? 'opacity-55' : ''
                    }`}
                  >
                    <div className="flex min-w-0 flex-1 flex-col sm:flex-row sm:items-baseline sm:gap-3">
                      <div className="flex shrink-0 items-center gap-2">
                        <ClockIcon className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                        <span className="font-mono text-xs font-semibold group-hover:underline">
                          {job.name}
                        </span>
                        {job.unread_count > 0 && <CountBadge count={job.unread_count} />}
                        {job.is_running && (
                          <span className="h-2 w-2 rounded-full bg-brutal-blue animate-pulse" />
                        )}
                      </div>
                      {subtitle && (
                        <span className="min-w-0 truncate text-[11px] text-neutral-500 dark:text-neutral-400">
                          {subtitle}
                        </span>
                      )}
                    </div>

                    <div
                      className="flex shrink-0 items-center gap-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <span className="font-mono text-[10px] text-neutral-400">
                        {formatScheduleBadge(job)}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleToggleJobActive(job)}
                        title={job.active ? 'Pause' : 'Resume'}
                        disabled={busyId === `job-${job.id}`}
                        className={`flex h-4 w-7 items-center border border-brutal-black p-0.5 transition-colors ${
                          job.active
                            ? 'justify-end bg-brutal-green'
                            : 'justify-start bg-neutral-200 dark:bg-zinc-700'
                        }`}
                      >
                        <span className="h-2.5 w-2.5 border border-brutal-black bg-white" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleRunJobNow(job)}
                        title="Run now"
                        disabled={busyId === `job-${job.id}` || job.is_running}
                        className="p-1 text-neutral-400 hover:text-brutal-black dark:hover:text-white"
                      >
                        <PlayIcon className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}

              {heartbeatSessions.map((session) => (
                <div
                  key={`hb-${session.chat_id}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => onOpenChat(session.chat_id)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onOpenChat(session.chat_id);
                    }
                  }}
                  className="group flex cursor-pointer items-center justify-between gap-3 px-3.5 py-2.5 transition-colors hover:bg-neutral-50 dark:hover:bg-zinc-700/50"
                >
                  <div className="flex min-w-0 flex-1 items-center gap-2">
                    <HeartIcon className="h-3.5 w-3.5 shrink-0 text-neutral-400" />
                    <span className="truncate font-mono text-xs font-semibold group-hover:underline">
                      {session.title || session.chat_id}
                    </span>
                    {session.unread_count > 0 && <CountBadge count={session.unread_count} />}
                    {session.is_running && (
                      <span className="h-2 w-2 rounded-full bg-brutal-blue animate-pulse" />
                    )}
                  </div>

                  <div
                    className="flex shrink-0 items-center gap-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <span className="font-mono text-[10px] text-neutral-400">
                      {session.interval_minutes}m
                    </span>
                    <button
                      type="button"
                      onClick={() => void handleRunHeartbeatNow(session.chat_id)}
                      title="Check-in now"
                      disabled={busyId === `hb-${session.chat_id}` || session.is_running}
                      className="p-1 text-neutral-400 hover:text-brutal-black dark:hover:text-white"
                    >
                      <PlayIcon className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDisableHeartbeat(session.chat_id)}
                      title="Disable heartbeat"
                      disabled={busyId === `hb-${session.chat_id}`}
                      className="p-1 text-neutral-400 hover:text-brutal-red"
                    >
                      <TrashIcon className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
