/**
 * Native notifications for work that finishes while the user is looking
 * elsewhere, or needs feedback on an action. Desktop only: in web mode
 * every call is a no-op.
 */
import type { AcpPermissionRequest } from '../types/agui';
import { stripCitationMarkers } from './citationText';
import { readRegentDelivery } from './regentConversation';
import { isDesktop } from './runtime';
import { normalizeToolName } from './suzentBot/normalizeToolName';

const MAX_BODY_LENGTH = 200;
// Keep a wider raw buffer while streaming so dense citation markers in the
// opening sentences do not starve the 200-character plain-text preview.
const MAX_RAW_PREVIEW_LENGTH = MAX_BODY_LENGTH * 4;

// Asked once per session. The OS remembers the answer, and re-asking after a
// denial would only show the prompt again on platforms that allow it.
let permission: Promise<boolean> | null = null;

/** Where a click on the notification takes the user. */
export type NotificationTarget =
  { chatId: string } | { view: 'mailbox'; mailboxItemId?: number; filter?: 'notifications' };

export interface NotificationActionButton {
  id: string;
  label: string;
}

export interface NotifyDesktopOptions {
  /** Stable logical ID used for deduplication, action routing, and dismissal. */
  id?: string;
  /** Native OS action buttons (supported on Electron across Windows/macOS/Linux). */
  actions?: NotificationActionButton[];
}

export interface NotificationActionEvent {
  notificationId: string;
  actionId: string;
  target?: NotificationTarget;
}

export interface PendingToolApproval {
  approvalId: string;
  toolCallId: string;
  toolName: string;
  args: Record<string, unknown>;
  risk?: string;
  reason?: string;
}

export interface AcpPermissionChunkEvent {
  request: AcpPermissionRequest;
  resolved: boolean;
}

export type ReplyOutcome = 'ready' | 'approval' | 'failed' | 'stopped';

export interface ReplyResult {
  outcome: ReplyOutcome;
  preview: string;
  approvals: PendingToolApproval[];
}

type TranslateFn = (key: string, params?: Record<string, string>) => string;

interface WatchedReply {
  // The run this turn streams as, learned from the first stream_started after
  // the turn was sent. Until then any stream events belong to an older run.
  runId?: string;
  preview: string;
  sentPreview: string;
  messageToolIds: Set<string>;
  failed: boolean;
  stopped: boolean;
  pendingApprovals: Map<string, PendingToolApproval>;
}

// Chats where the user started a turn and is waiting for the reply.
const awaitingReply = new Map<string, WatchedReply>();

function ensurePermission(): Promise<boolean> {
  if (!permission) {
    permission = import('./desktop')
      .then(({ ensureNotificationPermission }) => ensureNotificationPermission())
      .catch(() => false);
  }
  return permission;
}

export function truncateNotificationBody(body: string): string {
  const flat = stripCitationMarkers(body).replace(/\s+/g, ' ').trim();
  return flat.length > MAX_BODY_LENGTH ? `${flat.slice(0, MAX_BODY_LENGTH - 1)}…` : flat;
}

export async function notifyDesktop(
  title: string,
  body: string,
  target?: NotificationTarget,
  options?: NotifyDesktopOptions
): Promise<void> {
  if (!isDesktop()) return;
  try {
    if (!(await ensurePermission())) return;
    // Shown by the desktop shell rather than the plugin, which cannot tell
    // when a notification is clicked. A click brings the main window back and
    // the shell hands `target` back as a `notification-clicked` event.
    const { desktopShell, invoke } = await import('./desktop');
    const isElectron = desktopShell() === 'electron';
    await invoke('show_notification', {
      title: stripCitationMarkers(title),
      body: truncateNotificationBody(body),
      ...(target ? { target } : {}),
      ...(isElectron && options?.id ? { id: options.id } : {}),
      ...(isElectron && options?.actions && options.actions.length > 0
        ? { actions: options.actions }
        : {}),
    });
  } catch (err) {
    console.warn('[notifications] failed to show notification:', err);
  }
}

export async function dismissDesktopNotification(id: string): Promise<void> {
  if (!isDesktop() || !id) return;
  try {
    const { desktopShell, invoke } = await import('./desktop');
    if (desktopShell() !== 'electron') return;
    await invoke('dismiss_notification', { id });
  } catch {
    /* ignore dismissal failures */
  }
}

/** The page a background notification belongs to, from what the backend knows about it. */
export function backgroundNotificationTarget(notification: {
  source?: string;
  chat_id?: string | null;
  mailbox_item_id?: number | null;
}): NotificationTarget | undefined {
  if (notification.chat_id) return { chatId: notification.chat_id };
  if (notification.source === 'mailbox') {
    return {
      view: 'mailbox',
      filter: 'notifications',
      ...(typeof notification.mailbox_item_id === 'number' &&
      Number.isInteger(notification.mailbox_item_id) &&
      notification.mailbox_item_id > 0
        ? { mailboxItemId: notification.mailbox_item_id }
        : {}),
    };
  }
  return undefined;
}

