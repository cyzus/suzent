import { describe, expect, it } from 'vitest';
import type { Message } from '../types/api';
import { extractWebHistory, hasWebHistoryInMessages } from './useWebHistory';

describe('useWebHistory', () => {
  it('extracts web_search and webpage_fetch from structured AG-UI parts including Code Mode nested calls', () => {
    const messages: Message[] = [
      {
        role: 'assistant',
        content: 'Here is what I found.',
        timestamp: '2026-12-19T10:00:00Z',
        parts: [
          {
            type: 'tool',
            toolCallId: 'run-1',
            toolName: 'run_code',
            args: '{"code":"await web_search(...)"}',
            output: '{"ok":true}',
          },
          {
            type: 'tool',
            toolCallId: 'run-1__1',
            parentToolCallId: 'run-1',
            toolName: 'web_search',
            args: JSON.stringify({ query: 'harbor terminal bench' }),
            output: JSON.stringify({
              success: true,
              message: JSON.stringify({
                source: 'SearXNG',
                results: [{ title: 'Harbor', url: 'https://huggingface.co/datasets/harbor' }],
              }),
            }),
          },
          {
            type: 'tool',
            toolCallId: 'run-1__2',
            parentToolCallId: 'run-1',
            toolName: 'webpage_fetch',
            args: JSON.stringify({ url: 'https://github.com/harbor-framework/terminal-bench' }),
            output: JSON.stringify({
              success: true,
              message: '# Terminal Bench',
              metadata: {
                url: 'https://github.com/harbor-framework/terminal-bench',
                title: 'harbor-framework/terminal-bench',
              },
            }),
          },
        ],
      },
    ];

    expect(hasWebHistoryInMessages(messages)).toBe(true);
    const items = extractWebHistory(messages);
    expect(items).toHaveLength(2);
    expect(items[0]).toMatchObject({
      id: 'run-1__1',
      type: 'search',
      title: 'harbor terminal bench',
    });
    expect(items[1]).toMatchObject({
      id: 'run-1__2',
      type: 'page',
      title: 'harbor-framework/terminal-bench',
      url: 'https://github.com/harbor-framework/terminal-bench',
    });
  });

  it('ignores running/empty tool parts without output', () => {
    const messages: Message[] = [
      {
        role: 'assistant',
        content: '',
        parts: [
          {
            type: 'tool',
            toolCallId: 'pending-1',
            toolName: 'web_search',
            args: JSON.stringify({ query: 'in flight' }),
            output: '',
          },
        ],
      },
    ];

    expect(hasWebHistoryInMessages(messages)).toBe(false);
    expect(extractWebHistory(messages)).toEqual([]);
  });

  it('falls back to legacy <details> tool blocks in msg.content when parts are absent', () => {
    const messages: Message[] = [
      {
        role: 'assistant',
        content:
          '<details data-tool-call-id="legacy-1"><summary>🔧 web_search</summary><pre><code>{"query":"suzent"}</code></pre></details>' +
          '<details data-tool-call-id="legacy-1"><summary>📦 web_search</summary><pre><code>{"results":[{"title":"Suzent","url":"https://suzent.dev","description":"Agent"}]}</code></pre></details>',
        timestamp: '2026-12-01T08:00:00Z',
      },
    ];

    expect(hasWebHistoryInMessages(messages)).toBe(true);
    const items = extractWebHistory(messages);
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({
      id: 'legacy-1',
      type: 'search',
      title: 'suzent',
    });
  });
});
