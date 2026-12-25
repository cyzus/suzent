import type { Message } from '../types/api';
import { focalRequestText } from './focalAgent';
import { isQuietReply } from './quietReply';
import { stripAnsi } from './ansi';

export type TriggerKind =
  | 'agent'
  | 'scheduled'
  | 'heartbeat'
  | 'goal'
  | 'restart'
  | 'command'
  | 'subagent'
  | 'subagentReply'
  | 'batch'
  | 'other';

export type TriggerState = 'replied' | 'quiet' | 'pending';

export interface ParsedTrigger {
  kind: TriggerKind;
  /** Who or what started the turn: a chat title, a job name, or the first line. */
  source: string;
  /** The sending chat's id, for agent messages. */
  reference?: string;
  /** What was said or returned, without the instructions around it meant for the model. */
  body: string;
  /** Rows with the same key come from the same source and can be merged. */
  key: string;
  /** A background shell command's result, for command triggers. */
  command?: CommandResult;
  /** How the work a trigger reports on ended. */
  outcome?: TriggerOutcome;
  /** What Regent is told about a session it follows, for agent triggers. */
  notice?: SessionNotice;
  /** How many results arrived together, for batch triggers. */
  count?: number;
}

export interface SessionNotice {
  status: 'blocked' | 'waiting' | 'finished' | 'failed';
  /** The one thing worth knowing at a glance: the reason, the question or the error. */
  detail: string;
}

export interface TriggerOutcome {
  status: 'completed' | 'failed';
  exitCode: string | null;
  elapsed: string | null;
}

export interface CommandResult extends TriggerOutcome {
  error: string;
  output: string;
}

export interface TriggerEntry {
  index: number;
  trigger: ParsedTrigger;
  timestamp?: string;
  /** replied: the agent answered; quiet: it answered with nothing for the user;
   *  pending: no answer yet. */
  state: TriggerState;
}

export interface TriggerPlan {
  /** Trigger rows folded into a later row, and the silent replies between them. */
  skipIndices: Set<number>;
  /** Runs with nothing shown between them, oldest first, drawn as one block at the last one's index. */
  rows: Map<number, TriggerEntry[][]>;
  /** Trigger runs shown as a reference on the reply they started, keyed by the reply's index. */
  replies: Map<number, TriggerEntry[]>;
}

const INBOX_MARKER = /<!--\s*suzent-agent-inbox:[\s\S]*?-->/gi;
const AGENT_HEADER = /^\[Agent message from (.+) \(([^)\n]+)\)\]\s*/;
const SCHEDULED_HEADER = /^\*\*Scheduled Task:\s*(.+?)\*\*\s*/;
const GOAL_HEADER = /^\[Goal mode\]\s*/;
const RESTART_HEADER = /^\[Suzent restarted\]\s*/;
const COMMAND_HEADER = /^Background shell command (\S+) (completed|failed)\.?[ \t]*\n?/;
const COMMAND_OUTPUT = /^Output \(last \d+ characters\):\n?/m;
const COMMAND_FOOTER = /\n?Use check_command for the retained full output if needed\.\s*$/;

// What the backend wraps around a trigger for the model; the row already says it.
const SCHEDULED_PREAMBLE =
  /^[^\n]*\n(?:Current local time: [^\n]*\n+)(?:Last run: [^\n]*(?:\n+|$))/;
const SESSION_REPLY_HEADER = /^Reply from session [^\n]* in project [^\n]*:\n+/;
const SESSION_NOTICE =
  /^(Task blocked|Session waiting on the user|Session finished|Session run failed) in project [^\n]*\.\n(?:Session: [^\n]*(?:\n|$))?/;
