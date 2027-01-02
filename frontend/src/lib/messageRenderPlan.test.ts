import { describe, expect, it } from 'vitest';
import type { Message } from '../types/api';
import {
  buildMessageRenderPlan,
  buildTurnWorkedSeconds,
  joinRestartActivity,
  initialTranscriptStart,
} from './messageRenderPlan';

function assistant(content: string, stepInfo?: string): Message {
  return { role: 'assistant', content, stepInfo };
}

function user(content: string): Message {
  return { role: 'user', content };
}

describe('restart recovery', () => {
  const restart: Message = { role: 'system_triggered', content: '[Suzent restarted]\nContinue' };
  const interruption: Message = {
    role: 'notice',
    content: 'offline',
    metadata: { kind: 'stream-interrupted' },
  };
  const pending: Message = {
    ...assistant(''),
    parts: [{ type: 'tool', toolCallId: 'a', state: 'approval-requested', approvalId: 'a' }],
  };

  it('folds overlapping activity snapshots only before the restart', () => {
    const partial: Message = {
      ...assistant(''),
      parts: [{ type: 'tool', toolCallId: 'a', state: 'completed', output: 'ok' }],
    };
    const plan = buildMessageRenderPlan([
      user('go'),
      pending,
      partial,
      interruption,
      restart,
      pending,
    ]);
    expect(plan.skipIndices).toEqual(new Set([2, 3]));
    expect([...plan.beforeRestart.keys()]).toEqual([1]);
    expect(plan.beforeRestart.get(1)?.parts).toEqual(partial.parts);
    expect(pending.parts?.[0].state).toBe('approval-requested');
    const joined = joinRestartActivity(
      [user('go'), pending, partial, interruption, restart, pending],
      plan,
      false,
      10,
      new Map([[11, 183]])
    );
    expect(joined.get(5)).toEqual({ parts: partial.parts, messageIndex: 11, seconds: 183 });
    expect(plan.skipIndices).toEqual(new Set([1, 2, 3, 4]));
  });

  it('counts each recorded run once across folded snapshots and the continuation', () => {
    const run = (id: string, seconds: number): Message => ({
      ...pending,
      _streaming_run_id: id,
      run_started_at: '2026-10-24T10:00:00Z',
      run_finished_at: '2026-10-24T10:01:00Z',
      run_active_seconds: seconds,
    });
    const rows = [run('a', 30), run('b', 20), run('b', 20), restart, run('c', 10)];
    const durations = buildTurnWorkedSeconds(rows);
    const plan = buildMessageRenderPlan(rows);
    const joined = joinRestartActivity(rows, plan, false, 0, durations);
    expect(joined.get(4)?.seconds).toBe(50);
    expect(durations.get(4)).toBe(10);
    expect(plan.beforeRestart.get(0)?.run_timings?.map((timing) => timing.run_id)).toEqual([
      'a',
      'b',
    ]);
  });

  it('handles a restart carried only by the live stream', () => {
    const plan = buildMessageRenderPlan([pending, interruption], true);
    expect(plan.skipIndices).toEqual(new Set([1]));
    expect(plan.beforeRestart.get(0)).toBe(pending);
    const joined = joinRestartActivity([pending, interruption], plan, true, 0);
    expect(joined.get(2)?.parts).toBe(pending.parts);
    expect(plan.skipIndices).toEqual(new Set([0, 1]));
  });

  it('does not move assistant prose or hide an unanswered restart', () => {
    for (const rows of [
      [assistant('progress'), restart, pending],
      [pending, restart],
    ]) {
      const plan = buildMessageRenderPlan(rows);
      expect(joinRestartActivity(rows, plan, false, 0).size).toBe(0);
      expect(plan.skipIndices.size).toBe(0);
    }
  });

  it('preserves unresolved disconnects, unrelated errors and previous turns', () => {
    expect(buildMessageRenderPlan([pending, interruption]).skipIndices.size).toBe(0);
    const plan = buildMessageRenderPlan([
      pending,
      interruption,
      user('next'),
      assistant('progress'),
      { role: 'notice', content: 'error' },
      restart,
    ]);
    expect(plan.skipIndices.size).toBe(0);
    expect([...plan.beforeRestart.keys()]).toEqual([3]);
  });
});

