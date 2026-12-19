import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { useToolApproval } from './useToolApproval';
import type { ChatConfig } from '../../types/api';

describe('useToolApproval', () => {
  it('routes approval resume to the active chat rather than a stale suspended streamingChatIdRef', async () => {
    const resumeStream = vi.fn().mockResolvedValue(undefined);
    const setIsStreaming = vi.fn();
    let captured: ReturnType<typeof useToolApproval> | null = null;

    const Probe: React.FC = () => {
      captured = useToolApproval({
        currentChatId: 'active-chat',
        activeStreamingChatId: 'stale-suspended-chat',
        config: { model: 'm', agent: 'a', tools: [] } as ChatConfig,
        messages: [],
        streamingParts: [],
        streamingChatIdRef: { current: 'stale-suspended-chat' },
        activeChatIdRef: { current: 'active-chat' },
        retireStopAttempt: vi.fn(),
        setConfig: vi.fn(),
        updateMessage: vi.fn(),
        setIsStreaming,
        resumeStream,
        resolveApproval: vi.fn(),
        addApprovalDecision: () => true,
        consumeApprovalDecisions: () => [
          {
            approvalId: 'req-1',
            toolCallId: 'call-1',
            approved: true,
          },
        ],
      });
      return null;
    };

    renderToStaticMarkup(<Probe />);
    expect(captured).not.toBeNull();
    await captured!.handleToolApproval('req-1', 'call-1', true);

    expect(setIsStreaming).toHaveBeenCalledWith(true, 'active-chat');
    expect(resumeStream).toHaveBeenCalledTimes(1);
    expect(resumeStream.mock.calls[0][0].chat_id).toBe('active-chat');
  });
});

describe('answering an approval saved with its turn', () => {
  it('stops the saved call asking at once', async () => {
    const updateMessage = vi.fn();
    let captured: ReturnType<typeof useToolApproval> | null = null;
    const Probe: React.FC = () => {
      captured = useToolApproval({
        currentChatId: 'chat',
        activeStreamingChatId: null,
        config: { model: 'm', agent: 'a', tools: [] } as ChatConfig,
        messages: [
          {
            role: 'assistant',
            content: '',
            parts: [
              {
                type: 'tool',
                toolCallId: 'call-1',
                toolName: 'run_command',
                args: '{}',
                state: 'approval-requested',
                approvalId: 'req-1',
              },
            ],
          },
        ],
        streamingParts: [],
        streamingChatIdRef: { current: null },
        activeChatIdRef: { current: 'chat' },
        retireStopAttempt: vi.fn(),
        setConfig: vi.fn(),
        updateMessage,
        setIsStreaming: vi.fn(),
        resumeStream: vi.fn().mockResolvedValue(undefined),
        resolveApproval: vi.fn(),
        addApprovalDecision: () => true,
        consumeApprovalDecisions: () => [
          { approvalId: 'req-1', toolCallId: 'call-1', approved: true },
        ],
      });
      return null;
    };

    renderToStaticMarkup(<Probe />);
    await captured!.handleToolApproval('req-1', 'call-1', true, null, 'run_command', 'allow_once');

    expect(updateMessage).toHaveBeenCalledTimes(1);
    const [index, update] = updateMessage.mock.calls[0];
    expect(index).toBe(0);
    expect(update.parts[0]).toMatchObject({
      state: 'running',
      approvalId: undefined,
      permissionResolution: {
        toolCallId: 'call-1',
        toolName: 'run_command',
        behavior: 'allow',
        source: 'user',
        actionId: 'allow_once',
        scope: 'once',
      },
    });
  });
});
