import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import {
  permissionApprovalsToParts,
  resolvedApprovalToolCallIds,
  useApprovalRestore,
} from './useApprovalRestore';
import type { AGUIPart } from '../../types/agui';

describe('restored approval resolution', () => {
  function fixture() {
    let hook!: ReturnType<typeof useApprovalRestore>;
    const clearParts = vi.fn();
    const restorePartsFromSeed = vi.fn();
    function Probe(): null {
      hook = useApprovalRestore({
        clearParts,
        restorePartsFromSeed,
        setIsStreaming: vi.fn(),
        streamingChatIdRef: { current: null },
      });
      return null;
    }
    renderToStaticMarkup(createElement(Probe));
    return { hook, clearParts, restorePartsFromSeed };
  }

  it('accepts the next approval when history resolves the cached call first', async () => {
    const { hook, clearParts, restorePartsFromSeed } = fixture();
    const pending = (id: string): AGUIPart[] => [
      { type: 'tool', toolCallId: id, approvalId: id, state: 'approval-requested' },
    ];
    const cached = pending('first');
    hook.restorePendingApprovals('chat', cached);
    const isCurrent = hook.beginPermissionCheck();
    const response = Promise.resolve(pending('second')).then((parts) => {
      if (isCurrent()) hook.restorePendingApprovals('chat', parts);
    });
    hook.clearIfResolved('chat', cached, new Set(['first']));
    expect(clearParts).toHaveBeenCalledOnce();
    await response;
    expect(restorePartsFromSeed).toHaveBeenLastCalledWith(pending('second'));
  });

  it('discards checks superseded by a newer request, decision or turn', () => {
    const { hook } = fixture();
    const first = hook.beginPermissionCheck();
    const second = hook.beginPermissionCheck();
    expect(first()).toBe(false);
    expect(second()).toBe(true);
    hook.invalidatePermissionCheck();
    expect(second()).toBe(false);
    expect(hook.beginPermissionCheck()()).toBe(true);
  });

  const resolved = (part: Partial<AGUIPart>): boolean =>
    resolvedApprovalToolCallIds([
      {
        role: 'assistant',
        content: '',
        parts: [{ type: 'tool', toolCallId: 'pending-call', ...part }],
      },
    ]).has('pending-call');

  it('keeps restored approvals when snapshots are running or incomplete', () => {
    expect(resolved({ state: 'running' })).toBe(false);
    expect(resolved({ state: 'running', output: 'partial shell output' })).toBe(false);
    expect(resolved({})).toBe(false);
    expect(resolved({ state: 'approval-requested', approvalId: 'approval' })).toBe(false);
  });

  it('clears restored approvals only on terminal evidence', () => {
    expect(resolved({ state: 'completed', output: '' })).toBe(true);
    expect(resolved({ state: 'error' })).toBe(true);
    expect(resolved({ output: 'legacy result' })).toBe(true);
  });
});

describe('permissionApprovalsToParts', () => {
  it('reconstructs an actionable approval from backend state', () => {
    const parts = permissionApprovalsToParts([
      {
        approvalId: 'approval-1',
        toolCallId: 'call-1',
        toolName: 'run_command',
        args: { content: 'npm test' },
        decision: {
          behavior: 'ask',
          reason: 'Needs approval',
          reasonCode: 'shell_policy_ask',
          risk: 'high',
          actions: [
            {
              id: 'allow_once',
              label: 'Allow',
              behavior: 'allow',
              scope: 'once',
            },
          ],
        },
      },
    ]);

    expect(parts).toHaveLength(1);
    expect(parts[0]).toMatchObject({
      toolCallId: 'call-1',
      approvalId: 'approval-1',
      state: 'approval-requested',
    });
    expect(JSON.parse(parts[0].args || '{}').content).toBe('npm test');
  });
});
