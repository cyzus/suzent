import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { RegentQueueView } from './RegentQueue';
import type { ChatStateRow } from '../../lib/chatStates';

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    t: (key: string, values?: Record<string, number>) =>
      values?.count !== undefined ? `${key}:${values.count}` : key,
  }),
}));

const row = (chatId: string, extra: Partial<ChatStateRow> = {}): ChatStateRow => ({
  chatId,
  title: `Chat ${chatId}`,
  projectId: 'p',
  projectName: 'suzent',
  state: 'waiting',
  waitingKind: 'reply',
  waitingReason: null,
  summary: null,
  lastActiveAt: null,
  resolvedAt: null,
  openTasks: 0,
  doneTasks: 0,
  ...extra,
});
const render = (rows: ChatStateRow[]): string =>
  renderToStaticMarkup(<RegentQueueView rows={rows} onOpenChat={() => {}} />);

describe("Regent's sidebar queue", () => {
  it('lists blocked chats before ones waiting on a reply, then running chats', () => {
    const html = render([
      row('a'),
      row('b', { waitingKind: 'approval' }),
      row('c', { state: 'running', waitingKind: null }),
      row('d', { state: 'idle', waitingKind: null }),
    ]);
    expect(html.indexOf('Chat b')).toBeLessThan(html.indexOf('Chat a'));
    expect(html.indexOf('Chat a')).toBeLessThan(html.indexOf('Chat c'));
    expect(html).not.toContain('Chat d');
    expect(html).toContain('chatBoard.reason.approval');
  });

  it('folds a long waiting list behind a show-more row', () => {
    const html = render(['1', '2', '3', '4', '5', '6'].map((id) => row(id)));
    expect(html).toContain('Chat 4');
    expect(html).not.toContain('Chat 5');
    expect(html).toContain('chatList.regentQueue.showMore:2');
  });

  it('shows why a chat is waiting on the user instead of a generic reply tag', () => {
    const html = render([
      row('a', {
        waitingReason: '询问用户是对相关商业投资标的感兴趣还是具体产品原型设计',
        summary: '已拆解非侵入式肌电、外骨骼义肢及HUD技术现状，并询问用户后续探讨方向。',
      }),
      row('b', {
        waitingReason: null,
        summary: '已提供确认Slack套餐的3种方法，等待用户查看后决定后续。',
      }),
    ]);
    expect(html).toContain('询问用户是对相关商业投资标的感兴趣还是具体产品原型设计');
    expect(html).toContain('已提供确认Slack套餐的3种方法，等待用户查看后决定后续。');
    expect(html).not.toContain('>chatBoard.reason.reply<');
  });

  it('says all clear when nothing waits or runs', () => {
    expect(render([row('a', { state: 'idle' })])).toContain('chatBoard.allClear');
  });

  it('distinguishes an approval from a question and an ordinary wait', () => {
    expect(render([row('a', { waitingKind: 'approval' })])).toContain('bg-brutal-yellow');
    expect(render([row('a', { waitingKind: 'question' })])).toContain('bg-brutal-yellow');
    expect(render([row('a', { state: 'running', waitingKind: null })])).toContain('bg-brutal-blue');
    for (const waitingKind of ['reply', 'task'] as const) {
      expect(render([row('a', { waitingKind })])).toContain('border-2 border-neutral-500');
    }
  });

  it('renders vertical-spine PR badges, active peek highlight, and tiered artifact thumbnails', () => {
    const waitingRow = row('wait-1', {
      title: 'Open identity protocol',
      waitingReason: 'Ready to squash merge PR 1024',
      pr: { number: 1024, state: 'OPEN' },
      hasWorktree: true,
    });
    const idleRow = row('idle-1', {
      title: 'Electron migration',
      state: 'idle',
      waitingKind: null,
      summary: 'PR 990 merged',
    });
    const resolvedRow = row('done-1', {
      title: 'Old completed thread',
      state: 'resolved',
      waitingKind: null,
      resolvedAt: '2026-12-10T10:00:00Z',
    });
    const artifactsByChat = new Map([
      [
        'wait-1',
        [
          {
            name: 'spec-v0.md',
            path: 'artifacts/spec-v0.md',
            project_id: 'p',
            chat_id: 'wait-1',
            chat_title: 'Open identity protocol',
            serve_chat_id: 'wait-1',
            kind: 'file' as const,
            size: 1200,
            modified: 1700000001,
          },
          {
            name: 'diagram.png',
            path: 'artifacts/diagram.png',
            project_id: 'p',
            chat_id: 'wait-1',
            chat_title: 'Open identity protocol',
            serve_chat_id: 'wait-1',
            kind: 'image' as const,
            size: 2400,
            modified: 1700000002,
          },
          {
            name: 'third-hidden.txt',
            path: 'artifacts/third-hidden.txt',
            project_id: 'p',
            chat_id: 'wait-1',
            chat_title: 'Open identity protocol',
            serve_chat_id: 'wait-1',
            kind: 'file' as const,
            size: 800,
            modified: 1700000003,
          },
        ],
      ],
      [
        'idle-1',
        [
          {
            name: 'idle-cover.png',
            path: 'artifacts/idle-cover.png',
            project_id: 'p',
            chat_id: 'idle-1',
            chat_title: 'Electron migration',
            serve_chat_id: 'idle-1',
            kind: 'image' as const,
            size: 1000,
            modified: 1700000004,
          },
          {
            name: 'idle-second-hidden.md',
            path: 'artifacts/idle-second-hidden.md',
            project_id: 'p',
            chat_id: 'idle-1',
            chat_title: 'Electron migration',
            serve_chat_id: 'idle-1',
            kind: 'file' as const,
            size: 500,
            modified: 1700000005,
          },
        ],
      ],
    ]);

    const html = renderToStaticMarkup(
      <RegentQueueView
        rows={[waitingRow, idleRow, resolvedRow]}
        onOpenChat={() => {}}
        activePeekChatId="wait-1"
        artifactsByChatId={artifactsByChat}
        showIdle
      />
    );
    expect(html).toContain('#1024');
    expect(html).toContain('spec-v0.md');
    expect(html).toContain('diagram.png');
    expect(html).not.toContain('third-hidden.txt');
    expect(html).toContain('idle-cover.png');
    expect(html).not.toContain('idle-second-hidden.md');
    expect(html).toContain('shadow-[inset_3px_0_0_var(--brutal-yellow)]');
  });

  it('filters threads by controlled projectFilter', () => {
    const html = renderToStaticMarkup(
      <RegentQueueView
        rows={[
          row('a', { projectId: 'p1', projectName: 'Alpha' }),
          row('b', { projectId: 'p2', projectName: 'Beta' }),
        ]}
        projectFilter="p2"
        onOpenChat={() => {}}
      />
    );
    expect(html).toContain('Chat b');
    expect(html).not.toContain('Chat a');
  });

  it('puts the full title tooltip on the title span even when a reason is shown', () => {
    const html = render([
      row('a', {
        title: '侧边栏等待状态同步修复',
        waitingReason: '需要确认是否保留旧字段',
      }),
    ]);
    expect(html).toContain('title="侧边栏等待状态同步修复"');
    expect(html).toContain('title="需要确认是否保留旧字段"');
  });
});