describe('initial transcript window', () => {
  it('keeps the last prompt, compaction notice and tool continuation together', () => {
    const messages: Message[] = [
      user('earlier'),
      assistant('long reply'),
      user('ok'),
      { role: 'notice', content: 'compressed' },
      assistant('', 'tool step'),
      user(''),
      assistant('done'),
    ];
    expect(initialTranscriptStart(messages)).toBe(2);
  });

  it('handles empty history, attachments and background turns', () => {
    expect(initialTranscriptStart([])).toBe(0);
    expect(
      initialTranscriptStart([
        user('old'),
        {
          ...user(''),
          images: [{ id: '1', filename: 'photo.png', mime_type: 'image/png', data: '' }],
        },
      ])
    ).toBe(1);
    expect(
      initialTranscriptStart([
        assistant('old'),
        { role: 'system_triggered', content: 'wake' },
        assistant('done'),
      ])
    ).toBe(1);
  });

  it('bounds the first render even if the whole page is one legacy turn', () => {
    expect(initialTranscriptStart(Array.from({ length: 60 }, () => assistant('step')))).toBe(54);
  });
});

describe('recorded run duration', () => {
  it('does not fall back to an overnight wall-clock span when human waiting is unknown', () => {
    const message: Message = {
      ...assistant('question and command results'),
      _streaming_run_id: 'overnight',
      timestamp: '2026-10-25T02:28:18Z',
      run_started_at: '2026-10-25T02:28:18Z',
      run_finished_at: '2026-10-25T11:13:55Z',
      parts: [{ type: 'tool', toolName: 'ask_question', state: 'completed' }],
    };
    expect(buildTurnWorkedSeconds([user('try again'), message]).has(1)).toBe(false);
    message.run_active_seconds = 20;
    expect(buildTurnWorkedSeconds([user('try again'), message]).get(1)).toBe(20);
  });
  it('does not mistake a legacy streamed wakeup start for its completion', () => {
    const messages: Message[] = [
      { role: 'system_triggered', content: 'follow up', timestamp: '2026-10-24T21:04:40.083618Z' },
      {
        ...assistant('commands and test results'),
        _streaming_run_id: '97fb2eb6-c30a-42bf-bfa1-1fa3ba07da07',
        timestamp: '2026-10-24T22:04:40.583022+01:00',
        turn_last_activity_at: '2026-10-24T22:04:40.583022+01:00',
      },
    ];
    expect(buildTurnWorkedSeconds(messages).has(1)).toBe(false);
    messages[1].run_started_at = messages[1].timestamp;
    messages[1].run_finished_at = '2026-10-24T22:08:39.038218+01:00';
    expect(buildTurnWorkedSeconds(messages).get(1)).toBe(238);
  });

  it('keeps separate interaction durations and sums resumed runs without waiting time', () => {
    const first: Message = {
      ...assistant('first'),
      _streaming_run_id: 'first',
      run_started_at: '2026-10-24T10:00:00Z',
      run_finished_at: '2026-10-24T10:00:30Z',
    };
    const second: Message = {
      ...assistant('second'),
      _streaming_run_id: 'second',
      run_started_at: '2026-10-24T10:10:30Z',
      run_finished_at: '2026-10-24T10:10:50Z',
    };
    const separate = buildTurnWorkedSeconds([user('one'), first, user('two'), second]);
    expect(separate.get(1)).toBe(30);
    expect(separate.get(3)).toBe(20);
    const resumed = buildTurnWorkedSeconds([user('one'), first, second, first]);
    expect([...resumed.values()]).toEqual([30, 20, 30]);
    const wakeup = buildTurnWorkedSeconds([
      user('one'),
      first,
      { role: 'system_triggered', content: 'wake up' },
      second,
    ]);
    expect(wakeup.get(1)).toBe(30);
    expect(wakeup.get(3)).toBe(20);
  });

  it('uses actual run bounds even without an opening user row', () => {
    const message: Message = {
      ...assistant('done'),
      timestamp: '2026-10-24T10:00:00Z',
      run_started_at: '2026-10-24T10:00:00Z',
      run_finished_at: '2026-10-24T10:01:05Z',
    };
    expect(buildTurnWorkedSeconds([message]).get(0)).toBe(65);
    expect(buildTurnWorkedSeconds([user('start'), message]).get(1)).toBe(65);
  });

  it('falls back to historical timestamps when run bounds are invalid', () => {
    expect(
      buildTurnWorkedSeconds([
        { ...user('start'), timestamp: '2026-10-24T10:00:00Z' },
        {
          ...assistant('done'),
          timestamp: '2026-10-24T10:00:12Z',
          run_started_at: '2026-10-24T10:01:00Z',
          run_finished_at: '2026-10-24T10:00:00Z',
        },
      ]).get(1)
    ).toBe(12);
    expect(buildTurnWorkedSeconds([assistant('unknown')]).size).toBe(0);
  });
});

