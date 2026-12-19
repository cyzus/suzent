import type { JSX } from 'react';
import { useEffect, useState } from 'react';
import {
  ChevronRightIcon,
  Cog6ToothIcon,
  ComputerDesktopIcon,
  FolderIcon,
  HeartIcon,
} from '@heroicons/react/24/outline';
import { useChatCoreStore } from '../../hooks/useChatStore';
import { subscribeToBusPayloads } from '../../hooks/useEventBus';
import { useHeartbeatPulse } from '../../hooks/useHeartbeatPulse';
import { useHeartbeatToggle } from '../../hooks/useHeartbeatToggle';
import { useProjects } from '../../hooks/useProjects';
import { useI18n } from '../../i18n';
import {
  fetchChatGitStatus,
  shownComputer,
  shownComputerName,
  type GitPullRequestStatus,
  type GitRepositoryStatus,
} from '../../lib/api';
import { openUrl } from '../../lib/desktop';
import { FOCAL_CHAT_ID } from '../../lib/focalAgent';
import { pollWhileVisible } from '../../lib/visiblePolling';
import { BrutalOnOff } from '../BrutalOnOff';
import { HeartbeatPulse } from '../HeartbeatPulse';
import { ProjectSettingsDialog, SYSTEM_PROJECT_SLUGS } from '../ProjectSettingsDialog';

const GIT_STATUS_POLL_MS = 20_000;
export const GIT_STATUS_SWITCH_DEBOUNCE_MS = 180;

type PrStateKind = 'merged' | 'closed' | 'draft' | 'open';

function prStateMeta(
  t: ReturnType<typeof useI18n>['t'],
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

function PrStateIcon({
  pr,
  className = 'h-3.5 w-3.5 shrink-0',
}: {
  pr: GitPullRequestStatus;
  className?: string;
}): JSX.Element | null {
  const { t } = useI18n();
  const meta = prStateMeta(t, pr);
  if (!meta) return null;

  if (meta.kind === 'merged') {
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label={meta.label}
        className={`${className} ${meta.className}`}
      >
        <title>{meta.label}</title>
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="11.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M4.5 5.25c0 2.5 2 4.5 5.25 4.5" />
      </svg>
    );
  }

  if (meta.kind === 'closed') {
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label={meta.label}
        className={`${className} ${meta.className}`}
      >
        <title>{meta.label}</title>
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="12.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M11.5 7.5v3.25" />
        <path d="M10 2.5l3 3M13 2.5l-3 3" />
      </svg>
    );
  }

  if (meta.kind === 'draft') {
    return (
      <svg
        viewBox="0 0 16 16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label={meta.label}
        className={`${className} ${meta.className}`}
      >
        <title>{meta.label}</title>
        <circle cx="4.5" cy="3.5" r="1.75" />
        <circle cx="4.5" cy="12.5" r="1.75" />
        <circle cx="11.5" cy="12.5" r="1.75" />
        <path d="M4.5 5.25v5.5" />
        <path d="M11.5 6.5v.5M11.5 9v.5" />
      </svg>
    );
  }

  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      role="img"
      aria-label={meta.label}
      className={`${className} ${meta.className}`}
    >
      <title>{meta.label}</title>
      <circle cx="4.5" cy="3.5" r="1.75" />
      <circle cx="4.5" cy="12.5" r="1.75" />
      <circle cx="11.5" cy="12.5" r="1.75" />
      <path d="M4.5 5.25v5.5" />
      <path d="M8.5 3.5h1.5a1.5 1.5 0 0 1 1.5 1.5v5.75" />
    </svg>
  );
}

function prIdentityKey(pr: GitPullRequestStatus): string {
  const owner = (pr.owner || '').trim().toLowerCase();
  const repo = (pr.repo || '').trim().toLowerCase();
  if (owner && repo) return `${owner}/${repo}#${pr.number}`;
  return `${(pr.url || '').trim().toLowerCase()}#${pr.number}`;
}

