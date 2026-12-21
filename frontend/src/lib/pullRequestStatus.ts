import { useSyncExternalStore } from 'react';
import { create } from 'zustand';
import { fetchChatGitStatus, type GitPullRequestStatus, type GitRepositoryStatus } from './api';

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

interface PullRequestStatusStore {
  activeChatId: string | null;
  byKey: Record<string, GitPullRequestStatus>;
  setActiveChatId: (chatId: string | null) => void;
  upsertPullRequests: (prs: GitPullRequestStatus[]) => void;
  clear: () => void;
}

export const usePullRequestStatusStore = create<PullRequestStatusStore>((set) => ({
  activeChatId: null,
  byKey: {},
  setActiveChatId: (chatId) =>
    set((state) => (state.activeChatId === chatId ? state : { activeChatId: chatId })),
  upsertPullRequests: (prs) => {
    if (prs.length === 0) return;
    set((state) => {
      let next: Record<string, GitPullRequestStatus> | null = null;
      for (const pr of prs) {
        if (!pr || !pr.number) continue;
        const key = prIdentityKey(pr);
        const existing = (next ?? state.byKey)[key];
        // Never downgrade a hydrated PR with an unhydrated placeholder stub.
        if (existing && existing.state && !pr.state) continue;
        if (existing && samePrStatus(existing, pr)) continue;
        if (!next) next = { ...state.byKey };
        next[key] = pr;
      }
      return next ? { byKey: next } : state;
    });
  },
  clear: () => set({ activeChatId: null, byKey: {} }),
}));

export function usePullRequestStatus(key: string): GitPullRequestStatus | undefined {
  return useSyncExternalStore(
    usePullRequestStatusStore.subscribe,
    () => usePullRequestStatusStore.getState().byKey[key],
    () => usePullRequestStatusStore.getState().byKey[key]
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