/** Target for a coalesced batch of background notifications. */
export function batchNotificationTarget(
  notifications: ReadonlyArray<{
    source?: string;
    chat_id?: string | null;
    mailbox_item_id?: number | null;
  }>
): NotificationTarget | undefined {
  const targets = notifications
    .map(backgroundNotificationTarget)
    .filter((t): t is NotificationTarget => t !== undefined);
  if (targets.length === 0) return undefined;
  const first = targets[0];
  if ('chatId' in first && targets.every((t) => 'chatId' in t && t.chatId === first.chatId)) {
    return first;
  }
  if (targets.some((t) => 'view' in t && t.view === 'mailbox')) {
    return { view: 'mailbox', filter: 'notifications' };
  }
  return undefined;
}

/** Reads a `notification-clicked` payload, which crosses the shell bridge untyped. */
export function parseNotificationTarget(payload: unknown): NotificationTarget | null {
  if (!payload || typeof payload !== 'object') return null;
  const value = payload as Record<string, unknown>;
  if (typeof value.chatId === 'string' && value.chatId) return { chatId: value.chatId };
  if (value.view === 'mailbox') {
    const out: NotificationTarget = { view: 'mailbox' };
    if (
      typeof value.mailboxItemId === 'number' &&
      Number.isInteger(value.mailboxItemId) &&
      value.mailboxItemId > 0
    ) {
      out.mailboxItemId = value.mailboxItemId;
    }
    if (value.filter === 'notifications') {
      out.filter = 'notifications';
    }
    return out;
  }
  return null;
}

/** Reads a `notification-action` payload emitted by the Electron shell. */
export function parseNotificationAction(payload: unknown): NotificationActionEvent | null {
  if (!payload || typeof payload !== 'object') return null;
  const value = payload as Record<string, unknown>;
  const notificationId =
    typeof value.notificationId === 'string' ? value.notificationId.trim() : '';
  const actionId = typeof value.actionId === 'string' ? value.actionId.trim() : '';
  if (!notificationId || !actionId) return null;
  const target = parseNotificationTarget(value.target);
  return {
    notificationId,
    actionId,
    ...(target ? { target } : {}),
  };
}

function parseApprovalArgs(raw: unknown): Record<string, unknown> {
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
    return raw as Record<string, unknown>;
  }
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return { input: raw };
    }
  }
  return {};
}

function compactText(value: string): string {
  return value.replace(/\s+/g, ' ').trim();
}

function firstMeaningfulLine(value: string): string {
  const lines = value
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const head = lines.find((line) => !line.startsWith('#')) ?? lines[0] ?? '';
  return lines.length > 1 && head ? `${head} …` : head;
}

function readStringArg(args: Record<string, unknown>, keys: string[]): string | null {
  for (const key of keys) {
    const val = args[key];
    if (typeof val === 'string' && val.trim()) return val.trim();
  }
  return null;
}

function readSiteHost(site: string): string {
  try {
    return new URL(site).host || site;
  } catch {
    return site;
  }
}

/**
 * Produces a concise, audit-friendly "<tool>: <command/path/args>" headline so
 * the user can safely decide from a system notification without blind clicking.
 */
export function summarizeApprovalTool(toolName: string, args: Record<string, unknown>): string {
  const normalized = normalizeToolName((toolName || 'tool').replace(/Tool$/, '')) || 'tool';

  if (normalized === 'browser_action' && args.command === 'run_js') {
    const site = typeof args.site === 'string' ? readSiteHost(args.site) : '';
    const code =
      Array.isArray(args.arguments) && typeof args.arguments[0] === 'string'
        ? firstMeaningfulLine(args.arguments[0])
        : '';
    const prefix = site ? `${normalized} (run_js @ ${site})` : `${normalized} (run_js)`;
    return code ? `${prefix}: ${code}` : prefix;
  }

  const command = readStringArg(args, ['content', 'command', 'cmd', 'script', 'code']);
  if (command) {
    return `${normalized}: ${firstMeaningfulLine(command)}`;
  }

  const path = readStringArg(args, ['file_path', 'path', 'target_path', 'visual_path']);
  if (path) {
    return `${normalized}: ${compactText(path)}`;
  }

  if (Array.isArray(args.paths)) {
    const paths = args.paths.filter(
      (p): p is string => typeof p === 'string' && p.trim().length > 0
    );
    if (paths.length > 0) {
      return `${normalized}: ${compactText(paths.slice(0, 2).join(', '))}${paths.length > 2 ? ' …' : ''}`;
    }
  }

  const target = readStringArg(args, [
    'url',
    'query',
    'recipient',
    'to',
    'title',
    'summary',
    'description',
  ]);
  if (target) {
    return `${normalized}: ${compactText(target)}`;
  }

  const entries = Object.entries(args)
    .filter(([, val]) => val !== undefined && val !== null && val !== '')
    .slice(0, 3)
    .map(([k, val]) => {
      const rendered = typeof val === 'string' ? compactText(val) : JSON.stringify(val);
      return `${k}=${rendered.length > 40 ? `${rendered.slice(0, 39)}…` : rendered}`;
    });
  return entries.length > 0 ? `${normalized}: ${entries.join(', ')}` : normalized;
}

