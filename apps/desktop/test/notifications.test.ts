import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { test } from 'node:test';
import type { ActivationArguments, NotificationConstructorOptions } from 'electron';

import {
  NotificationCenter,
  normalizeNotificationTag,
  parseNotificationActions,
  parseNotificationTarget,
  parseWindowsActivationTag,
  type NativeNotificationLike,
  type NotificationActionPayload,
  type NotificationTarget,
} from '../src/notifications';

class FakeNotification extends EventEmitter implements NativeNotificationLike {
  shown = 0;
  closed = 0;
  constructor(public readonly options: NotificationConstructorOptions) {
    super();
  }
  show(): void {
    this.shown += 1;
  }
  close(): void {
    this.closed += 1;
  }
}

test('parseNotificationActions validates, trims, deduplicates, and caps actions', () => {
  assert.deepEqual(parseNotificationActions(null), []);
  assert.deepEqual(
    parseNotificationActions([
      { id: ' allow ', label: ' Allow ' },
      { id: 'allow', label: 'Duplicate' },
      { id: '', label: 'Missing id' },
      { id: 'empty-label', label: '   ' },
      { id: 'deny', label: 'Deny' },
      { id: 'a3', label: '3' },
      { id: 'a4', label: '4' },
      { id: 'a5', label: '5' },
    ]),
    [
      { id: 'allow', label: 'Allow' },
      { id: 'deny', label: 'Deny' },
      { id: 'a3', label: '3' },
      { id: 'a4', label: '4' },
    ]
  );
});

test('normalizeNotificationTag obeys Windows 64-char limit deterministically', () => {
  assert.equal(normalizeNotificationTag('approval:chat-1:tc-1'), 'approval:chat-1:tc-1');
  const longId = `approval:${'x'.repeat(100)}`;
  const tag1 = normalizeNotificationTag(longId);
  const tag2 = normalizeNotificationTag(longId);
  assert.equal(tag1, tag2);
  assert.ok(tag1.length <= 64);
  const unicodeTag = normalizeNotificationTag('审批:测试');
  assert.ok(unicodeTag.length <= 64);
  assert.match(unicodeTag, /^n_[0-9a-f]{32}$/);
});

test('parseWindowsActivationTag extracts tag from Electron WinRT args', () => {
  assert.equal(parseWindowsActivationTag('type=action&action=0&tag=approval:1'), 'approval:1');
  assert.equal(parseWindowsActivationTag('type=click'), null);
  assert.equal(parseWindowsActivationTag(''), null);
});

test('parseNotificationTarget preserves chat and mailbox targets', () => {
  assert.deepEqual(parseNotificationTarget({ chatId: 'chat-42' }), { chatId: 'chat-42' });
  assert.deepEqual(
    parseNotificationTarget({ view: 'mailbox', mailboxItemId: 7, filter: 'notifications' }),
    { view: 'mailbox', mailboxItemId: 7, filter: 'notifications' }
  );
  assert.equal(parseNotificationTarget({}), null);
});

test('action click dispatches onAction without calling onClick or stealing focus', () => {
  const created: FakeNotification[] = [];
  const clicks: Array<NotificationTarget | null> = [];
  const actions: NotificationActionPayload[] = [];

  const center = new NotificationCenter({
    iconPath: '/icons/128x128.png',
    isSupported: () => true,
    createNotification: (opts) => {
      const n = new FakeNotification(opts);
      created.push(n);
      return n;
    },
    onClick: (target) => clicks.push(target),
    onAction: (payload) => actions.push(payload),
  });

  center.show({
    id: 'approval:chat-1:req-1',
    title: 'Suzent · Build',
    body: 'run_command: npm test',
    target: { chatId: 'chat-1' },
    actions: [
      { id: 'allow', label: 'Allow' },
      { id: 'deny', label: 'Deny' },
    ],
  });

  assert.equal(created.length, 1);
  assert.equal(created[0].shown, 1);
  assert.deepEqual(created[0].options.actions, [
    { type: 'button', text: 'Allow' },
    { type: 'button', text: 'Deny' },
  ]);

  created[0].emit('action', { actionIndex: 0, selectionIndex: -1 });
  assert.equal(clicks.length, 0);
  assert.deepEqual(actions, [
    {
      notificationId: 'approval:chat-1:req-1',
      actionId: 'allow',
      target: { chatId: 'chat-1' },
    },
  ]);
  assert.equal(center.activeCount, 0);
});