describe('buildMessageRenderPlan', () => {
  it('groups consecutive tool-only assistant messages and marks non-representative indices as skipped', () => {
    const messages: Message[] = [
      assistant(
        '<details><summary>🔧 read_file</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 100 | Output: 10'
      ),
      assistant(
        '<details><summary>🔧 grep_search</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 120 | Output: 20'
      ),
      assistant('Final answer content', 'Input: 40 | Output: 30'),
    ];

    const plan = buildMessageRenderPlan(messages);

    expect(plan.groupRenders.has(0)).toBe(true);
    expect(plan.skipIndices.has(1)).toBe(true);
    expect(plan.skipIndices.has(0)).toBe(false);
  });

  it('does not create step-group render for normal assistant or user messages', () => {
    const messages: Message[] = [
      user('hello'),
      assistant('plain markdown response'),
      assistant('another normal response'),
    ];

    const plan = buildMessageRenderPlan(messages);

    expect(plan.groupRenders.size).toBe(0);
    expect(plan.skipIndices.size).toBe(0);
  });

  it('skips synthetic compaction summary rows that leaked into the display log', () => {
    const messages: Message[] = [
      user('original question'),
      assistant('original answer'),
      user(
        '[CONTEXT SUMMARY — READ BEFORE RESPONDING]\nThe following is an authoritative summary.'
      ),
      assistant('--- ARCHIVED CONTEXT SUMMARY ---\nsummary body\n--- END ARCHIVED CONTEXT ---'),
      user('new question'),
      assistant('new answer'),
    ];

    const plan = buildMessageRenderPlan(messages);

    expect(plan.skipIndices.has(2)).toBe(true);
    expect(plan.skipIndices.has(3)).toBe(true);
    expect(plan.skipIndices.has(0)).toBe(false);
    expect(plan.skipIndices.has(5)).toBe(false);
  });

  it('ignores final_answer tool calls when deciding intermediate step grouping', () => {
    const messages: Message[] = [
      assistant(
        '<details><summary>🔧 final_answer</summary><pre><code class="language-text">ignored</code></pre></details>'
      ),
      assistant('Visible response'),
    ];

    const plan = buildMessageRenderPlan(messages);

    expect(plan.groupRenders.size).toBe(0);
  });

  it('keeps consecutive tool steps in one group across empty assistant placeholders', () => {
    const messages: Message[] = [
      assistant(
        '<details><summary>🔧 run_command</summary><pre><code class="language-text">{"cmd":"a"}</code></pre></details>',
        'Input: 10 | Output: 2'
      ),
      assistant(''),
      assistant(
        '<details><summary>🔧 run_command</summary><pre><code class="language-text">{"cmd":"b"}</code></pre></details>',
        'Input: 20 | Output: 3'
      ),
      assistant('Final answer body', 'Input: 5 | Output: 4'),
    ];

    const plan = buildMessageRenderPlan(messages);

    expect(plan.groupRenders.has(0)).toBe(true);
    expect(plan.skipIndices.has(1)).toBe(true);
    expect(plan.skipIndices.has(2)).toBe(true);
  });

  it('produces exactly one group representative per turn when intermediates are interrupted by text-bearing messages', () => {
    // Real-world regression: agent emits tool → text+tool → text+tool → final.
    // The middle "text+tool" messages are classified as non-intermediate because
    // they contain prose, so the old logic fragmented the turn into 3 groups.
    const messages: Message[] = [
      user('go'),
      assistant(
        '<details><summary>🔧 run_command</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 10 | Output: 2'
      ),
      assistant(
        'Let me try another approach.\n<details><summary>🔧 read_file</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 20 | Output: 4'
      ),
      assistant(
        'Checking once more.\n<details><summary>🔧 grep_search</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 30 | Output: 5'
      ),
      assistant('All done. Here is the answer.', 'Input: 5 | Output: 10'),
    ];

    const plan = buildMessageRenderPlan(messages);

    // Only the first intermediate (idx 1) gets a group representative.
    expect(Array.from(plan.groupRenders.keys())).toEqual([1]);
  });

  it('treats system_triggered rows as turn boundaries so each cron/heartbeat fire has its own badge', () => {
    const toolCall =
      '<details><summary>🔧 run_command</summary><pre><code class="language-text">{}</code></pre></details>';
    const messages: Message[] = [
      { role: 'system_triggered', content: 'Scheduled Task: ingest' },
      assistant(toolCall, 'Input: 10 | Output: 2'),
      assistant('Run 1 done.', 'Input: 5 | Output: 6'),
      { role: 'system_triggered', content: 'Scheduled Task: ingest' },
      assistant(toolCall, 'Input: 20 | Output: 3'),
      assistant('Run 2 done.', 'Input: 5 | Output: 6'),
    ];

    const plan = buildMessageRenderPlan(messages);

    // One group representative per system-triggered fire.
    expect(Array.from(plan.groupRenders.keys()).sort((a, b) => a - b)).toEqual([1, 4]);
  });

  it('resets turn grouping at each user message', () => {
    const messages: Message[] = [
      user('first'),
      assistant(
        '<details><summary>🔧 run_command</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 10 | Output: 2'
      ),
      assistant('Reply 1'),
      user('second'),
      assistant(
        '<details><summary>🔧 read_file</summary><pre><code class="language-text">{}</code></pre></details>',
        'Input: 10 | Output: 3'
      ),
      assistant('Reply 2'),
    ];

    const plan = buildMessageRenderPlan(messages);

    expect(Array.from(plan.groupRenders.keys()).sort((a, b) => a - b)).toEqual([1, 4]);
  });
});