export function summarizeAcpPermission(request: AcpPermissionRequest): string {
  const title = request.toolCall?.title?.trim() || request.toolCall?.kind?.trim() || 'Tool';
  const rawInput = parseApprovalArgs(request.toolCall?.rawInput);
  const detail =
    readStringArg(rawInput, ['command', 'content', 'cmd', 'file_path', 'path', 'url']) ?? '';
  if (detail && !title.includes(detail)) {
    return `${title}: ${firstMeaningfulLine(detail)}`;
  }
  return compactText(title);
}

export function selectAcpAllowOnceOptionId(request: AcpPermissionRequest): string | undefined {
  // Strictly select a once-scoped allow option; never silently escalate a
  // notification's plain "Allow" click into an `allow_always` persistent grant.
  const allowOnce = request.options.find((opt) => opt.kind === 'allow_once');
  return allowOnce?.optionId || undefined;
}

export function formatApprovalNotificationBody(
  items: ReadonlyArray<{
    toolName: string;
    args: Record<string, unknown>;
    risk?: string;
    summaryOverride?: string;
  }>,
  t: TranslateFn
): string {
  if (items.length === 0) return t('backgroundNotifications.replyNeedsApproval');
  const highRisk = items.some((item) => item.risk === 'high' || item.risk === 'critical');
  const riskPrefix = highRisk ? t('backgroundNotifications.highRiskPrefix') : '';
  const summaries = items.map(
    (item) => item.summaryOverride ?? summarizeApprovalTool(item.toolName, item.args)
  );
  if (summaries.length === 1) {
    return truncateNotificationBody(`${riskPrefix}${summaries[0]}`);
  }
  const combined = summaries.join('; ');
  return truncateNotificationBody(
    `${riskPrefix}${t('backgroundNotifications.multipleApprovals', {
      count: String(summaries.length),
      summary: combined,
    })}`
  );
}

export function buildToolApprovalNotificationId(
  chatId: string,
  approvals: ReadonlyArray<{ approvalId: string; toolCallId: string }>
): string {
  const ids = approvals
    .map((a) => a.approvalId || a.toolCallId)
    .filter(Boolean)
    .sort()
    .join(',');
  return `approval:${chatId}:${ids}`;
}

export function buildAcpApprovalNotificationId(requestId: string): string {
  return `acp-approval:${requestId}`;
}

export function extractAcpPermissionsFromChunk(rawData: string): AcpPermissionChunkEvent[] {
  const events: AcpPermissionChunkEvent[] = [];
  for (const line of rawData.split('\n')) {
    if (!line.startsWith('data:')) continue;
    let frame: { type?: string; name?: string; value?: unknown };
    try {
      frame = JSON.parse(line.slice(5));
    } catch {
      continue;
    }
    if (frame.type !== 'CUSTOM' || frame.name !== 'acp.permission_request') continue;
    const value = frame.value as AcpPermissionRequest | undefined;
    if (
      !value ||
      typeof value !== 'object' ||
      typeof value.requestId !== 'string' ||
      !value.requestId
    ) {
      continue;
    }
    events.push({
      request: value,
      resolved: value.resolved === 'approved' || value.resolved === 'denied',
    });
  }
  return events;
}

function freshReply(): WatchedReply {
  return {
    preview: '',
    sentPreview: '',
    messageToolIds: new Set(),
    failed: false,
    stopped: false,
    pendingApprovals: new Map(),
  };
}

export function watchForReply(chatId: string): void {
  awaitingReply.set(chatId, freshReply());
}

export function forgetReply(chatId: string): void {
  awaitingReply.delete(chatId);
}

/**
 * Tie a watched turn to the run that streams it. A steer starts a new run
 * while the one it replaces is still draining, so without this the old run's
 * end would be announced as the new reply.
 */
