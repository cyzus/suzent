import { useSyncExternalStore } from 'react';
import { create } from 'zustand';
import {
  fetchChatGitStatus,
  fetchPullRequestStatuses,
  type GitPullRequestStatus,
  type GitRepositoryStatus,
  type PullRequestLookupRef,
} from './api';

export const PR_OPEN_TTL_MS = 3 * 60 * 1000;
export const PR_TERMINAL_TTL_MS = 60 * 60 * 1000;
export const PR_NEGATIVE_TTL_MS = 5 * 60 * 1000;
export const PR_BATCH_WINDOW_MS = 80;
export const PR_MAX_BATCH_SIZE = 12;
const PR_MAX_CONCURRENT_VIEWPORT_BATCHES = 2;

export type PrLookupStatus = 'idle' | 'loading' | 'loaded' | 'unavailable';

export interface PrLookupMeta {
  status: PrLookupStatus;
  updatedAt: number;
  expiresAt: number;
}

export type PrStateKind = 'merged' | 'closed' | 'draft' | 'open';

export type PrSubpathKind = 'files' | 'commits' | 'checks';

export interface ParsedPullRequestUrl {
  owner: string;
  repo: string;
  number: number;
  key: string;
  subpath?: PrSubpathKind;
  url: string;
}

const PR_URL_PATH_RE =
  /^\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/pull\/(\d+)(?:\/(files|commits|checks))?\/?$/i;

export function parseGitHubPullRequestUrl(href: string): ParsedPullRequestUrl | null {
  const trimmed = href.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return null;
    const host = parsed.hostname.toLowerCase();
    if (host !== 'github.com' && host !== 'www.github.com') return null;

    const match = PR_URL_PATH_RE.exec(parsed.pathname);
    if (!match) return null;

    const [, owner, repo, numberRaw, subpathRaw] = match;
    const number = Number.parseInt(numberRaw, 10);
    if (!Number.isFinite(number) || number <= 0) return null;

    const subpath = subpathRaw ? (subpathRaw.toLowerCase() as PrSubpathKind) : undefined;
    return {
      owner,
      repo,
      number,
      key: `${owner.toLowerCase()}/${repo.toLowerCase()}#${number}`,
      ...(subpath ? { subpath } : {}),
      url: trimmed,
    };
  } catch {
    return null;
  }
}

export function prIdentityKey(pr: GitPullRequestStatus): string {
  const owner = (pr.owner || '').trim().toLowerCase();
  const repo = (pr.repo || '').trim().toLowerCase();
  if (owner && repo) return `${owner}/${repo}#${pr.number}`;
  const parsed = pr.url ? parseGitHubPullRequestUrl(pr.url) : null;
  if (parsed) return parsed.key;
  return `${(pr.url || '').trim().toLowerCase()}#${pr.number}`;
}

export function isPrClosedOrMerged(pr: GitPullRequestStatus): boolean {
  const upper = (pr.state || '').toUpperCase();
  return upper === 'MERGED' || upper === 'CLOSED';
}

type Translator = (key: string, params?: Record<string, string | number>) => string;

export function prStateMeta(
  t: Translator,
  pr: GitPullRequestStatus
): { kind: PrStateKind; label: string; className: string } | null {
  const upper = (pr.state || '').toUpperCase();
  if (!upper) return null;
  if (upper === 'MERGED') {
    return {
      kind: 'merged',
      label: t('status.gitPrMerged'),
      className: 'text-purple-600 dark:text-purple-400',
    };
  }
  if (upper === 'CLOSED') {
    return {
      kind: 'closed',
      label: t('status.gitPrClosed'),
      className: 'text-brutal-red',
    };
  }
  if (pr.is_draft) {
    return {
      kind: 'draft',
      label: t('status.gitPrDraft'),
      className: 'text-neutral-400 dark:text-neutral-500',
    };
  }
  return {
    kind: 'open',
    label: t('status.gitPrOpen'),
    className: 'text-emerald-600 dark:text-emerald-400',
  };
}

