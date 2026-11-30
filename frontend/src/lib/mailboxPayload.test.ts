import { describe, expect, it } from 'vitest';
import type { MailboxItem } from './api';
import { inspectMailboxPayload, safeHttpUrl, unwrapWebhookPayload } from './mailboxPayload';

function makeItem(overrides: Partial<MailboxItem> = {}): MailboxItem {
  return {
    id: 1,
    source_kind: 'webhook',
    source_name: 'github',
    event_type: 'pull_request.opened',
    signature: 'github:pull_request.opened:cyzus/suzent',
    summary: 'cyzus/suzent — #42 Improve inbox (opened)',
    headers: {},
    payload: '',
    route_status: 'notified',
    target_chat_id: null,
    target_label: 'You',
    rule_origin: 'pinned',
    reason: 'Pinned by user: send to You.',
    inbox_message_id: null,
    spooled_at: null,
    read_at: null,
    created_at: '2026-11-30T10:00:00Z',
    ...overrides,
  };
}

describe('mailboxPayload parser', () => {
  it('unwraps <webhook_payload> tags, headers, and truncated previews cleanly', () => {
    const wrapped = [
      '<webhook_payload>',
      'content-type: application/json',
      'x-github-event: pull_request',
      '',
      '{"hello": "<\\/webhook_payload>"}',
      '</webhook_payload>',
    ].join('\n');

    const res = unwrapWebhookPayload(wrapped);
    expect(res.headers).toEqual([
      { key: 'content-type', value: 'application/json' },
      { key: 'x-github-event', value: 'pull_request' },
    ]);
    expect(JSON.parse(res.body)).toEqual({ hello: '</webhook_payload>' });

    const truncated = '<webhook_payload>\nx-github-event: push\n\n{"partial": "trun';
    const partial = unwrapWebhookPayload(truncated);
    expect(partial.headers).toEqual([{ key: 'x-github-event', value: 'push' }]);
    expect(partial.body).toBe('{"partial": "trun');
  });

  it('allows only human-facing http/https URLs', () => {
    expect(safeHttpUrl('https://github.com/cyzus/suzent/pull/42')).toBe(
      'https://github.com/cyzus/suzent/pull/42'
    );
    expect(safeHttpUrl('https://api.github.com/repos/cyzus/suzent/pulls/42')).toBeNull();
    expect(safeHttpUrl('javascript:alert(1)')).toBeNull();
  });

  it('extracts branches, diff stats, labels, actor, body and GitHub URL from PR webhooks', () => {
    const body = {
      action: 'opened',
      sender: { login: 'octocat' },
      pull_request: {
        html_url: 'https://github.com/cyzus/suzent/pull/42',
        url: 'https://api.github.com/repos/cyzus/suzent/pulls/42',
        body: 'Refactors the inbox webhook detail view.',
        additions: 48,
        deletions: 12,
        changed_files: 3,
        head: { ref: 'feat/inbox-cards' },
        base: { ref: 'main' },
        labels: [{ name: 'ui' }, { name: 'enhancement' }],
      },
    };
    const item = makeItem({
      payload: `<webhook_payload>\nx-github-event: pull_request\n\n${JSON.stringify(body, null, 2)}\n</webhook_payload>`,
    });

    const parsed = inspectMailboxPayload(item);
    expect(parsed.isGithub).toBe(true);
    expect(parsed.hasStructuredSummary).toBe(true);
    expect(parsed.externalUrl).toBe('https://github.com/cyzus/suzent/pull/42');
    expect(parsed.badges).toEqual([
      { label: 'opened', tone: 'success' },
      { label: '+48 −12 · 3f', tone: 'neutral', mono: true },
      { label: 'ui', tone: 'neutral' },
      { label: 'enhancement', tone: 'neutral' },
    ]);
    expect(parsed.facts).toEqual([
      { label: 'branch', value: 'feat/inbox-cards → main', mono: true },
      { label: 'actor', value: '@octocat', mono: true },
    ]);
    expect(parsed.bodyText).toBe('Refactors the inbox webhook detail view.');
    expect(parsed.rawBody.startsWith('{')).toBe(true);
    expect(parsed.rawBody).not.toContain('<webhook_payload>');
  });

  it('extracts CI workflow failure details and push commit lists', () => {
    const wfBody = {
      action: 'completed',
      sender: { login: 'suzy' },
      workflow_run: {
        name: 'CI',
        conclusion: 'failure',
        head_branch: 'main',
        head_sha: '9f8e7d6c5b4a',
        head_commit: { message: 'Break build\n\nMore details' },
        html_url: 'https://github.com/cyzus/suzent/actions/runs/999',
      },
    };
    const wfParsed = inspectMailboxPayload(
      makeItem({
        event_type: 'workflow_run.failure',
        payload: `<webhook_payload>\n${JSON.stringify(wfBody)}\n</webhook_payload>`,
      })
    );
    expect(wfParsed.badges).toEqual([{ label: 'failure', tone: 'danger' }]);
    expect(wfParsed.facts).toContainEqual({
      label: 'commit',
      value: '9f8e7d6 · Break build',
      mono: true,
    });
    expect(wfParsed.externalUrl).toBe('https://github.com/cyzus/suzent/actions/runs/999');

    const pushBody = {
      ref: 'refs/heads/main',
      forced: true,
      pusher: { name: 'suzy' },
      compare: 'https://github.com/cyzus/suzent/compare/a...b',
      commits: Array.from({ length: 8 }, (_, idx) => ({
        id: `abcdef${idx}12345`,
        message: `Commit ${idx}\nextra`,
        author: { username: 'suzy' },
      })),
    };
    const pushParsed = inspectMailboxPayload(
      makeItem({
        event_type: 'push',
        payload: `<webhook_payload>\nx-github-event: push\n\n${JSON.stringify(pushBody)}\n</webhook_payload>`,
      })
    );
    expect(pushParsed.badges).toEqual([{ label: 'force push', tone: 'warning' }]);
    expect(pushParsed.commits).toHaveLength(6);
    expect(pushParsed.commits[0]).toEqual({
      sha: 'abcdef0',
      message: 'Commit 0',
      author: 'suzy',
    });
    expect(pushParsed.moreCommitsCount).toBe(2);
  });

  it('formats watched email events without leaking internal agent hints into the summary card', () => {
    const emailPayload = {
      account: 'acc-1',
      folder: 'INBOX',
      id: '882',
      from: 'Alice <alice@example.com>',
      subject: 'Invoice due',
      date: '2026-11-30 09:30',
      preview: 'Hi team, attached is the November invoice.',
      read_with: 'mail_read, using this account, folder and id',
    };
    const parsed = inspectMailboxPayload(
      makeItem({
        source_kind: 'email',
        source_name: 'me@example.com',
        event_type: 'message',
        summary: 'Alice <alice@example.com> — Invoice due',
        payload: `<webhook_payload>\n${JSON.stringify(emailPayload)}\n</webhook_payload>`,
      })
    );

    expect(parsed.hasStructuredSummary).toBe(true);
    expect(parsed.facts).toEqual([
      { label: 'from', value: 'Alice <alice@example.com>' },
      { label: 'account', value: 'me@example.com', mono: true },
      { label: 'date', value: '2026-11-30 09:30', mono: true },
    ]);
    expect(parsed.bodyText).toBe('Hi team, attached is the November invoice.');
  });

  it('summarizes generic custom JSON webhooks with status badge, facts and external link', () => {
    const alertPayload = {
      severity: 'critical',
      service: 'checkout-api',
      environment: 'production',
      message: '5xx error rate exceeded 5% over 5m',
      url: 'https://status.example.com/incidents/123',
    };
    const parsed = inspectMailboxPayload(
      makeItem({
        source_name: 'sentry',
        event_type: 'alert',
        summary: 'High 5xx rate',
        payload: `<webhook_payload>\n${JSON.stringify(alertPayload)}\n</webhook_payload>`,
      })
    );

    expect(parsed.badges).toEqual([{ label: 'critical', tone: 'danger' }]);
    expect(parsed.externalUrl).toBe('https://status.example.com/incidents/123');
    expect(parsed.bodyText).toBe('5xx error rate exceeded 5% over 5m');
    expect(parsed.facts).toEqual([
      { label: 'service', rawLabel: true, value: 'checkout-api', mono: true },
      { label: 'environment', rawLabel: true, value: 'production', mono: true },
    ]);
  });
});
