/**
 * Custom React hook for AG-UI protocol streaming.
 *
 * Replaces Vercel AI SDK's useChat with a lightweight SSE client
 * that parses AG-UI events and builds up parts-based state.
 */
import { useState, useCallback, useEffect, useRef } from 'react';
import type { A2UISurface } from '../types/a2ui';
import type {
  AGUIPart,
  AcpPermissionRequest,
  ApprovalRememberScope,
  ModelRecoveryNotice,
} from '../types/agui';
import type { CitationSource } from '../lib/streamEvents';
import { LiveSpeechTracker } from '../lib/liveSpeech';
import { recoverableStream, type StreamCursor } from '../lib/recoverableStream';

// ── Types ────────────────────────────────────────────────────────────
export type AGUIStatus = 'idle' | 'submitted' | 'streaming' | 'error';
export type { AGUIPart, AcpPermissionRequest, ApprovalRememberScope };

interface UseAGUIOptions {
  url: string;
  onFinish?: (parts: AGUIPart[], persistence?: { confirmed: boolean }) => void | Promise<void>;
  onCustomEvent?: (name: string, value: unknown) => void;
  onMarkDeferred?: (surfaceId: string) => void;
  onSpeechResult?: (chatId: string, part: AGUIPart) => void;
  onError?: (error: Error, parts: AGUIPart[]) => void;
}

interface UseAGUIReturn {
  parts: AGUIPart[];
  status: AGUIStatus;
  error: string | undefined;
  sendMessage: (
    body: Record<string, unknown>,
    opts?: {
      urlOverride?: string;
      onStreamStart?: (replacedRun: boolean) => void;
      /** When the attached run began, per the backend, on every reset replay. */
      onRunStartedAt?: (startedAtMs: number) => void;
      seedParts?: AGUIPart[];
      resumeCursor?: StreamCursor;
      baseParts?: AGUIPart[];
    }
  ) => Promise<boolean>;
  stop: () => void;
  /** Abort the active stream without triggering onFinish (used on chat switch) */
  stopSilently: () => void;
  /** Read the current parts synchronously (e.g. to snapshot before switching chats) */
  getParts: () => AGUIPart[];
  getCursor: () => StreamCursor | undefined;
  /**
   * The run the live stream is on, so a caller can name it back to the backend
   * (a stop that names its run cannot cancel the turn that replaced it). Falls
   * back to the token this client minted for the turn, which is all there is
   * between asking for a turn and seeing its first protocol frame.
   */
  getRunId: () => string | undefined;
  /**
   * Name the turn about to be asked for, and return that name to put in the
   * request body. Callers that POST a turn themselves (/chat/send and friends)
   * must call this, or a stop raised before the first frame has no run to name.
   */
  mintRunToken: (chatId?: string) => string;
  retireRunToken: (token?: string) => void;
  /**
   * The run's name, waiting up to `timeoutMs` for the stream to supply one.
   * Re-attaching to a turn this client did not ask for (a reload, a chat
   * switch, a server-started turn) is the case that has to wait: Stop goes live
   * with the reconnect, but the run only has a name once its first frame
   * arrives. Resolves undefined if none arrives in time.
   */
  waitForRunId: (timeoutMs?: number) => Promise<string | undefined>;
  /**
   * Resolves once the request that starts a turn here has been answered -- the
   * point from which the backend knows the run a stop would name. Turns started
   * through this hook rather than through a POST of the caller's own (a
   * heartbeat "Run Now", a canvas action) have no other registration signal, and
   * Stop goes live the moment they are asked for. Resolves immediately when no
   * start is outstanding, and never rejects.
   */
  whenStartRegistered: () => Promise<void>;
  clearParts: () => void;
  /**
   * Restore saved parts directly (e.g. after a page refresh) without starting a
   * new stream. Used to re-display pending tool-approval dialogs from sessionStorage.
   */
  restorePartsFromSeed: (seed: AGUIPart[]) => void;
  /** Remove an inline A2UI surface part by surface id (e.g. after ask_question is answered) */
  removeInlineSurface: (surfaceId: string) => void;
  /** Optimistically resolve a tool approval (instantly updates UI before backend responds) */
  resolveApproval: (
    approvalId: string,
    approved: boolean,
    opts?: { scope?: 'once' | 'session' | 'global'; actionId?: string }
  ) => void;
  /** Number of tool approvals still awaiting user decision */
  pendingApprovalCount: number;
  /** Record a user's approval decision; returns true when all pending approvals are decided */
  addApprovalDecision: (
    approvalId: string,
    toolCallId: string,
    approved: boolean,
    remember?: ApprovalRememberScope,
    toolName?: string,
    args?: Record<string, unknown> | null,
    actionId?: string,
    feedback?: string
  ) => boolean;
  /** Get accumulated approval decisions and clear the buffer */
  consumeApprovalDecisions: () => Array<{
    approvalId: string;
    toolCallId: string;
    approved: boolean;
    remember?: ApprovalRememberScope;
    toolName?: string;
    args?: Record<string, unknown> | null;
    actionId?: string;
    feedback?: string;
  }>;
}

// ── SSE Parser ───────────────────────────────────────────────────────

interface ParsedSSEEvent {
  type: string;
  data: Record<string, unknown>;
}

// ── Event Processor ──────────────────────────────────────────────────

