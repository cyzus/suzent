import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import {
  NoticeMessage,
  SystemTriggeredMessage,
  TriggerBlock,
  TriggerReference,
  TriggerRow,
} from './StatusMessages';
import { parseTrigger } from '../../lib/triggerRows';
import { I18nProvider } from '../../i18n';
import { OpenChatContext } from './openChatContext';

function renderReminder(content: string, timestamp?: string): string {
  return renderToStaticMarkup(
    <I18nProvider>
      <SystemTriggeredMessage message={{ role: 'system_triggered', content, timestamp }} />
    </I18nProvider>
  );
}

function renderNotice(message: Parameters<typeof NoticeMessage>[0]['message'], resolved = false) {
  return renderToStaticMarkup(
    <I18nProvider>
      <NoticeMessage message={message} resolved={resolved} />
    </I18nProvider>
  );
}

describe('NoticeMessage', () => {
  it('draws a running compaction as a divider and holds the cube back', () => {
    const html = renderNotice({ role: 'notice', content: 'Auto compaction running...' });

    expect(html).toContain('role="separator"');
    expect(html).toMatch(/Compacting context…|正在压缩上下文…/);
    expect(html).not.toContain('suzent-cc-scene');
  });

  it('says a cold cache is why the prepared summary was used, and offers the summary', () => {
    const html = renderNotice({
      role: 'notice',
      content: 'Auto context compaction: 118.0k -> 19.0k tokens',
      timestamp: '2026-11-13T09:02:00Z',
      metadata: {
        kind: 'context_compaction',
        stage: 'complete',
        source: 'auto_midrun',
        tokens_before: 118_000,
        tokens_after: 19_000,
        reason: 'cold_cache',
        idle_seconds: 2820,
        summary: '## Goal\nShip it',
      },
    });

    expect(html).toContain('118K → 19K');
    expect(html).toMatch(/Away 47 min|离开 47 分钟/);
    expect(html).toMatch(/Show summary|查看摘要/);
    expect(html).not.toContain('Ship it');
  });

  it('reads the token counts of an older notice from its text', () => {
    const html = renderNotice({
      role: 'notice',
      content: 'Auto context compaction: 152.3k -> 18.4k tokens (64 -> 9 messages)',
    });

    expect(html).toContain('152.3K → 18.4K');
    expect(html).not.toMatch(/Show summary|查看摘要/);
  });

  it('marks a failure as kept history, or as resolved by a later retry', () => {
    const failed = renderNotice({
      role: 'notice',
      content: 'Auto context compaction failed: Compaction timed out. Original history preserved.',
    });
    expect(failed).toMatch(/Compaction timed out|压缩超时/);
    expect(failed).toMatch(/Original history kept|原有历史未改动/);
    expect(failed).toContain('text-brutal-red');

    const resolved = renderNotice({ role: 'notice', content: 'Compaction failed' }, true);
    expect(resolved).toMatch(/A later retry succeeded|后续重试已成功/);
    expect(resolved).not.toContain('text-brutal-red');
  });

  it('keeps the boxed layout for other notices, without an invalid time', () => {
    const html = renderNotice({
      role: 'notice',
      content: 'Images were dropped',
      timestamp: 'invalid',
    });
    expect(html).not.toContain('role="separator"');
    expect(html).toContain('Images were dropped');
    expect(html).not.toContain('<time');
  });
});

describe('SystemTriggeredMessage', () => {
  it('keeps the sender and time visible with the message inside the disclosure', () => {
    const html = renderReminder(
      '[Agent message from Release check (ea0fd988-1234)]\n<!-- suzent-agent-inbox:abc -->\n## Status\n**v0.14.2** is out',
      '2026-11-13T06:14:00Z'
    );

    expect(html).toContain('Release check');
    expect(html).not.toContain('v0.14.2');
    expect(html).not.toContain('suzent-agent-inbox');
    expect(html).not.toContain('Agent message from');
    expect(html).toContain('title="ea0fd988-1234"');
    expect(html).toContain('<time');
  });

  it('leaves completion text out of a finished session row', () => {
    const html = renderReminder(
      '[Agent message from Logs (c1)]\nSession finished in project web.\nAll checks passed.'
    );
    expect(html).toContain('Logs');
    expect(html).not.toMatch(/Finished|已完成|All checks passed/);
    expect(html).toContain('aria-expanded="false"');
  });

  it('starts collapsed with the body available on demand', () => {
    const html = renderReminder('**Scheduled Task: Stand-up reminder**\n\nRemind the user');

    expect(html).toContain('Stand-up reminder');
    expect(html).toContain('trigger-chevron');
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain('uppercase');
  });

  it('has nothing to expand when there is no body', () => {
    const html = renderReminder('**Scheduled Task: Ping**');

    expect(html).toContain('Ping');
    expect(html).not.toContain('aria-expanded');
  });
});

