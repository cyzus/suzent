import { describe, expect, it } from 'vitest';
import type { Message } from '../types/api';
import { buildTriggerPlan, isSilentReply, parseTrigger, triggerPreview } from './triggerRows';

const agentTrigger = (sender: string, body: string, id = 'ea0f'): Message => ({
  role: 'system_triggered',
  content: `[Agent message from ${sender} (${id})]\n<!-- suzent-agent-inbox:x -->\n${body}`,
});
const cron = (name: string): Message => ({
  role: 'system_triggered',
  content: `**Scheduled Task: ${name}**\n\nDo it`,
});
const reply = (content: string): Message => ({ role: 'assistant', content });
const quiet = (): Message => ({
  role: 'assistant',
  content: '',
  parts: [
    { type: 'reasoning', text: 'thinking' },
    { type: 'text', text: 'HEARTBEAT_OK' },
  ],
});

describe('parseTrigger', () => {
  it('reads an agent message header and drops the inbox marker', () => {
    const trigger = parseTrigger(agentTrigger('Release check 每日', '## Report\nAll good').content);
    expect(trigger).toMatchObject({
      kind: 'agent',
      source: 'Release check 每日',
      reference: 'ea0f',
      body: '## Report\nAll good',
      key: 'agent:ea0f',
    });
  });

  it('reads scheduled tasks, goal mode and other reminders', () => {
    expect(parseTrigger('**Scheduled Task: Stand-up**\n\nRemind')).toMatchObject({
      kind: 'scheduled',
      source: 'Stand-up',
      body: 'Remind',
    });
    expect(
      parseTrigger('[Goal mode] Keep going\nNext verification gap to address: run the tests')
    ).toMatchObject({ kind: 'goal', body: 'run the tests' });
    expect(parseTrigger('[Goal mode] Keep going').body).toBe('');
    expect(parseTrigger('[Suzent restarted]\nCarry on with the task.')).toMatchObject({
      kind: 'restart',
      source: '',
      body: '',
      key: 'restart',
    });
    expect(parseTrigger('**Sub-agent finished**\nResult')).toMatchObject({
      kind: 'other',
      source: 'Sub-agent finished',
      body: 'Result',
    });
  });
});

describe('parseTrigger drops what was written for the model', () => {
  it('keeps only the prompt of a scheduled task', () => {
    const { body } = parseTrigger(
      '**Scheduled Task: Digest**\n\nYou were automatically woken by the cron scheduler.\n' +
        'Current local time: 2026-12-25T09:00:00+00:00 (GMT, UTC+00:00)\n\n' +
        'Last run: none (first run)\n\nSummarise the inbox\n\nKeep it short'
    );
    expect(body).toBe('Summarise the inbox\n\nKeep it short');
  });

  it('keeps only the checklist of a check-in', () => {
    const { kind, body } = parseTrigger(
      '**Background Heartbeat Check**\n\nCheck in on this session.\n\n' +
        "reply EXACTLY with 'HEARTBEAT_OK'. Do not narrate that you are idle.\n\n- Look at CI"
    );
    expect({ kind, body }).toEqual({ kind: 'heartbeat', body: '- Look at CI' });
  });

  it('keeps only what a session replied', () => {
    const content = 'Reply from session Fix login (`c1`) in project web:\n\nMerged.';
    expect(parseTrigger(agentTrigger('Fix login', content).content).body).toBe('Merged.');
  });
});

describe('parseTrigger for what Regent hears about a session', () => {
  it('reads the status and the one line that matters', () => {
    const trigger = parseTrigger(
      agentTrigger(
        'Fill in the page',
        'Task blocked in project web.\nSession: Fill in the page (`c1`)\nTask #3: Copy\nWaiting on: user\nReason: Which tone?\nNext action: not given'
      ).content
    );
    expect(trigger.notice).toEqual({ status: 'blocked', detail: 'Which tone?' });
    expect(trigger.body).not.toContain('Session:');
    expect(
      parseTrigger(
        agentTrigger('X', 'Session run failed in project web.\nSession: X (`c1`)\nError: not given')
          .content
      ).notice
    ).toEqual({ status: 'failed', detail: '' });
  });
});