export function prCiBadge(
  t: Translator,
  pr: GitPullRequestStatus
): { label: string; className: string; dotClassName: string } | null {
  const total = pr.ci_total ?? 0;
  const status = (pr.ci_status || '').toUpperCase();
  if (total <= 0 || !status || status === 'NONE') return null;
  const passed = pr.ci_passed ?? 0;
  const failed = pr.ci_failed ?? 0;
  if (status === 'FAILING') {
    return {
      label: t('status.gitPrCiFailing', { failed: String(failed || 1), total: String(total) }),
      className: 'text-rose-700 dark:text-rose-400',
      dotClassName: 'bg-rose-600 dark:bg-rose-400',
    };
  }
  if (status === 'PENDING') {
    return {
      label: t('status.gitPrCiPending', { passed: String(passed), total: String(total) }),
      className: 'text-amber-700 dark:text-amber-300',
      dotClassName: 'bg-amber-500 dark:bg-amber-400',
    };
  }
  return {
    label: t('status.gitPrCiPassing', { passed: String(passed), total: String(total) }),
    className: 'text-emerald-700 dark:text-emerald-400',
    dotClassName: 'bg-emerald-600 dark:bg-emerald-400',
  };
}

export function prReviewBadge(
  t: Translator,
  pr: GitPullRequestStatus
): { label: string; className: string } | null {
  const status = (pr.review_status || '').toUpperCase();
  if (!status || status === 'NONE') return null;
  if (status === 'APPROVED') {
    return {
      label: t('status.gitPrApproved'),
      className: 'text-emerald-700 dark:text-emerald-400',
    };
  }
  if (status === 'CHANGES_REQUESTED') {
    return {
      label: t('status.gitPrChangesRequested'),
      className: 'text-rose-700 dark:text-rose-400',
    };
  }
  if (status === 'REVIEW_REQUIRED' && (pr.state || '').toUpperCase() === 'OPEN') {
    return {
      label: t('status.gitPrReviewRequired'),
      className: 'text-neutral-500 dark:text-neutral-400',
    };
  }
  return null;
}

export function prMergeBadge(
  t: Translator,
  pr: GitPullRequestStatus
): { label: string; className: string } | null {
  if ((pr.state || '').toUpperCase() !== 'OPEN') return null;
  const mergeState = (pr.merge_state || '').toUpperCase();
  if (mergeState === 'DIRTY') {
    return { label: t('status.gitPrConflict'), className: 'text-rose-700 dark:text-rose-400' };
  }
  if (mergeState === 'BLOCKED') {
    return { label: t('status.gitPrBlocked'), className: 'text-amber-700 dark:text-amber-300' };
  }
  return null;
}

function samePrStatus(a: GitPullRequestStatus, b: GitPullRequestStatus): boolean {
  return (
    a.number === b.number &&
    a.title === b.title &&
    a.state === b.state &&
    Boolean(a.is_draft) === Boolean(b.is_draft) &&
    a.url === b.url &&
    (a.head_branch ?? '') === (b.head_branch ?? '') &&
    (a.owner ?? '') === (b.owner ?? '') &&
    (a.repo ?? '') === (b.repo ?? '') &&
    (a.review_status ?? '') === (b.review_status ?? '') &&
    (a.merge_state ?? '') === (b.merge_state ?? '') &&
    (a.ci_status ?? '') === (b.ci_status ?? '') &&
    (a.ci_passed ?? 0) === (b.ci_passed ?? 0) &&
    (a.ci_failed ?? 0) === (b.ci_failed ?? 0) &&
    (a.ci_pending ?? 0) === (b.ci_pending ?? 0) &&
    (a.ci_total ?? 0) === (b.ci_total ?? 0)
  );
}

export function prRefKey(ref: Pick<PullRequestLookupRef, 'owner' | 'repo' | 'number'>): string {
  return `${ref.owner.trim().toLowerCase()}/${ref.repo.trim().toLowerCase()}#${ref.number}`;
}

export function ttlForPullRequestStatus(pr: GitPullRequestStatus): number {
  return isPrClosedOrMerged(pr) ? PR_TERMINAL_TTL_MS : PR_OPEN_TTL_MS;
}

