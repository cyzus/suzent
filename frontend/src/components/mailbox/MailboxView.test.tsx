import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { en } from '../../i18n/messages/en';
import { zhCN } from '../../i18n/messages/zh-CN';
import type { MailboxItem } from '../../lib/api';
import { categoryQueryParams, mergeMailboxItems } from '../../lib/mailboxThreads';
import { MailboxView, StatusPill } from './MailboxView';

vi.mock('../../i18n', () => ({
  useI18n: () => ({
    locale: 'zh-CN',
    t: (key: string) => key,
  }),
}));

describe('MailboxView notification helpers & deep-link defaults', () => {
  it('maps each inbox filter to the matching backend query parameters', () => {
    expect(categoryQueryParams('all')).toEqual({});
    expect(categoryQueryParams('notifications')).toEqual({ route_status: 'notified' });
    expect(categoryQueryParams('external')).toEqual({ exclude_source_kind: 'agent_inbox' });
    expect(categoryQueryParams('agent')).toEqual({ source_kind: 'agent_inbox' });
    expect(categoryQueryParams('unrouted')).toEqual({ route_status: 'unrouted' });
  });

  it('has a label for every inbox filter in each language', () => {
    const filters = ['agent', 'all', 'external', 'notifications', 'unrouted'];
    expect(Object.keys(en.mailboxView.filter).sort()).toEqual(filters);
    expect(Object.keys(zhCN.mailboxView.filter).sort()).toEqual(filters);
  });

  it('merges pages and updated items newest-first without duplicates', () => {
    const older = { id: 1, summary: 'old', route_status: 'notified', read_at: null } as MailboxItem;
    const newer = { id: 3, summary: 'new', route_status: 'routed', read_at: null } as MailboxItem;
    const updatedOlder = {
      id: 1,
      summary: 'old',
      route_status: 'notified',
      read_at: '2026-11-30T10:00:00',
    } as MailboxItem;

    const merged = mergeMailboxItems([older, newer], [updatedOlder]);
    expect(merged.map((i) => i.id)).toEqual([3, 1]);
    expect(merged[1].read_at).toBe('2026-11-30T10:00:00');
  });

  it('opens directly on the Notifications filter when focused from a notification click', () => {
    const html = renderToStaticMarkup(
      <MailboxView
        focusRequest={{ seq: 1, filter: 'notifications', itemId: 42 }}
        onOpenChat={() => {}}
      />
    );
    expect(html).toContain('aria-pressed="true"');
    expect(html).toContain('mailboxView.filter.notifications');
  });

  it('renders unified monochrome notified pills with a trailing ink unread dot', () => {
    const unreadHtml = renderToStaticMarkup(
      <StatusPill
        status="notified"
        isUnrouted={false}
        targetLabel="Regent"
        unread
        unreadLabel="Unread"
      />
    );
    expect(unreadHtml).not.toContain('sky-');
    expect(unreadHtml).not.toContain('bg-brutal-yellow');
    expect(unreadHtml).not.toContain('border-brutal-black');
    expect(unreadHtml).toContain('bg-neutral-100');
    expect(unreadHtml).toContain('aria-label="Unread"');
    expect(unreadHtml).toContain('bg-neutral-900');
    expect(unreadHtml).toContain('ml-auto');

    const readHtml = renderToStaticMarkup(
      <StatusPill status="notified" isUnrouted={false} targetLabel="Regent" unread={false} />
    );
    expect(readHtml).not.toContain('sky-');
    expect(readHtml).not.toContain('bg-neutral-900');
    expect(readHtml).toContain('border-neutral-300');

    const regentHtml = renderToStaticMarkup(
      <StatusPill status="routed" isUnrouted={false} targetLabel="Regent" onOpen={() => {}} />
    );
    expect(regentHtml).not.toContain('bg-brutal-yellow');
    expect(regentHtml).toContain('bg-neutral-900');
  });
});
