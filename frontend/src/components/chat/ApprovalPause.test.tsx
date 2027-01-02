import React from 'react';
import { renderToStaticMarkup as renderMarkup } from 'react-dom/server';
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';

vi.mock('../../hooks/useChatStore', () => ({
  useChatCoreStore: () => ({ currentChatId: 'chat-1', chats: [] }),
  useChatStreamingStore: () => ({ isStreaming: false, activeStreamingChatId: null }),
  useChatStore: () => ({}),
}));

import { I18nProvider } from '../../i18n';
import type { AGUIPart } from '../../hooks/useAGUI';
import { TurnActivity, getApprovalPause } from './ActivityRail';
import { AssistantMessage } from './AssistantMessage';

beforeAll(() => vi.stubGlobal('navigator', { language: 'en', languages: ['en'] }));
afterAll(() => vi.unstubAllGlobals());

function render(node: React.ReactNode): string {
  return renderMarkup(<I18nProvider>{node}</I18nProvider>);
}

const finished: AGUIPart = {
  type: 'tool',
  toolCallId: 'read-1',
  toolName: 'read_file',
  args: '{"path":"a.py"}',
  output: 'contents',
  state: 'completed',
};

const waiting: AGUIPart = {
  type: 'tool',
  toolCallId: 'merge-1',
  toolName: 'run_command',
  args: '{"command":"gh pr merge 1"}',
  state: 'approval-requested',
  approvalId: 'merge-1',
};

const approved: AGUIPart = {
  ...waiting,
  state: 'completed',
  approvalId: undefined,
  output: 'merged',
  permission: {
    behavior: 'ask',
    reason: 'Command requires approval',
    reasonCode: 'shell_chaining',
    risk: 'medium',
    actions: [],
  },
};

describe('TurnActivity with a pending approval', () => {
  const children = [<div key="work">earlier work</div>, <div key="pending">pending rail</div>];

  it('keeps the pending rail out of the folded work and names it in the toggle', () => {
    const markup = render(
      <TurnActivity
        finalStart={2}
        isStreaming={false}
        durationSeconds={69}
        persistentIndices={[1]}
        approvalPending
      >
        {children}
      </TurnActivity>
    );
    expect(markup).toContain('pending rail');
    expect(markup).not.toContain('earlier work');
    expect(markup).toContain('Approval needed');
    expect(markup).not.toContain('turn-chevron');
    expect(markup).not.toContain('Worked for');
  });

  it('does the same in the regent layout', () => {
    const markup = render(
      <TurnActivity
        regent
        finalStart={2}
        isStreaming={false}
        durationSeconds={69}
        persistentIndices={[1]}
        approvalPending
      >
        {children}
      </TurnActivity>
    );
    expect(markup).toContain('pending rail');
    expect(markup).toContain('Approval needed');
    expect(markup).not.toContain('Worked for');
  });

  it('still shows the duration once nothing is pending', () => {
    const markup = render(
      <TurnActivity finalStart={2} isStreaming={false} durationSeconds={69}>
        {children}
      </TurnActivity>
    );
    expect(markup).toContain('Worked for 1m 9s');
    expect(markup).toContain('turn-chevron');
    expect(markup).not.toContain('pending rail');
  });
});

describe('getApprovalPause', () => {
  it('reads a textless turn stopped on an approval as waiting', () => {
    expect(getApprovalPause([finished, waiting], false)).toBe('waiting');
  });

  it('reads it as stopped once the user has written since', () => {
    expect(getApprovalPause([finished, waiting], true)).toBe('stopped');
  });

  it('reads a turn whose last call was approved as continued', () => {
    expect(getApprovalPause([finished, approved], false)).toBe('continued');
  });

  it('says nothing for a turn with a reply of its own or no approval', () => {
    expect(getApprovalPause([waiting, { type: 'text', text: 'Merging now' }], false)).toBe(
      undefined
    );
    expect(getApprovalPause([finished], false)).toBe(undefined);
    expect(getApprovalPause([finished, { type: 'text', text: '  ' }], false)).toBe(undefined);
  });
});

describe('AssistantMessage for a turn that stopped on an approval', () => {
  it('combines restart work into one toggle and leaves the final reply visible', () => {
    const markup = render(
      <AssistantMessage
        message={{
          role: 'assistant',
          content: 'Done',
          parts: [finished, { type: 'text', text: 'Done' }],
        }}
        messageIndex={3}
        isStreaming={false}
        isLastMessage
        workedDurationSeconds={84}
        restartHistory={{ parts: [waiting], seconds: 183, messageIndex: 1 }}
      />
    );
    expect(markup.match(/activity-turn-duration/g)).toHaveLength(1);
    expect(markup).toContain('Worked for 4m 27s');
    expect(markup).toContain('Continued after restart');
    expect(markup).toContain('Done');
    expect(markup).not.toContain('Approval needed');
  });

  it('keeps pre-restart work expandable without a stale approval or duplicate signature', () => {
    const markup = render(
      <AssistantMessage
        message={{
          role: 'assistant',
          content: '',
          parts: [finished, waiting],
          model: 'gemini/gemini-4-carbon',
        }}
        messageIndex={3}
        isStreaming={false}
        isLastMessage={false}
        workedDurationSeconds={69}
        resumedAfterRestart
      />
    );
    expect(markup).toContain('Worked for 1m 9s');
    expect(markup).toContain('turn-chevron');
    expect(markup).not.toContain('data-approval-pause');
    expect(markup).not.toContain('Approval needed');
    expect(markup).not.toContain('gemini-4-carbon');
  });

  const renderTurn = (parts: AGUIPart[], repliedTo = false): string =>
    render(
      <AssistantMessage
        message={{ role: 'assistant', content: '', parts, model: 'gemini/gemini-4-carbon' }}
        messageIndex={3}
        isStreaming={false}
        isLastMessage
        workedDurationSeconds={69}
        repliedTo={repliedTo}
      />
    );

  it('shows the waiting approval and says the turn is waiting', () => {
    const markup = renderTurn([finished, waiting]);
    expect(markup).toContain('Approval needed');
    expect(markup).not.toContain('Worked for');
    expect(markup).toContain('data-approval-pause="waiting"');
    expect(markup).toContain('Waiting for your approval to continue');
  });

  it('folds a stale approval away once the user has moved on', () => {
    const markup = renderTurn([finished, waiting], true);
    expect(markup).toContain('Worked for 1m 9s');
    expect(markup).toContain('data-approval-pause="stopped"');
  });

  it('says the turn went on after the approval instead of an empty reply', () => {
    const markup = renderTurn([finished, approved]);
    expect(markup).toContain('Worked for 1m 9s');
    expect(markup).toContain('Continued after your approval');
  });
});
