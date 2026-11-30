import type { MailboxItem } from './api';

export type BadgeTone = 'neutral' | 'success' | 'danger' | 'warning' | 'info';

export interface PayloadBadge {
  label: string;
  tone?: BadgeTone;
  mono?: boolean;
}

export interface PayloadFact {
  /** Either an i18n subkey under `mailboxView.payload.fields.*` or a raw JSON key when `rawLabel` is true. */
  label: string;
  rawLabel?: boolean;
  value: string;
  mono?: boolean;
}

export interface PayloadCommit {
  sha: string;
  message: string;
  author?: string;
}

export interface ParsedMailboxPayload {
  rawBody: string;
  isJson: boolean;
  isGithub: boolean;
  headers: Array<{ key: string; value: string }>;
  externalUrl: string | null;
  badges: PayloadBadge[];
  facts: PayloadFact[];
  commits: PayloadCommit[];
  moreCommitsCount: number;
  bodyText: string | null;
  hasStructuredSummary: boolean;
}

const PAYLOAD_OPEN = '<webhook_payload>';
const PAYLOAD_CLOSE = '</webhook_payload>';
const HEADER_LINE_RE = /^[a-z0-9][a-z0-9-_]*:\s+.+$/i;

function str(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

function rec(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function firstLine(text: string): string {
  return text.split(/\r?\n/, 1)[0].trim();
}

/** Only allow http/https human-facing URLs; skip machine API endpoints like api.github.com. */
export function safeHttpUrl(value: unknown): string | null {
  const raw = str(value);
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return null;
    if (parsed.hostname === 'api.github.com') return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

/** Strip `<webhook_payload>` wrapper and split any leading HTTP header lines from the body. */
export function unwrapWebhookPayload(raw: string): {
  headers: Array<{ key: string; value: string }>;
  body: string;
} {
  let text = (raw || '').trim();
  if (text.startsWith(PAYLOAD_OPEN)) {
    text = text.slice(PAYLOAD_OPEN.length).replace(/^\r?\n/, '');
  }
  if (text.endsWith(PAYLOAD_CLOSE)) {
    text = text.slice(0, -PAYLOAD_CLOSE.length).replace(/\r?\n$/, '');
  }
  text = text.replace(/<\\\/webhook_payload/g, '</webhook_payload');

  const headers: Array<{ key: string; value: string }> = [];
  if (!text.startsWith('{') && !text.startsWith('[')) {
    const blankIdx = text.search(/\r?\n\r?\n/);
    if (blankIdx > 0) {
      const headChunk = text.slice(0, blankIdx).trim();
      const headLines = headChunk.split(/\r?\n/);
      if (headLines.length > 0 && headLines.every((line) => HEADER_LINE_RE.test(line))) {
        for (const line of headLines) {
          const sep = line.indexOf(':');
          headers.push({
            key: line.slice(0, sep).trim().toLowerCase(),
            value: line.slice(sep + 1).trim(),
          });
        }
        text = text.slice(blankIdx).trim();
      }
    }
  }

  if (text === '(empty body)') text = '';
  return { headers, body: text };
}

function toneForStatus(word: string): BadgeTone {
  const lower = word.toLowerCase();
  if (
    [
      'failure',
      'failed',
      'error',
      'fatal',
      'critical',
      'timed_out',
      'action_required',
      'changes_requested',
      'down',
      'rejected',
    ].includes(lower)
  ) {
    return 'danger';
  }
  if (
    [
      'success',
      'succeeded',
      'passed',
      'opened',
      'reopened',
      'approved',
      'resolved',
      'ok',
      'up',
      'healthy',
      'published',
    ].includes(lower)
  ) {
    return 'success';
  }
  if (
    [
      'warning',
      'warn',
      'degraded',
      'in_progress',
      'queued',
      'requested',
      'waiting',
      'pending',
      'prerelease',
      'forced',
    ].includes(lower)
  ) {
    return 'warning';
  }
  if (['merged', 'commented', 'review_ready', 'ready_for_review', 'info'].includes(lower)) {
    return 'info';
  }
  return 'neutral';
}

function extractLabels(rawLabels: unknown): string[] {
  if (!Array.isArray(rawLabels)) return [];
  const names: string[] = [];
  for (const entry of rawLabels) {
    const name = typeof entry === 'string' ? str(entry) : str(rec(entry)?.name);
    if (name && !names.includes(name)) names.push(name);
  }
  return names.slice(0, 8);
}

function parseGithubPayload(
  item: MailboxItem,
  data: Record<string, unknown>,
  headerMap: Map<string, string>
): Omit<ParsedMailboxPayload, 'rawBody' | 'isJson' | 'headers'> {
  const badges: PayloadBadge[] = [];
  const facts: PayloadFact[] = [];
  const commits: PayloadCommit[] = [];
  let moreCommitsCount = 0;
  let bodyText: string | null = null;
  let externalUrl: string | null = null;

  const ghEvent = (
    headerMap.get('x-github-event') ||
    item.event_type.split('.', 1)[0] ||
    ''
  ).toLowerCase();
  const action = str(data.action)?.toLowerCase() ?? null;
  const sender = str(rec(data.sender)?.login) || str(rec(data.actor)?.login);
  const repoObj = rec(data.repository);
  const repoName = str(repoObj?.full_name);

  const pr = rec(data.pull_request);
  const issue = rec(data.issue);
  const comment = rec(data.comment);
  const review = rec(data.review);
  const wfRun = rec(data.workflow_run);
  const checkRun = rec(data.check_run);
  const checkSuite = rec(data.check_suite);
  const release = rec(data.release);

  if (pr) {
    if (pr.merged === true) {
      badges.push({ label: 'merged', tone: 'info' });
    } else if (pr.draft === true) {
      badges.push({ label: 'draft', tone: 'neutral' });
    } else if (action) {
      badges.push({ label: action.replace(/_/g, ' '), tone: toneForStatus(action) });
    }
    const reviewState = str(review?.state);
    if (reviewState) {
      badges.push({
        label: reviewState.toLowerCase().replace(/_/g, ' '),
        tone: toneForStatus(reviewState),
      });
    }
    if (
      typeof pr.additions === 'number' &&
      typeof pr.deletions === 'number' &&
      (pr.additions > 0 || pr.deletions > 0)
    ) {
      const filesSuffix =
        typeof pr.changed_files === 'number' && pr.changed_files > 0
          ? ` · ${pr.changed_files}f`
          : '';
      badges.push({
        label: `+${pr.additions} −${pr.deletions}${filesSuffix}`,
        tone: 'neutral',
        mono: true,
      });
    }
    for (const label of extractLabels(pr.labels)) {
      badges.push({ label, tone: 'neutral' });
    }
    const headRef = str(rec(pr.head)?.ref);
    const baseRef = str(rec(pr.base)?.ref);
    if (headRef && baseRef) {
      facts.push({ label: 'branch', value: `${headRef} → ${baseRef}`, mono: true });
    }
    if (sender) facts.push({ label: 'actor', value: `@${sender}`, mono: true });
    bodyText = str(comment?.body) || str(review?.body) || str(pr.body);
    externalUrl =
      safeHttpUrl(comment?.html_url) || safeHttpUrl(review?.html_url) || safeHttpUrl(pr.html_url);
  } else if (issue) {
    const state = action || str(issue.state);
    if (state) {
      badges.push({ label: state.replace(/_/g, ' '), tone: toneForStatus(state) });
    }
    if (comment) {
      badges.push({ label: 'comment', tone: 'info' });
    }
    for (const label of extractLabels(issue.labels)) {
      badges.push({ label, tone: 'neutral' });
    }
    if (sender) facts.push({ label: 'actor', value: `@${sender}`, mono: true });
    if (Array.isArray(issue.assignees) && issue.assignees.length > 0) {
      const logins = issue.assignees
        .map((a) => str(rec(a)?.login))
        .filter((v): v is string => Boolean(v))
        .map((v) => `@${v}`);
      if (logins.length > 0) {
        facts.push({ label: 'assignees', value: logins.join(', '), mono: true });
      }
    }
    bodyText = str(comment?.body) || str(issue.body);
    externalUrl = safeHttpUrl(comment?.html_url) || safeHttpUrl(issue.html_url);
  } else if (wfRun || checkRun || checkSuite) {
    const run = (wfRun || checkRun || checkSuite)!;
    const conclusion = str(run.conclusion) || str(run.status) || action;
    if (conclusion) {
      badges.push({
        label: conclusion.replace(/_/g, ' '),
        tone: toneForStatus(conclusion),
      });
    }
    const name = str(run.name);
    if (name) facts.push({ label: 'workflow', value: name });
    const branch = str(run.head_branch);
    if (branch) facts.push({ label: 'branch', value: branch, mono: true });
    const sha = str(run.head_sha)?.slice(0, 7);
    const commitMsg = str(rec(run.head_commit)?.message);
    if (sha) {
      facts.push({
        label: 'commit',
        value: commitMsg ? `${sha} · ${firstLine(commitMsg)}` : sha,
        mono: true,
      });
    }
    if (sender) facts.push({ label: 'actor', value: `@${sender}`, mono: true });
    const output = rec(run.output);
    bodyText = str(output?.summary) || str(output?.title);
    externalUrl = safeHttpUrl(run.html_url);
  } else if (ghEvent === 'push' || Array.isArray(data.commits)) {
    const ref = str(data.ref)?.replace(/^refs\/(heads|tags)\//, '');
    if (ref) facts.push({ label: 'branch', value: ref, mono: true });
    if (data.forced === true) badges.push({ label: 'force push', tone: 'warning' });
    const pusher = str(rec(data.pusher)?.name) || (sender ? `@${sender}` : null);
    if (pusher) facts.push({ label: 'actor', value: pusher, mono: true });
    const rawCommits = Array.isArray(data.commits) ? data.commits : [];
    for (const entry of rawCommits.slice(0, 6)) {
      const c = rec(entry);
      if (!c) continue;
      const sha = (str(c.id) || '').slice(0, 7);
      const message = firstLine(str(c.message) || '');
      const authorObj = rec(c.author);
      const author = str(authorObj?.username) || str(authorObj?.name) || undefined;
      if (sha || message) commits.push({ sha, message, author });
    }
    if (rawCommits.length > commits.length) {
      moreCommitsCount = rawCommits.length - commits.length;
    }
    externalUrl = safeHttpUrl(data.compare) || safeHttpUrl(rec(data.head_commit)?.url);
  } else if (release) {
    const tag = str(release.tag_name);
    if (tag) badges.push({ label: tag, tone: 'info', mono: true });
    if (release.prerelease === true) badges.push({ label: 'pre-release', tone: 'warning' });
    if (release.draft === true) badges.push({ label: 'draft', tone: 'neutral' });
    const author = str(rec(release.author)?.login) || sender;
    if (author) facts.push({ label: 'actor', value: `@${author}`, mono: true });
    bodyText = str(release.body);
    externalUrl = safeHttpUrl(release.html_url);
  } else if (ghEvent === 'ping' || data.zen) {
    badges.push({ label: 'ping', tone: 'success' });
    if (repoName) facts.push({ label: 'repo', value: repoName, mono: true });
    const hookEvents = rec(data.hook)?.events;
    if (Array.isArray(hookEvents) && hookEvents.length > 0) {
      facts.push({
        label: 'events',
        value: hookEvents.map(String).join(', '),
        mono: true,
      });
    }
    bodyText = str(data.zen);
    externalUrl = safeHttpUrl(repoObj?.html_url);
  } else {
    if (action) badges.push({ label: action.replace(/_/g, ' '), tone: toneForStatus(action) });
    if (repoName) facts.push({ label: 'repo', value: repoName, mono: true });
    if (sender) facts.push({ label: 'actor', value: `@${sender}`, mono: true });
    externalUrl = safeHttpUrl(data.html_url) || safeHttpUrl(repoObj?.html_url);
  }

  const hasStructuredSummary =
    badges.length > 0 ||
    facts.length > 0 ||
    commits.length > 0 ||
    Boolean(bodyText) ||
    Boolean(externalUrl);

  return {
    isGithub: true,
    externalUrl,
    badges,
    facts,
    commits,
    moreCommitsCount,
    bodyText,
    hasStructuredSummary,
  };
}

function parseEmailPayload(
  item: MailboxItem,
  data: Record<string, unknown>
): Omit<ParsedMailboxPayload, 'rawBody' | 'isJson' | 'headers'> {
  const facts: PayloadFact[] = [];
  const sender = str(data.from);
  const date = str(data.date);
  if (sender) facts.push({ label: 'from', value: sender });
  if (item.source_name) facts.push({ label: 'account', value: item.source_name, mono: true });
  if (date) facts.push({ label: 'date', value: date, mono: true });
  const bodyText = str(data.preview) || str(data.body) || str(data.text);

  return {
    isGithub: false,
    externalUrl: null,
    badges: [],
    facts,
    commits: [],
    moreCommitsCount: 0,
    bodyText,
    hasStructuredSummary: facts.length > 0 || Boolean(bodyText),
  };
}

const BODY_KEYS = ['body', 'message', 'description', 'text', 'detail', 'error', 'output'];
const STATUS_KEYS = ['status', 'severity', 'level', 'state', 'conclusion', 'action'];
const URL_KEYS = ['html_url', 'web_url', 'permalink', 'link', 'url'];
const SKIP_FACT_KEYS = new Set([
  ...BODY_KEYS,
  ...STATUS_KEYS,
  ...URL_KEYS,
  'thread_id',
  'read_with',
]);

function formatScalarFact(value: unknown): string | null {
  if (typeof value === 'string') {
    const clean = value.trim();
    return clean && clean.length <= 160 ? clean : null;
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  if (
    Array.isArray(value) &&
    value.length > 0 &&
    value.length <= 6 &&
    value.every((v) => typeof v === 'string' || typeof v === 'number')
  ) {
    const joined = value.map(String).join(', ');
    return joined.length <= 160 ? joined : null;
  }
  return null;
}

function parseGenericJsonPayload(
  item: MailboxItem,
  data: Record<string, unknown>
): Omit<ParsedMailboxPayload, 'rawBody' | 'isJson' | 'headers'> {
  const badges: PayloadBadge[] = [];
  const facts: PayloadFact[] = [];

  for (const key of STATUS_KEYS) {
    const val = str(data[key]);
    if (val && val.length <= 32) {
      badges.push({ label: val, tone: toneForStatus(val) });
      break;
    }
  }

  let externalUrl: string | null = null;
  for (const key of URL_KEYS) {
    const candidate = safeHttpUrl(data[key]);
    if (candidate) {
      externalUrl = candidate;
      break;
    }
  }

  let bodyText: string | null = null;
  for (const key of BODY_KEYS) {
    const candidate = str(data[key]);
    if (candidate) {
      if (candidate !== item.summary.trim()) {
        bodyText = candidate;
      }
      break;
    }
  }

  for (const [key, val] of Object.entries(data)) {
    if (SKIP_FACT_KEYS.has(key)) continue;
    if ((key === 'title' || key === 'subject' || key === 'summary') && str(val) === item.summary) {
      continue;
    }
    const formatted = formatScalarFact(val);
    if (formatted !== null) {
      facts.push({
        label: key,
        rawLabel: true,
        value: formatted,
        mono: typeof val !== 'string' || /^[\w./:@-]+$/.test(formatted),
      });
      if (facts.length >= 8) break;
    }
  }

  const hasStructuredSummary =
    badges.length > 0 || facts.length > 0 || Boolean(bodyText) || Boolean(externalUrl);

  return {
    isGithub: false,
    externalUrl,
    badges,
    facts,
    commits: [],
    moreCommitsCount: 0,
    bodyText,
    hasStructuredSummary,
  };
}

export function inspectMailboxPayload(
  item: MailboxItem,
  fullPayload?: string | null
): ParsedMailboxPayload {
  const sourceText = fullPayload ?? item.payload ?? '';
  const unwrapped = unwrapWebhookPayload(sourceText);

  const headerMap = new Map<string, string>();
  for (const h of unwrapped.headers) headerMap.set(h.key, h.value);
  if (item.headers) {
    for (const [k, v] of Object.entries(item.headers)) {
      const key = k.toLowerCase();
      if (v && !headerMap.has(key)) headerMap.set(key, String(v));
    }
  }
  const mergedHeaders = Array.from(headerMap.entries()).map(([key, value]) => ({ key, value }));

  let parsedJson: unknown = null;
  let isJson = false;
  if (unwrapped.body.startsWith('{') || unwrapped.body.startsWith('[')) {
    try {
      parsedJson = JSON.parse(unwrapped.body);
      isJson = true;
    } catch {
      isJson = false;
    }
  }

  const obj = rec(parsedJson);
  if (obj) {
    const isGithub = item.source_name.toLowerCase() === 'github' || headerMap.has('x-github-event');
    const structured = isGithub
      ? parseGithubPayload(item, obj, headerMap)
      : item.source_kind === 'email'
        ? parseEmailPayload(item, obj)
        : parseGenericJsonPayload(item, obj);

    return {
      rawBody: unwrapped.body,
      isJson: true,
      headers: mergedHeaders,
      ...structured,
    };
  }

  const plainBody =
    unwrapped.body && unwrapped.body !== item.summary.trim() ? unwrapped.body : null;
  return {
    rawBody: unwrapped.body,
    isJson,
    isGithub: false,
    headers: mergedHeaders,
    externalUrl: null,
    badges: [],
    facts: [],
    commits: [],
    moreCommitsCount: 0,
    bodyText: isJson ? null : plainBody,
    hasStructuredSummary: !isJson && Boolean(plainBody),
  };
}