describe('parseTrigger for sub-chats', () => {
  const finished =
    'Sub-agent `sub_1` has finished.\nModel: (default)\nTask: Read the notes\nElapsed: 2m 1s\n\n' +
    'Result:\nThree notes.\n\nTo correct, extend, or question this work, send `sub_1` a message with agent_send.';

  it('reads the task, the result and how it ended', () => {
    expect(parseTrigger(finished)).toMatchObject({
      kind: 'subagent',
      source: 'Read the notes',
      body: 'Three notes.',
      outcome: { status: 'completed', elapsed: '2m 1s' },
    });
    expect(
      parseTrigger('Sub-agent sub_2 failed.\nTask: Build\nElapsed: 5s\nError: out of memory')
    ).toMatchObject({
      source: 'Build',
      body: 'out of memory',
      outcome: { status: 'failed', elapsed: '5s' },
    });
  });

  it('reads a reply to a follow-up', () => {
    expect(
      parseTrigger(
        'Sub-agent `sub_1` replied to your message.\nYour message: Which note?\n\nReply:\nThe second.'
      )
    ).toMatchObject({ kind: 'subagentReply', source: 'Which note?', body: 'The second.' });
  });

  it('lists results that arrived together', () => {
    const trigger = parseTrigger(
      '2 background tasks finished at about the same time. Their results follow, oldest first; handle them together in this turn.\n\n' +
        `--- Result 1 of 2 ---\n${finished}\n\n--- Result 2 of 2 ---\nBackground shell command ab completed.\nTask: Lint\nExit code: 0\nElapsed: 3s\n\nOutput (last 4000 characters):\nclean`
    );
    expect(trigger).toMatchObject({ kind: 'batch', count: 2 });
    expect(trigger.body).toBe('**Read the notes**\n\nThree notes.\n\n**Lint**\n\nclean');
  });
});

describe('triggerPreview', () => {
  it('returns the first meaningful line as plain text', () => {
    expect(triggerPreview('\n---\n- **v0.14.2** shipped [notes](https://x)\nmore')).toBe(
      'v0.14.2 shipped notes'
    );
    expect(triggerPreview('## Daily report\nAll green')).toBe('All green');
    expect(triggerPreview('## Daily report')).toBe('Daily report');
  });
});

describe('isSilentReply', () => {
  it('treats reasoning plus a quiet token as silent, and real text as not', () => {
    expect(isSilentReply(quiet())).toBe(true);
    expect(isSilentReply(reply('HEARTBEAT_OK'))).toBe(true);
    expect(isSilentReply(reply('Here is what changed'))).toBe(false);
    expect(
      isSilentReply({ role: 'assistant', content: '', parts: [{ type: 'tool-call' } as never] })
    ).toBe(false);
  });
});

