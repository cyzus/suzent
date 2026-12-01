import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { MailboxItem } from '../../lib/api';
import { categoryQueryParams, mergeMailboxItems } from '../../lib/mailboxThreads';
import { MailboxView } from './MailboxView';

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
});
