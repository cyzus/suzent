import { resourcePaths } from '../lib/resourceAPI.generated';
import { isVisibleRegentMessage, regentReactions } from '../lib/regentConversation';
import { resolvedCompactionFailures } from '../lib/compactionNotices';
import { ModelWaitNotice } from './chat/ModelWaitNotice';
import { parseModelWait, requestModelWaitExtension, type ModelWaitState } from '../lib/modelWait';
import { createSpeechJob, speechQueue } from '../lib/speechPlayback';
import { ComposerDraftStore, NEW_CHAT_DRAFT_KEY } from '../lib/composerDrafts';
import { parseToolResultEnvelope } from './chat/ToolCallBlock';
import React, { useEffect, useLayoutEffect, useRef, useState, useCallback, useMemo } from 'react';
import {
  buildAdoptChatSnapshot,
  ChatScopeProvider,
  resolveForkSeedConfig,
  sliceMessagesForFork,
  useChatStore,
} from '../hooks/useChatStore';
import { forgetReply, watchForReply } from '../lib/desktopNotifications';
import { RunError, useAGUI, type AGUIPart, type ApprovalRememberScope } from '../hooks/useAGUI';
import {
  fetchCronJobs,
  forkChat,
  getApiBase,
  getStreamApiBase,
  getChatPermissionState,
  getSandboxParams,
  updateCronJob,
} from '../lib/api';
import { stripDenyApprovalPolicies } from '../lib/approvalPolicy';
import { hideLiveTriggerRows, hideStreamingDrafts } from '../lib/streamingDrafts';
import { StreamRecoveryError } from '../lib/recoverableStream';
import { completeDirectStream } from './chat/completeDirectStream';
import {
  mergeLiveToolContinuation,
  reconcileToolCallMessages,
} from '../lib/toolCallReconciliation';
import type {
  ChatConfig,
  ChatOutlineEntry,
  Message,
  FileAttachment,
  ImageAttachment,
  ThinkingEffort,
} from '../types/api';
import { conversationTimeLabel, type ContentBlock } from '../lib/chatUtils';
import { requestStopTurn } from '../lib/stopStream';
import { isForkCommand } from '../lib/forkCommand';
import {
  buildMessageRenderPlan,
  buildTurnWorkedSeconds,
  joinRestartActivity,
  initialTranscriptStart,
} from '../lib/messageRenderPlan';
import {
  capturePrependScrollSnapshot,
  restorePrependScrollSnapshot,
  type PrependScrollSnapshot,
} from '../lib/chatScrollAnchor';
import { ChatGoalTasksScope, useGoalTasks } from '../hooks/useGoalTasks';
import { useMemory } from '../hooks/useMemory';
import { useStableCallback } from '../hooks/useStableCallback';
import { useCanvas } from '../hooks/useCanvas';
import { InlineSurfaceProvider } from './a2ui/InlineSurfaceContext';
import type { A2UISurface } from '../types/a2ui';
import { useAutoScroll } from '../hooks/useAutoScroll';
import { useUnifiedFileUpload } from '../hooks/useUnifiedFileUpload';
import { useVoiceSession } from '../hooks/useVoiceSession';
import { useProjects } from '../hooks/useProjects';
import { useVoiceHotkey, useVoiceTriggerSettings, useWakeWord } from '../hooks/useWakeWord';
import { playNotificationSound } from '../lib/notificationSound';
import { useToolApproval } from '../hooks/chat/useToolApproval';
import { useInputSuggestion } from '../hooks/chat/useInputSuggestion';
import {
  permissionApprovalsToParts,
  reconcileApprovalSeed,
  resolvedApprovalToolCallIds,
  seedHasPendingApprovals,
  useApprovalRestore,
} from '../hooks/chat/useApprovalRestore';
import { NewChatView } from './NewChatView';
import { ChatTodoPrompt } from './sidebar/RegentTodo';
import { FocalBriefing } from './chat/FocalBriefing';
import { RegentDailyBrief } from './chat/RegentDailyBrief';
import { FOCAL_CHAT_ID, parseFocalRequest } from '../lib/focalAgent';
import { FocalRequestMessage } from './chat/FocalRequestMessage';
import {
  ChatInputPanel,
  type ComposerFocusHandle,
  type FileMentionSelection,
} from './ChatInputPanel';
import { COMPOSER_EDITOR_MIN_HEIGHT_PX, composerEditorMaxHeightPx } from '../lib/composerHeight';
import { ChatImageGallery } from './ChatImageGallery';
import { ImageViewer } from './ImageViewer';
import { FileViewer } from './FileViewer';
import { BrutalDialog } from './BrutalDialog';
import {
  UserMessage,
  CanvasActionMessage,
  AssistantMessage,
  RightSidebar,
  PermissionApprovalDock,
  ChatMinimap,
  DragOverlay,
  ChatLoadFailed,
  ChatLoadSlow,
  TriggerBlock,
  TriggerReference,
  NoticeMessage,
} from './chat';
import { PageLoading } from './PageLoading';
import { SuzentBotMark } from './chat/SuzentBotMark';
import { RegentStage } from './regent/RegentStage';
import { parseCanvasActionMessage } from '../lib/canvasAction';
import { buildTriggerPlan, parseTrigger } from '../lib/triggerRows';
import { planSendFailureRecovery, type SendAction } from './chat/sendRecovery';
import { ChatChecklistStrip } from './chat/ChatChecklistStrip';
import { QueuedMessages, type QueuedMessage } from './chat/QueuedMessages';
import { moveQueuedItem } from './chat/moveQueuedItem';
import { formatQuestionAnswer, isQuestionSurface } from '../lib/questionAnswer';
import { useI18n } from '../i18n';
import { useHeartbeatRunning } from '../hooks/useHeartbeatRunning';
import { SubAgentChatFooter } from './chat/SubAgentChatFooter';
import { isSubAgentTerminal } from './chat/subAgentStatus';
import { sendSubAgentSteer } from '../hooks/useSubAgentSteer';
import { useSubAgentActivity } from '../hooks/useSubAgentActivity';
import { useSubAgentStatus, watchSubAgentTask } from '../hooks/useSubAgentStatus';
import {
  useEventBus,
  isBusStreaming,
  subscribeToBusPayloads,
  subscribeToStreamEvents,
} from '../hooks/useEventBus';
import { useNativeNotification } from '../hooks/useNativeNotification';
import { useContextUsageStore } from '../hooks/useContextUsageStore';
import { useActivatedToolsStore } from '../hooks/useActivatedToolsStore';
import type { SubAgentStatus } from './chat/SubAgentCallBlock';
import type { CitationSourcesMap } from './chat/Citations';
import { OpenFileContext } from './chat/openFileContext';
import { OpenChatContext } from './chat/openChatContext';
import { TurnMemoriesList, TurnMemoriesProvider } from './chat/TurnMemories';
import { ToolDetailContext } from './chat/toolDetailContext';
import { ChatPeekPanel } from './chat/ChatPeekPanel';
import { ChatPeekPopup, type PeekPopupContent } from './chat/ChatPeekPopup';
import { SelectionQuoteButton } from './chat/SelectionQuoteButton';
import {
  CHAT_WINDOW_ATTR,
  hasFileReference,
  readFileReference,
  requestComposerInsert,
} from '../lib/composerInsert';
import {
  markOpenedFromRegent,
  openBesideRegent,
  setRegentPeekChatId,
  setRegentSidePanelOpener,
  unmarkOpenedFromRegent,
} from '../lib/regentReturn';
import type {
  SubAgentSpawnedPayload,
  SubAgentCompletedPayload,
  SubAgentFailedPayload,
} from '../lib/streamEvents';

const NO_OUTLINE: ChatOutlineEntry[] = [];
// A page of older messages renders synchronously, so the batch size is a
// direct main-thread stall. Small enough that one page stays inside a frame
// or two, rather than one 60-message page freezing the window.
const LOAD_MORE_MESSAGES = 4;
// Start that work while there is still a screenful of runway above the reader
// instead of at the moment they hit the top, so the page lands before they
// arrive rather than as a visible stall once they have nowhere left to scroll.
const LOAD_MORE_SCROLL_THRESHOLD_PX = 600;
// How long the loading screen shows before it also offers to try again.
const CHAT_LOAD_SLOW_MS = 8_000;

export function shouldReloadAfterMissedLiveStream(state: {
  wasOptimistic: boolean;
  attachingRunStartedElsewhere: boolean;
  hadAbandoned: boolean;
}): boolean {
  return state.wasOptimistic || state.attachingRunStartedElsewhere || state.hadAbandoned;
}

export function shouldCheckNativeChatPermissions(state: {
  isBusStreaming: boolean;
  isAcpChat: boolean;
  hasNativeApprovalSeed: boolean;
}): boolean {
  if (state.isBusStreaming) return false;
  if (state.isAcpChat && !state.hasNativeApprovalSeed) return false;
  return true;
}

interface ForkRequest {
  messageIndex?: number;
  targetRuntime?: 'native' | 'acp';
  targetModel?: string;
  targetAcpAgentId?: string;
  targetAcpAgentName?: string;
  targetLabel?: string;
}

interface ForkOrigin {
  chatId: string;
  chatTitle?: string;
  messageIndex: number;
}

const ForkOriginMarker: React.FC<{
  origin: ForkOrigin;
  onOpen: (chatId: string) => void;
}> = ({ origin, onOpen }) => {
  const { t } = useI18n();
  const accessibleLabel = origin.chatTitle
    ? `${t('conversationFork.continuedFrom')}: ${origin.chatTitle}`
    : t('conversationFork.continuedFrom');

  return (
    <div className="flex items-center gap-3 py-1" role="separator">
      <div className="h-px flex-1 bg-neutral-200 dark:bg-zinc-700" />
      <button
        type="button"
        onClick={() => onOpen(origin.chatId)}
        className="inline-flex items-center gap-1.5 px-2 py-1 text-xs font-medium text-neutral-700 hover:underline focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:text-zinc-200"
        title={accessibleLabel}
        aria-label={accessibleLabel}
      >
        <svg
          viewBox="0 0 16 16"
          aria-hidden="true"
          className="h-3.5 w-3.5 fill-none stroke-current"
          strokeWidth="1.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <circle cx="5" cy="3" r="1.3" />
          <circle cx="5" cy="13" r="1.3" />
          <circle cx="11" cy="6" r="1.3" />
          <path d="M5 4.3v7.4M6.3 10.2C9.2 10.2 11 8.8 11 7.3" />
        </svg>
        <span>{t('conversationFork.continuedFrom')}</span>
      </button>
      <div className="h-px flex-1 bg-neutral-200 dark:bg-zinc-700" />
    </div>
  );
};

