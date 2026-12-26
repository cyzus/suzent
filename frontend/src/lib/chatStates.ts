import { resourcePaths } from './resourceAPI.generated';
import { getApiBase } from './api';
import type { A2UIComponent } from '../types/a2ui';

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

/** What a chat left for the user to do, as Regent's to-do panel shows it. */
export interface ChatTodo {
  id: number;
  /** `decide`: stopped until answered. `review`: finished work to look at. */
  kind: 'decide' | 'review';
  title: string;
  outcome: string | null;
  /** Answers one click can send; the recommended one comes first. */
  options: string[];
  body: A2UIComponent | null;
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
  todo?: ChatTodo;
}

/** Work Regent suggests; nothing begins until the user starts it. */
export interface NextStep {
  id: number;
  title: string;
  why: string;
  projectId: string | null;
  projectName: string | null;
}

export interface ChatStates {
  nextSteps?: NextStep[];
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
        todo: undefined,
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

/** Send one of a to-do's answers to its chat. Rejects when the chat did not take it. */
export async function answerTodo(todoId: number, option: number): Promise<void> {
  const response = await fetch(`${getApiBase()}/focal/todos/${todoId}/answer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ option }),
  });
  if (!response.ok) throw new Error(`Failed to answer: ${response.status}`);
}

export async function dismissTodo(todoId: number): Promise<void> {
  const response = await fetch(`${getApiBase()}/focal/todos/${todoId}/dismiss`, {
    method: 'POST',
  });
  if (!response.ok) throw new Error(`Failed to dismiss: ${response.status}`);
}

async function postNextStep(stepId: number, action: 'start' | 'dismiss'): Promise<void> {
  const response = await fetch(`${getApiBase()}/focal/next-steps/${stepId}/${action}`, {
    method: 'POST',
  });
  if (!response.ok) throw new Error(`Failed to ${action} next step: ${response.status}`);
}

/** Hand a suggested next step to Regent. Rejects when Regent did not take it. */
export const startNextStep = (stepId: number): Promise<void> => postNextStep(stepId, 'start');

export const dismissNextStep = (stepId: number): Promise<void> => postNextStep(stepId, 'dismiss');

/** Whether the chat has something on the to-do panel. */
export function needsUser(row: ChatStateRow): boolean {
  return row.state === 'waiting' || row.todo?.kind === 'review';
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
