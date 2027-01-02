import { resourcePaths } from '../lib/resourceAPI.generated';
import React, {
  createContext,
  startTransition,
  useContext,
  useState,
  useEffect,
  useCallback,
  useRef,
  useMemo,
} from 'react';
import {
  normalizePermissionMode,
  normalizeThinkingEffort,
  type Message,
  type ChatConfig,
  type ConfigOptions,
  type Chat,
  type ChatOutlineEntry,
  type ChatSummary,
  type ChatKindCounts,
  type ThinkingEffort,
} from '../types/api';
import { getApiBase, saveChatMetadata, type AdoptAcpSessionResponse } from '../lib/api';
import { abortAfter, type AbortDeadline } from '../lib/abortAfter';
import type { CitationSource } from '../lib/streamEvents';
import { hideStreamingDrafts, isStreamingDraftMessage } from '../lib/streamingDrafts';
import { collectRunTimings } from '../lib/runTiming';
import { hasToolContinuation } from '../lib/toolContinuation';
import { StreamCheckpoints } from '../lib/streamCheckpoints';
import { stripDenyApprovalPolicies } from '../lib/approvalPolicy';
import {
  hasUnfinishedReply,
  pairLastTurnAssistants,
  shouldKeepLocalAssistantContent,
  shouldKeepLocallyResolvedApproval,
} from '../lib/chatSyncGuards';
import { stableList, stableObject } from '../lib/stableUpdate';
import { markProviderModelsSuperseded } from '../lib/providerModelsRefresh';
import { useContextUsageStore } from './useContextUsageStore';
import { isBusStreaming, subscribeToBusPayloads } from './useEventBus';
import { useProjects } from './useProjects';
import { collectSubagentDescendantIds } from '../lib/sidebarChatStatus';

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/**
 * Track the newest server row folded into a coalesced assistant bubble.
 *
 * A turn's rows collapse into one bubble that keeps the *first* model
 * response's timestamp, and that timestamp marks when the response began --
 * every tool result and follow-up response it led to is later. Without this,
 * nothing downstream can tell how long the turn actually worked.
 */
function noteTurnActivity(bubble: Partial<Message>, timestamp?: string, source?: Message): void {
  bubble.run_timings = collectRunTimings([bubble, ...(source ? [source] : [])]);
  if (!timestamp) return;
  const current = bubble.turn_last_activity_at;
  if (!current || new Date(timestamp).getTime() > new Date(current).getTime()) {
    bubble.turn_last_activity_at = timestamp;
  }
}

function userMessageFingerprint(message: Message): string {
  const files = (message.files ?? [])
    .map((file) => `${file.filename}:${file.path}:${file.mime_type}:${file.size}`)
    .sort()
    .join('|');
  const images = (message.images ?? [])
    .map((image) => `${image.filename}:${image.mime_type}`)
    .sort()
    .join('|');
  return JSON.stringify({
    content: (message.content ?? '').trim(),
    files,
    images,
  });
}

function countUserMessageFingerprint(messages: Message[], fingerprint: string): number {
  return messages.reduce(
    (count, message) =>
      message.role === 'user' && userMessageFingerprint(message) === fingerprint
        ? count + 1
        : count,
    0
  );
}

function shouldKeepOptimisticUserMessage(
  localMessages: Message[],
  serverMessages: Message[]
): boolean {
  const lastLocal = localMessages[localMessages.length - 1];
  if (!lastLocal || lastLocal.role !== 'user') return false;

  const fingerprint = userMessageFingerprint(lastLocal);
  const localCount = countUserMessageFingerprint(localMessages, fingerprint);
  const serverCount = countUserMessageFingerprint(serverMessages, fingerprint);
  // Hold while the local store has more copies of this message than the server
  // (the optimistic append(s) the backend hasn't logged yet). Using >= 1 (not
  // === 1) keeps BOTH bubbles visible when the same text is sent twice in a row,
  // while still releasing as soon as the server catches up.
  return localCount - serverCount >= 1;
}

// A single assistant row can contain hundreds of tool results. Start with a
// small tail on both hover and click. The server aligns it to a turn boundary.
const DESKTOP_INITIAL_MESSAGE_LIMIT = 8;
// A load the backend never answers would keep the chat behind its loading
// screen for good; past this it counts as failed and the chat offers a retry.
const CHAT_LOAD_TIMEOUT_MS = 20_000;
const PREFETCH_TIMEOUT_MS = 5_000;
const PREFETCH_CLICK_GRACE_MS = 250;
// A config request the backend never answers would otherwise end the retries.
const CONFIG_ATTEMPT_TIMEOUT_MS = 10_000;
const DESKTOP_OLDER_MESSAGE_LIMIT = 60;
export const FRESH_CHAT_SNAPSHOT_TTL_MS = 1500;
const NO_CITATIONS: CitationSource[] = [];
const NO_OUTLINE: ChatOutlineEntry[] = [];

export interface ChatSnapshotSeed {
  /** Pre-mapped UI messages (e.g. sliced from the source chat on fork). */
  messages?: Message[];
  /** Raw backend server messages (e.g. from /acp/sessions/adopt); mapped via mapServerMessages. */
  rawMessages?: any[];
  config?: Partial<ChatConfig>;
  summary?: ChatSummary;
  title?: string;
  projectId?: string | null;
  pagination?: {
    messageOffset?: number;
    totalMessages?: number;
    hasMoreMessages?: boolean;
  };
  /** When true, also activates this chat immediately. */
  activate?: boolean;
}

export function shouldReuseFreshSnapshot(
  lastFetchedAt: number | undefined,
  now = Date.now(),
  ttlMs = FRESH_CHAT_SNAPSHOT_TTL_MS
): boolean {
  return (
    typeof lastFetchedAt === 'number' && now - lastFetchedAt >= 0 && now - lastFetchedAt < ttlMs
  );
}

export function sliceMessagesForFork(messages: Message[], messageIndex?: number): Message[] | null {
  if (messageIndex === undefined) return [...messages];
  let lastIncluded = -1;
  let sawRawIndex = false;
  for (let i = 0; i < messages.length; i++) {
    const endIdx = messages[i].raw_message_end_index;
    if (typeof endIdx === 'number') {
      sawRawIndex = true;
      if (endIdx <= messageIndex) {
        lastIncluded = i;
      }
    }
  }
  if (!sawRawIndex) return null;
  if (lastIncluded < 0) return [];
  return messages.slice(0, lastIncluded + 1);
}

export function upsertChatSummary(
  chats: ChatSummary[],
  summary: ChatSummary
): { chats: ChatSummary[]; inserted: boolean } {
  const existingIndex = chats.findIndex((c) => c.id === summary.id);
  if (existingIndex === -1) {
    return { chats: [summary, ...chats], inserted: true };
  }
  const next = [...chats];
  next[existingIndex] = { ...chats[existingIndex], ...summary };
  return { chats: next, inserted: false };
}

export function buildAdoptChatSnapshot(res: AdoptAcpSessionResponse): ChatSnapshotSeed | null {
  const hasMessages = Array.isArray(res.messages);
  const hasConfig = !!res.config;
  const hasSummary = !!res.chat_summary;
  if (!hasMessages && !hasConfig && !hasSummary) {
    return null;
  }
  const messageOffset = typeof res.message_offset === 'number' ? res.message_offset : 0;
  const totalMessages =
    typeof res.total_messages === 'number'
      ? res.total_messages
      : hasMessages
        ? messageOffset + res.messages!.length
        : undefined;
  const hasMoreMessages =
    typeof res.has_more_messages === 'boolean' ? res.has_more_messages : messageOffset > 0;
  return {
    rawMessages: hasMessages ? res.messages : undefined,
    config: res.config
      ? {
          ...res.config,
          ...(res.config_options ? { acp_config_options: res.config_options } : {}),
        }
      : undefined,
    summary: res.chat_summary,
    title: res.chat_summary?.title ?? res.title,
    projectId: res.chat_summary?.projectId,
    pagination: hasMessages
      ? {
          messageOffset,
          totalMessages,
          hasMoreMessages,
        }
      : undefined,
  };
}

interface ChatPaginationState {
  messageOffset: number;
  totalMessages: number;
  hasMoreMessages: boolean;
  loadingOlder: boolean;
}

export interface InFlightChatLoadMeta {
  chatId: string;
  aborted: boolean;
  serverWins: boolean;
  etagVersionAtStart: number;
}

export function shouldReuseInFlightChatLoad(
  inFlight: InFlightChatLoadMeta | null,
  request: {
    chatId: string;
    currentChatId: string | null;
    serverWins: boolean;
    etagVersionAtStart: number;
    replaceInFlight?: boolean;
    throwOnError?: boolean;
  }
): boolean {
  if (!inFlight || inFlight.aborted) return false;
  if (inFlight.chatId !== request.chatId) return false;
  if (request.currentChatId !== request.chatId) return false;
  if (request.replaceInFlight || request.throwOnError) return false;
  if (request.serverWins && !inFlight.serverWins) return false;
  return inFlight.etagVersionAtStart === request.etagVersionAtStart;
}

export function shouldAcceptAdvancedWindow(
  existing: Message[],
  windowAdvanced: boolean,
  rollbackExpected: boolean
): boolean {
  if (!windowAdvanced || rollbackExpected) return false;
  const lastLocal = existing[existing.length - 1];
  const hasUnsavedOptimisticUser =
    !!lastLocal && lastLocal.role === 'user' && typeof lastLocal.raw_message_end_index !== 'number';
  return !hasUnsavedOptimisticUser;
}

export function mergePaginatedTail(
  existing: Message[],
  tailMapped: Message[],
  baseOffset: number,
  prevPagination: { messageOffset: number; totalMessages: number } | undefined,
  options: { rollbackExpected: boolean; serverTotal: number }
): { messages: Message[]; effectiveOffset: number; windowAdvanced: boolean } {
  const serverTruncated = !!prevPagination && options.serverTotal < prevPagination.totalMessages;
  if (baseOffset <= 0 || options.rollbackExpected || serverTruncated) {
    return { messages: tailMapped, effectiveOffset: baseOffset, windowAdvanced: false };
  }
  // Only preserve a cached prefix when the existing loaded window reaches the
  // new tail boundary without a gap; otherwise discard the stale prefix and
  // reset the pagination cursor so scrolling up can fetch the intervening range.
  const maxCachedRawEnd = existing.reduce(
    (max, m) =>
      typeof m.raw_message_end_index === 'number' && m.raw_message_end_index > max
        ? m.raw_message_end_index
        : max,
    0
  );
  const contiguousWithTail =
    maxCachedRawEnd >= baseOffset ||
    (!!prevPagination && prevPagination.totalMessages >= baseOffset && maxCachedRawEnd > 0);
  if (!contiguousWithTail) {
    return {
      messages: tailMapped,
      effectiveOffset: baseOffset,
      windowAdvanced: existing.length > 0 && baseOffset > maxCachedRawEnd,
    };
  }
  const prefix = existing.filter(
    (m) => typeof m.raw_message_end_index === 'number' && m.raw_message_end_index <= baseOffset
  );
  if (prefix.length === 0) {
    return {
      messages: tailMapped,
      effectiveOffset: baseOffset,
      windowAdvanced: existing.length > 0 && baseOffset > maxCachedRawEnd,
    };
  }
  const effectiveOffset = prevPagination
    ? Math.min(prevPagination.messageOffset, baseOffset)
    : baseOffset;
  return { messages: [...prefix, ...tailMapped], effectiveOffset, windowAdvanced: false };
}

export function mapServerMessages(serverMessages: any[], baseOffset = 0): Message[] {
  // 100% Backend Authored: backend is ALWAYS the source of truth for ALL chats.
  // Map backend JSON (which includes strict tool_calls arrays and 'tool' roles)
  // into the legacy HTML `<details>` string blocks that the UI parser expects.
  // Match recovery drafts before tool continuations change the response content.
  // Keep the original array indices (+ baseOffset) for forks and file-change references.
  const visibleServerMessages = new Set(hideStreamingDrafts(serverMessages, false));
  const mappedMessages: Message[] = [];

  let currentAssistant: Partial<Message> | null = null;
  // True while the currentAssistant had tool_calls but hasn't yet received
  // a follow-up assistant message (the final-text continuation of that turn).
  // Reset to false once the continuation arrives so the NEXT assistant is a
  // new independent bubble (e.g. a wakeup turn).
  let awaitingToolContinuation = false;

  for (const [serverMessageIndex, msg] of serverMessages.entries()) {
    if (!visibleServerMessages.has(msg)) continue;
    const rawEndIndex = baseOffset + serverMessageIndex + 1;
    if (msg.role === 'user') {
      // Empty user rows are tool-resume continuations (system-reminder injected
      // by the backend, then stripped to empty). Drop them — they don't represent
      // a real turn and must not flush the assistant buffer or act as boundaries.
      if (!(msg.content || '').trim() && !msg.images?.length && !msg.files?.length) {
        continue;
      }
      if (currentAssistant) {
        mappedMessages.push(currentAssistant as Message);
        currentAssistant = null;
      }
      awaitingToolContinuation = false;
      mappedMessages.push({
        ...msg,
        raw_message_end_index: rawEndIndex,
      });
    } else if (msg.role === 'system_triggered' || msg.role === 'trigger') {
      // 'trigger' is the legacy name; normalize to 'system_triggered' so the
      // rest of the render pipeline only needs to handle one role.
      if (currentAssistant) {
        mappedMessages.push(currentAssistant as Message);
        currentAssistant = null;
      }
      awaitingToolContinuation = false;
      mappedMessages.push({
        ...msg,
        role: 'system_triggered',
        raw_message_end_index: rawEndIndex,
      } as Message);
    } else if (msg.role === 'assistant') {
      if (!currentAssistant) {
        currentAssistant = {
          ...msg,
          content: msg.content || '',
          raw_message_end_index: rawEndIndex,
        };
        awaitingToolContinuation = false;
      } else if (
        // The live rail replaces a draft independently of settled history.
        !isStreamingDraftMessage(msg) &&
        (awaitingToolContinuation ||
          currentAssistant.parts?.some(
            (part) =>
              part.type === 'tool' &&
              part.toolCallId &&
              msg._resumed_tool_call_ids?.includes(part.toolCallId)
          ))
      ) {
        // This assistant message is the final-text continuation of the
        // preceding tool-call turn — merge it into the same bubble.
        if (msg.content) {
          currentAssistant.content =
            (currentAssistant.content ? currentAssistant.content + '\n\n' : '') + msg.content;
        }
        if (Array.isArray(msg.parts) && msg.parts.length > 0) {
          currentAssistant.parts = [
            ...((currentAssistant.parts as any[] | undefined) || []),
            ...msg.parts,
          ];
        }
        currentAssistant.raw_message_end_index = rawEndIndex;
        awaitingToolContinuation = false;
      } else {
        // Independent assistant turn (e.g. wakeup) — new bubble.
        mappedMessages.push(currentAssistant as Message);
        currentAssistant = {
          ...msg,
          content: msg.content || '',
          raw_message_end_index: rawEndIndex,
        };
        awaitingToolContinuation = false;
      }
      noteTurnActivity(currentAssistant!, msg.timestamp, msg);
      awaitingToolContinuation = hasToolContinuation(msg);
      if (msg.tool_calls && Array.isArray(msg.tool_calls)) {
        msg.tool_calls.forEach((tc: any) => {
          const args = escapeHtml(
            typeof tc.function.arguments === 'string'
              ? tc.function.arguments
              : JSON.stringify(tc.function.arguments)
          );
          const stateAttr =
            tc.state === 'approval-requested' ? ' data-approval-state="pending"' : '';
          const idAttr = tc.id ? ` data-approval-id="${escapeHtml(tc.id)}"` : '';
          currentAssistant!.content += `\n<details data-tool-call-id="${escapeHtml(tc.id ?? '')}"${idAttr}${stateAttr}><summary>🔧 ${escapeHtml(tc.function.name)}</summary>\n<pre><code class="language-json">${args}</code></pre>\n</details>\n`;
        });
        awaitingToolContinuation = true;
      }
    } else if (msg.role === 'tool') {
      if (!currentAssistant) {
        currentAssistant = {
          role: 'assistant',
          content: '',
          raw_message_end_index: rawEndIndex,
        };
      }
      currentAssistant.content += `\n<details data-tool-call-id="${escapeHtml(msg.tool_call_id ?? '')}"><summary>📦 ${escapeHtml(msg.name ?? '')}</summary>\n<pre><code class="language-text">${escapeHtml(msg.content ?? '')}</code></pre>\n</details>\n`;
      currentAssistant.raw_message_end_index = rawEndIndex;
      noteTurnActivity(currentAssistant!, msg.timestamp, msg);
      awaitingToolContinuation = true;
    } else {
      if (currentAssistant) {
        mappedMessages.push(currentAssistant as Message);
        currentAssistant = null;
      }
      awaitingToolContinuation = false;
      mappedMessages.push({
        ...msg,
        raw_message_end_index: rawEndIndex,
      });
    }
  }
  if (currentAssistant) {
    mappedMessages.push(currentAssistant as Message);
  }
  return mappedMessages;
}

