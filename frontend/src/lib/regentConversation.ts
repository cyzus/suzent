import { isQuietReply } from './quietReply';
import { isCanvasActionMessage } from './canvasAction';
import type { Message } from '../types/api';
import type { AGUIPart } from '../types/agui';

/** Whether a settled Regent assistant message produces visible content (not quiet/reaction-only). */
export function isVisibleRegentMessage(message: Message): boolean {
  if (message.role !== 'assistant') return false;
  if (message.parts) {
    const displayed = regentDisplayParts(message.parts, false);
    const hasVisiblePart = displayed.some(
      (part) =>
        part.type !== 'reasoning' &&
        part.type !== 'citation-sources' &&
        (part.type !== 'text' || Boolean(part.text?.trim()))
    );
    if (hasVisiblePart) return true;
    const isSuppressed =
      isQuietReply(message.content) ||
      message.parts.some(
        (part) => (part.type === 'text' && isQuietReply(part.text)) || readRegentDelivery(part)
      );
    return !isSuppressed && Boolean(message.content?.trim());
  }
  return Boolean(message.content?.trim()) && !isQuietReply(message.content);
}

export type RegentDelivery = { messages: string[] } | { reaction: string };
const reactions = new Set(['👍', '❤️', '👀', '✅', '🎉', '😂', '🤔', '🙏', '']);

/**
 * Incrementally extract message strings from partial JSON args of `send_message`,
 * e.g. `{"messages": ["First", "Second in prog`. Safely drops incomplete escape
 * sequences at EOF and stops if any non-string element appears.
 */
export function extractStreamingRegentMessages(rawArgs: string | undefined): string[] {
  if (!rawArgs) return [];
  const len = rawArgs.length;
  let i = 0;

  const skipWs = (): void => {
    while (
      i < len &&
      (rawArgs[i] === ' ' || rawArgs[i] === '\t' || rawArgs[i] === '\n' || rawArgs[i] === '\r')
    ) {
      i += 1;
    }
  };

  // Scan a JSON string starting at rawArgs[i] === '"'.
  // Returns { value, closed } or null if not at a quote.
  const scanString = (): { value: string; closed: boolean } | null => {
    if (i >= len || rawArgs[i] !== '"') return null;
    i += 1;
    let out = '';
    while (i < len) {
      const ch = rawArgs[i];
      if (ch === '"') {
        i += 1;
        return { value: out, closed: true };
      }
      if (ch === '\\') {
        if (i + 1 >= len) {
          // Incomplete escape at EOF — drop trailing backslash.
          i = len;
          return { value: out, closed: false };
        }
        const esc = rawArgs[i + 1];
        switch (esc) {
          case '"':
          case '\\':
          case '/':
            out += esc;
            i += 2;
            break;
          case 'b':
            out += '\b';
            i += 2;
            break;
          case 'f':
            out += '\f';
            i += 2;
            break;
          case 'n':
            out += '\n';
            i += 2;
            break;
          case 'r':
            out += '\r';
            i += 2;
            break;
          case 't':
            out += '\t';
            i += 2;
            break;
          case 'u': {
            if (i + 6 > len) {
              // Incomplete \uXXXX at EOF — wait for remaining hex digits.
              i = len;
              return { value: out, closed: false };
            }
            const hex = rawArgs.slice(i + 2, i + 6);
            if (!/^[0-9a-fA-F]{4}$/.test(hex)) return null;
            const code = parseInt(hex, 16);
            if (code >= 0xd800 && code <= 0xdbff) {
              // High surrogate: wait for the paired low surrogate \uDC00-\uDFFF.
              const rem = len - (i + 6);
              if (rem < 6) {
                const tail = rawArgs.slice(i + 6);
                if (
                  tail === '' ||
                  tail === '\\' ||
                  (tail.startsWith('\\u') && /^[0-9a-fA-F]*$/.test(tail.slice(2)))
                ) {
                  i = len;
                  return { value: out, closed: false };
                }
                return null;
              }
              if (rawArgs[i + 6] !== '\\' || rawArgs[i + 7] !== 'u') return null;
              const lowHex = rawArgs.slice(i + 8, i + 12);
              if (!/^[0-9a-fA-F]{4}$/.test(lowHex)) return null;
              const low = parseInt(lowHex, 16);
              if (low < 0xdc00 || low > 0xdfff) return null;
              const combined = 0x10000 + ((code - 0xd800) << 10) + (low - 0xdc00);
              out += String.fromCodePoint(combined);
              i += 12;
              break;
            }
            if (code >= 0xdc00 && code <= 0xdfff) return null;
            out += String.fromCharCode(code);
            i += 6;
            break;
          }
          default:
            return null;
        }
      } else {
        out += ch;
        i += 1;
      }
    }
    return { value: out, closed: false };
  };

  // Skip an arbitrary complete JSON value (used to skip non-"messages" top-level keys).
  const skipValue = (): boolean => {
    skipWs();
    if (i >= len) return false;
    const ch = rawArgs[i];
    if (ch === '"') {
      const s = scanString();
      return s !== null && s.closed;
    }
    if (ch === '{' || ch === '[') {
      const open = ch;
      const close = ch === '{' ? '}' : ']';
      let depth = 0;
      while (i < len) {
        const c = rawArgs[i];
        if (c === '"') {
          const s = scanString();
          if (!s || !s.closed) return false;
          continue;
        }
        if (c === open) depth += 1;
        else if (c === close) {
          depth -= 1;
          if (depth === 0) {
            i += 1;
            return true;
          }
        }
        i += 1;
      }
      return false;
    }
    // Primitive (number, boolean, null)
    while (i < len && rawArgs[i] !== ',' && rawArgs[i] !== '}' && rawArgs[i] !== ']') {
      i += 1;
    }
    return i < len;
  };

  skipWs();
  if (i >= len || rawArgs[i] !== '{') return [];
  i += 1;

  while (i < len) {
    skipWs();
    if (i >= len || rawArgs[i] === '}') return [];
    if (rawArgs[i] === ',') {
      i += 1;
      continue;
    }
    const key = scanString();
    if (!key || !key.closed) return [];
    skipWs();
    if (i >= len || rawArgs[i] !== ':') return [];
    i += 1;
    skipWs();
    if (key.value !== 'messages') {
      if (!skipValue()) return [];
      continue;
    }
    if (i >= len || rawArgs[i] !== '[') return [];
    i += 1;
    const messages: string[] = [];
    while (i < len) {
      skipWs();
      if (i >= len || rawArgs[i] === ']') break;
      if (rawArgs[i] === ',') {
        i += 1;
        continue;
      }
      const item = scanString();
      if (!item) return [];
      if (item.value.trim()) messages.push(item.value);
      if (!item.closed) break;
    }
    return messages;
  }
  return [];
}

