/**
 * Cross-platform native desktop notifications with optional action buttons.
 *
 * Electron 45 supports native button actions on Windows (WinRT Toast XML with
 * in-process activation), macOS (UNNotificationAction with background option),
 * and Linux (libnotify actions). Clicking a button emits `action` without
 * raising or focusing the main window; clicking the body emits `click` and
 * reveals the window as before.
 */

import crypto from 'node:crypto';
import type {
  ActivationArguments,
  NotificationAction,
  NotificationActionEventParams,
  NotificationCloseEventParams,
  NotificationConstructorOptions,
} from 'electron';

export type NotificationTarget =
  | { chatId: string }
  | { view: 'mailbox'; mailboxItemId?: number; filter?: 'notifications' };

export interface NotificationActionOption {
  id: string;
  label: string;
}

export interface NotificationActionPayload {
  notificationId: string;
  actionId: string;
  target?: NotificationTarget;
}

export interface ShowNotificationRequest {
  id?: string;
  title: string;
  body: string;
  target: NotificationTarget | null;
  actions?: NotificationActionOption[];
}

export interface NativeNotificationLike {
  on(event: 'click', listener: () => void): unknown;
  on(
    event: 'action',
    listener: (
      details: Partial<NotificationActionEventParams> | undefined,
      actionIndex?: number
    ) => void
  ): unknown;
  on(
    event: 'close',
    listener: (details: Partial<NotificationCloseEventParams> | undefined) => void
  ): unknown;
  on(event: 'failed', listener: () => void): unknown;
  show(): void;
  close(): void;
}

export interface NotificationCenterOptions {
  iconPath: string;
  isSupported: () => boolean;
  createNotification: (options: NotificationConstructorOptions) => NativeNotificationLike;
  registerWindowsActivation?: (callback: (details: ActivationArguments) => void) => void;
  onClick: (target: NotificationTarget | null) => void;
  onAction: (payload: NotificationActionPayload) => void;
  maxRetained?: number;
  actionRetentionMs?: number;
  now?: () => number;
}

const MAX_TAG_LENGTH = 64;
const SAFE_TAG_RE = /^[A-Za-z0-9._:-]+$/;
const MAX_ACTIONS = 4;
const MAX_ACTION_ID_LENGTH = 64;
const MAX_ACTION_LABEL_LENGTH = 48;
const DEFAULT_MAX_RETAINED = 64;
const DEFAULT_ACTION_RETENTION_MS = 30 * 60 * 1000;

interface ManagedNotification {
  logicalId: string;
  tag: string;
  target: NotificationTarget | null;
  actions: NotificationActionOption[];
  notification: NativeNotificationLike;
  createdAt: number;
  settled: boolean;
}

export function parseNotificationTarget(value: unknown): NotificationTarget | null {
  if (!value || typeof value !== 'object') return null;
  const target = value as Record<string, unknown>;
  if (typeof target.chatId === 'string' && target.chatId) return { chatId: target.chatId };
  if (target.view === 'mailbox') {
    const out: NotificationTarget = { view: 'mailbox' };
    if (
      typeof target.mailboxItemId === 'number' &&
      Number.isInteger(target.mailboxItemId) &&
      target.mailboxItemId > 0
    ) {
      out.mailboxItemId = target.mailboxItemId;
    }
    if (target.filter === 'notifications') {
      out.filter = 'notifications';
    }
    return out;
  }
  return null;
}

export function parseNotificationActions(value: unknown): NotificationActionOption[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const out: NotificationActionOption[] = [];
  for (const item of value) {
    if (!item || typeof item !== 'object') continue;
    const record = item as Record<string, unknown>;
    const rawId = typeof record.id === 'string' ? record.id.trim() : '';
    const rawLabel = typeof record.label === 'string' ? record.label.trim() : '';
    if (!rawId || !rawLabel) continue;
    const id = rawId.slice(0, MAX_ACTION_ID_LENGTH);
    if (seen.has(id)) continue;
    seen.add(id);
    out.push({ id, label: rawLabel.slice(0, MAX_ACTION_LABEL_LENGTH) });
    if (out.length >= MAX_ACTIONS) break;
  }
  return out;
}

export function parseNotificationId(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined;
  const trimmed = value.trim();
  return trimmed ? trimmed : undefined;
}

/**
 * Normalizes a caller-supplied logical notification ID into an OS-safe tag.
 * Windows enforces a 64 UTF-16 character limit on `Notification({ id })`.
 */
export function normalizeNotificationTag(logicalId: string | undefined): string {
  if (!logicalId) return crypto.randomUUID();
  if (logicalId.length <= MAX_TAG_LENGTH && SAFE_TAG_RE.test(logicalId)) {
    return logicalId;
  }
  return `n_${crypto.createHash('sha256').update(logicalId).digest('hex').slice(0, 32)}`;
}

/** Extracts the `tag` parameter from Electron's Windows toast activation args string. */
export function parseWindowsActivationTag(argumentsStr: string | undefined): string | null {
  if (!argumentsStr) return null;
  for (const token of argumentsStr.split('&')) {
    const eq = token.indexOf('=');
    if (eq <= 0) continue;
    if (token.slice(0, eq) === 'tag') {
      const value = token.slice(eq + 1).trim();
      return value || null;
    }
  }
  return null;
}

export class NotificationCenter {
  private readonly byTag = new Map<string, ManagedNotification>();
  private readonly tagByLogicalId = new Map<string, string>();
  private readonly maxRetained: number;
  private readonly actionRetentionMs: number;
  private readonly now: () => number;

