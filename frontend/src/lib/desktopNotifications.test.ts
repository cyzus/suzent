import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const plugin = vi.hoisted(() => ({
  isPermissionGranted: vi.fn(async () => true),
  requestPermission: vi.fn(async () => 'granted'),
}));
vi.mock('@tauri-apps/plugin-notification', () => plugin);

const core = vi.hoisted(() => ({ invoke: vi.fn(async () => undefined) }));
vi.mock('@tauri-apps/api/core', () => core);

import {
  backgroundNotificationTarget,
  batchNotificationTarget,
  bindReplyRun,
  buildAcpApprovalNotificationId,
  buildToolApprovalNotificationId,
  dismissDesktopNotification,
  extractAcpPermissionsFromChunk,
  forgetReply,
  formatApprovalNotificationBody,
  notifyDesktop,
  parseNotificationAction,
  parseNotificationTarget,
  recordReplyChunk,
  selectAcpAllowOnceOptionId,
  summarizeAcpPermission,
  summarizeApprovalTool,
  takeReplyOutcome,
  takeReplyResult,
  truncateNotificationBody,
  watchForReply,
} from './desktopNotifications';

const frame = (data: object): string => `data: ${JSON.stringify(data)}\n\n`;

function setFocus(focused: boolean): void {
  vi.stubGlobal('document', { visibilityState: 'visible', hasFocus: () => focused });
}

