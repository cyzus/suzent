import type { CircleActivity, CircleMessage } from './circlesApi';

/** Adds messages not seen yet, oldest first; the stream and catch-up fetches overlap. */
export function mergeCircleMessages(
  list: CircleMessage[],
  incoming: CircleMessage[]
): CircleMessage[] {
  const seen = new Set(list.map((m) => m.id));
  const added = incoming.filter((m) => !seen.has(m.id));
  if (added.length === 0) return list;
  return [...list, ...added].sort((a, b) => a.ts - b.ts);
}

/** Circles PR1 shows the main chat only; side channels stay in enoxian's own window. */
export const inMainChannel = (m: CircleMessage): boolean => !m.channel;

/** Messages from someone else, newer than what this person last saw. */
export function countUnread(
  messages: CircleMessage[],
  selfName: string | undefined,
  lastRead: number
): number {
  return messages.filter(
    (m) =>
      m.ts > lastRead && m.author !== 'system' && !(m.author === 'human' && m.agent_id === selfName)
  ).length;
}

/** Puts one activity in place of the earlier one with its id, then drops what has expired. */
export function mergeCircleActivity(
  list: CircleActivity[],
  incoming: CircleActivity[],
  now: number
): CircleActivity[] {
  const byId = new Map(list.map((a) => [a.activity_id, a]));
  for (const activity of incoming) {
    const known = byId.get(activity.activity_id);
    if (!known || known.updated_at <= activity.updated_at) byId.set(activity.activity_id, activity);
  }
  return [...byId.values()].filter((a) => a.expires_at > now);
}

/** What the chat should say is happening: agents at work, people typing, declined mentions. */
export function visibleActivity(
  list: CircleActivity[],
  selfName: string | null | undefined,
  now: number
): CircleActivity[] {
  return list
    .filter((a) => a.expires_at > now && !a.channel && a.kind !== 'seen')
    .filter((a) => !(a.kind === 'typing' && a.actor_id === selfName))
    .sort((a, b) => (a.kind === 'working' ? 0 : 1) - (b.kind === 'working' ? 0 : 1));
}
