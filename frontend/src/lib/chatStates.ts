import { resourcePaths } from './resourceAPI.generated';
import { getApiBase } from './api';

export type ChatState = 'waiting' | 'running' | 'idle' | 'resolved';
/** What a waiting chat waits on: an open question, a tool approval, a stuck task, or its last reply. */
export type WaitingKind = 'question' | 'approval' | 'task' | 'reply';
/** Canonical visual mark kinds rendered by ChatStatusMark across sidebars and boards. */
export type ChatStatusMarkKind =
  'approval' | 'running' | 'question' | 'reply' | 'task' | 'idle' | 'resolved';

export const CHAT_STATES: readonly ChatState[] = ['waiting', 'running', 'idle', 'resolved'];

export interface ChatStatePr {
  number: number;
  title?: string;
  state: string;
  isDraft?: boolean;
  url?: string;
}

export interface ChatStateRow {
  chatId: string;
  title: string;
  projectId: string;
  projectName: string | null;
  state: ChatState;
  waitingKind: WaitingKind | null;
  waitingReason: string | null;
  /** One line on where the work stands, or the chat's last message. */
  summary: string | null;
  lastActiveAt: string | null;
  resolvedAt: string | null;
  openTasks: number;
  doneTasks: number;
  /** Optional read-only metadata populated when available. */
  acpAgentId?: string | null;
  hasWorktree?: boolean;
  blockedTaskId?: number | null;
  pr?: ChatStatePr | null;
}

export interface ChatStates {
  approvalChatIds?: string[];
  questionChatIds?: string[];
  chats: ChatStateRow[];
  counts: Record<ChatState, number>;
}

export async function fetchChatStates(): Promise<ChatStates> {
  const response = await fetch(`${getApiBase()}${resourcePaths.chatStates()}`, {
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error('Chat states fetch failed');
  return response.json();
}

/** One chat's row, however long it has been quiet, or null when the board doesn't track it. */
export async function fetchChatState(chatId: string): Promise<ChatStateRow | null> {
  const response = await fetch(
    `${getApiBase()}${resourcePaths.chatStates()}?chat_id=${encodeURIComponent(chatId)}`,
    { signal: AbortSignal.timeout(15000) }
  );
  if (!response.ok) throw new Error('Chat state fetch failed');
  const body: ChatStates = await response.json();
  return body.chats[0] ?? null;
}

/** Whether a chat is blocked on an explicit user question or tool approval. */
export function isBlockingChatWait(row: Pick<ChatStateRow, 'state' | 'waitingKind'>): boolean {
  return (
    row.state === 'waiting' && (row.waitingKind === 'question' || row.waitingKind === 'approval')
  );
}

/** Map a single board row to the canonical ChatStatusMark kind. */
export function chatStateRowMark(
  row: Pick<ChatStateRow, 'state' | 'waitingKind'>
): ChatStatusMarkKind {
  if (row.state === 'running') return 'running';
  if (row.state === 'waiting') return row.waitingKind ?? 'reply';
  return row.state;
}

/**
 * Map a board state summary/group header to its canonical mark.
 * A waiting group only lights up yellow when at least one row is blocked on an
 * explicit approval or question; ordinary reply/task waits stay grey-outlined.
 */
export function chatStateGroupMark(
  state: ChatState,
  rows: readonly Pick<ChatStateRow, 'state' | 'waitingKind'>[]
): ChatStatusMarkKind {
  if (state === 'waiting') {
    return rows.some(isBlockingChatWait) ? 'approval' : 'reply';
  }
  return state;
}

/**
 * Whether resolving would change the row. A question or approval held open
 * outranks resolving until it is answered in the chat.
 */
export function canResolve(row: ChatStateRow): boolean {
  return !(row.waitingKind === 'question' || row.waitingKind === 'approval');
}

/**
 * The row as the server will show it once resolved or reopened, for showing
 * the change before the save returns. Resolving clears the wait; reopening
 * starts idle until the next refresh says otherwise.
 */
export function withResolved(row: ChatStateRow, resolved: boolean, now: Date): ChatStateRow {
  return resolved
    ? {
        ...row,
        state: 'resolved',
        waitingKind: null,
        waitingReason: null,
        resolvedAt: now.toISOString(),
      }
    : { ...row, state: 'idle', resolvedAt: null };
}

export function countStates(rows: ChatStateRow[]): Record<ChatState, number> {
  const counts = { waiting: 0, running: 0, idle: 0, resolved: 0 };
  for (const row of rows) counts[row.state] += 1;
  return counts;
}

export async function setChatResolved(chatId: string, resolved: boolean): Promise<void> {
  const response = await fetch(`${getApiBase()}${resourcePaths.setResolved(chatId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ resolved }),
  });
  if (!response.ok) throw new Error(`Failed to update chat: ${response.status}`);
}

/** Projects that have chats on the board, by name. */
export function chatProjects(rows: ChatStateRow[]): { id: string; label: string }[] {
  const projects = new Map<string, string>();
  for (const row of rows) projects.set(row.projectId, row.projectName ?? row.projectId);
  return [...projects]
    .map(([id, label]) => ({ id, label }))
    .sort((a, b) => a.label.localeCompare(b.label));
}

/** What a waiting chat needs, in one line: its own reason, else what kind of wait it is. */
export function chatWaitReason(
  row: Pick<ChatStateRow, 'waitingKind' | 'waitingReason' | 'summary'>,
  t: (key: string) => string
): string {
  const fallback = t(`chatBoard.reason.${row.waitingKind ?? 'reply'}`);
  // An ordinary reply wait says little by itself, so its summary comes first.
  const said = row.waitingReason ?? ((row.waitingKind ?? 'reply') === 'reply' ? row.summary : null);
  return said ? plainSummary(said) || fallback : fallback;
}

/** Model-written one-liners without their Markdown marks. */
export function plainSummary(text: string): string {
  return text
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}
