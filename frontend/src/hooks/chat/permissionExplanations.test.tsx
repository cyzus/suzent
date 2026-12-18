import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';

import { I18nProvider } from '../../i18n';
import type { AGUIPart } from '../../types/agui';
import { PermissionApprovalDock } from '../../components/chat/PermissionApprovalDock';
import { applyExplanationEvent } from './permissionExplanations';

const flagged = (toolCallId: string): AGUIPart => ({
  type: 'tool',
  toolCallId,
  approvalId: toolCallId,
  toolName: 'run_command',
  state: 'approval-requested',
  args: JSON.stringify({ content: 'git push origin main' }),
  permission: {
    behavior: 'ask',
    reason: 'Flagged for review by gemini-decision-2 (72% confidence).',
    reasonCode: 'auto_classifier_high_risk',
    risk: 'high',
    actions: [],
  },
});

const render = (part: AGUIPart): string =>
  renderToStaticMarkup(
    <I18nProvider>
      <PermissionApprovalDock parts={[part]} onDecision={() => undefined} />
    </I18nProvider>
  );

const explain = (toolCallId: string, text: string, done: boolean): void =>
  applyExplanationEvent({
    event: 'permission_explanation',
    chat_id: 'chat-1',
    tool_call_id: toolCallId,
    text,
    done,
  } as Parameters<typeof applyExplanationEvent>[0]);

describe('streamed approval reason', () => {
  it('shows the short reason until the explanation arrives', () => {
    const html = render(flagged('call-short'));
    expect(html).toContain('Flagged for review by gemini-decision-2');
    expect(html).not.toContain('aria-busy="true"');
  });

  it('replaces the short reason with the text streamed so far', () => {
    explain('call-streaming', 'Pushing to main ', false);
    const html = render(flagged('call-streaming'));
    expect(html).toContain('Pushing to main');
    expect(html).not.toContain('Flagged for review');
    expect(html).toContain('aria-busy="true"');

    explain('call-streaming', 'Pushing to main skips review.', true);
    const finished = render(flagged('call-streaming'));
    expect(finished).toContain('Pushing to main skips review.');
    expect(finished).not.toContain('aria-busy="true"');
  });

  it('keeps the short reason when the explanation came out empty', () => {
    explain('call-empty', 'Partial', false);
    explain('call-empty', '', true);
    expect(render(flagged('call-empty'))).toContain('Flagged for review');
  });
});
