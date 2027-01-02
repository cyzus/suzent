import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { GitPullRequestStatus, GitRepositoryStatus } from './api';
import * as api from './api';
import {
  PR_BATCH_WINDOW_MS,
  PR_NEGATIVE_TTL_MS,
  PR_OPEN_TTL_MS,
  PR_TERMINAL_TTL_MS,
  parseGitHubPullRequestUrl,
  prIdentityKey,
  refreshPullRequestStatus,
  requestPullRequestStatusOnHover,
  requestPullRequestStatusOnVisible,
  syncGitStatusPullRequests,
  usePullRequestStatusStore,
} from './pullRequestStatus';

describe('parseGitHubPullRequestUrl', () => {
  it('parses standard GitHub PR URLs and tab subpaths', () => {
    expect(parseGitHubPullRequestUrl('https://github.com/cyzus/suzent/pull/1182')).toEqual({
      owner: 'cyzus',
      repo: 'suzent',
      number: 1182,
      key: 'cyzus/suzent#1182',
      url: 'https://github.com/cyzus/suzent/pull/1182',
    });

    expect(
      parseGitHubPullRequestUrl('https://www.github.com/Cyzus/Suzent/pull/42/files?w=1#diff-1')
    ).toEqual({
      owner: 'Cyzus',
      repo: 'Suzent',
      number: 42,
      key: 'cyzus/suzent#42',
      subpath: 'files',
      url: 'https://www.github.com/Cyzus/Suzent/pull/42/files?w=1#diff-1',
    });
  });

  it('ignores non-PR URLs and non-GitHub hosts', () => {
    expect(parseGitHubPullRequestUrl('https://github.com/cyzus/suzent/issues/1182')).toBeNull();
    expect(parseGitHubPullRequestUrl('https://github.com/cyzus/suzent/pulls')).toBeNull();
    expect(parseGitHubPullRequestUrl('https://gitlab.com/cyzus/suzent/pull/1182')).toBeNull();
    expect(parseGitHubPullRequestUrl('https://github.com/cyzus/suzent/pull/0')).toBeNull();
    expect(parseGitHubPullRequestUrl('not-a-url')).toBeNull();
  });
});

describe('usePullRequestStatusStore', () => {
  beforeEach(() => {
    usePullRequestStatusStore.getState().clear();
  });

  it('syncs repo and standalone PR statuses without downgrading hydrated entries', () => {
    const hydrated: GitPullRequestStatus = {
      number: 1182,
      title: 'feat(acp): add Antigravity ACP agent',
      state: 'MERGED',
      url: 'https://github.com/cyzus/suzent/pull/1182',
      owner: 'cyzus',
      repo: 'suzent',
    };
    const stub: GitPullRequestStatus = {
      number: 1182,
      title: '',
      state: '',
      url: 'https://github.com/cyzus/suzent/pull/1182',
      owner: 'cyzus',
      repo: 'suzent',
    };

    const repo = { pr: hydrated } as GitRepositoryStatus;
    syncGitStatusPullRequests([repo], [stub]);

    const stored = usePullRequestStatusStore.getState().byKey['cyzus/suzent#1182'];
    expect(stored?.state).toBe('MERGED');
    expect(stored?.title).toBe('feat(acp): add Antigravity ACP agent');

    const snapshotBefore = usePullRequestStatusStore.getState().byKey;
    usePullRequestStatusStore.getState().upsertPullRequests([{ ...hydrated }]);
    expect(usePullRequestStatusStore.getState().byKey).toBe(snapshotBefore);
  });

  it('derives identity key from URL when owner and repo are absent', () => {
    expect(
      prIdentityKey({
        number: 907,
        title: 'fix spacing',
        state: 'OPEN',
        url: 'https://github.com/cyzus/suzent/pull/907',
      })
    ).toBe('cyzus/suzent#907');
  });
});