describe('desktop notifications', () => {
  beforeEach(() => {
    core.invoke.mockClear();
    vi.stubGlobal('window', { __TAURI__: {} });
  });

  afterEach(() => vi.unstubAllGlobals());

  it('notifies when the window has lost focus', async () => {
    setFocus(false);
    await notifyDesktop('Daily report', 'All systems operational');
    expect(core.invoke).toHaveBeenCalledWith('show_notification', {
      title: 'Daily report',
      body: 'All systems operational',
    });
  });

  it('also notifies while the user is looking at Suzent', async () => {
    setFocus(true);
    await notifyDesktop('Daily report', 'done');
    expect(core.invoke).toHaveBeenCalledWith('show_notification', {
      title: 'Daily report',
      body: 'done',
    });
  });

  it('never calls into the desktop shell in web mode', async () => {
    vi.stubGlobal('window', {});
    setFocus(false);
    await notifyDesktop('Daily report', 'done');
    expect(core.invoke).not.toHaveBeenCalled();
  });

  it('announces each watched reply once', () => {
    watchForReply('chat-1');
    expect(takeReplyOutcome('chat-1')).toEqual({ outcome: 'ready', preview: '' });
    expect(takeReplyOutcome('chat-1')).toBeNull();
    expect(takeReplyOutcome('chat-2')).toBeNull();
  });

  it('ignores chunks from chats nobody is waiting on', () => {
    recordReplyChunk('chat-1', frame({ type: 'RUN_ERROR', message: 'boom' }));
    expect(takeReplyOutcome('chat-1')).toBeNull();
  });

  it('tells a failed turn from a finished one', () => {
    watchForReply('chat-1');
    recordReplyChunk('chat-1', frame({ type: 'RUN_ERROR', message: 'boom' }));
    expect(takeReplyOutcome('chat-1')).toEqual({ outcome: 'failed', preview: '' });
  });

  it('stays quiet about a turn the user stopped', () => {
    watchForReply('chat-1');
    recordReplyChunk('chat-1', frame({ type: 'RUN_ERROR', code: 'stream_stopped' }));
    expect(takeReplyOutcome('chat-1')).toEqual({ outcome: 'stopped', preview: '' });
  });

  it('reports a turn paused on an unanswered approval', () => {
    const request = (id: string) =>
      frame({ type: 'CUSTOM', name: 'tool_approval_request', value: { toolCallId: id } });
    watchForReply('chat-1');
    recordReplyChunk('chat-1', request('t1') + request('t2'));
    recordReplyChunk(
      'chat-1',
      frame({ type: 'CUSTOM', name: 'tool_approval_result', value: { toolCallId: 't1' } })
    );
    expect(takeReplyOutcome('chat-1')).toEqual({ outcome: 'approval', preview: '' });
  });

  it('previews the final assistant message without thinking or tool output', () => {
    watchForReply('preview-chat');
    recordReplyChunk(
      'preview-chat',
      frame({ type: 'TEXT_MESSAGE_START' }) +
        frame({ type: 'TEXT_MESSAGE_CONTENT', delta: 'Working on it' }) +
        frame({ type: 'THINKING_TEXT_MESSAGE_CONTENT', delta: 'Private reasoning' }) +
        frame({ type: 'TEXT_MESSAGE_START' }) +
        frame({ type: 'TEXT_MESSAGE_CONTENT', delta: 'Updated the report.\n' }) +
        frame({ type: 'TEXT_MESSAGE_CONTENT', delta: 'All checks passed.' })
    );
    expect(takeReplyOutcome('preview-chat')).toEqual({
      outcome: 'ready',
      preview: 'Updated the report. All checks passed.',
    });
  });

  it('announces the steered reply, not the run it replaced', () => {
    const text = (delta: string) =>
      frame({ type: 'TEXT_MESSAGE_START' }) + frame({ type: 'TEXT_MESSAGE_CONTENT', delta });
    watchForReply('chat-1');
    // The old run is still draining when the steer is sent.
    recordReplyChunk('chat-1', text('Old answer'), 'old');
    expect(takeReplyOutcome('chat-1', 'old')).toBeNull();
    bindReplyRun('chat-1', 'new');
    recordReplyChunk('chat-1', frame({ type: 'RUN_ERROR', code: 'stream_stopped' }), 'old');
    recordReplyChunk('chat-1', text('New answer'), 'new');
    expect(takeReplyOutcome('chat-1', 'old')).toBeNull();
    expect(takeReplyOutcome('chat-1', 'new')).toEqual({ outcome: 'ready', preview: 'New answer' });
  });

  it('forgets what the replaced run streamed before the new one started', () => {
    watchForReply('chat-1');
    recordReplyChunk('chat-1', frame({ type: 'RUN_ERROR', code: 'stream_stopped' }), 'old');
    bindReplyRun('chat-1', 'new');
    expect(takeReplyOutcome('chat-1', 'new')).toEqual({ outcome: 'ready', preview: '' });
  });

  it('keeps the first run a watch was bound to', () => {
    watchForReply('chat-1');
    bindReplyRun('chat-1', 'first');
    bindReplyRun('chat-1', 'second');
    expect(takeReplyOutcome('chat-1', 'second')).toBeNull();
    expect(takeReplyOutcome('chat-1', 'first')).not.toBeNull();
  });

  it('drops a watch whose turn never started', () => {
    watchForReply('chat-1');
    forgetReply('chat-1');
    expect(takeReplyOutcome('chat-1')).toBeNull();
  });

  it('flattens and shortens long bodies', () => {
    const body = truncateNotificationBody(`line one\n\n${'x'.repeat(300)}`);
    expect(body.startsWith('line one x')).toBe(true);
    expect(body).toHaveLength(200);
    expect(body.endsWith('…')).toBe(true);
  });

  it('strips inline citation markers from OS notification bodies and streamed previews', async () => {
    setFocus(false);
    await notifyDesktop(
      'Daily report \ue200cite\ue202t1_src_1\ue201',
      'Record is 40.3C \ue200cite\ue202t10_src_70\ue201, confirmed [[cite:t10_src_71]] and [t10_src_72].'
    );
    expect(core.invoke).toHaveBeenCalledWith('show_notification', {
      title: 'Daily report',
      body: 'Record is 40.3C, confirmed and.',
    });

    watchForReply('cite-chat');
    recordReplyChunk(
      'cite-chat',
      frame({ type: 'TEXT_MESSAGE_START' }) +
        frame({
          type: 'TEXT_MESSAGE_CONTENT',
          delta: 'Found the answer \ue200cite\ue202t10_src_70\ue201',
        }) +
        frame({
          type: 'TEXT_MESSAGE_CONTENT',
          delta: ' and verified cite:t10_src_71.\nNext \ue200cite\ue202t10_src_',
        })
    );
    expect(takeReplyOutcome('cite-chat')).toEqual({
      outcome: 'ready',
      preview: 'Found the answer and verified. Next',
    });
  });
});

it('uses Regent deliveries as a fallback preview and announces the turn only once', () => {
  watchForReply('focal-suzent');
  recordReplyChunk(
    'focal-suzent',
    frame({ type: 'TOOL_CALL_START', toolCallName: 'send_message', toolCallId: 'send' })
  );
  recordReplyChunk(
    'focal-suzent',
    frame({
      type: 'TOOL_CALL_RESULT',
      toolCallId: 'send',
      content: {
        success: true,
        metadata: { regent_messages: ['Hello', 'Two tests failed.'] },
      },
    })
  );
  recordReplyChunk('focal-suzent', frame({ type: 'TEXT_MESSAGE_START' }));
  expect(takeReplyOutcome('focal-suzent')).toEqual({
    outcome: 'ready',
    preview: 'Hello Two tests failed.',
  });
  expect(takeReplyOutcome('focal-suzent')).toBeNull();
});

