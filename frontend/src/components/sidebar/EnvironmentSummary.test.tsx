import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { tForLocale } from '../../i18n';
import type { GitRepositoryStatus } from '../../lib/api';
import {
  EnvironmentGitCard,
  EnvironmentGitPreviewLine,
  GIT_STATUS_SWITCH_DEBOUNCE_MS,
  resolveEnvironmentDirectoryPath,
  splitDisplayPath,
  startDebouncedGitStatusWatch,
} from './EnvironmentSummary';

vi.mock('../../i18n', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../i18n')>()),
  useI18n: () => ({
    t: (key: string, params?: Record<string, unknown>) => tForLocale('en', key, params),
    locale: 'en',
  }),
}));

const baseRepo: GitRepositoryStatus = {
  name: 'suzent',
  path: 'C:/Users/cyzus/.suzent/worktrees/suzent-abc123/wt-8a3f',
  primary: true,
  branch: 'suzent/wt-8a3f',
  commit: 'a1b2c3d',
  detached: false,
  ahead: 2,
  behind: 0,
  staged: 0,
  modified: 2,
  untracked: 1,
  conflicted: 0,
  additions: 148,
  deletions: 23,
  clean: false,
  total_changed: 3,
  files: [
    { path: 'src/suzent/core/worktree_manager.py', status: 'A' },
    { path: 'src/suzent/core/git_status.py', status: 'M' },
  ],
  is_worktree: true,
  worktree_slug: 'wt-8a3f',
  main_repo_path: 'D:/workspace/suzent',
  merged: false,
  pr: {
    number: 1019,
    title: 'Unified worktree isolation',
    state: 'OPEN',
    is_draft: false,
    url: 'https://github.com/cyzus/suzent/pull/1019',
  },
};

describe('EnvironmentSummary worktree & PR display', () => {
  it('renders calm worktree and PR state in preview line without bright yellow fill', () => {
    const html = renderToStaticMarkup(
      <EnvironmentGitPreviewLine
        repositories={[baseRepo]}
        totalAdditions={148}
        totalDeletions={23}
        totalChanged={3}
      />
    );
    expect(html).toContain('suzent/wt-8a3f');
    expect(html).toContain('Worktree');
    expect(html).toContain('#1019');
    expect(html).toContain('+148');
    expect(html).toContain('-23');
    expect(html).not.toContain('bg-brutal-yellow');
  });

  it('renders merged worktree label and PR state inside the expanded git card with zero action buttons', () => {
    const mergedRepo: GitRepositoryStatus = {
      ...baseRepo,
      clean: true,
      modified: 0,
      untracked: 0,
      additions: 0,
      deletions: 0,
      total_changed: 0,
      files: [],
      merged: true,
      pr: {
        ...baseRepo.pr!,
        state: 'MERGED',
      },
    };
    const html = renderToStaticMarkup(<EnvironmentGitCard repo={mergedRepo} multiRepo={false} />);
    expect(html).toContain('suzent/wt-8a3f');
    expect(html).toContain('Worktree · merged');
    expect(html).toContain('#1019');
    expect(html).toContain('Merged');
    expect(html).not.toContain('bg-brutal-yellow');
    expect(html).not.toContain('Clean');
  });

  it('keeps non-worktree main branch free of worktree and PR labels when none exist', () => {
    const plainRepo: GitRepositoryStatus = {
      ...baseRepo,
      branch: 'main',
      is_worktree: false,
      worktree_slug: null,
      merged: false,
      pr: null,
    };
    const html = renderToStaticMarkup(<EnvironmentGitCard repo={plainRepo} multiRepo={false} />);
    expect(html).toContain('main');
    expect(html).not.toContain('Worktree');
    expect(html).not.toContain('#1019');
  });

  it('splits Windows and POSIX working directories into leaf name and parent directory', () => {
    expect(splitDisplayPath('D:\\workspace\\suzent')).toEqual({
      name: 'suzent',
      parent: 'D:\\workspace',
    });
    expect(splitDisplayPath('/home/alice/projects/suzent/')).toEqual({
      name: 'suzent',
      parent: '/home/alice/projects',
    });
    expect(splitDisplayPath('suzent')).toEqual({
      name: 'suzent',
      parent: null,
    });
  });

  it('preserves the configured subdirectory working directory instead of replacing it with the repo root', () => {
    const repoRoot: GitRepositoryStatus = {
      ...baseRepo,
      path: 'D:\\workspace\\suzent',
      is_worktree: false,
      main_repo_path: null,
    };
    expect(resolveEnvironmentDirectoryPath('D:\\workspace\\suzent\\frontend', repoRoot)).toBe(
      'D:\\workspace\\suzent\\frontend'
    );
    expect(resolveEnvironmentDirectoryPath('D:\\workspace\\notes', undefined)).toBe(
      'D:\\workspace\\notes'
    );
    expect(resolveEnvironmentDirectoryPath('D:\\workspace\\suzent', baseRepo)).toBe(
      'D:/workspace/suzent'
    );
  });
});