interface PullRequestStatusStore {
  activeChatId: string | null;
  byKey: Record<string, GitPullRequestStatus>;
  metaByKey: Record<string, PrLookupMeta>;
  setActiveChatId: (chatId: string | null) => void;
  upsertPullRequests: (prs: GitPullRequestStatus[]) => void;
  setLookupMeta: (updates: Record<string, PrLookupMeta>) => void;
  clear: () => void;
}

let storeEpoch = 0;
const inFlightKeys = new Set<string>();
const pendingVisibleBatch = new Map<string, PullRequestLookupRef>();
const queuedViewportChunks: PullRequestLookupRef[][] = [];
let visibleBatchTimer: ReturnType<typeof setTimeout> | null = null;
let activeViewportBatches = 0;

function resetLookupScheduler(): void {
  storeEpoch += 1;
  if (visibleBatchTimer !== null) {
    clearTimeout(visibleBatchTimer);
    visibleBatchTimer = null;
  }
  inFlightKeys.clear();
  pendingVisibleBatch.clear();
  queuedViewportChunks.length = 0;
  activeViewportBatches = 0;
}

export const usePullRequestStatusStore = create<PullRequestStatusStore>((set) => ({
  activeChatId: null,
  byKey: {},
  metaByKey: {},
  setActiveChatId: (chatId) =>
    set((state) => (state.activeChatId === chatId ? state : { activeChatId: chatId })),
  upsertPullRequests: (prs) => {
    if (prs.length === 0) return;
    const now = Date.now();
    set((state) => {
      let nextByKey: Record<string, GitPullRequestStatus> | null = null;
      let nextMeta: Record<string, PrLookupMeta> | null = null;
      for (const pr of prs) {
        if (!pr || !pr.number) continue;
        const key = prIdentityKey(pr);
        const existing = (nextByKey ?? state.byKey)[key];
        // Never downgrade a hydrated PR with an unhydrated placeholder stub.
        if (existing && existing.state && !pr.state) continue;
        if (!existing || !samePrStatus(existing, pr)) {
          if (!nextByKey) nextByKey = { ...state.byKey };
          nextByKey[key] = pr;
        }
        if (pr.state) {
          const ttl = ttlForPullRequestStatus(pr);
          const nextEntry: PrLookupMeta = {
            status: 'loaded',
            updatedAt: now,
            expiresAt: now + ttl,
          };
          const prevMeta = (nextMeta ?? state.metaByKey)[key];
          if (
            !prevMeta ||
            prevMeta.status !== nextEntry.status ||
            prevMeta.expiresAt !== nextEntry.expiresAt
          ) {
            if (!nextMeta) nextMeta = { ...state.metaByKey };
            nextMeta[key] = nextEntry;
          }
        }
      }
      if (!nextByKey && !nextMeta) return state;
      return {
        ...(nextByKey ? { byKey: nextByKey } : {}),
        ...(nextMeta ? { metaByKey: nextMeta } : {}),
      };
    });
  },
  setLookupMeta: (updates) => {
    const keys = Object.keys(updates);
    if (keys.length === 0) return;
    set((state) => {
      let nextMeta: Record<string, PrLookupMeta> | null = null;
      for (const key of keys) {
        const entry = updates[key];
        const prev = (nextMeta ?? state.metaByKey)[key];
        if (
          prev &&
          prev.status === entry.status &&
          prev.updatedAt === entry.updatedAt &&
          prev.expiresAt === entry.expiresAt
        ) {
          continue;
        }
        if (!nextMeta) nextMeta = { ...state.metaByKey };
        nextMeta[key] = entry;
      }
      return nextMeta ? { metaByKey: nextMeta } : state;
    });
  },
  clear: () => {
    resetLookupScheduler();
    set({ activeChatId: null, byKey: {}, metaByKey: {} });
  },
}));

export function usePullRequestStatus(key: string): GitPullRequestStatus | undefined {
  return useSyncExternalStore(
    usePullRequestStatusStore.subscribe,
    () => usePullRequestStatusStore.getState().byKey[key],
    () => usePullRequestStatusStore.getState().byKey[key]
  );
}

export function usePullRequestLookupMeta(key: string): PrLookupMeta | undefined {
  return useSyncExternalStore(
    usePullRequestStatusStore.subscribe,
    () => usePullRequestStatusStore.getState().metaByKey[key],
    () => usePullRequestStatusStore.getState().metaByKey[key]
  );
}

