import { useEffect, useRef } from 'react';
import { getApiBase } from '../lib/api';

/** The view id the backend uses for the Mailbox (core/presence.py). */
export const MAILBOX_VIEW = 'mailbox';
/** At most one report a minute. */
export const PRESENCE_REPORT_EVERY_MS = 60_000;
/** Input this recent means someone is at the window. */
export const PRESENCE_INPUT_WINDOW_MS = 60_000;

/** Whether to tell the backend the user is here, and on which chat. */
export function shouldReportPresence(
  now: number,
  lastInputAt: number,
  lastSentAt: number,
  visible: boolean,
  chatChanged: boolean
): boolean {
  if (!visible || now - lastInputAt > PRESENCE_INPUT_WINDOW_MS) return false;
  return chatChanged || now - lastSentAt >= PRESENCE_REPORT_EVERY_MS;
}

/**
 * Report which chat, or the Mailbox, the user has on screen while they use this
 * window, so the backend skips notifications about what they are looking at.
 */
export function usePresence(viewInScreen: string | null): void {
  const lastInputAt = useRef(0);
  const lastSentAt = useRef(0);
  const sentChat = useRef<string | null>(null);
  const chatRef = useRef(viewInScreen);
  chatRef.current = viewInScreen;

  useEffect(() => {
    const report = (): void => {
      const now = Date.now();
      const visible = document.visibilityState === 'visible' && document.hasFocus();
      const chatChanged = sentChat.current !== chatRef.current;
      if (
        !shouldReportPresence(now, lastInputAt.current, lastSentAt.current, visible, chatChanged)
      ) {
        return;
      }
      lastSentAt.current = now;
      sentChat.current = chatRef.current;
      void fetch(`${getApiBase()}/presence`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ chatId: chatRef.current }),
      }).catch(() => undefined);
    };
    const onInput = (): void => {
      lastInputAt.current = Date.now();
      report();
    };
    // Leaving the window must end "on screen" at once; otherwise the last
    // report keeps phone and desktop alerts quiet for a couple of minutes.
    const onLeave = (): void => {
      if (document.visibilityState === 'visible' && document.hasFocus()) return;
      if (sentChat.current === null) return;
      sentChat.current = null;
      lastSentAt.current = Date.now();
      void fetch(`${getApiBase()}/presence`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ chatId: null }),
        keepalive: true,
      }).catch(() => undefined);
    };
    const onVisibility = (): void => {
      if (document.visibilityState === 'visible') onInput();
      else onLeave();
    };
    const events = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'focus'] as const;
    events.forEach((name) => window.addEventListener(name, onInput, { passive: true }));
    window.addEventListener('blur', onLeave);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      events.forEach((name) => window.removeEventListener(name, onInput));
      window.removeEventListener('blur', onLeave);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, []);

  useEffect(() => {
    if (Date.now() - lastInputAt.current > PRESENCE_INPUT_WINDOW_MS) return;
    if (sentChat.current === viewInScreen) return;
    lastSentAt.current = Date.now();
    sentChat.current = viewInScreen;
    void fetch(`${getApiBase()}/presence`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ chatId: viewInScreen }),
    }).catch(() => undefined);
  }, [viewInScreen]);
}