function stringifyContent(raw: unknown): string {
  if (typeof raw === 'string') return raw;
  if (raw == null) return '';
  try {
    return JSON.stringify(raw, null, 2);
  } catch {
    // Fallback for circular or non-serializable values.
    return String(raw);
  }
}

function findLastToolPartIndex(parts: AGUIPart[], toolCallId: string): number {
  for (let index = parts.length - 1; index >= 0; index -= 1) {
    if (parts[index].type === 'tool' && parts[index].toolCallId === toolCallId) {
      return index;
    }
  }
  return -1;
}

/**
 * The parts a stream batch applies its events to.
 *
 * A reset batch replays its run from the start, so it rebuilds rather than
 * appends. A resume after approval is a new run: its replay holds only what
 * happened since the approval, so the suspended run's parts -- the approved
 * call's args and permission decision, the steps before it -- are passed as
 * *baseParts* and kept under the replay instead of being wiped by it.
 */
/**
 * What to show the moment a probe attaches to a run, before its snapshot lands.
 *
 * A long run's snapshot can take seconds to serialize, send and replay. Until
 * it does, an empty buffer reads as "nothing streamed yet" and the reply slot
 * plays the opening assembly-line animation again -- on every switch back to a
 * running chat. The parts this client was already showing for that run are
 * the better placeholder; the snapshot's reset replaces them.
 */
export function partsOnAttach(
  isProbe: boolean,
  current: AGUIPart[],
  seedParts: AGUIPart[] | undefined
): AGUIPart[] | null {
  if (!isProbe || current.length > 0 || !seedParts?.length) return null;
  return seedParts.map((part) => ({ ...part }));
}

export function partsForBatch(
  reset: boolean,
  current: AGUIPart[],
  baseParts: AGUIPart[] = []
): AGUIPart[] {
  return reset ? baseParts.map((part) => ({ ...part })) : [...current];
}

/** A run that ended in error, carrying the backend's failure code when it sent one. */
export class RunError extends Error {
  readonly code?: string;

  constructor(message: string, code?: string) {
    super(message);
    this.name = 'RunError';
    this.code = code;
  }
}

/**
 * Remove the trailing parts of a model response that broke off.
 *
 * A response hands its tool calls over only once it is complete, so a broken
 * one ends in text, reasoning and calls that never ran.
 */
export function dropUnfinishedResponse(parts: AGUIPart[]): void {
  while (parts.length > 0) {
    const last = parts[parts.length - 1];
    const unfinishedCall = last.type === 'tool' && last.state === 'running' && !last.output;
    if (last.type !== 'text' && last.type !== 'reasoning' && !unfinishedCall) return;
    parts.pop();
  }
}