interface ChatStreamingContextValue {
  messages: Message[];
  isStreaming: boolean;
  activeStreamingChatId: string | null;
  /** Every cached chat's messages, keyed like the store's cache; read through `messagesForChat`. */
  messagesByChat: Record<string, Message[]>;
  configByChat: Record<string, ChatConfig>;
  failedChatLoads: ReadonlySet<string>;
  paginationByChat: Record<string, ChatPaginationState>;
  earlierCitationsByChat: Record<string, CitationSource[]>;
  earlierOutlineByChat: Record<string, ChatOutlineEntry[]>;
}

type LoadedChatMetadata = Record<string, Pick<Chat, 'title' | 'projectId'>>;

interface ChatCoreContextValue {
  streamCheckpoints: StreamCheckpoints;
  loadedChatMetadata: LoadedChatMetadata;
  config: ChatConfig;
  setConfig: (c: ChatConfig | ((prev: ChatConfig) => ChatConfig)) => void;
  setChatConfigForId: (chatId: string, config: ChatConfig) => Promise<void>;
  /** Change one chat's config without touching the current chat's (a side panel's chat). */
  setConfigForChat: (chatId: string, config: ChatConfig) => void;
  addMessage: (m: Message, chatId?: string | null) => void;
  updateLastUserMessageImages: (images: any[], chatId?: string | null) => void;
  updateAssistantStreaming: (delta: string, chatId?: string | null) => void;
  backendConfig: ConfigOptions | null;
  refreshBackendConfig: () => Promise<void>;
  /** Run the waiting retry of the config listing now instead of after its backoff. */
  retryBackendConfigNow: () => void;
  newAssistantMessage: (chatId?: string | null) => void;
  resetChat: () => void;
  shouldResetNext: boolean;
  consumeResetFlag: () => void;
  setIsStreaming: (streaming: boolean, chatId?: string | null) => void;
  removeEmptyAssistantMessage: (chatId?: string | null) => void;
  currentChatId: string | null;
  /** Urgent chat id updated synchronously on click for immediate sidebar highlight. */
  selectedChatId: string | null;
  /** True once the current chat's messages have been fetched (or created locally). */
  currentChatMessagesLoaded: boolean;
  refreshingReply: boolean;
  /** True when the last attempt to fetch the current chat's messages failed. */
  currentChatLoadFailed: boolean;
  /** True when older server-side messages exist before the currently loaded window. */
  currentChatHasMoreMessages: boolean;
  /** True while fetching an older page of messages from the server. */
  currentChatLoadingOlderMessages: boolean;
  /** Citation sources from turns older than the currently loaded page. */
  currentChatEarlierCitations: CitationSource[];
  /** Minimap entries for turns older than the first loaded page. */
  currentChatEarlierOutline: ChatOutlineEntry[];
  /**
   * Fetch the next older page of messages from the server and prepend it, or,
   * given a raw end index, everything back to that message in one request.
   */
  loadOlderMessages: (chatId?: string | null, throughRawIndex?: number) => Promise<number>;
  /** Warm up an uncached chat in the background (e.g. on sidebar row hover). */
  prefetchChat: (chatId: string) => void;
  /** Atomically seed messages, config, pagination, metadata, and list summary for a chat. */
  seedChatSnapshot: (chatId: string, snapshot: ChatSnapshotSeed) => void;
  chats: ChatSummary[];
  pinnedChats: ChatSummary[];
  /** Archived chats are left out of `chats`; this counts them for the sidebar. */
  archivedCount: number;
  currentChatProjectId: string | null;
  loadingChats: boolean;
  refreshingChats: boolean;
  searchQuery: string;
  setSearchQuery: (query: string) => void;
  beginNewChat: () => void;
  createNewChat: () => Promise<string | null>;
  loadChat: (
    chatId: string,
    options?: {
      force?: boolean;
      authoritative?: boolean;
      trusted?: boolean;
      throwOnError?: boolean;
      validateBeforeSwitch?: boolean;
      /** Abort any in-flight load for the same chat instead of sharing it. */
      replaceInFlight?: boolean;
      /** Skip forcing a refetch if this chat already completed a fresh load at or after this timestamp (ms). */
      ifNotLoadedSince?: number;
      /** Fetch into the cache without making it the current chat (a side panel's chat). */
      background?: boolean;
      /** Skip blocking refetch when a fresh prefetched/seeded snapshot already exists. */
      preferFreshCache?: boolean;
    }
  ) => Promise<void>;
  saveCurrentChat: (skipRefresh?: boolean) => Promise<void>;
  finalSave: (chatId?: string | null) => Promise<void>;
  forceSaveNow: (chatId?: string | null) => Promise<void>;
  deleteChat: (chatId: string, options?: { cascade?: boolean }) => Promise<void>;
  renameChat: (chatId: string, title: string) => Promise<void>;
  chatTotal: number;
  chatKindTotals: ChatKindCounts;
  loadingMoreChats: boolean;
  refreshChatList: (searchQuery?: string, force?: boolean) => Promise<void>;
  refreshChatListSilently: (searchQuery?: string, force?: boolean) => Promise<void>;
  loadMoreChats: () => Promise<void>;
  updateChatTitleLocally: (chatId: string, title: string) => void;
  updateMessage: (index: number, update: Partial<Message>, chatId?: string | null) => void;
  truncateMessagesFrom: (fromIndex: number, chatId?: string | null) => void;
  markChatRollbackExpected: (chatId?: string | null) => void;
  setViewSwitcher?: (
    switcher: (view: 'chat' | 'memory' | 'mailbox' | 'artifacts' | 'skills') => void
  ) => void;
  switchToView?: (view: 'chat' | 'memory' | 'mailbox' | 'artifacts' | 'skills') => void;
  hideToolCalls: boolean;
  toggleHideToolCalls: () => void;
}

type ChatContextValue = ChatCoreContextValue & ChatStreamingContextValue;

const ChatCoreContext = createContext<ChatCoreContextValue | null>(null);
const ChatStreamingContext = createContext<ChatStreamingContextValue | null>(null);

const emptyChatKindCounts: ChatKindCounts = { you: 0, scheduled: 0, all: 0 };

const defaultConfig: ChatConfig = {
  model: '',
  agent: '',
  tools: [],
  mcp_urls: [],
  mcp_enabled: {},
  sandbox_enabled: true, // Default to true to match backend
  permission_mode: 'auto',
};

const UNSAVED_CHAT_KEY = '__unsaved__';
const LAST_CONFIG_KEY = 'suzent_last_config';
const keyForChat = (chatId: string | null) => chatId ?? UNSAVED_CHAT_KEY;

const stripReusableConfig = (config: ChatConfig): ChatConfig => {
  const reusable = { ...config } as Record<string, unknown>;
  [
    // Host paths are machine-specific: a volume mounted on one device is
    // meaningless (and shows as `missing`) on another, so never carry them
    // into a new chat.
    'sandbox_volumes',
    'tool_approval_policy',
    // A denial is a decision about one chat, not a default for the next.
    'denied_tools',
    'permission_policies',
    'permission_mode',
    'heartbeat_enabled',
    'heartbeat_interval_minutes',
    'heartbeat_instructions',
    'heartbeat_last_run_at',
    'platform',
    'sender_id',
    'target_id',
    'cron_job_id',
    'parent_chat_id',
    'forked_from_chat_id',
    'forked_from_chat_title',
    'forked_from_message_index',
    'runtime',
    'acp_agent_id',
    'acp_agent_name',
    'acp_session_id',
    'acp_cwd',
    'acp_config_options',
    'acp_fork_context',
  ].forEach((key) => delete reusable[key]);
  return reusable as unknown as ChatConfig;
};

/**
 * Resolve the config to seed into a freshly forked chat.
 *
 * When the backend returns `serverConfig`, treat it as authoritative so keys
 * stripped server-side (such as `runtime`, `acp_agent_id`, and `acp_session_id`)
 * are never resurrected from the source chat. Only when talking to an older
 * backend that omits `config` do we construct a stripped local fallback.
 */
export function resolveForkSeedConfig(params: {
  sourceConfig: ChatConfig;
  serverConfig?: Partial<ChatConfig> | null;
  sourceChatId: string;
  sourceChatTitle?: string;
  messageIndex?: number;
  targetRuntime?: 'native' | 'acp';
  targetModel?: string;
  targetAcpAgentId?: string;
  targetAcpAgentName?: string;
}): Partial<ChatConfig> {
  if (params.serverConfig) {
    return { ...params.serverConfig };
  }
  const reusable = stripReusableConfig(params.sourceConfig) as unknown as Record<string, unknown>;
  [
    'unread_count',
    'isolation',
    'worktree_path',
    'worktree_branch',
    'worktree_repo_root',
    'worktree_base_commit',
    'worktree_created_at',
    'worktree_cleaned_at',
  ].forEach((key) => delete reusable[key]);

  const fallback: Partial<ChatConfig> = {
    ...(reusable as Partial<ChatConfig>),
    forked_from_chat_id: params.sourceChatId,
    forked_from_chat_title: params.sourceChatTitle,
    forked_from_message_index: params.messageIndex,
  };
  if (params.targetRuntime === 'native') {
    fallback.runtime = 'native';
    if (params.targetModel) fallback.model = params.targetModel;
  } else if (params.targetRuntime === 'acp') {
    fallback.runtime = 'acp';
    if (params.targetAcpAgentId) {
      fallback.acp_agent_id = params.targetAcpAgentId;
      fallback.acp_agent_name = params.targetAcpAgentName ?? params.targetAcpAgentId;
    }
  } else if (params.targetModel) {
    fallback.model = params.targetModel;
  }
  return fallback;
}

/** Union the always-equipped tools into a selection.
 *
 * The server floors them anyway, so this is about the UI telling the truth: a
 * preference saved before a tool became builtin would otherwise show it off
 * while the agent holds it.
 */
const withBuiltinTools = (tools: string[] | undefined, backendDefaults: ConfigOptions): string[] =>
  Array.from(new Set([...(tools ?? []), ...(backendDefaults.builtinTools ?? [])]));

/** Build a ChatConfig from user preferences and backend defaults. */
const buildConfigFromPreferences = (
  prefs: ConfigOptions['userPreferences'],
  backendDefaults: ConfigOptions
): ChatConfig => ({
  // No fallback to models[0]: with no provider configured that is just the
  // alphabetically first catalog model (Claude Haiku), which the user cannot call.
  model: prefs?.model || backendDefaults.defaultModel || '',
  agent: prefs?.agent || backendDefaults.agents[0] || '',
  tools: withBuiltinTools(prefs?.tools || backendDefaults.defaultTools, backendDefaults),
  memory_enabled: prefs?.memory_enabled,
  thinking: normalizeThinkingEffort(prefs?.thinking),
  sandbox_enabled: prefs?.sandbox_enabled ?? backendDefaults.sandboxEnabled ?? true,
  // Mounted folders belong to one chat (project folders are added by the
  // backend), so a new chat never starts with another chat's mounts.
  sandbox_volumes: [],
  permission_mode: backendDefaults.defaultPermissionMode ?? 'auto',
  mcp_urls: [],
  mcp_enabled: {},
});

const hydrateChatConfig = (
  chatConfig: ChatConfig | undefined,
  fallbackConfig: ChatConfig
): ChatConfig => {
  const savedConfig: Partial<ChatConfig> = chatConfig ?? {};
  return {
    ...fallbackConfig,
    ...savedConfig,
    model: savedConfig.model || fallbackConfig.model,
    agent: savedConfig.agent || fallbackConfig.agent,
    tools: savedConfig.tools ?? fallbackConfig.tools,
    memory_enabled: savedConfig.memory_enabled ?? fallbackConfig.memory_enabled,
    thinking: normalizeThinkingEffort(savedConfig.thinking ?? fallbackConfig.thinking),
    sandbox_enabled: savedConfig.sandbox_enabled ?? fallbackConfig.sandbox_enabled,
    sandbox_volumes: savedConfig.sandbox_volumes ?? fallbackConfig.sandbox_volumes,
    permission_mode: normalizePermissionMode(
      savedConfig.permission_mode ?? fallbackConfig.permission_mode
    ),
    mcp_urls: savedConfig.mcp_urls ?? fallbackConfig.mcp_urls,
    mcp_enabled: savedConfig.mcp_enabled ?? fallbackConfig.mcp_enabled,
  };
};

/** Extract the preference fields we track for dirty-checking. */
const extractSavedPreferences = (prefs: ConfigOptions['userPreferences']) => ({
  model: prefs?.model ?? '',
  agent: prefs?.agent ?? '',
  tools: prefs?.tools ?? [],
  memory_enabled: prefs?.memory_enabled,
  thinking: normalizeThinkingEffort(prefs?.thinking),
  sandbox_enabled: prefs?.sandbox_enabled,
});

const configsEqual = (a?: ChatConfig | null, b?: ChatConfig | null): boolean => {
  if (a === b) return true;
  if (!a || !b) return false;
  const arrayEqual = (left?: string[], right?: string[]) => {
    const l = left ?? [];
    const r = right ?? [];
    if (l.length !== r.length) return false;
    return l.every((value, index) => value === r[index]);
  };
  const mcpUrlsEqual = (
    left?: string[] | Record<string, string>,
    right?: string[] | Record<string, string>
  ) => {
    if (left === right) return true;
    if (!left || !right) return false;

    // Check if both are arrays
    const isLeftArray = Array.isArray(left);
    const isRightArray = Array.isArray(right);

    if (isLeftArray && isRightArray) {
      return arrayEqual(left as string[], right as string[]);
    }

    // Check if both are objects (records)
    if (!isLeftArray && !isRightArray) {
      const l = left as Record<string, string>;
      const r = right as Record<string, string>;
      const lKeys = Object.keys(l).sort();
      const rKeys = Object.keys(r).sort();

      if (!arrayEqual(lKeys, rKeys)) return false;
      return lKeys.every((key) => l[key] === r[key]);
    }

    // Mismatched types
    return false;
  };

  const recordEqual = (left?: Record<string, unknown>, right?: Record<string, unknown>) => {
    if (left === right) return true;
    const l = left ?? {};
    const r = right ?? {};
    const lKeys = Object.keys(l).sort();
    const rKeys = Object.keys(r).sort();
    if (!arrayEqual(lKeys, rKeys)) return false;
    return lKeys.every((key) => l[key] === r[key]);
  };

  return (
    a.model === b.model &&
    a.agent === b.agent &&
    arrayEqual(a.tools, b.tools) &&
    arrayEqual(a.denied_tools, b.denied_tools) &&
    mcpUrlsEqual(a.mcp_urls, b.mcp_urls) &&
    // Chat-scoped fields that affect a turn must be compared too, otherwise a
    // mid-chat change (e.g. mounting a folder via the working-dir picker) is
    // treated as a no-op and never persisted to the chat's config — leaving the
    // backend with stale sandbox_volumes / permissions for the next turn.
    a.sandbox_enabled === b.sandbox_enabled &&
    arrayEqual(a.sandbox_volumes, b.sandbox_volumes) &&
    a.memory_enabled === b.memory_enabled &&
    a.thinking === b.thinking &&
    a.permission_mode === b.permission_mode &&
    recordEqual(a.mcp_enabled, b.mcp_enabled) &&
    recordEqual(a.tool_approval_policy, b.tool_approval_policy) &&
    a.acp_agent_id === b.acp_agent_id &&
    a.acp_agent_name === b.acp_agent_name &&
    a.acp_session_id === b.acp_session_id
  );
};

