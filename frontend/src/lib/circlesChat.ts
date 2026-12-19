import type { CircleMessage } from './circlesApi';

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