describe('buildTurnWorkedSeconds', () => {
  function at(message: Message, timestamp: string): Message {
    return { ...message, timestamp };
  }

  // Tool results are persisted as their own rows; the display `Message` union
  // only names the roles that render on their own.
  function toolResult(content: string, timestamp: string): Message {
    return { role: 'tool', content, timestamp } as unknown as Message;
  }

  it('spans the whole turn, not the gap to the first model response', () => {
    const messages: Message[] = [
      at(user('do the thing'), '2026-08-31T22:12:43.000Z'),
      at(assistant('<details><summary>🔧 bash</summary></details>'), '2026-08-31T22:12:52.000Z'),
      toolResult('ok', '2026-08-31T22:13:54.000Z'),
      at(assistant('all done'), '2026-08-31T22:14:00.000Z'),
    ];

    const worked = buildTurnWorkedSeconds(messages);

    // 22:12:43 -> 22:14:00, not the 9s to the first response.
    expect(worked.get(1)).toBe(77);
    expect(worked.get(3)).toBe(77);
  });

  it('measures each turn from its own user message', () => {
    const messages: Message[] = [
      at(user('first'), '2026-08-31T22:00:00.000Z'),
      at(assistant('one'), '2026-08-31T22:00:10.000Z'),
      at(user('second'), '2026-08-31T22:05:00.000Z'),
      at(assistant('two'), '2026-08-31T22:05:30.000Z'),
    ];

    const worked = buildTurnWorkedSeconds(messages);

    expect(worked.get(1)).toBe(10);
    expect(worked.get(3)).toBe(30);
  });

  it('ignores out-of-order rows and clock skew instead of reporting a negative span', () => {
    const messages: Message[] = [
      at(user('go'), '2026-08-31T22:14:00.000Z'),
      at(assistant('<details><summary>🔧 bash</summary></details>'), '2026-08-31T22:14:05.000Z'),
      // Concurrent tool results can land out of order.
      toolResult('b', '2026-08-31T22:14:31.000Z'),
      toolResult('a', '2026-08-31T22:14:30.000Z'),
      at(assistant('done'), '2026-08-31T22:14:20.000Z'),
    ];

    const worked = buildTurnWorkedSeconds(messages);

    expect(worked.get(1)).toBe(31);
  });

  it('omits a duration when the turn has no timestamps', () => {
    const worked = buildTurnWorkedSeconds([user('go'), assistant('done')]);

    expect(worked.size).toBe(0);
  });

  it('measures a turn the store coalesced into a single assistant bubble', () => {
    // The store folds a turn's tool rows and follow-up responses into one
    // bubble that keeps the first response's timestamp; the rows it absorbed
    // survive only as turn_last_activity_at.
    const messages: Message[] = [
      at(user('do the thing'), '2026-08-31T22:12:43.000Z'),
      {
        ...at(assistant('all done'), '2026-08-31T22:12:52.000Z'),
        turn_last_activity_at: '2026-08-31T22:14:00.000Z',
      },
    ];

    const worked = buildTurnWorkedSeconds(messages);

    expect(worked.get(1)).toBe(77);
  });

  it('omits a duration when the turn boundary is outside the list', () => {
    // A rendered window can start mid-turn; a duration measured from the first
    // visible assistant row would change as older messages load.
    const worked = buildTurnWorkedSeconds([
      at(assistant('continued'), '2026-08-31T22:12:52.000Z'),
      at(assistant('all done'), '2026-08-31T22:14:00.000Z'),
    ]);

    expect(worked.size).toBe(0);
  });

  it('omits a duration when the boundary clock runs ahead of the turn', () => {
    // An optimistic user row is stamped by the client; the rest by the backend.
    const worked = buildTurnWorkedSeconds([
      at(user('go'), '2026-08-31T22:14:10.000Z'),
      at(assistant('done'), '2026-08-31T22:14:00.000Z'),
    ]);

    expect(worked.has(1)).toBe(false);
  });
});