export function useActivePullRequestChatId(): string | null {
  return useSyncExternalStore(
    usePullRequestStatusStore.subscribe,
    () => usePullRequestStatusStore.getState().activeChatId,
    () => usePullRequestStatusStore.getState().activeChatId
  );
}

export function setActivePullRequestChatId(chatId: string | null): void {
  usePullRequestStatusStore.getState().setActiveChatId(chatId);
}

function applyUnavailableFallback(keys: string[], now: number): void {
  const state = usePullRequestStatusStore.getState();
  const updates: Record<string, PrLookupMeta> = {};
  for (const key of keys) {
    const existing = state.byKey[key];
    if (existing?.state) {
      // Preserve previously hydrated PR data on transient refresh failure,
      // but back off retries for the negative TTL window.
      updates[key] = {
        status: 'loaded',
        updatedAt: now,
        expiresAt: now + PR_NEGATIVE_TTL_MS,
      };
    } else {
      updates[key] = {
        status: 'unavailable',
        updatedAt: now,
        expiresAt: now + PR_NEGATIVE_TTL_MS,
      };
    }
  }
  state.setLookupMeta(updates);
}

async function runPullRequestBatch(
  refs: PullRequestLookupRef[],
  options: { refresh?: boolean; skipHydrated?: boolean } = {}
): Promise<void> {
  const refresh = Boolean(options.refresh);
  const skipHydrated = Boolean(options.skipHydrated);
  const epoch = storeEpoch;
  const stateBefore = usePullRequestStatusStore.getState();
  const nowBefore = Date.now();
  const toFetch: PullRequestLookupRef[] = [];
  const batchKeys: string[] = [];

  for (const ref of refs) {
    const key = prRefKey(ref);
    if (inFlightKeys.has(key)) continue;
    if (skipHydrated) {
      if (stateBefore.byKey[key]?.state) continue;
      const meta = stateBefore.metaByKey[key];
      if (meta?.status === 'unavailable' && nowBefore < meta.expiresAt) continue;
    }
    inFlightKeys.add(key);
    toFetch.push({ owner: ref.owner, repo: ref.repo, number: ref.number });
    batchKeys.push(key);
  }

  if (toFetch.length === 0) return;

  // Only show loading state for PRs that do not already have hydrated status,
  // keeping SWR background refreshes flicker-free.
  const loadingUpdates: Record<string, PrLookupMeta> = {};
  for (const key of batchKeys) {
    if (!stateBefore.byKey[key]?.state) {
      loadingUpdates[key] = {
        status: 'loading',
        updatedAt: nowBefore,
        expiresAt: 0,
      };
    }
  }
  if (Object.keys(loadingUpdates).length > 0) {
    stateBefore.setLookupMeta(loadingUpdates);
  }

  try {
    const res = await fetchPullRequestStatuses(toFetch, { refresh });
    if (epoch !== storeEpoch) return;

    const resolvedPrs = Array.isArray(res?.pull_requests) ? res.pull_requests : [];
    const hydratedPrs = resolvedPrs.filter((pr) => Boolean(pr && pr.number && pr.state));
    const resolvedKeys = new Set<string>(hydratedPrs.map((pr) => prIdentityKey(pr)));

    if (hydratedPrs.length > 0) {
      usePullRequestStatusStore.getState().upsertPullRequests(hydratedPrs);
    }

    const missingKeys = batchKeys.filter((key) => !resolvedKeys.has(key));
    if (missingKeys.length > 0) {
      applyUnavailableFallback(missingKeys, Date.now());
    }
  } catch {
    if (epoch !== storeEpoch) return;
    applyUnavailableFallback(batchKeys, Date.now());
  } finally {
    if (epoch === storeEpoch) {
      for (const key of batchKeys) {
        inFlightKeys.delete(key);
      }
    }
  }
}

