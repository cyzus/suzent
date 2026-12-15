/**
 * What each minimap tick stands for, and what its hover card says.
 *
 * A tick is one turn, read the way the chat shows it: the user's message (or
 * Regent passing it on) with the reply it got, or a background wake-up --
 * another chat's message, a scheduled task, goal mode, a restart -- with its
 * reply. Rows the chat folds away (repeats that got no answer, silent
 * replies, intermediate steps) get no tick of their own.
 */
import type { ChatOutlineEntry, Message } from '../../types/api';
import { formatMessageTime } from '../../lib/chatUtils';
import { formatCanvasActionSummary, parseCanvasAction } from '../../lib/canvasAction';
import { parseFocalRequest } from '../../lib/focalAgent';
import { buildMessageRenderPlan } from '../../lib/messageRenderPlan';
import { isQuietReply } from '../../lib/quietReply';
import {
  buildTriggerPlan,
  isSilentReply,
  parseTrigger,
  triggerPreview,
  type ParsedTrigger,
  type TriggerKind,
} from '../../lib/triggerRows';

export type ChatMinimapMessageTone = 'user' | 'assistant' | 'notice' | 'activity';

export interface ChatMinimapMarker {
  id: string;
  targetIndex: number;
  relatedIndices: number[];
  tone: ChatMinimapMessageTone;
  /** What started a background turn, e.g. "Scheduled task"; absent for the user's own turns. */
  kind?: string;
  triggerKind?: TriggerKind;
  title: string;
  /** Markdown, already trimmed to a preview. */
  snippet: string;
  meta: string[];
  /** Set for a turn that is not loaded yet: its raw end index, to load and jump to. */
  rawIndex?: number;
  /** Position in the whole conversation, for the accessible label. */
  number: number;
}

export interface MinimapLabels {
  user: string;
  assistant: string;
  notice: string;
  activity: string;
  yes: string;
  no: string;
  files: (count: number) => string;
  images: (count: number) => string;
  triggerKind: (kind: TriggerKind) => string;
  triggerGoal: string;
  triggerRestart: string;
  triggerOther: string;
}

const TITLE_MAX_CHARS = 72;
const SNIPPET_MAX_CHARS = 360;

const HIDDEN_BLOCKS: RegExp[] = [
  /<details[\s\S]*?<\/details>/g,
  /<div\s+data-a2ui="[^"]*"><\/div>/g,
  /<system-reminder>[\s\S]*?<\/system-reminder>/g,
  /<!--[\s\S]*?-->/g,
];

function stripHidden(content: string): string {
  let text = content;
  for (const pattern of HIDDEN_BLOCKS) text = text.replace(pattern, ' ');
  return text;
}

/** Markdown kept as markdown, cut to a preview without leaving a code fence open. */
export function previewMarkdown(
  content: string,
  labels?: Pick<MinimapLabels, 'yes' | 'no'>
): string {
  if (!content) return '';
  const canvasAction = parseCanvasAction(content);
  if (canvasAction) return formatCanvasActionSummary(canvasAction, labels);
  // A code block's chrome (language tab, line count) swamps a card this small;
  // its first line, inline, says what it was.
  let text = stripHidden(content)
    .replace(/```[^\n]*\n([\s\S]*?)(?:```|$)/g, (_, code: string) => {
      const lines = code.split('\n').filter((line) => line.trim());
      if (lines.length === 0) return ' ';
      const first = lines[0].trim().replace(/`/g, "'");
      return `\`${first}\`${lines.length > 1 ? ' …' : ''}`;
    })
    .trim();
  if (text.length > SNIPPET_MAX_CHARS) {
    const cut = text.slice(0, SNIPPET_MAX_CHARS);
    const lineBreak = cut.lastIndexOf('\n');
    text = `${(lineBreak > SNIPPET_MAX_CHARS / 2 ? cut.slice(0, lineBreak) : cut).trimEnd()}…`;
  }
  return text.replace(/\n{3,}/g, '\n\n');
}

