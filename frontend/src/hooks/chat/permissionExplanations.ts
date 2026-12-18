/**
 * Full reasons for flagged tool calls, written while their approval card is
 * already on screen.
 *
 * The card first shows the decision model's short reason; the longer
 * explanation streams in over the event bus as `permission_explanation`
 * events, each carrying the text so far. A card shown after a reload reads
 * the finished reason from the chat's saved pending approvals instead.
 */
import { useSyncExternalStore } from 'react';
import { getChatPermissionState } from '../../lib/api';
import { subscribeToBusPayloads } from '../useEventBus';

export interface PermissionExplanation {
  text: string;
  done: boolean;
}

interface ExplanationEvent {
  event?: unknown;
  tool_call_id?: unknown;
  text?: unknown;
  done?: unknown;
}

const explanations = new Map<string, PermissionExplanation>();
const listeners = new Set<() => void>();
const checkedToolCalls = new Set<string>();
let unsubscribeBus: (() => void) | null = null;

function setExplanation(toolCallId: string, explanation: PermissionExplanation): void {
  explanations.set(toolCallId, explanation);
  listeners.forEach((listener) => listener());
}

export function applyExplanationEvent(payload: ExplanationEvent): void {
  if (payload?.event !== 'permission_explanation') return;
  if (typeof payload.tool_call_id !== 'string' || typeof payload.text !== 'string') return;
  const done = payload.done === true;
  // A finished explanation that came out empty leaves the short reason in place.
  if (done && !payload.text) {
    explanations.delete(payload.tool_call_id);
    listeners.forEach((listener) => listener());
    return;
  }
  setExplanation(payload.tool_call_id, { text: payload.text, done });
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  unsubscribeBus ??= subscribeToBusPayloads(applyExplanationEvent);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && unsubscribeBus) {
      unsubscribeBus();
      unsubscribeBus = null;
    }
  };
}

export function usePermissionExplanation(
  toolCallId: string | undefined
): PermissionExplanation | undefined {
  const read = (): PermissionExplanation | undefined =>
    toolCallId ? explanations.get(toolCallId) : undefined;
  return useSyncExternalStore(subscribe, read, read);
}

/** Fill in a reason finished while this window was not listening. */
export async function loadSavedExplanation(chatId: string, toolCallId: string): Promise<void> {
  if (checkedToolCalls.has(toolCallId) || explanations.has(toolCallId)) return;
  checkedToolCalls.add(toolCallId);
  try {
    const state = await getChatPermissionState(chatId);
    for (const approval of state.pendingApprovals) {
      const reason = approval.decision?.reason;
      if (
        approval.toolCallId &&
        approval.decision?.metadata?.explained === true &&
        typeof reason === 'string' &&
        reason &&
        !explanations.get(approval.toolCallId)
      ) {
        setExplanation(approval.toolCallId, { text: reason, done: true });
      }
    }
  } catch {
    checkedToolCalls.delete(toolCallId);
  }
}
