import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { SentSteer } from '../../hooks/useSubAgentSteer';
import { SubAgentChatFooter } from './SubAgentChatFooter';

const mockSteers = vi.fn<(taskId: string | undefined) => SentSteer[]>(() => []);

vi.mock('../../i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock('../../hooks/useSubAgentSteer', () => ({
  useSentSteers: (taskId: string | undefined) => mockSteers(taskId),
  sendSubAgentSteer: vi.fn(),
}));

describe('SubAgentChatFooter', () => {
  beforeEach(() => {
    mockSteers.mockReturnValue([]);
  });

  it('hides the footer once a sub-agent task completes with no sent steers', () => {
    const html = renderToStaticMarkup(
      <SubAgentChatFooter
        taskId="task-1"
        task={{ status: 'completed', error: null }}
        streamingForCurrentChat={false}
      />
    );

    expect(html).toBe('');
  });

  it('shows only the active badge while running or queued; typing lives in the composer', () => {
    for (const status of ['queued', 'running'] as const) {
      const html = renderToStaticMarkup(
        <SubAgentChatFooter
          taskId="task-2"
          task={{ status, error: null }}
          streamingForCurrentChat={false}
        />
      );

      expect(html).toContain(`subAgents.status.${status}`);
      expect(html).not.toContain('subAgents.stop');
      expect(html).not.toContain('subAgents.steerPlaceholder');
    }
  });

  it('renders nothing before task state loads', () => {
    const html = renderToStaticMarkup(
      <SubAgentChatFooter taskId="task-loading" task={undefined} streamingForCurrentChat={false} />
    );

    expect(html).toBe('');
  });

  it('surfaces a redirect the composer failed to deliver', () => {
    const html = renderToStaticMarkup(
      <SubAgentChatFooter
        taskId="task-2"
        task={{ status: 'running', error: null }}
        streamingForCurrentChat={false}
        steerError="subAgents.steerFailed"
      />
    );

    expect(html).toContain('subAgents.steerFailed');
  });

  it('shows previously sent steers after completion without rendering a completed badge', () => {
    mockSteers.mockReturnValue([
      { enqueueId: 'q-1', text: 'Focus on the test suite', absorbed: true },
    ]);

    const html = renderToStaticMarkup(
      <SubAgentChatFooter
        taskId="task-3"
        task={{ status: 'completed', error: null }}
        streamingForCurrentChat={false}
      />
    );

    expect(html).toContain('Focus on the test suite');
    expect(html).toContain('subAgents.steerTaken');
    expect(html).not.toContain('subAgents.status.completed');
    expect(html).not.toContain('subAgents.steerPlaceholder');
  });

  it('shows failure and cancellation reasons when present, and hides empty terminal errors', () => {
    for (const status of ['failed', 'cancelled'] as const) {
      const withError = renderToStaticMarkup(
        <SubAgentChatFooter
          taskId="task-4"
          task={{ status, error: 'Stopped by user' }}
          streamingForCurrentChat={false}
        />
      );
      expect(withError).toContain(`subAgents.status.${status}`);
      expect(withError).toContain('Stopped by user');
      expect(withError).not.toContain('subAgents.stop');

      const withoutError = renderToStaticMarkup(
        <SubAgentChatFooter
          taskId="task-4"
          task={{ status, error: null }}
          streamingForCurrentChat={false}
        />
      );
      expect(withoutError).toBe('');
    }
  });

  it('hides terminal banners while a follow-up turn is streaming in the chat', () => {
    mockSteers.mockReturnValue([{ enqueueId: 'q-2', text: 'Earlier redirect', absorbed: true }]);

    for (const status of ['completed', 'failed', 'cancelled'] as const) {
      const html = renderToStaticMarkup(
        <SubAgentChatFooter
          taskId="task-5"
          task={{ status, error: status === 'completed' ? null : 'Previous error' }}
          streamingForCurrentChat={true}
        />
      );
      expect(html).toBe('');
    }
  });
});
