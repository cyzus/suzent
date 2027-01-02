import type { Message } from '../types/api';
import { isIntermediateStepContent, splitAssistantContent } from './chatUtils';
import { lastReplyPart } from './toolContinuation';

/** A cached turn can end at a tool checkpoint while its reply finishes elsewhere. */
export function hasUnfinishedReply(messages: Message[] | undefined): boolean {
  if (!messages?.length) return false;
  let index = messages.length - 1;
  while (index >= 0 && messages[index].role === 'notice') index--;
  const last = messages[index];
  if (last?.role !== 'assistant') return false;
  if (!last.parts?.length) return isIntermediateStepContent(last.content, last.stepInfo);
  if (
    last.parts.some((part) => part.type === 'acp-permission' || part.state === 'approval-requested')
  )
    return false;
  const tail = lastReplyPart(last);
  return tail?.type === 'tool' || tail?.type === 'reasoning';
}

/**
 * Roles that open a new turn.
 *
 * The store and the server disagree on the label, not on the fact: a canvas
 * dispatch is appended locally as a `canvas_action` pill but persisted as a
 * plain `user` row, and cron/heartbeat runs come back as `system_triggered`.
 * All three prompt exactly one agent response, so all three have to advance
 * the counter — otherwise the same message lands in turn N locally and turn
 * N+1 on the server, which is precisely the misalignment this file exists to
 * prevent. `notice` is the odd one out: it is decoration, never a prompt.
 */
function startsTurn(message: Message): boolean {
  return (
    message.role === 'user' ||
    message.role === 'canvas_action' ||
    message.role === 'system_triggered'
  );
}

/**
 * A turn is everything the agent produced in response to one prompt, so its
 * index is simply how many prompts precede it. Comparing local and server
 * state only ever makes sense *within* one turn: these guards exist to hold
 * optimistic content while the backend catches up on the SAME turn, and
 * comparing the last assistant on each side compares two different messages
 * whenever one side already knows about a turn the other doesn't.
 */
function assistantForTurn(messages: Message[], turnIndex: number): Message | undefined {
  let turn = 0;
  let found: Message | undefined;
  for (const message of messages) {
    if (startsTurn(message)) {
      if (turn > turnIndex) break;
      turn += 1;
      continue;
    }
    if (turn === turnIndex && message.role === 'assistant') found = message;
  }
  return found;
}

function lastAssistantTurnIndex(messages: Message[]): number {
  let turn = 0;
  let lastAssistantTurn = -1;
  for (const message of messages) {
    if (startsTurn(message)) turn += 1;
    else if (message.role === 'assistant') lastAssistantTurn = turn;
  }
  return lastAssistantTurn;
}

/**
 * Pair up the assistant message the local store last wrote with the server's
 * assistant for that same turn.
 *
 * `server` being undefined while `local` is present means the server hasn't
 * written this turn yet — the one case where local content is genuinely newer.
 */
export function pairLastTurnAssistants(
  localMessages: Message[],
  serverMessages: Message[]
): { local?: Message; server?: Message; turnIndex: number } {
  const turnIndex = lastAssistantTurnIndex(localMessages);
  if (turnIndex < 0) return { turnIndex };
  return {
    local: assistantForTurn(localMessages, turnIndex),
    server: assistantForTurn(serverMessages, turnIndex),
    turnIndex,
  };
}

/**
 * Extract plain prose text from an assistant message, stripping out tool-call
 * and reasoning <details> blocks. Used to compare "real" content length.
 */
function extractProseContent(content: string): string {
  const blocks = splitAssistantContent(content);
  return blocks
    .filter((b) => b.type === 'markdown' || b.type === 'code')
    .map((b) => b.content)
    .join('')
    .trim();
}

/**
 * Keep optimistic local content when the server snapshot regresses to an
 * intermediate tool-only assistant message during postprocessing.
 *
 * Also protects against the case where the server has written tool blocks
 * (making the message look non-empty) but hasn't yet committed the final
 * prose reply — in that case the server message has no prose while the
 * optimistic local message has the full final answer.
 *
 * Both sides are read at the same turn. A snapshot that carries a turn the
 * local store has never seen is new information, not a regression.
 */
