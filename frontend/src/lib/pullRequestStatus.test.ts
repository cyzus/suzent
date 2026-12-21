import { beforeEach, describe, expect, it } from 'vitest';
import type { GitPullRequestStatus, GitRepositoryStatus } from './api';
import {
  parseGitHubPullRequestUrl,
  prIdentityKey,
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