export function processEvent(
  event: ParsedSSEEvent,
  parts: AGUIPart[],
  onCustomEvent?: (name: string, value: unknown) => void,
  onMarkDeferred?: (surfaceId: string) => void
): { parts: AGUIPart[]; error?: string; errorCode?: string } {
  const { type, data } = event;
  // Clone parts array for immutable update
  const next = [...parts];

  switch (type) {
    case 'TEXT_MESSAGE_START': {
      next.push({
        type: 'text',
        text: '',
        messageId: data.messageId as string,
      });
      break;
    }

    case 'TEXT_MESSAGE_CONTENT': {
      const msgId = data.messageId as string;
      const delta = (data.delta as string) || '';
      const last = next[next.length - 1];
      if (last && last.type === 'text' && (!last.messageId || last.messageId === msgId)) {
        next[next.length - 1] = { ...last, messageId: msgId, text: (last.text || '') + delta };
      } else {
        // When an ACP or multi-step turn emits tool calls or reasoning after
        // the initial empty TEXT_MESSAGE_START shell, reuse the empty leading
        // shell if nothing was ever written to it, or start a new trailing text
        // part so prose spoken after tools appears below the ActivityRail!
        let emptyIdx = -1;
        for (let i = next.length - 1; i >= 0; i--) {
          if (next[i].type === 'text' && next[i].messageId === msgId && !next[i].text) {
            emptyIdx = i;
            break;
          }
        }
        if (emptyIdx >= 0) {
          next.splice(emptyIdx, 1);
        }
        next.push({
          type: 'text',
          text: delta,
          messageId: msgId,
        });
      }
      break;
    }

    case 'TEXT_MESSAGE_END':
      // No-op: text already accumulated
      break;

    // AG-UI renamed the thinking family to REASONING_* in ag-ui-protocol
    // 0.1.13. pydantic-ai emits whichever family the negotiated version calls
    // for, so both have to map onto the same reasoning part -- when only the
    // legacy names were handled, every reasoning event from the new family was
    // dropped and the message sat in its "thinking" state, hiding the whole
    // stream, until the first answer token arrived.
    case 'THINKING_START':
    case 'THINKING_TEXT_MESSAGE_START':
    case 'REASONING_START':
    case 'REASONING_MESSAGE_START': {
      // Only push a new reasoning part if the last one isn't an empty reasoning part
      const lastPart = next[next.length - 1];
      if (
        !lastPart ||
        lastPart.type !== 'reasoning' ||
        (lastPart.text && lastPart.text.length > 0)
      ) {
        next.push({ type: 'reasoning', text: '' });
      }
      break;
    }

    // REASONING_MESSAGE_CHUNK is the new family's combined start+content
    // event, so it has to open a part when none is streaming yet.
    case 'THINKING_TEXT_MESSAGE_CONTENT':
    case 'REASONING_MESSAGE_CONTENT':
    case 'REASONING_MESSAGE_CHUNK': {
      const delta = (data.delta as string) || '';
      let appended = false;
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].type === 'reasoning') {
          next[i] = { ...next[i], text: (next[i].text || '') + delta };
          appended = true;
          break;
        }
      }
      if (!appended) next.push({ type: 'reasoning', text: delta });
      break;
    }

    // REASONING_ENCRYPTED_VALUE carries the provider's opaque reasoning blob
    // for history replay, so it has nothing displayable either.
    case 'THINKING_TEXT_MESSAGE_END':
    case 'THINKING_END':
    case 'REASONING_MESSAGE_END':
    case 'REASONING_END':
    case 'REASONING_ENCRYPTED_VALUE':
      // No-op
      break;

    case 'TOOL_CALL_START': {
      const tcStartId = data.toolCallId as string;
      // On resume after approval the backend replays TOOL_CALL_START for the
      // same toolCallId.  Update the existing part in-place so we don't create
      // a duplicate that ends up receiving the result while the original stays
      // in a perpetual "running" state with no output.
      let existingStartIdx = -1;
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].type === 'tool' && next[i].toolCallId === tcStartId) {
          existingStartIdx = i;
          break;
        }
      }
      if (existingStartIdx >= 0) {
        const existingOutput = next[existingStartIdx].output;
        next[existingStartIdx] = {
          ...next[existingStartIdx],
          toolName: (data.toolCallName as string) || next[existingStartIdx].toolName,
          // Keep existing args visible during approval/resume. If the backend
          // replays TOOL_CALL_ARGS, the first replay delta replaces these args
          // below; if it only sends the result, file renderers still have path/content.
          args: next[existingStartIdx].args || '',
          argsReplayPending: Boolean(next[existingStartIdx].args),
          state: 'running',
          // Keep any already-received output to avoid losing it on replayed starts.
          output: existingOutput,
          approvalId: undefined,
        };
      } else {
        next.push({
          type: 'tool',
          toolCallId: tcStartId,
          toolName: data.toolCallName as string,
          args: '',
          state: 'running',
        });
      }
      break;
    }

    case 'TOOL_CALL_ARGS': {
      const tcId = data.toolCallId as string;
      const delta = (data.delta as string) || '';
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].type === 'tool' && next[i].toolCallId === tcId) {
          next[i] = next[i].argsReplayPending
            ? { ...next[i], args: delta, argsReplayPending: false }
            : { ...next[i], args: (next[i].args || '') + delta };
          break;
        }
      }
      break;
    }

    case 'TOOL_CALL_END':
      // No-op: args are complete
      break;

    case 'TOOL_CALL_RESULT': {
      const tcId = data.toolCallId as string;
      const raw = data.content ?? data.output ?? data.result ?? '';
      const content = stringifyContent(raw);
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].type === 'tool' && next[i].toolCallId === tcId) {
          next[i] = { ...next[i], output: content, state: 'completed', argsReplayPending: false };
          break;
        }
      }
      break;
    }

    case 'CUSTOM': {
      const name = data.name as string;
      const value = data.value;

      if (name === 'shell_output_delta') {
        const update = value as { toolCallId?: string; stream?: string; delta?: string };
        const index = update.toolCallId ? findLastToolPartIndex(next, update.toolCallId) : -1;
        if (index >= 0 && next[index].state !== 'completed' && typeof update.delta === 'string') {
          const prefix = update.stream === 'stderr' ? '[stderr]\n' : '';
          next[index] = {
            ...next[index],
            output: (next[index].output || '') + prefix + update.delta,
          };
        }
      } else if (name === 'tool_permission_decision') {
        const decision = value as NonNullable<AGUIPart['permissionDecision']>;
        const tcId = decision.toolCallId;
        const existingIndex = findLastToolPartIndex(next, tcId);
        if (existingIndex >= 0) {
          next[existingIndex] = {
            ...next[existingIndex],
            toolName: decision.toolName || next[existingIndex].toolName,
            permissionDecision: decision,
          };
        } else {
          next.push({
            type: 'tool',
            toolCallId: tcId,
            toolName: decision.toolName || 'unknown',
            args: '',
            state: 'running',
            permissionDecision: decision,
          });
        }
      } else if (name === 'code_mode_call') {
        // Sent just before the call starts, so the part exists and its
        // TOOL_CALL_START keeps the link.
        const link = value as { toolCallId?: string; parentToolCallId?: string };
        if (link.toolCallId && findLastToolPartIndex(next, link.toolCallId) < 0) {
          next.push({
            type: 'tool',
            toolCallId: link.toolCallId,
            toolName: 'unknown',
            args: '',
            state: 'running',
            parentToolCallId: link.parentToolCallId,
          });
        }
      } else if (name === 'tool_call_outcome') {
        const outcome = value as { toolCallId?: string; outcome?: AGUIPart['outcome'] };
        const existingIndex = outcome.toolCallId
          ? findLastToolPartIndex(next, outcome.toolCallId)
          : -1;
        if (existingIndex >= 0) {
          next[existingIndex] = { ...next[existingIndex], outcome: outcome.outcome };
        }
      } else if (name === 'tool_permission_resolution') {
        const resolution = value as NonNullable<AGUIPart['permissionResolution']>;
        const tcId = resolution.toolCallId;
        const existingIndex = findLastToolPartIndex(next, tcId);
        if (existingIndex >= 0) {
          const existing = next[existingIndex];
          // The decision is final here, while the call's own result can be a
          // long command away: stop asking now rather than when it finishes.
          const answered = existing.state === 'approval-requested' && !existing.output;
          next[existingIndex] = {
            ...existing,
            toolName: resolution.toolName || existing.toolName,
            permissionResolution: resolution,
            ...(answered
              ? {
                  state: resolution.behavior === 'deny' ? ('error' as const) : ('running' as const),
                  approvalId: undefined,
                }
              : {}),
          };
        } else {
          next.push({
            type: 'tool',
            toolCallId: tcId,
            toolName: resolution.toolName || 'unknown',
            args: '',
            state: 'running',
            permissionResolution: resolution,
          });
        }
      } else if (name === 'acp.permission_request') {
        // An external ACP agent is blocked waiting for a decision. Surface it
        // as its own part; it is answered via the ACP endpoint, not the native
        // resume_approvals flow.
        const req = value as AcpPermissionRequest;
        if (req?.requestId) {
          const existing = next.findIndex((p) => p.acpPermission?.requestId === req.requestId);
          if (existing >= 0) next[existing] = { ...next[existing], acpPermission: req };
          else next.push({ type: 'acp-permission', acpPermission: req });
        }
      } else if (name === 'incoming_message') {
        const incoming = value as { content?: string; persisted?: boolean };
        if (incoming?.content) {
          next.push({
            type: 'incoming-message',
            text: incoming.content,
            ...(incoming.persisted ? { persisted: true } : {}),
          });
        }
      } else if (name === 'model_recovery') {
        // The request failed and is being sent again; the reply it was
        // streaming starts over, so its fragment would otherwise show twice.
        dropUnfinishedResponse(next);
        const notice = value as Partial<ModelRecoveryNotice> | null;
        if (notice && typeof notice.attempt === 'number') {
          next.push({
            type: 'model-notice',
            modelNotice: {
              attempt: notice.attempt,
              maxAttempts: Number(notice.maxAttempts) || notice.attempt,
              reason: String(notice.reason || 'unknown'),
              detail: typeof notice.detail === 'string' ? notice.detail : undefined,
              delaySeconds:
                typeof notice.delaySeconds === 'number' ? notice.delaySeconds : undefined,
            },
          });
        }
      } else if (name === 'acp.session_reset') {
        const notice = value as Record<string, unknown>;
        next.push({
          type: 'acp-notice',
          acpNotice: {
            kind: 'session_reset',
            agentId: notice.agentId as string | undefined,
            requestedSessionId: notice.requestedSessionId as string | undefined,
            sessionId: notice.sessionId as string | undefined,
            reason: notice.reason as string | undefined,
          },
        });
      } else if (name === 'tool_approval_request') {
        const approval = value as Record<string, unknown>;
        const tcId = approval.toolCallId as string;
        const approvalId = approval.approvalId as string;
        let found = false;
        for (let i = next.length - 1; i >= 0; i--) {
          if (next[i].type === 'tool' && next[i].toolCallId === tcId) {
            next[i] = {
              ...next[i],
              state: 'approval-requested',
              approvalId,
              permission: approval.decision as AGUIPart['permission'],
              // Fill in name/args if not yet present (approval may arrive before tool_call_start)
              toolName: (approval.toolName as string) || next[i].toolName || 'unknown',
              args:
                next[i].args ||
                (approval.args
                  ? typeof approval.args === 'string'
                    ? approval.args
                    : JSON.stringify(approval.args, null, 2)
                  : ''),
            };
            found = true;
            break;
          }
        }
        if (!found) {
          // Tool call part not yet seen; create one
          next.push({
            type: 'tool',
            toolCallId: tcId,
            toolName: (approval.toolName as string) || 'unknown',
            args: approval.args
              ? typeof approval.args === 'string'
                ? (approval.args as string)
                : JSON.stringify(approval.args, null, 2)
              : '',
            state: 'approval-requested',
            approvalId,
            permission: approval.decision as AGUIPart['permission'],
          });
        }
      } else if (name === 'tool_approval_result') {
        const resultData = value as Record<string, unknown>;
        const tcId = resultData.toolCallId as string;
        const toolName = (resultData.toolName as string) || 'unknown';
        const raw = resultData.output ?? resultData.content ?? resultData.result ?? '';
        const output = stringifyContent(raw);
        let found = false;
        for (let i = next.length - 1; i >= 0; i--) {
          if (next[i].type === 'tool' && next[i].toolCallId === tcId) {
            next[i] = {
              ...next[i],
              toolName: (resultData.toolName as string) || next[i].toolName || 'unknown',
              state: resultData.status === 'executed' ? 'completed' : 'error',
              output,
              argsReplayPending: false,
              approvalId: undefined, // clear approval badge
            };
            found = true;
            break;
          }
        }
        if (!found) {
          // Fallback: the toolCallId can differ between the streamed
          // TOOL_CALL_START and the deferred recovery result (auto-approved tools
          // run through the deferred path), so match by name on a tool still
          // awaiting a result — 'approval-requested' OR 'running' with no output.
          // Only do this when there is exactly ONE such candidate: with multiple
          // parallel same-name tools, name-matching is ambiguous and could attach
          // this result to the wrong tool's part. When ambiguous, fall through to
          // pushing a new part — a correct extra block beats a corrupted one.
          const candidateIdxs: number[] = [];
          for (let i = next.length - 1; i >= 0; i--) {
            const p = next[i];
            if (
              p.type === 'tool' &&
              (p.toolName || 'unknown') === toolName &&
              (p.state === 'approval-requested' || (p.state === 'running' && !p.output))
            ) {
              candidateIdxs.push(i);
            }
          }
          if (candidateIdxs.length === 1) {
            const i = candidateIdxs[0];
            const p = next[i];
            next[i] = {
              ...p,
              toolCallId: p.toolCallId || tcId,
              state: resultData.status === 'executed' ? 'completed' : 'error',
              output,
              argsReplayPending: false,
              approvalId: undefined,
            };
            found = true;
          }
        }
        if (!found) {
          // Recovery event may arrive even when the original tool part is missing.
          next.push({
            type: 'tool',
            toolCallId: tcId,
            toolName,
            output,
            state: resultData.status === 'executed' ? 'completed' : 'error',
            approvalId: undefined,
          });
        }
      } else if (name === 'tool_display') {
        // Rich display data for a tool result
        const display = value as Record<string, unknown>;
        const tcId = display.toolCallId as string;
        for (let i = next.length - 1; i >= 0; i--) {
          if (next[i].type === 'tool' && next[i].toolCallId === tcId) {
            next[i] = { ...next[i], displayData: display };
            break;
          }
        }
      } else if (name === 'citation_sources') {
        // Citable sources registered during this run. Stored as a single part so
        // they travel with the message (persist + reload) and so badges can
        // resolve src ids to titles/urls. Merge in case the event fires twice.
        const payload = value as { sources?: CitationSource[] };
        const incoming = Array.isArray(payload?.sources) ? payload.sources : [];
        if (incoming.length > 0) {
          const idx = next.findIndex((p) => p.type === 'citation-sources');
          if (idx >= 0) {
            const existing = next[idx].citationSources || [];
            const byId = new Map(existing.map((s) => [s.id, s]));
            for (const s of incoming) byId.set(s.id, s);
            next[idx] = { ...next[idx], citationSources: Array.from(byId.values()) };
          } else {
            next.push({ type: 'citation-sources', citationSources: incoming });
          }
        }
      } else if (name === 'a2ui.resolved') {
        const resolved = value as { surfaceId?: string };
        return {
          parts: next.filter(
            (part) => part.type !== 'a2ui' || part.surface?.id !== resolved.surfaceId
          ),
        };
      } else if (name === 'a2ui.render') {
        const raw = value as A2UISurface | null;
        if (!raw || typeof raw !== 'object') break;
        const surface: A2UISurface = { ...raw, rev: raw.rev ?? Date.now() };
        // A canvas surface still leaves a part in the message: a pointer the
        // user can reopen it from once the side panel has moved on.
        if (surface.target === 'canvas') onCustomEvent?.(name, value);
        // Re-rendering within one turn updates the part in place, so live
        // progress ticks instead of stacking copies down the message.
        const existing = next.findIndex((p) => p.type === 'a2ui' && p.surface?.id === surface.id);
        if (existing >= 0) next[existing] = { ...next[existing], surface };
        else next.push({ type: 'a2ui', surface });
        if (surface.deferred && surface.id) onMarkDeferred?.(surface.id);
      } else {
        // Forward other custom events (plan_refresh, usage_update, etc.)
        onCustomEvent?.(name, value);
      }
      break;
    }

    case 'RUN_ERROR': {
      // A user stop arrives on this frame, but it is an expected ending: the
      // backend keeps the partial reply and persists it, then closes the
      // stream with STREAM_END{persisted:true}. Reporting it as an error
      // would abandon the stream just short of that confirmation.
      if (data.code === 'stream_stopped') break;
      return {
        parts: next,
        error: (data.message as string) || 'Unknown error',
        errorCode: typeof data.code === 'string' ? data.code : undefined,
      };
    }

    case 'error': {
      const message = data.message ?? data.data ?? data.error;
      return {
        parts: next,
        error: typeof message === 'string' && message ? message : 'Unknown error',
      };
    }

    case 'RUN_STARTED':
    case 'RUN_FINISHED':
      // No-op: status managed by fetch lifecycle
      break;

    default:
      // Ignore unknown event types (forward-compatible)
      break;
  }

  return { parts: next };
}