describe('TriggerRow', () => {
  it('counts merged repeats', () => {
    const trigger = parseTrigger('**Scheduled Task: Check**\n\nLook');
    const html = renderToStaticMarkup(
      <I18nProvider>
        <TriggerRow
          entries={[
            { index: 0, trigger, state: 'quiet' },
            { index: 2, trigger, state: 'quiet' },
            { index: 4, trigger, state: 'pending' },
          ]}
        />
      </I18nProvider>
    );

    expect(html).toContain('×3');
  });
});

describe('TriggerBlock', () => {
  const block = (count: number): string =>
    renderToStaticMarkup(
      <I18nProvider>
        <TriggerBlock
          rowIndex={(index) => index + 10}
          runs={Array.from({ length: count }, (_, index) => [
            { index, trigger: parseTrigger(`**Scheduled Task: Job ${index}**`), state: 'quiet' },
          ])}
        />
      </I18nProvider>
    );

  it('keeps every minimap target when the entire block is folded', () => {
    const html = block(6);
    expect(html).toMatch(/6 events|6 条动态/);
    expect(html).not.toContain('Job 2');
    expect(html).not.toContain('Job 5');
    expect(html).toContain('data-message-index="10"');
    expect(html).toContain('data-message-index="15"');
  });

  it('folds two rows but leaves a single event visible', () => {
    expect(block(1)).toContain('Job 0');
    expect(block(2)).toMatch(/2 events|2 条动态/);
    expect(block(2)).not.toContain('Job 0');
  });

  it('keeps blocked status visible without leaking the reason into the row', () => {
    const trigger = parseTrigger(
      '[Agent message from Logs (c1)]\nTask blocked in project web.\nReason: Missing input'
    );
    const runs = [0, 1].map((index) => [{ index, trigger, state: 'quiet' as const }]);
    for (const entries of [runs.slice(0, 1), runs]) {
      const html = renderToStaticMarkup(
        <I18nProvider>
          <TriggerBlock runs={entries} rowIndex={(index) => index} />
        </I18nProvider>
      );
      expect(html).toMatch(/Blocked|已阻塞/);
      expect(html).not.toContain('Missing input');
    }
  });
});

describe('TriggerReference', () => {
  it('names what the reply answers', () => {
    const trigger = parseTrigger('[Agent message from Release check (ea0f)]\nBody');
    const html = renderToStaticMarkup(
      <I18nProvider>
        <TriggerReference entries={[{ index: 0, trigger, state: 'replied' }]} />
      </I18nProvider>
    );

    expect(html.replace(/<[^>]+>/g, '')).toMatch(/Replying to Release check|回应 Release check/);
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain('trigger-chevron');
  });

  it('says a scheduled task woke the agent instead of being answered', () => {
    const trigger = parseTrigger('**Scheduled Task: Morning check**\n\nLook around');
    const html = renderToStaticMarkup(
      <I18nProvider>
        <TriggerReference entries={[{ index: 0, trigger, state: 'replied' }]} />
      </I18nProvider>
    );

    expect(html.replace(/<[^>]+>/g, '')).toMatch(/Woken by Morning check|由 Morning check 唤醒/);
  });

  it('links to the sending local chat while keeping the details toggle when OpenChatContext is provided', () => {
    const trigger = parseTrigger('[Agent message from Release check (ea0f-1234)]\nBody');
    const html = renderToStaticMarkup(
      <I18nProvider>
        <OpenChatContext.Provider value={async () => true}>
          <TriggerReference entries={[{ index: 0, trigger, state: 'replied' }]} />
        </OpenChatContext.Provider>
      </I18nProvider>
    );

    expect(html).toMatch(/Open this chat · Release check|打开这个对话 · Release check/);
    expect(html).toContain('aria-expanded="false"');
    expect(html.match(/<button/g)).toHaveLength(2);
  });

  it('does not turn remote peer or scheduled triggers into local chat links', () => {
    const peerTrigger = parseTrigger('[Agent message from MacBook (peer:abc)]\nBody');
    const html = renderToStaticMarkup(
      <I18nProvider>
        <OpenChatContext.Provider value={async () => true}>
          <TriggerReference entries={[{ index: 0, trigger: peerTrigger, state: 'replied' }]} />
        </OpenChatContext.Provider>
      </I18nProvider>
    );

    expect(html.match(/<button/g)).toHaveLength(1);
    expect(html).not.toMatch(/Open this chat|打开这个对话/);
  });
});

describe('TriggerRow for a background command', () => {
  it('shows the task and how it ended, on the edge the caller asks for', () => {
    const trigger = parseTrigger(
      'Background shell command 5c3f completed.\nTask: Run the tests\nExit code: 0\nElapsed: 1m 3s\n\nOutput (last 4000 characters):\n\x1b[32mok\x1b[39m\nUse check_command for the retained full output if needed.'
    );
    const html = renderToStaticMarkup(
      <I18nProvider>
        <TriggerRow entries={[{ index: 0, trigger, state: 'pending' }]} className="" />
      </I18nProvider>
    );
    expect(html).toContain('Run the tests');
    expect(html).toMatch(/Finished in 1m 3s|已完成，用时 1m 3s/);
    expect(html).toMatch(/^<div class="w-full max-w-3xl "/);
  });
});
