import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { AGUIPart } from '../../types/agui';
import { SubAgentReference } from './SubAgentReference';

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars ? `${key}:${JSON.stringify(vars)}` : key,
  }),
}));
vi.mock('../../hooks/useSubAgentStatus', () => ({
  useSubAgentStatus: () => ({
    taskStates: { sub_live: { task_id: 'sub_live', tool_call_id: 'call-live', status: 'running' } },
  }),
}));

function agentCall(toolCallId: string, description: string, taskId?: string): AGUIPart {
  return {
    type: 'tool',
    toolName: 'agent',
    toolCallId,
    args: JSON.stringify({ description }),
    output: taskId
      ? JSON.stringify({ metadata: { task_id: taskId, status: 'completed' } })
      : undefined,
  };
}

describe('SubAgentReference', () => {
  it('names a single sub-chat directly', () => {
    const html = renderToStaticMarkup(
      <SubAgentReference parts={[agentCall('c1', 'Read the notes', 'sub_a')]} onOpen={() => {}} />
    );
    expect(html).toContain('subAgents.referenceOneHeader');
    expect(html).toContain('Read the notes');
  });

  it('counts several sub-chats, including a blocking one still running', () => {
    const html = renderToStaticMarkup(
      <SubAgentReference
        parts={[agentCall('c1', 'One', 'sub_a'), agentCall('call-live', 'Two')]}
        onOpen={() => {}}
      />
    );
    expect(html).toContain('subAgents.referenceMany:{&quot;count&quot;:2}');
  });

  it('marks a running sub-chat the way the chat list does, and a settled one not at all', () => {
    const running = renderToStaticMarkup(
      <SubAgentReference parts={[agentCall('call-live', 'Two')]} onOpen={() => {}} />
    );
    expect(running).toContain('bg-brutal-blue');
    expect(running).toContain('subAgents.status.running');

    const done = renderToStaticMarkup(
      <SubAgentReference parts={[agentCall('c1', 'One', 'sub_a')]} onOpen={() => {}} />
    );
    expect(done).not.toContain('bg-brutal-blue');
    expect(done).toContain('subAgents.status.completed');
  });

  it('lists up to three sub-chats open and folds the rest behind a count', () => {
    const three = renderToStaticMarkup(
      <SubAgentReference
        parts={[
          agentCall('c1', 'One', 'sub_a'),
          agentCall('c2', 'Two', 'sub_b'),
          agentCall('c3', 'Three', 'sub_c'),
        ]}
        onOpen={() => {}}
      />
    );
    expect(three).toContain('Three');
    expect(three).not.toContain('subAgents.referenceMore');

    const five = renderToStaticMarkup(
      <SubAgentReference
        parts={['One', 'Two', 'Three', 'Four', 'Five'].map((name, i) =>
          agentCall(`c${i}`, name, `sub_${i}`)
        )}
        onOpen={() => {}}
      />
    );
    expect(five).toContain('Three');
    expect(five).not.toContain('Four');
    expect(five).toContain('subAgents.referenceMore:{&quot;count&quot;:2}');
  });

  it('renders nothing without agent calls or a way to open them', () => {
    expect(renderToStaticMarkup(<SubAgentReference parts={[]} onOpen={() => {}} />)).toBe('');
    expect(
      renderToStaticMarkup(<SubAgentReference parts={[agentCall('c1', 'One', 'sub_a')]} />)
    ).toBe('');
  });
});