function prCiBadge(
  t: ReturnType<typeof useI18n>['t'],
  pr: GitPullRequestStatus
): { label: string; className: string } | null {
  const total = pr.ci_total ?? 0;
  const status = (pr.ci_status || '').toUpperCase();
  if (total <= 0 || !status || status === 'NONE') return null;
  const passed = pr.ci_passed ?? 0;
  const failed = pr.ci_failed ?? 0;
  if (status === 'FAILING') {
    return {
      label: t('status.gitPrCiFailing', { failed: String(failed || 1), total: String(total) }),
      className: 'text-rose-700 dark:text-rose-400',
    };
  }
  if (status === 'PENDING') {
    return {
      label: t('status.gitPrCiPending', { passed: String(passed), total: String(total) }),
      className: 'text-amber-700 dark:text-amber-300',
    };
  }
  return {
    label: t('status.gitPrCiPassing', { passed: String(passed), total: String(total) }),
    className: 'text-emerald-700 dark:text-emerald-400',
  };
}

function prReviewBadge(
  t: ReturnType<typeof useI18n>['t'],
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

function prMergeBadge(
  t: ReturnType<typeof useI18n>['t'],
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

function isPrClosedOrMerged(pr: GitPullRequestStatus): boolean {
  const upper = (pr.state || '').toUpperCase();
  return upper === 'MERGED' || upper === 'CLOSED';
}

function PrStatusContent({
  pr,
  showBranch = false,
  compact = false,
}: {
  pr: GitPullRequestStatus;
  showBranch?: boolean;
  compact?: boolean;
}): JSX.Element {
  const { t } = useI18n();
  const prMeta = prStateMeta(t, pr);
  const hideMeta = compact || isPrClosedOrMerged(pr);
  const ciBadge = hideMeta ? null : prCiBadge(t, pr);
  const reviewBadge = hideMeta ? null : prReviewBadge(t, pr);
  const mergeBadge = hideMeta ? null : prMergeBadge(t, pr);
  const branchLabel = !hideMeta && showBranch && pr.head_branch ? pr.head_branch : null;
  const metaBadges = [ciBadge, reviewBadge, mergeBadge].filter(
    (entry): entry is { label: string; className: string } => entry !== null
  );
  const buttonTitle = [prMeta?.label, pr.title || `#${pr.number}`].filter(Boolean).join(' · ');

  return (
    <div className="space-y-0.5">
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <button
          type="button"
          onClick={() => void openUrl(pr.url)}
          title={buttonTitle}
          className="flex min-w-0 items-center gap-1.5 text-left text-neutral-600 hover:text-neutral-900 dark:text-neutral-300 dark:hover:text-white"
        >
          <PrStateIcon pr={pr} />
          <span className="shrink-0 font-mono text-neutral-500 dark:text-neutral-400">
            #{pr.number}
          </span>
          {pr.title && <span className="truncate">{pr.title}</span>}
        </button>
      </div>
      {(branchLabel || metaBadges.length > 0) && (
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 pl-5 font-mono text-[10px] text-neutral-500 dark:text-neutral-400">
          {branchLabel && (
            <span className="truncate max-w-[160px]" title={branchLabel}>
              {branchLabel}
            </span>
          )}
          {metaBadges.map((badge) => (
            <span key={badge.label} className={`shrink-0 ${badge.className}`}>
              {badge.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function folderName(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? path;
}

export function resolveEnvironmentDirectoryPath(
  workingDirectory: string | null | undefined,
  primaryRepo: GitRepositoryStatus | undefined
): string | null {
  if (primaryRepo?.is_worktree && primaryRepo.main_repo_path) {
    return primaryRepo.main_repo_path;
  }
  return workingDirectory || null;
}

export function splitDisplayPath(fullPath: string): { name: string; parent: string | null } {
  const trimmed = fullPath.replace(/[\\/]+$/, '');
  if (!trimmed) return { name: fullPath, parent: null };
  const lastSep = Math.max(trimmed.lastIndexOf('\\'), trimmed.lastIndexOf('/'));
  if (lastSep <= 0) return { name: trimmed, parent: null };
  const name = trimmed.slice(lastSep + 1);
  const parent = trimmed.slice(0, lastSep);
  return name ? { name, parent: parent || null } : { name: trimmed, parent: null };
}

function GitBranchIcon({ className }: { className?: string }): JSX.Element {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <circle cx="5" cy="3.5" r="1.5" />
      <circle cx="11" cy="5.5" r="1.5" />
      <circle cx="5" cy="12.5" r="1.5" />
      <path d="M5 5v6" />
      <path d="M11 7c0 2.5-1.5 3.5-6 3.5" />
    </svg>
  );
}

function useEnvironment() {
  const { config, backendConfig } = useChatCoreStore();
  const prefs = backendConfig?.userPreferences;
  return {
    model: config?.model || prefs?.model || backendConfig?.models?.[0] || null,
    sandbox: !!(config?.sandbox_enabled ?? prefs?.sandbox_enabled ?? backendConfig?.sandboxEnabled),
    permissionMode: config?.permission_mode ?? 'auto',
    // Volumes are "host:container"; the host side is what the user picked.
    volumes: (config?.sandbox_volumes ?? []).map((volume) =>
      volume.includes(':', 2) ? volume.substring(0, volume.lastIndexOf(':')) : volume
    ),
  };
}

export function startDebouncedGitStatusWatch(options: {
  chatId: string;
  debounceMs?: number;
  pollMs?: number;
  fetchStatus: (
    chatId: string,
    opts?: { refresh?: boolean; signal?: AbortSignal }
  ) => Promise<{ repositories?: GitRepositoryStatus[]; pull_requests?: GitPullRequestStatus[] }>;
  onRepositories: (repositories: GitRepositoryStatus[]) => void;
  onPullRequests?: (pullRequests: GitPullRequestStatus[]) => void;
  subscribeBus?: (handler: (msg: any) => void) => () => void;
  poll?: (fn: () => void, intervalMs: number) => () => void;
}): () => void {
  const {
    chatId,
    debounceMs = GIT_STATUS_SWITCH_DEBOUNCE_MS,
    pollMs = GIT_STATUS_POLL_MS,
    fetchStatus,
    onRepositories,
    onPullRequests,
    subscribeBus = subscribeToBusPayloads,
    poll = pollWhileVisible,
  } = options;

  let active = true;
  let currentController: AbortController | null = null;
  const refresh = async (forceRefresh = false) => {
    currentController?.abort();
    const controller = new AbortController();
    currentController = controller;
    try {
      const res = await fetchStatus(chatId, {
        ...(forceRefresh ? { refresh: true } : {}),
        signal: controller.signal,
      });
      if (!active || controller.signal.aborted) return;
      onRepositories(res.repositories || []);
      onPullRequests?.(res.pull_requests || []);
    } catch {
      if (!active || controller.signal.aborted) return;
      onRepositories([]);
      onPullRequests?.([]);
    } finally {
      if (currentController === controller) {
        currentController = null;
      }
    }
  };

  const initialTimer = setTimeout(() => {
    if (active) void refresh(false);
  }, debounceMs);
  // Refresh immediately when the background PR probe resolves or when a turn finishes.
  const unsubscribeBus = subscribeBus((msg) => {
    if (!active || !msg || msg.chat_id !== chatId) return;
    if (msg.event === 'git_status_updated') {
      void refresh(Boolean(msg.force_refresh));
    } else if (msg.event === 'stream_ended') {
      void refresh(true);
    }
  });
  const hasWindow = typeof window !== 'undefined';
  const onFocus = () => {
    if (typeof document === 'undefined' || document.visibilityState === 'visible') {
      void refresh(true);
    }
  };
  if (hasWindow) {
    window.addEventListener('focus', onFocus);
  }
  // Gentle visible fallback poll while the chat stays open.
  const stopPolling = poll(() => void refresh(false), pollMs);
  return () => {
    active = false;
    clearTimeout(initialTimer);
    currentController?.abort();
    currentController = null;
    unsubscribeBus();
    if (hasWindow) {
      window.removeEventListener('focus', onFocus);
    }
    stopPolling();
  };
}

export function useChatGitStatus(enabled = true): {
  repositories: GitRepositoryStatus[];
  pullRequests: GitPullRequestStatus[];
} {
  const { currentChatId, config } = useChatCoreStore();
  const project = useCurrentProject();
  const [repositories, setRepositories] = useState<GitRepositoryStatus[]>([]);
  const [pullRequests, setPullRequests] = useState<GitPullRequestStatus[]>([]);
  const volumesKey = (config?.sandbox_volumes ?? []).join('|');
  const worktreeKey = config?.worktree_path ?? '';
  const projectFoldersKey = [
    project?.workingDirectory ?? '',
    ...(project?.extraFolders ?? []),
  ].join('|');

  useEffect(() => {
    if (!enabled || !currentChatId || currentChatId === FOCAL_CHAT_ID) {
      setRepositories([]);
      setPullRequests([]);
      return;
    }

    return startDebouncedGitStatusWatch({
      chatId: currentChatId,
      fetchStatus: fetchChatGitStatus,
      onRepositories: setRepositories,
      onPullRequests: setPullRequests,
    });
  }, [enabled, currentChatId, volumesKey, worktreeKey, projectFoldersKey]);

  return { repositories, pullRequests };
}

export function useChatGitRepositories(enabled = true): GitRepositoryStatus[] {
  return useChatGitStatus(enabled).repositories;
}

/** Where the chat's tools run: this computer, or the one the app is showing. */
function runsIn(t: ReturnType<typeof useI18n>['t'], sandbox: boolean): string {
  if (!shownComputer()) {
    return t(sandbox ? 'sidebar.environment.sandbox' : 'sidebar.environment.host');
  }
  const name = shownComputerName() ?? t('account.otherComputer');
  return sandbox ? t('sidebar.environment.sandboxOn', { name }) : name;
}

export function EnvironmentGitPreviewLine({
  repositories,
  totalAdditions,
  totalDeletions,
  totalChanged,
}: {
  repositories: GitRepositoryStatus[];
  totalAdditions: number;
  totalDeletions: number;
  totalChanged: number;
}): JSX.Element | null {
  const { t } = useI18n();
  const primaryRepo = repositories[0];
  if (!primaryRepo) return null;
  const extraCount = repositories.length - 1;

  return (
    <div className="flex items-center gap-1.5 truncate font-mono text-[11px]">
      <span aria-hidden="true">⎇</span>
      {repositories.length > 1 && (
        <span className="truncate text-neutral-600 dark:text-neutral-300">{primaryRepo.name}:</span>
      )}
      <span className="truncate text-neutral-700 dark:text-neutral-200">{primaryRepo.branch}</span>
      {primaryRepo.is_worktree && (
        <span
          className={`shrink-0 font-sans text-[10px] ${
            primaryRepo.merged
              ? 'text-emerald-700 dark:text-emerald-400'
              : 'text-neutral-500 dark:text-neutral-400'
          }`}
        >
          {t(primaryRepo.merged ? 'status.gitWorktreeMerged' : 'status.gitWorktree')}
        </span>
      )}
      {primaryRepo.pr && (
        <span
          className={`inline-flex shrink-0 items-center gap-0.5 text-[10px] ${prStateMeta(t, primaryRepo.pr)?.className ?? 'text-neutral-500 dark:text-neutral-400'}`}
          title={[prStateMeta(t, primaryRepo.pr)?.label, primaryRepo.pr.title]
            .filter(Boolean)
            .join(' · ')}
        >
          <PrStateIcon pr={primaryRepo.pr} className="h-3 w-3 shrink-0" />
          <span>#{primaryRepo.pr.number}</span>
        </span>
      )}
      {(totalAdditions > 0 || totalDeletions > 0) && (
        <span className="inline-flex shrink-0 items-center gap-1">
          {totalAdditions > 0 && (
            <span className="text-emerald-700 dark:text-emerald-400">+{totalAdditions}</span>
          )}
          {totalDeletions > 0 && (
            <span className="text-rose-700 dark:text-rose-400">-{totalDeletions}</span>
          )}
        </span>
      )}
      {totalChanged > 0 && totalAdditions === 0 && totalDeletions === 0 && (
        <span className="shrink-0 text-amber-700 dark:text-amber-300">●{totalChanged}</span>
      )}
      {extraCount > 0 && (
        <span className="shrink-0 rounded-sm bg-neutral-200/80 px-1 text-[10px] text-neutral-600 dark:bg-zinc-700 dark:text-neutral-300">
          +{extraCount}
        </span>
      )}
    </div>
  );
}

/** One collapsed line: where and how this chat runs, plus active Git status. */
export function EnvironmentPreview(): JSX.Element {
  const { t } = useI18n();
  const env = useEnvironment();
  const repositories = useChatGitRepositories();
  const parts = [
    env.model?.split('/').pop(),
    runsIn(t, env.sandbox),
    t(`chatWindow.permissionModeInputLabels.${env.permissionMode}`),
  ].filter(Boolean);

  const totalAdditions = repositories.reduce((sum, r) => sum + r.additions, 0);
  const totalDeletions = repositories.reduce((sum, r) => sum + r.deletions, 0);
  const totalChanged = repositories.reduce((sum, r) => sum + r.total_changed, 0);

  return (
    <div className="mt-1 space-y-1 text-xs text-neutral-500 dark:text-neutral-400">
      <div className="truncate">{parts.join(' · ')}</div>
      <EnvironmentGitPreviewLine
        repositories={repositories}
        totalAdditions={totalAdditions}
        totalDeletions={totalDeletions}
        totalChanged={totalChanged}
      />
    </div>
  );
}

function Row({
  label,
  children,
  title,
}: {
  label: string;
  children: React.ReactNode;
  title?: string;
}): JSX.Element {
  return (
    <div className="flex items-center justify-between gap-3 py-1 text-xs">
      <span className="shrink-0 text-neutral-500 dark:text-neutral-400">{label}</span>
      <span
        className="min-w-0 truncate text-right text-neutral-700 dark:text-neutral-200"
        title={title}
      >
        {children}
      </span>
    </div>
  );
}

/** The current chat's project; the chat list may not hold chats opened from a project. */
function useCurrentProject() {
  const { currentChatProjectId } = useChatCoreStore();
  return useProjects().getProject(currentChatProjectId);
}

export function EnvironmentProjectName(): JSX.Element | null {
  const project = useCurrentProject();
  return project ? <>{project.name}</> : null;
}

export function EnvironmentGitCard({
  repo,
  multiRepo,
  collapsibleFiles = false,
}: {
  repo: GitRepositoryStatus;
  multiRepo: boolean;
  collapsibleFiles?: boolean;
}): JSX.Element {
  const { t } = useI18n();
  const [filesOpen, setFilesOpen] = useState(!collapsibleFiles);
  const hasFileList = repo.files.length > 0;

  const breakdownTooltip = [
    repo.staged > 0 ? t('status.gitStagedCount', { count: String(repo.staged) }) : null,
    repo.modified > 0 ? t('status.gitModifiedCount', { count: String(repo.modified) }) : null,
    repo.untracked > 0 ? t('status.gitUntrackedCount', { count: String(repo.untracked) }) : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="border border-neutral-200 bg-neutral-50/70 p-2 text-xs dark:border-zinc-700/80 dark:bg-zinc-800/50">
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5 font-mono text-[11px] text-neutral-800 dark:text-neutral-100">
          <GitBranchIcon className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500" />
          {multiRepo && (
            <span
              className="shrink-0 font-sans font-normal text-neutral-500 dark:text-neutral-400"
              title={repo.path}
            >
              {repo.name}:
            </span>
          )}
          <span className="truncate" title={repo.path}>
            {repo.branch}
            {repo.ahead > 0 ? ` ↑${repo.ahead}` : ''}
            {repo.behind > 0 ? ` ↓${repo.behind}` : ''}
          </span>
        </div>
        {repo.is_worktree ? (
          <span
            className={`shrink-0 text-[11px] ${
              repo.merged
                ? 'text-emerald-700 dark:text-emerald-400'
                : 'text-neutral-500 dark:text-neutral-400'
            }`}
            title={repo.path}
          >
            {t(repo.merged ? 'status.gitWorktreeMerged' : 'status.gitWorktree')}
          </span>
        ) : multiRepo ? (
          <span className="flex shrink-0 items-center gap-1 text-[11px] text-neutral-500 dark:text-neutral-400">
            {repo.primary && (
              <span className="border border-neutral-300 px-1 font-mono text-[9px] uppercase text-neutral-500 dark:border-zinc-600 dark:text-neutral-400">
                {t('status.gitPrimaryCwd')}
              </span>
            )}
            <span className="truncate max-w-[96px]" title={repo.path}>
              {repo.name}
            </span>
          </span>
        ) : null}
      </div>

      {repo.pr && (
        <div className="mt-1">
          <PrStatusContent pr={repo.pr} />
        </div>
      )}

      {repo.clean ? (
        <div className="mt-1 font-sans text-[11px] text-emerald-700 dark:text-emerald-400">
          {t('status.gitWorkingTreeClean')}
        </div>
      ) : (
        <div className="mt-1 space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10.5px] tabular-nums text-neutral-600 dark:text-neutral-300">
            <div className="flex flex-wrap items-center gap-2">
              {(repo.additions > 0 || repo.deletions > 0) && (
                <span>
                  <span className="text-emerald-700 dark:text-emerald-400">+{repo.additions}</span>{' '}
                  <span className="text-brutal-red">-{repo.deletions}</span>
                </span>
              )}
              {!collapsibleFiles && repo.staged > 0 && (
                <span className="font-sans">
                  {t('status.gitStagedCount', { count: String(repo.staged) })}
                </span>
              )}
              {!collapsibleFiles && repo.modified > 0 && (
                <span className="font-sans">
                  {t('status.gitModifiedCount', { count: String(repo.modified) })}
                </span>
              )}
              {!collapsibleFiles && repo.untracked > 0 && (
                <span className="font-sans">
                  {t('status.gitUntrackedCount', { count: String(repo.untracked) })}
                </span>
              )}
              {repo.conflicted > 0 && (
                <span className="font-sans text-brutal-red">
                  {t('status.gitConflictedCount', { count: String(repo.conflicted) })}
                </span>
              )}
            </div>
            {collapsibleFiles && hasFileList && (
              <button
                type="button"
                aria-expanded={filesOpen}
                title={breakdownTooltip || undefined}
                onClick={() => setFilesOpen((v) => !v)}
                className="inline-flex shrink-0 items-center gap-0.5 text-[10.5px] text-neutral-500 transition-colors hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-white"
              >
                <span>{repo.total_changed || repo.files.length}</span>
                <ChevronRightIcon
                  className={`h-3 w-3 transition-transform ${filesOpen ? 'rotate-90' : ''}`}
                  aria-hidden="true"
                />
              </button>
            )}
          </div>

          {hasFileList && filesOpen && (
            <div className="max-h-28 space-y-0.5 overflow-y-auto border-t border-neutral-200/80 pt-1 font-mono text-[10px] dark:border-zinc-700/80">
              {repo.files.map((file) => (
                <div key={file.path} className="flex items-center gap-1.5 truncate">
                  <span className="w-3 shrink-0 text-center font-bold text-neutral-500 dark:text-neutral-400">
                    {file.status}
                  </span>
                  <span
                    className="truncate text-neutral-700 dark:text-neutral-300"
                    title={file.path}
                  >
                    {file.path}
                  </span>
                </div>
              ))}
              {repo.total_changed > repo.files.length && (
                <div className="text-[9px] text-neutral-400">
                  {t('status.gitMoreFiles', {
                    count: String(repo.total_changed - repo.files.length),
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Compact standalone card for session-linked PRs not attached to a currently checked-out repo branch. */
export function PullRequestCard({ pr }: { pr: GitPullRequestStatus }): JSX.Element {
  return (
    <div className="border border-neutral-200 bg-neutral-50/70 p-2 text-xs shadow-none dark:border-zinc-700/80 dark:bg-zinc-800/50">
      <PrStatusContent pr={pr} showBranch />
    </div>
  );
}

/** Standalone Git status block rendered at the bottom of a normal chat's Overview. */
export function GitStatusSection({
  repositories,
  pullRequests = [],
}: {
  repositories: GitRepositoryStatus[];
  pullRequests?: GitPullRequestStatus[];
}): JSX.Element | null {
  const shownPrKeys = new Set(
    repositories
      .map((repo) => repo.pr)
      .filter((pr): pr is GitPullRequestStatus => !!pr)
      .map(prIdentityKey)
  );
  const standalonePrs = pullRequests.filter((pr) => !shownPrKeys.has(prIdentityKey(pr)));
  const openStandalonePrs = standalonePrs.filter((pr) => !isPrClosedOrMerged(pr));
  const historicalStandalonePrs = standalonePrs.filter(isPrClosedOrMerged);

  if (repositories.length === 0 && standalonePrs.length === 0) return null;
  return (
    <div className="space-y-1.5">
      {repositories.map((repo) => (
        <EnvironmentGitCard
          key={repo.path}
          repo={repo}
          multiRepo={repositories.length > 1}
          collapsibleFiles
        />
      ))}
      {openStandalonePrs.map((pr) => (
        <PullRequestCard key={prIdentityKey(pr)} pr={pr} />
      ))}
      {historicalStandalonePrs.length > 0 && (
        <div className="space-y-1 border-t border-neutral-200/70 pt-1.5 dark:border-zinc-800">
          {historicalStandalonePrs.map((pr) => (
            <PrStatusContent key={prIdentityKey(pr)} pr={pr} compact />
          ))}
        </div>
      )}
    </div>
  );
}

export function EnvironmentSummary({
  repositories: externalRepositories,
  pullRequests: externalPullRequests,
  onOpenFiles,
  showGitRow = true,
}: {
  repositories?: GitRepositoryStatus[];
  pullRequests?: GitPullRequestStatus[];
  onOpenFiles?: () => void;
  showGitRow?: boolean;
} = {}): JSX.Element {
  const { t } = useI18n();
  const env = useEnvironment();
  const shouldFetch = externalRepositories === undefined && externalPullRequests === undefined;
  const fetched = useChatGitStatus(shouldFetch);
  const repositories = externalRepositories ?? fetched.repositories;
  const pullRequests = externalPullRequests ?? fetched.pullRequests;
  const { updateProjectSettings } = useProjects();
  const project = useCurrentProject();
  const heartbeat = useHeartbeatToggle();
  const pulse = useHeartbeatPulse();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const workingDirectory = project?.workingDirectory;
  const primaryRepo = repositories.find((repo) => repo.primary);
  const primaryPr = primaryRepo?.pr ?? pullRequests[0] ?? null;
  const primaryPrMeta = primaryPr ? prStateMeta(t, primaryPr) : null;
  const displayDirectoryPath = resolveEnvironmentDirectoryPath(workingDirectory, primaryRepo);
  const splitDir = displayDirectoryPath ? splitDisplayPath(displayDirectoryPath) : null;
  const folders = [...new Set([...(project?.extraFolders ?? []), ...env.volumes])].filter(
    (folder) => folder !== workingDirectory
  );
  const runtimeLine = [
    env.model?.split('/').pop(),
    runsIn(t, env.sandbox),
    t(`chatWindow.permissionModeInputLabels.${env.permissionMode}`),
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="space-y-1.5">
      {project && (
        <div className="flex items-center justify-between gap-2 text-xs">
          <span
            className="flex min-w-0 items-center gap-1.5"
            title={runtimeLine || project.name}
          >
            <ComputerDesktopIcon
              className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500"
              aria-hidden="true"
            />
            <span className="truncate font-semibold text-neutral-900 dark:text-white">
              {project.name}
            </span>
          </span>
          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            title={t('projectSettings.title')}
            aria-label={t('projectSettings.title')}
            className="flex h-5 w-5 shrink-0 items-center justify-center text-neutral-400 transition-colors hover:bg-neutral-200 hover:text-neutral-900 dark:hover:bg-zinc-700 dark:hover:text-white"
          >
            <Cog6ToothIcon className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
      {!project && runtimeLine && (
        <div
          className="truncate text-[11px] text-neutral-500 dark:text-neutral-400"
          title={env.model ?? runtimeLine}
        >
          {runtimeLine}
        </div>
      )}
      {splitDir && displayDirectoryPath && (
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="flex min-w-0 items-center gap-1.5" title={displayDirectoryPath}>
            <FolderIcon
              className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500"
              aria-hidden="true"
            />
            <span className="min-w-0 truncate">
              <span className="text-neutral-800 dark:text-neutral-100">{splitDir.name}</span>
              {splitDir.parent && (
                <span className="text-neutral-400 dark:text-neutral-500"> · {splitDir.parent}</span>
              )}
            </span>
          </span>
          {onOpenFiles && (
            <button
              type="button"
              onClick={onOpenFiles}
              className="inline-flex shrink-0 items-center gap-0.5 font-sans text-[11px] text-neutral-500 transition-colors hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-white"
            >
              <span>{t('sidebar.tabs.files')}</span>
              <ChevronRightIcon className="h-3 w-3" aria-hidden="true" />
            </button>
          )}
        </div>
      )}
      {showGitRow && primaryRepo && (
        <div className="flex items-center justify-between gap-2 text-xs">
          <span
            className="flex min-w-0 items-center gap-1.5 font-mono text-[11.5px] text-neutral-800 dark:text-neutral-100"
            title={`${primaryRepo.branch} (${primaryRepo.path})`}
          >
            <GitBranchIcon className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500" />
            <span className="truncate">{primaryRepo.branch}</span>
          </span>
          {(primaryRepo.is_worktree || primaryPr) && (
            <span className="flex shrink-0 items-center gap-2">
              {primaryPr && (
                <button
                  type="button"
                  onClick={() => void openUrl(primaryPr.url)}
                  title={[primaryPrMeta?.label, primaryPr.title || `#${primaryPr.number}`]
                    .filter(Boolean)
                    .join(' · ')}
                  className={`inline-flex shrink-0 items-center gap-1 font-mono text-[10.5px] hover:underline ${
                    primaryPrMeta?.className ?? 'text-neutral-500 dark:text-neutral-400'
                  }`}
                >
                  <PrStateIcon pr={primaryPr} className="h-3 w-3 shrink-0" />
                  <span>#{primaryPr.number}</span>
                </button>
              )}
              {primaryRepo.is_worktree && (
                <span
                  className={`shrink-0 text-[11px] ${
                    primaryRepo.merged
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-neutral-400 dark:text-neutral-500'
                  }`}
                  title={primaryRepo.path}
                >
                  {t(primaryRepo.merged ? 'status.gitWorktreeMerged' : 'status.gitWorktree')}
                </span>
              )}
            </span>
          )}
        </div>
      )}
      {folders.length > 0 && (
        <Row label={t('sidebar.environment.mounted')} title={folders.join('\n')}>
          <span className="font-mono text-[11px]">{folders.map(folderName).join(', ')}</span>
        </Row>
      )}
      <div className="flex items-center justify-between gap-3 pt-0.5 text-xs">
        <span className="flex min-w-0 items-center gap-1.5 text-neutral-500 dark:text-neutral-400">
          <HeartIcon
            className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500"
            aria-hidden="true"
          />
          <span className="truncate">{t('chatWindow.heartbeatLabel')}</span>
        </span>
        <span className="flex items-center gap-2">
          {pulse.enabled && (
            <span
              title={pulse.text}
              className={`flex items-center gap-1 ${
                pulse.failure && !pulse.inFlightForChat
                  ? 'text-red-600 dark:text-red-400'
                  : 'text-neutral-500 dark:text-neutral-400'
              }`}
            >
              <HeartbeatPulse pulse={pulse} />
              <span className="sr-only">{pulse.text}</span>
            </span>
          )}
          <BrutalOnOff
            size="sm"
            checked={heartbeat.enabled}
            onChange={() => void heartbeat.toggle()}
            disabled={heartbeat.toggling}
          />
        </span>
      </div>
      {settingsOpen && project && (
        <ProjectSettingsDialog
          project={project}
          canRename={!SYSTEM_PROJECT_SLUGS.has(project.slug)}
          onSave={(update) => updateProjectSettings(project.id, update)}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </div>
  );
}
