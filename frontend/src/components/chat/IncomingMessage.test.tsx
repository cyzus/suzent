import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { processEvent } from '../../hooks/useAGUI';
import { buildAguiActivityChunks } from './ActivityRail';
import { IncomingMessage } from './IncomingMessage';

vi.mock('../../i18n', () => ({
  useI18n: () => ({ locale: 'en', t: (key: string) => key }),
}));
vi.mock('./UserMessage', () => ({
  UserMessage: ({
    message,
    senderLabel,
  }: {
    message: { content: string };
    senderLabel?: string;
  }) => (
    <div data-user-bubble>
      {senderLabel}
      {message.content}
    </div>
  ),
}));

const fromSuzent =
  '[Agent message from Regent (focal-suzent)]\n<!-- suzent-agent-inbox:m1 -->\nAim it at the GitHub page instead.';

describe('a message taken in mid-turn', () => {
  it('lands in the live reply in order', () => {
    const { parts } = processEvent(
      {
        type: 'CUSTOM',
        data: { type: 'CUSTOM', name: 'incoming_message', value: { content: fromSuzent } },
      },
      [{ type: 'text', text: 'Working on the page.' }]
    );

    expect(buildAguiActivityChunks(parts).map((chunk) => chunk.type)).toEqual([
      'text',
      'incoming-message',
    ]);
  });

  it("shows Regent's request as the user's message", () => {
    const html = renderToStaticMarkup(<IncomingMessage text={fromSuzent} />);

    expect(html).toContain('data-user-bubble');
    expect(html).toContain('Aim it at the GitHub page instead.');
    expect(html).toContain('chatMessage.sentByRegent');
    expect(html).not.toContain('suzent-agent-inbox');
  });

  it("shows the user's words Regent passed on as theirs, with Regent's note under them", () => {
    const handoff =
      '[Agent message from Regent (focal-suzent)]\n<!-- suzent-agent-inbox:m2 -->\n' +
      "[The user's own words to Regent]\n帮我装 gcloud\n\n[Regent's note]\nUse winget.\nVerify the installation.";
    const html = renderToStaticMarkup(<IncomingMessage text={handoff} />);

    expect(html).toContain('chatMessage.forwardedByRegent');
    expect(html).toContain('帮我装 gcloud');
    expect(html).toContain('data-regent-note');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain('Use winget.');
    expect(html).not.toContain('Verify the installation.');
    expect(html).not.toContain('[Regent&#x27;s note]');
  });

  it('shows any other message as a trigger card', () => {
    const html = renderToStaticMarkup(
      <IncomingMessage text={'[Agent message from Ops (chat-9)]\nPlease check the deploy'} />
    );

    expect(html).not.toContain('data-user-bubble');
    expect(html).toContain('Ops');
    expect(html).not.toContain('Please check the deploy');
    expect(html).toContain('aria-expanded="false"');
  });
});