// ── Hook ─────────────────────────────────────────────────────────────

export function useAGUI(options: UseAGUIOptions): UseAGUIReturn {
  const [parts, setParts] = useState<AGUIPart[]>([]);
  const [status, setStatus] = useState<AGUIStatus>('idle');
  const [error, setError] = useState<string | undefined>();
  const abortRef = useRef<AbortController | null>(null);
  // Attempts abandoned without finalizing: stopped silently on a chat switch,
  // or replaced by a newer attempt. The backend persists their content, so the
  // frontend must NOT run onFinish for them, which would misroute their parts
  // into whatever chat is now being viewed. Keyed by controller rather than a
  // single flag, so a silent stop that lands on no live attempt cannot linger
  // and swallow the finish of the next one.
  const silentAbortsRef = useRef<WeakSet<AbortController>>(new WeakSet());
  // Keep a ref to latest parts so onFinish gets the final value
  const partsRef = useRef<AGUIPart[]>([]);
  // The run the live stream is on; cleared when a new one starts.
  const runIdRef = useRef<string | undefined>(undefined);
  const cursorRef = useRef<StreamCursor | undefined>(undefined);
  const getCursor = useCallback(() => cursorRef.current, []);
  // The name this client gave the turn it last asked for. The backend stores it
  // on the run's replay, so a stop can name the run before the stream has told
  // us the run_id the backend assigned it.
  const clientRunTokenRef = useRef<string | undefined>(undefined);
  // The chat that token was minted for. A probe attaching to the same chat is
  // almost always attaching to the very turn this client just asked for, so the
  // name it already has is the right one to keep.
  const clientRunTokenChatRef = useRef<string | undefined>(undefined);
  // Resolved when the outstanding start has been answered, one way or another.
  const startRegistrationRef = useRef<Promise<void>>(Promise.resolve());
  // Publishing a token delta straight to React state re-renders the whole chat
  // view; at streaming rates that starves the main thread and scrolling crawls.
  // `publishParts` keeps `partsRef` exact and synchronous but coalesces the
  // render into one update per frame. Never copy rendered state back into
  // the buffer: a concurrent render can lag behind the applied cursor.
  const flushFrameRef = useRef<number | null>(null);

  const cancelPartsFlush = useCallback(() => {
    if (flushFrameRef.current !== null) {
      cancelAnimationFrame(flushFrameRef.current);
      flushFrameRef.current = null;
    }
  }, []);

  /**
   * Record the newest parts. Renders are batched to the next animation frame
   * unless `immediate`, which every terminal path (error, finish, abort) uses so
   * the last state of a turn is never left sitting in a cancelled frame.
   */
  const publishParts = useCallback(
    (next: AGUIPart[], immediate = false) => {
      partsRef.current = next;
      if (immediate) {
        cancelPartsFlush();
        setParts(next);
        return;
      }
      if (flushFrameRef.current !== null) return;
      flushFrameRef.current = requestAnimationFrame(() => {
        flushFrameRef.current = null;
        setParts(partsRef.current);
      });
    },
    [cancelPartsFlush]
  );

  useEffect(() => cancelPartsFlush, [cancelPartsFlush]);

  // Pending approval tracking
  const [pendingApprovalCount, setPendingApprovalCount] = useState(0);
  const pendingApprovalCountRef = useRef(0);
  const approvalDecisionsRef = useRef<
    Array<{
      approvalId: string;
      toolCallId: string;
      approved: boolean;
      remember?: ApprovalRememberScope;
      toolName?: string;
      args?: Record<string, unknown> | null;
      actionId?: string;
      feedback?: string;
    }>
  >([]);

  // Stable refs for callbacks to avoid re-creating sendMessage
  const optionsRef = useRef(options);
  optionsRef.current = options;

  const clearParts = useCallback(() => {
    cursorRef.current = undefined;
    publishParts([], true);
  }, [publishParts]);

  const setPendingApprovalCountSync = useCallback((count: number) => {
    pendingApprovalCountRef.current = count;
    setPendingApprovalCount((prev) => (prev === count ? prev : count));
  }, []);

  const resetApprovalTracking = useCallback(() => {
    setPendingApprovalCountSync(0);
    approvalDecisionsRef.current = [];
  }, [setPendingApprovalCountSync]);

  const removeInlineSurface = useCallback(
    (surfaceId: string) => {
      publishParts(
        partsRef.current.filter(
          (p) => !(p.type === 'a2ui' && (p.surface as A2UISurface)?.id === surfaceId)
        ),
        true
      );
    },
    [publishParts]
  );

  const stop = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  // Abort the active stream WITHOUT triggering onFinish. Used when navigating
  // away from a live background stream — the backend keeps producing and
  // persists the result, so the frontend discards its transient parts instead
  // of finalizing them into the (now different) currently-viewed chat.
  const stopSilently = useCallback(() => {
    const controller = abortRef.current;
    if (!controller) return;
    silentAbortsRef.current.add(controller);
    controller.abort();
  }, []);

  const getParts = useCallback(() => partsRef.current, []);
  const getRunId = useCallback(() => runIdRef.current ?? clientRunTokenRef.current, []);
  const waitForRunId = useCallback(async (timeoutMs = 2000) => {
    const deadline = Date.now() + timeoutMs;
    while (!runIdRef.current && !clientRunTokenRef.current && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
    return runIdRef.current ?? clientRunTokenRef.current;
  }, []);
  // Forget the name this client minted. A token outlives its usefulness the
  // moment the turn it named is over or was never accepted, and a probe that
  // reattaches to the same chat would otherwise hand a stop that dead name --
  // answered with 409, which the client reads as "already stopped" while the
  // turn actually running keeps going.
  const retireRunToken = useCallback((token?: string) => {
    if (token !== undefined && clientRunTokenRef.current !== token) return;
    clientRunTokenRef.current = undefined;
    clientRunTokenChatRef.current = undefined;
  }, []);

  const mintRunToken = useCallback((chatId?: string) => {
    const token =
      globalThis.crypto?.randomUUID?.() ??
      `run-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    clientRunTokenRef.current = token;
    clientRunTokenChatRef.current = chatId;
    runIdRef.current = undefined;
    return token;
  }, []);

  const whenStartRegistered = useCallback(() => startRegistrationRef.current, []);

  const restorePartsFromSeed = useCallback(
    (seed: AGUIPart[]) => {
      publishParts(seed, true);
      setStatus('idle');
      const approvalCount = seed.filter(
        (p) => p.type === 'tool' && p.state === 'approval-requested'
      ).length;
      setPendingApprovalCountSync(approvalCount);
    },
    [publishParts, setPendingApprovalCountSync]
  );

  // Optimistically update a tool part's state when user approves/denies
  // so buttons disappear instantly (no waiting for backend round-trip)
  const resolveApproval = useCallback(
    (
      approvalId: string,
      approved: boolean,
      opts?: { scope?: 'once' | 'session' | 'global'; actionId?: string }
    ) => {
      publishParts(
        partsRef.current.map((p) =>
          p.type === 'tool' && p.approvalId === approvalId
            ? {
                ...p,
                state: approved ? ('running' as const) : ('error' as const),
                approvalId: undefined,
                permissionResolution: p.permissionResolution ?? {
                  toolCallId: p.toolCallId || approvalId,
                  toolName: p.toolName || 'unknown',
                  behavior: approved ? ('allow' as const) : ('deny' as const),
                  source: 'user' as const,
                  actionId: opts?.actionId || 'legacy',
                  scope: opts?.scope || 'once',
                },
              }
            : p
        ),
        true
      );
    },
    [publishParts]
  );

  // Track pending approval count from parts
  const addApprovalDecision = useCallback(
    (
      approvalId: string,
      toolCallId: string,
      approved: boolean,
      remember?: ApprovalRememberScope,
      toolName?: string,
      args?: Record<string, unknown> | null,
      actionId?: string,
      feedback?: string
    ): boolean => {
      const nextDecision = {
        approvalId,
        toolCallId,
        approved,
        remember,
        toolName,
        args,
        actionId,
        feedback,
      };
      const existingIdx = approvalDecisionsRef.current.findIndex(
        (d) => d.approvalId === approvalId
      );
      if (existingIdx >= 0) {
        approvalDecisionsRef.current[existingIdx] = nextDecision;
      } else {
        approvalDecisionsRef.current.push(nextDecision);
      }
      const requiredDecisions = pendingApprovalCountRef.current;
      return requiredDecisions > 0 && approvalDecisionsRef.current.length >= requiredDecisions;
    },
    []
  );

  const consumeApprovalDecisions = useCallback(() => {
    const decisions = [...approvalDecisionsRef.current];
    resetApprovalTracking();
    return decisions;
  }, [resetApprovalTracking]);

  const sendMessage = useCallback(
    async (
      body: Record<string, unknown>,
      opts?: {
        urlOverride?: string;
        onStreamStart?: (replacedRun: boolean) => void;
        onRunStartedAt?: (startedAtMs: number) => void;
        seedParts?: AGUIPart[];
        resumeCursor?: StreamCursor;
        baseParts?: AGUIPart[];
      }
    ): Promise<boolean> => {
      const { url, onFinish, onCustomEvent, onMarkDeferred, onError } = optionsRef.current;
      const targetUrl = opts?.urlOverride ?? url;
      // For live-stream probes (urlOverride) we defer the state reset until we know
      // there is actually an active stream — this prevents every 204 probe from
      // clearing streaming parts that should stay visible.
      const isProbe = !!opts?.urlOverride;
      const resume = isProbe && opts.seedParts?.length ? opts.resumeCursor : undefined;
      cursorRef.current = undefined;
      const chatId = typeof body.chat_id === 'string' ? body.chat_id : undefined;
      // Name the turn before asking for it: the Stop button goes live now, not
      // when the first protocol frame arrives with the backend's run_id.
      //
      // A probe mints nothing: it re-attaches to a turn that already has a name.
      // It must drop the names of whatever turn was observed before, or a stop
      // would confidently name the wrong run -- except the name this client just
      // minted for this same chat, because the probe that follows a /chat/send,
      // retry, edit, steer or resume is attaching to that very turn. Dropping it
      // there would leave a stop with no run to name for as long as the first
      // snapshot takes, and an unnamed stop lands on whatever run is current --
      // which, after a redirect, is the replacement turn. A token kept past its
      // turn costs nothing: the backend answers a stop that names a run it no
      // longer has with 409 rather than stopping the wrong one.
      const requestBody = isProbe ? body : { ...body, client_run_token: mintRunToken(chatId) };
      if (isProbe) {
        runIdRef.current = undefined;
        if (!chatId || clientRunTokenChatRef.current !== chatId) {
          retireRunToken();
        }
      }
      // The name this attempt is attaching to. It is retired when this stream
      // ends -- the turn it named is over, so a later probe on the same chat
      // must not inherit it -- unless something newer has already replaced it,
      // which is what a steer does while this loop is still draining.
      const attachedToken = clientRunTokenRef.current;

      const speechTracker = new LiveSpeechTracker(isProbe, opts?.seedParts || partsRef.current);
      if (!isProbe) {
        // Normal send: reset immediately so the UI shows "submitted" while waiting.
        publishParts([], true);
        setError(undefined);
        setStatus('submitted');
        resetApprovalTracking();
      }

      // This hook holds one parts buffer, so it can only follow one stream. An
      // attempt still running here would keep folding its events into the
      // buffer the new one owns: with two chats streaming, one chat's tokens
      // would land in the other until a reload. Retire it silently first.
      const previous = abortRef.current;
      if (previous && !previous.signal.aborted) {
        silentAbortsRef.current.add(previous);
        previous.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;
      const isCurrent = () => abortRef.current === controller;

      // A turn asked for here registers its run when the backend answers this
      // request. Until then a stop has nothing to name, so publish the moment
      // that happens -- and settle it however this attempt ends, so a waiter is
      // never left holding a promise for a turn that never began.
      // Held locally, not on a ref: a later send installs its own promise while
      // this attempt is still draining, and this one must never resolve that.
      let registered: (() => void) | null = null;
      if (!isProbe) {
        startRegistrationRef.current = new Promise<void>((resolve) => {
          registered = resolve;
        });
      }
      const settleStartRegistration = () => {
        const resolve = registered;
        registered = null;
        resolve?.();
      };

      try {
        const liveUrl = isProbe ? targetUrl : targetUrl.replace(/\/chat$/, '/chat/live');
        const observeBody = isProbe ? requestBody : { chat_id: requestBody.chat_id, wait_ms: 8000 };
        let started = false;
        let baseParts = opts?.baseParts;
        for await (const batch of recoverableStream(
          liveUrl,
          observeBody,
          controller.signal,
          () => {
            if (controller.signal.aborted) return;
            const firstAttach = !started;
            if (!firstAttach) baseParts = undefined;
            started = true;
            settleStartRegistration();
            setError(undefined);
            resetApprovalTracking();
            // Deltas are valid only against the exact buffer captured with the cursor.
            const seeded = partsOnAttach(
              isProbe,
              firstAttach && resume ? [] : partsRef.current,
              firstAttach ? opts?.seedParts : undefined
            );
            if (firstAttach && resume) {
              runIdRef.current = resume.runId;
              cursorRef.current = resume;
            }
            if (seeded) publishParts(seeded, true);
            opts?.onStreamStart?.(!firstAttach);
            setStatus('streaming');
          },
          isProbe ? undefined : { url: targetUrl, body: requestBody },
          resume
        )) {
          // The generator can still hand over frames that were already
          // buffered when the abort landed; they belong to a stream that is no
          // longer followed and must not touch the shared buffer.
          if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError');
          runIdRef.current = batch.runId;
          if (batch.startedAtMs !== undefined) opts?.onRunStartedAt?.(batch.startedAtMs);
          let currentParts = partsForBatch(batch.reset, partsRef.current, baseParts);
          if (batch.reset) resetApprovalTracking();
          for (const data of batch.events) {
            const result = processEvent(
              { type: data.type, data },
              currentParts,
              onCustomEvent,
              onMarkDeferred
            );
            currentParts = result.parts;
            if (result.error) {
              publishParts(currentParts, true);
              throw new RunError(result.error, result.errorCode);
            }
          }
          for (const part of speechTracker.collect(currentParts, batch.runId, batch.reset)) {
            optionsRef.current.onSpeechResult?.(String(requestBody.chat_id || ''), part);
          }
          cursorRef.current = { runId: batch.runId, seq: batch.seq };
          publishParts(currentParts, batch.reset);
          setPendingApprovalCountSync(
            currentParts.filter(
              (part) =>
                part.type === 'tool' && part.state === 'approval-requested' && !!part.approvalId
            ).length
          );
        }
        if (started) {
          publishParts(partsRef.current, true);
          setStatus('idle');
          await onFinish?.(partsRef.current, { confirmed: true });
        }
        return started;
      } catch (err) {
        if ((err as Error).name === 'AbortError' || controller.signal.aborted) {
          // Silent stop (chat switch) or replaced by a newer attempt: discard
          // parts, never finalize, and leave the newer attempt's status alone.
          if (silentAbortsRef.current.has(controller)) {
            if (isCurrent()) setStatus('idle');
          } else {
            publishParts(partsRef.current, true);
            setStatus('idle');
            onFinish?.(partsRef.current);
          }
        } else {
          const errorMsg = (err as Error).message;
          setError(errorMsg);
          setStatus('error');
          onError?.(err as Error, partsRef.current);
        }
        return false;
      } finally {
        // Only a name this attempt actually carried: with no token of its own
        // there is nothing to retire, and clearing blindly would take the name
        // a steer minted while this loop was still draining.
        if (attachedToken) retireRunToken(attachedToken);
        // A start that never reached `onStart` -- refused, aborted, failed --
        // still has to release whoever is waiting on it.
        settleStartRegistration();
      }
    },
    [mintRunToken, publishParts, resetApprovalTracking, retireRunToken, setPendingApprovalCountSync]
  );

  return {
    parts,
    status,
    error,
    sendMessage,
    stop,
    stopSilently,
    getParts,
    getCursor,
    getRunId,
    mintRunToken,
    retireRunToken,
    waitForRunId,
    whenStartRegistered,
    clearParts,
    restorePartsFromSeed,
    removeInlineSurface,
    resolveApproval,
    pendingApprovalCount,
    addApprovalDecision,
    consumeApprovalDecisions,
  };
}