/** One line of plain text for the card's heading. */
export function plainTitle(content: string, fallback: string): string {
  const line = triggerPreview(
    stripHidden(content)
      .replace(/```[\s\S]*?```/g, ' ')
      .replace(/!\[[^\]]*]\([^)]+\)/g, ' ')
  );
  const text = line
    .replace(/[*_`~]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!text) return fallback;
  const sentence = text.match(/^(.+?[.!?。！？])(\s|$)/)?.[1] ?? text;
  return sentence.length > TITLE_MAX_CHARS
    ? `${sentence.slice(0, TITLE_MAX_CHARS - 1)}…`
    : sentence;
}

function messageText(message: Message): string {
  const parts = message.parts;
  if (Array.isArray(parts) && parts.length > 0) {
    let joined = '';
    for (const part of parts) {
      if (part.type === 'text' && part.text) {
        joined += (joined ? '\n\n' : '') + part.text;
        if (joined.length >= 2000) break;
      }
    }
    if (joined) return joined;
  }
  return message.content || '';
}

function attachmentMeta(
  timestamp: string | undefined,
  files: number,
  images: number,
  labels: MinimapLabels
): string[] {
  return [
    timestamp ? formatMessageTime(timestamp) : '',
    files ? labels.files(files) : '',
    images ? labels.images(images) : '',
  ].filter(Boolean);
}

function triggerSource(trigger: ParsedTrigger, labels: MinimapLabels): string {
  if (trigger.kind === 'goal') return labels.triggerGoal;
  if (trigger.kind === 'restart') return labels.triggerRestart;
  return trigger.source || labels.triggerOther;
}

type TurnStart = { kind: 'user'; text: string } | { kind: 'trigger'; trigger: ParsedTrigger };

function turnStart(message: Message): TurnStart | null {
  if (message.role === 'user') return { kind: 'user', text: messageText(message) };
  if (message.role !== 'system_triggered') return null;
  // Regent relays the user's requests; the chat shows them as the user's.
  const focal = parseFocalRequest(message.content);
  if (focal) return { kind: 'user', text: focal.text };
  return { kind: 'trigger', trigger: parseTrigger(message.content) };
}

function turnMarkerContent(
  start: TurnStart,
  reply: string,
  labels: MinimapLabels
): Pick<ChatMinimapMarker, 'tone' | 'kind' | 'triggerKind' | 'title' | 'snippet'> {
  if (start.kind === 'user') {
    const title = plainTitle(start.text, labels.user);
    const own = previewMarkdown(start.text, labels);
    return {
      tone: 'user',
      title,
      snippet: reply
        ? previewMarkdown(reply, labels)
        : own.replace(/\s+/g, ' ') !== title
          ? own
          : '',
    };
  }
  const { trigger } = start;
  // Goal mode and restarts have no sender to name, so their kind line already
  // says what they are and the heading carries what they were about.
  const unnamed = trigger.kind === 'goal' || trigger.kind === 'restart';
  return {
    tone: 'notice',
    kind: labels.triggerKind(trigger.kind),
    triggerKind: trigger.kind,
    title: unnamed
      ? plainTitle(trigger.body, triggerSource(trigger, labels))
      : triggerSource(trigger, labels),
    snippet: previewMarkdown(reply || trigger.body, labels),
  };
}

export function buildMarkers(messages: Message[], labels: MinimapLabels): ChatMinimapMarker[] {
  const renderPlan = buildMessageRenderPlan(messages);
  const triggerPlan = buildTriggerPlan(messages, renderPlan.skipIndices);
  // A trigger the agent answered is shown as a reference line on that answer
  // rather than as a row: it still starts a turn, but the jump lands on the reply.
  const replyForTrigger = new Map<number, number>();
  for (const [replyIndex, run] of triggerPlan.replies) {
    const last = run[run.length - 1];
    if (last) replyForTrigger.set(last.index, replyIndex);
  }
  const hidden = new Set(
    [...renderPlan.skipIndices, ...triggerPlan.skipIndices].filter(
      (index) => !replyForTrigger.has(index)
    )
  );
  const markers: ChatMinimapMarker[] = [];

  for (let index = 0; index < messages.length; index += 1) {
    if (hidden.has(index)) continue;
    const message = messages[index];
    const start = turnStart(message);

    if (!start) {
      if (message.role === 'assistant' && isSilentReply(message)) continue;
      const tone: ChatMinimapMessageTone =
        message.role === 'assistant'
          ? 'assistant'
          : message.role === 'notice'
            ? 'notice'
            : 'activity';
      const fallback = labels[tone];
      const text = messageText(message);
      const title = plainTitle(text, fallback);
      const snippet = previewMarkdown(text, labels);
      markers.push({
        id: `message-${index}`,
        number: message.raw_message_end_index ?? index + 1,
        targetIndex: index,
        relatedIndices: [index],
        tone,
        title,
        snippet: snippet.replace(/\s+/g, ' ') !== title ? snippet : '',
        meta: attachmentMeta(message.timestamp, 0, 0, labels),
      });
      continue;
    }

    let next = index + 1;
    while (next < messages.length && (hidden.has(next) || !turnStart(messages[next]))) {
      if (!hidden.has(next) && messages[next].role === 'notice') break;
      next += 1;
    }

    let replyIndex: number | null = null;
    for (let scan = next - 1; scan > index; scan -= 1) {
      const candidate = messages[scan];
      if (candidate.role === 'assistant' && !isSilentReply(candidate)) {
        replyIndex = scan;
        break;
      }
    }
    const reply = replyIndex == null ? '' : messageText(messages[replyIndex]);

    markers.push({
      id: `turn-${index}-${replyIndex ?? 'pending'}`,
      number: message.raw_message_end_index ?? index + 1,
      targetIndex: replyForTrigger.get(index) ?? index,
      relatedIndices: replyIndex == null ? [index] : [index, replyIndex],
      ...turnMarkerContent(start, reply, labels),
      meta: attachmentMeta(
        message.timestamp,
        message.files?.length ?? 0,
        message.images?.length ?? 0,
        labels
      ),
    });

    index = next - 1;
  }

  return markers;
}

// Loaded markers use message indices from 0 up; these count down from -1 so the
// two never collide and the position mapping can still order them.
export function buildOutlineMarkers(
  fullOutline: ChatOutlineEntry[],
  labels: MinimapLabels
): ChatMinimapMarker[] {
  // As in the chat, repeats of one trigger that got no answer fold into the last.
  const outline = fullOutline.filter((entry, position) => {
    const next = fullOutline[position + 1];
    if (entry.role !== 'trigger' || next?.role !== 'trigger') return true;
    // Regent's relays are the user's requests, which never fold.
    if (parseFocalRequest(entry.text) || parseFocalRequest(next.text)) return true;
    if (entry.reply && !isQuietReply(entry.reply)) return true;
    return parseTrigger(entry.text).key !== parseTrigger(next.text).key;
  });
  return outline.map((entry, order) => {
    const targetIndex = order - outline.length;
    const reply = entry.reply && !isQuietReply(entry.reply) ? entry.reply : '';
    let content: Pick<ChatMinimapMarker, 'tone' | 'kind' | 'triggerKind' | 'title' | 'snippet'>;
    if (entry.role === 'user' || entry.role === 'trigger') {
      const start =
        entry.role === 'user'
          ? turnStart({ role: 'user', content: entry.text } as Message)
          : turnStart({ role: 'system_triggered', content: entry.text } as Message);
      content = turnMarkerContent(start!, reply, labels);
    } else {
      const tone: ChatMinimapMessageTone = entry.role === 'assistant' ? 'assistant' : 'notice';
      const title = plainTitle(entry.text, labels[tone]);
      const snippet = previewMarkdown(entry.text, labels);
      content = { tone, title, snippet: snippet.replace(/\s+/g, ' ') !== title ? snippet : '' };
    }
    return {
      id: `outline-${entry.index}`,
      targetIndex,
      relatedIndices: [targetIndex],
      ...content,
      meta: attachmentMeta(entry.timestamp, entry.files ?? 0, entry.images ?? 0, labels),
      rawIndex: entry.index,
      number: entry.index,
    };
  });
}