describe('notification targets', () => {
  beforeEach(() => {
    core.invoke.mockClear();
    vi.stubGlobal('window', { __TAURI__: {} });
    setFocus(false);
  });

  afterEach(() => vi.unstubAllGlobals());

  it('hands the shell the page a click should open', async () => {
    await notifyDesktop('Report', 'done', { chatId: 'chat-1' });
    expect(core.invoke).toHaveBeenCalledWith('show_notification', {
      title: 'Report',
      body: 'done',
      target: { chatId: 'chat-1' },
    });
  });

  it('opens the chat a background notification came from, or the Mailbox thread/filter', () => {
    expect(backgroundNotificationTarget({ source: 'cron', chat_id: 'cron-3' })).toEqual({
      chatId: 'cron-3',
    });
    expect(backgroundNotificationTarget({ source: 'mailbox' })).toEqual({
      view: 'mailbox',
      filter: 'notifications',
    });
    expect(backgroundNotificationTarget({ source: 'mailbox', mailbox_item_id: 42 })).toEqual({
      view: 'mailbox',
      filter: 'notifications',
      mailboxItemId: 42,
    });
    expect(backgroundNotificationTarget({ source: 'goal', chat_id: null })).toBeUndefined();
  });

  it('picks a sensible target for coalesced background notifications', () => {
    expect(
      batchNotificationTarget([
        { source: 'cron', chat_id: 'cron-1' },
        { source: 'cron', chat_id: 'cron-1' },
      ])
    ).toEqual({ chatId: 'cron-1' });
    expect(
      batchNotificationTarget([
        { source: 'mailbox', mailbox_item_id: 10 },
        { source: 'mailbox', mailbox_item_id: 11 },
      ])
    ).toEqual({ view: 'mailbox', filter: 'notifications' });
    expect(
      batchNotificationTarget([
        { source: 'cron', chat_id: 'cron-1' },
        { source: 'mailbox', mailbox_item_id: 10 },
      ])
    ).toEqual({ view: 'mailbox', filter: 'notifications' });
  });

  it('reads only targets it knows from a click', () => {
    expect(parseNotificationTarget({ chatId: 'chat-1' })).toEqual({ chatId: 'chat-1' });
    expect(parseNotificationTarget({ view: 'mailbox' })).toEqual({ view: 'mailbox' });
    expect(
      parseNotificationTarget({ view: 'mailbox', filter: 'notifications', mailboxItemId: 42 })
    ).toEqual({ view: 'mailbox', filter: 'notifications', mailboxItemId: 42 });
    expect(
      parseNotificationTarget({ view: 'mailbox', filter: 'bogus', mailboxItemId: -5 })
    ).toEqual({ view: 'mailbox' });
    expect(parseNotificationTarget({ view: 'settings' })).toBeNull();
    expect(parseNotificationTarget({ chatId: '' })).toBeNull();
    expect(parseNotificationTarget('chat-1')).toBeNull();
  });

  it('passes id and action buttons on Electron and keeps Tauri payloads minimal', async () => {
    const electronInvoke = vi.fn(async () => undefined);
    vi.stubGlobal('window', { suzentDesktop: { invoke: electronInvoke } });
    await notifyDesktop(
      'Suzent · Dev',
      'run_command: git status',
      { chatId: 'chat-1' },
      {
        id: 'approval:chat-1:req-1',
        actions: [
          { id: 'allow', label: 'Allow' },
          { id: 'deny', label: 'Deny' },
        ],
      }
    );
    expect(electronInvoke).toHaveBeenCalledWith('show_notification', {
      title: 'Suzent · Dev',
      body: 'run_command: git status',
      target: { chatId: 'chat-1' },
      id: 'approval:chat-1:req-1',
      actions: [
        { id: 'allow', label: 'Allow' },
        { id: 'deny', label: 'Deny' },
      ],
    });

    await dismissDesktopNotification('approval:chat-1:req-1');
    expect(electronInvoke).toHaveBeenCalledWith('dismiss_notification', {
      id: 'approval:chat-1:req-1',
    });

    vi.stubGlobal('window', { __TAURI__: {} });
    core.invoke.mockClear();
    await notifyDesktop(
      'Suzent · Dev',
      'run_command: git status',
      { chatId: 'chat-1' },
      { id: 'approval:chat-1:req-1', actions: [{ id: 'allow', label: 'Allow' }] }
    );
    expect(core.invoke).toHaveBeenCalledWith('show_notification', {
      title: 'Suzent · Dev',
      body: 'run_command: git status',
      target: { chatId: 'chat-1' },
    });
    await dismissDesktopNotification('approval:chat-1:req-1');
    expect(core.invoke).toHaveBeenCalledTimes(1);
  });

  it('parses notification-action payloads strictly', () => {
    expect(
      parseNotificationAction({
        notificationId: 'approval:c1:r1',
        actionId: 'allow',
        target: { chatId: 'c1' },
      })
    ).toEqual({
      notificationId: 'approval:c1:r1',
      actionId: 'allow',
      target: { chatId: 'c1' },
    });
    expect(parseNotificationAction({ notificationId: '', actionId: 'allow' })).toBeNull();
    expect(parseNotificationAction(null)).toBeNull();
  });

  it('captures structured approval details and formats clear command summaries', () => {
    watchForReply('chat-9');
    recordReplyChunk(
      'chat-9',
      frame({
        type: 'CUSTOM',
        name: 'tool_approval_request',
        value: {
          approvalId: 'req-1',
          toolCallId: 'tc-1',
          toolName: 'RunCommandTool',
          args: { content: '# comment\nnpm run build\necho done', description: 'Run build' },
          decision: { risk: 'high', reason: 'Executes shell command' },
        },
      })
    );
    const result = takeReplyResult('chat-9');
    expect(result?.outcome).toBe('approval');
    expect(result?.approvals).toEqual([
      {
        approvalId: 'req-1',
        toolCallId: 'tc-1',
        toolName: 'RunCommandTool',
        args: { content: '# comment\nnpm run build\necho done', description: 'Run build' },
        risk: 'high',
        reason: 'Executes shell command',
      },
    ]);

    const t = (key: string, params?: Record<string, string>) => {
      if (key === 'backgroundNotifications.highRiskPrefix') return '[High risk] ';
      if (key === 'backgroundNotifications.multipleApprovals') {
        return `${params?.count} tools need approval: ${params?.summary}`;
      }
      return key;
    };

    expect(formatApprovalNotificationBody(result!.approvals, t)).toBe(
      '[High risk] run_command: npm run build …'
    );
    expect(
      summarizeApprovalTool('browser_action', {
        command: 'run_js',
        site: 'https://example.com/dashboard',
        arguments: ['document.title'],
      })
    ).toBe('browser_action (run_js @ example.com): document.title');
    expect(
      formatApprovalNotificationBody(
        [
          { toolName: 'run_command', args: { content: 'git add .' } },
          { toolName: 'write_file', args: { file_path: 'README.md' } },
        ],
        t
      )
    ).toBe('2 tools need approval: run_command: git add .; write_file: README.md');
    expect(
      buildToolApprovalNotificationId('chat-9', [
        { approvalId: 'b', toolCallId: '2' },
        { approvalId: 'a', toolCallId: '1' },
      ])
    ).toBe('approval:chat-9:a,b');
  });

  it('extracts and summarizes ACP permission requests and prefers allow_once', () => {
    const raw =
      frame({
        type: 'CUSTOM',
        name: 'acp.permission_request',
        value: {
          requestId: 'acp-req-1',
          chatId: 'chat-acp',
          sessionId: 'sess-1',
          toolCall: {
            title: 'Run shell command',
            kind: 'execute',
            rawInput: { command: 'pytest -q' },
          },
          options: [
            { optionId: 'opt-always', name: 'Allow always', kind: 'allow_always' },
            { optionId: 'opt-once', name: 'Allow once', kind: 'allow_once' },
            { optionId: 'opt-deny', name: 'Deny', kind: 'reject_once' },
          ],
        },
      }) +
      frame({
        type: 'CUSTOM',
        name: 'acp.permission_request',
        value: {
          requestId: 'acp-req-1',
          chatId: 'chat-acp',
          sessionId: 'sess-1',
          toolCall: { title: 'Run shell command' },
          options: [],
          resolved: 'approved',
        },
      });
    const events = extractAcpPermissionsFromChunk(raw);
    expect(events).toHaveLength(2);
    expect(events[0].resolved).toBe(false);
    expect(events[1].resolved).toBe(true);
    expect(summarizeAcpPermission(events[0].request)).toBe('Run shell command: pytest -q');
    expect(selectAcpAllowOnceOptionId(events[0].request)).toBe('opt-once');
    expect(
      selectAcpAllowOnceOptionId({
        ...events[0].request,
        options: [
          { optionId: 'opt-always', name: 'Allow always', kind: 'allow_always' },
          { optionId: 'opt-deny', name: 'Deny', kind: 'reject_once' },
        ],
      })
    ).toBeUndefined();
    expect(buildAcpApprovalNotificationId('acp-req-1')).toBe('acp-approval:acp-req-1');
  });
});
