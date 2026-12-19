import { useMemo } from 'react';
import type { Message } from '../types/api';
import { splitAssistantContent } from '../lib/chatUtils';

export interface WebHistoryLog {
  id: string; // Tool call ID
  type: 'search' | 'page';
  title: string;
  output: string;
  args?: string;
  url?: string;
  timestamp: string;
  messageIndex: number;
}

function parseJsonObject(raw?: string): Record<string, unknown> | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function extractOutputMetadata(output?: string): Record<string, unknown> | null {
  const parsed = parseJsonObject(output);
  if (!parsed) return null;
  if (parsed.metadata && typeof parsed.metadata === 'object') {
    return parsed.metadata as Record<string, unknown>;
  }
  return parsed;
}

function formatUrlShort(rawUrl: string): string {
  try {
    if (rawUrl.startsWith('http://') || rawUrl.startsWith('https://')) {
      const urlObj = new URL(rawUrl);
      const host = urlObj.hostname.replace(/^www\./, '');
      const path =
        urlObj.pathname && urlObj.pathname !== '/'
          ? urlObj.pathname.length > 24
            ? `${urlObj.pathname.slice(0, 24)}...`
            : urlObj.pathname
          : '';
      return `${host}${path}`;
    }
  } catch {
    /* ignore */
  }
  return rawUrl;
}

function extractSearchTitle(args?: string, output?: string): string {
  const parsedArgs = parseJsonObject(args);
  if (typeof parsedArgs?.query === 'string' && parsedArgs.query.trim()) {
    return parsedArgs.query.trim();
  }
  const meta = extractOutputMetadata(output);
  if (typeof meta?.query === 'string' && meta.query.trim()) {
    return meta.query.trim();
  }
  return 'Web Search';
}

function extractPageInfo(args?: string, output?: string): { title: string; url?: string } {
  const parsedArgs = parseJsonObject(args);
  const meta = extractOutputMetadata(output);
  const rawUrl =
    (typeof parsedArgs?.url === 'string' && parsedArgs.url.trim()) ||
    (typeof meta?.url === 'string' && meta.url.trim()) ||
    undefined;
  const metaTitle = typeof meta?.title === 'string' && meta.title.trim() ? meta.title.trim() : null;
  if (metaTitle) {
    return { title: metaTitle, url: rawUrl };
  }
  if (rawUrl) {
    return { title: formatUrlShort(rawUrl), url: rawUrl };
  }
  return { title: 'Web Page' };
}

export function extractWebHistory(messages: Message[]): WebHistoryLog[] {
  const history: WebHistoryLog[] = [];
  const seenIds = new Set<string>();

  messages.forEach((msg, mIdx) => {
    if (msg.role !== 'assistant') return;
    const timestamp = msg.timestamp || new Date().toISOString();

    // Primary path: structured AG-UI parts (covers direct tool calls, Code Mode nested calls, and ACP)
    if (Array.isArray(msg.parts) && msg.parts.length > 0) {
      for (const part of msg.parts) {
        if (part.type !== 'tool' || !part.output || !part.output.trim()) continue;
        if (part.toolName !== 'web_search' && part.toolName !== 'webpage_fetch') continue;

        const id =
          part.toolCallId ||
          `${part.toolName === 'web_search' ? 'search' : 'page'}-${mIdx}-${history.length}`;
        if (seenIds.has(id)) continue;
        seenIds.add(id);

        if (part.toolName === 'web_search') {
          history.push({
            id,
            type: 'search',
            title: extractSearchTitle(part.args, part.output),
            output: part.output,
            args: part.args,
            timestamp,
            messageIndex: mIdx,
          });
        } else {
          const { title, url } = extractPageInfo(part.args, part.output);
          history.push({
            id,
            type: 'page',
            title,
            output: part.output,
            args: part.args,
            url,
            timestamp,
            messageIndex: mIdx,
          });
        }
      }
      return;
    }

    // Legacy fallback: XML <details> tool blocks embedded inside msg.content
    if (!msg.content) return;
    const blocks = splitAssistantContent(msg.content);
    for (const block of blocks) {
      if (block.type !== 'toolCall' || !block.content || !block.content.trim()) continue;
      if (block.toolName !== 'web_search' && block.toolName !== 'webpage_fetch') continue;

      const id =
        block.toolCallId ||
        `${block.toolName === 'web_search' ? 'search' : 'page'}-${mIdx}-${history.length}`;
      if (seenIds.has(id)) continue;
      seenIds.add(id);

      if (block.toolName === 'web_search') {
        history.push({
          id,
          type: 'search',
          title: extractSearchTitle(block.toolArgs, block.content),
          output: block.content,
          args: block.toolArgs,
          timestamp,
          messageIndex: mIdx,
        });
      } else {
        const { title, url } = extractPageInfo(block.toolArgs, block.content);
        history.push({
          id,
          type: 'page',
          title,
          output: block.content,
          args: block.toolArgs,
          url,
          timestamp,
          messageIndex: mIdx,
        });
      }
    }
  });

  return history; // Oldest first
}

export function hasWebHistoryInMessages(messages: Message[]): boolean {
  return messages.some((message) => {
    if (message.role !== 'assistant') return false;
    if (Array.isArray(message.parts) && message.parts.length > 0) {
      return message.parts.some(
        (part) =>
          part.type === 'tool' &&
          (part.toolName === 'web_search' || part.toolName === 'webpage_fetch') &&
          Boolean(part.output && part.output.trim())
      );
    }
    return (
      typeof message.content === 'string' &&
      (message.content.includes('web_search') || message.content.includes('webpage_fetch'))
    );
  });
}

export function useWebHistory(messages: Message[]): WebHistoryLog[] {
  return useMemo(() => extractWebHistory(messages), [messages]);
}