const SESSION_NOTICE_STATUS: Record<string, SessionNotice['status']> = {
  'Task blocked': 'blocked',
  'Session waiting on the user': 'waiting',
  'Session finished': 'finished',
  'Session run failed': 'failed',
};
const SESSION_NOTICE_DETAIL = /^(?:Reason|Needs|Error|- #\d+ [^\n:]*): (?!not given$)(.+)$/m;
const GOAL_FEEDBACK = /^Next verification gap to address: ([\s\S]+)$/m;
const HEARTBEAT_HEADER = /^\*\*Background Heartbeat Check\*\*\s*/;
const HEARTBEAT_RULES = /^[\s\S]*?Do not narrate that you are idle\.\s*/;
const SUBAGENT_RESULT = /^Sub-agent `?([^\s`]+)`? (?:has )?(finished|failed)\.[ \t]*\n/;
const SUBAGENT_REPLY =
  /^Sub-agent `([^\s`]+)` replied to your message\.\nYour message: ([\s\S]*?)\n\nReply:\n/;
const SUBAGENT_FOOTER = /\n+To correct, extend, or question this work, send `[\s\S]*$/;
const BATCH_HEADER = /^(\d+) background tasks finished at about the same time\.[\s\S]*?\n\n/;
const BATCH_SEPARATOR = /^--- Result \d+ of \d+ ---\n/m;

function parseSubagentResult(match: RegExpMatchArray, raw: string): ParsedTrigger {
  const rest = raw.slice(match[0].length);
  const failed = match[2] === 'failed';
  const resultAt = rest.search(failed ? /^Error: /m : /^Result:\n/m);
  const head = resultAt === -1 ? rest : rest.slice(0, resultAt);
  const result = resultAt === -1 ? '' : rest.slice(resultAt).replace(/^(?:Error: |Result:\n)/, '');
  return {
    kind: 'subagent',
    source: head.match(/^Task: ([^\n]*)/m)?.[1].trim() || match[1],
    reference: match[1],
    body: result.replace(SUBAGENT_FOOTER, '').trim(),
    key: `subagent:${match[1]}`,
    outcome: {
      status: failed ? 'failed' : 'completed',
      exitCode: null,
      elapsed: head.match(/^Elapsed: ([^\n]*)/m)?.[1].trim() || null,
    },
  };
}

function parseBatch(match: RegExpMatchArray, raw: string): ParsedTrigger {
  const results = raw
    .slice(match[0].length)
    .split(BATCH_SEPARATOR)
    .filter((part) => part.trim())
    .map(parseTrigger);
  return {
    kind: 'batch',
    source: '',
    body: results.map(({ source, body }) => `**${source}**\n\n${body}`).join('\n\n'),
    key: `batch:${results.map((result) => result.key).join()}`,
    count: Number(match[1]),
  };
}

function parseCommandResult(rest: string): { task: string; result: Omit<CommandResult, 'status'> } {
  const outputMatch = rest.match(COMMAND_OUTPUT);
  const head = outputMatch ? rest.slice(0, outputMatch.index) : rest;
  const output = outputMatch
    ? rest.slice((outputMatch.index ?? 0) + outputMatch[0].length).replace(COMMAND_FOOTER, '')
    : '';
  let task = '';
  let exitCode: string | null = null;
  let elapsed: string | null = null;
  const errorLines: string[] = [];
  for (const line of head.split('\n')) {
    const field = line.match(/^(Task|Exit code|Elapsed): ?(.*)$/);
    if (!field) {
      if (line.trim()) errorLines.push(line.trim());
      continue;
    }
    const value = field[2].trim();
    if (field[1] === 'Task') task = value;
    else if (field[1] === 'Exit code') exitCode = value && value !== 'None' ? value : null;
    else elapsed = value || null;
  }
  return {
    task,
    result: {
      exitCode,
      elapsed,
      error: errorLines.join('\n'),
      output: stripAnsi(output)
        .replace(/\r\n?/g, '\n')
        .replace(/^\n+|\s+$/g, ''),
    },
  };
}

export function parseTrigger(content: string | undefined | null): ParsedTrigger {
  const raw = (content ?? '').replace(INBOX_MARKER, '').trim();

  const agent = raw.match(AGENT_HEADER);
  if (agent) {
    const source = agent[1].trim();
    const text = raw.slice(agent[0].length).replace(SESSION_REPLY_HEADER, '').trim();
    const notice = text.match(SESSION_NOTICE);
    const body = notice ? text.slice(notice[0].length).trim() : text;
    return {
      kind: 'agent',
      source,
      reference: agent[2].trim(),
      body,
      key: `agent:${agent[2].trim()}`,
      ...(notice && {
        notice: {
          status: SESSION_NOTICE_STATUS[notice[1]],
          detail: body.match(SESSION_NOTICE_DETAIL)?.[1].trim() ?? '',
        },
      }),
    };
  }

  const scheduled = raw.match(SCHEDULED_HEADER);
  if (scheduled) {
    const source = scheduled[1].trim();
    return {
      kind: 'scheduled',
      source,
      body: raw.slice(scheduled[0].length).replace(SCHEDULED_PREAMBLE, '').trim(),
      key: `scheduled:${source}`,
    };
  }

  if (RESTART_HEADER.test(raw)) {
    return { kind: 'restart', source: '', body: '', key: 'restart' };
  }

  if (HEARTBEAT_HEADER.test(raw)) {
    const body = raw.replace(HEARTBEAT_HEADER, '').replace(HEARTBEAT_RULES, '').trim();
    return { kind: 'heartbeat', source: '', body, key: 'heartbeat' };
  }

  const subagent = raw.match(SUBAGENT_RESULT);
  if (subagent) return parseSubagentResult(subagent, raw);

  const subagentReply = raw.match(SUBAGENT_REPLY);
  if (subagentReply) {
    return {
      kind: 'subagentReply',
      source: subagentReply[2].trim() || subagentReply[1],
      reference: subagentReply[1],
      body: raw.slice(subagentReply[0].length).trim(),
      key: `subagentReply:${subagentReply[1]}`,
    };
  }

  const batch = raw.match(BATCH_HEADER);
  if (batch) return parseBatch(batch, raw);

  const command = raw.match(COMMAND_HEADER);
  if (command) {
    const { task, result } = parseCommandResult(raw.slice(command[0].length));
    const outcome: CommandResult = { status: command[2] as CommandResult['status'], ...result };
    return {
      kind: 'command',
      source: task || command[1],
      reference: command[1],
      body: result.output,
      key: `command:${command[1]}`,
      command: outcome,
      outcome,
    };
  }

  if (GOAL_HEADER.test(raw)) {
    return {
      kind: 'goal',
      source: '',
      body: raw.match(GOAL_FEEDBACK)?.[1].trim() ?? '',
      key: 'goal',
    };
  }

  const [firstLine = '', ...rest] = raw.split('\n');
  const bold = firstLine.trim().match(/^\*\*(.+?)\*\*$/);
  const source = (bold ? bold[1] : firstLine).trim();
  return { kind: 'other', source, body: rest.join('\n').trim(), key: `other:${source}` };
}

/**
 * The first line of the body as plain text, for a one-line preview. Headings
 * often repeat the sender's name, so prose wins over them.
 */
export function triggerPreview(body: string): string {
  const lines = body
    .split('\n')
    .map((value) => value.trim())
    .filter((value) => value && !/^[-*_=#\s]+$/.test(value));
  const line = lines.find((value) => !value.startsWith('#')) ?? lines[0];
  if (!line) return '';
  return line
    .replace(/^#+\s*/, '')
    .replace(/^[-*+>]\s+/, '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .trim();
}

/** An assistant row the user sees nothing of: only reasoning or a quiet reply. */
export function isSilentReply(message: Message): boolean {
  if (message.role !== 'assistant') return false;
  if (message.parts && message.parts.length > 0) {
    return message.parts.every(
      (part) =>
        part.type === 'reasoning' ||
        part.type === 'citation-sources' ||
        (part.type === 'text' && (!part.text?.trim() || isQuietReply(part.text)))
    );
  }
  const content = message.content?.trim() ?? '';
  return !content || isQuietReply(content);
}

function isPlainTrigger(message: Message): boolean {
  return message.role === 'system_triggered' && !focalRequestText(message.content);
}

/**
 * Fold background triggers into as few rows as possible. Repeats of the same
 * trigger that the agent answered with nothing merge into one row, and a run
 * the agent answered moves onto that answer as a reference line. Rows left with
 * nothing between them join into one block.
 *
 * `rows` may end with a live message; it never counts as silent or as a
 * finished answer, so a trigger right before it keeps its own row.
 */
export function buildTriggerPlan(
  rows: Message[],
  hidden: ReadonlySet<number>,
  liveIndex?: number
): TriggerPlan {
  const skipIndices = new Set<number>();
  const blocks = new Map<number, TriggerEntry[][]>();
  // The open block, and the first row shown after it.
  let block: { index: number; end: number } | null = null;
  const replies = new Map<number, TriggerEntry[]>();

  const nextShown = (from: number): number => {
    let idx = from;
    while (idx < rows.length && hidden.has(idx)) idx += 1;
    return idx;
  };

  let i = 0;
  while (i < rows.length) {
    if (hidden.has(i) || !isPlainTrigger(rows[i])) {
      i += 1;
      continue;
    }

    const run: TriggerEntry[] = [];
    let cursor = i;
    while (true) {
      const message = rows[cursor];
      const trigger = parseTrigger(message.content);
      const entry: TriggerEntry = {
        index: cursor,
        trigger,
        timestamp: message.timestamp,
        state: 'pending',
      };
      run.push(entry);

      // Gather the silent replies after this trigger.
      const silent: number[] = [];
      let next = nextShown(cursor + 1);
      while (next < rows.length && next !== liveIndex && isSilentReply(rows[next])) {
        silent.push(next);
        next = nextShown(next + 1);
      }
      if (silent.length > 0) entry.state = 'quiet';

      const continues =
        silent.length > 0 &&
        next < rows.length &&
        isPlainTrigger(rows[next]) &&
        parseTrigger(rows[next].content).key === trigger.key;
      if (!continues) {
        for (const idx of silent) skipIndices.add(idx);
        cursor = next;
        break;
      }
      skipIndices.add(cursor);
      for (const idx of silent) skipIndices.add(idx);
      cursor = next;
    }

    const last = run[run.length - 1];
    const following = last.state === 'pending' ? nextShown(last.index + 1) : rows.length;
    if (
      following < rows.length &&
      following !== liveIndex &&
      rows[following].role === 'assistant'
    ) {
      last.state = 'replied';
      skipIndices.add(last.index);
      replies.set(following, run);
    } else {
      const earlier: TriggerEntry[][] = block?.end === i ? (blocks.get(block.index) ?? []) : [];
      if (block && earlier.length > 0) {
        blocks.delete(block.index);
        skipIndices.add(block.index);
      }
      blocks.set(last.index, [...earlier, run]);
      block = { index: last.index, end: cursor };
    }
    i = Math.max(cursor, last.index + 1);
  }

  return { skipIndices, rows: blocks, replies };
}