export function bindReplyRun(chatId: string, runId: string | undefined): void {
  const watched = awaitingReply.get(chatId);
  if (!watched || watched.runId || !runId) return;
  // Anything recorded so far came from the run being replaced.
  awaitingReply.set(chatId, { ...freshReply(), runId });
}

// Events without a run id come from an older server; take them as before.
function belongsToReply(watched: WatchedReply, runId: string | undefined): boolean {
  return !runId || watched.runId === runId;
}

/**
 * Note how a watched turn is going from a raw SSE chunk off the event bus.
 * A stream also ends when it pauses for approval, fails, or is stopped, and
 * each of those deserves a different message, or none.
 */
export function recordReplyChunk(chatId: string, rawData: string, runId?: string): void {
  const watched = awaitingReply.get(chatId);
  if (!watched || !belongsToReply(watched, runId)) return;
  for (const line of rawData.split('\n')) {
    if (!line.startsWith('data:')) continue;
    let frame: {
      type?: string;
      code?: string;
      name?: string;
      delta?: string;
      toolCallId?: string;
      toolCallName?: string;
      content?: unknown;
      output?: unknown;
      result?: unknown;
      value?: Record<string, unknown>;
    };
    try {
      frame = JSON.parse(line.slice(5));
    } catch {
      continue;
    }
    if (
      frame.type === 'TOOL_CALL_START' &&
      frame.toolCallName === 'send_message' &&
      frame.toolCallId
    ) {
      watched.messageToolIds.add(frame.toolCallId);
    } else if (
      frame.type === 'TOOL_CALL_RESULT' &&
      frame.toolCallId &&
      watched.messageToolIds.has(frame.toolCallId)
    ) {
      const raw = frame.content ?? frame.output ?? frame.result;
      const delivery = readRegentDelivery({
        type: 'tool',
        toolName: 'send_message',
        state: 'completed',
        output: typeof raw === 'string' ? raw : JSON.stringify(raw),
      });
      if (delivery && 'messages' in delivery)
        watched.sentPreview = delivery.messages.join(' ').slice(0, MAX_RAW_PREVIEW_LENGTH);
    } else if (frame.type === 'TEXT_MESSAGE_START') {
      watched.preview = '';
    } else if (frame.type === 'TEXT_MESSAGE_CONTENT' && typeof frame.delta === 'string') {
      if (watched.preview.length < MAX_RAW_PREVIEW_LENGTH) {
        watched.preview = (watched.preview + frame.delta).slice(0, MAX_RAW_PREVIEW_LENGTH);
      }
    } else if (frame.type === 'RUN_ERROR') {
      if (frame.code === 'stream_stopped') watched.stopped = true;
      else watched.failed = true;
    } else if (frame.type === 'error') {
      watched.failed = true;
    } else if (frame.type === 'CUSTOM') {
      const toolCallId = frame.value?.toolCallId;
      if (typeof toolCallId !== 'string') continue;
      if (frame.name === 'tool_approval_request') {
        const decision =
          frame.value?.decision && typeof frame.value.decision === 'object'
            ? (frame.value.decision as Record<string, unknown>)
            : undefined;
        watched.pendingApprovals.set(toolCallId, {
          approvalId:
            typeof frame.value?.approvalId === 'string' && frame.value.approvalId
              ? frame.value.approvalId
              : toolCallId,
          toolCallId,
          toolName:
            typeof frame.value?.toolName === 'string' && frame.value.toolName
              ? frame.value.toolName
              : 'tool',
          args: parseApprovalArgs(frame.value?.args),
          risk: typeof decision?.risk === 'string' ? decision.risk : undefined,
          reason: typeof decision?.reason === 'string' ? decision.reason : undefined,
        });
      } else if (frame.name === 'tool_approval_result') {
        watched.pendingApprovals.delete(toolCallId);
      }
    }
  }
}

/** The watched turn's outcome with any pending approval details, once. */
export function takeReplyResult(chatId: string, runId?: string): ReplyResult | null {
  const watched = awaitingReply.get(chatId);
  if (!watched || !belongsToReply(watched, runId)) return null;
  awaitingReply.delete(chatId);
  const approvals = Array.from(watched.pendingApprovals.values());
  const outcome: ReplyOutcome = watched.stopped
    ? 'stopped'
    : watched.failed
      ? 'failed'
      : approvals.length > 0
        ? 'approval'
        : 'ready';
  return {
    outcome,
    preview: truncateNotificationBody(watched.preview || watched.sentPreview),
    approvals,
  };
}

/** The watched turn's outcome, once: the caller owns announcing it. */
export function takeReplyOutcome(
  chatId: string,
  runId?: string
): { outcome: ReplyOutcome; preview: string } | null {
  const result = takeReplyResult(chatId, runId);
  if (!result) return null;
  return { outcome: result.outcome, preview: result.preview };
}