function formatCompactLifecycleNotice(payload: any): string | null {
  if (!payload || payload.event !== 'auto_compaction') return null;
  const source = String(payload.source || 'auto');
  const prefix = source === 'auto' ? 'Auto compaction' : 'Compaction';

  if (payload.stage === 'start') return `${prefix} running...`;
  if (payload.stage === 'skipped') return payload.message || `${prefix} skipped`;
  if (payload.stage === 'error') return payload.message || `${prefix} failed`;

  const before = Number(payload.tokens_before ?? 0);
  const after = payload.tokens_after != null ? Number(payload.tokens_after) : null;
  const fmt = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`);
  return before > 0 && after != null
    ? `${prefix} ${fmt(before)} -> ${fmt(after)}`
    : `${prefix} complete`;
}

/** What a live compaction event says, kept on its notice like a stored one. */
function compactionNoticeMetadata(payload: any): Message['metadata'] {
  const metadata: Message['metadata'] = {
    kind: 'context_compaction',
    stage: payload.stage,
    source: String(payload.source || 'auto'),
  };
  for (const key of [
    'tokens_before',
    'tokens_after',
    'reason',
    'idle_seconds',
    'summary',
    'message',
  ]) {
    if (payload[key] !== undefined && payload[key] !== null) metadata[key] = payload[key];
  }
  return metadata;
}

// ── AGUIPart[] → Store Message conversion ────────────────────────────
function escapeHtmlForStore(unsafe: string): string {
  return unsafe
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function formatUsage(usage: any): string {
  if (!usage) return '';
  const fmt = (n: number) => n.toLocaleString();
  return `Input: ${fmt(usage.input_tokens)} | Output: ${fmt(usage.output_tokens)} | Total: ${fmt(usage.total_tokens)}`;
}

function truncateForStore(value: string, limit: number): string {
  if (value.length <= limit) return value;
  return `${value.slice(0, limit)}\n... [${value.length - limit} chars truncated for display]`;
}

function extractFileMentionPaths(value: string): string[] {
  const paths = new Set<string>();
  // Bracketed mention tokens `@[<path>]` (inserted as atomic chips) — the
  // path may contain spaces, so match everything up to the closing bracket.
  const bracketPattern = /@\[([^\]]+)\]/g;
  let match: RegExpExecArray | null;
  while ((match = bracketPattern.exec(value)) !== null) {
    if (!match[1].startsWith('chat://')) paths.add(match[1]);
  }
  // Bare `@/absolute/path` mentions typed by hand (no spaces).
  const barePattern = /(^|\s)@((?:\/[^\s@]+)+)/g;
  while ((match = barePattern.exec(value)) !== null) {
    paths.add(match[2].replace(/[),.;:!?]+$/, ''));
  }
  return Array.from(paths);
}

function extractSelectedFileMentions(
  value: string,
  mentions: FileMentionSelection[]
): FileMentionSelection[] {
  const manualPaths = extractFileMentionPaths(value).map((path) => ({
    name: path.split('/').pop() || path,
    path,
    type: 'file' as const,
  }));
  // A tracked mention is present if its `@[<path>]` token is still in the text.
  const selected = mentions.filter((mention) => value.includes(`@[${mention.path}]`));
  const byPath = new Map<string, FileMentionSelection>();
  // Prefer the richer tracked mention (correct name/type) over the path-derived
  // fallback when both resolve to the same path.
  for (const mention of [...manualPaths, ...selected]) {
    byPath.set(mention.path, mention);
  }
  return Array.from(byPath.values());
}

function formatToolArgsForStore(toolName: string, args: string): string {
  if ((toolName === 'edit_file' || toolName === 'write_file') && args.length <= 200 * 1024) {
    return args;
  }
  return truncateForStore(args, 6000);
}

/**
 * Convert AG-UI streaming parts to a store Message for persistence.
 * Tool invocations are serialized as HTML <details> blocks with emoji conventions
 * so the existing historical message rendering pipeline can display them.
 */
function aguiPartsToStoreMessage(
  parts: AGUIPart[],
  usage?: any,
  role: Message['role'] = 'assistant',
  model?: string
): Message {
  // Normalize: merge duplicate tool parts (same toolCallId) so only the final
  // state is stored. Without this, a tool that went through approval-requested →
  // completed would write two 🔧 blocks, the first with data-approval-state="pending".
  const normalizedParts: AGUIPart[] = [];
  const toolIndexById = new Map<string, number>();
  for (const part of parts) {
    // Stored as its own row by the backend; the reload after the turn brings it.
    if (part.type === 'incoming-message' && part.persisted) continue;
    if (part.type === 'tool' && part.toolCallId) {
      const existingIdx = toolIndexById.get(part.toolCallId);
      if (existingIdx !== undefined) {
        const existing = normalizedParts[existingIdx];
        normalizedParts[existingIdx] = {
          ...existing,
          ...part,
          toolName: part.toolName || existing.toolName,
          args: part.args ?? existing.args,
          output: part.output ?? existing.output,
          approvalId: part.approvalId ?? existing.approvalId,
          permission: part.permission ?? existing.permission,
          permissionDecision: part.permissionDecision ?? existing.permissionDecision,
          permissionResolution: part.permissionResolution ?? existing.permissionResolution,
          outcome: part.outcome ?? existing.outcome,
          state: part.state ?? existing.state,
        };
        continue;
      }
      toolIndexById.set(part.toolCallId, normalizedParts.length);
    }
    normalizedParts.push(part);
  }

  let content = '';
  const persistedParts: AGUIPart[] = [];
  for (const part of normalizedParts) {
    if (part.type === 'text') {
      content += part.text || '';
      persistedParts.push({ ...part });
    } else if (part.type === 'reasoning') {
      const text = part.text || '';
      if (text) {
        content += `\n\n<details data-reasoning="true"><summary>Thinking</summary>\n\n${text}\n\n</details>\n\n`;
        persistedParts.push({ ...part });
      }
    } else if (part.type === 'tool') {
      const toolName = part.toolName || 'unknown';
      const toolCallId = part.toolCallId || '';
      const argsStr = formatToolArgsForStore(toolName, part.args || '');
      const outputStr = part.output != null ? truncateForStore(part.output, 12000) : undefined;
      const approvalId = part.approvalId || '';
      const stateAttr =
        part.state === 'approval-requested' && !outputStr
          ? 'pending'
          : part.state === 'error'
            ? 'denied'
            : '';
      const attrs =
        ` data-tool-call-id="${toolCallId}"` +
        (approvalId ? ` data-approval-id="${approvalId}"` : '') +
        (stateAttr ? ` data-approval-state="${stateAttr}"` : '');

      content += `\n\n<details${attrs}><summary>\u{1F527} ${toolName}</summary>\n\n<pre><code class="language-text">${escapeHtmlForStore(argsStr)}</code></pre>\n\n</details>\n\n`;
      if (outputStr != null) {
        content += `\n\n<details data-tool-call-id="${toolCallId}"><summary>\u{1F4E6} ${toolName}</summary>\n\n<pre><code class="language-text">${escapeHtmlForStore(outputStr)}</code></pre>\n\n</details>\n\n`;
      }
      persistedParts.push({ ...part, args: argsStr, output: outputStr });
    } else if (part.type === 'a2ui' && part.surface && !part.surface.deferred) {
      // Inline A2UI surface — stored as a data attribute for re-hydration.
      // Deferred surfaces (ask_question) are transient and must not persist in history.
      const encoded = encodeURIComponent(JSON.stringify(part.surface));
      content += `\n\n<div data-a2ui="${encoded}"></div>\n\n`;
      persistedParts.push({ ...part, surface: { ...part.surface } });
    } else if (part.type === 'citation-sources' && part.citationSources?.length) {
      // Citation sources travel with the message so inline badges + the sources
      // panel survive stream completion and reload. They carry no visible text.
      persistedParts.push({ ...part, citationSources: [...part.citationSources] });
    }
  }
  return {
    role,
    content,
    parts: persistedParts,
    timestamp: new Date().toISOString(),
    model: model || undefined,
    stepInfo: usage ? formatUsage(usage) : undefined,
  };
}

function finalizeInterruptedParts(parts: AGUIPart[]): AGUIPart[] {
  return parts.map((part) => {
    if (part.type === 'tool' && part.state === 'approval-requested') {
      return {
        ...part,
        state: 'error' as const,
        approvalId: undefined,
        output: part.output ?? 'Cancelled: user redirected the conversation',
      };
    }
    if (part.type === 'tool' && part.state === 'running') {
      return {
        ...part,
        state: 'error' as const,
        output: part.output ?? 'Interrupted: user redirected the conversation',
      };
    }
    return part;
  });
}

function groupedBlocksToAssistantContent(blocks: ContentBlock[]): string {
  let content = '';
  for (const block of blocks) {
    if (block.type === 'toolCall') {
      const toolName = block.toolName || 'unknown';
      const toolCallId = block.toolCallId || '';
      const argsStr = block.toolArgs || '';
      const approvalId = block.approvalId || '';
      const stateAttr =
        block.approvalState === 'pending'
          ? 'pending'
          : block.approvalState === 'denied'
            ? 'denied'
            : '';
      const attrs =
        ` data-tool-call-id="${toolCallId}"` +
        (approvalId ? ` data-approval-id="${approvalId}"` : '') +
        (stateAttr ? ` data-approval-state="${stateAttr}"` : '');

      content += `\n\n<details${attrs}><summary>\u{1F527} ${toolName}</summary>\n\n<pre><code class="language-text">${escapeHtmlForStore(argsStr)}</code></pre>\n\n</details>\n\n`;
      if (block.content) {
        content += `\n\n<details data-tool-call-id="${toolCallId}"><summary>\u{1F4E6} ${toolName}</summary>\n\n<pre><code class="language-text">${escapeHtmlForStore(block.content)}</code></pre>\n\n</details>\n\n`;
      }
    } else if (block.type === 'reasoning' && block.content.trim()) {
      content += `\n\n<details data-reasoning="true"><summary>Thinking</summary>\n\n${block.content}\n\n</details>\n\n`;
    }
  }
  return content;
}

// ── Stream seed helpers (sessionStorage) ─────────────────────────────
// Persists streaming parts across page refreshes so the frontend can
// (a) reconnect with a visual seed, or (b) detect a missed stream completion.
// How long a stop waits for the turn's own STREAM_END before the client gives
// up and tears the stream down itself. Long enough for a tool call to unwind,
// short enough that a wedged turn doesn't leave the composer disabled.
const STOP_STREAM_END_TIMEOUT_MS = 10000;
// After a call from the new-chat view ends, when to check whether the server
// discarded its chat (it decides once the realtime session has shut down).
const VOICE_DISCARD_CHECKS_MS = [500, 1500, 3000, 5000];

// Run error codes the backend sends for a failed model request, each with a
// localized explanation under chatWindow.modelErrors.
const MODEL_ERROR_CODES = new Set([
  'model_stalled',
  'model_rate_limited',
  'model_overloaded',
  'model_auth',
  'model_quota',
  'model_not_found',
  'model_context_exceeded',
]);

const STREAM_SEED_KEY = 'chat_stream_seed_v1';

interface StreamSeed {
  chatId: string;
  parts: AGUIPart[];
  /** The suspended run's parts while a resume after approval is streaming. */
  baseParts?: AGUIPart[];
  ts: number;
}

function _saveStreamSeed(chatId: string, parts: AGUIPart[], baseParts?: AGUIPart[]): void {
  try {
    const seed: StreamSeed = { chatId, parts, baseParts, ts: Date.now() };
    sessionStorage.setItem(STREAM_SEED_KEY, JSON.stringify(seed));
  } catch {
    /* storage may be full or unavailable */
  }
}

function _loadStreamSeed(chatId: string): StreamSeed | null {
  try {
    const raw = sessionStorage.getItem(STREAM_SEED_KEY);
    if (!raw) return null;
    const seed: StreamSeed = JSON.parse(raw);
    if (seed.chatId !== chatId) return null;
    if (Date.now() - seed.ts > 10 * 60 * 1000) {
      sessionStorage.removeItem(STREAM_SEED_KEY);
      return null;
    }
    return seed;
  } catch {
    return null;
  }
}

function _clearStreamSeed(chatId?: string | null): void {
  try {
    if (chatId && !_loadStreamSeed(chatId)) return;
    sessionStorage.removeItem(STREAM_SEED_KEY);
  } catch {
    /* ignore */
  }
}

/** The turn that is still streaming, rendered as the row after `messages`. */
interface LiveTurn {
  message: Message;
  parts: AGUIPart[];
  isStreaming: boolean;
  startedAtMs?: number;
  usage?: unknown;
  toolApprovalPolicy?: Record<string, string>;
}

const LIVE_ASSISTANT_MESSAGE: Message = { role: 'assistant', content: '' };

function ReplySyncIndicator({ regent }: { regent: boolean }): React.ReactElement {
  const { t } = useI18n();
  return (
    <div
      role="status"
      className="reply-sync-status flex items-center gap-2 py-2 text-xs text-neutral-500 dark:text-neutral-400"
    >
      {regent ? (
        <RegentStage size={22} state="working" />
      ) : (
        <SuzentBotMark stage="reading" size={32} interactive={false} />
      )}
      {t('chatWindow.syncingReply')}
    </div>
  );
}

// Keep the live turn in the row its saved message will occupy to preserve scroll anchors.
const MessageList: React.FC<{
  messages: Message[];
  liveTurn?: LiveTurn;
  refreshingReply: boolean;
  liveTurnStatus?: React.ReactNode;
  streamingForCurrentChat: boolean;
  messageIndexOffset?: number;
  /** Messages prepended from older pages since the chat opened; keeps row keys stable. */
  messageKeyShift?: number;
  chatId?: string;
  onImageClick?: (src: string) => void;
  onFileClick?: (filePath: string, fileName: string, shiftKey?: boolean) => void;
  onToolApproval?: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string
  ) => void;
  toolApprovalPolicy?: Record<string, string>;
  onRemoveApprovalPolicy?: (toolName: string) => void;
  onInlineAction?: (surfaceId: string, action: string, context: Record<string, unknown>) => void;
  subAgentTasks?: Record<
    string,
    { status: SubAgentStatus; resultSummary?: string; error?: string }
  >;
  onOpenSubAgentSidebar?: (taskId: string) => void;
  onStopSubAgent?: (taskId: string) => void;
  onForceWebContext?: (contextId: string) => void;
  onRetry?: () => void;
  onFork?: (messageIndex?: number) => void;
  forkingMessageIndex?: number | null;
  forkOrigin?: ForkOrigin;
  onOpenForkOrigin?: (chatId: string) => void;
  onEditUserMessage?: (newContent: string) => void;
  chatCitationSources?: CitationSourcesMap;
  fallbackModel?: string;
  /** Turn durations keyed by *absolute* message index; built from the full history. */
  turnWorkedSeconds?: Map<number, number>;
  reactionParts?: AGUIPart[];
}> = ({
  messages,
  liveTurn,
  refreshingReply,
  liveTurnStatus,
  streamingForCurrentChat,
  messageIndexOffset = 0,
  messageKeyShift = 0,
  chatId,
  onImageClick,
  onFileClick,
  onToolApproval,
  toolApprovalPolicy,
  onRemoveApprovalPolicy,
  onInlineAction,
  subAgentTasks,
  onOpenSubAgentSidebar,
  onStopSubAgent,
  onForceWebContext,
  onRetry,
  onFork,
  forkingMessageIndex,
  forkOrigin,
  onOpenForkOrigin,
  onEditUserMessage,
  chatCitationSources,
  fallbackModel,
  turnWorkedSeconds,
  reactionParts,
}) => {
  const reactions = useMemo(
    () =>
      chatId === FOCAL_CHAT_ID
        ? regentReactions(messages, reactionParts)
        : new Map<number, string>(),
    [chatId, messages, reactionParts]
  );
  const { t, locale } = useI18n();
  // hideLiveTriggerRows removes the stored restart while the stream displays it.
  const liveRestart = liveTurn?.parts.some(
    (part) =>
      part.type === 'incoming-message' &&
      part.persisted &&
      parseTrigger(part.text).kind === 'restart'
  );
  const { renderPlan, histories } = useMemo(() => {
    const renderPlan = buildMessageRenderPlan(messages, liveRestart);
    const histories =
      chatId === FOCAL_CHAT_ID
        ? undefined
        : joinRestartActivity(
            messages,
            renderPlan,
            !!liveRestart,
            messageIndexOffset,
            turnWorkedSeconds
          );
    return { renderPlan, histories };
  }, [messages, liveRestart, chatId, messageIndexOffset, turnWorkedSeconds]);
  const { groupRenders, beforeRestart } = renderPlan;
  const rows = useMemo(
    () => (liveTurn ? [...messages, liveTurn.message] : messages),
    [messages, liveTurn]
  );
  const triggerPlan = useMemo(
    () => buildTriggerPlan(rows, renderPlan.skipIndices, liveTurn ? messages.length : undefined),
    [rows, renderPlan.skipIndices, liveTurn, messages.length]
  );
  const skipIndices = useMemo(
    () => new Set([...renderPlan.skipIndices, ...triggerPlan.skipIndices]),
    [renderPlan.skipIndices, triggerPlan.skipIndices]
  );
  const resolvedCompactions = useMemo(() => resolvedCompactionFailures(messages), [messages]);

  // A fresh `() => onFork(index)` per row would hand every AssistantMessage a
  // new prop identity on each render and defeat its memo -- which is the whole
  // reason a prepend used to re-render the entire history. Hand each row a
  // callback that stays identical for as long as its fork index does; the
  // handler itself is read through a ref so a new `onFork` cannot stale it.
  const onForkRef = useRef(onFork);
  onForkRef.current = onFork;
  const forkHandlersRef = useRef(new Map<number, () => void>());
  const forkHandlersChatRef = useRef(chatId);
  if (forkHandlersChatRef.current !== chatId) {
    // Drop the cache when the conversation changes rather than letting entries
    // accumulate across every chat visited this session.
    forkHandlersChatRef.current = chatId;
    forkHandlersRef.current = new Map();
  }
  const getForkHandler = useCallback((messageEndIndex: number) => {
    let handler = forkHandlersRef.current.get(messageEndIndex);
    if (!handler) {
      handler = () => onForkRef.current?.(messageEndIndex);
      forkHandlersRef.current.set(messageEndIndex, handler);
    }
    return handler;
  }, []);

  // Index of the last non-skipped assistant message — only it shows the retry button.
  const lastAssistantIdx = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === 'assistant' && !skipIndices.has(i)) return i;
    }
    return -1;
  }, [messages, skipIndices]);

  // Index of the last visible Regent reply — only the latest Regent turn renders the live Regent mark.
  const lastVisibleRegentIdx = useMemo(() => {
    if (chatId !== FOCAL_CHAT_ID) return -1;
    for (let i = messages.length - 1; i >= 0; i--) {
      if (!skipIndices.has(i) && isVisibleRegentMessage(messages[i])) return i;
    }
    return -1;
  }, [chatId, messages, skipIndices]);

  // Index of the last user message — only it shows edit/rerun controls.
  const lastUserIdx = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === 'user' && !skipIndices.has(i)) return i;
    }
    return -1;
  }, [messages, skipIndices]);

  let previousTimestamp: string | undefined;
  return (
    <div
      className={`chat-transcript-column mx-auto space-y-6 ${chatId === FOCAL_CHAT_ID ? 'regent-conversation-list' : ''}`}
    >
      {rows.map((m, idx) => {
        if (skipIndices.has(idx)) return null; // Part of a group, rendered by representative
        const live = liveTurn && idx === messages.length ? liveTurn : undefined;

        const globalIdx = messageIndexOffset + idx;
        const rowKey = globalIdx - messageKeyShift;
        const timeLabel =
          // An event line carries its own date.
          chatId === FOCAL_CHAT_ID && !triggerPlan.rows.has(idx)
            ? conversationTimeLabel(m.timestamp, previousTimestamp, locale, {
                today: t('chatMessage.today'),
                yesterday: t('chatMessage.yesterday'),
              })
            : null;
        if (m.timestamp && !Number.isNaN(new Date(m.timestamp).getTime())) {
          previousTimestamp = m.timestamp;
        }
        const withDate = (content: React.ReactNode): React.ReactNode => (
          <React.Fragment key={rowKey}>
            {timeLabel && (
              <div className="py-2 text-center text-xs text-neutral-400 dark:text-neutral-500">
                <time dateTime={m.timestamp}>{timeLabel}</time>
              </div>
            )}
            {content}
          </React.Fragment>
        );
        const isUser = m.role === 'user';
        const isNotice = m.role === 'notice';
        const isLastMessage = live ? true : idx === messages.length - 1 && !beforeRestart.has(idx);
        const group = groupRenders.get(idx);
        const repliedTrigger = triggerPlan.replies.get(idx);
        // Elsewhere the line goes inside the reply so it lines up with the badge
        // under it, and a trigger row without a reply sits on the same edge;
        // Regent replies have no leading badge to line up with.
        const isFocal = chatId === FOCAL_CHAT_ID;
        const triggerReference = isFocal && repliedTrigger && (
          <TriggerReference entries={repliedTrigger} />
        );
        const replyContext = !isFocal && repliedTrigger && (
          <TriggerReference entries={repliedTrigger} className="mb-2" />
        );

        // Intermediate step group representative: badge shown here (top of the turn), tool pills below.
        if (group) {
          const groupedMessage: Message = {
            role: 'assistant',
            content: groupedBlocksToAssistantContent(group.mergedBlocks),
            timestamp: m.timestamp,
            model: m.model,
          };
          return withDate(
            <div
              key={rowKey}
              data-message-index={globalIdx}
              className="chat-msg-row chat-msg-row-assistant w-full flex flex-col group/message"
            >
              {triggerReference}
              <div className="flex justify-start w-full">
                <AssistantMessage
                  conversational={chatId === FOCAL_CHAT_ID}
                  regent={chatId === FOCAL_CHAT_ID}
                  showRegentIdentity={false}
                  message={groupedMessage}
                  resumedAfterRestart={beforeRestart.has(idx)}
                  workedDurationSeconds={turnWorkedSeconds?.get(globalIdx)}
                  messageIndex={globalIdx}
                  isStreaming={false}
                  refreshing={refreshingReply && idx === lastAssistantIdx && !liveTurn}
                  isLastMessage={false}
                  onFileClick={onFileClick}
                  onToolApproval={onToolApproval}
                  toolApprovalPolicy={toolApprovalPolicy}
                  onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                  onInlineAction={onInlineAction}
                  repliedTo={idx < lastUserIdx}
                  subAgentTasks={subAgentTasks}
                  onOpenSubAgentSidebar={onOpenSubAgentSidebar}
                  onStopSubAgent={onStopSubAgent}
                  onForceWebContext={onForceWebContext}
                  replyContext={replyContext}
                  chatCitationSources={chatCitationSources}
                  fallbackModel={fallbackModel}
                />
              </div>
            </div>
          );
        }

        // Canvas action message — both live `canvas_action` pills and persisted
        // `[canvas: ...]` user rows render as a quiet structured receipt.
        const canvasAction = parseCanvasActionMessage(
          m,
          t('chatMessage.canvasAction.fallbackTitle')
        );
        if (canvasAction) {
          return withDate(
            <div
              key={rowKey}
              data-message-index={globalIdx}
              className="chat-msg-row chat-msg-row-compact w-full flex justify-end pl-2 pr-2 min-w-0"
            >
              <CanvasActionMessage action={canvasAction} />
            </div>
          );
        }

        // Regent relays the user's requests as agent messages; they read as the user's.
        const focalRequest = m.role === 'system_triggered' ? parseFocalRequest(m.content) : null;
        if (focalRequest) {
          return withDate(
            <div
              key={rowKey}
              data-message-index={globalIdx}
              className="chat-msg-row chat-msg-row-user w-full flex flex-col items-end group/message"
            >
              <FocalRequestMessage
                request={focalRequest}
                message={m}
                chatId={chatId}
                onImageClick={onImageClick}
                onFileClick={onFileClick}
              />
            </div>
          );
        }

        if (m.role === 'system_triggered') {
          const triggerRuns = triggerPlan.rows.get(idx);
          if (!triggerRuns) return null;
          return withDate(
            <div
              key={rowKey}
              className="chat-msg-row chat-msg-row-compact w-full flex justify-start"
            >
              <TriggerBlock runs={triggerRuns} rowIndex={(index) => messageIndexOffset + index} />
            </div>
          );
        }

        if (isNotice) {
          return withDate(
            <div
              key={rowKey}
              data-message-index={globalIdx}
              className="chat-msg-row chat-msg-row-compact w-full flex justify-start"
            >
              <NoticeMessage message={m} resolved={resolvedCompactions.has(idx)} />
            </div>
          );
        }

        const showForkOrigin =
          forkOrigin && onOpenForkOrigin && m.raw_message_end_index === forkOrigin.messageIndex;

        return withDate(
          <React.Fragment key={rowKey}>
            <div
              data-message-index={globalIdx}
              className={`chat-msg-row ${
                isUser ? 'chat-msg-row-user' : 'chat-msg-row-assistant'
              } w-full flex flex-col group/message`}
            >
              {triggerReference}
              <div className={`flex ${isUser ? 'justify-end' : 'justify-start'} w-full`}>
                {isUser ? (
                  <UserMessage
                    message={m}
                    reaction={reactions.get(idx)}
                    chatId={chatId}
                    onImageClick={onImageClick}
                    onFileClick={onFileClick}
                    isLatest={idx === lastUserIdx && !streamingForCurrentChat}
                    onEdit={
                      idx === lastUserIdx && !streamingForCurrentChat
                        ? onEditUserMessage
                        : undefined
                    }
                    onRerun={idx === lastUserIdx && !streamingForCurrentChat ? onRetry : undefined}
                  />
                ) : (
                  <AssistantMessage
                    conversational={chatId === FOCAL_CHAT_ID}
                    regent={chatId === FOCAL_CHAT_ID}
                    showRegentIdentity={
                      chatId === FOCAL_CHAT_ID
                        ? live
                          ? true
                          : !liveTurn && idx === lastVisibleRegentIdx
                        : undefined
                    }
                    suppressQuietPrefix={
                      chatId === FOCAL_CHAT_ID
                        ? idx === 0 || messages[idx - 1]?.role !== 'user'
                        : undefined
                    }
                    message={beforeRestart.get(idx) ?? m}
                    restartHistory={histories?.get(idx)}
                    resumedAfterRestart={beforeRestart.has(idx)}
                    aguiParts={live?.parts}
                    streamStartedAtMs={live?.startedAtMs}
                    usage={live?.usage}
                    workedDurationSeconds={turnWorkedSeconds?.get(globalIdx)}
                    messageIndex={globalIdx}
                    isStreaming={live ? live.isStreaming : streamingForCurrentChat}
                    refreshing={refreshingReply && idx === lastAssistantIdx && !liveTurn}
                    isLastMessage={isLastMessage}
                    onFileClick={onFileClick}
                    onToolApproval={live ? undefined : onToolApproval}
                    toolApprovalPolicy={live ? live.toolApprovalPolicy : toolApprovalPolicy}
                    onRemoveApprovalPolicy={onRemoveApprovalPolicy}
                    onInlineAction={onInlineAction}
                    repliedTo={idx < lastUserIdx}
                    subAgentTasks={subAgentTasks}
                    onOpenSubAgentSidebar={onOpenSubAgentSidebar}
                    onStopSubAgent={onStopSubAgent}
                    onForceWebContext={onForceWebContext}
                    onRetry={
                      !live && idx === lastAssistantIdx && !streamingForCurrentChat
                        ? onRetry
                        : undefined
                    }
                    onFork={
                      onFork &&
                      !live &&
                      !streamingForCurrentChat &&
                      typeof m.raw_message_end_index === 'number'
                        ? getForkHandler(m.raw_message_end_index)
                        : undefined
                    }
                    isForking={
                      forkingMessageIndex !== null &&
                      forkingMessageIndex !== undefined &&
                      m.raw_message_end_index === forkingMessageIndex
                    }
                    replyContext={replyContext}
                    chatCitationSources={chatCitationSources}
                    fallbackModel={fallbackModel}
                  />
                )}
              </div>
            </div>
            {showForkOrigin && <ForkOriginMarker origin={forkOrigin} onOpen={onOpenForkOrigin} />}
          </React.Fragment>
        );
      })}
      {refreshingReply && !liveTurn && <ReplySyncIndicator regent={chatId === FOCAL_CHAT_ID} />}
      {liveTurnStatus && (
        <div className={chatId === FOCAL_CHAT_ID ? 'mt-2!' : 'mt-2! pl-1 pr-4 md:pr-12'}>
          {liveTurnStatus}
        </div>
      )}
    </div>
  );
};

// Memoised so scroll-driven setShowScrollButton re-renders in ChatWindow don't
// retrigger the O(n) message grouping logic.
const MessageListMemo = React.memo(MessageList);

/**
 * The main window's unsent composer content, one draft per chat, kept across a
 * ChatWindow unmount: in the console, opening settings takes this component off
 * screen and coming back mounts a new one.
 */
const composerDrafts = new ComposerDraftStore<FileMentionSelection>();

/**
 * Queued messages, kept at module scope for the same reason as the draft:
 * leaving for Memory or Skills mid-turn unmounts this component, and a queue
 * held in its state would be dropped without ever being sent.
 */
let queuedMessageStore: Record<string, QueuedMessage[]> = {};
// Regent's side panel runs a second window; each one mirrors the store.
const queueListeners = new Set<(queues: Record<string, QueuedMessage[]>) => void>();

/** Whether anything typed or queued would be lost if the app restarted now. */
export function hasUnsentComposerWork(): boolean {
  return (
    composerDrafts.hasUnsentWork() ||
    Object.values(queuedMessageStore).some((queue) => queue.length > 0)
  );
}

interface ChatWindowProps {
  /** Opens a vault page in the Memory view. */
  onOpenNote?: (target: string) => void;
  isRightSidebarOpen?: boolean;
  rightSidebarHeaderSlot?: HTMLElement | null;
  onRightSidebarToggle?: (isOpen: boolean) => void;
  onRightSidebarWidthChange?: (width: number | null) => void;
  rightSidebarMaxWidthPx?: number;
  rightSidebarWideDefaultWidthPx?: number;
  viewportWidthPx?: number;
  rightSidebarForceFullView?: boolean;
  /**
   * A second chat shown beside the current one (Regent's side panel), inside a
   * ChatScopeProvider. It keeps its own composer draft and side panel, and
   * leaves app-wide things -- the refresh seed, voice triggers, external sends
   * -- to the main window.
   */
  embedded?: boolean;
  onPeekChild?: (chatId: string) => void;
}

/** The plan and task data of the chat a ChatScopeProvider points at. */
const ScopedGoalTasks: React.FC<{ chatId: string; children: React.ReactNode }> = ({
  chatId,
  children,
}) => {
  const { currentChatProjectId } = useChatStore();
  return (
    <ChatGoalTasksScope chatId={chatId} projectId={currentChatProjectId ?? null}>
      {children}
    </ChatGoalTasksScope>
  );
};

const STREAM_SEEDS = {
  save: _saveStreamSeed,
  load: _loadStreamSeed,
  clear: _clearStreamSeed,
};
const NO_STREAM_SEEDS: typeof STREAM_SEEDS = {
  save: () => {},
  load: () => null,
  clear: () => {},
};

// An abandoned start rejects its own fetch; that is this client giving up on
// it, not a failure to report.
const isAbortError = (err: unknown) =>
  err instanceof DOMException ? err.name === 'AbortError' : false;

export const ChatWindow: React.FC<ChatWindowProps> = ({
  onOpenNote,
  isRightSidebarOpen = false,
  rightSidebarHeaderSlot,
  onRightSidebarToggle: requestRightSidebar = () => {},
  onRightSidebarWidthChange,
  rightSidebarMaxWidthPx,
  rightSidebarWideDefaultWidthPx,
  viewportWidthPx,
  rightSidebarForceFullView = false,
  embedded = false,
  onPeekChild,
}) => {
  const seeds = embedded ? NO_STREAM_SEEDS : STREAM_SEEDS;
  // A chat in Regent's side panel has no sidebar; what would open there opens
  // as a popup instead (peekPopup), and files in the file viewer.
  const requestRightSidebarRef = useRef(requestRightSidebar);
  const isRightSidebarOpenRef = useRef(isRightSidebarOpen);
  const reopenRightSidebarOnPeekCloseRef = useRef(false);
  useEffect(() => {
    requestRightSidebarRef.current = requestRightSidebar;
    isRightSidebarOpenRef.current = isRightSidebarOpen;
  });
  const onRightSidebarToggle = useCallback(
    (isOpen: boolean) => {
      if (embedded) return;
      if (isOpen) {
        reopenRightSidebarOnPeekCloseRef.current = false;
        setPeekChatId(null);
      }
      requestRightSidebarRef.current(isOpen);
    },
    [embedded]
  );
  const [peekPopup, setPeekPopup] = useState<PeekPopupContent | null>(null);
  const [rowWidthPx, setRowWidthPx] = useState(0);
  const rowObserver = useRef<ResizeObserver | null>(null);
  const attachRow = useCallback((element: HTMLDivElement | null) => {
    rowObserver.current?.disconnect();
    rowObserver.current = null;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setRowWidthPx(Math.round(entry.contentRect.width));
    });
    observer.observe(element);
    rowObserver.current = observer;
  }, []);
  // Store hooks
  const {
    messages,
    addMessage,
    config,
    backendConfig,
    setConfig,
    shouldResetNext,
    consumeResetFlag,
    updateMessage,
    truncateMessagesFrom,
    markChatRollbackExpected,
    setIsStreaming,
    currentChatId,
    currentChatMessagesLoaded,
    refreshingReply,
    streamCheckpoints,
    currentChatLoadFailed,
    currentChatHasMoreMessages,
    currentChatLoadingOlderMessages,
    currentChatEarlierCitations,
    currentChatEarlierOutline,
    loadOlderMessages,
    createNewChat,
    beginNewChat,
    loadChat,
    seedChatSnapshot,
    paginationByChat,
    retryBackendConfigNow,
    isStreaming,
    activeStreamingChatId,
    chats,
    pinnedChats,
    loadedChatMetadata,
    refreshChatListSilently,
    updateChatTitleLocally,
  } = useChatStore();

  const {
    refresh: refreshGoalTasks,
    refreshKanban,
    goal,
    tasks,
    goalChatId,
    kanban,
  } = useGoalTasks();
  const { loadCoreMemory, loadStats } = useMemory();
  useEffect(() => {
    speechQueue.reset();
    return () => speechQueue.reset();
  }, [currentChatId]);

  const canvas = useCanvas(currentChatId);
  const { t } = useI18n();
  const setHeartbeatRunning = useHeartbeatRunning((s) => s.setRunning);

  // Local state
  // The module drafts survive the main window's remounts; a side panel keeps
  // its own, so the two windows never write into each other's composer.
  const drafts = useRef(
    embedded ? new ComposerDraftStore<FileMentionSelection>() : composerDrafts
  ).current;
  const draftKey = currentChatId ?? NEW_CHAT_DRAFT_KEY;
  // The chat the composer state belongs to. It moves in a layout effect after
  // a switch, so updates queued for the previous chat still land in its draft.
  const draftKeyRef = useRef(draftKey);
  const mountDraft = useRef(drafts.read(draftKey)).current;
  const [input, setInputState] = useState(mountDraft.input);
  const setInput = useCallback(
    (value: React.SetStateAction<string>) => {
      setInputState((current) => {
        const next = typeof value === 'function' ? value(current) : value;
        drafts.write(draftKeyRef.current, { input: next });
        return next;
      });
    },
    [drafts]
  );
  // Messages held back until the running turn ends, keyed by chat.
  const [messageQueues, setMessageQueuesState] = useState(queuedMessageStore);
  useEffect(() => {
    queueListeners.add(setMessageQueuesState);
    setMessageQueuesState(queuedMessageStore);
    return () => {
      queueListeners.delete(setMessageQueuesState);
    };
  }, []);
  const setMessageQueues = useCallback(
    (update: (prev: Record<string, QueuedMessage[]>) => Record<string, QueuedMessage[]>) => {
      queuedMessageStore = update(queuedMessageStore);
      queueListeners.forEach((listener) => listener(queuedMessageStore));
    },
    []
  );
  const [viewingImage, setViewingImage] = useState<string | null>(null);
  const [viewingFile, setViewingFile] = useState<{
    path: string;
    name: string;
    anchor?: DOMRect;
    line?: number;
    snapshot?: string;
    version?: string;
  } | null>(null);
  const [pendingFork, setPendingFork] = useState<ForkRequest | null>(null);
  const [forkBusy, setForkBusy] = useState(false);
  const [forkingMessageIndex, setForkingMessageIndex] = useState<number | null>(null);
  const forkBusyRef = useRef(false);
  const [forkError, setForkError] = useState<string | null>(null);
  // `nonce` bumps on every click so re-selecting the *same* file re-triggers the
  // preview even after the user navigated back to the file list.
  const [sidebarFilePreview, setSidebarFilePreview] = useState<{
    path: string;
    name: string;
    nonce: number;
    line?: number;
    snapshot?: string;
    version?: string;
  } | null>(null);
  const [currentUsage, setCurrentUsage] = useState<any>(null);
  const {
    setUsage: setLastKnownUsage,
    setUsageForChat,
    mergeUsageForChat,
    setCompaction,
    clearUsage: clearLastKnownUsage,
  } = useContextUsageStore();
  const { addActivatedTools, clearActivatedTools } = useActivatedToolsStore();
  const [subAgentTasks, setSubAgentTasks] = useState<
    Record<string, { status: SubAgentStatus; resultSummary?: string; error?: string }>
  >({});
  const [viewingSubAgentTaskId, setViewingSubAgentTaskId] = useState<string | null>(null);
  const [forcedWebContextId, setForcedWebContextId] = useState<string | null>(null);
  // Bumped each time the user pops a chat surface out to the side panel.
  const [canvasRequestNonce, setCanvasRequestNonce] = useState(0);
  const [canvasExpandNonce, setCanvasExpandNonce] = useState(0);
  const [fileMentions, setFileMentionsState] = useState<FileMentionSelection[]>(
    mountDraft.mentions
  );
  const setFileMentions = useCallback(
    (value: React.SetStateAction<FileMentionSelection[]>) => {
      setFileMentionsState((current) => {
        const next = typeof value === 'function' ? value(current) : value;
        drafts.write(draftKeyRef.current, { mentions: next });
        return next;
      });
    },
    [drafts]
  );
  const [cronModelSelection, setCronModelSelection] = useState<{
    jobId: number;
    model: string | null;
  } | null>(null);
  const prependScrollSnapshotRef = useRef<PrependScrollSnapshot | null>(null);
  const pendingMinimapJumpRef = useRef<number | null>(null);
  const minimapJumpFrameRef = useRef<number | null>(null);
  const messagesRef = useRef<Message[]>(messages || []);
  const compactNoticeMessageRef = useRef<{ chatId: string; index: number } | null>(null);
  const {
    taskStates: agentTasks,
    onSpawned: onSubAgentSpawned,
    onCompleted: onSubAgentCompleted,
    onFailed: onSubAgentFailed,
  } = useSubAgentStatus();
  const childTaskId = currentChatId?.startsWith('subagent-') ? currentChatId.slice(9) : null;
  const childTask = childTaskId ? agentTasks[childTaskId] : undefined;
  useEffect(() => (childTaskId ? watchSubAgentTask(childTaskId) : undefined), [childTaskId]);
  useSubAgentActivity(
    childTaskId ? (currentChatId ?? undefined) : undefined,
    !!childTaskId && !isSubAgentTerminal(childTask?.status)
  );
  const notify = useNativeNotification();
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const composerFocusRef = useRef<ComposerFocusHandle | null>(null);
  const [taskProgressInSidebar, setTaskProgressInSidebar] = useState(false);
  const stopInFlightRef = useRef(false);
  // Set while a stop has been accepted by the backend and we are waiting for the
  // turn's own STREAM_END to arrive, and the timer that gives up on it.
  const [isStopping, setIsStopping] = useState(false);
  const stopFallbackRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Every stop attempt takes a token. The fallback timer and the request's own
  // continuation both check it before acting, so a stop belonging to a turn
  // that has already ended can never reach across and abandon the next one.
  const stopAttemptRef = useRef(0);
  // Retire whatever stop is outstanding. Every path that starts or ends a turn
  // goes through here, because a stop belongs to one turn: a redirect keeps
  // `isStreaming` true, so without this the old attempt's timer and response
  // stay armed over the new turn and can abandon it — or just leave the button
  // stuck on "Stopping" for a turn nobody asked to stop.
  const retireStopAttempt = useCallback(() => {
    if (stopFallbackRef.current) {
      clearTimeout(stopFallbackRef.current);
      stopFallbackRef.current = null;
    }
    stopAttemptRef.current += 1;
    stopInFlightRef.current = false;
    setIsStopping((stopping) => (stopping ? false : stopping));
  }, []);
  // The start request that has been sent but not yet answered. Stop goes live
  // the moment a turn is asked for, so a stop raised in this window reaches the
  // server before the run it names exists there: it is answered "no active
  // stream" and torn down client-side, while the start it overtook goes on to
  // register the run and stream the turn the user just stopped. Stopping waits
  // for whatever is in here, so the two requests arrive in the order the user
  // issued them.
  const pendingStartRef = useRef<{ settled: Promise<unknown>; abort: () => void } | null>(null);
  // True while a steer is in flight — prevents the normal-send finally from hiding the bubble
  const steeringRef = useRef(false);
  // True from the moment a send is accepted until it has handed off to the
  // stream. `isStreaming` only covers the part after the await chain, so
  // without this a second Enter during chat creation or file upload sent the
  // same prompt twice.
  const sendInFlightRef = useRef(false);
  // A new chat's first message cannot join the store until POST /chats
  // returns, which can take seconds while the backend is busy. Shown from here
  // meanwhile so the send is answered at once. `chatId` follows the chat being
  // created, keeping the bubble out of any other chat the user opens.
  const [pendingFirstMessage, setPendingFirstMessage] = useState<{
    chatId: string | null;
    message: Message;
  } | null>(null);

  // Ref for async callback access to current chatId
  const activeChatIdRef = useRef<string | null>(currentChatId);
  useEffect(() => {
    activeChatIdRef.current = currentChatId;
    compactNoticeMessageRef.current = null;
    prependScrollSnapshotRef.current = null;
    clearActivatedTools();
    // A compaction pass belongs to the chat that started it.
    useContextUsageStore.getState().clearCompaction();
    if (!currentChatId) {
      clearLastKnownUsage();
      return;
    }

    const cachedUsage = useContextUsageStore.getState().getUsageForChat(currentChatId);
    if (cachedUsage) {
      setLastKnownUsage(cachedUsage);
    } else {
      clearLastKnownUsage();
    }
  }, [currentChatId]);

  // Keep sub-agent UI state scoped to the currently viewed chat.
  // Without this reset, task state from the previous chat can leave the
  // agents tab incorrectly enabled after switching chats.
  useEffect(() => {
    setSubAgentTasks({});
    setViewingSubAgentTaskId(null);
    setSidebarFilePreview(null);
    setForcedWebContextId(null);
  }, [currentChatId]);

  useEffect(() => {
    messagesRef.current = messages || [];
  }, [messages]);

  const upsertCompactNotice = useCallback(
    (content: string | null, payload: any) => {
      const notice = content?.trim();
      if (!notice || !currentChatId) return;

      const stage: string | undefined = payload?.stage;
      if (stage === 'start') compactNoticeMessageRef.current = null;
      const existing = compactNoticeMessageRef.current;
      const metadata = stage ? compactionNoticeMetadata(payload) : undefined;
      const currentMessages = messagesRef.current;
      const timestamp = new Date().toISOString();

      if (
        existing?.chatId === currentChatId &&
        currentMessages[existing.index]?.role === 'notice'
      ) {
        const updatedMessages = [...currentMessages];
        updatedMessages[existing.index] = {
          ...updatedMessages[existing.index],
          content: notice,
          timestamp,
          metadata,
        };
        messagesRef.current = updatedMessages;
        updateMessage(existing.index, { content: notice, timestamp, metadata }, currentChatId);
        return;
      }

      const message: Message = { role: 'notice', content: notice, timestamp, metadata };
      compactNoticeMessageRef.current = {
        chatId: currentChatId,
        index: currentMessages.length,
      };
      messagesRef.current = [...currentMessages, message];
      addMessage(message, currentChatId);
    },
    [addMessage, currentChatId, updateMessage]
  );

  useEffect(() => {
    if (!currentChatId) return;

    const unsub = subscribeToBusPayloads((payload) => {
      if (!payload) return;

      // Background summaries finish on their own schedule, often after the
      // user has switched chats, so they are tracked for every chat.
      if (payload.chat_id && payload.event === 'precompaction') {
        useContextUsageStore.getState().setPrecompaction(payload.chat_id, {
          stage: payload.stage,
          coveredMessages: Number(payload.covered_messages ?? 0),
        });
        return;
      }
      // Whatever summary was prepared has been used or superseded.
      if (payload.chat_id && payload.event === 'auto_compaction' && payload.stage === 'complete') {
        useContextUsageStore.getState().setPrecompaction(payload.chat_id, null);
      }

      if (payload.chat_id !== currentChatId) return;

      // Live context size, emitted before every model request. Merged rather than
      // replaced so the cumulative counters from the last completed run survive
      // until this run reports its own.
      if (payload.event === 'context_usage') {
        if (payload.usage) mergeUsageForChat(currentChatId, payload.usage);
        return;
      }

      if (payload.event !== 'auto_compaction') return;
      upsertCompactNotice(formatCompactLifecycleNotice(payload), payload);
      // Publish the pass to the store so the context-window panel shows its
      // state for agent-triggered compaction too — the panel's own `useCompact`
      // progress only ever covers a compaction started from its button.
      setCompaction({
        active: payload.stage === 'start',
        stage: payload.stage,
        source: String(payload.source || 'auto'),
        label: formatCompactLifecycleNotice(payload) || 'Compaction',
      });
      // Every compaction path (manual button, /compact slash, auto) emits fresh
      // context-window usage on completion. Apply it so the panel updates the same
      // way regardless of how compaction was triggered.
      if (payload.stage === 'complete' && payload.usage) {
        setUsageForChat(currentChatId, payload.usage);
      }
    });
    return unsub;
  }, [currentChatId, upsertCompactNotice, setUsageForChat, mergeUsageForChat, setCompaction]);

  // Ref to lock the chat ID for the current stream so switching chats doesn't misroute messages
  const streamingChatIdRef = useRef<string | null>(null);

  // Set to true when the backend signals HEARTBEAT_OK — onFinish should discard the message.
  const heartbeatOkRef = useRef(false);
  const heartbeatInFlightRef = useRef(false);
  // Set to true while a live background stream is active — onFinish should skip addMessage/forceSaveNow.
  const isLiveStreamRef = useRef(false);
  // Set to true when a stream_started arrives while a live/user stream is already in flight;
  // tryConnect will retry once the current stream finishes.
  const pendingConnectRef = useRef(false);
  // True while a tryConnect is already in-flight (fetch to /chat/live is open).
  // Prevents duplicate connections when both the direct call and stream_started fire.
  const connectingRef = useRef(false);
  // Holds the current effect's tryConnect so handleSend can call it directly
  // after /chat/send returns 202, without waiting for stream_started from the bus.
  const tryConnectRef = useRef<(() => void) | null>(null);
  // Attach to the turn a start request just registered for `chatId`. If the
  // user switched chats while the request was out, tryConnectRef belongs to
  // the chat they are on now, and the global streaming flag would stay pinned
  // to a chat nobody watches, refusing every send. Release it instead and let
  // the reload-on-return path pick the turn up.
  const connectAfterStart = useCallback(
    (chatId: string) => {
      if (activeChatIdRef.current === chatId) {
        tryConnectRef.current?.();
        return;
      }
      abandonedStreamChatsRef.current.add(chatId);
      setIsStreaming(false, chatId);
    },
    [setIsStreaming]
  );
  // Captures the final AGUI parts from a live background stream so the cleanup path can
  // convert them to a persisted rich message (with tool-step HTML) after clearParts.
  const liveStreamPartsRef = useRef<AGUIPart[]>([]);
  // Chats whose live stream we silently abandoned on navigation. On return we
  // reload them from the DB so the response that streamed (and was persisted by
  // the backend) while we were away is shown.
  const abandonedStreamChatsRef = useRef<Set<string>>(new Set());
  // Snapshot of streaming parts at the moment we abandoned a chat's live stream,
  // so reconnecting can seed them back (preserving steps and in-flight tools).
  const abandonedPartsRef = useRef<Map<string, AGUIPart[]>>(new Map());
  const [approvalCheck, setApprovalCheck] = useState<{ chatId: string; retry?: () => void } | null>(
    null
  );
  // The suspended run's parts when a resume after approval starts. The resumed
  // run's replay covers only itself, so these stay underneath it -- otherwise
  // the approved card loses its args and badges and the turn splits in two.
  const resumeBasePartsRef = useRef<Map<string, AGUIPart[]>>(new Map());
  // Wall-clock start time per streaming chat, so the activity timer resumes from
  // the original start instead of resetting when the transient message remounts.
  const streamStartByChatRef = useRef<Map<string, number>>(new Map());
  const [streamDisplayRole, setStreamDisplayRole] = useState<Message['role']>('assistant');
  const [modelResponseWaiting, setModelResponseWaiting] = useState<ModelWaitState | null>(null);
  useEffect(() => {
    setModelResponseWaiting(null);
  }, [currentChatId, isStreaming]);
  const streamDisplayRoleRef = useRef<Message['role']>('assistant');

  const setCurrentStreamDisplayRole = useCallback((role: Message['role']) => {
    streamDisplayRoleRef.current = role;
    setStreamDisplayRole(role);
  }, []);

  // ── AG-UI streaming hook ─────────────────────────────────────────────
  const {
    parts: streamingParts,
    sendMessage: sendAGUI,
    stop: stopAGUIStream,
    stopSilently: stopAGUIStreamSilently,
    getParts: getStreamingParts,
    getCursor: getStreamingCursor,
    getRunId: getStreamingRunId,
    mintRunToken,
    retireRunToken,
    waitForRunId,
    whenStartRegistered,
    clearParts,
    restorePartsFromSeed,
    resolveApproval,
    addApprovalDecision,
    consumeApprovalDecisions,
    removeInlineSurface,
  } = useAGUI({
    url: `${getStreamApiBase()}/chat`,
    onSpeechResult: (chatId, part) => {
      if (activeChatIdRef.current !== chatId) return;
      const result = parseToolResultEnvelope(part.output);
      if (result?.success !== true || !result.metadata || typeof result.metadata !== 'object')
        return;
      const metadata = result.metadata as Record<string, unknown>;
      if (metadata.autoplay === false) return;

      // The stream publishes this tool result immediately after this callback.
      // Start playback on the next frame so the matching SpeechPlayer has mounted
      // and can observe the queued/playing transitions from their beginning.
      const enqueue = () => {
        if (activeChatIdRef.current !== chatId) return;
        if (metadata.engine === 'system') speechQueue.enqueue(createSpeechJob(metadata), true);
        else if (metadata.engine === 'api' && Array.isArray(metadata.saved_paths)) {
          for (const path of metadata.saved_paths) {
            if (typeof path !== 'string') continue;
            const src = `${getApiBase()}/sandbox/serve?${getSandboxParams(chatId, path, config.sandbox_volumes)}`;
            speechQueue.enqueue(createSpeechJob(metadata, src), true);
          }
        }
      };
      if (document.visibilityState === 'visible') requestAnimationFrame(enqueue);
      else setTimeout(enqueue, 0);
    },
    onFinish: async (parts, persistence) => {
      const chatId = streamingChatIdRef.current || activeChatIdRef.current;
      const finishDirect = (loadHistory: () => Promise<void>) =>
        completeDirectStream({
          isSelected: () => activeChatIdRef.current === chatId,
          ownsStream: () => streamingChatIdRef.current === chatId,
          loadHistory,
          clearChatStreaming: () => setIsStreaming(false, chatId),
          clearTransient: () => {
            streamingChatIdRef.current = null;
            clearParts();
            setCurrentUsage(null);
            setCurrentStreamDisplayRole('assistant');
          },
          clearSeed: () => seeds.clear(chatId),
        });
      if (!isLiveStreamRef.current && activeChatIdRef.current !== chatId) {
        heartbeatInFlightRef.current = false;
        setHeartbeatRunning(false, chatId);
        await finishDirect(async () => {});
        return;
      }

      const hasPendingApprovals = parts.some(
        (p) => p.type === 'tool' && p.state === 'approval-requested' && !p.output && !!p.approvalId
      );

      if (heartbeatOkRef.current) {
        // HEARTBEAT_OK: backend rolled back the messages; discard streamed content and reload.
        setHeartbeatRunning(false, null);
        heartbeatInFlightRef.current = false;
        heartbeatOkRef.current = false;
        setIsStreaming(false, chatId);
        streamingChatIdRef.current = null;
        clearParts();
        seeds.clear();
        setCurrentUsage(null);
        setCurrentStreamDisplayRole('assistant');
        // Reload chat from DB to reflect rolled-back state.
        setTimeout(
          () => {
            try {
              if (activeChatIdRef.current === chatId) loadChat(chatId!, { force: true });
            } catch {
              // The chat may disappear before the delayed refresh.
            }
          },
          persistence?.confirmed ? 0 : 300
        );
        return;
      }

      // Stream paused for HITL approvals: keep transient parts visible and
      // wait for resume before persisting to the chat history.
      if (hasPendingApprovals) {
        setIsStreaming(true, chatId);
        heartbeatInFlightRef.current = false;
        setCurrentUsage(null);
        // For live background streams (social/cron), save the parts so tryConnect's
        // cleanup can detect the pending-approval state and skip clearParts().
        if (isLiveStreamRef.current) {
          liveStreamPartsRef.current = parts;
        }
        setCurrentStreamDisplayRole('assistant');
        return;
      }

      if (isLiveStreamRef.current) {
        // Live background stream: backend already persisted the message.
        // Capture final parts so the cleanup path can persist the rich (tool-step) version.
        // Do NOT call addMessage, forceSaveNow, setIsStreaming(false), or clearParts here.
        // The live stream effect's finally() handles all cleanup AFTER loadChat resolves,
        // so streaming parts stay visible until the DB reload completes — no blank flash.
        liveStreamPartsRef.current = parts;
        streamingChatIdRef.current = null;
        setCurrentUsage(null);
        setCurrentStreamDisplayRole('assistant');
        return;
      }

      // 100% Backend Authored: instead of pushing frontend-assembled HTML,
      // load the official JSON-based chat history from the backend.
      if (heartbeatInFlightRef.current) {
        setHeartbeatRunning(false, null);
      }
      heartbeatInFlightRef.current = false;
      // Clear any stale live-stream parts from a previous background turn so
      // tryConnect's cleanup path doesn't convert them to a redundant message.
      liveStreamPartsRef.current = [];

      // Optimistic append: convert parts to HTML and store locally so the
      // message is visible immediately — no blank flash while loadChat fetches DB.
      const storeMsg = aguiPartsToStoreMessage(
        parts,
        currentUsage,
        streamDisplayRoleRef.current,
        safeConfig.model
      );
      if (storeMsg.content.trim() && !persistence?.confirmed) {
        addMessage(storeMsg, chatId!);
        if (/context compacted/i.test(storeMsg.content)) {
          upsertCompactNotice('Context compacted', null);
        }
      }

      setCurrentUsage(null);
      setCurrentStreamDisplayRole('assistant');
      const syncHistory = async () => {
        if (activeChatIdRef.current === chatId) await loadChat(chatId!, { force: true });
      };
      await finishDirect(async () => {
        if (persistence?.confirmed) {
          // The stream only reports `confirmed` after the backend acknowledged the
          // turn as persisted, so this snapshot is complete by construction — take
          // it outright rather than running the catch-up guards against a local
          // store that (deliberately) never saw this turn.
          await loadChat(chatId!, { trusted: true, throwOnError: true });
        }
      });
      if (!persistence?.confirmed) {
        // No `confirmed` means the stream ended without a persisted STREAM_END —
        // an abort, or a recovery that gave up. The local parts above are all we
        // have, so resync once the backend has had a moment to finish the write.
        setTimeout(() => syncHistory().catch(() => {}), 800);
      }

      try {
        loadCoreMemory();
        loadStats();
      } catch {
        // Memory refresh is optional after a tool result.
      }
      try {
        refreshGoalTasks();
        refreshKanban();
      } catch {
        // Task refresh is optional after a tool result.
      }
    },
    onMarkDeferred: (surfaceId) => {
      canvas.markDeferred(surfaceId);
    },
    onCustomEvent: (name, value) => {
      if (name === 'model_response_wait') {
        setModelResponseWaiting(parseModelWait(value));
        return;
      }
      if (name === 'stream_display_role') {
        const role = (value as { role?: Message['role'] })?.role;
        if (role === 'assistant' || role === 'notice') {
          setCurrentStreamDisplayRole(role);
        }
        return;
      }
      if (name === 'chat_title_updated') {
        const { chat_id: titleChatId, title } = value as { chat_id: string; title: string };
        if (titleChatId && title) updateChatTitleLocally(titleChatId, title);
        return;
      } else if (name === 'plan_refresh') {
        // Refresh goal/task sidebar after agent tool calls or stream end
        refreshGoalTasks();
        refreshKanban();
      } else if (name === 'usage_update') {
        setCurrentUsage(value);
        const chatId = streamingChatIdRef.current || activeChatIdRef.current;
        if (chatId) {
          setUsageForChat(chatId, value as any);
        } else {
          setLastKnownUsage(value as any);
        }
      } else if (name === 'heartbeat_ok') {
        // Backend signals that this heartbeat run was OK and messages were rolled back.
        heartbeatOkRef.current = true;
      } else if (name === 'subagent_spawned') {
        const p = value as SubAgentSpawnedPayload;
        onSubAgentSpawned(p);
        setSubAgentTasks((prev) => ({ ...prev, [p.task_id]: { status: 'running' } }));
      } else if (name === 'subagent_completed') {
        const p = value as SubAgentCompletedPayload;
        onSubAgentCompleted(p);
        setSubAgentTasks((prev) => ({
          ...prev,
          [p.task_id]: { status: 'completed', resultSummary: p.result_summary },
        }));
      } else if (name === 'subagent_failed') {
        const p = value as SubAgentFailedPayload;
        onSubAgentFailed(p);
        setSubAgentTasks((prev) => ({
          ...prev,
          [p.task_id]: { status: 'failed', error: p.error },
        }));
      } else if (name === 'image_not_supported') {
        // Active model lacks vision; backend stripped the image(s) but kept them
        // on disk so analyze_visual can still inspect them. Surface the warning
        // as an in-chat notice rather than a transient status-bar toast.
        const payload = value as { message?: string; chat_id?: string } | null;
        const msg = payload?.message || "The current model can't read images.";
        const targetChatId =
          payload?.chat_id || streamingChatIdRef.current || activeChatIdRef.current;
        if (targetChatId) {
          addMessage({ role: 'notice', content: `⚠️ ${msg}` }, targetChatId);
        }
      } else if (name === 'tool_activated') {
        const { toolNames } = value as { toolNames: string[] };
        if (Array.isArray(toolNames)) addActivatedTools(toolNames);
      } else if (name === 'a2ui.render') {
        const rawSurface = value as (A2UISurface & { chatId?: string }) | null;
        if (
          !rawSurface ||
          typeof rawSurface !== 'object' ||
          !('id' in rawSurface) ||
          !('component' in rawSurface)
        ) {
          return;
        }
        const sourceChatId =
          rawSurface.chatId || streamingChatIdRef.current || activeStreamingChatId || null;
        const viewedChatId = activeChatIdRef.current;
        if (sourceChatId && viewedChatId && sourceChatId !== viewedChatId) {
          return;
        }
        const { chatId: _eventChatId, ...surfaceData } = rawSurface;
        const surface = surfaceData as A2UISurface;
        if (isQuestionSurface(surface)) {
          if (surface.deferred && surface.id) canvas.markDeferred(surface.id);
          return;
        }
        const targetChatId = sourceChatId || viewedChatId;
        const isFirst = !canvas.hasSurfaces || canvas.surfacesChatId !== targetChatId;
        canvas.setSurface(surface, targetChatId);
        if (isFirst) {
          onRightSidebarToggle(true);
        }
      }
    },
    onError: (error, parts = []) => {
      console.error('AG-UI error:', error);
      const chatId = streamingChatIdRef.current || activeStreamingChatId || activeChatIdRef.current;
      const wasHeartbeat = heartbeatInFlightRef.current;
      if (wasHeartbeat) setHeartbeatRunning(false, null);
      heartbeatInFlightRef.current = false;
      heartbeatOkRef.current = false;
      streamingChatIdRef.current = null;
      isLiveStreamRef.current = false;
      retireStopAttempt();
      pendingConnectRef.current = false;
      setIsStreaming(false, chatId);
      if (chatId) {
        streamStartByChatRef.current.delete(chatId);
        abandonedPartsRef.current.delete(chatId);
      }
      const errorMessage = typeof error?.message === 'string' ? error.message : '';
      const isOutputValidationRetryError =
        errorMessage.includes('output validation') &&
        errorMessage.includes('Exceeded maximum retries');

      const recoveryMessages = {
        unavailable: t('chatWindow.streamRecoveryUnavailable'),
        persistence: t('chatWindow.streamPersistenceFailed'),
        interrupted: t('chatWindow.streamInterrupted'),
      };
      const modelErrorCode =
        error instanceof RunError && error.code && MODEL_ERROR_CODES.has(error.code)
          ? error.code
          : null;
      const displayMessage =
        error instanceof StreamRecoveryError
          ? recoveryMessages[error.reason]
          : isOutputValidationRetryError
            ? t('chatWindow.outputValidationRetryError')
            : modelErrorCode
              ? t(`chatWindow.modelErrors.${modelErrorCode}`, { detail: errorMessage })
              : errorMessage || t('chatWindow.genericError');

      if (!wasHeartbeat) {
        const errorRow = {
          content: `\u26a0\ufe0f Error: ${displayMessage}`,
          metadata:
            error instanceof StreamRecoveryError && error.reason === 'interrupted'
              ? { kind: 'stream-interrupted' }
              : undefined,
        };
        const partialMessage = aguiPartsToStoreMessage(
          parts,
          currentUsage,
          streamDisplayRoleRef.current,
          safeConfig.model
        );
        if (partialMessage.content.trim()) {
          addMessage(partialMessage, chatId);
          addMessage({ role: 'notice', ...errorRow }, chatId);
        } else {
          addMessage({ role: 'assistant', ...errorRow }, chatId);
        }
      }
      clearParts();
      seeds.clear();
      setCurrentUsage(null);
      liveStreamPartsRef.current = [];
      setCurrentStreamDisplayRole('assistant');
    },
  });

  // Listen for external message triggers (e.g. from Heartbeat "Run Now")
  useEffect(() => {
    if (embedded) return;
    const handler = (e: any) => {
      const { body, options } = e.detail || {};
      const isHeartbeat = Boolean(body?.is_heartbeat);
      heartbeatInFlightRef.current = isHeartbeat;
      if (body) {
        const chatId = body.chat_id || currentChatId;
        if (isHeartbeat) setHeartbeatRunning(true, chatId);
        // Mirror what handleSend does so the streaming overlay renders.
        setIsStreaming(true, chatId);
        // This is a new turn, so a stop left over from the previous one has
        // nothing left to stop: retire it before it can abandon this stream.
        retireStopAttempt();
        streamingChatIdRef.current = chatId;
        sendAGUI(body, options)
          .catch((err) => {
            heartbeatInFlightRef.current = false;
            if (isHeartbeat) setHeartbeatRunning(false, null);
            console.error('[ChatWindow] External sendAGUI failed:', err);
          })
          .finally(() => {
            setIsStreaming(false, chatId);
          });
      }
    };
    window.addEventListener('agui:send-message', handler);
    return () => window.removeEventListener('agui:send-message', handler);
  }, [embedded, sendAGUI, currentChatId, setHeartbeatRunning, setIsStreaming, retireStopAttempt]);

  // Save the current streaming parts to sessionStorage on page hide so they
  // can be used as a seed (or to detect a missed completion) after a refresh.
  useEffect(() => {
    const saveOnHide = () => {
      const chatId = streamingChatIdRef.current;
      if (!chatId) return;
      const parts = getStreamingParts();
      if (parts.length > 0) {
        seeds.save(chatId, parts, resumeBasePartsRef.current.get(chatId));
      }
    };
    document.addEventListener('visibilitychange', saveOnHide);
    window.addEventListener('beforeunload', saveOnHide);
    return () => {
      document.removeEventListener('visibilitychange', saveOnHide);
      window.removeEventListener('beforeunload', saveOnHide);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [getStreamingParts]);

  const {
    restorePendingApprovals,
    clearIfResolved,
    beginPermissionCheck,
    invalidatePermissionCheck,
  } = useApprovalRestore({
    restorePartsFromSeed,
    setIsStreaming,
    clearParts,
    streamingChatIdRef,
  });

  const trackPendingStart = useCallback(
    <T,>(started: Promise<T>, abort: () => void): Promise<T> => {
      invalidatePermissionCheck();
      const entry = { settled: started as Promise<unknown>, abort };
      entry.settled = started.finally(() => {
        // Only if nothing newer has taken its place: a redirect starts its own
        // turn while this one is still settling.
        if (pendingStartRef.current === entry) pendingStartRef.current = null;
      });
      pendingStartRef.current = entry;
      return entry.settled as Promise<T>;
    },
    [invalidatePermissionCheck]
  );

  // Resume a tool-approval stream via the background queue so it is
  // reconnectable after a page refresh (same pattern as /chat/send).
  const resumeViaQueue = useCallback(
    async (body: Record<string, unknown>) => {
      const chatId = (body.chat_id as string) || streamingChatIdRef.current || currentChatId;
      if (!chatId) return;

      // Save current parts as seed so tryConnect's reconnect can show prior steps.
      const currentParts = getStreamingParts();
      if (currentParts.length > 0) {
        abandonedPartsRef.current.set(chatId, currentParts);
        resumeBasePartsRef.current.set(chatId, currentParts);
      }

      // Name the turn: this POST starts one, and until /chat/live yields its
      // first frame the token is the only name a stop has for it. Keep the name
      // this request minted: by the time the request settles a redirect may have
      // minted a newer one, and retiring that would leave the turn now running
      // nameless.
      const runToken = mintRunToken(chatId);
      // Before the POST: a fast turn can end before its 202 arrives.
      watchForReply(chatId);
      // A resume is a start like any other -- the approval dialog already put
      // the chat back into streaming, so Stop is live over this request too.
      const resumeAbort = new AbortController();
      let resp: Response;
      try {
        resp = await trackPendingStart(
          fetch(`${getApiBase()}${resourcePaths.send()}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ...body, client_run_token: runToken }),
            signal: resumeAbort.signal,
          }),
          () => resumeAbort.abort()
        );
      } catch (err) {
        // The turn never started; the name minted for it must not outlive it.
        forgetReply(chatId);
        retireRunToken(runToken);
        resumeBasePartsRef.current.delete(chatId);
        throw err;
      }

      if (!resp.ok) {
        forgetReply(chatId);
        retireRunToken(runToken);
        resumeBasePartsRef.current.delete(chatId);
        const msg =
          resp.status === 409 ? 'Chat is already responding' : `Resume failed (${resp.status})`;
        notify(msg);
        throw new Error(msg);
      }
      // 202: the previous (suspended) stream has ended, but its onFinish pending-
      // approval branch left streamingChatIdRef pinned to this chat. That pin would
      // make tryConnect's guard skip the reconnect, so the resume stream would never
      // be consumed. Clear the live-stream refs so tryConnect can attach; its
      // onStreamStart re-pins streamingChatIdRef correctly.
      streamingChatIdRef.current = null;
      isLiveStreamRef.current = false;
      // Connect immediately rather than waiting for stream_started from the bus.
      connectAfterStart(chatId);
    },
    [
      currentChatId,
      connectAfterStart,
      getStreamingParts,
      mintRunToken,
      retireRunToken,
      notify,
      trackPendingStart,
    ]
  );

  // Recover from a rejected send/steer/retry/edit POST.
  //
  // A 409 means the previous turn is still producing output server-side. The
  // caller has already torn down its optimistic state (parts cleared, streaming
  // flag set, sometimes a user bubble appended or history truncated), so going
  // idle here would leave the UI blank while the backend keeps streaming into a
  // queue nobody reads — the response only reappeared after a manual refresh.
  // Instead we re-seed the cleared parts, resync the history from the database,
  // and re-attach to /chat/live so the turn finishes rendering in place.
  const recoverFromSendFailure = useCallback(
    (
      chatId: string,
      status: number,
      action: SendAction,
      opts?: { seedParts?: AGUIPart[]; restoreInput?: string; runToken?: string }
    ): boolean => {
      const plan = planSendFailureRecovery(status, action);
      notify(t(plan.messageKey, plan.messageParams));

      // The turn this client named was never accepted -- a 409 means another
      // one is already running. Drop the name now: the reattach below is a
      // probe on this same chat, and it would otherwise carry that dead name
      // into a stop meant for the turn that really is running.
      //
      // Retire only the name this rejected request minted. A redirect issued
      // while it was in flight has already installed the replacement turn's
      // name, and clearing that would leave the turn that really is running
      // without one until its first frame arrives.
      retireRunToken(opts?.runToken);

      // And retire the stop that was waiting for this start. It was raised for
      // the turn this request was asking for, and that turn was never accepted;
      // left standing, it resumes after this recovery, reads the name of the
      // turn that really is running -- the one the reattach below puts back on
      // screen -- and cancels that instead.
      retireStopAttempt();

      if (!plan.reattach) {
        forgetReply(chatId);
        setIsStreaming(false, chatId);
        return false;
      }

      if (opts?.seedParts?.length) {
        abandonedPartsRef.current.set(chatId, opts.seedParts);
      }

      if (activeChatIdRef.current !== chatId) {
        // The user moved on. isStreaming is a single foreground flag, so leaving
        // it set for a chat nobody is watching would block sending in the chat
        // they ARE watching, with nothing subscribed to clear it. Release it and
        // let the reload-on-return path pick this chat up — loadChat() would drag
        // them back, and tryConnectRef now belongs to a different chat.
        setIsStreaming(false, chatId);
        abandonedStreamChatsRef.current.add(chatId);
        return true;
      }

      setIsStreaming(true, chatId);
      const pendingInput = opts?.restoreInput;
      if (plan.restoreInput && pendingInput) {
        setInput((current) => (current.trim() ? current : pendingInput));
      }
      // The backend never accepted this turn, so the user bubble the caller
      // appended and any history it truncated are fiction. This is not the
      // optimistic-then-catch-up case the rollback flag models — the server is
      // simply authoritative — so take its snapshot outright.
      loadChat(chatId, { authoritative: true }).catch(() => {});
      tryConnectRef.current?.();
      return true;
    },
    [loadChat, retireRunToken, retireStopAttempt, setInput, setIsStreaming, notify, t]
  );

  const { handleToolApproval } = useToolApproval({
    currentChatId,
    activeStreamingChatId,
    config,
    messages,
    streamingParts,
    streamingChatIdRef,
    activeChatIdRef,
    retireStopAttempt,
    setConfig,
    updateMessage,
    setIsStreaming,
    resumeStream: resumeViaQueue,
    resolveApproval: useCallback<typeof resolveApproval>(
      (...args) => {
        invalidatePermissionCheck();
        resolveApproval(...args);
      },
      [invalidatePermissionCheck, resolveApproval]
    ),
    addApprovalDecision,
    consumeApprovalDecisions,
  });

  // Remove a tool from the approval policy
  const handleRemoveApprovalPolicy = useCallback(
    (toolName: string) => {
      setConfig((prev) => {
        if (!prev.tool_approval_policy) return prev;
        const { [toolName]: _, ...rest } = prev.tool_approval_policy;
        return {
          ...prev,
          tool_approval_policy: rest,
        };
      });
    },
    [setConfig]
  );

  // handleCanvasDispatch is defined after safeConfig below

  // Realtime voice lives here, not in the composer: the new-chat view hands
  // over to the conversation view mid-session, and the session must survive it.
  // The voice session only binds a chat; delegated turns stream into the
  // chat window over the background bus like any other turn.
  // The chat the call belongs to: the one it started from (null for a new
  // chat) until the server binds it, then the bound chat.
  const voiceChatIdRef = useRef<string | null>(null);
  const voiceSession = useVoiceSession(
    useCallback(
      (chatId: string) => {
        voiceChatIdRef.current = chatId;
        void loadChat(chatId, { force: true });
        void refreshChatListSilently(undefined, true);
      },
      [loadChat, refreshChatListSilently]
    )
  );
  // A call from the new-chat view creates its chat in the picked project.
  const { currentProjectId } = useProjects();
  // A call from the new-chat view creates its chat on the server, which
  // deletes it when the call ends if nothing reached Suzent.
  const voiceCreatedChatRef = useRef(false);
  const voice: typeof voiceSession = {
    ...voiceSession,
    start: (chatId: string | null) => {
      voiceChatIdRef.current = chatId;
      voiceCreatedChatRef.current = chatId === null;
      voiceSession.start(chatId, chatId ? null : currentProjectId);
    },
  };
  // Only the server knows whether the call handed anything over, and it
  // decides after the socket is gone, so ask it rather than guess.
  const reconcileVoiceChat = useCallback(
    async (chatId: string) => {
      for (const delayMs of VOICE_DISCARD_CHECKS_MS) {
        await new Promise((resolve) => setTimeout(resolve, delayMs));
        let res: Response;
        try {
          res = await fetch(`${getApiBase()}${resourcePaths.chat(chatId)}`);
        } catch {
          continue;
        }
        if (res.status === 404) {
          if (activeChatIdRef.current === chatId && messagesRef.current.length === 0) {
            beginNewChat();
          }
          // A forced refresh supersedes any list request still in flight.
          void refreshChatListSilently(undefined, true);
          return;
        }
        if (!res.ok) continue;
        const chat = (await res.json()) as { messages?: unknown[] };
        if (chat.messages?.length) return;
      }
    },
    [beginNewChat, refreshChatListSilently]
  );
  const voiceWasActiveRef = useRef(false);
  useEffect(() => {
    const wasActive = voiceWasActiveRef.current;
    voiceWasActiveRef.current = voiceSession.active;
    if (!wasActive || voiceSession.active || !voiceCreatedChatRef.current) return;
    voiceCreatedChatRef.current = false;
    const chatId = voiceChatIdRef.current;
    if (chatId) void reconcileVoiceChat(chatId);
    // Only the end of a call should run this.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voiceSession.active]);
  // Voice is bound to one chat; leaving it ends the session, including while
  // it is still connecting (otherwise binding would pull the user back).
  useEffect(() => {
    if (voice.active && (currentChatId ?? null) !== voiceChatIdRef.current) {
      voice.stop();
    }
    // `voice` changes every render; only a chat switch should re-run this.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentChatId]);

  // Custom hooks
  const {
    selectedFiles,
    setSelectedFiles,
    isDragging,
    fileInputRef,
    handleFileSelect,
    handlePaste,
    removeFile,
    clearFiles,
    handleDragEnter,
    handleDragLeave,
    handleDragOver,
    handleDrop,
    uploadFiles,
    uploadProgress,
    isUploading,
    error: fileError,
  } = useUnifiedFileUpload(mountDraft.files);

  // Set while a send from the new-chat composer waits for its chat to exist
  // (holding the ids of already-existing chats so switching to one does not
  // steal the draft), or the created chat's id once known.
  const carryNewChatDraftRef = useRef<{ knownIds: Set<string>; createdId: string | null } | null>(
    null
  );
  // The attachments a chat switch loaded, until `selectedFiles` holds them: the
  // render that switched still carries the previous chat's, which must not be
  // filed under the new one.
  const loadingDraftFilesRef = useRef<File[] | null>(null);
  useEffect(() => {
    if (loadingDraftFilesRef.current) {
      if (selectedFiles !== loadingDraftFilesRef.current) return;
      loadingDraftFilesRef.current = null;
    }
    drafts.write(draftKeyRef.current, { files: selectedFiles });
  }, [drafts, selectedFiles]);
  useLayoutEffect(() => {
    const previousKey = draftKeyRef.current;
    if (previousKey === draftKey) return;
    drafts.write(previousKey, { files: selectedFiles });
    const carry = carryNewChatDraftRef.current;
    if (
      carry &&
      previousKey === NEW_CHAT_DRAFT_KEY &&
      (carry.createdId ? carry.createdId === draftKey : !carry.knownIds.has(draftKey))
    ) {
      carryNewChatDraftRef.current = null;
      drafts.move(previousKey, draftKey);
    }
    draftKeyRef.current = draftKey;
    const next = drafts.read(draftKey);
    loadingDraftFilesRef.current = next.files;
    setInputState(next.input);
    setFileMentionsState(next.mentions);
    setSelectedFiles(next.files);
    // Only a chat switch moves the composer to another draft.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftKey]);

  const safeBackendConfig = backendConfig || null;
  const streamingForCurrentChat = isStreaming && activeStreamingChatId === currentChatId;
  // Keep transient tool approvals attached to their source chat.
  // Without this guard, switching chats can render stale approval UI
  // from a different chat because AG-UI parts are kept for resume.
  const transientPartsChatId = streamingChatIdRef.current || activeStreamingChatId;
  const hasPendingTransientApprovals =
    transientPartsChatId === currentChatId && seedHasPendingApprovals(streamingParts);
  // Paint the last observed turn on the switch itself, before the observe POST returns.
  const preview =
    currentChatId && !hasPendingTransientApprovals
      ? streamCheckpoints.get(currentChatId)
      : undefined;
  const displayParts = preview?.parts ?? streamingParts;
  const previewApproval = !!preview && seedHasPendingApprovals(preview.parts);
  const verification = previewApproval
    ? {}
    : approvalCheck?.chatId === currentChatId
      ? approvalCheck
      : undefined;
  const displayRole = preview?.role ?? streamDisplayRole;
  const showTransientAssistant =
    !!preview || streamingForCurrentChat || hasPendingTransientApprovals;
  const liveStartedAtMs =
    preview?.startedAtMs ??
    (currentChatId ? streamStartByChatRef.current.get(currentChatId) : undefined);

  // Safe values
  const pendingFirstMessageHere =
    pendingFirstMessage && pendingFirstMessage.chatId === currentChatId
      ? pendingFirstMessage.message
      : null;
  const livePresentation = useMemo(() => {
    const parts = showTransientAssistant ? displayParts : [];
    const history = hideLiveTriggerRows(
      hideStreamingDrafts(
        pendingFirstMessageHere ? [...messages, pendingFirstMessageHere] : messages,
        parts.length > 0
      ),
      parts
    );
    return displayRole === 'assistant'
      ? mergeLiveToolContinuation(history, parts)
      : { messages: history, parts };
  }, [messages, pendingFirstMessageHere, showTransientAssistant, displayRole, displayParts]);
  const reconciledMessages = useMemo(
    () => reconcileToolCallMessages(livePresentation.messages, livePresentation.parts),
    [livePresentation]
  );
  // `reconcileToolCallMessages` rebuilds the array on every streaming chunk,
  // and a token delta never touches a settled message. Handing a fresh identity
  // downstream anyway re-renders the whole history -- render plan, minimap
  // markers, every tool block -- per token, which is what makes scrolling crawl
  // while the agent works. Keep the previous array whenever it is element-wise
  // unchanged so the memoised consumers can bail out.
  const stableMessagesRef = useRef<Message[]>(reconciledMessages);
  const safeMessages = useMemo(() => {
    const previous = stableMessagesRef.current;
    if (
      previous.length === reconciledMessages.length &&
      previous.every((message, index) => message === reconciledMessages[index])
    ) {
      return previous;
    }
    stableMessagesRef.current = reconciledMessages;
    return reconciledMessages;
  }, [reconciledMessages]);
  const inputSuggestion = useInputSuggestion({
    chatId: currentChatId,
    messages: safeMessages,
    streaming: streamingForCurrentChat,
  });
  // Rows are keyed by position, and a page of older history from the server
  // shifts every position. Keyed raw, that remounted the whole transcript on
  // each page: the scroll anchor died with its nodes and the reader was thrown
  // to the last message. Counting what was prepended keeps each row's key.
  const prependShiftRef = useRef<{
    chatId: string | null;
    firstEnd: number | undefined;
    shift: number;
  }>({ chatId: null, firstEnd: undefined, shift: 0 });
  const messageKeyShift = useMemo(() => {
    const state = prependShiftRef.current;
    const firstEnd = safeMessages[0]?.raw_message_end_index;
    if (state.chatId !== currentChatId) {
      state.chatId = currentChatId;
      state.shift = 0;
    } else if (typeof state.firstEnd === 'number' && firstEnd !== state.firstEnd) {
      const previousFirst = safeMessages.findIndex(
        (m) => m.raw_message_end_index === state.firstEnd
      );
      if (previousFirst > 0) state.shift += previousFirst;
    }
    state.firstEnd = firstEnd;
    return state.shift;
  }, [currentChatId, safeMessages]);
  // Anchor to the same stable key as the rows. Appending a reply shouldn't
  // evict the prompt, and a switch must never inherit an expanded history.
  const [windowStart, setWindowStart] = useState<{ chatId: string | null; key: number } | null>(
    null
  );
  const initialStart = initialTranscriptStart(safeMessages);
  const visibleMessageStartIndex =
    windowStart?.chatId === currentChatId
      ? Math.max(0, Math.min(initialStart, windowStart.key + messageKeyShift))
      : initialStart;
  if (windowStart?.chatId !== currentChatId && safeMessages.length) {
    setWindowStart({ chatId: currentChatId, key: initialStart - messageKeyShift });
  } else if (!safeMessages.length && windowStart) {
    setWindowStart(null);
  }
  const visibleMessages = useMemo(
    () => safeMessages.slice(visibleMessageStartIndex),
    [safeMessages, visibleMessageStartIndex]
  );
  // Built from the whole history rather than the rendered window: a turn's
  // duration must not change as older messages load in.
  const turnWorkedSecondsByMessageIndex = useMemo(
    () => buildTurnWorkedSeconds(safeMessages),
    [safeMessages]
  );

  // Chat-wide citation sources: aggregate every message's citation-sources parts
  // (plus the live streaming parts) into one map. Source ids are globally unique
  // across turns (t{turn}_src_n), so a single flat map lets a badge in any
  // message resolve a source registered in any (earlier) turn.
  const citationSourcesRef = useRef<CitationSourcesMap>(new Map());
  const chatCitationSources = useMemo<CitationSourcesMap>(() => {
    const map: CitationSourcesMap = new Map();
    for (const s of currentChatEarlierCitations) {
      if (!map.has(s.id)) map.set(s.id, s);
    }
    const addParts = (parts?: AGUIPart[]) => {
      for (const p of parts || []) {
        if (p.type === 'citation-sources' && p.citationSources) {
          for (const s of p.citationSources) if (!map.has(s.id)) map.set(s.id, s);
        }
      }
    };
    for (const m of messages) addParts(m.parts);
    if (showTransientAssistant) addParts(displayParts);
    // This map is a React context value read by every MarkdownRenderer. A fresh
    // identity re-renders all of them, and their `components` map is keyed into
    // React's element type — so a pointless new Map on each streaming chunk
    // would remount every message's DOM and wipe the user's selection. Reuse
    // the previous map whenever the set of sources is unchanged.
    const previous = citationSourcesRef.current;
    if (previous.size === map.size && [...map.keys()].every((id) => previous.has(id))) {
      return previous;
    }
    citationSourcesRef.current = map;
    return map;
  }, [currentChatEarlierCitations, messages, displayParts, showTransientAssistant]);
  const hasHiddenOlderMessages = visibleMessageStartIndex > 0 || currentChatHasMoreMessages;
  const _prefs = backendConfig?.userPreferences;
  const _base = config || { model: '', agent: '', tools: [] as string[] };
  // Platform chats fall back to user preferences when they have no explicit
  // model/agent. Social chats persist the shared selector in chat config; cron
  // chats additionally synchronize it with the scheduled job's model_override.
  const _isPlatformChat = !!config?.platform;
  const _isCronChat = config?.platform?.toLowerCase() === 'cron';
  const cronJobId =
    config?.cron_job_id ??
    (_isCronChat && currentChatId?.startsWith('cron-')
      ? Number(currentChatId.slice('cron-'.length))
      : undefined);
  const cronModelOverride =
    cronModelSelection && cronModelSelection.jobId === cronJobId ? cronModelSelection.model : null;
  const safeConfig = stripDenyApprovalPolicies({
    ..._base,
    model:
      (_isCronChat ? cronModelOverride : null) ||
      _base.model ||
      (_isPlatformChat ? _prefs?.model || backendConfig?.models?.[0] || '' : ''),
    agent:
      _base.agent || (_isPlatformChat ? _prefs?.agent || backendConfig?.agents?.[0] || '' : ''),
    tools: _base.tools?.length ? _base.tools : _isPlatformChat ? (_prefs?.tools ?? []) : [],
  });

  // `safeConfig` is rebuilt on every render, so passing its policy object
  // straight into the memoised message list would defeat the memo and re-render
  // the whole history on each streaming chunk. Hold the previous object while
  // its contents are unchanged.
  const toolApprovalPolicy = safeConfig.tool_approval_policy;
  const stableToolApprovalPolicyRef = useRef(toolApprovalPolicy);
  const stableToolApprovalPolicy = useMemo(() => {
    const previous = stableToolApprovalPolicyRef.current;
    const previousKeys = Object.keys(previous ?? {});
    const nextKeys = Object.keys(toolApprovalPolicy ?? {});
    if (
      previousKeys.length === nextKeys.length &&
      nextKeys.every((key) => previous?.[key] === toolApprovalPolicy?.[key])
    ) {
      return previous;
    }
    stableToolApprovalPolicyRef.current = toolApprovalPolicy;
    return toolApprovalPolicy;
  }, [toolApprovalPolicy]);

  const liveTurn = useMemo<LiveTurn | undefined>(() => {
    if (!showTransientAssistant) return undefined;
    return {
      message:
        displayRole === 'notice'
          ? aguiPartsToStoreMessage(displayParts, currentUsage, 'notice')
          : LIVE_ASSISTANT_MESSAGE,
      parts: livePresentation.parts,
      isStreaming: !!preview || streamingForCurrentChat,
      startedAtMs: liveStartedAtMs,
      usage: currentUsage,
      toolApprovalPolicy: stableToolApprovalPolicy,
    };
  }, [
    showTransientAssistant,
    preview,
    displayRole,
    displayParts,
    livePresentation.parts,
    currentUsage,
    streamingForCurrentChat,
    liveStartedAtMs,
    stableToolApprovalPolicy,
  ]);

  const liveTurnStatus = useMemo(() => {
    // The live rail already animates the bot for the cached step.
    if (preview) return undefined;
    if (!streamingForCurrentChat || !modelResponseWaiting) return undefined;
    return (
      <ModelWaitNotice
        key={modelResponseWaiting.waitId}
        wait={modelResponseWaiting}
        onExtend={async (waitId) => {
          const runId = getStreamingRunId();
          if (!currentChatId || !runId) return false;
          return requestModelWaitExtension(getApiBase(), currentChatId, runId, waitId);
        }}
      />
    );
  }, [currentChatId, getStreamingRunId, modelResponseWaiting, streamingForCurrentChat, preview]);

  useEffect(() => {
    if (!_isCronChat || !Number.isFinite(cronJobId)) {
      setCronModelSelection(null);
      return;
    }

    let cancelled = false;
    fetchCronJobs()
      .then((jobs) => {
        if (cancelled) return;
        const job = jobs.find((item) => item.id === cronJobId);
        setCronModelSelection({
          jobId: cronJobId!,
          model: job?.model_override || null,
        });
      })
      .catch((error) => {
        if (!cancelled) {
          console.warn('Failed to load cron model override:', error);
          setCronModelSelection(null);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [_isCronChat, cronJobId]);

  const handleInputModelChange = useCallback(
    (model: string, nextThinking?: ThinkingEffort) => {
      const previousModel = safeConfig.model;
      const previousThinking = safeConfig.thinking;
      setConfig((prev) => ({
        ...prev,
        model,
        ...(nextThinking !== undefined ? { thinking: nextThinking } : {}),
      }));

      if (!_isCronChat || !Number.isFinite(cronJobId)) return;

      setCronModelSelection({ jobId: cronJobId!, model });
      void updateCronJob(cronJobId!, { model_override: model }).catch((error) => {
        console.error('Failed to update cron model override:', error);
        setCronModelSelection({ jobId: cronJobId!, model: previousModel });
        setConfig((prev) => ({
          ...prev,
          model: previousModel,
          ...(nextThinking !== undefined ? { thinking: previousThinking } : {}),
        }));
        notify(t('chatInput.modelUpdateError'));
      });
    },
    [_isCronChat, cronJobId, safeConfig.model, safeConfig.thinking, setConfig, notify, t]
  );

  // Unified canvas action dispatcher — used by both the canvas sidebar panel and inline surfaces.
  // Adds a decorative canvas_action pill to the chat, then starts a real AG-UI stream so the
  // agent's reply appears with full streaming (tool calls, typewriter, etc.).
  // Set once send() exists below; Regent's question forms answer through it.
  const sendQuestionAnswerRef = useRef<(text: string) => void>(() => {});
  const handleCanvasDispatch = useCallback(
    async (action: string, context: Record<string, unknown>, surfaceId: string) => {
      if (!currentChatId) return;

      // Deferred surface (ask_question): resolve the waiting tool call directly,
      // no new agent turn needed — the existing stream will continue.
      if (canvas.deferredIds.has(surfaceId)) {
        const answer = { ...context };
        delete answer.button_label;
        // If it was a button click, use the label as the answer value
        if (context.button_label) answer.answer = context.button_label;
        // Remove the form immediately — the tool is done, no need to keep it visible
        removeInlineSurface(surfaceId);
        try {
          await fetch(`${getApiBase()}/canvas/${currentChatId}/answer`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ surface_id: surfaceId, answer }),
          });
        } catch (err) {
          console.error('[A2UI] answer dispatch failed:', err);
        }
        return;
      }

      // A question form that did not hold its turn open (Regent's): nothing is
      // waiting on it, so the answer is sent as the user's next message.
      if (action === 'submit_question') {
        const text = formatQuestionAnswer(context, t('a2uiForm.skipped'));
        if (!text) return;
        removeInlineSurface(surfaceId);
        sendQuestionAnswerRef.current(text);
        return;
      }

      // Regular canvas action: add a pill message and start a new agent stream.
      const buttonLabel = context.button_label as string | undefined;
      const ctxRest = { ...context };
      delete ctxRest.button_label;
      if (surfaceId && !('surface_id' in ctxRest)) {
        ctxRest.surface_id = surfaceId;
      }
      const labelStr = buttonLabel ? ` "${buttonLabel}"` : '';
      const contextStr = Object.keys(ctxRest).length > 0 ? ` ${JSON.stringify(ctxRest)}` : '';
      const messageContent = `[canvas: ${action}]${labelStr}${contextStr}`;

      addMessage(
        { role: 'canvas_action', content: messageContent, timestamp: new Date().toISOString() },
        currentChatId
      );

      setIsStreaming(true, currentChatId);
      streamingChatIdRef.current = currentChatId;
      activeChatIdRef.current = currentChatId;
      retireStopAttempt();

      try {
        await sendAGUI({ message: messageContent, config: safeConfig, chat_id: currentChatId });
      } catch (err) {
        console.error('[A2UI] canvas dispatch failed:', err);
      }
      // eslint-disable-next-line react-hooks/exhaustive-deps
    },
    [currentChatId, canvas.deferredIds, addMessage, setIsStreaming, sendAGUI, retireStopAttempt, t]
  );

  const handleForceWebContext = useCallback(
    (contextId: string) => {
      setForcedWebContextId(contextId);
      if (embedded) setPeekPopup({ kind: 'web', contextId });
      else if (!isRightSidebarOpen) onRightSidebarToggle(true);
    },
    [embedded, isRightSidebarOpen, onRightSidebarToggle]
  );

  const isAcpSession = Boolean(safeConfig.acp_agent_id);
  const backendHasDefaultModel = Boolean(
    safeBackendConfig?.userPreferences?.model || safeBackendConfig?.defaultModel
  );
  const configReady = !!(
    safeBackendConfig &&
    (isAcpSession || (safeConfig.model && safeConfig.agent))
  );
  // Show "Connecting to Neural Core..." only while the backend listing is
  // missing or a non-ACP chat is still waiting for defaults the backend can
  // actually supply. When no default model is configured at all, hiding the
  // chat behind a perpetual connecting overlay strands the user.
  const awaitingConfigOverlay =
    !safeBackendConfig ||
    (!isAcpSession &&
      ((backendHasDefaultModel && !safeConfig.model) ||
        (Boolean(safeBackendConfig.agents?.length) && !safeConfig.agent)));

  // Hands-free starts: the wake phrase, heard on this machine, and the
  // desktop-wide shortcut. Both do what the composer's mic button does,
  // and are disabled on external ACP sessions where native realtime voice
  // does not apply.
  const voiceTriggers = useVoiceTriggerSettings();
  const startVoiceHandsFree = () => {
    if (configReady && !isAcpSession && !voice.active) voice.start(currentChatId ?? null);
  };
  const wakeWord = useWakeWord(
    !embedded &&
      !isAcpSession &&
      !!voiceTriggers?.wake_word &&
      configReady &&
      voice.supported &&
      !voice.active,
    JSON.stringify([voiceTriggers?.wake_phrases, voiceTriggers?.wake_sensitivity]),
    () => {
      playNotificationSound('ping');
      startVoiceHandsFree();
    }
  );
  voice.handsFree = {
    wake: wakeWord.status,
    wakeProblem: wakeWord.error
      ? { key: `voice.wake.errors.${wakeWord.error}`, params: { words: wakeWord.detail } }
      : null,
    phrase: voiceTriggers?.wake_phrases?.find((phrase) => phrase.trim()) ?? '',
    hotkey: voiceTriggers?.voice_hotkey ?? '',
  };
  useVoiceHotkey(embedded ? '' : (voiceTriggers?.voice_hotkey ?? ''), () => {
    if (voice.active) voice.stop();
    else startVoiceHandsFree();
  });

  const [peekChatId, setPeekChatId] = useState<string | null>(null);
  const peekSummary = peekChatId
    ? (pinnedChats.find((chat) => chat.id === peekChatId) ??
      chats.find((chat) => chat.id === peekChatId))
    : undefined;
  const peekParents = useRef<string[]>([]);
  const openChild = (chatId: string): void => {
    if (peekChatId === chatId) return;
    if (peekChatId) peekParents.current.push(peekChatId);
    else peekParents.current = [];
    setPeekChatId(chatId);
  };
  const handleOpenSubAgentSidebar = (taskId: string, chatId?: string): void => {
    if (!taskId.startsWith('shell_')) {
      (onPeekChild ?? openChild)(chatId || agentTasks[taskId]?.chat_id || `subagent-${taskId}`);
      return;
    }
    setViewingSubAgentTaskId(taskId);
    if (embedded) setPeekPopup({ kind: 'subagent', taskId });
    else onRightSidebarToggle(true);
  };

  // Turns saved before the runtime stamped a per-message model fall back to
  // the chat's engine -- which for an ACP chat is the agent, not the unused
  // native model.
  const fallbackModelSignature = safeConfig.acp_agent_id
    ? `acp/${safeConfig.acp_agent_id}`
    : safeConfig.model;

  const [taskNavigationError, setTaskNavigationError] = useState<string | null>(null);

  const handleOpenTask = async (task: import('../types/api').Task): Promise<boolean> => {
    setTaskNavigationError(null);
    if (!task.chatId?.trim()) return false;
    if (openBesideRegent(task.chatId)) return true;
    try {
      await loadChat(task.chatId, { throwOnError: true, validateBeforeSwitch: true });
      return true;
    } catch {
      setTaskNavigationError(t('taskFlow.openError'));
      return false;
    }
  };

  // From Regent, the opened session's header offers the way back.
  const switchToChat = useCallback(
    async (chatId: string): Promise<boolean> => {
      const fromRegent = currentChatId === FOCAL_CHAT_ID;
      if (fromRegent) markOpenedFromRegent(chatId);
      try {
        await loadChat(chatId, { throwOnError: true, validateBeforeSwitch: true });
        return true;
      } catch {
        if (fromRegent) unmarkOpenedFromRegent(chatId);
        return false;
      }
    },
    [currentChatId, loadChat]
  );

  const showsRegent = !embedded && currentChatId === FOCAL_CHAT_ID;
  const showsRegentRef = useRef(showsRegent);
  useEffect(() => {
    showsRegentRef.current = showsRegent;
  });

  // Regent hands work to other chats; following one opens it beside Regent
  // instead of leaving, and the panel's expand button still switches over.
  // The side panel and the right sidebar share the right slot -- opening one
  // temporarily hides the other, and closing the peek returns to Regent's
  // status sidebar instead of leaving an empty slot.
  const openPeekChat = useCallback((chatId: string | null) => {
    peekParents.current = [];
    if (chatId) {
      if (isRightSidebarOpenRef.current || showsRegentRef.current) {
        reopenRightSidebarOnPeekCloseRef.current = true;
      }
      requestRightSidebarRef.current(false);
    }
    setPeekChatId(chatId);
  }, []);
  const closePeekChat = useCallback(() => {
    const parent = peekParents.current.pop() ?? null;
    setPeekChatId(parent);
    if (!parent && (reopenRightSidebarOnPeekCloseRef.current || showsRegentRef.current)) {
      reopenRightSidebarOnPeekCloseRef.current = false;
      requestRightSidebarRef.current(true);
    }
  }, []);
  // Coming back to Regent from a chat expanded out of the panel puts it back
  // in the panel, so the way back lands where you left.
  const expandedPeek = useRef<string | null>(null);
  useEffect(() => {
    const reopen = currentChatId === FOCAL_CHAT_ID ? expandedPeek.current : null;
    if (currentChatId !== expandedPeek.current) expandedPeek.current = null;
    openPeekChat(reopen);
  }, [currentChatId, openPeekChat]);
  useEffect(() => {
    if (!showsRegent) return;
    setRegentSidePanelOpener(openPeekChat);
    return () => setRegentSidePanelOpener(null);
  }, [showsRegent, openPeekChat]);
  useEffect(() => {
    setRegentPeekChatId(showsRegent ? peekChatId : null);
    return () => {
      if (showsRegent) setRegentPeekChatId(null);
    };
  }, [showsRegent, peekChatId]);
  const peekRoomPx = rowWidthPx || viewportWidthPx || 1280;
  const peekMaxWidthPx = Math.max(400, Math.min(Math.round(peekRoomPx * 0.6), peekRoomPx - 360));
  const handleOpenChat = useCallback(
    async (chatId: string): Promise<boolean> => {
      if (!showsRegent) return switchToChat(chatId);
      openPeekChat(chatId);
      return true;
    },
    [showsRegent, switchToChat, openPeekChat]
  );

  const handleOpenForkOrigin = useCallback(
    (chatId: string) => {
      void loadChat(chatId, { force: true });
    },
    [loadChat]
  );

  const handleStopSubAgent = useCallback(async (taskId: string): Promise<boolean> => {
    try {
      const res = await fetch(`${getApiBase()}/subagents/${taskId}/stop`, { method: 'POST' });
      return res.ok;
    } catch {
      return false;
    }
  }, []);

  // While a sub-agent runs, its chat keeps the regular composer: Enter injects
  // a redirect into the live run and the stop button stops the run, the same
  // gestures a running turn of your own takes.
  const subAgentLive = !!childTaskId && !isSubAgentTerminal(childTask?.status);
  const [subAgentSteerError, setSubAgentSteerError] = useState<string | null>(null);
  const [stoppingSubAgentId, setStoppingSubAgentId] = useState<string | null>(null);
  useEffect(() => setSubAgentSteerError(null), [childTaskId]);
  const steerSubAgentFromComposer = async () => {
    const submitted = input;
    const message = submitted.trim();
    if (!childTaskId || !message || sendInFlightRef.current) return;
    sendInFlightRef.current = true;
    setSubAgentSteerError(null);
    // The editor stays live while the redirect is in flight, so clear only the
    // text that was sent, in the chat it was sent from.
    const key = draftKeyRef.current;
    try {
      if (await sendSubAgentSteer(childTaskId, message)) {
        if (draftKeyRef.current === key) {
          setInputState((current) => {
            if (current !== submitted) return current;
            drafts.write(key, { input: '' });
            return '';
          });
        } else if (drafts.read(key).input === submitted) {
          drafts.write(key, { input: '' });
        }
      } else setSubAgentSteerError(t('subAgents.steerFailed'));
    } catch {
      setSubAgentSteerError(t('subAgents.steerFailed'));
    } finally {
      sendInFlightRef.current = false;
    }
  };
  const stopSubAgentFromComposer = async () => {
    if (!childTaskId) return;
    const taskId = childTaskId;
    setStoppingSubAgentId(taskId);
    if (!(await handleStopSubAgent(taskId))) {
      setStoppingSubAgentId((current) => (current === taskId ? null : current));
    }
  };

  // Auto-scroll
  // Depend on the message count, not the array identity: `safeMessages` is a
  // fresh array on every streaming chunk, which would fire a scroll per token.
  // Growth within a message is already covered by the hook's ResizeObserver.
  const {
    scrollContainerRef,
    attachScrollContainer,
    bottomRef,
    showScrollButton,
    scrollToBottom,
    stopFollowing,
    isSelectionDragActive,
  } = useAutoScroll([safeMessages.length, isStreaming], {
    resetKey: `${currentChatId ?? 'new'}:${safeMessages.length > 0}`,
    smooth: !isStreaming,
  });

  // When a tool transitions into a pending approval, force-scroll to the bottom
  // so the approval buttons are visible — even if the user had scrolled up.
  const prevHasPendingApprovalRef = useRef(false);
  useEffect(() => {
    if (hasPendingTransientApprovals && !prevHasPendingApprovalRef.current) {
      scrollToBottom();
    }
    prevHasPendingApprovalRef.current = hasPendingTransientApprovals;
  }, [hasPendingTransientApprovals, scrollToBottom]);

  const activeChatIdForOlderRef = useRef(currentChatId);
  activeChatIdForOlderRef.current = currentChatId;

  const loadOlderVisibleMessages = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el || !hasHiddenOlderMessages) return;
    // Scroll fires many times per frame, and every event above the threshold
    // would otherwise queue another page: several stacked into one render, each
    // overwriting the snapshot the restore below depends on. One page at a
    // time, released once it has been committed and the scroll restored.
    if (prependScrollSnapshotRef.current) return;

    if (visibleMessageStartIndex > 0) {
      prependScrollSnapshotRef.current = capturePrependScrollSnapshot(el);
      setWindowStart({
        chatId: currentChatId,
        key: Math.max(0, visibleMessageStartIndex - LOAD_MORE_MESSAGES) - messageKeyShift,
      });
      return;
    }

    if (currentChatHasMoreMessages && !currentChatLoadingOlderMessages && currentChatId) {
      const targetChatId = currentChatId;
      void loadOlderMessages(targetChatId).then((added) => {
        if (added <= 0 || activeChatIdForOlderRef.current !== targetChatId) return;
        const currentEl = scrollContainerRef.current;
        if (!currentEl || prependScrollSnapshotRef.current) return;
        prependScrollSnapshotRef.current = capturePrependScrollSnapshot(currentEl);
        setWindowStart({
          chatId: targetChatId,
          key: -messageKeyShift - Math.min(added, LOAD_MORE_MESSAGES),
        });
      });
    }
  }, [
    currentChatHasMoreMessages,
    currentChatId,
    currentChatLoadingOlderMessages,
    hasHiddenOlderMessages,
    loadOlderMessages,
    scrollContainerRef,
    visibleMessageStartIndex,
    messageKeyShift,
  ]);

  const scrollToMessageIndex = useCallback(
    (index: number) => {
      const el = scrollContainerRef.current;
      if (!el) return false;

      // Held by node, not index: an older page landing mid-settle renumbers
      // every row, and the index would then name some other message.
      const row = el.querySelector<HTMLElement>(`[data-message-index="${index}"]`);
      const rowOffset = () => {
        if (!row || !row.isConnected) return null;
        return row.getBoundingClientRect().top - el.getBoundingClientRect().top - 24;
      };
      const offset = rowOffset();
      if (offset === null) return false;

      // Rows off screen are skipped by content-visibility and laid out at an
      // estimated height, so the first measurement can be thousands of pixels
      // off. Jump, then re-measure for a few frames while the rows near the
      // target render at their real size; a smooth scroll would aim at the
      // stale estimate and land on the wrong turn.
      if (minimapJumpFrameRef.current !== null) cancelAnimationFrame(minimapJumpFrameRef.current);
      el.scrollTop += offset;
      let settleFrames = 12;
      const settle = () => {
        minimapJumpFrameRef.current = null;
        const drift = rowOffset();
        if (drift === null || Math.abs(drift) < 1 || settleFrames-- <= 0) return;
        const before = el.scrollTop;
        el.scrollTop += drift;
        if (el.scrollTop === before) return;
        minimapJumpFrameRef.current = requestAnimationFrame(settle);
      };
      minimapJumpFrameRef.current = requestAnimationFrame(settle);
      return true;
    },
    [scrollContainerRef]
  );

  const jumpToMinimapMessage = useCallback(
    (index: number) => {
      stopFollowing();
      if (scrollToMessageIndex(index)) return;

      pendingMinimapJumpRef.current = index;
      setWindowStart({
        chatId: currentChatId,
        key: Math.min(index, visibleMessageStartIndex) - messageKeyShift,
      });
    },
    [currentChatId, messageKeyShift, visibleMessageStartIndex, scrollToMessageIndex, stopFollowing]
  );

  // The rail draws the turns before the loaded page from a light outline. Only
  // the ones still unloaded: once a page brings a turn in, its real tick wins.
  const firstLoadedRawIndex = useMemo(
    () =>
      safeMessages.find((m) => typeof m.raw_message_end_index === 'number')?.raw_message_end_index,
    [safeMessages]
  );
  const unloadedOutline = useMemo(
    () =>
      firstLoadedRawIndex === undefined
        ? NO_OUTLINE
        : currentChatEarlierOutline.filter((entry) => entry.index < firstLoadedRawIndex),
    [currentChatEarlierOutline, firstLoadedRawIndex]
  );

  const pendingOutlineJumpRef = useRef<number | null>(null);
  const safeMessagesRef = useRef(safeMessages);
  safeMessagesRef.current = safeMessages;
  const jumpToOutlineEntry = useCallback(
    (rawIndex: number) => {
      const chatId = currentChatId;
      if (!chatId) return;
      stopFollowing();
      pendingOutlineJumpRef.current = rawIndex;
      void (async () => {
        // A scroll-triggered page can already be in flight, and the store runs
        // one at a time; wait it out rather than drop the click.
        for (let attempt = 0; attempt < 8; attempt += 1) {
          if (pendingOutlineJumpRef.current !== rawIndex) return;
          const first = safeMessagesRef.current.find(
            (m) => typeof m.raw_message_end_index === 'number'
          )?.raw_message_end_index;
          if (first !== undefined && first <= rawIndex) return;
          const added = await loadOlderMessages(chatId, rawIndex);
          if (added === 0) await new Promise((resolve) => setTimeout(resolve, 150));
        }
      })();
    },
    [currentChatId, loadOlderMessages, stopFollowing]
  );

  useEffect(() => {
    const rawIndex = pendingOutlineJumpRef.current;
    if (rawIndex == null || firstLoadedRawIndex === undefined || firstLoadedRawIndex > rawIndex) {
      return;
    }
    pendingOutlineJumpRef.current = null;
    const index = safeMessages.findIndex(
      (m) => typeof m.raw_message_end_index === 'number' && m.raw_message_end_index >= rawIndex
    );
    if (index >= 0) jumpToMinimapMessage(index);
  }, [firstLoadedRawIndex, jumpToMinimapMessage, safeMessages]);

  useEffect(() => {
    pendingOutlineJumpRef.current = null;
  }, [currentChatId]);

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el || !hasHiddenOlderMessages) return;

    let painted = false;
    const maybeLoadOlder = () => {
      if (!painted) return;
      if (el.scrollTop > LOAD_MORE_SCROLL_THRESHOLD_PX) return;
      // A short but scrollable last turn can already fill the viewport.
      // Wait for the reader to move up before mounting an older batch.
      if (el.scrollTop > 0 && el.scrollHeight - el.clientHeight - el.scrollTop <= 1) return;
      // Prepending a page of messages grows the scroller above the viewport and
      // the compensating scrollTop write lands mid-drag, which yanks the
      // selection focus across the message. Wait until the pointer is released.
      if (isSelectionDragActive()) return;
      loadOlderVisibleMessages();
    };

    el.addEventListener('scroll', maybeLoadOlder, { passive: true });
    // Dragging to the top while selecting suppresses the load above; retry once
    // the drag ends so the user is not stuck without a scroll event to retrigger.
    window.addEventListener('pointerup', maybeLoadOlder, { passive: true });

    // Give the live tail a paint before mounting the next batch of Markdown.
    let raf = requestAnimationFrame(() => {
      painted = true;
      raf = requestAnimationFrame(maybeLoadOlder);
    });
    return () => {
      el.removeEventListener('scroll', maybeLoadOlder);
      window.removeEventListener('pointerup', maybeLoadOlder);
      cancelAnimationFrame(raf);
    };
  }, [hasHiddenOlderMessages, loadOlderVisibleMessages, scrollContainerRef, isSelectionDragActive]);

  useLayoutEffect(() => {
    const snapshot = prependScrollSnapshotRef.current;
    const el = scrollContainerRef.current;
    if (!el) {
      // The snapshot doubles as the "a page is in flight" latch, so it has to
      // be released on every path out of here or older messages stop loading
      // for the rest of the chat.
      prependScrollSnapshotRef.current = null;
      return;
    }

    const pendingJumpIndex = pendingMinimapJumpRef.current;
    if (pendingJumpIndex != null) {
      pendingMinimapJumpRef.current = null;
      requestAnimationFrame(() => scrollToMessageIndex(pendingJumpIndex));
      prependScrollSnapshotRef.current = null;
      return;
    }

    if (!snapshot) return;

    restorePrependScrollSnapshot(el, snapshot);
    prependScrollSnapshotRef.current = null;
  }, [visibleMessages.length, scrollContainerRef, scrollToMessageIndex]);

  // Background stream subscription: connect to /chat/live the moment the event bus
  // fires stream_started for this chat. Works for all chat types (heartbeat, cron,
  // social, and regular chats receiving a subagent wakeup).
  const currentChatSummary = chats.find((c) => c.id === currentChatId);
  // The summary's count can be stale (a sub-agent chat is rebuilt after every
  // run), so it only means "still loading" until the fetch lands -- and never
  // when a live stream has something to show.
  const isProbablyLoadingChatMessages =
    !!currentChatId &&
    !currentChatMessagesLoaded &&
    !currentChatLoadFailed &&
    !showTransientAssistant &&
    safeMessages.length === 0 &&
    // Regent has no sidebar summary to count from, and its greeting flashed while its history loaded.
    (currentChatId === FOCAL_CHAT_ID || (currentChatSummary?.messageCount ?? 0) > 0);
  const showConnectionOverlay = awaitingConfigOverlay || isProbablyLoadingChatMessages;
  const showChatLoadFailed =
    !awaitingConfigOverlay &&
    !!currentChatId &&
    !currentChatMessagesLoaded &&
    currentChatLoadFailed &&
    !showTransientAssistant &&
    safeMessages.length === 0;
  // The load keeps running; past this point the user also gets a way to kick it.
  const [loadSlow, setLoadSlow] = useState(false);
  const [slowLoadRetries, setSlowLoadRetries] = useState(0);
  useEffect(() => {
    setLoadSlow(false);
    if (!showConnectionOverlay) return;
    const timer = window.setTimeout(() => setLoadSlow(true), CHAT_LOAD_SLOW_MS);
    return () => window.clearTimeout(timer);
  }, [showConnectionOverlay, currentChatId, slowLoadRetries]);
  const retrySlowLoad = useCallback(() => {
    setSlowLoadRetries((n) => n + 1);
    if (awaitingConfigOverlay) retryBackendConfigNow();
    if (currentChatId && !currentChatMessagesLoaded)
      void loadChat(currentChatId, { force: true, replaceInFlight: true });
  }, [
    awaitingConfigOverlay,
    retryBackendConfigNow,
    currentChatId,
    currentChatMessagesLoaded,
    loadChat,
  ]);
  const isBackgroundChat =
    currentChatId === FOCAL_CHAT_ID ||
    !!currentChatSummary?.platform ||
    !!currentChatSummary?.heartbeatEnabled;
  // Keep useEventBus subscribed so the singleton EventSource stays open.
  const { memoryChats } = useEventBus();
  // Set to `currentChatId` once switching into a chat has finished probing
  // `/chat/live`, validating pending approvals, and reloading abandoned turns.
  // Until then the queue must wait so a queued prompt cannot race a still-live
  // turn, supersede an unrestored approval, or get wiped by the entry reload.
  const [entrySettledChatId, setEntrySettledChatId] = useState<string | null>(null);

  useEffect(() => {
    if (!currentChatId) return;

    const chatIdAtMount = currentChatId;
    let cancelled = false;
    let optimisticStreaming = false;
    let attachingRunStartedElsewhere = false;

    // Restore stream seed saved before a page refresh so we can either:
    // (a) seed an in-progress reconnect with prior visual state, or
    // (b) detect that the stream completed while we were gone and reload from DB.
    const savedSeed = seeds.load(chatIdAtMount);
    const cached = streamCheckpoints.get(chatIdAtMount);
    const paused = cached && seedHasPendingApprovals(cached.parts) ? cached.parts : undefined;
    setApprovalCheck(null);
    if (paused) {
      // A running turn may already have superseded this pause. Never attach
      // its old decision handles to a newer run, even for a single frame.
      streamCheckpoints.discard(chatIdAtMount, cached);
      if (!isBusStreaming(chatIdAtMount)) restorePendingApprovals(chatIdAtMount, paused);
    }
    if (savedSeed) {
      seeds.clear();
      if (savedSeed.parts.length > 0 && !seedHasPendingApprovals(savedSeed.parts)) {
        // Pre-populate the abandoned-parts map so tryConnect below can use it
        // as a visual seed — even if the snapshot hasn't arrived yet.
        abandonedPartsRef.current.set(chatIdAtMount, savedSeed.parts);
      }
      if (savedSeed.baseParts?.length) {
        resumeBasePartsRef.current.set(chatIdAtMount, savedSeed.baseParts);
      }
      // Mark as abandoned so the existing reload-on-return logic triggers.
      abandonedStreamChatsRef.current.add(chatIdAtMount);

      // If there are pending tool approvals in the seed and no active stream,
      // re-hydrate the approval dialog (with its live approvalId) so the user can
      // still act on it. The backend keeps the run suspended; reconnect via
      // /chat/live returns 204 for a suspended run, so the seed is the only
      // carrier of the approvalId across a chat switch. The pending UI persists
      // until the user acts or a DB reload proves it resolved — no auto-clear.
      if (!paused && !isBusStreaming(chatIdAtMount)) {
        restorePendingApprovals(chatIdAtMount, savedSeed.parts);
      }
    }

    // A seed is only a local fast path. Always validate it against the
    // backend-owned approval contracts: a completed stream may have left a stale
    // sessionStorage snapshot even though its tool calls are already resolved.
    // ACP sessions use their own approval protocol, so skip native permission
    // polling when entering an ACP chat with no local native approval seed.
    const isAcpChat = !!(
      safeConfig.acp_agent_id ||
      currentChatSummary?.acpAgentId ||
      (currentChatSummary as { acp_agent_id?: string | null } | undefined)?.acp_agent_id
    );
    const approvalSeed = paused ?? savedSeed?.parts ?? [];
    const hasNativeApprovalSeed = seedHasPendingApprovals(approvalSeed);
    const reconcilePendingPermissions = (opts?: {
      ignoreBusStreaming?: boolean;
    }): Promise<void> => {
      const isCurrent = beginPermissionCheck();
      if (hasNativeApprovalSeed) setApprovalCheck({ chatId: chatIdAtMount });
      return getChatPermissionState(chatIdAtMount)
        .then((state) => {
          if (
            cancelled ||
            isLiveStreamRef.current ||
            !isCurrent() ||
            (!opts?.ignoreBusStreaming && isBusStreaming(chatIdAtMount))
          ) {
            return;
          }
          setApprovalCheck(null);
          const restoredParts = permissionApprovalsToParts(state.pendingApprovals);
          if (restoredParts.length > 0) {
            restorePendingApprovals(
              chatIdAtMount,
              reconcileApprovalSeed(approvalSeed, restoredParts)
            );
            // If cached history does not yet contain the restored tool calls (e.g. a
            // multi-approval turn paused again while we were away), pull an authoritative
            // snapshot so earlier steps and the pending call stay aligned.
            const knownToolIds = new Set(
              messagesRef.current.flatMap((m) =>
                m.role === 'assistant'
                  ? (m.parts ?? []).flatMap((p) =>
                      p.type === 'tool' && p.toolCallId ? [p.toolCallId] : []
                    )
                  : []
              )
            );
            const missingInHistory = restoredParts.some(
              (p) => p.type === 'tool' && p.toolCallId && !knownToolIds.has(p.toolCallId)
            );
            if (missingInHistory) {
              void loadChat(chatIdAtMount, { authoritative: true }).catch(() => {});
            }
            return;
          }

          const hasRestoredApprovals = getStreamingParts().some(
            (part) =>
              part.type === 'tool' && part.state === 'approval-requested' && !!part.approvalId
          );
          if (hasRestoredApprovals && streamingChatIdRef.current === chatIdAtMount) {
            setIsStreaming(false, chatIdAtMount);
            streamingChatIdRef.current = null;
            abandonedPartsRef.current.delete(chatIdAtMount);
            streamStartByChatRef.current.delete(chatIdAtMount);
            clearParts();
          }
        })
        .catch(() => {
          if (hasNativeApprovalSeed && !cancelled && isCurrent() && !isLiveStreamRef.current) {
            setApprovalCheck({
              chatId: chatIdAtMount,
              retry: () => {
                if (!cancelled && isCurrent()) void reconcilePendingPermissions(opts);
              },
            });
          }
        });
    };

    const permissionCheckPromise: Promise<void> = shouldCheckNativeChatPermissions({
      isBusStreaming: isBusStreaming(chatIdAtMount),
      isAcpChat,
      hasNativeApprovalSeed,
    })
      ? reconcilePendingPermissions()
      : Promise.resolve();

    // On entry: reload from DB so any stream that completed while we were away
    // is visible. Covers platform/heartbeat chats and regular chats whose live
    // stream we abandoned on a previous navigation.
    const checkpoint = streamCheckpoints.get(chatIdAtMount);
    let hadAbandoned = !!checkpoint || abandonedStreamChatsRef.current.has(chatIdAtMount);
    if (checkpoint?.baseParts) resumeBasePartsRef.current.set(chatIdAtMount, checkpoint.baseParts);
    let entryReloadPromise: Promise<void> = Promise.resolve();
    if (isBackgroundChat || hadAbandoned) {
      abandonedStreamChatsRef.current.delete(chatIdAtMount);
      // If the stream already finished while we were away, the DB has the full
      // message — drop any preserved reconnect state so it isn't seeded stale.
      if (!isBusStreaming(chatIdAtMount)) {
        abandonedPartsRef.current.delete(chatIdAtMount);
        streamStartByChatRef.current.delete(chatIdAtMount);
      }
      if (!checkpoint)
        entryReloadPromise = loadChat(chatIdAtMount, { force: true }).catch(() => {});
    }

    const tryConnect = async (): Promise<void> => {
      if (cancelled) return;
      // If a live stream, a connection attempt, or a user turn is already in
      // progress, mark pending so we retry immediately after it finishes.
      if (
        isLiveStreamRef.current ||
        connectingRef.current ||
        streamingChatIdRef.current === chatIdAtMount
      ) {
        pendingConnectRef.current = true;
        return;
      }
      connectingRef.current = true;

      const liveUrl = `${getStreamApiBase()}${resourcePaths.observe()}`;

      // Seed with parts from a prior connection we abandoned on switch, so the
      // visible steps and in-flight tool states resume instead of resetting.
      const resume = streamCheckpoints.get(chatIdAtMount);
      const seedParts = resume?.parts ?? abandonedPartsRef.current.get(chatIdAtMount);
      abandonedPartsRef.current.delete(chatIdAtMount);
      // Kept until the resumed run is over, not just until this connect: a chat
      // switch abandons this connection, and the reconnect's reset replay again
      // covers only the resumed run.
      const baseParts = resumeBasePartsRef.current.get(chatIdAtMount);

      let streamed: boolean;
      try {
        streamed = await sendAGUI(
          { chat_id: chatIdAtMount, wait_ms: 0, protocol: 1 },
          {
            urlOverride: liveUrl,
            seedParts,
            resumeCursor: resume?.cursor,
            baseParts,
            onStreamStart: (replacedRun) => {
              setApprovalCheck(null);
              streamCheckpoints.discard(chatIdAtMount, resume);
              if (replacedRun) {
                resumeBasePartsRef.current.delete(chatIdAtMount);
                streamStartByChatRef.current.delete(chatIdAtMount);
                setCurrentStreamDisplayRole('assistant');
              } else if (resume) {
                setCurrentStreamDisplayRole(resume.role);
                if (resume.startedAtMs)
                  streamStartByChatRef.current.set(chatIdAtMount, resume.startedAtMs);
              }
              isLiveStreamRef.current = true;
              // Pin the streaming chat ID so onFinish uses the correct chat even if
              // the user navigates away mid-stream.
              streamingChatIdRef.current = chatIdAtMount;
              // Preserve the original start time across reconnects so the activity
              // timer continues; only set it if this is the first time we see it.
              if (!streamStartByChatRef.current.has(chatIdAtMount)) {
                streamStartByChatRef.current.set(chatIdAtMount, Date.now());
              }
              setIsStreaming(true, chatIdAtMount);
              // A replacement snapshot only contains the new run, not its prompt.
              if (!resume?.cursor || replacedRun) {
                void loadChat(chatIdAtMount, { force: true }).catch(() => {});
              }
            },
            // Attaching mid-run (a sub-agent opened while it works, a reload)
            // must time the turn from when it began, not from when we connected.
            onRunStartedAt: (startedAtMs) => {
              streamStartByChatRef.current.set(chatIdAtMount, startedAtMs);
            },
          }
        );
      } finally {
        // Always release the connect guard, even if sendAGUI rejected — otherwise
        // connectingRef stays true forever and every future tryConnect (send,
        // retry, steer, resume, bus stream_started) becomes a silent no-op.
        if (!cancelled) connectingRef.current = false;
      }

      if (cancelled) return;
      const wasOptimistic = optimisticStreaming;
      optimisticStreaming = false;
      if (!streamed) {
        // A start registered while this probe was out (a send's 202, the bus's
        // stream_started) was parked as pending. This probe may have reached
        // the backend before that run existed, so its 204 says nothing about
        // it: dropping the request here left the turn unattached. That is the
        // usual case for a brand-new chat, whose mount probe races the
        // /chat/send that created it, and why its first send seemed to vanish.
        const startedMeanwhile = pendingConnectRef.current && !cancelled;
        pendingConnectRef.current = false;
        if (startedMeanwhile) {
          void tryConnect();
          return;
        }
        const wasAttachingElsewhere = attachingRunStartedElsewhere;
        if (wasOptimistic && !streamed) setIsStreaming(false, chatIdAtMount);
        if (attachingRunStartedElsewhere && !cancelled) {
          // That run already ended: the reload below shows how it settled.
          attachingRunStartedElsewhere = false;
          clearParts();
          setIsStreaming(false, chatIdAtMount);
        }
        if (!cancelled) {
          resumeBasePartsRef.current.delete(chatIdAtMount);
          if (
            shouldReloadAfterMissedLiveStream({
              wasOptimistic,
              attachingRunStartedElsewhere: wasAttachingElsewhere,
              hadAbandoned,
            })
          ) {
            hadAbandoned = false;
            await loadChat(chatIdAtMount, { force: true }).catch(() => {});
            if (!cancelled && !isAcpChat && !isLiveStreamRef.current) {
              await reconcilePendingPermissions({ ignoreBusStreaming: true });
            }
          }
        }
        return;
      }
      resumeBasePartsRef.current.delete(chatIdAtMount);
      attachingRunStartedElsewhere = false;

      // If the stream paused for tool approval, keep the approval UI visible.
      // The event bus will fire stream_started again when the resume stream begins.
      const pendingApproval = liveStreamPartsRef.current.some(
        (p) => p.type === 'tool' && p.state === 'approval-requested' && !p.output && !!p.approvalId
      );
      if (pendingApproval) {
        isLiveStreamRef.current = false;
        liveStreamPartsRef.current = [];
        return;
      }

      const richMsg = aguiPartsToStoreMessage(
        liveStreamPartsRef.current,
        null,
        'assistant',
        safeConfig.model
      );
      // Stream finished cleanly — drop preserved reconnect state for this chat.
      streamStartByChatRef.current.delete(chatIdAtMount);
      abandonedPartsRef.current.delete(chatIdAtMount);
      seeds.clear();

      // Keep the completed stream visible while replacing it with the backend-authored
      // message once persistence is confirmed.
      try {
        // Same contract as the direct path: sendAGUI only resolves truthy once the
        // stream ended with persistence confirmed, so this snapshot supersedes
        // whatever the store holds.
        await loadChat(chatIdAtMount, { trusted: true, throwOnError: true });
      } catch {
        if (!cancelled && richMsg.content.trim()) addMessage(richMsg, chatIdAtMount);
      }
      if (cancelled) return;

      setIsStreaming(false, chatIdAtMount);
      clearParts();
      liveStreamPartsRef.current = [];
      isLiveStreamRef.current = false;

      // A stream_started arrived while we were busy — connect to it now.
      if (pendingConnectRef.current) {
        pendingConnectRef.current = false;
        tryConnect();
      }
    };

    // The bus already knows this chat is mid-turn, so show it as streaming
    // now rather than after /chat/live answers with the first snapshot, which
    // on a busy turn leaves the chat looking idle for a noticeable moment.
    // Released below if the probe finds nothing to attach to.
    if (isBusStreaming(chatIdAtMount) && !streamingChatIdRef.current) {
      optimisticStreaming = true;
      setIsStreaming(true, chatIdAtMount);
    }

    // If a stream is already active when this chat is opened, connect immediately.
    // Probe even before the event-bus snapshot arrives (including pending persistence).
    const initialProbePromise = tryConnect();
    void Promise.allSettled([permissionCheckPromise, entryReloadPromise, initialProbePromise]).then(
      () => {
        if (!cancelled) {
          streamCheckpoints.discard(chatIdAtMount, checkpoint);
          setEntrySettledChatId(chatIdAtMount);
        }
      }
    );

    // Expose tryConnect so handleSend can call it directly after /chat/send 202,
    // without depending on stream_started arriving from the event bus.
    tryConnectRef.current = tryConnect;

    // Subscribe directly to stream_started — bypasses the React render cycle so
    // there is zero frame delay between the SSE event arriving and tryConnect() firing.
    const handleStreamEnd = () => {
      const pendingApproval = getStreamingParts().some(
        (p) => p.type === 'tool' && p.state === 'approval-requested' && !p.output && !!p.approvalId
      );
      if (pendingApproval) return;

      // If we are attached to /chat/live, tryConnect's normal cleanup will
      // convert parts, reload DB state, and clear streaming. This fallback is
      // for cases where the backend stream ends before the frontend attaches
      // (or after an error path), leaving the optimistic send state stuck.
      if (streamingChatIdRef.current === chatIdAtMount || isLiveStreamRef.current) {
        return;
      }

      setIsStreaming(false, chatIdAtMount);
      streamStartByChatRef.current.delete(chatIdAtMount);
      abandonedPartsRef.current.delete(chatIdAtMount);
      seeds.clear();
      clearParts();
      loadChat(chatIdAtMount, { force: true, replaceInFlight: true })
        .then(() => {
          if (!cancelled && !isAcpChat && !isLiveStreamRef.current) {
            void reconcilePendingPermissions({ ignoreBusStreaming: true });
          }
        })
        .catch(() => {});
    };

    // A run paused on approvals leaves streamingChatIdRef pinned here, which
    // parks every start as pending. Approving here clears the pin itself, but
    // a decision (or a new message) from another device -- the phone -- starts
    // a run this window never asked for, and its card stayed pending forever.
    const handleStreamStart = () => {
      if (cancelled) return;
      invalidatePermissionCheck();
      if (
        streamingChatIdRef.current === chatIdAtMount &&
        !isLiveStreamRef.current &&
        !connectingRef.current &&
        !pendingStartRef.current
      ) {
        if (
          getStreamingParts().some(
            (p) =>
              p.type === 'tool' && p.state === 'approval-requested' && !p.output && !!p.approvalId
          )
        ) {
          // Not kept as a seed: a new message from there supersedes these
          // calls without settling them, so the stale card would outlive the
          // run. The paused turn is already saved, and attaching reloads it.
          clearParts();
          streamingChatIdRef.current = null;
          attachingRunStartedElsewhere = true;
        }
      }
      void tryConnect();
    };

    const unsubEvents = subscribeToStreamEvents(chatIdAtMount, {
      onStart: handleStreamStart,
      onEnd: handleStreamEnd,
    });

    return () => {
      cancelled = true;
      setEntrySettledChatId(null);
      // A probe still waiting on /chat/live belongs to this chat too. Left
      // running, it attaches after the switch, streams this chat's turn into
      // the parts buffer the next chat shows, and pins the global streaming
      // flag on a chat nobody is looking at -- which then refuses every send.
      const probeInFlight = connectingRef.current && !isLiveStreamRef.current;
      pendingConnectRef.current = false;
      connectingRef.current = false;
      tryConnectRef.current = null;
      unsubEvents();
      if (probeInFlight) {
        stopAGUIStreamSilently();
        abandonedStreamChatsRef.current.add(chatIdAtMount);
        setIsStreaming(false, chatIdAtMount);
      }
      // Only stop the AG-UI connection if this effect started a background live stream.
      // Leave user-initiated /chat streams alone (they use a different code path).
      if (isLiveStreamRef.current && streamingChatIdRef.current === chatIdAtMount) {
        // Silent stop: discard transient parts without finalizing them. Otherwise
        // the abort-triggered onFinish would misroute this chat's parts into the
        // chat we just switched to. The backend keeps producing and persists the
        // result; we mark this chat for reload-on-return.
        // Snapshot the current parts first so reconnecting can seed them back
        // (preserving visible steps + in-flight tool states).
        streamCheckpoints.save(chatIdAtMount, {
          parts: getStreamingParts(),
          cursor: getStreamingCursor(),
          startedAtMs: streamStartByChatRef.current.get(chatIdAtMount),
          baseParts: resumeBasePartsRef.current.get(chatIdAtMount),
          role: streamDisplayRoleRef.current,
        });
        stopAGUIStreamSilently();
        abandonedStreamChatsRef.current.add(chatIdAtMount);
        isLiveStreamRef.current = false;
        streamingChatIdRef.current = null;
        clearParts();
        // Clear streaming state so the next chat's send button is not blocked.
        // The backend continues processing; reconnecting via /chat/live picks it up.
        setIsStreaming(false, chatIdAtMount);
      } else if (
        streamingChatIdRef.current === chatIdAtMount &&
        getStreamingParts().some(
          (p) => p.type === 'tool' && p.state === 'approval-requested' && !!p.approvalId
        )
      ) {
        // A paused turn has no live stream to replay. Keep its card available
        // while the permission endpoint checks the transcript on return.
        streamCheckpoints.save(chatIdAtMount, {
          parts: getStreamingParts(),
          role: 'assistant',
          startedAtMs: streamStartByChatRef.current.get(chatIdAtMount),
        });
        streamingChatIdRef.current = null;
        clearParts();
        setIsStreaming(false, chatIdAtMount);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentChatId, isBackgroundChat]);

  // Tear down restored approval UI once the reloaded DB state proves the
  // approval was resolved server-side (e.g. acted on in another window while we
  // were away). This replaces the old blind 5s self-destruct timer: instead of
  // guessing from the absence of a live stream, we clear only when the persisted
  // message actually shows the tool call resolved (has output / non-pending).
  useEffect(() => {
    if (!currentChatId) return;
    if (streamingChatIdRef.current !== currentChatId) return;

    const resolvedToolCallIds = resolvedApprovalToolCallIds(messages);

    clearIfResolved(currentChatId, getStreamingParts(), resolvedToolCallIds);
  }, [currentChatId, messages, clearIfResolved, getStreamingParts, streamingChatIdRef]);

  // Auto-resize textarea
  useEffect(() => {
    const textarea = textareaRef.current;
    if (textarea) {
      const maxHeight = composerEditorMaxHeightPx({
        viewportWidth: window.innerWidth,
        viewportHeight: window.innerHeight,
      });
      textarea.style.height = '0px';
      textarea.style.height = `${Math.min(Math.max(textarea.scrollHeight, COMPOSER_EDITOR_MIN_HEIGHT_PX), maxHeight)}px`;
    }
  }, [input, isRightSidebarOpen]);

  // Send message handler (also handles steering when streaming)
  const send = async (queued?: QueuedMessage, steerNow = false) => {
    if (sendInFlightRef.current) return;
    sendInFlightRef.current = true;
    try {
      await sendTurn(queued, steerNow);
    } finally {
      sendInFlightRef.current = false;
    }
  };

  // Cmd/Ctrl+Enter: hold the message until the running turn ends instead of
  // redirecting it. With nothing running there is nothing to wait for.
  const queueMessage = () => {
    const prompt = input.trim();
    if (!prompt || !configReady) return;
    if (
      !currentChatId ||
      !(streamingForCurrentChat || hasPendingTransientApprovals || subAgentLive)
    ) {
      void send();
      return;
    }
    const item: QueuedMessage = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      text: prompt,
      fileMentions: extractSelectedFileMentions(prompt, fileMentions),
      files: [...selectedFiles],
    };
    setMessageQueues((prev) => ({
      ...prev,
      [currentChatId]: [...(prev[currentChatId] ?? []), item],
    }));
    setInput('');
    clearFiles();
    setFileMentions([]);
  };

  sendQuestionAnswerRef.current = (text: string) => {
    const item: QueuedMessage = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      text,
      fileMentions: [],
      files: [],
    };
    // Like Cmd/Ctrl+Enter: a running turn finishes first, then the answer goes.
    if (currentChatId && (streamingForCurrentChat || hasPendingTransientApprovals)) {
      setMessageQueues((prev) => ({
        ...prev,
        [currentChatId]: [...(prev[currentChatId] ?? []), item],
      }));
      return;
    }
    void send(item);
  };

  const currentQueue = currentChatId ? messageQueues[currentChatId] : undefined;

  const removeQueuedMessage = (id: string) => {
    if (!currentChatId) return;
    setMessageQueues((prev) => ({
      ...prev,
      [currentChatId]: (prev[currentChatId] ?? []).filter((item) => item.id !== id),
    }));
  };

  const moveQueuedMessage = (id: string, insertAt: number) => {
    if (!currentChatId) return;
    setMessageQueues((prev) => ({
      ...prev,
      [currentChatId]: moveQueuedItem(prev[currentChatId] ?? [], id, insertAt),
    }));
  };

  const editQueuedMessage = (id: string, text: string) => {
    if (!currentChatId) return;
    setMessageQueues((prev) => ({
      ...prev,
      [currentChatId]: (prev[currentChatId] ?? []).map((item) =>
        item.id === id
          ? { ...item, text, fileMentions: extractSelectedFileMentions(text, item.fileMentions) }
          : item
      ),
    }));
  };

  // While a queued message is open for editing, the queue holds: releasing it
  // would send the text as it was before the edit.
  const [editingQueuedId, setEditingQueuedId] = useState<string | null>(null);

  const clearQueuedMessages = () => {
    if (!currentChatId) return;
    setMessageQueues((prev) => ({ ...prev, [currentChatId]: [] }));
  };

  // Pull one message out of line and redirect the running turn with it now.
  const steerQueuedMessage = (id: string) => {
    const item = currentQueue?.find((queued) => queued.id === id);
    if (!item || sendInFlightRef.current) return;
    if (subAgentLive && childTaskId) {
      // A running sub-agent takes a redirect by injection into its live run.
      void sendSubAgentSteer(childTaskId, item.text)
        .catch(() => false)
        .then((ok) => {
          if (ok) removeQueuedMessage(id);
          else setSubAgentSteerError(t('subAgents.steerFailed'));
        });
      return;
    }
    removeQueuedMessage(id);
    void send(item, true);
  };

  // Release the next queued message once this chat's turn has fully ended.
  // `isStreaming` is global: a send while any stream is watched is refused.
  // Both `entrySettledChatId` and `busStreamingHere` protect switching back to
  // a chat: the entry probe, approval check, and reload must finish before the
  // queue fires, otherwise it races a live turn (409), supersedes an approval,
  // or gets overwritten by the reload.
  const busStreamingHere = currentChatId ? isBusStreaming(currentChatId) : false;
  useEffect(() => {
    if (!currentChatId || !currentQueue?.length || !configReady) return;
    if (entrySettledChatId !== currentChatId) return;
    if (
      isStreaming ||
      busStreamingHere ||
      hasPendingTransientApprovals ||
      sendInFlightRef.current ||
      subAgentLive ||
      currentQueue.some((item) => item.id === editingQueuedId)
    )
      return;
    const next = currentQueue[0];
    // By id, not by slicing this render's copy, which would drop anything queued
    // since that render.
    setMessageQueues((prev) => ({
      ...prev,
      [currentChatId]: (prev[currentChatId] ?? []).filter((item) => item.id !== next.id),
    }));
    void send(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    currentChatId,
    currentQueue,
    configReady,
    entrySettledChatId,
    isStreaming,
    busStreamingHere,
    hasPendingTransientApprovals,
    editingQueuedId,
    subAgentLive,
  ]);

  const sendTurn = async (queued?: QueuedMessage, steerNow = false) => {
    const prompt = queued ? queued.text : input.trim();
    // A queued item has already left the queue: refusing it here would drop it.
    if (!prompt || !configReady || (!queued && isUploading)) return;

    // If currently streaming (or paused on pending approvals) for this chat,
    // steer instead of starting a brand-new turn.
    if (
      (!queued || steerNow) &&
      (streamingForCurrentChat || hasPendingTransientApprovals) &&
      currentChatId
    ) {
      const steerChatId = currentChatId;
      // The redirect carries its attachments like any other prompt. They are
      // uploaded while the interrupted turn keeps running, so a failed upload
      // leaves both that turn and the composer as they were.
      const steerFiles = queued ? queued.files : [...selectedFiles];
      const steerMentions = queued
        ? queued.fileMentions
        : extractSelectedFileMentions(prompt, fileMentions);
      let steerFileMetadata: FileAttachment[] | undefined;
      let steerImagePreviews: ImageAttachment[] | undefined;
      if (steerFiles.length > 0) {
        try {
          const uploaded = await uploadFiles(steerFiles, steerChatId);
          steerFileMetadata = uploaded.fileMetadata;
          if (uploaded.imagePreviews.length > 0) steerImagePreviews = uploaded.imagePreviews;
        } catch (error) {
          console.error('Error uploading steer attachments:', error);
          if (queued) {
            if (draftKeyRef.current === steerChatId) {
              setSelectedFiles((prev) => [...queued.files, ...prev]);
              if (queued.fileMentions.length > 0) {
                setFileMentions((prev) => [...queued.fileMentions, ...prev]);
              }
              if (prompt) {
                setInput((current) => (current.trim() ? `${prompt}\n\n${current}` : prompt));
              }
            } else {
              const existing = drafts.read(steerChatId);
              drafts.write(steerChatId, {
                input:
                  prompt && existing.input.trim()
                    ? `${prompt}\n\n${existing.input}`
                    : prompt || existing.input,
                files: [...queued.files, ...existing.files],
                mentions: [...queued.fileMentions, ...existing.mentions],
              });
            }
          }
          return;
        }
      }
      const stillOnSteerChat = activeChatIdRef.current === steerChatId;
      if (stillOnSteerChat) {
        const interruptedMessage = aguiPartsToStoreMessage(
          finalizeInterruptedParts(getStreamingParts()),
          currentUsage,
          streamDisplayRoleRef.current,
          safeConfig.model
        );
        if (interruptedMessage.content.trim()) {
          addMessage(interruptedMessage, steerChatId);
        }
      }
      if (!queued) {
        if (draftKeyRef.current === steerChatId) {
          setInput('');
          clearFiles();
          setFileMentions([]);
        } else {
          drafts.write(steerChatId, { input: '', files: [], mentions: [] });
        }
      }
      addMessage(
        {
          role: 'user',
          content: prompt,
          timestamp: new Date().toISOString(),
          images: steerFileMetadata ? undefined : steerImagePreviews,
          files: steerFileMetadata,
        },
        steerChatId
      );

      let steerSeedParts: AGUIPart[] | undefined;
      if (stillOnSteerChat) {
        setCurrentUsage(null);
        steeringRef.current = true;
        setIsStreaming(true, steerChatId);
        activeChatIdRef.current = steerChatId;
        retireStopAttempt();

        // Abort the current live connection silently, then start steer via the
        // background queue (/chat/steer-send → 202 → /chat/live) so it is
        // reconnectable after a page refresh.
        steerSeedParts = getStreamingParts();
        stopAGUIStreamSilently();
        clearParts();
        // Clear after abort so tryConnect isn't blocked when stream_started arrives.
        streamingChatIdRef.current = null;
        isLiveStreamRef.current = false;
      }

      const steerRunToken = mintRunToken(steerChatId);
      // Before the POST: a fast turn can end before its 202 arrives.
      watchForReply(steerChatId);
      const steerAbort = new AbortController();
      trackPendingStart(
        fetch(`${getApiBase()}${resourcePaths.steer()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: steerAbort.signal,
          body: JSON.stringify({
            chat_id: steerChatId,
            message: prompt,
            config: safeConfig,
            client_run_token: steerRunToken,
            ...(steerFileMetadata ? { files: steerFileMetadata } : {}),
            ...(steerMentions.length > 0 ? { file_mentions: steerMentions } : {}),
          }),
        })
          .then((resp) => {
            if (!resp.ok) {
              recoverFromSendFailure(steerChatId, resp.status, 'steer', {
                seedParts: steerSeedParts,
                restoreInput: steerFiles.length === 0 ? prompt : undefined,
                runToken: steerRunToken,
              });
              return;
            }
            connectAfterStart(steerChatId);
          })
          .catch((err) => {
            if (!isAbortError(err)) console.error('[send] /chat/steer-send failed:', err);
            forgetReply(steerChatId);
            retireRunToken(steerRunToken);
            setIsStreaming(false, steerChatId);
          })
          .finally(() => {
            steeringRef.current = false;
          }),
        () => steerAbort.abort()
      );
      return;
    }

    // Block only if the frontend is currently watching this chat's live stream.
    // Other chats streaming in the background don't block a new send here.
    if (isStreaming) return;

    // The server would make the copy but leave this window in the original, so
    // take the fork button's path, which opens it. ACP agents own their commands.
    if (
      currentChatId &&
      !isAcpSession &&
      isForkCommand(prompt) &&
      (queued ? queued.files : selectedFiles).length === 0
    ) {
      if (!queued) setInput('');
      requestFork();
      return;
    }

    // Create chat if needed
    let chatIdForSend = currentChatId;
    let abandonPendingFirstMessage = () => {};
    if (!chatIdForSend) {
      const pendingMessage: Message = {
        role: 'user',
        content: prompt,
        timestamp: new Date().toISOString(),
      };
      setPendingFirstMessage({ chatId: null, message: pendingMessage });
      const draft = { input, files: [...selectedFiles], mentions: fileMentions };
      if (!queued) {
        setInput('');
        clearFiles();
        setFileMentions([]);
      }
      abandonPendingFirstMessage = () => {
        setPendingFirstMessage(null);
        if (queued) return;
        // The composer was free while the chat was created, so it may hold a
        // newer draft: put the failed one back in front of it, not over it.
        setInput((current) => (current.trim() ? `${draft.input}\n\n${current}` : draft.input));
        setSelectedFiles((current) => [...draft.files, ...current]);
        setFileMentions((current) => [...draft.mentions, ...current]);
      };
      carryNewChatDraftRef.current = {
        knownIds: new Set([...chats.map((c) => c.id), ...pinnedChats.map((c) => c.id)]),
        createdId: null,
      };
      chatIdForSend = await createNewChat();
      if (carryNewChatDraftRef.current) {
        carryNewChatDraftRef.current = chatIdForSend
          ? { ...carryNewChatDraftRef.current, createdId: chatIdForSend }
          : null;
      }
      if (!chatIdForSend) {
        abandonPendingFirstMessage();
        console.error('Unable to initialize chat before sending message.');
        return;
      }
      setPendingFirstMessage({ chatId: chatIdForSend, message: pendingMessage });
    }

    // ACP sessions are not created here. Spawning the agent and running the
    // handshake takes seconds, and doing it before the input clears froze the
    // composer with no feedback. The backend's stream_acp_turn ensures the
    // session itself and persists the id, so the boot now overlaps the
    // streaming indicator instead of blocking it.

    // Block if a background stream is active AND the frontend also thinks this chat
    // is streaming. If the frontend already cleared (e.g. user just hit Stop), skip
    // this check — the backend will return 409 if it's truly still busy, which gives
    // a cleaner error than blocking here during the brief cancel-propagation window.
    if (isBusStreaming(chatIdForSend) && isStreaming && activeStreamingChatId === chatIdForSend) {
      abandonPendingFirstMessage();
      return;
    }

    // A queued message brings the files it was queued with; whatever is in the
    // composer now belongs to the message the user is still writing.
    const filesToSend = queued ? queued.files : [...selectedFiles];

    // Upload all files to server + generate base64 for images
    let uploadedFileMetadata: FileAttachment[] | undefined;
    let imagePreviews;

    if (filesToSend.length > 0) {
      try {
        const { fileMetadata, imagePreviews: imagePreviewData } = await uploadFiles(
          filesToSend,
          chatIdForSend
        );
        uploadedFileMetadata = fileMetadata;
        imagePreviews = imagePreviewData.length > 0 ? imagePreviewData : undefined;
      } catch (error) {
        console.error('Error uploading files:', error);
        abandonPendingFirstMessage();
        return;
      }
    }

    const resetFlag = shouldResetNext;
    if (resetFlag) consumeResetFlag();
    // A new chat cleared the composer before creating itself; whatever is in
    // it now was typed while that ran.
    if (!queued && currentChatId) {
      setInput('');
      clearFiles();
      setFileMentions([]);
    }
    setCurrentUsage(null);

    addMessage(
      {
        role: 'user',
        content: prompt,
        timestamp: new Date().toISOString(),
        images: uploadedFileMetadata ? undefined : imagePreviews,
        files: uploadedFileMetadata,
      },
      chatIdForSend
    );
    setPendingFirstMessage(null);

    // Show loading indicator immediately before the network round-trip. Snapshot
    // first: a 409 means a turn is still streaming and these parts have to go back.
    const sendSeedParts = getStreamingParts();
    clearParts();
    streamStartByChatRef.current.set(chatIdForSend, Date.now());
    setIsStreaming(true, chatIdForSend);
    // Sending is a request to see the reply, even from far up the history.
    scrollToBottom();
    const clearPartsIfStillViewingSendChat = () => {
      if (activeChatIdRef.current === chatIdForSend) {
        clearParts();
      }
    };

    const mentionsToSend = queued
      ? queued.fileMentions
      : extractSelectedFileMentions(prompt, fileMentions);
    const payload: Record<string, unknown> = {
      message: prompt,
      config: safeConfig,
      chat_id: chatIdForSend,
      reset: resetFlag,
    };
    if (mentionsToSend.length > 0) payload.file_mentions = mentionsToSend;
    if (uploadedFileMetadata) payload.files = uploadedFileMetadata;
    const sendRunToken = mintRunToken(chatIdForSend);
    // Before the POST: a fast turn can end before its 202 arrives.
    watchForReply(chatIdForSend);
    payload.client_run_token = sendRunToken;

    // Fire /chat/send — backend registers the background stream and returns 202.
    // On success, call tryConnect() directly so we attach to /chat/live immediately
    // without waiting for stream_started from the event bus (avoids new-chat races
    // where the subscription for the new chat ID isn't set up yet).
    const sendAbort = new AbortController();
    trackPendingStart(
      fetch(`${getApiBase()}${resourcePaths.send()}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: sendAbort.signal,
      })
        .then((resp) => {
          if (!resp.ok) {
            const reattached = recoverFromSendFailure(chatIdForSend, resp.status, 'send', {
              seedParts: sendSeedParts,
              // Only hand the text back when it travelled alone. Re-populating the
              // composer without its attachments would offer a different message
              // than the one that was rejected.
              restoreInput: filesToSend.length === 0 ? prompt : undefined,
              runToken: sendRunToken,
            });
            if (!reattached) clearPartsIfStillViewingSendChat();
            return;
          }
          // 202: stream registered — connect to /chat/live immediately.
          connectAfterStart(chatIdForSend);
        })
        .catch((err) => {
          if (!isAbortError(err)) console.error('[send] /chat/send failed:', err);
          // The turn was never started, so the name minted for it names nothing.
          // Left installed, the next probe on this chat inherits it and a stop
          // goes out under a dead name -- answered 409, which reads as "already
          // stopped" while the turn that is running carries on.
          forgetReply(chatIdForSend);
          retireRunToken(sendRunToken);
          setIsStreaming(false, chatIdForSend);
          clearPartsIfStillViewingSendChat();
        }),
      () => sendAbort.abort()
    );
  };

  const runFork = useCallback(
    async (request: ForkRequest) => {
      if (!currentChatId || forkBusyRef.current) return;
      forkBusyRef.current = true;
      setForkBusy(true);
      setForkingMessageIndex(request.messageIndex ?? null);
      setForkError(null);
      try {
        const result = await forkChat(currentChatId, {
          messageIndex: request.messageIndex,
          targetRuntime: request.targetRuntime,
          targetModel: request.targetModel,
          targetAcpAgentId: request.targetAcpAgentId,
          targetAcpAgentName: request.targetAcpAgentName,
        });
        const sourceMessages = messages ?? [];
        const forkedMessages = sliceMessagesForFork(sourceMessages, request.messageIndex);
        const seeded = forkedMessages !== null;
        const sourcePagination = paginationByChat[currentChatId];
        const seededConfig: Partial<ChatConfig> = resolveForkSeedConfig({
          sourceConfig: safeConfig,
          serverConfig: result.config,
          sourceChatId: currentChatId,
          sourceChatTitle: currentChatSummary?.title ?? loadedChatMetadata[currentChatId]?.title,
          messageIndex: request.messageIndex,
          targetRuntime: request.targetRuntime,
          targetModel: request.targetModel,
          targetAcpAgentId: request.targetAcpAgentId,
          targetAcpAgentName: request.targetAcpAgentName,
        });

        if (seeded) {
          const messageOffset =
            request.messageIndex !== undefined
              ? Math.min(sourcePagination?.messageOffset ?? 0, request.messageIndex)
              : (sourcePagination?.messageOffset ?? 0);
          const totalMessages =
            request.messageIndex !== undefined
              ? Math.max(request.messageIndex, messageOffset)
              : (sourcePagination?.totalMessages ?? messageOffset + forkedMessages.length);
          seedChatSnapshot(result.new_chat_id, {
            messages: forkedMessages,
            config: seededConfig,
            summary: result.chat_summary,
            title: result.chat_summary?.title,
            projectId:
              result.chat_summary?.projectId ??
              currentChatSummary?.projectId ??
              loadedChatMetadata[currentChatId]?.projectId ??
              null,
            pagination: {
              messageOffset,
              totalMessages,
              hasMoreMessages: messageOffset > 0,
            },
          });
        } else if (result.chat_summary || result.config) {
          seedChatSnapshot(result.new_chat_id, {
            config: seededConfig,
            summary: result.chat_summary,
            title: result.chat_summary?.title,
            projectId: result.chat_summary?.projectId,
          });
        }

        setPendingFork(null);
        // Only issue a full chat-list refresh when the backend didn't return a summary.
        if (!result.chat_summary) {
          void refreshChatListSilently(undefined, true);
        }
        await loadChat(result.new_chat_id, { force: !seeded });
      } catch (error) {
        setPendingFork(request);
        setForkError((error as Error).message);
      } finally {
        forkBusyRef.current = false;
        setForkBusy(false);
        setForkingMessageIndex(null);
      }
    },
    [
      currentChatId,
      currentChatSummary,
      loadChat,
      loadedChatMetadata,
      messages,
      paginationByChat,
      refreshChatListSilently,
      safeConfig,
      seedChatSnapshot,
    ]
  );

  const requestFork = useCallback(
    (messageIndex?: number) => {
      void runFork({ messageIndex });
    },
    [runFork]
  );

  const confirmFork = useCallback(() => {
    if (pendingFork) void runFork(pendingFork);
  }, [pendingFork, runFork]);

  // Retry handler — restores last checkpoint and re-runs the original message.
  // Uses the background queue (/chat/send) so the stream is reconnectable after
  // a page refresh, matching the behaviour of the main send path.
  const handleRetry = useCallback(() => {
    if (!currentChatId || isStreaming) return;

    // Strip all messages from the last user message onwards so the UI is clean
    // before the new assistant response streams in.
    const safeMessages = messages ?? [];
    let lastUserIdx = -1;
    for (let i = safeMessages.length - 1; i >= 0; i--) {
      if (safeMessages[i].role === 'user') {
        lastUserIdx = i;
        break;
      }
    }
    if (lastUserIdx >= 0) {
      markChatRollbackExpected(currentChatId);
      truncateMessagesFrom(lastUserIdx + 1, currentChatId);
    }

    const chatIdForRetry = currentChatId;
    clearParts();
    liveStreamPartsRef.current = [];
    streamStartByChatRef.current.set(chatIdForRetry, Date.now());
    setIsStreaming(true, chatIdForRetry);
    // Retire the previous turn's stop here, before the POST -- not when the POST
    // settles. Stop is clickable the moment `isStreaming` goes true, so a stop
    // raised while this request is in flight belongs to this turn, and retiring
    // it on settle would disarm its fallback timer and ignore its response.
    // Don't set streamingChatIdRef here — tryConnect sets it in onStreamStart,
    // same as the main send path. Setting it prematurely would block tryConnect.
    activeChatIdRef.current = chatIdForRetry;
    retireStopAttempt();

    const retryRunToken = mintRunToken(chatIdForRetry);
    // Before the POST: a fast turn can end before its 202 arrives.
    watchForReply(chatIdForRetry);
    const retryAbort = new AbortController();
    trackPendingStart(
      fetch(`${getApiBase()}${resourcePaths.send()}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: retryAbort.signal,
        body: JSON.stringify({
          message: '/retry',
          chat_id: chatIdForRetry,
          config: safeConfig,
          client_run_token: retryRunToken,
        }),
      })
        .then((resp) => {
          if (!resp.ok) {
            recoverFromSendFailure(chatIdForRetry, resp.status, 'retry', {
              runToken: retryRunToken,
            });
            return;
          }
          connectAfterStart(chatIdForRetry);
        })
        .catch((err) => {
          if (!isAbortError(err)) console.error('[handleRetry] /chat/send failed:', err);
          forgetReply(chatIdForRetry);
          retireRunToken(retryRunToken);
          setIsStreaming(false, chatIdForRetry);
        }),
      () => retryAbort.abort()
    );
  }, [
    currentChatId,
    connectAfterStart,
    isStreaming,
    messages,
    markChatRollbackExpected,
    truncateMessagesFrom,
    setIsStreaming,
    clearParts,
    safeConfig,
    recoverFromSendFailure,
    retireStopAttempt,
    mintRunToken,
    retireRunToken,
    trackPendingStart,
  ]);

  // Edit handler — re-sends the last user message with new text, dropping that
  // message and everything after it, then streaming a fresh response. Uses the
  // background queue (/chat/send) so it is reconnectable after a page refresh,
  // matching handleRetry / the main send path.
  const handleEditUserMessage = useCallback(
    (newContent: string) => {
      if (!currentChatId || isStreaming) return;
      const prompt = newContent.trim();
      if (!prompt) return;

      const safeMessages = messages ?? [];
      let lastUserIdx = -1;
      for (let i = safeMessages.length - 1; i >= 0; i--) {
        if (safeMessages[i].role === 'user') {
          lastUserIdx = i;
          break;
        }
      }
      if (lastUserIdx < 0) return;

      const original = safeMessages[lastUserIdx];

      // Optimistically drop the original user message and all responses below it,
      // then re-add the edited message. The backend's /retry-edit command restores
      // history to before this turn and replays it with the new text, so the
      // persisted state will match.
      markChatRollbackExpected(currentChatId);
      truncateMessagesFrom(lastUserIdx, currentChatId);

      const chatIdForEdit = currentChatId;
      addMessage(
        {
          role: 'user',
          content: prompt,
          timestamp: new Date().toISOString(),
          images: original.images,
          files: original.files,
        },
        chatIdForEdit
      );

      clearParts();
      liveStreamPartsRef.current = [];
      streamStartByChatRef.current.set(chatIdForEdit, Date.now());
      setIsStreaming(true, chatIdForEdit);
      activeChatIdRef.current = chatIdForEdit;
      retireStopAttempt();

      const editRunToken = mintRunToken(chatIdForEdit);
      // Before the POST: a fast turn can end before its 202 arrives.
      watchForReply(chatIdForEdit);
      const editAbort = new AbortController();
      trackPendingStart(
        fetch(`${getApiBase()}${resourcePaths.send()}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: editAbort.signal,
          body: JSON.stringify({
            message: `/retry-edit ${prompt}`,
            chat_id: chatIdForEdit,
            config: safeConfig,
            client_run_token: editRunToken,
          }),
        })
          .then((resp) => {
            if (!resp.ok) {
              recoverFromSendFailure(chatIdForEdit, resp.status, 'edit', {
                restoreInput: prompt,
                runToken: editRunToken,
              });
              return;
            }
            connectAfterStart(chatIdForEdit);
          })
          .catch((err) => {
            if (!isAbortError(err))
              console.error('[handleEditUserMessage] /chat/send failed:', err);
            forgetReply(chatIdForEdit);
            retireRunToken(editRunToken);
            setIsStreaming(false, chatIdForEdit);
          }),
        () => editAbort.abort()
      );
    },
    [
      currentChatId,
      connectAfterStart,
      isStreaming,
      messages,
      markChatRollbackExpected,
      truncateMessagesFrom,
      addMessage,
      setIsStreaming,
      clearParts,
      safeConfig,
      recoverFromSendFailure,
      retireStopAttempt,
      mintRunToken,
      retireRunToken,
      trackPendingStart,
    ]
  );

  // The message list is memoised; these handlers' deps move on every keystroke
  // and streamed token, and passing them through directly re-rendered every
  // message in the chat each time.
  const stableOpenSubAgentSidebar = useStableCallback(handleOpenSubAgentSidebar);
  const stableRetry = useStableCallback(handleRetry);
  const stableFork = useStableCallback(requestFork);
  const stableEditUserMessage = useStableCallback(handleEditUserMessage);

  // Tear the stream down from the client. This is the old stop: it throws away
  // the connection and guesses at when the backend will have written the
  // partial turn. Kept as the fallback for the cases where the stream cannot
  // report its own ending — nothing was streaming server-side, the stop request
  // never landed, or it landed and STREAM_END never came.
  const abandonStream = useCallback(
    (targetChatId: string | null) => {
      // A start still in flight would land after this teardown and reattach to
      // a turn this client has given up on -- when the giving up was a stop,
      // that is the turn the user asked to end, put back on screen and left
      // running. Give up on the request too.
      pendingStartRef.current?.abort();
      pendingStartRef.current = null;
      retireStopAttempt();
      isLiveStreamRef.current = false;
      streamingChatIdRef.current = null;
      stopAGUIStream();
      setIsStreaming(false, targetChatId ?? undefined);
      clearParts();
      if (targetChatId) {
        setTimeout(() => {
          try {
            loadChat(targetChatId, { force: true });
          } catch {
            // The chat may disappear before the delayed refresh.
          }
        }, 500);
      }
    },
    [stopAGUIStream, setIsStreaming, clearParts, loadChat, retireStopAttempt]
  );

  // Stop streaming handler.
  //
  // A stop is a request to the agent, not a client-side teardown: cancellation
  // is cooperative, so the turn still drains, still post-processes, and still
  // reports STREAM_END{persisted:true} for whatever it managed to produce. So
  // ask, then keep listening — the stopped turn finishes through exactly the
  // same confirmed path as one that ran to completion, and the partial reply is
  // on screen the whole way. Aborting the connection first is what made a stop
  // blank the chat until the 500ms reload guess happened to land.
  const stopStreaming = async () => {
    if (!isStreaming || stopInFlightRef.current) return;
    stopInFlightRef.current = true;

    const targetChatId = activeStreamingChatId || streamingChatIdRef.current;
    // The user ended this turn themselves, so its ending is nothing to announce,
    // whichever path the stop finishes through.
    if (targetChatId) forgetReply(targetChatId);
    // Stopping means "not that" — firing off the queue next would carry on
    // regardless. Hand the queued text back to the composer to revise instead.
    const stoppedQueue = targetChatId ? messageQueues[targetChatId] : undefined;
    if (targetChatId && stoppedQueue?.length) {
      setMessageQueues((prev) => ({ ...prev, [targetChatId]: [] }));
      const restored = stoppedQueue.map((item) => item.text).join('\n\n');
      setInput((current) => (current.trim() ? `${restored}\n\n${current}` : restored));
      setFileMentions((prev) => [...prev, ...stoppedQueue.flatMap((item) => item.fileMentions)]);
      setSelectedFiles((prev) => [...stoppedQueue.flatMap((item) => item.files), ...prev]);
    }
    if (!targetChatId) {
      abandonStream(null);
      return;
    }

    setIsStopping(true);
    const attempt = ++stopAttemptRef.current;

    // Arm the fallback before asking, not after. The request itself can be the
    // thing that hangs — a half-open connection swallows the response and the
    // await never settles — which would leave the composer disabled and
    // "Stopping" on screen with no timer to rescue it. The timer covers both
    // that and a turn wedged in a tool call that outlives its own ending.
    let stopSent = false;
    const armFallback = () => {
      if (stopFallbackRef.current) clearTimeout(stopFallbackRef.current);
      stopFallbackRef.current = setTimeout(() => {
        stopFallbackRef.current = null;
        if (stopAttemptRef.current !== attempt || !stopInFlightRef.current) return;
        // Say the word before walking away. Giving up here also aborts the
        // start this attempt was waiting for, but an abort is the client
        // leaving, not the server stopping: a start already received still
        // registers its run and streams the turn with nobody listening. The
        // name this client minted is good for a run the backend has not seen
        // yet -- the stop is kept under it until that run arrives -- so the
        // one path that never sent it was the one that needed it most.
        const name = !stopSent ? getStreamingRunId() : undefined;
        if (name) {
          void requestStopTurn(
            getApiBase(),
            targetChatId,
            'User requested stop',
            fetch,
            name
          ).catch(() => {});
        }
        abandonStream(targetChatId);
      }, STOP_STREAM_END_TIMEOUT_MS);
    };
    armFallback();

    // Let the start land first. Stop is live from the moment a turn is asked
    // for, so a stop sent while that request is still in flight arrives at a
    // server that has never heard of this run: it comes back "no active
    // stream", the client tears the stream down, and the start it overtook then
    // registers the run and streams the turn the user stopped. Once the start
    // has landed, the token this client minted names a run that exists -- which
    // the backend honours even before the turn produces anything.
    //
    // Two kinds of start to wait for: a POST this component sent, and a turn
    // asked for through the stream itself -- a heartbeat "Run Now", a canvas
    // action -- which registers its run when its own request is answered.
    const pendingStart = pendingStartRef.current;
    await Promise.all([
      pendingStart ? pendingStart.settled.catch(() => {}) : Promise.resolve(),
      whenStartRegistered(),
    ]);
    // This attempt may not have survived the wait: the start can be rejected,
    // which ends the stream, or the fallback above can run out of patience --
    // and that path aborts the outstanding start as it tears down, so nothing
    // reattaches to the turn afterwards. Either way the stop belongs to a turn
    // that is over and must not be sent.
    if (stopAttemptRef.current !== attempt) return;
    // The ask gets a full window of its own, not whatever the wait left.
    armFallback();

    // Name the run: a stop still in flight when the user redirects would
    // otherwise land on the replacement turn's control and cancel that instead.
    // A turn this client asked for is named already; one it re-attached to is
    // named by its first frame, so wait briefly rather than stop blind. The
    // fallback timer above is already armed over this wait.
    // Wait out the fallback window rather than a couple of seconds: an unnamed
    // stop is applied to whatever run is current when it lands, so a slow first
    // snapshot plus a redirect is enough to cancel the turn the user just
    // asked for. The timer armed above is watching this wait too.
    const runId = getStreamingRunId() ?? (await waitForRunId(STOP_STREAM_END_TIMEOUT_MS));
    // That wait reads whatever run is current when it resolves, and this attempt
    // may not have survived it: if the stream ended and the user started another
    // turn, the name that came back is the new turn's. Check before sending, not
    // only after -- afterwards the request has already cancelled it.
    if (stopAttemptRef.current !== attempt) return;
    if (!runId) {
      // Nothing ever named this stream, so there is no run this client can ask
      // to stop without risking a different one. Give the composer back the way
      // the fallback would; the reload it schedules shows whatever the turn
      // really did.
      abandonStream(targetChatId);
      return;
    }
    stopSent = true;
    const result = await requestStopTurn(
      getApiBase(),
      targetChatId,
      'User requested stop',
      fetch,
      runId
    );
    // The stream may have ended — and a later turn may have started and been
    // stopped — while this was in flight. Only the current attempt may act.
    if (stopAttemptRef.current !== attempt) return;
    if (!result.accepted) {
      if (result.reason !== 'no_active_stream') {
        console.error('Stop request failed:', result.reason, result.status ?? '');
      }
      abandonStream(targetChatId);
    }
    // Accepted: hand the ending back to the stream and let the fallback watch.
  };

  // The stop is done the moment the stream is: whichever path ended it — the
  // confirmed STREAM_END, an error, a chat switch — releases the button and
  // cancels the fallback that would otherwise tear down the next turn.
  useEffect(() => {
    if (isStreaming) return;
    // Unconditionally: onError clears `stopInFlightRef` before this runs, so
    // keying the token off that boolean would let a late stop result from the
    // failed turn tear down the turn after it.
    retireStopAttempt();
  }, [isStreaming, retireStopAttempt]);

  useEffect(
    () => () => {
      if (stopFallbackRef.current) clearTimeout(stopFallbackRef.current);
    },
    []
  );

  // Whole-file diffs reopen often while someone reviews a turn; keep the last few.
  const toolMetadataCacheRef = useRef(new Map<string, Record<string, unknown> | null>());
  const loadToolMetadata = useCallback(
    async (toolCallId: string): Promise<Record<string, unknown> | null> => {
      const chatId = currentChatId;
      if (!chatId) return null;
      const key = `${chatId}:${toolCallId}`;
      const cache = toolMetadataCacheRef.current;
      if (cache.has(key)) return cache.get(key) ?? null;
      try {
        const res = await fetch(
          `${getApiBase()}${resourcePaths.toolDetail(chatId, toolCallId)}?full=true`
        );
        if (!res.ok) return null;
        const detail: { output?: string } = await res.json();
        const metadata = parseToolResultEnvelope(detail.output)?.metadata;
        const result =
          metadata && typeof metadata === 'object' && !Array.isArray(metadata)
            ? (metadata as Record<string, unknown>)
            : null;
        cache.set(key, result);
        if (cache.size > 8) cache.delete(cache.keys().next().value as string);
        return result;
      } catch {
        return null;
      }
    },
    [currentChatId]
  );

  // Handle file click from chat messages
  const handleFileClick = useCallback(
    (
      path: string,
      name: string,
      shiftKey?: boolean,
      line?: number,
      options?: { snapshot?: string; version?: string }
    ) => {
      if (shiftKey || embedded) {
        // Shift+Click: Open full-screen modal directly
        setViewingFile({
          path,
          name,
          line,
          snapshot: options?.snapshot,
          version: options?.version,
        });
      } else {
        // Normal click: Open in right sidebar immediately (bump nonce so re-clicking
        // the same file after going back re-opens it). RightSidebar auto-opens on the
        // fileToPreview rise and remembers whether it was already open.
        setSidebarFilePreview((prev) => ({
          path,
          name,
          line,
          snapshot: options?.snapshot,
          version: options?.version,
          nonce: (prev?.nonce ?? 0) + 1,
        }));
      }
    },
    [embedded]
  );

  const handleInlineAction = useCallback(
    (surfaceId: string, action: string, context: Record<string, unknown>) => {
      handleCanvasDispatch(action, context, surfaceId);
    },
    [handleCanvasDispatch]
  );

  const { setSurface: setCanvasSurface, setActiveSurface: setActiveCanvasSurface } = canvas;
  const handleOpenSurfaceInCanvas = useCallback(
    (surface: A2UISurface, expanded?: boolean) => {
      if (isQuestionSurface(surface)) return;
      if (expanded) setCanvasExpandNonce((n) => n + 1);
      setCanvasSurface({ ...surface, target: 'canvas' }, currentChatId);
      setActiveCanvasSurface(surface.id);
      setCanvasRequestNonce((n) => n + 1);
      if (embedded) setPeekPopup({ kind: 'canvas' });
    },
    [setCanvasSurface, setActiveCanvasSurface, currentChatId, embedded]
  );

  // Handle maximize button from sidebar
  const handleMaximizeFile = (
    path: string,
    name: string,
    anchor?: DOMRect,
    options?: { snapshot?: string; version?: string }
  ) => {
    setViewingFile({
      path,
      name,
      anchor,
      snapshot: options?.snapshot,
      version: options?.version,
    });
  };

  const forkOrigin = useMemo<ForkOrigin | undefined>(() => {
    const chatId = safeConfig.forked_from_chat_id;
    const messageIndex = safeConfig.forked_from_message_index;
    if (!chatId || typeof messageIndex !== 'number') return undefined;
    return {
      chatId,
      chatTitle: safeConfig.forked_from_chat_title,
      messageIndex,
    };
  }, [
    safeConfig.forked_from_chat_id,
    safeConfig.forked_from_chat_title,
    safeConfig.forked_from_message_index,
  ]);

  return (
    <InlineSurfaceProvider
      key={currentChatId ?? 'new'}
      openInCanvas={handleOpenSurfaceInCanvas}
      surfaces={canvas.surfacesChatId === currentChatId ? canvas.surfaces : []}
      onAction={handleInlineAction}
    >
      <OpenFileContext.Provider value={handleFileClick}>
        <OpenChatContext.Provider value={handleOpenChat}>
          <ToolDetailContext.Provider value={loadToolMetadata}>
            <div
              ref={attachRow}
              {...{ [CHAT_WINDOW_ATTR]: embedded ? 'embedded' : 'main' }}
              className="flex flex-row flex-1 h-full min-h-0 overflow-x-hidden bg-neutral-50 dark:bg-zinc-900 relative"
              onDragEnter={handleDragEnter}
              onDragLeave={handleDragLeave}
              onDragOver={(event) => {
                handleDragOver(event);
                if (hasFileReference(event.dataTransfer)) event.dataTransfer.dropEffect = 'copy';
              }}
              onDrop={(event) => {
                const reference = readFileReference(event.dataTransfer);
                if (reference && (event.target as Element).closest?.('[data-file-tree]')) {
                  event.preventDefault();
                  return;
                }
                if (!reference) {
                  handleDrop(event);
                  return;
                }
                event.preventDefault();
                event.stopPropagation();
                requestComposerInsert(
                  { kind: 'file', ...reference, point: { x: event.clientX, y: event.clientY } },
                  event.target
                );
              }}
            >
              {isDragging && <DragOverlay />}
              <BrutalDialog
                open={pendingFork !== null}
                title={
                  forkError
                    ? t('conversationFork.errorTitle')
                    : pendingFork?.targetLabel
                      ? t('conversationFork.switchEngineTitle', { target: pendingFork.targetLabel })
                      : t('conversationFork.title')
                }
                message={
                  forkError ||
                  (pendingFork?.targetLabel
                    ? t('conversationFork.switchEngineMessage', { target: pendingFork.targetLabel })
                    : t('conversationFork.message'))
                }
                onClose={() => {
                  if (!forkBusy) {
                    setPendingFork(null);
                    setForkError(null);
                  }
                }}
                actions={
                  forkError
                    ? [
                        {
                          label: t('common.close'),
                          onClick: () => {
                            setPendingFork(null);
                            setForkError(null);
                          },
                        },
                      ]
                    : [
                        {
                          label: t('conversationFork.cancel'),
                          onClick: () => setPendingFork(null),
                        },
                        {
                          label: forkBusy
                            ? t('conversationFork.creating')
                            : t('conversationFork.confirm'),
                          tone: 'primary',
                          preventDismiss: true,
                          onClick: confirmFork,
                        },
                      ]
                }
              />

              <ChatImageGallery key={currentChatId || 'new'}>
                {/* Main Chat Column */}
                <div className="chat-column flex flex-col flex-1 min-w-0 min-h-0 h-full relative">
                  {showConnectionOverlay && (
                    <div className="absolute inset-0 z-20 bg-neutral-50 dark:bg-zinc-900">
                      <PageLoading variant="chat" label={t('chatWindow.connecting')} />
                      {loadSlow && (
                        <div className="absolute inset-x-0 bottom-12 flex justify-center px-4">
                          <ChatLoadSlow onRetry={retrySlowLoad} />
                        </div>
                      )}
                    </div>
                  )}
                  {showChatLoadFailed && (
                    <div className="absolute inset-0 z-20 flex items-center justify-center bg-neutral-50 dark:bg-zinc-900">
                      <ChatLoadFailed
                        onRetry={() => {
                          if (currentChatId) void loadChat(currentChatId, { force: true });
                        }}
                      />
                    </div>
                  )}
                  {/* Keep the content mounted and sized while the loading layer covers it. */}
                  <div
                    className={`relative z-0 isolate flex-1 min-h-0 ${showConnectionOverlay || showChatLoadFailed ? 'invisible' : ''}`}
                  >
                    <div
                      ref={attachScrollContainer}
                      data-quote-scope=""
                      className={
                        safeMessages.length === 0
                          ? 'h-full overflow-y-auto overflow-x-hidden p-3 md:p-6 pb-2 scrollbar-thin bg-neutral-50 dark:bg-zinc-900'
                          : 'h-full overflow-y-auto overflow-x-hidden px-4 md:px-6 pt-3 pb-6 scrollbar-thin bg-neutral-50 dark:bg-zinc-900'
                      }
                    >
                      {isProbablyLoadingChatMessages || showChatLoadFailed ? null : !childTaskId &&
                        safeMessages.length === 0 &&
                        !showTransientAssistant ? (
                        <NewChatView
                          input={input}
                          setInput={setInput}
                          selectedFiles={selectedFiles}
                          handleFileSelect={handleFileSelect}
                          removeFile={removeFile}
                          uploadProgress={uploadProgress}
                          isUploading={isUploading}
                          fileError={fileError}
                          send={send}
                          config={safeConfig}
                          setConfig={setConfig}
                          backendConfig={safeBackendConfig}
                          fileInputRef={fileInputRef}
                          textareaRef={textareaRef}
                          configReady={configReady}
                          streamingForCurrentChat={streamingForCurrentChat}
                          onPaste={handlePaste}
                          onImageClick={setViewingImage}
                          currentChatId={currentChatId}
                          briefing={
                            currentChatId === FOCAL_CHAT_ID ? (
                              <>
                                <FocalBriefing />
                                <RegentDailyBrief turns={safeMessages} />
                              </>
                            ) : undefined
                          }
                          voice={voice}
                          onAdoptSession={async (adoptedChatId, adoptResponse) => {
                            const adoptSeed = adoptResponse
                              ? buildAdoptChatSnapshot(adoptResponse)
                              : null;
                            const hasInitialMessages = Array.isArray(adoptResponse?.messages);
                            if (adoptSeed) {
                              seedChatSnapshot(adoptedChatId, adoptSeed);
                            }
                            if (!adoptResponse?.chat_summary) {
                              void refreshChatListSilently(undefined, true);
                            }
                            await loadChat(adoptedChatId, { force: !hasInitialMessages });
                          }}
                          onFileMentionSelected={(mention) =>
                            setFileMentions((prev) => [
                              ...prev.filter((item) => item.name !== mention.name),
                              mention,
                            ])
                          }
                        />
                      ) : (
                        <TurnMemoriesProvider
                          chatId={currentChatId}
                          turnKey={safeMessages.length}
                          enabled={!liveTurn && safeMessages.at(-1)?.role === 'assistant'}
                        >
                          {/* Background rows (a reminder, a session report) arrive before
                      the user ever writes; keep Regent's briefing up until they do. */}
                          {currentChatId === FOCAL_CHAT_ID &&
                            !currentChatHasMoreMessages &&
                            !safeMessages.some((message) => message.role === 'user') && (
                              <div className="flex justify-center pt-4 pb-2">
                                <FocalBriefing />
                              </div>
                            )}
                          {(safeMessages.length > 0 || liveTurn) && (
                            <MessageListMemo
                              liveTurn={liveTurn}
                              refreshingReply={refreshingReply}
                              liveTurnStatus={liveTurnStatus}
                              messages={visibleMessages}
                              reactionParts={showTransientAssistant ? displayParts : undefined}
                              turnWorkedSeconds={turnWorkedSecondsByMessageIndex}
                              streamingForCurrentChat={false}
                              chatCitationSources={chatCitationSources}
                              messageIndexOffset={visibleMessageStartIndex}
                              messageKeyShift={messageKeyShift}
                              chatId={currentChatId ?? undefined}
                              onImageClick={setViewingImage}
                              onFileClick={handleFileClick}
                              onToolApproval={verification ? undefined : handleToolApproval}
                              toolApprovalPolicy={stableToolApprovalPolicy}
                              onRemoveApprovalPolicy={handleRemoveApprovalPolicy}
                              onInlineAction={handleInlineAction}
                              subAgentTasks={subAgentTasks}
                              onOpenSubAgentSidebar={stableOpenSubAgentSidebar}
                              onStopSubAgent={handleStopSubAgent}
                              onForceWebContext={handleForceWebContext}
                              onRetry={!isStreaming ? stableRetry : undefined}
                              onFork={!isStreaming ? stableFork : undefined}
                              forkingMessageIndex={forkingMessageIndex}
                              forkOrigin={forkOrigin}
                              onOpenForkOrigin={handleOpenForkOrigin}
                              onEditUserMessage={!isStreaming ? stableEditUserMessage : undefined}
                              fallbackModel={fallbackModelSignature}
                            />
                          )}
                          <TurnMemoriesList onOpenNote={onOpenNote} />
                          {currentChatId &&
                            currentChatId !== FOCAL_CHAT_ID &&
                            !childTaskId &&
                            !streamingForCurrentChat && (
                              <ChatTodoPrompt
                                key={currentChatId}
                                chatId={currentChatId}
                                onEdit={(option) => {
                                  setInput((draft) => (draft ? draft + '\n\n' + option : option));
                                  composerFocusRef.current?.focus();
                                }}
                              />
                            )}
                          {currentChatId === FOCAL_CHAT_ID && !isStreaming && (
                            <div className="chat-transcript-column mx-auto mt-6">
                              <RegentDailyBrief turns={[...unloadedOutline, ...safeMessages]} />
                            </div>
                          )}
                        </TurnMemoriesProvider>
                      )}

                      <div ref={bottomRef} className="h-0" />
                    </div>

                    {/* The board overlay covers the chat, so the rail would otherwise
              float on top of a view it cannot scroll. */}
                    {safeMessages.length > 0 && (
                      <ChatMinimap
                        messages={safeMessages}
                        scrollContainerRef={scrollContainerRef}
                        onJumpToMessage={jumpToMinimapMessage}
                        outline={unloadedOutline}
                        onJumpToOutline={jumpToOutlineEntry}
                      />
                    )}
                    <SelectionQuoteButton containerRef={scrollContainerRef} />
                  </div>

                  {childTaskId && (
                    <SubAgentChatFooter
                      taskId={childTaskId}
                      task={childTask}
                      streamingForCurrentChat={streamingForCurrentChat}
                      steerError={subAgentLive ? subAgentSteerError : null}
                    />
                  )}
                  {(childTaskId || safeMessages.length > 0 || showTransientAssistant) && (
                    <div
                      className={`px-2 pt-2 pb-6 flex flex-col gap-2 bg-neutral-50 dark:bg-zinc-900 relative z-10 shrink-0 ${showConnectionOverlay || showChatLoadFailed ? 'invisible' : ''}`}
                    >
                      <div className="chat-transcript-column mx-auto flex flex-col gap-2">
                        {(hasPendingTransientApprovals || previewApproval) && (
                          <PermissionApprovalDock
                            parts={displayParts}
                            verification={verification}
                            chatId={currentChatId}
                            onDecision={handleToolApproval}
                          />
                        )}
                        {currentChatId && memoryChats.has(currentChatId) && (
                          <div
                            role="status"
                            className="px-2 text-xs text-neutral-500 dark:text-neutral-400"
                          >
                            {t('backgroundTasks.memoryProcessing')}
                          </div>
                        )}
                        {goalChatId === currentChatId &&
                          currentChatId !== FOCAL_CHAT_ID &&
                          !taskProgressInSidebar && (
                            <ChatChecklistStrip
                              key={currentChatId}
                              tasks={tasks}
                              running={subAgentLive || streamingForCurrentChat}
                              onAnswer={() => composerFocusRef.current?.focus()}
                            />
                          )}
                        {currentQueue && currentQueue.length > 0 && (
                          <QueuedMessages
                            items={currentQueue}
                            onSteer={steerQueuedMessage}
                            onRemove={removeQueuedMessage}
                            onClear={clearQueuedMessages}
                            onMove={moveQueuedMessage}
                            onEdit={editQueuedMessage}
                            onEditingChange={setEditingQueuedId}
                          />
                        )}
                        <ChatInputPanel
                          input={input}
                          setInput={setInput}
                          selectedFiles={selectedFiles}
                          handleFileSelect={handleFileSelect}
                          removeFile={removeFile}
                          uploadProgress={uploadProgress}
                          isUploading={isUploading}
                          fileError={fileError}
                          send={subAgentLive ? () => void steerSubAgentFromComposer() : send}
                          queue={queueMessage}
                          config={safeConfig}
                          setConfig={setConfig}
                          backendConfig={safeBackendConfig}
                          fileInputRef={fileInputRef}
                          textareaRef={textareaRef}
                          focusRef={composerFocusRef}
                          configReady={configReady}
                          streamingForCurrentChat={subAgentLive || streamingForCurrentChat}
                          stopStreaming={
                            subAgentLive ? () => void stopSubAgentFromComposer() : stopStreaming
                          }
                          stopInFlight={
                            subAgentLive ? stoppingSubAgentId === childTaskId : isStopping
                          }
                          modelSelectDropUp={true}
                          modelValue={safeConfig.model}
                          onModelChange={handleInputModelChange}
                          onRequestForkToEngine={(sel) => {
                            setForkError(null);
                            setPendingFork({
                              targetRuntime: sel.targetRuntime,
                              targetModel: sel.targetModel,
                              targetAcpAgentId: sel.targetAcpAgentId,
                              targetAcpAgentName: sel.targetAcpAgentName,
                              targetLabel: sel.targetLabel,
                            });
                          }}
                          onPaste={handlePaste}
                          onImageClick={setViewingImage}
                          currentChatId={currentChatId}
                          inputSuggestion={inputSuggestion}
                          voice={voice}
                          showScrollToBottom={showScrollButton}
                          scrollContainerRef={scrollContainerRef}
                          onScrollToBottom={scrollToBottom}
                          onFileMentionSelected={(mention) =>
                            setFileMentions((prev) => [
                              ...prev.filter((item) => item.name !== mention.name),
                              mention,
                            ])
                          }
                        />
                      </div>
                    </div>
                  )}
                </div>
              </ChatImageGallery>

              {peekChatId && (
                <ChatPeekPanel
                  key="chat-peek"
                  chatId={peekChatId}
                  title={
                    peekSummary?.title?.trim() ||
                    loadedChatMetadata[peekChatId]?.title?.trim() ||
                    (peekChatId.startsWith('subagent-') ? t('subAgents.title') : undefined)
                  }
                  projectName={peekSummary?.projectName}
                  maxWidthPx={peekMaxWidthPx}
                  onClose={closePeekChat}
                  onExpand={(chatId) => {
                    expandedPeek.current = chatId;
                    void switchToChat(chatId);
                  }}
                  renderChat={(chatId) => (
                    <ChatScopeProvider
                      key={chatId}
                      chatId={chatId}
                      fallback={(failed) => (
                        <p className="w-full pt-6 text-center text-xs text-neutral-400 dark:text-neutral-500">
                          {t(
                            failed
                              ? 'chatMessage.dispatch.peekError'
                              : 'chatMessage.dispatch.peekLoading'
                          )}
                        </p>
                      )}
                    >
                      <ScopedGoalTasks chatId={chatId}>
                        <ChatWindow embedded onPeekChild={openChild} onOpenNote={onOpenNote} />
                      </ScopedGoalTasks>
                    </ChatScopeProvider>
                  )}
                />
              )}

              {/* Right Sidebar */}
              {!embedded && (
                <RightSidebar
                  isOpen={isRightSidebarOpen && !peekChatId}
                  headerSlot={rightSidebarHeaderSlot}
                  onClose={() => onRightSidebarToggle(false)}
                  onOpen={() => onRightSidebarToggle(true)}
                  onTaskProgressShown={setTaskProgressInSidebar}
                  onWidthChange={onRightSidebarWidthChange}
                  maxWidthPx={rightSidebarMaxWidthPx}
                  wideContentDefaultWidthPx={rightSidebarWideDefaultWidthPx}
                  viewportWidthPx={viewportWidthPx}
                  forceFullView={rightSidebarForceFullView}
                  goal={goal}
                  tasks={tasks}
                  goalChatId={goalChatId}
                  kanban={kanban}
                  currentProjectName={
                    (
                      chats.find((c) => c.id === currentChatId) ??
                      pinnedChats.find((c) => c.id === currentChatId)
                    )?.projectName ?? null
                  }
                  currentProjectId={
                    (
                      chats.find((c) => c.id === currentChatId) ??
                      pinnedChats.find((c) => c.id === currentChatId)
                    )?.projectId ?? null
                  }
                  chatTitles={Object.fromEntries(
                    [...pinnedChats, ...chats].map((c) => [c.id, c.title])
                  )}
                  onOpenTask={handleOpenTask}

                  taskNavigationError={taskNavigationError}
                  onDismissTaskError={() => setTaskNavigationError(null)}
                  onTaskChat={async (chatId) => {
                    setTaskNavigationError(null);
                    if (showsRegent && chatId !== FOCAL_CHAT_ID) {
                      openPeekChat(chatId);
                      return true;
                    }
                    if (openBesideRegent(chatId)) return true;
                    try {
                      await loadChat(chatId, { throwOnError: true, validateBeforeSwitch: true });
                      return true;
                    } catch {
                      setTaskNavigationError(t('taskFlow.openError'));
                      return false;
                    }
                  }}
                  // Only an unsaved chat is "new". A saved chat whose messages are still
                  // loading must not count, or the sidebar collapses for a frame on every
                  // switch and re-expands once the transcript lands.
                  isNewChat={!currentChatId && safeMessages.length === 0 && !showTransientAssistant}
                  fileToPreview={sidebarFilePreview}
                  onClearFileToPreview={() => setSidebarFilePreview(null)}
                  onMaximizeFile={handleMaximizeFile}
                  canvas={canvas}
                  onCanvasDispatch={handleCanvasDispatch}
                  viewingSubAgentTaskId={viewingSubAgentTaskId}
                  onCloseSubAgent={() => setViewingSubAgentTaskId(null)}
                  onSelectSubAgent={handleOpenSubAgentSidebar}
                  currentChatId={currentChatId}
                  messages={safeMessages}
                  onOpenFile={handleFileClick}
                  forcedWebContextId={forcedWebContextId}
                  canvasRequestNonce={canvasRequestNonce}
                  canvasExpandNonce={canvasExpandNonce}
                  onClearForcedWebContext={() => setForcedWebContextId(null)}
                />
              )}
              {embedded && (
                <ChatPeekPopup
                  content={peekPopup}
                  onClose={() => setPeekPopup(null)}
                  canvas={canvas}
                  onCanvasDispatch={handleCanvasDispatch}
                  messages={safeMessages}
                />
              )}

              <ImageViewer src={viewingImage} onClose={() => setViewingImage(null)} />

              <FileViewer
                filePath={viewingFile?.path ?? null}
                fileName={viewingFile?.name ?? null}
                controlAnchor={viewingFile?.anchor}
                line={viewingFile?.line}
                snapshot={viewingFile?.snapshot}
                version={viewingFile?.version}
                chatId={currentChatId}
                onClose={() => setViewingFile(null)}
              />
            </div>
          </ToolDetailContext.Provider>
        </OpenChatContext.Provider>
      </OpenFileContext.Provider>
    </InlineSurfaceProvider>
  );
};