describe('EnvironmentSummary git-status switch debounce & cancellation', () => {
  it('debounces rapid chat switches so only the final chat fetches git status', async () => {
    vi.useFakeTimers();
    try {
      const fetchStatus = vi.fn().mockResolvedValue({ repositories: [baseRepo] });
      const onRepositories = vi.fn();

      const stopA = startDebouncedGitStatusWatch({
        chatId: 'chat-a',
        fetchStatus,
        onRepositories,
        subscribeBus: () => () => {},
        poll: () => () => {},
      });
      vi.advanceTimersByTime(60);
      stopA();

      const stopB = startDebouncedGitStatusWatch({
        chatId: 'chat-b',
        fetchStatus,
        onRepositories,
        subscribeBus: () => () => {},
        poll: () => () => {},
      });
      vi.advanceTimersByTime(60);
      stopB();

      const stopC = startDebouncedGitStatusWatch({
        chatId: 'chat-c',
        fetchStatus,
        onRepositories,
        subscribeBus: () => () => {},
        poll: () => () => {},
      });

      expect(fetchStatus).not.toHaveBeenCalled();

      await vi.advanceTimersByTimeAsync(GIT_STATUS_SWITCH_DEBOUNCE_MS);
      expect(fetchStatus).toHaveBeenCalledTimes(1);
      expect(fetchStatus.mock.calls[0][0]).toBe('chat-c');
      expect(onRepositories).toHaveBeenCalledWith([baseRepo]);

      stopC();
    } finally {
      vi.useRealTimers();
    }
  });

  it('aborts an in-flight git status fetch and drops stale responses on chat switch', async () => {
    vi.useFakeTimers();
    try {
      let capturedSignal: AbortSignal | undefined;
      let resolveFetch!: (val: { repositories: GitRepositoryStatus[] }) => void;
      const fetchStatus = vi.fn().mockImplementation((_chatId, opts?: { signal?: AbortSignal }) => {
        capturedSignal = opts?.signal;
        return new Promise<{ repositories: GitRepositoryStatus[] }>((resolve) => {
          resolveFetch = resolve;
        });
      });
      const onRepositories = vi.fn();

      const stop = startDebouncedGitStatusWatch({
        chatId: 'chat-slow',
        fetchStatus,
        onRepositories,
        subscribeBus: () => () => {},
        poll: () => () => {},
      });

      vi.advanceTimersByTime(GIT_STATUS_SWITCH_DEBOUNCE_MS);
      expect(fetchStatus).toHaveBeenCalledTimes(1);
      expect(capturedSignal?.aborted).toBe(false);

      // Switching chats while fetch is in flight aborts signal and ignores late resolution.
      stop();
      expect(capturedSignal?.aborted).toBe(true);

      resolveFetch({ repositories: [baseRepo] });
      await Promise.resolve();
      expect(onRepositories).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });
});