describe('on-demand pull request status loading, batching, and tiered caching', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2027-01-02T12:00:00Z'));
    usePullRequestStatusStore.getState().clear();
  });

  afterEach(() => {
    usePullRequestStatusStore.getState().clear();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('batches and deduplicates visible PR chips within the debounce window and skips hydrated ones', async () => {
    usePullRequestStatusStore.getState().upsertPullRequests([
      {
        number: 1182,
        title: 'Already hydrated',
        state: 'MERGED',
        url: 'https://github.com/cyzus/suzent/pull/1182',
        owner: 'cyzus',
        repo: 'suzent',
      },
    ]);

    const spy = vi.spyOn(api, 'fetchPullRequestStatuses').mockResolvedValue({
      pull_requests: [
        {
          number: 1288,
          title: 'feat(heartbeat): Regent-only heartbeat UX',
          state: 'OPEN',
          is_draft: false,
          url: 'https://github.com/cyzus/suzent/pull/1288',
          owner: 'cyzus',
          repo: 'suzent',
          ci_status: 'PASSING',
          ci_passed: 6,
          ci_total: 6,
        },
      ],
      unavailable: ['cyzus/suzent#404'],
    });

    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 1182 });
    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 1288 });
    requestPullRequestStatusOnVisible({ owner: 'Cyzus', repo: 'Suzent', number: 1288 });
    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 404 });

    expect(spy).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(PR_BATCH_WINDOW_MS);

    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy).toHaveBeenCalledWith(
      [
        { owner: 'cyzus', repo: 'suzent', number: 1288 },
        { owner: 'cyzus', repo: 'suzent', number: 404 },
      ],
      { refresh: false }
    );

    const state = usePullRequestStatusStore.getState();
    expect(state.byKey['cyzus/suzent#1288']?.state).toBe('OPEN');
    expect(state.metaByKey['cyzus/suzent#1288']?.status).toBe('loaded');
    expect(state.metaByKey['cyzus/suzent#404']?.status).toBe('unavailable');
  });

  it('fetches immediately on hover for missing-status PRs and updates in place', async () => {
    let resolveFetch!: (val: api.PullRequestStatusBatchResponse) => void;
    const pending = new Promise<api.PullRequestStatusBatchResponse>((resolve) => {
      resolveFetch = resolve;
    });
    const spy = vi.spyOn(api, 'fetchPullRequestStatuses').mockReturnValue(pending);

    // Queue via viewport first, then hover immediately before debounce fires.
    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 1288 });
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 1288 });

    expect(spy).toHaveBeenCalledTimes(1);
    expect(usePullRequestStatusStore.getState().metaByKey['cyzus/suzent#1288']?.status).toBe(
      'loading'
    );

    // Advancing the viewport timer does not trigger a duplicate fetch.
    await vi.advanceTimersByTimeAsync(PR_BATCH_WINDOW_MS);
    expect(spy).toHaveBeenCalledTimes(1);

    resolveFetch({
      pull_requests: [
        {
          number: 1288,
          title: 'Immediate hover load',
          state: 'OPEN',
          url: 'https://github.com/cyzus/suzent/pull/1288',
          owner: 'cyzus',
          repo: 'suzent',
        },
      ],
      unavailable: [],
    });
    await vi.advanceTimersByTimeAsync(0);

    expect(usePullRequestStatusStore.getState().byKey['cyzus/suzent#1288']?.title).toBe(
      'Immediate hover load'
    );
    expect(usePullRequestStatusStore.getState().metaByKey['cyzus/suzent#1288']?.status).toBe(
      'loaded'
    );
  });

  it('applies tiered TTLs: short SWR for OPEN/DRAFT, long cache for MERGED/CLOSED, negative cache on failure', async () => {
    const spy = vi
      .spyOn(api, 'fetchPullRequestStatuses')
      .mockResolvedValueOnce({
        pull_requests: [
          {
            number: 1300,
            title: 'Active PR',
            state: 'OPEN',
            url: 'https://github.com/cyzus/suzent/pull/1300',
            owner: 'cyzus',
            repo: 'suzent',
            ci_status: 'PENDING',
            ci_passed: 2,
            ci_total: 4,
          },
          {
            number: 1200,
            title: 'Merged PR',
            state: 'MERGED',
            url: 'https://github.com/cyzus/suzent/pull/1200',
            owner: 'cyzus',
            repo: 'suzent',
          },
        ],
        unavailable: ['cyzus/suzent#9999'],
      })
      .mockResolvedValueOnce({
        pull_requests: [
          {
            number: 1300,
            title: 'Active PR',
            state: 'OPEN',
            url: 'https://github.com/cyzus/suzent/pull/1300',
            owner: 'cyzus',
            repo: 'suzent',
            ci_status: 'PASSING',
            ci_passed: 4,
            ci_total: 4,
          },
        ],
        unavailable: [],
      })
      .mockRejectedValueOnce(new Error('offline'));

    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 1300 });
    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 1200 });
    requestPullRequestStatusOnVisible({ owner: 'cyzus', repo: 'suzent', number: 9999 });
    await vi.advanceTimersByTimeAsync(PR_BATCH_WINDOW_MS);
    expect(spy).toHaveBeenCalledTimes(1);

    // Within TTL: hovering OPEN, MERGED, or negative-cached PR does not re-fetch.
    vi.advanceTimersByTime(60_000);
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 1300 });
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 1200 });
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 9999 });
    expect(spy).toHaveBeenCalledTimes(1);

    // After OPEN TTL (3 min): hovering OPEN silently revalidates (SWR) without entering loading state,
    // while MERGED (1 hr TTL) and unavailable (5 min TTL) still stay cached.
    vi.advanceTimersByTime(PR_OPEN_TTL_MS);
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 1300 });
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 1200 });
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 9999 });
    expect(spy).toHaveBeenCalledTimes(2);
    expect(usePullRequestStatusStore.getState().metaByKey['cyzus/suzent#1300']?.status).toBe(
      'loaded'
    );
    await vi.advanceTimersByTimeAsync(0);
    expect(usePullRequestStatusStore.getState().byKey['cyzus/suzent#1300']?.ci_status).toBe(
      'PASSING'
    );

    // After negative TTL (5 min total): hovering previously failed PR retries and degrades cleanly on network error.
    vi.advanceTimersByTime(PR_NEGATIVE_TTL_MS);
    requestPullRequestStatusOnHover({ owner: 'cyzus', repo: 'suzent', number: 9999 });
    expect(spy).toHaveBeenCalledTimes(3);
    await vi.advanceTimersByTimeAsync(0);
    expect(usePullRequestStatusStore.getState().metaByKey['cyzus/suzent#9999']?.status).toBe(
      'unavailable'
    );

    // Manual force refresh bypasses terminal and negative TTLs.
    spy.mockResolvedValueOnce({
      pull_requests: [
        {
          number: 1200,
          title: 'Merged PR',
          state: 'MERGED',
          url: 'https://github.com/cyzus/suzent/pull/1200',
          owner: 'cyzus',
          repo: 'suzent',
        },
      ],
      unavailable: [],
    });
    expect(PR_TERMINAL_TTL_MS).toBeGreaterThan(PR_OPEN_TTL_MS);
    await refreshPullRequestStatus({ owner: 'cyzus', repo: 'suzent', number: 1200 });
    expect(spy).toHaveBeenCalledTimes(4);
    expect(spy).toHaveBeenLastCalledWith([{ owner: 'cyzus', repo: 'suzent', number: 1200 }], {
      refresh: true,
    });
  });
});
