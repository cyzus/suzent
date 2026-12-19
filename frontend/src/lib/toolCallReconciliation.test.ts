import { describe, expect, it } from 'vitest';
import type { AGUIPart } from '../types/agui';
import type { Message } from '../types/api';
import { mergeLiveToolContinuation, reconcileToolCallMessages } from './toolCallReconciliation';

function toolMessage(part: AGUIPart): Message {
  return {
    role: 'assistant',
    content: 'stored tool snapshot',
    parts: [{ type: 'reasoning', text: 'Thinking' }, part],
  };
}

describe('reconcileToolCallMessages', () => {
  it('suppresses a stale persisted approval owned by the resumed stream', () => {
    const messages = [
      toolMessage({
        type: 'tool',
        toolCallId: 'call-1',
        toolName: 'run_command',
        state: 'approval-requested',
      }),
    ];
    const transient: AGUIPart[] = [
      {
        type: 'tool',
        toolCallId: 'call-1',
        toolName: 'run_command',
        state: 'running',
      },
    ];

    expect(reconcileToolCallMessages(messages, transient)).toEqual([]);
  });

  it('keeps only the strongest persisted result for a duplicated tool call', () => {
    const pending = toolMessage({
      type: 'tool',
      toolCallId: 'call-1',
      toolName: 'run_command',
      state: 'approval-requested',
    });
    const completed = toolMessage({
      type: 'tool',
      toolCallId: 'call-1',
      toolName: 'run_command',
      state: 'completed',
      output: 'ok',
    });

    const result = reconcileToolCallMessages([pending, completed]);

    expect(result).toHaveLength(1);
    expect(result[0].parts?.[1].output).toBe('ok');
  });

  it('preserves real text when removing a shadowed tool part', () => {
    const messages: Message[] = [
      {
        role: 'assistant',
        content: 'Useful explanation',
        parts: [
          { type: 'text', text: 'Useful explanation' },
          {
            type: 'tool',
            toolCallId: 'call-1',
            toolName: 'run_command',
            state: 'approval-requested',
          },
        ],
      },
    ];

    const result = reconcileToolCallMessages(messages, [
      {
        type: 'tool',
        toolCallId: 'call-1',
        state: 'completed',
        output: 'ok',
      },
    ]);

    expect(result).toHaveLength(1);
    expect(result[0].parts).toEqual([{ type: 'text', text: 'Useful explanation' }]);
  });
});