describe('buildTriggerPlan', () => {
  it('merges repeats of the same trigger that got no reply', () => {
    const rows = [cron('Check'), quiet(), cron('Check'), quiet(), cron('Check'), quiet()];
    const plan = buildTriggerPlan(rows, new Set());

    expect([...plan.rows.keys()]).toEqual([4]);
    expect(plan.rows.get(4)?.[0].map((entry) => entry.state)).toEqual(['quiet', 'quiet', 'quiet']);
    expect([...plan.skipIndices].sort()).toEqual([0, 1, 2, 3, 5]);
    expect(plan.replies.size).toBe(0);
  });

  it('moves an answered trigger onto its reply', () => {
    const rows = [agentTrigger('A', 'one'), quiet(), agentTrigger('A', 'two'), reply('Done')];
    const plan = buildTriggerPlan(rows, new Set());

    expect(plan.rows.size).toBe(0);
    expect(plan.replies.get(3)?.map((entry) => entry.state)).toEqual(['quiet', 'replied']);
    expect([...plan.skipIndices].sort()).toEqual([0, 1, 2]);
  });

  it('joins rows from different senders with nothing between them into one block', () => {
    const rows = [agentTrigger('A', 'one', 'a'), quiet(), agentTrigger('B', 'two', 'b'), quiet()];
    const plan = buildTriggerPlan(rows, new Set());

    expect([...plan.rows.keys()]).toEqual([2]);
    expect(plan.rows.get(2)?.map((run) => run[0].trigger.source)).toEqual(['A', 'B']);
    expect([...plan.skipIndices].sort()).toEqual([0, 1, 3]);
  });

  it('starts a new block after something the user can see', () => {
    const rows = [
      cron('A'),
      quiet(),
      { role: 'user', content: 'hi' } as Message,
      cron('B'),
      cron('C'),
    ];
    const plan = buildTriggerPlan(rows, new Set());

    expect([...plan.rows].map(([index, runs]) => [index, runs.length])).toEqual([
      [0, 1],
      [4, 2],
    ]);
  });

  it('leaves a trigger before a live reply on its own row, still pending', () => {
    const rows = [cron('Check'), reply('')];
    const plan = buildTriggerPlan(rows, new Set(), 1);

    expect(plan.rows.get(0)?.[0][0].state).toBe('pending');
    expect(plan.replies.size).toBe(0);
    expect(plan.skipIndices.size).toBe(0);
  });

  it('leaves user rows and Regent-relayed requests alone', () => {
    const rows: Message[] = [
      { role: 'user', content: 'hi' },
      {
        role: 'system_triggered',
        content: '[Agent message from Regent (focal-suzent)]\nPlease check',
      },
      reply('ok'),
    ];
    const plan = buildTriggerPlan(rows, new Set());

    expect(plan.rows.size).toBe(0);
    expect(plan.replies.size).toBe(0);
  });
});

describe('parseTrigger for background commands', () => {
  const E = '\x1b';
  const content = [
    '<!-- suzent-agent-inbox:shell-result-abc -->',
    'Background shell command 5c3f9a2e failed.',
    'Task: Run lint on frontend',
    'Exit code: 1',
    'Elapsed: 1m 3s',
    'Process killed',
    'Output (last 4000 characters):',
    `${E}[1m${E}[32m1 passed${E}[39m${E}[22m ${E}]8;;http://x${E}\\link${E}]8;;${E}\\`,
    'Use check_command for the retained full output if needed.',
  ].join('\n');

  it('names the task, keeps the status and strips colour codes from the output', () => {
    const trigger = parseTrigger(content);
    expect(trigger.kind).toBe('command');
    expect(trigger.source).toBe('Run lint on frontend');
    expect(trigger.reference).toBe('5c3f9a2e');
    expect(trigger.command).toEqual({
      status: 'failed',
      exitCode: '1',
      elapsed: '1m 3s',
      error: 'Process killed',
      output: '1 passed link',
    });
    expect(trigger.body).toBe('1 passed link');
  });

  it('treats a missing exit code as unknown', () => {
    const trigger = parseTrigger(
      'Background shell command x1 completed.\nTask: t\nExit code: None\nElapsed: 2s\n\nOutput (last 4000 characters):\n\nUse check_command for the retained full output if needed.'
    );
    expect(trigger.command?.exitCode).toBeNull();
    expect(trigger.command?.output).toBe('');
  });
});

describe('buildTriggerPlan for background commands', () => {
  it('keeps different commands on their own rows even after a quiet reply', () => {
    const result = (id: string, task: string): Message => ({
      role: 'system_triggered',
      content: `Background shell command ${id} completed.\nTask: ${task}\nExit code: 0\nElapsed: 1s\n\nOutput (last 4000 characters):\nok`,
    });
    const rows: Message[] = [
      result('a1', 'First'),
      { role: 'assistant', content: '' },
      result('b2', 'Second'),
    ];
    const plan = buildTriggerPlan(rows, new Set());
    expect(plan.rows.get(2)?.map((run) => run.map((e) => e.trigger.source))).toEqual([
      ['First'],
      ['Second'],
    ]);
  });
});
