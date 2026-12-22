import type { ChatSource, ChatSummary } from '../types/api';

type Translate = (key: string, params?: Record<string, string | number>) => string;

export interface ChatSourceGroup<T> {
  key: string;
  /** Null for chats the user moved into External themselves. */
  source: ChatSource | null;
  items: T[];
}

export function chatSourceKey(source: ChatSource): string {
  return `${source.kind}:${source.group_id || source.group}`;
}

/**
 * Splits External's chats into one group per source, keeping each group's
 * items in the order given and ordering groups by their first item, so the
 * most recently active source comes first when the items arrive newest first.
 */
export function groupBySource<T>(
  items: readonly T[],
  chatOf: (item: T) => ChatSummary
): ChatSourceGroup<T>[] {
  const groups = new Map<string, ChatSourceGroup<T>>();
  for (const item of items) {
    const source = chatOf(item).source ?? null;
    const key = source ? chatSourceKey(source) : 'other';
    const group = groups.get(key);
    if (group) group.items.push(item);
    else groups.set(key, { key, source, items: [item] });
  }
  return [...groups.values()];
}

const capitalize = (value: string): string => value.replace(/^\w/, (c) => c.toUpperCase());

/** The group's name, such as the circle's or the chat app's. */
export function chatSourceName(source: ChatSource | null, t: Translate): string {
  switch (source?.kind) {
    case 'circle':
    case 'editor':
      return source.group;
    case 'chat_app':
      return capitalize(source.group);
    case 'suzent':
      return t('chatList.sources.suzent');
    case 'a2a':
      return 'A2A';
    default:
      return t('chatList.sources.other');
  }
}

/** What kind of source it is, shown after the name where the name alone is unclear. */
export function chatSourceKindLabel(source: ChatSource | null, t: Translate): string | null {
  switch (source?.kind) {
    case 'circle':
      return t('chatList.sources.circle');
    case 'editor':
      return source.group === 'ACP' ? null : t('chatList.sources.editor');
    default:
      return null;
  }
}