export function shouldKeepLocalAssistantContent(
  localMessages: Message[],
  serverMessages: Message[]
): boolean {
  const { local: localLastAssistant, server: serverLastAssistant } = pairLastTurnAssistants(
    localMessages,
    serverMessages
  );
  if (!localLastAssistant) return false;

  const localContent =
    typeof localLastAssistant.content === 'string' ? localLastAssistant.content.trim() : '';
  if (!localContent) return false;

  const localIsIntermediate = isIntermediateStepContent(localContent, localLastAssistant.stepInfo);
  if (localIsIntermediate) return false;

  if (!serverLastAssistant) return true;

  const serverContent =
    typeof serverLastAssistant.content === 'string' ? serverLastAssistant.content.trim() : '';
  const serverIsIntermediate = isIntermediateStepContent(
    serverContent,
    serverLastAssistant.stepInfo
  );
  if (serverIsIntermediate) return true;

  // Server message is non-empty and non-intermediate (contains some prose), but
  // may still be a partial/mid-postprocess snapshot where the final prose wasn't
  // fully committed yet.  Compare the prose-only portions: if local has substantial
  // prose and server has none (or far less), the backend is still catching up.
  const localProse = extractProseContent(localContent);
  const serverProse = extractProseContent(serverContent);
  if (localProse.length > 20 && serverProse.length < localProse.length * 0.5) {
    return true;
  }

  return false;
}

const LEGACY_DETAILS_RE = /<details\b([^>]*)>/g;

function extractDetailsAttr(attrs: string, name: string): string | undefined {
  const match = new RegExp(`\\b${name}="([^"]+)"`).exec(attrs);
  return match?.[1];
}

function collectApprovalStates(message: Message): {
  pendingIds: Set<string>;
  resolvedIds: Set<string>;
  hasUnidentifiedPending: boolean;
} {
  const pendingIds = new Set<string>();
  const resolvedIds = new Set<string>();
  let hasUnidentifiedPending = false;

  if (Array.isArray(message.parts) && message.parts.length > 0) {
    for (const part of message.parts) {
      if (part.type !== 'tool') continue;
      const id = part.toolCallId || part.approvalId;
      if (part.state === 'approval-requested') {
        if (id) pendingIds.add(id);
        else hasUnidentifiedPending = true;
      } else if (id) {
        resolvedIds.add(id);
      }
    }
    return { pendingIds, resolvedIds, hasUnidentifiedPending };
  }

  if (typeof message.content === 'string' && message.content.includes('<details')) {
    LEGACY_DETAILS_RE.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = LEGACY_DETAILS_RE.exec(message.content)) !== null) {
      const attrs = match[1];
      const state = extractDetailsAttr(attrs, 'data-approval-state');
      const id =
        extractDetailsAttr(attrs, 'data-tool-call-id') ||
        extractDetailsAttr(attrs, 'data-approval-id');
      if (state === 'pending') {
        if (id) pendingIds.add(id);
        else hasUnidentifiedPending = true;
      } else if (id) {
        resolvedIds.add(id);
      }
    }
  }

  return { pendingIds, resolvedIds, hasUnidentifiedPending };
}

/**
 * Guard against replacing locally-resolved approvals with a stale pending DB snapshot.
 *
 * Comparing only whether each side has *any* pending approval breaks multi-approval
 * turns: once the user answers approval #1 locally and the resumed run pauses on a
 * newer approval #2 in the same turn, the fresh server snapshot has a pending call
 * while the local cache does not. Matching by `toolCallId` rejects only snapshots
 * that still ask for an approval the user already answered, and accepts snapshots
 * carrying a newer pending call.
 */
export function shouldKeepLocallyResolvedApproval(
  localMessages: Message[],
  serverMessages: Message[]
): boolean {
  const { local, server } = pairLastTurnAssistants(localMessages, serverMessages);
  if (!local || !server) return false;

  const serverState = collectApprovalStates(server);
  if (serverState.pendingIds.size === 0 && !serverState.hasUnidentifiedPending) {
    return false;
  }

  const localState = collectApprovalStates(local);

  if (serverState.pendingIds.size > 0) {
    // A pending tool call unknown to the local store means the server advanced to
    // a newer approval pause in the same turn — accept the fresher snapshot.
    for (const id of serverState.pendingIds) {
      if (!localState.resolvedIds.has(id) && !localState.pendingIds.has(id)) {
        return false;
      }
    }
    // Reject only when at least one server-pending call is already resolved locally.
    for (const id of serverState.pendingIds) {
      if (localState.resolvedIds.has(id)) {
        return true;
      }
    }
    return false;
  }

  // Legacy unidentified pending markup with no tool/approval IDs.
  return localState.pendingIds.size === 0 && !localState.hasUnidentifiedPending;
}
