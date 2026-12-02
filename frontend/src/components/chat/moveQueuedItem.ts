/**
 * Move the item with `id` to slot `insertAt`, an index into the list before
 * the move (0 puts it first, `items.length` puts it last).
 */
export function moveQueuedItem<T extends { id: string }>(
  items: T[],
  id: string,
  insertAt: number
): T[] {
  const from = items.findIndex((item) => item.id === id);
  if (from < 0) return items;
  const to = Math.max(0, Math.min(insertAt, items.length)) - (insertAt > from ? 1 : 0);
  if (to === from) return items;
  const next = items.filter((item) => item.id !== id);
  next.splice(to, 0, items[from]);
  return next;
}