  constructor(private readonly options: NotificationCenterOptions) {
    this.maxRetained = options.maxRetained ?? DEFAULT_MAX_RETAINED;
    this.actionRetentionMs = options.actionRetentionMs ?? DEFAULT_ACTION_RETENTION_MS;
    this.now = options.now ?? (() => Date.now());
    options.registerWindowsActivation?.((details) => this.handleWindowsActivation(details));
  }

  show(request: ShowNotificationRequest): void {
    if (!this.options.isSupported()) return;
    this.pruneExpired();

    const actions = request.actions ?? [];
    const logicalId = request.id ?? crypto.randomUUID();
    const tag = normalizeNotificationTag(logicalId);

    // Replace any existing notification sharing this logical ID or tag so
    // retries do not stack duplicate approval banners.
    const existingTag = this.tagByLogicalId.get(logicalId);
    if (existingTag) this.removeByTag(existingTag, true);
    if (this.byTag.has(tag)) this.removeByTag(tag, true);

    const nativeActions: NotificationAction[] = actions.map((action) => ({
      type: 'button',
      text: action.label,
    }));

    const constructorOptions: NotificationConstructorOptions = {
      id: tag,
      title: request.title,
      body: request.body,
      icon: this.options.iconPath,
      ...(nativeActions.length > 0 ? { actions: nativeActions } : {}),
    };

    const notification = this.options.createNotification(constructorOptions);
    const entry: ManagedNotification = {
      logicalId,
      tag,
      target: request.target,
      actions,
      notification,
      createdAt: this.now(),
      settled: false,
    };

    // Windows drops click/action events if the Notification object is GC'd.
    this.byTag.set(tag, entry);
    this.tagByLogicalId.set(logicalId, tag);
    this.enforceCapacity();

    notification.on('click', () => {
      if (entry.settled || this.byTag.get(tag) !== entry) return;
      this.removeEntry(entry, false);
      this.options.onClick(entry.target);
    });

    notification.on('action', (details, deprecatedIndex) => {
      if (entry.settled || this.byTag.get(tag) !== entry) return;
      const index =
        typeof details?.actionIndex === 'number'
          ? details.actionIndex
          : typeof deprecatedIndex === 'number'
            ? deprecatedIndex
            : -1;
      this.dispatchAction(tag, index);
    });

    notification.on('close', (details) => {
      if (entry.settled || this.byTag.get(tag) !== entry) return;
      // On Windows, a toast moving into Action Center emits `close` with
      // reason='timedOut'. Keep actionable notifications alive so clicking
      // Allow/Deny from Action Center still dispatches and dismiss() still
      // clears them from Action Center.
      if (details?.reason === 'timedOut' && entry.actions.length > 0) {
        return;
      }
      this.removeEntry(entry, false);
    });

    notification.on('failed', () => {
      if (entry.settled || this.byTag.get(tag) !== entry) return;
      this.removeEntry(entry, false);
    });

    notification.show();
  }

  dismiss(logicalId: string): boolean {
    const tag = this.tagByLogicalId.get(logicalId);
    if (!tag) return false;
    return this.removeByTag(tag, true);
  }

  dispose(): void {
    for (const entry of this.byTag.values()) {
      entry.settled = true;
    }
    this.byTag.clear();
    this.tagByLogicalId.clear();
  }

  get activeCount(): number {
    return this.byTag.size;
  }

  private handleWindowsActivation(details: ActivationArguments): void {
    if (!details || details.type !== 'action') return;
    if (typeof details.actionIndex !== 'number') return;
    const tag = parseWindowsActivationTag(details.arguments);
    if (!tag) return;
    this.dispatchAction(tag, details.actionIndex);
  }

  private dispatchAction(tag: string, actionIndex: number): void {
    const entry = this.byTag.get(tag);
    if (!entry || entry.settled) return;
    const action = entry.actions[actionIndex];
    if (!action) return;
    entry.settled = true;
    this.removeByTag(tag, false);
    this.options.onAction({
      notificationId: entry.logicalId,
      actionId: action.id,
      ...(entry.target ? { target: entry.target } : {}),
    });
  }

  private removeByTag(tag: string, closeNative: boolean): boolean {
    const entry = this.byTag.get(tag);
    if (!entry) return false;
    return this.removeEntry(entry, closeNative);
  }

  private removeEntry(entry: ManagedNotification, closeNative: boolean): boolean {
    entry.settled = true;
    if (this.byTag.get(entry.tag) === entry) {
      this.byTag.delete(entry.tag);
    }
    if (this.tagByLogicalId.get(entry.logicalId) === entry.tag) {
      this.tagByLogicalId.delete(entry.logicalId);
    }
    if (closeNative) {
      try {
        entry.notification.close();
      } catch {
        // Native notification may already have been dismissed by the OS.
      }
    }
    return true;
  }

  private pruneExpired(): void {
    const cutoff = this.now() - this.actionRetentionMs;
    for (const [tag, entry] of this.byTag.entries()) {
      if (entry.createdAt < cutoff) {
        this.removeByTag(tag, false);
      }
    }
  }

  private enforceCapacity(): void {
    while (this.byTag.size > this.maxRetained) {
      const oldest = this.byTag.keys().next().value;
      if (oldest === undefined) break;
      this.removeByTag(oldest, false);
    }
  }
}