function pumpViewportQueue(): void {
  const epoch = storeEpoch;
  while (
    activeViewportBatches < PR_MAX_CONCURRENT_VIEWPORT_BATCHES &&
    queuedViewportChunks.length > 0
  ) {
    const chunk = queuedViewportChunks.shift();
    if (!chunk || chunk.length === 0) continue;
    activeViewportBatches += 1;
    void runPullRequestBatch(chunk, { refresh: false, skipHydrated: true }).finally(() => {
      if (epoch !== storeEpoch) return;
      activeViewportBatches = Math.max(0, activeViewportBatches - 1);
      pumpViewportQueue();
    });
  }
}

function flushVisibleBatch(): void {
  visibleBatchTimer = null;
  if (pendingVisibleBatch.size === 0) return;

  const now = Date.now();
  const state = usePullRequestStatusStore.getState();
  const eligible: PullRequestLookupRef[] = [];

  for (const [key, ref] of pendingVisibleBatch.entries()) {
    if (inFlightKeys.has(key)) continue;
    if (state.byKey[key]?.state) continue;
    const meta = state.metaByKey[key];
    if (meta?.status === 'unavailable' && now < meta.expiresAt) continue;
    eligible.push(ref);
  }
  pendingVisibleBatch.clear();

  for (let i = 0; i < eligible.length; i += PR_MAX_BATCH_SIZE) {
    queuedViewportChunks.push(eligible.slice(i, i + PR_MAX_BATCH_SIZE));
  }
  pumpViewportQueue();
}

/**
 * Queue a missing-status PR for batched lookup when its chip enters the viewport.
 */
export function requestPullRequestStatusOnVisible(ref: PullRequestLookupRef): void {
  const key = prRefKey(ref);
  const state = usePullRequestStatusStore.getState();
  if (state.byKey[key]?.state) return;
  const now = Date.now();
  const meta = state.metaByKey[key];
  if (meta?.status === 'unavailable' && now < meta.expiresAt) return;
  if (inFlightKeys.has(key) || pendingVisibleBatch.has(key)) return;

  pendingVisibleBatch.set(key, { owner: ref.owner, repo: ref.repo, number: ref.number });
  if (visibleBatchTimer === null) {
    visibleBatchTimer = setTimeout(flushVisibleBatch, PR_BATCH_WINDOW_MS);
  }
}

/**
 * Hover fallback & SWR revalidation:
 * - Missing status (not negative-cached): immediately fetch without waiting for viewport batching.
 * - Stale hydrated status: silently refresh in background while keeping cached data visible.
 */
export function requestPullRequestStatusOnHover(ref: PullRequestLookupRef): void {
  const key = prRefKey(ref);
  if (inFlightKeys.has(key)) return;

  const state = usePullRequestStatusStore.getState();
  const now = Date.now();
  const existing = state.byKey[key];
  const meta = state.metaByKey[key];

  if (!existing?.state) {
    if (meta?.status === 'unavailable' && now < meta.expiresAt) return;
    pendingVisibleBatch.delete(key);
    void runPullRequestBatch([ref], { refresh: false });
    return;
  }

  // Hydrated PR: silently revalidate in background only when cache entry is stale.
  if (meta && now < meta.expiresAt) return;
  void runPullRequestBatch([ref], { refresh: false });
}

/**
 * Explicitly force-refresh a single PR (e.g. from context menu), bypassing positive/negative TTL.
 */
export async function refreshPullRequestStatus(ref: PullRequestLookupRef): Promise<void> {
  const key = prRefKey(ref);
  pendingVisibleBatch.delete(key);
  await runPullRequestBatch([ref], { refresh: true });
}

export async function refreshActiveChatPullRequests(): Promise<void> {
  const chatId = usePullRequestStatusStore.getState().activeChatId;
  if (!chatId) return;
  const res = await fetchChatGitStatus(chatId, { refresh: true });
  syncGitStatusPullRequests(res.repositories || [], res.pull_requests || []);
}

export function syncGitStatusPullRequests(
  repositories: GitRepositoryStatus[],
  pullRequests: GitPullRequestStatus[]
): void {
  const combined: GitPullRequestStatus[] = [];
  for (const repo of repositories) {
    if (repo.pr) combined.push(repo.pr);
  }
  for (const pr of pullRequests) {
    if (pr) combined.push(pr);
  }
  if (combined.length > 0) {
    usePullRequestStatusStore.getState().upsertPullRequests(combined);
  }
}