test('Windows timedOut retains actionable notifications for Action Center clicks and dismiss()', () => {
  const created: FakeNotification[] = [];
  const actions: NotificationActionPayload[] = [];
  let winActivation: ((details: ActivationArguments) => void) | null = null;

  const center = new NotificationCenter({
    iconPath: '/icons/128x128.png',
    isSupported: () => true,
    createNotification: (opts) => {
      const n = new FakeNotification(opts);
      created.push(n);
      return n;
    },
    registerWindowsActivation: (cb) => {
      winActivation = cb;
    },
    onClick: () => {},
    onAction: (payload) => actions.push(payload),
  });

  center.show({
    id: 'approval:chat-2:req-2',
    title: 'Suzent · Deploy',
    body: 'run_command: git push',
    target: { chatId: 'chat-2' },
    actions: [
      { id: 'allow', label: 'Allow' },
      { id: 'deny', label: 'Deny' },
    ],
  });

  // Toast moves to Action Center after timeout — must stay tracked.
  created[0].emit('close', { reason: 'timedOut' });
  assert.equal(center.activeCount, 1);

  // Simulate both Windows handleActivation and instance action firing; must dedupe.
  const tag = created[0].options.id!;
  winActivation!({
    type: 'action',
    actionIndex: 1,
    arguments: `type=action&action=1&tag=${tag}`,
  });
  created[0].emit('action', { actionIndex: 1, selectionIndex: -1 });

  assert.deepEqual(actions, [
    {
      notificationId: 'approval:chat-2:req-2',
      actionId: 'deny',
      target: { chatId: 'chat-2' },
    },
  ]);
  assert.equal(center.activeCount, 0);

  // Show another and dismiss programmatically after timedOut.
  center.show({
    id: 'approval:chat-2:req-3',
    title: 'Suzent · Deploy',
    body: 'edit_file: main.ts',
    target: { chatId: 'chat-2' },
    actions: [
      { id: 'allow', label: 'Allow' },
      { id: 'deny', label: 'Deny' },
    ],
  });
  created[1].emit('close', { reason: 'timedOut' });
  assert.equal(center.dismiss('approval:chat-2:req-3'), true);
  assert.equal(created[1].closed, 1);
  assert.equal(center.activeCount, 0);
});

test('timedOut notifications without actions preserve Action Center body-click routing', () => {
  const created: FakeNotification[] = [];
  const clicks: Array<NotificationTarget | null> = [];

  const center = new NotificationCenter({
    iconPath: '/icons/128x128.png',
    isSupported: () => true,
    createNotification: (opts) => {
      const n = new FakeNotification(opts);
      created.push(n);
      return n;
    },
    onClick: (target) => clicks.push(target),
    onAction: () => {},
  });

  center.show({
    title: 'Suzent',
    body: 'Reply completed',
    target: { chatId: 'chat-3' },
  });
  created[0].emit('close', { reason: 'timedOut' });
  assert.equal(center.activeCount, 1);

  created[0].emit('click');
  assert.deepEqual(clicks, [{ chatId: 'chat-3' }]);
  assert.equal(center.activeCount, 0);

  center.show({
    title: 'Suzent',
    body: 'Reply completed 2',
    target: { chatId: 'chat-4' },
  });
  created[1].emit('close', { reason: 'userCanceled' });
  assert.equal(center.activeCount, 0);
});

test('delayed close or failed from a replaced notification does not drop the replacement', () => {
  const created: FakeNotification[] = [];
  const actions: NotificationActionPayload[] = [];

  const center = new NotificationCenter({
    iconPath: '/icons/128x128.png',
    isSupported: () => true,
    createNotification: (opts) => {
      const n = new FakeNotification(opts);
      created.push(n);
      return n;
    },
    onClick: () => {},
    onAction: (payload) => actions.push(payload),
  });

  const payload = {
    id: 'approval:chat-5:req-5',
    title: 'Suzent · Build',
    body: 'run_command: npm test',
    target: { chatId: 'chat-5' },
    actions: [
      { id: 'allow', label: 'Allow' },
      { id: 'deny', label: 'Deny' },
    ],
  };

  center.show(payload);
  center.show(payload);
  assert.equal(created.length, 2);
  assert.equal(created[0].closed, 1);

  // Delayed close/failed events from the superseded first instance must be ignored.
  created[0].emit('close', { reason: 'applicationHidden' });
  created[0].emit('failed');
  assert.equal(center.activeCount, 1);

  created[1].emit('action', { actionIndex: 0, selectionIndex: -1 });
  assert.deepEqual(actions, [
    {
      notificationId: 'approval:chat-5:req-5',
      actionId: 'allow',
      target: { chatId: 'chat-5' },
    },
  ]);
  assert.equal(center.activeCount, 0);
});
