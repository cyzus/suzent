import type { AGUIPart } from '../types/agui';
import type { Message } from '../types/api';
import { splitAssistantContent } from './chatUtils';
import { parseToolResultEnvelope } from '../components/chat/ToolCallBlock';

export type ChatArtifactKind = 'image' | 'video' | 'audio' | 'file';

export interface SentFileRecord {
  /** Path as the tool reported it; the serve route resolves it. */
  path: string;
  /** Content or mtime version token recorded when the file was sent. */
  version?: string;
  /** Content-addressed SHA-256 snapshot captured when send_file ran. */
  snapshot?: string;
}

export interface ChatArtifact {
  /** Path as the tool reported it; the serve route resolves it. */
  path: string;
  /** Workspace-relative path for display. */
  displayPath: string;
  name: string;
  kind: ChatArtifactKind;
  /** Index into the transcript of the turn that last produced it. */
  messageIndex: number;
  /** Version token from the latest turn that produced or sent it, for cache busting. */
  version?: string;
}

/**
 * Tools whose `saved_paths` are deliverables: media the agent made, and files it
 * handed to the user with `send_file`. Not files it only looked at.
 */
const OUTPUT_TOOLS = new Set(['generate_image', 'edit_image', 'check_video', 'speak', 'send_file']);
const FILE_WRITE_TOOLS = new Set(['write_file', 'edit_file']);

/** The project library's deliverables folder, which the prompts point the agent at. */
const LIBRARY_ARTIFACTS = /\/(?:sandbox\/projects\/[^/]+|workspace)\/artifacts\//;

const EXTENSION_KINDS: Record<string, ChatArtifactKind> = {
  png: 'image',
  jpg: 'image',
  jpeg: 'image',
  gif: 'image',
  webp: 'image',
  svg: 'image',
  mp4: 'video',
  mov: 'video',
  webm: 'video',
  m4v: 'video',
  mp3: 'audio',
  wav: 'audio',
  ogg: 'audio',
  m4a: 'audio',
  aac: 'audio',
  flac: 'audio',
  opus: 'audio',
};

export function artifactKind(path: string): ChatArtifactKind {
  const extension = path.split('.').pop()?.toLowerCase() ?? '';
  return EXTENSION_KINDS[extension] ?? 'file';
}

export function displayPathOf(path: string): string {
  const normalized = path.replace(/\\/g, '/');
  const projectMatch = normalized.match(/\/sandbox\/projects\/[^/]+\/(.+)$/);
  if (projectMatch) return projectMatch[1];
  return normalized.replace(/^\/workspace\//, '');
}

const SNAPSHOT_DIGEST_RE = /^[0-9a-f]{64}$/;

function validSnapshot(value: unknown): string | undefined {
  return typeof value === 'string' && SNAPSHOT_DIGEST_RE.test(value) ? value : undefined;
}

function validVersion(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value.trim() : undefined;
}

export function savedFileEntries(
  toolName: string | undefined,
  output: string | undefined
): SentFileRecord[] {
  if (!toolName || (!OUTPUT_TOOLS.has(toolName) && !FILE_WRITE_TOOLS.has(toolName))) return [];
  const envelope = parseToolResultEnvelope(output);
  if (!envelope) return [];
  // A send_file that a chat app refused still names files that exist on this computer.
  if (envelope.success === false && toolName !== 'send_file') return [];
  const metadata = envelope.metadata as
    | {
        saved_paths?: unknown;
        abs_path?: unknown;
        file_path?: unknown;
        file_versions?: unknown;
        snapshots?: unknown;
      }
    | undefined;
  if (FILE_WRITE_TOOLS.has(toolName)) {
    const rawPath =
      typeof metadata?.abs_path === 'string' && metadata.abs_path.trim()
        ? metadata.abs_path.trim()
        : typeof metadata?.file_path === 'string' && metadata.file_path.trim()
          ? metadata.file_path.trim()
          : '';
    if (rawPath && LIBRARY_ARTIFACTS.test(rawPath.replace(/\\/g, '/'))) {
      return [{ path: rawPath }];
    }
    return [];
  }
  const paths = metadata?.saved_paths;
  if (!Array.isArray(paths)) return [];
  const rawVersions =
    metadata?.file_versions && typeof metadata.file_versions === 'object'
      ? (metadata.file_versions as Record<string, unknown>)
      : {};
  const rawSnapshots =
    metadata?.snapshots && typeof metadata.snapshots === 'object'
      ? (metadata.snapshots as Record<string, unknown>)
      : {};
  return paths
    .filter((path): path is string => typeof path === 'string' && !!path.trim())
    .map((path) => {
      const snapshot = validSnapshot(rawSnapshots[path]);
      const version =
        validVersion(rawVersions[path]) ?? (snapshot ? snapshot.slice(0, 16) : undefined);
      return {
        path,
        ...(version ? { version } : {}),
        ...(snapshot ? { snapshot } : {}),
      };
    });
}

export function savedPaths(toolName: string | undefined, output: string | undefined): string[] {
  return savedFileEntries(toolName, output).map((entry) => entry.path);
}

function partEntries(parts: AGUIPart[]): SentFileRecord[] {
  return parts.flatMap((part) =>
    part.type === 'tool' && part.state !== 'error' && !part.outcome
      ? savedFileEntries(part.toolName, part.output)
      : []
  );
}

function legacyEntries(content: string): SentFileRecord[] {
  return splitAssistantContent(content).flatMap((block) =>
    block.type === 'toolCall' && block.content
      ? savedFileEntries(block.toolName, block.content)
      : []
  );
}

const messageEntriesCache = new WeakMap<Message, SentFileRecord[]>();

function entriesForMessage(message: Message): SentFileRecord[] {
  if (message.role !== 'assistant') return [];
  const cached = messageEntriesCache.get(message);
  if (cached !== undefined) return cached;
  const computed = message.parts?.length
    ? partEntries(message.parts)
    : message.content
      ? legacyEntries(message.content)
      : [];
  messageEntriesCache.set(message, computed);
  return computed;
}

/**
 * Files the agent produced in this conversation, newest first, one entry per path.
 *
 * Counts what generation tools and `send_file` saved, and files the agent wrote
 * into the project library's `artifacts/`.
 */
export function collectChatArtifacts(messages: Message[]): ChatArtifact[] {
  const byPath = new Map<string, ChatArtifact>();
  const add = (entry: SentFileRecord, messageIndex: number): void => {
    const shown = displayPathOf(entry.path);
    byPath.delete(entry.path);
    byPath.set(entry.path, {
      path: entry.path,
      displayPath: shown,
      name: shown.split('/').filter(Boolean).pop() || shown,
      kind: artifactKind(entry.path),
      messageIndex,
      ...(entry.version ? { version: entry.version } : {}),
    });
  };

  messages.forEach((message, index) => {
    for (const entry of entriesForMessage(message)) add(entry, index);
  });

  return [...byPath.values()].reverse();
}