const arraysEqual = (a?: string[], b?: string[]): boolean => {
  const l = a ?? [];
  const r = b ?? [];
  if (l.length !== r.length) return false;
  return l.every((v, i) => v === r[i]);
};

interface SavedPreferences {
  model?: string;
  agent?: string;
  tools?: string[];
  memory_enabled?: boolean;
  thinking?: ThinkingEffort;
  sandbox_enabled?: boolean;
}

const preferencesEqual = (a: SavedPreferences | null, b: SavedPreferences | null): boolean => {
  if (a === b) return true;
  if (!a || !b) return false;
  return (
    a.model === b.model &&
    a.agent === b.agent &&
    arraysEqual(a.tools, b.tools) &&
    a.memory_enabled === b.memory_enabled &&
    a.thinking === b.thinking &&
    a.sandbox_enabled === b.sandbox_enabled
  );
};

export const ChatProvider: React.FC<{ children: React.ReactNode; enabled?: boolean }> = ({
  children,
  enabled = true,
}) => {
  // Read the user's currently-selected project so newly-created chats land there.
  // Must be wrapped in ProjectProvider (see App.tsx).
  const { currentProjectId, projects } = useProjects();
  const currentProjectIdRef = useRef<string | null>(currentProjectId);
  useEffect(() => {
    currentProjectIdRef.current = currentProjectId;
  }, [currentProjectId]);
  const [messagesByChat, setMessagesByChat] = useState<Record<string, Message[]>>({
    [UNSAVED_CHAT_KEY]: [],
  });
  const [configByChat, setConfigByChat] = useState<Record<string, ChatConfig>>({
    [UNSAVED_CHAT_KEY]: defaultConfig,
  });
  const [paginationByChat, setPaginationByChat] = useState<Record<string, ChatPaginationState>>({});
  const paginationByChatRef = useRef<Record<string, ChatPaginationState>>(paginationByChat);
  paginationByChatRef.current = paginationByChat;
  const [earlierCitationsByChat, setEarlierCitationsByChat] = useState<
    Record<string, CitationSource[]>
  >({});
  const [earlierOutlineByChat, setEarlierOutlineByChat] = useState<
    Record<string, ChatOutlineEntry[]>
  >({});
  const olderLoadInFlightRef = useRef<Set<string>>(new Set());
  const prefetchControllerRef = useRef<{
    chatId: string;
    controller: AbortController;
    promise: Promise<void>;
  } | null>(null);
  const [config, setConfigState] = useState<ChatConfig>(defaultConfig);
  const [backendConfig, setBackendConfig] = useState<ConfigOptions | null>(null);
  // Read from callbacks that must not be rebuilt whenever the listing changes.
  const backendConfigRef = useRef<ConfigOptions | null>(null);
  backendConfigRef.current = backendConfig;
  // Models we have already refetched the listing for, so an unlisted model
  // (an ACP agent, a disabled provider) costs one request, not one per load.
  const refetchedForModelsRef = useRef<Set<string>>(new Set());
  const [shouldResetNext, setShouldResetNext] = useState(false);
  const [isStreaming, setIsStreamingState] = useState(false);
  const [activeStreamingChatId, setActiveStreamingChatId] = useState<string | null>(null);
  const activeStreamingChatIdRef = useRef<string | null>(null); // Ref for synchronous access
  const [currentChatId, setCurrentChatId] = useState<string | null>(null);
  const [selectedChatId, setSelectedChatId] = useState<string | null>(null);
  // Read after a load's fetch resolves, so a slower load for a chat the user
  // already left cannot overwrite the active chat's title or config.
  // Synced from `selectedChatId` (the urgent target) rather than `currentChatId`
  // so an urgent render preceding a `startTransition` commit never reverts the ref.
  const currentChatIdRef = useRef<string | null>(selectedChatId);
  currentChatIdRef.current = selectedChatId;
  const [currentChatTitle, setCurrentChatTitle] = useState<string>('New Chat');
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [pinnedChats, setPinnedChats] = useState<ChatSummary[]>([]);
  const [archivedCount, setArchivedCount] = useState(0);
  const [loadedChatMetadata, setLoadedChatMetadata] = useState<LoadedChatMetadata>({});
  const loadedChatMetadataRef = useRef<LoadedChatMetadata>(loadedChatMetadata);
  loadedChatMetadataRef.current = loadedChatMetadata;
  const currentChatProjectId = currentChatId
    ? ((
        chats.find((chat) => chat.id === currentChatId) ??
        pinnedChats.find((chat) => chat.id === currentChatId)
      )?.projectId ??
      loadedChatMetadata[currentChatId]?.projectId ??
      null)
    : null;
  const [chatTotal, setChatTotal] = useState<number>(0);
  const [chatKindTotals, setChatKindTotals] = useState<ChatKindCounts>(emptyChatKindCounts);
  const [chatOffset, setChatOffset] = useState<number>(0);
  const chatOffsetRef = useRef<number>(0);
  // Keep refs in sync so refresh callbacks always see the latest offset values
  useEffect(() => {
    chatOffsetRef.current = chatOffset;
  }, [chatOffset]);
  const [loadingChats, setLoadingChats] = useState(false);
  const [streamCheckpoints] = useState(() => new StreamCheckpoints());
  const [loadingMoreChats, setLoadingMoreChats] = useState(false);
  const [refreshingChats, setRefreshingChats] = useState(false);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const chatsLoadedRef = useRef(false);
  const refreshInFlightRef = useRef(false);
  const lastRefreshAtRef = useRef(0);
  const searchRequestIdRef = useRef(0);
  const chatCreationPromiseRef = useRef<Promise<string | null> | null>(null);
  const saveTimeoutsRef = useRef<Record<string, NodeJS.Timeout>>({});
  const rollbackExpectedChatIdsRef = useRef<Set<string>>(new Set());
  const chatEtagsRef = useRef<Map<string, string>>(new Map());
  const chatEtagVersionRef = useRef<Map<string, number>>(new Map());
  const lastLoadCompletedAtRef = useRef<Map<string, number>>(new Map());
  const invalidateChatEtag = useCallback((chatId: string | null | undefined) => {
    if (!chatId) return;
    chatEtagsRef.current.delete(chatId);
    lastLoadCompletedAtRef.current.delete(chatId);
    chatEtagVersionRef.current.set(chatId, (chatEtagVersionRef.current.get(chatId) ?? 0) + 1);
  }, []);
  const activeLoadRef = useRef<{
    chatId: string;
    controller: AbortController;
    promise: Promise<void>;
    serverWins: boolean;
    etagVersionAtStart: number;
  } | null>(null);
  const lastFetchedAtRef = useRef<Map<string, number>>(new Map());
  const backgroundLoadControllersRef = useRef<Map<string, AbortController>>(new Map());
  const messagesByChatRef = useRef(messagesByChat);
  const configByChatRef = useRef(configByChat);
  const viewSwitcherRef = useRef<
    ((view: 'chat' | 'memory' | 'mailbox' | 'artifacts' | 'skills') => void) | null
  >(null);
  const [hideToolCalls, setHideToolCalls] = useState(() => {
    try {
      const stored = localStorage.getItem('suzent_hide_tool_calls');
      return stored === null ? true : stored === 'true';
    } catch {
      return true;
    }
  });
  const toggleHideToolCalls = useCallback(() => {
    setHideToolCalls((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('suzent_hide_tool_calls', String(next));
      } catch {
        // Persisting this display preference is best effort.
      }
      return next;
    });
  }, []);
  const lastSavedPreferencesRef = useRef<{
    model: string;
    agent: string;
    tools: string[];
    memory_enabled?: boolean;
    sandbox_enabled?: boolean;
  } | null>(null);

  // Keep refs in sync with state
  useEffect(() => {
    messagesByChatRef.current = messagesByChat;
  }, [messagesByChat]);

  useEffect(() => {
    configByChatRef.current = configByChat;
  }, [configByChat]);

  const setViewSwitcher = useCallback(
    (switcher: (view: 'chat' | 'memory' | 'mailbox' | 'artifacts' | 'skills') => void) => {
      viewSwitcherRef.current = switcher;
    },
    []
  );

  const switchToView = useCallback(
    (view: 'chat' | 'memory' | 'mailbox' | 'artifacts' | 'skills') => {
      if (viewSwitcherRef.current) {
        viewSwitcherRef.current(view);
      }
    },
    []
  );

  const getMessagesForChat = useCallback(
    (chatId: string | null) => {
      const key = keyForChat(chatId);
      return messagesByChat[key] ?? [];
    },
    [messagesByChat]
  );

  const computeDefaultConfig = useCallback((): ChatConfig => {
    // First priority: user preferences from backend database
    if (backendConfig && backendConfig.userPreferences) {
      const prefs = backendConfig.userPreferences;
      lastSavedPreferencesRef.current = extractSavedPreferences(prefs);
      return buildConfigFromPreferences(prefs, backendConfig);
    }

    // Second priority: load last used config from localStorage
    try {
      const saved = localStorage.getItem(LAST_CONFIG_KEY);
      if (saved) {
        const parsed: ChatConfig = JSON.parse(saved);
        // Validate that the saved config is compatible with current backend options
        if (backendConfig) {
          const isModelValid = backendConfig.models.includes(parsed.model);
          const isAgentValid = backendConfig.agents.includes(parsed.agent);
          if (isModelValid && isAgentValid) {
            // Ensure chat-scoped state is never inherited from localStorage.
            return {
              ...stripReusableConfig(parsed),
              tools: withBuiltinTools(parsed.tools, backendConfig),
              permission_mode: backendConfig.defaultPermissionMode ?? 'auto',
            };
          }
        }
      }
    } catch (e) {
      console.warn('Failed to load last config from localStorage:', e);
    }

    // Fallback to backend defaults
    if (backendConfig) {
      return {
        model: backendConfig.defaultModel || '',
        agent: backendConfig.agents[0] || '',
        tools: withBuiltinTools(backendConfig.defaultTools, backendConfig),
        sandbox_enabled: backendConfig.sandboxEnabled ?? true,
        permission_mode: backendConfig.defaultPermissionMode ?? 'auto',
        mcp_urls: [],
        mcp_enabled: {},
      };
    }
    return defaultConfig;
  }, [backendConfig]);
  // A chat load outlives the render that started it: the backend's config
  // listing can land while it is in flight, and the load must fill the chat's
  // config from that listing, not from the empty defaults it started with.
  const computeDefaultConfigRef = useRef(computeDefaultConfig);
  computeDefaultConfigRef.current = computeDefaultConfig;

  const beginNewChat = useCallback(() => {
    const defaultConfig = computeDefaultConfig();
    const fallbackConfig = {
      ...defaultConfig,
      permission_mode: config.permission_mode ?? defaultConfig.permission_mode,
    };
    currentChatIdRef.current = null;
    setSelectedChatId(null);
    setCurrentChatId(null);
    setCurrentChatTitle('New Chat');
    setShouldResetNext(true);
    setMessagesByChat((prev) => ({ ...prev, [UNSAVED_CHAT_KEY]: [] }));
    setConfigByChat((prev) => ({ ...prev, [UNSAVED_CHAT_KEY]: fallbackConfig }));
    setConfigState(fallbackConfig);
  }, [computeDefaultConfig, config.permission_mode]);

  const setMessagesForChat = useCallback(
    (chatId: string | null, updater: Message[] | ((prev: Message[]) => Message[])) => {
      const key = keyForChat(chatId);
      setMessagesByChat((prev) => {
        const previous = prev[key] ?? [];
        const next =
          typeof updater === 'function'
            ? (updater as (prev: Message[]) => Message[])(previous)
            : updater;
        if (next === previous) return prev;
        if (chatId) invalidateChatEtag(chatId);

        // Only update sidebar summary if we're not actively streaming for this chat
        // This prevents constant re-renders during streaming
        // Use ref for synchronous access to avoid timing issues with state updates
        if (chatId && chatId !== activeStreamingChatIdRef.current) {
          setChats((current) => {
            const index = current.findIndex((c) => c.id === chatId);
            if (index === -1) return current;
            const updated = [...current];
            const summary = updated[index];
            updated[index] = {
              ...summary,
              messageCount: next.length,
              lastMessage: next.length
                ? next[next.length - 1].content
                    .replace(/<details\b[^>]*>[\s\S]*?<\/details>/gi, '')
                    .replace(/<[^>]+>/g, '')
                    .trim()
                    .slice(0, 100)
                : undefined,
              updatedAt: new Date().toISOString(),
            };
            return updated;
          });
        }

        return { ...prev, [key]: next };
      });
    },
    []
  ); // No dependencies needed since we use ref

  const messages = useMemo(
    () => getMessagesForChat(currentChatId),
    [getMessagesForChat, currentChatId]
  );
  const currentChatMessagesLoaded = keyForChat(currentChatId) in messagesByChat;
  const [replyRefresh, setReplyRefresh] = useState<{ chatId: string } | null>(null);
  const refreshingReply = replyRefresh?.chatId === currentChatId && hasUnfinishedReply(messages);
  const currentChatKey = keyForChat(currentChatId);
  const currentChatPagination = paginationByChat[currentChatKey];
  const currentChatHasMoreMessages = !!currentChatPagination?.hasMoreMessages;
  const currentChatLoadingOlderMessages = !!currentChatPagination?.loadingOlder;
  const currentChatEarlierCitations = earlierCitationsByChat[currentChatKey] ?? NO_CITATIONS;
  const currentChatEarlierOutline = earlierOutlineByChat[currentChatKey] ?? NO_OUTLINE;
  const [failedChatLoads, setFailedChatLoads] = useState<ReadonlySet<string>>(new Set());
  const currentChatLoadFailed = !!currentChatId && failedChatLoads.has(currentChatId);
  const markChatLoad = useCallback((chatId: string, failed: boolean) => {
    setFailedChatLoads((prev) => {
      if (prev.has(chatId) === failed) return prev;
      const next = new Set(prev);
      if (failed) next.add(chatId);
      else next.delete(chatId);
      return next;
    });
  }, []);

  // Fetch backend config with retry logic.
  //
  // `applyDefaults` decides whether the listing also (re)initializes the active
  // chat config from user preferences. That is right on mount and after a
  // settings change, and wrong for a refresh triggered mid-session: the fetch
  // resolves after a chat's own config was installed, so applying defaults there
  // would silently switch the open chat's model and tools — and the next message
  // would run with them.
  const pendingConfigRetryRef = useRef<{ timer: number; run: () => void } | null>(null);
  const inFlightConfigRef = useRef<{ controller: AbortController; retryNow: boolean } | null>(null);
  const fetchConfigWithRetry = useCallback(
    async (attempt = 1, maxAttempts = 5, applyDefaults = true) => {
      const scheduleRetry = (delay: number) => {
        const run = () => {
          pendingConfigRetryRef.current = null;
          void fetchConfigWithRetry(attempt + 1, maxAttempts, applyDefaults);
        };
        pendingConfigRetryRef.current = { timer: window.setTimeout(run, delay), run };
      };
      const controller = new AbortController();
      const deadline = abortAfter(controller, CONFIG_ATTEMPT_TIMEOUT_MS);
      const inFlight = { controller, retryNow: false };
      inFlightConfigRef.current = inFlight;
      try {
        // no-store: the browser holds a cacheable GET back while an identical one
        // is in flight, so a hung attempt would also hang the one meant to replace it.
        const res = await fetch(`${getApiBase()}/config`, {
          signal: controller.signal,
          cache: 'no-store',
        });
        if (res.ok) {
          const data: ConfigOptions = await res.json();

          setBackendConfig(data);
          markProviderModelsSuperseded();
          // Align memory user id with backend-provided userId if present
          try {
            if (data.userId) {
              // Lazy import to avoid circulars; memory hook standalone
              const { useMemory } = await import('./useMemory');
              useMemory.getState().setUserId(data.userId);
            }
          } catch (e) {
            console.warn('Failed to set memory userId from backend config:', e);
          }

          // Build initial config from user preferences or backend defaults
          const firstConfig: ChatConfig = buildConfigFromPreferences(data.userPreferences, data);

          // Track saved preferences to avoid re-saving on initial load
          if (data.userPreferences) {
            lastSavedPreferencesRef.current = extractSavedPreferences(data.userPreferences);
          }

          if (applyDefaults) {
            setConfigState(firstConfig);
            setConfigByChat((prev) => ({ ...prev, [UNSAVED_CHAT_KEY]: firstConfig }));
          }
        } else if (attempt < maxAttempts) {
          // Backend not ready, retry with exponential backoff
          const delay = Math.min(1000 * Math.pow(2, attempt - 1), 5000);
          console.log(
            `Backend not ready (${res.status}), retrying in ${delay}ms... (attempt ${attempt}/${maxAttempts})`
          );
          scheduleRetry(delay);
        } else {
          console.error(
            'Failed to fetch config after',
            maxAttempts,
            'attempts:',
            res.status,
            res.statusText
          );
        }
      } catch (error) {
        if (inFlight.retryNow) {
          scheduleRetry(0);
          return;
        }
        if (attempt < maxAttempts) {
          // Network error, retry with exponential backoff
          const delay = Math.min(1000 * Math.pow(2, attempt - 1), 5000);
          console.log(
            `Error fetching config, retrying in ${delay}ms... (attempt ${attempt}/${maxAttempts})`
          );
          scheduleRetry(delay);
        } else {
          console.error('Error fetching config after', maxAttempts, 'attempts:', error);
        }
      } finally {
        deadline.clear();
        if (inFlightConfigRef.current === inFlight) inFlightConfigRef.current = null;
      }
    },
    []
  );

  const retryBackendConfigNow = useCallback(() => {
    const pending = pendingConfigRetryRef.current;
    if (pending) {
      window.clearTimeout(pending.timer);
      pendingConfigRetryRef.current = null;
      pending.run();
      return;
    }
    // An attempt still waiting on the backend would hold the retry until it
    // times out, so drop it and ask again now.
    const inFlight = inFlightConfigRef.current;
    if (inFlight) {
      inFlight.retryNow = true;
      inFlight.controller.abort();
      return;
    }
    // Neither a retry timer nor an in-flight attempt is active (e.g. after a
    // cleanup or when refreshing an incomplete listing): start a fresh fetch.
    void fetchConfigWithRetry(1, Infinity, !backendConfigRef.current);
  }, [fetchConfigWithRetry]);

  useEffect(
    () => () => {
      if (pendingConfigRetryRef.current) {
        window.clearTimeout(pendingConfigRetryRef.current.timer);
        pendingConfigRetryRef.current = null;
      }
    },
    []
  );

  const refreshBackendConfig = useCallback(async () => {
    await fetchConfigWithRetry();
  }, [fetchConfigWithRetry]);

  // A chat with no model or agent stays behind its loading screen. Any config
  // that reaches the store that way (a load that began before the backend's
  // config listing arrived, say) is completed from the listing.
  useEffect(() => {
    if (!backendConfig) return;
    const defaults = computeDefaultConfig();
    if (!defaults.model && !defaults.agent) return;
    const complete = (chatConfig: ChatConfig): ChatConfig => {
      const nextModel = chatConfig.model || defaults.model;
      const nextAgent = chatConfig.agent || defaults.agent;
      if (nextModel === chatConfig.model && nextAgent === chatConfig.agent) return chatConfig;
      return {
        ...chatConfig,
        model: nextModel,
        agent: nextAgent,
      };
    };
    setConfigByChat((prev) => {
      let next: typeof prev | null = null;
      for (const [key, chatConfig] of Object.entries(prev)) {
        const completed = complete(chatConfig);
        if (completed !== chatConfig) (next ??= { ...prev })[key] = completed;
      }
      return next ?? prev;
    });
    setConfigState(complete);
  }, [backendConfig, computeDefaultConfig, config, configByChat]);

  // Fetch backend config once on mount. Nothing can be sent without it, so keep
  // trying for as long as the backend stays away.
  useEffect(() => {
    if (!enabled) return;
    fetchConfigWithRetry(1, Infinity);
  }, [enabled, fetchConfigWithRetry]);

  // The event bus sends a snapshot every time it (re)connects. A snapshot after
  // the first means the backend restarted, possibly with new tools, models or
  // MCP servers, so refetch the listing without touching the open chat's config.
  useEffect(() => {
    if (!enabled) return;
    let connected = false;
    return subscribeToBusPayloads((payload) => {
      if (payload?.event !== 'snapshot') return;
      if (connected) void fetchConfigWithRetry(1, 5, false);
      connected = true;
    });
  }, [enabled, fetchConfigWithRetry]);

  const refreshChatListInternal = useCallback(
    async (
      search?: string,
      options?: { silent?: boolean; force?: boolean },
      attempt = 1,
      maxAttempts = 5
    ) => {
      const silent = !!options?.silent;
      const force = !!options?.force;
      const isFirstLoad = !chatsLoadedRef.current;

      // Deduplicate overlapping non-initial refreshes to reduce repeated /chats traffic.
      // Skip throttle when force=true (e.g. search queries must always go through).
      // Do NOT update lastRefreshAtRef for forced requests so background consistency
      // refreshes (e.g. after deleteChat) are not accidentally suppressed.
      let requestId = 0;
      if (!isFirstLoad && !force) {
        const now = Date.now();
        if (refreshInFlightRef.current) return;
        if (now - lastRefreshAtRef.current < 3500) return;
        refreshInFlightRef.current = true;
        lastRefreshAtRef.current = now;
      } else if (!isFirstLoad && force) {
        // Assign a monotonically increasing ID; only apply the response if it's still latest.
        searchRequestIdRef.current += 1;
        requestId = searchRequestIdRef.current;
        // Reset offsets so the fetch covers only the first page for the new query
        chatOffsetRef.current = 0;
        setChatOffset(0);
      }

      if (isFirstLoad) {
        setLoadingChats(true);
      } else if (!silent) {
        setRefreshingChats(true);
      }
      const currentMessages = currentChatId ? getMessagesForChat(currentChatId) : null;
      try {
        const searchParam = search !== undefined ? search : searchQuery;
        const apiBase = getApiBase();
        // Re-fetch enough rows to cover what the user has already loaded via "load more"
        const limit = chatOffsetRef.current + 50;
        let url = `${apiBase}${resourcePaths.chats()}?limit=${limit}`;
        if (searchParam) url += `&search=${encodeURIComponent(searchParam)}`;
        const res = await fetch(url);
        if (res.ok) {
          // Discard stale forced-search responses that arrived out of order.
          if (force && requestId !== searchRequestIdRef.current) return;

          const data = await res.json();
          const serverList: ChatSummary[] = data.chats || [];
          setPinnedChats((prev) => stableList(prev, data.pinnedChats || []));
          setArchivedCount(data.archivedCount ?? 0);
          setChatTotal(data.total ?? serverList.length);
          const kindTotals: ChatKindCounts = data.kindCounts ?? {
            you: serverList.filter((chat) => (chat.platform || '').toLowerCase() !== 'cron').length,
            scheduled: serverList.filter((chat) => (chat.platform || '').toLowerCase() === 'cron')
              .length,
            all: data.total ?? serverList.length,
          };
          setChatKindTotals((prev) => stableObject(prev, kindTotals));

          // Merge server list with local state, preserving local updates
          setChats((prev) => {
            const merged = serverList.map((serverChat) => {
              const localChat = prev.find((c) => c.id === serverChat.id);
              if (localChat && localChat.messageCount > serverChat.messageCount) {
                return localChat;
              }
              return serverChat;
            });
            return stableList(prev, merged);
          });

          if (currentChatId) {
            const summary = serverList.find((c) => c.id === currentChatId);
            if (summary && summary.title && summary.title !== currentChatTitle) {
              const localCount = currentMessages?.length ?? 0;
              if (summary.messageCount >= localCount) {
                setCurrentChatTitle(summary.title);
              }
            }
          }

          // Success - mark as loaded
          if (isFirstLoad) {
            chatsLoadedRef.current = true;
          }
        } else if (isFirstLoad && attempt < maxAttempts) {
          // Backend not ready on first load, retry with exponential backoff
          const delay = Math.min(1000 * Math.pow(2, attempt - 1), 5000);
          console.log(
            `Backend not ready for chat list (${res.status}), retrying in ${delay}ms... (attempt ${attempt}/${maxAttempts})`
          );
          setTimeout(
            () => refreshChatListInternal(search, options, attempt + 1, maxAttempts),
            delay
          );
          return; // Don't clear loading state yet
        } else {
          console.error('Failed to fetch chats:', res.status, res.statusText);
        }
      } catch (error) {
        if (isFirstLoad && attempt < maxAttempts) {
          // Network error on first load, retry with exponential backoff
          const delay = Math.min(1000 * Math.pow(2, attempt - 1), 5000);
          console.log(
            `Error fetching chat list, retrying in ${delay}ms... (attempt ${attempt}/${maxAttempts})`
          );
          setTimeout(
            () => refreshChatListInternal(search, options, attempt + 1, maxAttempts),
            delay
          );
          return; // Don't clear loading state yet
        } else {
          console.error('Error fetching chats:', error);
        }
      } finally {
        // Clear loading state if we're done (success or final failure)
        if (isFirstLoad) {
          // Clear loading if we succeeded OR if this was the final attempt
          if (chatsLoadedRef.current || attempt >= maxAttempts) {
            setLoadingChats(false);
            if (!chatsLoadedRef.current) {
              chatsLoadedRef.current = true; // Mark as attempted even if failed
            }
          }
        }
        if (!isFirstLoad && !silent) {
          setRefreshingChats(false);
        }
        if (!isFirstLoad) {
          refreshInFlightRef.current = false;
        }
      }
    },
    [currentChatId, currentChatTitle, getMessagesForChat, searchQuery]
  );

  const refreshChatList = useCallback(
    async (search?: string, force?: boolean) => {
      await refreshChatListInternal(search, { silent: false, force });
    },
    [refreshChatListInternal]
  );

  const refreshChatListSilently = useCallback(
    async (search?: string, force?: boolean) => {
      await refreshChatListInternal(search, { silent: true, force });
    },
    [refreshChatListInternal]
  );

  const loadMoreChats = useCallback(async () => {
    if (loadingMoreChats) return;
    setLoadingMoreChats(true);
    try {
      const apiBase = getApiBase();
      const nextOffset = chatOffset + 50;
      const searchParam = searchQuery;
      let url = `${apiBase}${resourcePaths.chats()}?limit=50&offset=${nextOffset}`;
      if (searchParam) url += `&search=${encodeURIComponent(searchParam)}`;
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        const newChats: ChatSummary[] = data.chats || [];
        if (data.total != null) setChatTotal(data.total);
        if (data.kindCounts) setChatKindTotals(data.kindCounts);
        setChatOffset(nextOffset);
        setChats((prev) => {
          const existingIds = new Set(prev.map((c) => c.id));
          const appended = newChats.filter((c) => !existingIds.has(c.id));
          return [...prev, ...appended];
        });
      }
    } catch (error) {
      console.error('Error loading more chats:', error);
    } finally {
      setLoadingMoreChats(false);
    }
  }, [chatOffset, loadingMoreChats, searchQuery]);

  const updateChatTitleLocally = useCallback(
    (chatId: string, title: string) => {
      setChats((prev) => prev.map((c) => (c.id === chatId ? { ...c, title } : c)));
      setPinnedChats((prev) => prev.map((c) => (c.id === chatId ? { ...c, title } : c)));
      setLoadedChatMetadata((prev) =>
        prev[chatId] ? { ...prev, [chatId]: { ...prev[chatId], title } } : prev
      );
      if (chatId === currentChatId) setCurrentChatTitle(title);
    },
    [currentChatId]
  );

  // Load chat list on mount (and when refreshChatList reference changes)
  useEffect(() => {
    if (!enabled) return;
    refreshChatList();
  }, [enabled, refreshChatList]);

  const saveChatById = useCallback(
    async (chatId: string | null, skipRefresh = false) => {
      const key = keyForChat(chatId);
      // Use refs to get current state, not stale closure
      const chatMessages = messagesByChatRef.current[key] ?? [];
      const chatConfig = configByChatRef.current[key] ?? config;

      if (!chatId) {
        if (chatMessages.length === 0) return;
        const chatTitle = 'New Chat';
        try {
          const res = await fetch(`${getApiBase()}${resourcePaths.chats()}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              title: chatTitle,
              config: stripDenyApprovalPolicies(chatConfig),
              messages: chatMessages,
            }),
          });
          if (res.ok) {
            const newChat: Chat = await res.json();
            const newKey = keyForChat(newChat.id);
            setMessagesByChat((prev) => {
              const next = { ...prev };
              delete next[key];
              next[newKey] = chatMessages;
              return next;
            });
            setConfigByChat((prev) => {
              const next = { ...prev };
              delete next[key];
              next[newKey] = chatConfig;
              return next;
            });
            currentChatIdRef.current = newChat.id;
            setSelectedChatId(newChat.id);
            setCurrentChatId(newChat.id);
            setCurrentChatTitle(newChat.title);
            if (!skipRefresh) await refreshChatList();
          } else {
            console.error('Failed to create chat:', res.status, res.statusText);
          }
        } catch (error) {
          console.error('Error saving new chat:', error);
        }
        return;
      }

      try {
        const res = await saveChatMetadata(chatId, {
          config: stripDenyApprovalPolicies(chatConfig),
        });

        if (res.ok) {
          if (!skipRefresh) await refreshChatList();
        } else {
          console.error('Failed to save chat:', res.status, res.statusText);
        }
      } catch (error) {
        console.error('Error saving chat:', error);
      }
    },
    [chats, config, currentChatId, currentChatTitle, refreshChatList]
  );
  // Note: messagesByChat and configByChat removed from deps - using refs instead

  const saveCurrentChat = useCallback(
    async (skipRefresh = false) => {
      await saveChatById(currentChatId, skipRefresh);
    },
    [currentChatId, saveChatById]
  );

  const clearScheduledSave = useCallback((chatId: string | null) => {
    const key = keyForChat(chatId);
    const registry = saveTimeoutsRef.current;
    if (registry[key]) {
      clearTimeout(registry[key]);
      delete registry[key];
    }
  }, []);

  const scheduleSave = useCallback(
    (chatId: string | null, delay: number) => {
      const key = keyForChat(chatId);
      const registry = saveTimeoutsRef.current;
      if (registry[key]) {
        clearTimeout(registry[key]);
      }
      registry[key] = setTimeout(() => {
        saveChatById(chatId, true).catch((error) => {
          console.error('Error during scheduled save:', error);
        });
      }, delay);
    },
    [saveChatById]
  );

  const forceSaveNow = useCallback(
    async (chatId?: string | null) => {
      const targetChatId = chatId ?? currentChatId;
      clearScheduledSave(targetChatId);
      await saveChatById(targetChatId, false);
    },
    [clearScheduledSave, currentChatId, saveChatById]
  );

  const finalSave = useCallback(
    async (chatId?: string | null) => {
      await forceSaveNow(chatId);
    },
    [forceSaveNow]
  );

  const optimizedSetConfig = useCallback(
    (nextConfig: ChatConfig | ((prev: ChatConfig) => ChatConfig)) => {
      const resolved =
        typeof nextConfig === 'function'
          ? (nextConfig as (prev: ChatConfig) => ChatConfig)(config)
          : nextConfig;
      const key = keyForChat(currentChatId);
      const previousConfig = configByChat[key];
      setConfigState(resolved);
      setConfigByChat((prevConfigs) => ({ ...prevConfigs, [key]: resolved }));
      if (currentChatId && !configsEqual(previousConfig, resolved)) {
        invalidateChatEtag(currentChatId);
      }

      // Platform chats own model/tool settings independently (for example,
      // social chat config and cron model_override). Do not let editing one
      // silently replace the defaults used by new personal chats.
      if (!resolved.platform) {
        try {
          localStorage.setItem(LAST_CONFIG_KEY, JSON.stringify(stripReusableConfig(resolved)));
        } catch (e) {
          console.warn('Failed to save config to localStorage:', e);
        }

        const newPrefs = {
          model: resolved.model,
          agent: resolved.agent,
          tools: resolved.tools,
          memory_enabled: resolved.memory_enabled,
          thinking: resolved.thinking,
          sandbox_enabled: resolved.sandbox_enabled,
        };

        const lastSaved = lastSavedPreferencesRef.current;
        const prefsChanged = !preferencesEqual(lastSaved, newPrefs);

        if (prefsChanged) {
          // Save preferences to backend database (async, don't await)
          import('../lib/api').then(({ saveUserPreferences }) => {
            saveUserPreferences(newPrefs)
              .then(() => {
                // Update ref after successful save
                lastSavedPreferencesRef.current = newPrefs;

                // Keep local defaults in sync for subsequently created chats.
                setBackendConfig((prev) => {
                  if (!prev) return prev;
                  return {
                    ...prev,
                    userPreferences: {
                      ...(prev.userPreferences || {
                        model: '',
                        agent: '',
                        tools: [],
                        memory_enabled: false,
                      }),
                      ...newPrefs,
                      memory_enabled: !!newPrefs.memory_enabled,
                    },
                  };
                });
              })
              .catch((err) => {
                console.warn('Failed to save preferences to backend:', err);
              });
          });
        }
      }

      if (currentChatId && !configsEqual(previousConfig, resolved)) {
        scheduleSave(currentChatId, 1500);
      }
    },
    [config, currentChatId, configByChat, scheduleSave]
  );

  const setChatConfigForId = useCallback(async (chatId: string, nextConfig: ChatConfig) => {
    const key = keyForChat(chatId);
    invalidateChatEtag(chatId);
    setConfigByChat((prev) => ({ ...prev, [key]: nextConfig }));
    setConfigState(nextConfig);
    setChats((prev) =>
      prev.map((chat) =>
        chat.id === chatId
          ? {
              ...chat,
              acpAgentId: nextConfig.acp_agent_id ?? null,
              acpAgentName: nextConfig.acp_agent_name ?? null,
              acpSessionId: nextConfig.acp_session_id ?? null,
            }
          : chat
      )
    );
    const res = await saveChatMetadata(chatId, {
      config: stripDenyApprovalPolicies(nextConfig),
    });
    if (!res.ok) throw new Error(`Failed to save ACP chat config: ${res.status}`);
  }, []);

  const setConfigForChat = useCallback(
    (chatId: string, nextConfig: ChatConfig) => {
      const key = keyForChat(chatId);
      const previousConfig = configByChatRef.current[key];
      setConfigByChat((prev) => ({ ...prev, [key]: nextConfig }));
      if (!configsEqual(previousConfig, nextConfig)) {
        invalidateChatEtag(chatId);
        scheduleSave(chatId, 1500);
      }
    },
    [scheduleSave]
  );

  const addMessage = useCallback(
    (message: Message, chatId: string | null = currentChatId) => {
      setMessagesForChat(chatId, (prev) => [...prev, message]);
      scheduleSave(chatId, 800);
    },
    [currentChatId, scheduleSave, setMessagesForChat]
  );

  const updateLastUserMessageImages = useCallback(
    (images: any[], chatId: string | null = currentChatId) => {
      setMessagesForChat(chatId, (prev) => {
        if (!prev.length) {
          return prev;
        }

        // Find the last user message (search backward)
        let userMessageIndex = -1;
        for (let i = prev.length - 1; i >= 0; i--) {
          if (prev[i].role === 'user') {
            userMessageIndex = i;
            break;
          }
        }

        if (userMessageIndex === -1) {
          return prev;
        }

        const updated = [...prev];
        updated[userMessageIndex] = { ...updated[userMessageIndex], images };
        return updated;
      });
      scheduleSave(chatId, 800);
    },
    [currentChatId, scheduleSave, setMessagesForChat]
  );

  const updateAssistantStreaming = useCallback(
    (delta: string, chatId: string | null = currentChatId) => {
      // Preserve leading/trailing newlines so streamed code stays line-accurate
      const norm = String(delta)
        .replace(/\r\n/g, '\n')
        .replace(/\n{3,}/g, '\n\n');

      setMessagesForChat(chatId, (prev) => {
        const last = prev[prev.length - 1];
        if (!last || last.role !== 'assistant') {
          return [...prev, { role: 'assistant', content: norm }];
        }
        const updated = [...prev];
        updated[updated.length - 1] = { ...last, content: last.content + norm };
        return updated;
      });
      scheduleSave(chatId, 2000);
    },
    [currentChatId, scheduleSave, setMessagesForChat]
  );

  const newAssistantMessage = useCallback(
    (chatId: string | null = currentChatId) => {
      setMessagesForChat(chatId, (prev) => [...prev, { role: 'assistant', content: '' }]);
    },
    [currentChatId, setMessagesForChat]
  );

  const removeEmptyAssistantMessage = useCallback(
    (chatId: string | null = currentChatId) => {
      setMessagesForChat(chatId, (prev) => {
        if (!prev.length) return prev;
        const last = prev[prev.length - 1];
        if (last.role === 'assistant' && !last.content.trim()) {
          return prev.slice(0, -1);
        }
        return prev;
      });
    },
    [currentChatId, setMessagesForChat]
  );

  const resetChat = useCallback(() => {
    const key = keyForChat(currentChatId);
    if (currentChatId) invalidateChatEtag(currentChatId);
    const fallbackConfig = computeDefaultConfig();
    setMessagesByChat((prev) => ({ ...prev, [key]: [] }));
    setConfigByChat((prev) => ({ ...prev, [key]: fallbackConfig }));
    setConfigState(fallbackConfig);
    setShouldResetNext(true);
    currentChatIdRef.current = null;
    setSelectedChatId(null);
    setCurrentChatId(null);
    setCurrentChatTitle('New Chat');
  }, [computeDefaultConfig, currentChatId]);

  const consumeResetFlag = useCallback(() => {
    setShouldResetNext(false);
  }, []);

  const updateMessage = useCallback(
    (index: number, update: Partial<Message>, chatId: string | null = currentChatId) => {
      setMessagesForChat(chatId, (prev) => {
        if (index < 0 || index >= prev.length) return prev;
        const updated = [...prev];
        updated[index] = { ...updated[index], ...update };
        return updated;
      });
      scheduleSave(chatId, 800);
    },
    [currentChatId, scheduleSave, setMessagesForChat]
  );

  // Remove all messages at or after `fromIndex`. Used by retry to strip the
  // last assistant response before re-streaming.
  const truncateMessagesFrom = useCallback(
    (fromIndex: number, chatId: string | null = currentChatId) => {
      setMessagesForChat(chatId, (prev) => {
        if (fromIndex <= 0) return [];
        return prev.slice(0, fromIndex);
      });
    },
    [currentChatId, setMessagesForChat]
  );

  const markChatRollbackExpected = useCallback(
    (chatId: string | null = currentChatId) => {
      if (!chatId) return;
      rollbackExpectedChatIdsRef.current.add(chatId);
      lastFetchedAtRef.current.delete(chatId);
      invalidateChatEtag(chatId);
    },
    [currentChatId, invalidateChatEtag]
  );

  const setStreamingState = useCallback(
    (streaming: boolean, chatId?: string | null) => {
      if (
        !streaming &&
        chatId &&
        activeStreamingChatIdRef.current &&
        activeStreamingChatIdRef.current !== chatId
      )
        return;
      setIsStreamingState(streaming);
      const targetChatId = chatId ?? currentChatId;

      // Update ref synchronously for immediate access
      if (streaming) {
        activeStreamingChatIdRef.current = targetChatId;
      } else {
        activeStreamingChatIdRef.current = null;
      }

      setActiveStreamingChatId((prev) => {
        if (streaming) {
          return targetChatId;
        }
        // When streaming stops, update the sidebar summary for this chat
        if (!streaming && targetChatId) {
          const key = keyForChat(targetChatId);
          const chatMessages = messagesByChatRef.current[key] ?? [];
          if (chatMessages.length > 0) {
            setChats((current) => {
              const index = current.findIndex((c) => c.id === targetChatId);
              if (index === -1) return current;
              const updated = [...current];
              const summary = updated[index];
              updated[index] = {
                ...summary,
                messageCount: chatMessages.length,
                lastMessage: chatMessages[chatMessages.length - 1].content
                  .replace(/<details\b[^>]*>[\s\S]*?<\/details>/gi, '')
                  .replace(/<[^>]+>/g, '')
                  .trim()
                  .slice(0, 100),
                updatedAt: new Date().toISOString(),
              };
              return updated;
            });
          }
        }
        if (chatId && prev && prev !== chatId) {
          return prev;
        }
        return null;
      });
    },
    [currentChatId]
  );

  const createNewChat = useCallback(async (): Promise<string | null> => {
    if (currentChatId) {
      return currentChatId;
    }
    if (chatCreationPromiseRef.current) {
      return chatCreationPromiseRef.current;
    }

    // Cancel any pending saves for the unsaved chat
    clearScheduledSave(null);

    const promise = (async () => {
      const unsavedKey = UNSAVED_CHAT_KEY;
      const chatMessages = messagesByChat[unsavedKey] ?? [];
      const baseConfig = configByChat[unsavedKey] ?? computeDefaultConfig();
      const effectiveConfig: ChatConfig = {
        ...baseConfig,
        tools: [...(baseConfig.tools || [])],
        mcp_urls: Array.isArray(baseConfig.mcp_urls)
          ? [...baseConfig.mcp_urls]
          : { ...(baseConfig.mcp_urls || {}) },
      };

      const chatTitle = 'New Chat';

      try {
        const projectId = currentProjectIdRef.current;
        const res = await fetch(`${getApiBase()}${resourcePaths.chats()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            title: chatTitle,
            config: effectiveConfig,
            messages: chatMessages,
            project_id: projectId || undefined,
          }),
        });

        if (!res.ok) {
          console.error('Failed to create chat:', res.status, res.statusText);
          return null;
        }

        const newChat: Chat = await res.json();
        const newKey = keyForChat(newChat.id);

        currentChatIdRef.current = newChat.id;
        setSelectedChatId(newChat.id);
        setCurrentChatId(newChat.id);
        setCurrentChatTitle(newChat.title);
        setMessagesByChat((prev) => {
          const next = { ...prev };
          delete next[UNSAVED_CHAT_KEY];
          next[newKey] = chatMessages;
          return next;
        });
        const persistedConfig: ChatConfig = {
          ...effectiveConfig,
          ...(newChat.config || {}),
        };
        setConfigState(persistedConfig);
        setConfigByChat((prev) => {
          const next = { ...prev };
          delete next[UNSAVED_CHAT_KEY];
          next[newKey] = persistedConfig;
          return next;
        });
        setShouldResetNext(false);

        const createdProjectId = newChat.projectId ?? projectId ?? undefined;
        const createdProject = createdProjectId
          ? projects.find((p) => p.id === createdProjectId)
          : undefined;
        const summary: ChatSummary = {
          id: newChat.id,
          title: newChat.title,
          createdAt: newChat.createdAt,
          updatedAt: newChat.updatedAt,
          messageCount: chatMessages.length,
          lastMessage: chatMessages.length
            ? chatMessages[chatMessages.length - 1].content.slice(0, 100)
            : undefined,
          projectId: createdProjectId ?? null,
          projectName: createdProject?.name ?? null,
          projectSlug: createdProject?.slug ?? null,
          acpAgentId: effectiveConfig.acp_agent_id ?? null,
          acpAgentName: effectiveConfig.acp_agent_name ?? null,
          acpSessionId: effectiveConfig.acp_session_id ?? null,
        };

        setChats((prev) => {
          const existingIndex = prev.findIndex((c) => c.id === newChat.id);
          if (existingIndex !== -1) {
            const updated = [...prev];
            updated[existingIndex] = summary;
            return updated;
          }
          return [summary, ...prev];
        });

        return newChat.id;
      } catch (error) {
        console.error('Error creating chat:', error);
        return null;
      } finally {
        // Refresh will happen after save completes, no need to refresh here
      }
    })();

    chatCreationPromiseRef.current = promise;
    const result = await promise;
    chatCreationPromiseRef.current = null;
    return result;
  }, [
    currentChatId,
    messagesByChat,
    configByChat,
    computeDefaultConfig,
    projects,
    refreshChatListInternal,
    clearScheduledSave,
  ]);

  const seedChatSnapshot = useCallback(
    (chatId: string, snapshot: ChatSnapshotSeed) => {
      if (!chatId) return;
      const key = keyForChat(chatId);
      const baseOffset =
        typeof snapshot.pagination?.messageOffset === 'number'
          ? snapshot.pagination.messageOffset
          : 0;
      const resolvedMessages =
        snapshot.messages !== undefined
          ? snapshot.messages
          : Array.isArray(snapshot.rawMessages)
            ? mapServerMessages(snapshot.rawMessages, baseOffset)
            : undefined;
      const hydratedConfig = snapshot.config
        ? hydrateChatConfig(
            stripDenyApprovalPolicies(snapshot.config as ChatConfig),
            computeDefaultConfigRef.current()
          )
        : undefined;
      const resolvedPagination: ChatPaginationState | undefined =
        snapshot.pagination || resolvedMessages !== undefined
          ? {
              messageOffset: baseOffset,
              totalMessages:
                typeof snapshot.pagination?.totalMessages === 'number'
                  ? snapshot.pagination.totalMessages
                  : baseOffset +
                    (Array.isArray(snapshot.rawMessages)
                      ? snapshot.rawMessages.length
                      : (resolvedMessages?.length ?? 0)),
              hasMoreMessages:
                typeof snapshot.pagination?.hasMoreMessages === 'boolean'
                  ? snapshot.pagination.hasMoreMessages
                  : baseOffset > 0,
              loadingOlder: false,
            }
          : undefined;

      const nextTitle = snapshot.summary?.title ?? snapshot.title;
      const nextProjectId =
        snapshot.summary?.projectId !== undefined ? snapshot.summary.projectId : snapshot.projectId;

      if (resolvedMessages !== undefined) {
        const now = Date.now();
        messagesByChatRef.current = { ...messagesByChatRef.current, [key]: resolvedMessages };
        lastFetchedAtRef.current.set(chatId, now);
        lastLoadCompletedAtRef.current.set(chatId, now);
      }
      if (hydratedConfig !== undefined) {
        configByChatRef.current = { ...configByChatRef.current, [key]: hydratedConfig };
      }
      if (resolvedPagination !== undefined) {
        paginationByChatRef.current = { ...paginationByChatRef.current, [key]: resolvedPagination };
      }
      if (nextTitle !== undefined || nextProjectId !== undefined) {
        const prevMeta = loadedChatMetadataRef.current[chatId];
        const nextMeta = {
          projectId: nextProjectId !== undefined ? nextProjectId : prevMeta?.projectId,
          title: nextTitle !== undefined ? nextTitle : prevMeta?.title,
        };
        loadedChatMetadataRef.current = { ...loadedChatMetadataRef.current, [chatId]: nextMeta };
        setLoadedChatMetadata((prev) => ({
          ...prev,
          [chatId]: {
            projectId: nextProjectId !== undefined ? nextProjectId : prev[chatId]?.projectId,
            title: nextTitle !== undefined ? nextTitle : prev[chatId]?.title,
          },
        }));
      }

      markChatLoad(chatId, false);
      rollbackExpectedChatIdsRef.current.delete(chatId);

      if (snapshot.summary) {
        const summary = snapshot.summary;
        let insertedNew = false;
        setChats((prev) => {
          const result = upsertChatSummary(prev, summary);
          insertedNew = result.inserted;
          return result.chats;
        });
        if (insertedNew) {
          setChatTotal((prev) => prev + 1);
        }
      }

      const applyHeavyUpdates = () => {
        if (resolvedMessages !== undefined) {
          setMessagesByChat((prev) => ({ ...prev, [key]: resolvedMessages }));
        }
        if (hydratedConfig !== undefined) {
          setConfigByChat((prev) => ({ ...prev, [key]: hydratedConfig }));
        }
        if (resolvedPagination !== undefined) {
          setPaginationByChat((prev) => ({ ...prev, [key]: resolvedPagination }));
        }
      };

      if (snapshot.activate) {
        if (activeLoadRef.current && activeLoadRef.current.chatId !== chatId) {
          activeLoadRef.current.controller.abort();
          activeLoadRef.current = null;
        }
        currentChatIdRef.current = chatId;
        setSelectedChatId(chatId);
        startTransition(() => {
          applyHeavyUpdates();
          setCurrentChatId(chatId);
          setShouldResetNext(false);
          if (nextTitle) setCurrentChatTitle(nextTitle);
          if (hydratedConfig) setConfigState(hydratedConfig);
        });
      } else {
        applyHeavyUpdates();
        if (currentChatIdRef.current === chatId) {
          if (nextTitle) setCurrentChatTitle(nextTitle);
          if (hydratedConfig) setConfigState(hydratedConfig);
        }
      }
    },
    [markChatLoad]
  );

  const loadChat = useCallback(
    async (
      chatId: string,
      options?: {
        force?: boolean;
        authoritative?: boolean;
        trusted?: boolean;
        throwOnError?: boolean;
        validateBeforeSwitch?: boolean;
        replaceInFlight?: boolean;
        ifNotLoadedSince?: number;
        background?: boolean;
        preferFreshCache?: boolean;
      }
    ) => {
      const background = !!options?.background;
      const key = keyForChat(chatId);
      const etagVersionAtStart = chatEtagVersionRef.current.get(chatId) ?? 0;
      const cachedEtag =
        key in messagesByChatRef.current &&
        key in configByChatRef.current &&
        !rollbackExpectedChatIdsRef.current.has(chatId)
          ? chatEtagsRef.current.get(chatId)
          : undefined;
      const chatUrl = `${getApiBase()}${resourcePaths.chat(chatId)}?limit=${DESKTOP_INITIAL_MESSAGE_LIMIT}`;
      const conditionalHeaders = cachedEtag ? { 'If-None-Match': cachedEtag } : undefined;
      // Task links can outlive their chat. Validate before changing the active conversation.
      let validatedResponse: Response | undefined;
      if (options?.validateBeforeSwitch) {
        validatedResponse = await fetch(
          chatUrl,
          conditionalHeaders ? { headers: conditionalHeaders } : undefined
        );
        if (!validatedResponse.ok && validatedResponse.status !== 304)
          throw new Error(`Failed to load chat: HTTP ${validatedResponse.status}`);
      }
      const force =
        !!options?.force || !!options?.authoritative || !!options?.trusted || !!validatedResponse;
      // authoritative: the backend rejected whatever the client did optimistically,
      // so its snapshot replaces local state outright. The guards below all exist
      // to protect optimistic content the backend is about to catch up with —
      // here there is nothing to catch up with, and preserving it would strand a
      // user bubble or a truncation that never happened.
      //
      // trusted: the backend told us this turn is fully written (STREAM_END with
      // persisted: true, which /chat/live only sends once post-processing has
      // returned success). Same conclusion, opposite reason: there is nothing
      // left to catch up with, so the catch-up heuristics can only be wrong.
      const authoritative = !!options?.authoritative;
      const serverWins = authoritative || !!options?.trusted;

      // Coalesce redundant loads for the chat already being fetched so mount-time
      // entry reloads and /api/v1/live 204 fallbacks do not abort an in-flight
      // authoritative load, downgrade it to non-authoritative, and queue behind it
      // on the backend's per-chat log lock.
      if (!background && !validatedResponse) {
        const inFlight = activeLoadRef.current;
        if (
          inFlight &&
          shouldReuseInFlightChatLoad(
            {
              chatId: inFlight.chatId,
              aborted: inFlight.controller.signal.aborted,
              serverWins: inFlight.serverWins,
              etagVersionAtStart: inFlight.etagVersionAtStart,
            },
            {
              chatId,
              currentChatId: currentChatIdRef.current,
              serverWins,
              etagVersionAtStart,
              replaceInFlight: options?.replaceInFlight,
              throwOnError: options?.throwOnError,
            }
          )
        ) {
          return inFlight.promise;
        }
        if (
          typeof options?.ifNotLoadedSince === 'number' &&
          !options?.replaceInFlight &&
          !serverWins &&
          currentChatIdRef.current === chatId &&
          key in messagesByChatRef.current
        ) {
          const lastCompleted = lastLoadCompletedAtRef.current.get(chatId);
          if (typeof lastCompleted === 'number' && lastCompleted >= options.ifNotLoadedSince) {
            return;
          }
        }
      }

      // Clear any pending saves for the previous chat before switching
      if (!background && currentChatIdRef.current && currentChatIdRef.current !== chatId) {
        clearScheduledSave(currentChatIdRef.current);
      }
      // The optimistic append that is about to be discarded also scheduled a
      // debounced save. Cancel it, or it would persist the rejected message
      // between now and the server snapshot arriving.
      if (serverWins) {
        clearScheduledSave(chatId);
      }

      const cachedMessages = messagesByChatRef.current[key];
      const switching = !background && currentChatIdRef.current !== chatId;
      const unfinished = hasUnfinishedReply(cachedMessages);
      const cachedConfig = configByChatRef.current[key] ?? configByChat[key];
      const summary = chats.find((c) => c.id === chatId);
      const cachedTitle = summary?.title ?? loadedChatMetadataRef.current[chatId]?.title;

      const applyActiveSwitch = () => {
        currentChatIdRef.current = chatId;
        setSelectedChatId(chatId);
        const activate = () => {
          setCurrentChatId(chatId);
          setShouldResetNext(false);
          if (cachedTitle) {
            setCurrentChatTitle(cachedTitle);
          }
          if (cachedConfig) {
            setConfigState(cachedConfig);
          }
        };
        // Cached switches mount only the latest turn. Commit it with the
        // selection instead of rendering the outgoing conversation again.
        if (cachedConfig && cachedMessages) activate();
        else startTransition(activate);
        if (cachedConfig) {
          // Save reusable preferences for the next new chat without chat-scoped state.
          try {
            localStorage.setItem(
              LAST_CONFIG_KEY,
              JSON.stringify(stripReusableConfig(cachedConfig))
            );
          } catch (e) {
            console.warn('Failed to save config to localStorage:', e);
          }
        }
      };

      if (!background) {
        const existingActive = activeLoadRef.current;
        if (existingActive && !existingActive.controller.signal.aborted) {
          if (
            !validatedResponse &&
            existingActive.chatId === chatId &&
            !options?.replaceInFlight &&
            !options?.throwOnError &&
            existingActive.etagVersionAtStart === etagVersionAtStart &&
            (!serverWins || existingActive.serverWins)
          ) {
            // Same chat already has an equivalent or stronger load in flight:
            // reuse it instead of aborting and issuing a duplicate GET.
            applyActiveSwitch();
            return existingActive.promise;
          }
          existingActive.controller.abort();
          activeLoadRef.current = null;
        }

        applyActiveSwitch();
      }

      // A live cursor already covers this turn. A missed probe reloads history,
      // and a successful one reconciles persisted messages on completion.
      if (
        switching &&
        cachedMessages &&
        cachedConfig &&
        !serverWins &&
        !validatedResponse &&
        !options?.throwOnError &&
        !options?.replaceInFlight &&
        !rollbackExpectedChatIdsRef.current.has(chatId) &&
        streamCheckpoints.get(chatId)?.cursor &&
        isBusStreaming(chatId)
      )
        return;

      if (!force && cachedMessages && !unfinished) {
        return;
      }

      // If this chat was freshly prefetched or seeded (e.g. hover prefetch, fork,
      // or ACP adopt), skip redundant blocking GETs on normal sidebar clicks.
      if (
        !background &&
        options?.preferFreshCache &&
        !unfinished &&
        !options?.force &&
        !options?.trusted &&
        !validatedResponse &&
        cachedMessages &&
        cachedConfig &&
        !rollbackExpectedChatIdsRef.current.has(chatId) &&
        shouldReuseFreshSnapshot(lastFetchedAtRef.current.get(chatId))
      ) {
        return;
      }

      // Give a nearly complete hover request a chance without holding up navigation.
      if (
        !background &&
        !validatedResponse &&
        !options?.trusted &&
        !options?.throwOnError &&
        !rollbackExpectedChatIdsRef.current.has(chatId) &&
        prefetchControllerRef.current?.chatId === chatId &&
        !prefetchControllerRef.current.controller.signal.aborted
      ) {
        const prefetch = prefetchControllerRef.current;
        const grace = abortAfter(prefetch.controller, PREFETCH_CLICK_GRACE_MS);
        try {
          await prefetch.promise;
        } finally {
          grace.clear();
        }
        if (currentChatIdRef.current !== chatId) return;
        if (
          key in messagesByChatRef.current &&
          key in configByChatRef.current &&
          !hasUnfinishedReply(messagesByChatRef.current[key]) &&
          shouldReuseFreshSnapshot(lastFetchedAtRef.current.get(chatId))
        ) {
          return;
        }
      } else if (!background && prefetchControllerRef.current?.chatId === chatId) {
        prefetchControllerRef.current.controller.abort();
        prefetchControllerRef.current = null;
      }

      let controller: AbortController | null = null;
      let deadline: AbortDeadline | null = null;
      if (!validatedResponse) {
        controller = new AbortController();
        if (background) {
          backgroundLoadControllersRef.current.get(chatId)?.abort();
          backgroundLoadControllersRef.current.set(chatId, controller);
        }
        deadline = abortAfter(controller, CHAT_LOAD_TIMEOUT_MS);
        markChatLoad(chatId, false);
      }

      const refresh =
        !background && hasUnfinishedReply(messagesByChatRef.current[key]) ? { chatId } : null;
      if (refresh) setReplyRefresh(refresh);
      const runLoad = async (): Promise<void> => {
        try {
          let res =
            validatedResponse ??
            (await fetch(chatUrl, {
              signal: controller!.signal,
              ...(conditionalHeaders ? { headers: conditionalHeaders } : {}),
            }));
          if (res.status === 304) {
            const invalidatedInFlight =
              (chatEtagVersionRef.current.get(chatId) ?? 0) !== etagVersionAtStart ||
              rollbackExpectedChatIdsRef.current.has(chatId) ||
              !(key in messagesByChatRef.current) ||
              !(key in configByChatRef.current);
            if (!invalidatedInFlight) {
              const refreshedEtag = res.headers?.get?.('ETag');
              if (refreshedEtag) chatEtagsRef.current.set(chatId, refreshedEtag);
              const completedAt = Date.now();
              lastFetchedAtRef.current.set(chatId, completedAt);
              lastLoadCompletedAtRef.current.set(chatId, completedAt);
              markChatLoad(chatId, false);
              if (!background) setShouldResetNext(false);
              return;
            }
            // Local state mutated while the conditional request was in flight:
            // do not restore the stale ETag; refetch unconditionally to reconcile.
            res = await fetch(chatUrl, {
              ...(controller ? { signal: controller.signal } : {}),
            });
          }
          if (res.ok) {
            const responseEtag = res.headers?.get?.('ETag') ?? null;
            const chat: Chat = await res.json();
            if (controller?.signal.aborted) return;
            const ownsActiveChat = !background && currentChatIdRef.current === chatId;
            lastFetchedAtRef.current.set(chatId, Date.now());
            markChatLoad(chatId, false);
            loadedChatMetadataRef.current = {
              ...loadedChatMetadataRef.current,
              [chatId]: { projectId: chat.projectId, title: chat.title },
            };
            setLoadedChatMetadata((prev) => ({
              ...prev,
              [chatId]: { projectId: chat.projectId, title: chat.title },
            }));
            if (ownsActiveChat) setCurrentChatTitle(chat.title);

            if (chat.contextUsage || chat.contextTokens) {
              const contextUsageStore = useContextUsageStore.getState();
              const existingUsage = contextUsageStore.getUsageForChat(chatId);
              const serverUsage = chat.contextUsage;
              const contextTokens =
                serverUsage?.context_tokens ??
                chat.contextTokens ??
                existingUsage?.context_tokens ??
                0;
              contextUsageStore.setUsageForChat(chatId, {
                input_tokens:
                  serverUsage?.input_tokens ?? existingUsage?.input_tokens ?? contextTokens,
                output_tokens: serverUsage?.output_tokens ?? existingUsage?.output_tokens ?? 0,
                total_tokens:
                  serverUsage?.total_tokens ?? existingUsage?.total_tokens ?? contextTokens,
                context_tokens: contextTokens,
                context_limit: serverUsage?.context_limit ?? existingUsage?.context_limit ?? null,
                cache_write_tokens:
                  serverUsage?.cache_write_tokens ?? existingUsage?.cache_write_tokens ?? 0,
                cache_read_tokens:
                  serverUsage?.cache_read_tokens ?? existingUsage?.cache_read_tokens ?? 0,
                requests: serverUsage?.requests ?? existingUsage?.requests ?? 0,
                details: serverUsage?.details ?? existingUsage?.details,
                context_breakdown: serverUsage
                  ? (serverUsage.context_breakdown ?? null)
                  : existingUsage?.context_breakdown,
              });
            }
            const loadedConfig = hydrateChatConfig(
              stripDenyApprovalPolicies(chat.config),
              computeDefaultConfigRef.current()
            );
            configByChatRef.current = { ...configByChatRef.current, [key]: loadedConfig };
            setConfigByChat((prev) => ({ ...prev, [key]: loadedConfig }));
            if (ownsActiveChat) setConfigState(loadedConfig);
            // The backend config listing is fetched once on mount, so a backend that
            // restarted (or gained a model) since then leaves this window holding a
            // listing that can't size the chat's model — which is how the context
            // panel kept showing a stale maximum. Not being able to resolve a budget
            // for the model we just loaded is the signal to refetch the listing.
            const model = loadedConfig.model;
            if (
              model &&
              backendConfigRef.current &&
              !backendConfigRef.current.contextWindows?.[model] &&
              !refetchedForModelsRef.current.has(model)
            ) {
              refetchedForModelsRef.current.add(model);
              // Listing only: this resolves after the chat's config is installed.
              void fetchConfigWithRetry(1, 5, false);
            }
            // Save reusable preferences for the next new chat without chat-scoped state.
            if (ownsActiveChat) {
              try {
                localStorage.setItem(
                  LAST_CONFIG_KEY,
                  JSON.stringify(stripReusableConfig(loadedConfig))
                );
              } catch (e) {
                console.warn('Failed to save config to localStorage:', e);
              }
            }
            const serverMessages: any[] = chat.messages || [];
            const baseOffset = typeof chat.messageOffset === 'number' ? chat.messageOffset : 0;
            const serverTotal =
              typeof chat.totalMessages === 'number'
                ? chat.totalMessages
                : baseOffset + serverMessages.length;
            const tailMapped = mapServerMessages(serverMessages, baseOffset);
            const prevPagination = paginationByChatRef.current[key];
            const rollbackExpectedBeforeSet = rollbackExpectedChatIdsRef.current.has(chatId);
            const existingBeforeSet = messagesByChatRef.current[key] || [];
            const { effectiveOffset } = mergePaginatedTail(
              existingBeforeSet,
              tailMapped,
              baseOffset,
              prevPagination,
              { rollbackExpected: rollbackExpectedBeforeSet, serverTotal }
            );

            // Stream cleanup runs as a normal update. Deferring its replacement
            // would allow React to paint a frame with neither reply.
            const applySnapshot = (): void => {
              setPaginationByChat((prev) => ({
                ...prev,
                [key]: {
                  messageOffset: effectiveOffset,
                  totalMessages: serverTotal,
                  hasMoreMessages: effectiveOffset > 0,
                  loadingOlder: false,
                },
              }));
              setEarlierCitationsByChat((prev) => {
                if (effectiveOffset <= 0) {
                  if (!(key in prev)) return prev;
                  const next = { ...prev };
                  delete next[key];
                  return next;
                }
                const sources = Array.isArray(chat.earlierCitationSources)
                  ? chat.earlierCitationSources
                  : undefined;
                if (!sources || sources.length === 0) return prev;
                return { ...prev, [key]: sources };
              });
              if (Array.isArray(chat.earlierOutline) && chat.earlierOutline.length > 0) {
                const outline = chat.earlierOutline;
                setEarlierOutlineByChat((prev) => ({ ...prev, [key]: outline }));
              }

              setMessagesByChat((prev) => {
                const rollbackExpected = rollbackExpectedChatIdsRef.current.has(chatId);
                const existing = prev[key] || [];
                const { messages: mappedMessages, windowAdvanced } = mergePaginatedTail(
                  existing,
                  tailMapped,
                  baseOffset,
                  prevPagination,
                  { rollbackExpected, serverTotal }
                );
                const acceptSnapshot = () => {
                  rollbackExpectedChatIdsRef.current.delete(chatId);
                  lastLoadCompletedAtRef.current.set(chatId, Date.now());
                  const stillCurrentVersion =
                    (chatEtagVersionRef.current.get(chatId) ?? 0) === etagVersionAtStart;
                  if (responseEtag && (serverWins || stillCurrentVersion)) {
                    chatEtagsRef.current.set(chatId, responseEtag);
                  } else {
                    chatEtagsRef.current.delete(chatId);
                  }
                  return { ...prev, [key]: mappedMessages };
                };
                const keepExisting = () => {
                  chatEtagsRef.current.delete(chatId);
                  return prev;
                };
                if (serverWins) {
                  return acceptSnapshot();
                }
                // When background growth moved the server's latest window past the
                // cached history, `mappedMessages` is a newer slice with fewer rows
                // than an older scrolled-up cache; length/output regression guards
                // would falsely compare two disjoint windows and drop the update.
                if (shouldAcceptAdvancedWindow(existing, windowAdvanced, rollbackExpected)) {
                  return acceptSnapshot();
                }

                // Prevent UI flicker: if local store has more messages (e.g. optimistic append right after stream),
                // don't let stale backend DB state overwrite it. Wait until DB catches up.
                if (
                  rollbackExpected &&
                  existing.length > 0 &&
                  mappedMessages.length > existing.length
                ) {
                  return keepExisting();
                }
                // Guard (edit flow): an edit optimistically replaces the last user
                // message with new text, then the backend rolls history back and
                // replays it via /retry-edit. Until that replay re-persists the edited
                // message, the server snapshot still carries the ORIGINAL text. Keep the
                // optimistic local state — and crucially preserve the rollback flag — so
                // a sync arriving mid-rollback can't revert the bubble to the old text.
                if (rollbackExpected) {
                  const lastLocalUser = [...existing]
                    .reverse()
                    .find((m: Message) => m.role === 'user');
                  const lastServerUser = [...mappedMessages]
                    .reverse()
                    .find((m: Message) => m.role === 'user');
                  if (
                    lastLocalUser &&
                    typeof lastLocalUser.content === 'string' &&
                    lastLocalUser.content.trim() &&
                    (!lastServerUser ||
                      (typeof lastServerUser.content === 'string' &&
                        lastServerUser.content.trim() !== lastLocalUser.content.trim()))
                  ) {
                    return keepExisting();
                  }
                }
                if (existing.length > mappedMessages.length && !rollbackExpected) {
                  return keepExisting();
                }
                // Guard: a force reload can arrive after the frontend optimistically
                // appended the user's message but before the backend display log has
                // caught up. Keep the local user bubble visible while the agent stream
                // continues, then let the next fresh server snapshot replace it.
                if (
                  !rollbackExpected &&
                  shouldKeepOptimisticUserMessage(existing, mappedMessages)
                ) {
                  return keepExisting();
                }
                // Guard: keep optimistic local content when server is still mid-postprocess.
                // Covers both equal-count and server-has-more cases: if local last assistant has
                // real text and server last assistant is tool-only (intermediate), backend hasn't
                // finished writing the final reply yet.
                if (
                  !rollbackExpected &&
                  shouldKeepLocalAssistantContent(existing, mappedMessages)
                ) {
                  return keepExisting();
                }
                // Guard against replacing locally-resolved approvals with a stale pending-approval
                // DB state. Matches by toolCallId so a newer approval pause in the same multi-step
                // turn is accepted instead of rejected as a regression.
                const turnAssistants = pairLastTurnAssistants(existing, mappedMessages);
                if (
                  !rollbackExpected &&
                  shouldKeepLocallyResolvedApproval(existing, mappedMessages)
                ) {
                  return keepExisting();
                }
                // Guard: local has completed tool outputs (📦) that the server hasn't persisted yet.
                // Count output blocks — if local has more, server is still catching up.
                const countOutputs = (msgs: Message[]) =>
                  msgs.reduce(
                    (n, m) =>
                      n +
                      (typeof m.content === 'string'
                        ? (m.content.match(/<summary>📦/g) ?? []).length
                        : 0),
                    0
                  );
                if (
                  !rollbackExpected &&
                  existing.length > 0 &&
                  countOutputs(existing) > countOutputs(mappedMessages)
                ) {
                  return keepExisting();
                }

                // Guard: prevent stale backend snapshots from replacing richer local assistant
                // content with a shorter/empty variant when counts are otherwise equal.
                // Anchored to one turn for the same reason as the guards above: a new turn's
                // reply is routinely shorter than the previous turn's and is not a regression.
                const localLastAssistant = turnAssistants.local;
                const serverLastAssistant = turnAssistants.server;
                if (!rollbackExpected && localLastAssistant && serverLastAssistant) {
                  const localContent =
                    typeof localLastAssistant.content === 'string'
                      ? localLastAssistant.content.trim()
                      : '';
                  const serverContent =
                    typeof serverLastAssistant.content === 'string'
                      ? serverLastAssistant.content.trim()
                      : '';

                  // If server regresses to much shorter content while structure counts are equal,
                  // keep optimistic local data until the backend catches up.
                  if (
                    localContent.length > 0 &&
                    serverContent.length > 0 &&
                    existing.length === mappedMessages.length &&
                    countOutputs(existing) === countOutputs(mappedMessages) &&
                    serverContent.length + 40 < localContent.length
                  ) {
                    return keepExisting();
                  }

                  if (
                    localContent.length > 0 &&
                    serverContent.length === 0 &&
                    existing.length === mappedMessages.length
                  ) {
                    return keepExisting();
                  }
                }
                return acceptSnapshot();
              });
            };
            if (options?.trusted) applySnapshot();
            else startTransition(applySnapshot);
            if (!background) setShouldResetNext(false);
          } else {
            console.error('Failed to load chat:', res.status, res.statusText);
            markChatLoad(chatId, true);
            if (options?.throwOnError) throw new Error(`Failed to load chat: HTTP ${res.status}`);
          }
        } catch (error) {
          if (deadline?.expired) {
            console.warn(`Loading chat ${chatId} timed out after ${CHAT_LOAD_TIMEOUT_MS}ms`);
            markChatLoad(chatId, true);
            if (options?.throwOnError) throw new Error('Failed to load chat: timed out');
            return;
          }
          if (controller?.signal.aborted || (error as { name?: string })?.name === 'AbortError') {
            return;
          }
          console.error('Error loading chat:', error);
          markChatLoad(chatId, true);
          if (options?.throwOnError) throw error;
        } finally {
          if (refresh) {
            // Commit the reply and its loading state together, even on a rapid A → B → A switch.
            startTransition(() => setReplyRefresh((prev) => (prev === refresh ? null : prev)));
          }
          deadline?.clear();
          if (controller) {
            if (background) {
              if (backgroundLoadControllersRef.current.get(chatId) === controller) {
                backgroundLoadControllersRef.current.delete(chatId);
              }
            } else if (activeLoadRef.current?.controller === controller) {
              activeLoadRef.current = null;
            }
          }
        }
      };

      const loadPromise = runLoad();
      if (!background && controller) {
        activeLoadRef.current = {
          chatId,
          controller,
          promise: loadPromise,
          serverWins,
          etagVersionAtStart,
        };
      }
      return loadPromise;
    },
    [chats, configByChat, clearScheduledSave, markChatLoad, streamCheckpoints]
  );

  const loadOlderMessages = useCallback(
    async (targetChatId?: string | null, throughRawIndex?: number): Promise<number> => {
      const chatId = targetChatId ?? currentChatIdRef.current;
      if (!chatId) return 0;
      const key = keyForChat(chatId);
      const current = paginationByChatRef.current[key];
      if (!current || !current.hasMoreMessages || current.messageOffset <= 0) return 0;
      if (olderLoadInFlightRef.current.has(chatId)) return 0;

      olderLoadInFlightRef.current.add(chatId);
      const beforeOffset = current.messageOffset;
      setPaginationByChat((prev) => {
        const state = prev[key];
        if (!state) return prev;
        return { ...prev, [key]: { ...state, loadingOlder: true } };
      });

      try {
        // A raw end index is one past its message, so the page has to start at
        // index - 1 to include it.
        const limit =
          typeof throughRawIndex === 'number' && throughRawIndex - 1 < beforeOffset
            ? Math.max(DESKTOP_OLDER_MESSAGE_LIMIT, beforeOffset - (throughRawIndex - 1))
            : DESKTOP_OLDER_MESSAGE_LIMIT;
        const res = await fetch(
          `${getApiBase()}${resourcePaths.chat(chatId)}?limit=${limit}&before=${beforeOffset}`
        );
        if (!res.ok) {
          setPaginationByChat((prev) => {
            const state = prev[key];
            if (!state) return prev;
            return { ...prev, [key]: { ...state, loadingOlder: false } };
          });
          return 0;
        }
        const chat: Chat = await res.json();
        const baseOffset = typeof chat.messageOffset === 'number' ? chat.messageOffset : 0;
        const olderMapped = mapServerMessages(chat.messages || [], baseOffset).filter(
          (m) =>
            typeof m.raw_message_end_index !== 'number' || m.raw_message_end_index <= beforeOffset
        );

        if (olderMapped.length > 0) {
          setMessagesByChat((prev) => {
            const existing = prev[key] || [];
            const existingEndIndices = new Set(
              existing
                .map((m) => m.raw_message_end_index)
                .filter((idx): idx is number => typeof idx === 'number')
            );
            const uniqueOlder = olderMapped.filter(
              (m) =>
                typeof m.raw_message_end_index !== 'number' ||
                !existingEndIndices.has(m.raw_message_end_index)
            );
            if (uniqueOlder.length === 0) return prev;
            return {
              ...prev,
              [key]: [...uniqueOlder, ...existing],
            };
          });
        }

        const nextHasMore =
          typeof chat.hasMoreMessages === 'boolean' ? chat.hasMoreMessages : baseOffset > 0;
        setPaginationByChat((prev) => {
          const state = prev[key];
          return {
            ...prev,
            [key]: {
              messageOffset: baseOffset,
              totalMessages:
                typeof chat.totalMessages === 'number'
                  ? chat.totalMessages
                  : (state?.totalMessages ?? beforeOffset),
              hasMoreMessages: nextHasMore,
              loadingOlder: false,
            },
          };
        });
        if (!nextHasMore) {
          setEarlierCitationsByChat((prev) => {
            if (!(key in prev)) return prev;
            const next = { ...prev };
            delete next[key];
            return next;
          });
        }
        return olderMapped.length;
      } catch (error) {
        console.error('Error loading older chat messages:', error);
        setPaginationByChat((prev) => {
          const state = prev[key];
          if (!state) return prev;
          return { ...prev, [key]: { ...state, loadingOlder: false } };
        });
        return 0;
      } finally {
        olderLoadInFlightRef.current.delete(chatId);
      }
    },
    []
  );

  const prefetchChat = useCallback((chatId: string) => {
    if (!chatId || chatId === currentChatIdRef.current) return;
    const key = keyForChat(chatId);
    if (key in messagesByChatRef.current && key in configByChatRef.current) return;
    if (backgroundLoadControllersRef.current.has(chatId)) return;

    const prevPrefetch = prefetchControllerRef.current;
    if (prevPrefetch) {
      if (prevPrefetch.chatId === chatId && !prevPrefetch.controller.signal.aborted) {
        return;
      }
      prevPrefetch.controller.abort();
      prefetchControllerRef.current = null;
    }

    const controller = new AbortController();
    const deadline = abortAfter(controller, PREFETCH_TIMEOUT_MS);
    const promise = (async () => {
      try {
        const res = await fetch(
          `${getApiBase()}${resourcePaths.chat(chatId)}?limit=${DESKTOP_INITIAL_MESSAGE_LIMIT}`,
          { signal: controller.signal }
        );
        if (!res.ok || controller.signal.aborted) return;
        // Do not overwrite if the chat was loaded or mutated in the meantime.
        if (key in messagesByChatRef.current && key in configByChatRef.current) return;
        const responseEtag = res.headers?.get?.('ETag');
        const chat: Chat = await res.json();
        if (controller.signal.aborted) return;
        if (key in messagesByChatRef.current && key in configByChatRef.current) return;

        const baseOffset = typeof chat.messageOffset === 'number' ? chat.messageOffset : 0;
        const serverTotal =
          typeof chat.totalMessages === 'number'
            ? chat.totalMessages
            : baseOffset + (chat.messages?.length ?? 0);
        const mapped = mapServerMessages(chat.messages || [], baseOffset);
        // Same filling as a full load: a saved config may name no agent or model.
        const loadedConfig = hydrateChatConfig(
          stripDenyApprovalPolicies(chat.config),
          computeDefaultConfigRef.current()
        );
        if (responseEtag) {
          chatEtagsRef.current.set(chatId, responseEtag);
        }
        lastFetchedAtRef.current.set(chatId, Date.now());
        loadedChatMetadataRef.current = {
          ...loadedChatMetadataRef.current,
          [chatId]: { projectId: chat.projectId, title: chat.title },
        };
        if (!(key in configByChatRef.current)) {
          configByChatRef.current = { ...configByChatRef.current, [key]: loadedConfig };
        }
        if (!(key in messagesByChatRef.current)) {
          messagesByChatRef.current = { ...messagesByChatRef.current, [key]: mapped };
        }
        setLoadedChatMetadata((prev) => ({
          ...prev,
          [chatId]: { projectId: chat.projectId, title: chat.title },
        }));
        setConfigByChat((prev) => (key in prev ? prev : { ...prev, [key]: loadedConfig }));
        startTransition(() => {
          setMessagesByChat((prev) => (key in prev ? prev : { ...prev, [key]: mapped }));
          setPaginationByChat((prev) =>
            key in prev
              ? prev
              : {
                  ...prev,
                  [key]: {
                    messageOffset: baseOffset,
                    totalMessages: serverTotal,
                    hasMoreMessages: baseOffset > 0,
                    loadingOlder: false,
                  },
                }
          );
          if (
            baseOffset > 0 &&
            Array.isArray(chat.earlierCitationSources) &&
            chat.earlierCitationSources.length > 0
          ) {
            setEarlierCitationsByChat((prev) =>
              key in prev ? prev : { ...prev, [key]: chat.earlierCitationSources! }
            );
          }
          if (
            baseOffset > 0 &&
            Array.isArray(chat.earlierOutline) &&
            chat.earlierOutline.length > 0
          ) {
            const outline = chat.earlierOutline;
            setEarlierOutlineByChat((prev) => (key in prev ? prev : { ...prev, [key]: outline }));
          }
        });
        // If the user clicked this chat while prefetch was still in flight, apply title/config now.
        if (currentChatIdRef.current === chatId) {
          setCurrentChatTitle(chat.title);
          setConfigState(loadedConfig);
        }
        if (chat.contextUsage || chat.contextTokens) {
          const contextUsageStore = useContextUsageStore.getState();
          const existingUsage = contextUsageStore.getUsageForChat(chatId);
          const serverUsage = chat.contextUsage;
          const contextTokens =
            serverUsage?.context_tokens ?? chat.contextTokens ?? existingUsage?.context_tokens ?? 0;
          contextUsageStore.setUsageForChat(chatId, {
            input_tokens: serverUsage?.input_tokens ?? existingUsage?.input_tokens ?? contextTokens,
            output_tokens: serverUsage?.output_tokens ?? existingUsage?.output_tokens ?? 0,
            total_tokens: serverUsage?.total_tokens ?? existingUsage?.total_tokens ?? contextTokens,
            context_tokens: contextTokens,
            context_limit: serverUsage?.context_limit ?? existingUsage?.context_limit ?? null,
            cache_write_tokens:
              serverUsage?.cache_write_tokens ?? existingUsage?.cache_write_tokens ?? 0,
            cache_read_tokens:
              serverUsage?.cache_read_tokens ?? existingUsage?.cache_read_tokens ?? 0,
            requests: serverUsage?.requests ?? existingUsage?.requests ?? 0,
            context_breakdown:
              serverUsage?.context_breakdown ?? existingUsage?.context_breakdown ?? null,
          });
        }
      } catch {
        // Prefetch is best-effort; ignore abort/network errors silently.
      } finally {
        deadline.clear();
        if (prefetchControllerRef.current?.controller === controller) {
          prefetchControllerRef.current = null;
        }
      }
    })();

    prefetchControllerRef.current = { chatId, controller, promise };
  }, []);

  const deleteChat = useCallback(
    async (chatId: string, { cascade = false }: { cascade?: boolean } = {}) => {
      const key = keyForChat(chatId);
      const deletedSummary = chats.find((c) => c.id === chatId);
      const deletedIndex = chats.findIndex((c) => c.id === chatId);
      const deletedMessages = messagesByChatRef.current[key];
      const deletedConfig = configByChatRef.current[key];
      const wasCurrent = currentChatId === chatId;

      // Optimistic UI: remove immediately so delete feels instant.
      // When cascading, also remove recursive subagent descendants (never forked chats).
      const cascadedSubagentIds = cascade
        ? collectSubagentDescendantIds([chatId], chats)
        : new Set<string>();
      setChats((prev) => {
        if (!cascade) return prev.filter((c) => c.id !== chatId);
        const toDrop = collectSubagentDescendantIds([chatId], prev);
        return prev.filter((c) => c.id !== chatId && !toDrop.has(c.id));
      });
      invalidateChatEtag(chatId);
      lastFetchedAtRef.current.delete(chatId);
      setPaginationByChat((prev) => {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setEarlierCitationsByChat((prev) => {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setEarlierOutlineByChat((prev) => {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setMessagesByChat((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setConfigByChat((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      if (wasCurrent) {
        beginNewChat();
      }

      try {
        const url = cascade
          ? `${getApiBase()}${resourcePaths.chat(chatId)}?cascade=true`
          : `${getApiBase()}${resourcePaths.chat(chatId)}`;
        const res = await fetch(url, { method: 'DELETE' });
        if (!res.ok) {
          throw new Error(`Failed to delete chat: ${res.status} ${res.statusText}`);
        }

        setPinnedChats((prev) =>
          prev.filter(
            (chat) => chat.id !== chatId && (!cascade || !cascadedSubagentIds.has(chat.id))
          )
        );
        // Background consistency sync (non-blocking).
        void refreshChatListSilently();
      } catch (error) {
        console.error('Error deleting chat:', error);

        // Roll back optimistic removal if delete fails.
        if (deletedSummary) {
          setChats((prev) => {
            if (prev.some((c) => c.id === deletedSummary.id)) return prev;
            const next = [...prev];
            const idx = deletedIndex >= 0 ? Math.min(deletedIndex, next.length) : next.length;
            next.splice(idx, 0, deletedSummary);
            return next;
          });
        }
        if (deletedMessages) {
          setMessagesByChat((prev) => ({ ...prev, [key]: deletedMessages }));
        }
        if (deletedConfig) {
          setConfigByChat((prev) => ({ ...prev, [key]: deletedConfig }));
        }
        if (wasCurrent) {
          // Try to restore the previously selected chat after rollback.
          try {
            await loadChat(chatId, { force: true });
          } catch {
            /* ignore */
          }
        }
      }
    },
    [beginNewChat, chats, currentChatId, loadChat, refreshChatListSilently]
  );

  const renameChat = useCallback(
    async (chatId: string, title: string) => {
      const prev = chats.find((c) => c.id === chatId) ?? pinnedChats.find((c) => c.id === chatId);
      updateChatTitleLocally(chatId, title);
      try {
        const res = await saveChatMetadata(chatId, { title });
        if (!res.ok) throw new Error(`Failed to rename chat: ${res.status}`);
      } catch (error) {
        console.error('Error renaming chat:', error);
        if (prev) updateChatTitleLocally(chatId, prev.title ?? '');
      }
    },
    [chats, pinnedChats, updateChatTitleLocally]
  );

  const coreValue = useMemo<ChatCoreContextValue>(
    () => ({
      streamCheckpoints,
      config,
      setConfig: optimizedSetConfig,
      setChatConfigForId,
      setConfigForChat,
      addMessage,
      updateLastUserMessageImages,
      updateAssistantStreaming,
      backendConfig,
      refreshBackendConfig,
      retryBackendConfigNow,
      newAssistantMessage,
      resetChat,
      shouldResetNext,
      consumeResetFlag,
      setIsStreaming: setStreamingState,
      removeEmptyAssistantMessage,
      currentChatId,
      selectedChatId,
      currentChatMessagesLoaded,
      refreshingReply,
      currentChatLoadFailed,
      currentChatHasMoreMessages,
      currentChatLoadingOlderMessages,
      currentChatEarlierCitations,
      currentChatEarlierOutline,
      loadOlderMessages,
      prefetchChat,
      seedChatSnapshot,
      chats,
      pinnedChats,
      loadedChatMetadata,
      archivedCount,
      currentChatProjectId,
      chatTotal,
      chatKindTotals,
      loadingChats,
      loadingMoreChats,
      refreshingChats,
      searchQuery,
      setSearchQuery,
      beginNewChat,
      createNewChat,
      loadChat,
      saveCurrentChat,
      finalSave,
      forceSaveNow,
      deleteChat,
      renameChat,
      refreshChatList,
      refreshChatListSilently,
      loadMoreChats,
      updateChatTitleLocally,
      updateMessage,
      truncateMessagesFrom,
      markChatRollbackExpected,
      setViewSwitcher,
      switchToView,
      hideToolCalls,
      toggleHideToolCalls,
    }),
    [
      streamCheckpoints,
      config,
      optimizedSetConfig,
      setChatConfigForId,
      setConfigForChat,
      addMessage,
      updateLastUserMessageImages,
      updateAssistantStreaming,
      backendConfig,
      refreshBackendConfig,
      retryBackendConfigNow,
      newAssistantMessage,
      resetChat,
      shouldResetNext,
      consumeResetFlag,
      setStreamingState,
      removeEmptyAssistantMessage,
      currentChatId,
      selectedChatId,
      currentChatMessagesLoaded,
      refreshingReply,
      currentChatLoadFailed,
      currentChatHasMoreMessages,
      currentChatLoadingOlderMessages,
      currentChatEarlierCitations,
      currentChatEarlierOutline,
      loadOlderMessages,
      prefetchChat,
      seedChatSnapshot,
      chats,
      pinnedChats,
      loadedChatMetadata,
      archivedCount,
      currentChatProjectId,
      chatTotal,
      chatKindTotals,
      loadingChats,
      loadingMoreChats,
      refreshingChats,
      searchQuery,
      setSearchQuery,
      beginNewChat,
      createNewChat,
      loadChat,
      saveCurrentChat,
      finalSave,
      forceSaveNow,
      deleteChat,
      renameChat,
      refreshChatList,
      refreshChatListSilently,
      loadMoreChats,
      updateChatTitleLocally,
      updateMessage,
      truncateMessagesFrom,
      markChatRollbackExpected,
      setViewSwitcher,
      switchToView,
      hideToolCalls,
      toggleHideToolCalls,
    ]
  );

  const streamingValue = useMemo<ChatStreamingContextValue>(
    () => ({
      messages,
      isStreaming,
      activeStreamingChatId,
      messagesByChat,
      configByChat,
      failedChatLoads,
      paginationByChat,
      earlierCitationsByChat,
      earlierOutlineByChat,
    }),
    [
      messages,
      isStreaming,
      activeStreamingChatId,
      messagesByChat,
      configByChat,
      failedChatLoads,
      paginationByChat,
      earlierCitationsByChat,
      earlierOutlineByChat,
    ]
  );

  return (
    <ChatCoreContext.Provider value={coreValue}>
      <ChatStreamingContext.Provider value={streamingValue}>
        {children}
      </ChatStreamingContext.Provider>
    </ChatCoreContext.Provider>
  );
};

export const useChatCoreStore = () => {
  const ctx = useContext(ChatCoreContext);
  if (!ctx) throw new Error('useChatCoreStore must be used within ChatProvider');
  return ctx;
};

export const useChatStreamingStore = () => {
  const ctx = useContext(ChatStreamingContext);
  if (!ctx) throw new Error('useChatStreamingStore must be used within ChatProvider');
  return ctx;
};

export const useChatStore = (): ChatContextValue => {
  const core = useChatCoreStore();
  const streaming = useChatStreamingStore();
  return useMemo(() => ({ ...core, ...streaming }), [core, streaming]);
};

const NO_MESSAGES: Message[] = [];

/**
 * Runs a ChatWindow on a chat other than the current one (Regent's side panel).
 * The store keeps one "current chat" with one config and one streaming flag;
 * inside this provider those read and write `chatId` instead, so the window
 * works as it would on the chat itself while the app's current chat stays put.
 * Renders nothing until the chat's messages and config are cached.
 */
export const ChatScopeProvider: React.FC<{
  chatId: string;
  children: React.ReactNode;
  /** Shown until the chat is cached, given whether loading it failed. */
  fallback?: (failed: boolean) => React.ReactNode;
}> = ({ chatId, children, fallback }) => {
  const core = useChatCoreStore();
  const streaming = useChatStreamingStore();
  const [scopeStreaming, setScopeStreaming] = useState(false);
  const key = keyForChat(chatId);
  const scopedConfig = streaming.configByChat[key];
  const messages = streaming.messagesByChat[key] ?? NO_MESSAGES;
  const loaded = key in streaming.messagesByChat && !!scopedConfig;
  const { loadChat, setConfigForChat } = core;

  // Once per chat: loadChat changes identity whenever the chat list or any
  // config does, and a reload mid-turn would throw away the streaming bubble.
  const loadChatRef = useRef(loadChat);
  loadChatRef.current = loadChat;
  const [checkedChat, setCheckedChat] = useState<string | null>(null);
  useEffect(() => {
    if (loaded && core.streamCheckpoints.get(chatId)?.cursor && isBusStreaming(chatId)) {
      setCheckedChat(chatId);
      return;
    }
    let active = true;
    setCheckedChat(null);
    void loadChatRef.current(chatId, { background: true, force: true }).finally(() => {
      if (active) startTransition(() => setCheckedChat(chatId));
    });
    return () => {
      active = false;
    };
    // Only inspect the cache on entry. A later update must not restart the load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId]);

  const coreValue = useMemo<ChatCoreContextValue | null>(() => {
    if (!scopedConfig) return null;
    const scoped = <T,>(id: T | undefined): T | string => (id === undefined ? chatId : id);
    const summary = [...core.pinnedChats, ...core.chats].find((chat) => chat.id === chatId);
    return {
      ...core,
      currentChatId: chatId,
      selectedChatId: chatId,
      currentChatMessagesLoaded: key in streaming.messagesByChat,
      refreshingReply: checkedChat !== chatId && hasUnfinishedReply(messages),
      currentChatLoadFailed: streaming.failedChatLoads.has(chatId),
      currentChatHasMoreMessages: !!streaming.paginationByChat[key]?.hasMoreMessages,
      currentChatLoadingOlderMessages: !!streaming.paginationByChat[key]?.loadingOlder,
      currentChatEarlierCitations: streaming.earlierCitationsByChat[key] ?? NO_CITATIONS,
      currentChatEarlierOutline: streaming.earlierOutlineByChat[key] ?? NO_OUTLINE,
      loadOlderMessages: (id, through) => core.loadOlderMessages(scoped(id), through),
      currentChatProjectId: summary?.projectId ?? null,
      config: scopedConfig,
      setConfig: (next) =>
        setConfigForChat(chatId, typeof next === 'function' ? next(scopedConfig) : next),
      shouldResetNext: false,
      consumeResetFlag: () => {},
      setIsStreaming: (value, id) => {
        if (scoped(id) === chatId) setScopeStreaming(value);
      },
      loadChat: (id, options) =>
        loadChat(id, id === chatId ? { ...options, background: true } : options),
      saveCurrentChat: () => core.forceSaveNow(chatId),
      finalSave: (id) => core.finalSave(scoped(id)),
      forceSaveNow: (id) => core.forceSaveNow(scoped(id)),
      addMessage: (message, id) => core.addMessage(message, scoped(id)),
      updateLastUserMessageImages: (images, id) =>
        core.updateLastUserMessageImages(images, scoped(id)),
      updateAssistantStreaming: (delta, id) => core.updateAssistantStreaming(delta, scoped(id)),
      newAssistantMessage: (id) => core.newAssistantMessage(scoped(id)),
      removeEmptyAssistantMessage: (id) => core.removeEmptyAssistantMessage(scoped(id)),
      updateMessage: (index, update, id) => core.updateMessage(index, update, scoped(id)),
      truncateMessagesFrom: (index, id) => core.truncateMessagesFrom(index, scoped(id)),
      markChatRollbackExpected: (id) => core.markChatRollbackExpected(scoped(id)),
    };
  }, [
    core,
    chatId,
    key,
    scopedConfig,
    checkedChat,
    messages,
    streaming.messagesByChat,
    streaming.failedChatLoads,
    streaming.paginationByChat,
    streaming.earlierCitationsByChat,
    streaming.earlierOutlineByChat,
    loadChat,
    setConfigForChat,
  ]);

  const streamingValue = useMemo<ChatStreamingContextValue>(
    () => ({
      ...streaming,
      messages,
      isStreaming: scopeStreaming,
      activeStreamingChatId: scopeStreaming ? chatId : null,
    }),
    [streaming, messages, scopeStreaming, chatId]
  );

  if (!loaded || !coreValue) return <>{fallback?.(streaming.failedChatLoads.has(chatId))}</>;
  return (
    <ChatCoreContext.Provider value={coreValue}>
      <ChatStreamingContext.Provider value={streamingValue}>
        {children}
      </ChatStreamingContext.Provider>
    </ChatCoreContext.Provider>
  );
};
