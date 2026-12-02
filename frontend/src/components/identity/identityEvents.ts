const EVENT = 'suzent:identity-changed';

/** Tells other views (the settings sidebar, the devices page) to reload. */
export function notifyIdentityChanged(): void {
  window.dispatchEvent(new Event(EVENT));
}

export function onIdentityChanged(listener: () => void): () => void {
  window.addEventListener(EVENT, listener);
  return () => window.removeEventListener(EVENT, listener);
}

/** OS check first; an in-app confirmation where the system has none. */
export async function confirmSensitive(
  verify: (reason: string) => Promise<'verified' | 'denied' | 'unavailable'>,
  reason: string,
  fallback: string
): Promise<boolean> {
  const result = await verify(reason);
  if (result === 'verified') return true;
  if (result === 'denied') return false;
  return window.confirm(fallback);
}