describe('mergeLiveToolContinuation', () => {
  const thought: AGUIPart = { type: 'reasoning', text: 'Check the results' };
  const priorTool: AGUIPart = { type: 'tool', toolCallId: 'read', state: 'completed' };
  const pending: AGUIPart = {
    type: 'tool',
    toolCallId: 'run',
    state: 'approval-requested',
    approvalId: 'run',
  };
  const user: Message = { role: 'user', content: 'Check the project' };
  const suspended: Message = {
    role: 'assistant',
    content: '',
    parts: [thought, priorTool, pending],
  };

  it('uses one rail when the resumed stream already includes the suspended steps', () => {
    const parts: AGUIPart[] = [
      thought,
      priorTool,
      { ...pending, state: 'completed', approvalId: undefined, output: 'ok' },
      { type: 'tool', toolCallId: 'test', state: 'running' },
    ];
    expect(mergeLiveToolContinuation([user, suspended], parts)).toEqual({
      messages: [user],
      parts,
    });
  });

  it('restores the earlier steps when a reload only has the pending or resumed call', () => {
    for (const tool of [
      pending,
      { ...pending, state: 'running', approvalId: undefined },
    ] as const) {
      expect(mergeLiveToolContinuation([user, suspended], [tool])).toEqual({
        messages: [user],
        parts: [thought, priorTool, tool],
      });
    }
  });

  it('keeps a separate rail across a new user message', () => {
    const messages = [suspended, user];
    expect(mergeLiveToolContinuation(messages, [pending])).toEqual({
      messages,
      parts: [pending],
    });
  });

  it('keeps finished parallel calls in place when the replay begins with an approval', () => {
    const parallel: AGUIPart = { type: 'tool', toolCallId: 'parallel', state: 'completed' };
    const resumed: AGUIPart = { ...pending, state: 'completed', approvalId: undefined };
    const next: AGUIPart = { type: 'tool', toolCallId: 'next', state: 'running' };
    const history = { ...suspended, parts: [thought, pending, parallel] };

    expect(mergeLiveToolContinuation([user, history], [resumed, next])).toEqual({
      messages: [user],
      parts: [thought, resumed, parallel, next],
    });
  });

  it('merges a newer approval call into a lagged suspended turn and clears stale pending state', () => {
    const newerPending: AGUIPart = {
      type: 'tool',
      toolCallId: 'push-pr',
      toolName: 'run_command',
      state: 'running',
      permission: {
        behavior: 'ask',
        reason: 'Push to remote',
        reasonCode: 'auto_classifier_high_risk',
        risk: 'high',
        actions: [],
      },
    };

    expect(mergeLiveToolContinuation([user, suspended], [newerPending])).toEqual({
      messages: [user],
      parts: [
        thought,
        priorTool,
        { ...pending, state: 'completed', approvalId: undefined },
        newerPending,
      ],
    });
  });

  it('merges resumed prose into a lagged unsettled tool turn without splitting bubbles', () => {
    const reply: AGUIPart = { type: 'text', text: 'All checks passed.' };

    expect(mergeLiveToolContinuation([user, suspended], [reply])).toEqual({
      messages: [user],
      parts: [thought, priorTool, { ...pending, state: 'completed', approvalId: undefined }, reply],
    });
  });

  it('does not merge an incoming trigger turn into an earlier suspended tool turn', () => {
    const triggerParts: AGUIPart[] = [
      { type: 'incoming-message', text: 'Sub-agent finished', persisted: true },
      { type: 'tool', toolCallId: 'followup', state: 'running' },
    ];
    const messages = [user, suspended];

    expect(mergeLiveToolContinuation(messages, triggerParts)).toEqual({
      messages,
      parts: triggerParts,
    });
  });

  it('does not merge an unrelated live turn into a completed tool-only turn', () => {
    const completedToolTurn: Message = {
      role: 'assistant',
      content: '',
      parts: [{ type: 'tool', toolCallId: 'send-1', state: 'completed', output: 'sent' }],
    };
    const nextTurnParts: AGUIPart[] = [{ type: 'tool', toolCallId: 'other-1', state: 'running' }];
    const messages = [user, completedToolTurn];

    expect(mergeLiveToolContinuation(messages, nextTurnParts)).toEqual({
      messages,
      parts: nextTurnParts,
    });
  });

  it('treats canvas_action as a turn boundary and does not merge across it', () => {
    const completedToolTurn: Message = {
      role: 'assistant',
      content: '',
      parts: [{ type: 'tool', toolCallId: 'render-1', state: 'completed', output: 'ok' }],
    };
    const canvasAction: Message = {
      role: 'canvas_action',
      content: '[canvas: apply] "Apply"',
    };
    const nextApproval: AGUIPart[] = [
      {
        type: 'tool',
        toolCallId: 'apply-cmd',
        state: 'approval-requested',
        approvalId: 'apply-cmd',
      },
    ];
    const messages = [user, completedToolTurn, canvasAction];

    expect(mergeLiveToolContinuation(messages, nextApproval)).toEqual({
      messages,
      parts: nextApproval,
    });
  });

  it('still merges shared tool calls when the live buffer includes a mid-run incoming message', () => {
    const incoming: AGUIPart = { type: 'incoming-message', text: 'Steer: check tests too' };
    const resumed: AGUIPart = {
      ...pending,
      state: 'completed',
      approvalId: undefined,
      output: 'ok',
    };
    const storedWithProse: Message = {
      role: 'assistant',
      content: 'Running checks',
      parts: [{ type: 'text', text: 'Running checks' }, pending],
    };

    expect(mergeLiveToolContinuation([user, storedWithProse], [resumed, incoming])).toEqual({
      messages: [user],
      parts: [{ type: 'text', text: 'Running checks' }, resumed, incoming],
    });
  });
});
