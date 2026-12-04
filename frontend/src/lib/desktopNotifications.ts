/**
 * Native notifications for work that finishes while the user is looking
 * elsewhere, or needs feedback on an action. Desktop only: in web mode
 * every call is a no-op.
 */
import { stripCitationMarkers } from './citationText';
import { readRegentDelivery } from './regentConversation';
import { isDesktop } from './runtime';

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

export type ReplyOutcome = 'ready' | 'approval' | 'failed' | 'stopped';

interface WatchedReply {
  // The run this turn streams as, learned from the first stream_started after
  // the turn was sent. Until then any stream events belong to an older run.
  runId?: string;
  preview: string;
  sentPreview: string;
  messageToolIds: Set<string>;
  failed: boolean;
  stopped: boolean;
  pendingApprovals: Set<string>;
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
  target?: NotificationTarget
): Promise<void> {
  if (!isDesktop()) return;
  try {
    if (!(await ensurePermission())) return;
    // Shown by the desktop shell rather than the plugin, which cannot tell
    // when a notification is clicked. A click brings the main window back and
    // the shell hands `target` back as a `notification-clicked` event.
    const { invoke } = await import('./desktop');
    await invoke('show_notification', {
      title: stripCitationMarkers(title),
      body: truncateNotificationBody(body),
      ...(target ? { target } : {}),
    });
  } catch (err) {
    console.warn('[notifications] failed to show notification:', err);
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

function freshReply(): WatchedReply {
  return {
    preview: '',
    sentPreview: '',
    messageToolIds: new Set(),
    failed: false,
    stopped: false,
    pendingApprovals: new Set(),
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
      if (frame.name === 'tool_approval_request') watched.pendingApprovals.add(toolCallId);
      else if (frame.name === 'tool_approval_result') watched.pendingApprovals.delete(toolCallId);
    }
  }
}

/** The watched turn's outcome, once: the caller owns announcing it. */
export function takeReplyOutcome(
  chatId: string,
  runId?: string
): { outcome: ReplyOutcome; preview: string } | null {
  const watched = awaitingReply.get(chatId);
  if (!watched || !belongsToReply(watched, runId)) return null;
  awaitingReply.delete(chatId);
  const outcome: ReplyOutcome = watched.stopped
    ? 'stopped'
    : watched.failed
      ? 'failed'
      : watched.pendingApprovals.size > 0
        ? 'approval'
        : 'ready';
  return { outcome, preview: truncateNotificationBody(watched.preview || watched.sentPreview) };
}
