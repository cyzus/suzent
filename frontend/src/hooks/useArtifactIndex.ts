import { useMemo, useSyncExternalStore } from 'react';
import { getApiBase } from '../lib/api';
import type { ChatArtifactKind } from '../lib/chatArtifacts';
import { pollWhileVisible } from '../lib/visiblePolling';
import { subscribeToBusPayloads } from './useEventBus';

export interface IndexedArtifactItem {
  path: string;
  name: string;
  kind: ChatArtifactKind;
  project_id: string;
  chat_id: string | null;
  chat_title: string | null;
  serve_chat_id: string | null;
  modified: number;
  size: number;
}

export interface IndexedArtifactProject {
  id: string;
  name: string;
  count: number;
}

export interface ArtifactIndexState {
  projects: IndexedArtifactProject[];
  items: IndexedArtifactItem[];
}

const POLL_MS = 60_000;
const REFRESH_EVENTS = new Set(['snapshot', 'stream_ended', 'chat_status_changed']);

let current: ArtifactIndexState | null = null;
let failed = false;
let requestSeq = 0;
let stop: (() => void) | null = null;
const listeners = new Set<() => void>();

function publish(): void {
  listeners.forEach((listener) => listener());
}

export async function refreshArtifactIndex(): Promise<void> {
  const sequence = ++requestSeq;
  try {
    const response = await fetch(`${getApiBase()}/artifacts`, {
      signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const next = (await response.json()) as ArtifactIndexState;
    if (sequence !== requestSeq) return;
    current = next;
    failed = false;
  } catch {
    if (sequence !== requestSeq) return;
    failed = true;
  }
  publish();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  if (listeners.size === 1) {
    void refreshArtifactIndex();
    const stopPolling = pollWhileVisible(() => void refreshArtifactIndex(), POLL_MS);
    const unsubscribe = subscribeToBusPayloads((payload) => {
      if (REFRESH_EVENTS.has(payload?.event)) void refreshArtifactIndex();
    });
    stop = () => {
      stopPolling();
      unsubscribe();
    };
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      stop?.();
      stop = null;
    }
  };
}

const EMPTY_MAP = new Map<string, IndexedArtifactItem[]>();

export function useArtifactIndex(): {
  data: ArtifactIndexState | null;
  byChatId: Map<string, IndexedArtifactItem[]>;
  failed: boolean;
  refresh: () => Promise<void>;
} {
  const data = useSyncExternalStore(
    subscribe,
    () => current,
    () => null
  );
  const loadFailed = useSyncExternalStore(
    subscribe,
    () => failed,
    () => false
  );

  const byChatId = useMemo(() => {
    if (!data?.items?.length) return EMPTY_MAP;
    const grouped = new Map<string, IndexedArtifactItem[]>();
    for (const item of data.items) {
      if (!item.chat_id) continue;
      const list = grouped.get(item.chat_id);
      if (list) list.push(item);
      else grouped.set(item.chat_id, [item]);
    }
    return grouped;
  }, [data]);

  return { data, byChatId, failed: loadFailed, refresh: refreshArtifactIndex };
}
