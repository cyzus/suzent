import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { I18nProvider } from '../../i18n';
import type { GitPullRequestStatus } from '../../lib/api';
import { parseGitHubPullRequestUrl, usePullRequestStatusStore } from '../../lib/pullRequestStatus';
import { PullRequestHoverCardContent, PullRequestLinkChip } from './PullRequestChip';

function renderEn(node: React.ReactNode): string {
  vi.stubGlobal('navigator', { language: 'en', languages: ['en'] });
  return renderToStaticMarkup(<I18nProvider>{node}</I18nProvider>);
}

function renderZh(node: React.ReactNode): string {
  vi.stubGlobal('navigator', { language: 'zh-CN', languages: ['zh-CN'] });
  return renderToStaticMarkup(<I18nProvider>{node}</I18nProvider>);
}

describe('PullRequestHoverCardContent', () => {
  const parsed = parseGitHubPullRequestUrl('https://github.com/cyzus/suzent/pull/1288')!;
  const href = 'https://github.com/cyzus/suzent/pull/1288';

  beforeEach(() => {
    usePullRequestStatusStore.getState().clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders loaded PR info without the removed bottom button bar', () => {
    const pr: GitPullRequestStatus = {
      number: 1288,
      title: 'feat(heartbeat): streamline Regent-only heartbeat UX',
      state: 'OPEN',
      is_draft: false,
      url: href,
      head_branch: 'feat/heartbeat-ux-regent-only',
      owner: 'cyzus',
      repo: 'suzent',
      review_status: 'APPROVED',
      merge_state: 'CLEAN',
      ci_status: 'PASSING',
      ci_passed: 9,
      ci_failed: 0,
      ci_pending: 0,
      ci_total: 9,
    };

    const htmlEn = renderEn(<PullRequestHoverCardContent parsed={parsed} href={href} pr={pr} />);
    expect(htmlEn).toContain('cyzus/suzent#1288');
    expect(htmlEn).toContain('Open');
    expect(htmlEn).toContain('feat(heartbeat): streamline Regent-only heartbeat UX');
    expect(htmlEn).toContain('feat/heartbeat-ux-regent-only');
    expect(htmlEn).toContain('CI 9/9');
    expect(htmlEn).toContain('Approved');
    expect(htmlEn).not.toContain('Open on GitHub');
    expect(htmlEn).not.toContain('Copy PR link');
    expect(htmlEn).not.toContain('<button');

    const htmlZh = renderZh(<PullRequestHoverCardContent parsed={parsed} href={href} pr={pr} />);
    expect(htmlZh).toContain('开启');
    expect(htmlZh).not.toContain('在 GitHub 打开');
    expect(htmlZh).not.toContain('复制 PR 链接');
  });

  it('renders consistent state colors for Merged, Draft, and Closed PRs', () => {
    const mergedHtml = renderEn(
      <PullRequestHoverCardContent
        parsed={parsed}
        href={href}
        pr={{
          number: 1288,
          title: 'Merged PR',
          state: 'MERGED',
          url: href,
        }}
      />
    );
    expect(mergedHtml).toContain('Merged');
    expect(mergedHtml).toContain('bg-purple-50');
    expect(mergedHtml).toContain('data-pr-icon="merged"');

    const draftHtml = renderEn(
      <PullRequestHoverCardContent
        parsed={parsed}
        href={href}
        pr={{
          number: 1288,
          title: 'Draft PR',
          state: 'OPEN',
          is_draft: true,
          url: href,
        }}
      />
    );
    expect(draftHtml).toContain('Draft');
    expect(draftHtml).toContain('bg-neutral-100');
    expect(draftHtml).toContain('data-pr-icon="draft"');

    const closedHtml = renderEn(
      <PullRequestHoverCardContent
        parsed={parsed}
        href={href}
        pr={{
          number: 1288,
          title: 'Closed PR',
          state: 'CLOSED',
          url: href,
        }}
      />
    );
    expect(closedHtml).toContain('Closed');
    expect(closedHtml).toContain('bg-rose-50');
    expect(closedHtml).toContain('data-pr-icon="closed"');
  });

  it('renders a minimal skeleton while loading without footer buttons', () => {
    const html = renderEn(
      <PullRequestHoverCardContent parsed={parsed} href={href} pr={undefined} isLoading />
    );
    expect(html).toContain('cyzus/suzent#1288');
    expect(html).toContain('data-pr-loading="true"');
    expect(html).toContain('animate-pulse');
    expect(html).not.toContain('Open on GitHub');
    expect(html).not.toContain('Copy PR link');
    expect(html).not.toContain('<button');
  });

  it('renders a quiet minimal fallback when PR status is unavailable', () => {
    const htmlEn = renderEn(
      <PullRequestHoverCardContent parsed={parsed} href={href} pr={undefined} isUnavailable />
    );
    expect(htmlEn).toContain('cyzus/suzent#1288');
    expect(htmlEn).toContain('data-pr-unavailable="true"');
    expect(htmlEn).toContain('Status unavailable');
    expect(htmlEn).not.toContain('Open on GitHub');
    expect(htmlEn).not.toContain('Copy PR link');

    const htmlZh = renderZh(
      <PullRequestHoverCardContent parsed={parsed} href={href} pr={undefined} isUnavailable />
    );
    expect(htmlZh).toContain('暂无状态信息');
    expect(htmlZh).not.toContain('在 GitHub 打开');
    expect(htmlZh).not.toContain('复制 PR 链接');
  });
});

describe('PullRequestLinkChip', () => {
  const parsed = parseGitHubPullRequestUrl('https://github.com/cyzus/suzent/pull/1288')!;
  const href = 'https://github.com/cyzus/suzent/pull/1288';

  beforeEach(() => {
    usePullRequestStatusStore.getState().clear();
  });

  afterEach(() => {
    usePullRequestStatusStore.getState().clear();
    vi.unstubAllGlobals();
  });

  it('renders neutral chip while loading or unavailable and upgrades when status arrives', () => {
    usePullRequestStatusStore.getState().setLookupMeta({
      [parsed.key]: { status: 'loading', updatedAt: Date.now(), expiresAt: 0 },
    });

    const loadingChip = renderEn(
      <PullRequestLinkChip parsed={parsed} href={href} rawText={href} onClick={() => undefined}>
        {href}
      </PullRequestLinkChip>
    );
    expect(loadingChip).toContain('data-pr-chip="cyzus/suzent#1288"');
    expect(loadingChip).toContain('data-pr-state="unknown"');
    expect(loadingChip).toContain('suzent#1288');
    expect(loadingChip).toContain('animate-pulse');

    usePullRequestStatusStore.getState().upsertPullRequests([
      {
        number: 1288,
        title: 'feat: heartbeat ux',
        state: 'OPEN',
        url: href,
        owner: 'cyzus',
        repo: 'suzent',
        ci_status: 'FAILING',
        ci_failed: 1,
        ci_total: 4,
      },
    ]);

    const loadedChip = renderEn(
      <PullRequestLinkChip parsed={parsed} href={href} rawText={href} onClick={() => undefined}>
        {href}
      </PullRequestLinkChip>
    );
    expect(loadedChip).toContain('data-pr-state="open"');
    expect(loadedChip).toContain('#1288');
    expect(loadedChip).toContain('feat: heartbeat ux');
    expect(loadedChip).toContain('bg-rose-600');
  });
});