function isQuietStreamingPrefix(text: string | undefined, suppressQuietPrefix: boolean): boolean {
  if (!suppressQuietPrefix || !text) return false;
  const trimmed = text.trim();
  return Boolean(trimmed) && 'HEARTBEAT_OK'.startsWith(trimmed);
}

export function readRegentDelivery(part: AGUIPart): RegentDelivery | undefined {
  if (part.type !== 'tool' || part.state !== 'completed' || part.outcome || !part.output) return;
  try {
    const result = JSON.parse(part.output);
    if (result?.success !== true) return;
    const metadata = result.metadata;
    if (
      part.toolName === 'send_message' &&
      Array.isArray(metadata?.regent_messages) &&
      metadata.regent_messages.length > 0 &&
      metadata.regent_messages.every((text: unknown) => typeof text === 'string' && text.trim())
    )
      return { messages: metadata.regent_messages };
    if (
      part.toolName === 'react_to_message' &&
      typeof metadata?.regent_reaction === 'string' &&
      reactions.has(metadata.regent_reaction)
    )
      return { reaction: metadata.regent_reaction };
  } catch {
    // Interrupted or failed calls stay in the activity rail.
  }
}

/** Delivery IDs reuse tool call IDs, so stream recovery cannot duplicate bubbles. */
export function regentDisplayParts(
  parts: AGUIPart[],
  streaming = false,
  suppressQuietPrefix = streaming
): AGUIPart[] {
  const latest = new Map<string, AGUIPart>();
  for (const part of parts) {
    if (part.type === 'tool' && part.toolCallId) {
      const previous = latest.get(part.toolCallId);
      latest.set(part.toolCallId, {
        ...previous,
        ...part,
        args: part.args ?? previous?.args,
        output: part.output ?? previous?.output,
      });
    }
  }
  const seen = new Set<string>();
  return parts.flatMap((original): AGUIPart[] => {
    let part = original;
    if (part.type === 'tool' && part.toolCallId) {
      if (seen.has(part.toolCallId)) return [];
      seen.add(part.toolCallId);
      part = latest.get(part.toolCallId)!;
    }
    const delivery = readRegentDelivery(part);
    if (delivery && 'messages' in delivery) {
      return delivery.messages.flatMap((text, index) =>
        isQuietReply(text)
          ? []
          : [
              {
                type: 'text',
                text,
                messageId: `${part.toolCallId}:${index}`,
                regentBubble: true,
              },
            ]
      );
    }
    if (delivery && 'reaction' in delivery) return [];
    if (
      part.type === 'text' &&
      (isQuietReply(part.text) || isQuietStreamingPrefix(part.text, suppressQuietPrefix))
    )
      return [];
    if (
      part.type === 'tool' &&
      ['send_message', 'react_to_message'].includes(part.toolName || '') &&
      part.state === 'running' &&
      !part.output
    ) {
      if (streaming && part.toolName === 'send_message' && part.args) {
        const streamed = extractStreamingRegentMessages(part.args);
        return streamed.flatMap((text, index) =>
          isQuietReply(text) || isQuietStreamingPrefix(text, suppressQuietPrefix)
            ? []
            : [
                {
                  type: 'text',
                  text,
                  messageId: `${part.toolCallId || 'send'}:${index}`,
                  regentBubble: true,
                  regentStreaming: true,
                },
              ]
        );
      }
      return [];
    }
    return [part];
  });
}

/** A reaction belongs to its user turn, never across a wake-up/system boundary. */
export function regentReactions(
  messages: Message[],
  streamingParts: AGUIPart[] = []
): Map<number, string> {
  const result = new Map<number, string>();
  let target: number | undefined;
  const apply = (parts: AGUIPart[]): void => {
    for (const part of parts) {
      if (part.type === 'incoming-message') target = undefined;
      const delivery = readRegentDelivery(part);
      if (target !== undefined && delivery && 'reaction' in delivery) {
        if (delivery.reaction) result.set(target, delivery.reaction);
        else result.delete(target);
      }
    }
  };
  messages.forEach((message, index) => {
    if (message.role === 'system_triggered' || isCanvasActionMessage(message)) target = undefined;
    else if (message.role === 'user') target = index;
    else if (message.role === 'assistant') apply(message.parts || []);
  });
  apply(streamingParts);
  return result;
}
