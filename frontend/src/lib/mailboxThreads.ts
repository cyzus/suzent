import type { MailboxItem } from './api';

export type InboxCategory = 'all' | 'notifications' | 'external' | 'agent' | 'unrouted';

export function categoryQueryParams(category: InboxCategory): {
  route_status?: string;
  source_kind?: string;
  exclude_source_kind?: string;
} {
  switch (category) {
    case 'notifications':
      return { route_status: 'notified' };
    case 'external':
      return { exclude_source_kind: 'agent_inbox' };
    case 'agent':
      return { source_kind: 'agent_inbox' };
    case 'unrouted':
      return { route_status: 'unrouted' };
    case 'all':
    default:
      return {};
  }
}

export function mergeMailboxItems(existing: MailboxItem[], incoming: MailboxItem[]): MailboxItem[] {
  const byId = new Map<number, MailboxItem>();
  for (const item of existing) byId.set(item.id, item);
  for (const item of incoming) byId.set(item.id, item);
  return Array.from(byId.values()).sort((a, b) => b.id - a.id);
}

/** Thread identity belongs to the backend; old servers remain ungrouped. */
export function groupMailboxItems(items: MailboxItem[]): Map<string, MailboxItem[]> {
  const groups = new Map<string, MailboxItem[]>();
  const seen = new Set<number>();
  for (const item of [...items].sort((a, b) => b.id - a.id)) {
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    const key = item.presentation?.threadKey || `item:${item.id}`;
    const group = groups.get(key);
    if (group) group.push(item);
    else groups.set(key, [item]);
  }
  return groups;
}
