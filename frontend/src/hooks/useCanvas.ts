/**
 * useCanvas — canvas surface state for A2UI with localStorage persistence.
 *
 * Surfaces are keyed by id; calling setSurface with an existing id is an upsert.
 * State is persisted per chatId so reloading the page restores the canvas.
 * When chatId changes the in-memory state is replaced from localStorage.
 */

import { useState, useCallback, useEffect, useRef } from 'react';
import { isQuestionSurface } from '../lib/questionAnswer';
import type { A2UISurface } from '../types/a2ui';

const storageKey = (chatId: string) => `a2ui_surfaces:${chatId}`;

function loadFromStorage(chatId: string): A2UISurface[] {
  if (!chatId) return [];
  try {
    const raw = localStorage.getItem(storageKey(chatId));
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    // Purge legacy ask_question surfaces that should never live in the Canvas sidebar.
    const filtered = parsed.filter((item): item is A2UISurface => !isQuestionSurface(item));
    if (filtered.length !== parsed.length) {
      if (filtered.length > 0) saveToStorage(chatId, filtered);
      else localStorage.removeItem(storageKey(chatId));
    }
    return filtered;
  } catch {
    return [];
  }
}

function saveToStorage(chatId: string, surfaces: A2UISurface[]): void {
  if (!chatId) return;
  try {
    localStorage.setItem(storageKey(chatId), JSON.stringify(surfaces));
  } catch {
    // Ignore quota errors
  }
}

export interface CanvasState {
  /** Ordered list of surfaces (insertion order preserved) */
  surfaces: A2UISurface[];
  /** Currently focused surface id */
  activeSurfaceId: string | null;
  /** True when at least one surface exists */
  hasSurfaces: boolean;
  /** The chat id the current surfaces belong to. Lets consumers distinguish
   *  "surfaces for the chat I'm viewing" from stale surfaces during a switch. */
  surfacesChatId: string | null;
  /** Upsert a surface. Auto-activates if it's the first one. */
  setSurface: (surface: A2UISurface, targetChatId?: string | null) => void;
  /** Focus a specific surface by id */
  setActiveSurface: (id: string) => void;
  /** Clear all surfaces and remove from localStorage */
  clearSurfaces: () => void;
  /** IDs of surfaces that are deferred (ask_question) — interactions go to /answer */
  deferredIds: Set<string>;
  /** Register a surface id as deferred (called for inline surfaces) */
  markDeferred: (id: string) => void;
}

export function useCanvas(chatId: string | null): CanvasState {
  // Initialize from localStorage for the current chat
  const [surfaces, setSurfaces] = useState<A2UISurface[]>(() =>
    chatId ? loadFromStorage(chatId) : []
  );
  const [activeSurfaceId, setActiveSurfaceId] = useState<string | null>(() => {
    const initial = chatId ? loadFromStorage(chatId) : [];
    return initial.length > 0 ? initial[0].id : null;
  });
  const [deferredIds, setDeferredIds] = useState<Set<string>>(new Set());
  // Which chat the surfaces state currently reflects. Updated in lockstep with
  // setSurfaces so consumers never see new surfaces attributed to the wrong chat.
  const [surfacesChatId, setSurfacesChatId] = useState<string | null>(chatId);

  // Track previous chatId to detect chat switches
  const prevChatIdRef = useRef<string | null>(chatId);

  // When chatId changes, reload surfaces from localStorage
  useEffect(() => {
    if (prevChatIdRef.current === chatId) return;
    prevChatIdRef.current = chatId;

    const loaded = chatId ? loadFromStorage(chatId) : [];
    setSurfaces(loaded);
    setActiveSurfaceId(loaded.length > 0 ? loaded[0].id : null);
    setSurfacesChatId(chatId);
  }, [chatId]);

  const setSurface = useCallback(
    (surface: A2UISurface, targetChatId?: string | null) => {
      if (surface.deferred) {
        setDeferredIds((prev) => new Set([...prev, surface.id]));
      }
      // Question prompts (ask_question) live inline in the transcript, never in the Canvas sidebar.
      if (isQuestionSurface(surface)) return;

      const effectiveChatId = targetChatId ?? chatId;
      setSurfaces((prev) => {
        const base = surfacesChatId === effectiveChatId ? prev : [];
        const idx = base.findIndex((s) => s.id === surface.id);
        const next = idx >= 0 ? base.map((s, i) => (i === idx ? surface : s)) : [...base, surface];
        if (effectiveChatId) saveToStorage(effectiveChatId, next);
        return next;
      });
      setSurfacesChatId(effectiveChatId ?? null);
      setActiveSurfaceId((prev) =>
        surfacesChatId === effectiveChatId ? (prev ?? surface.id) : surface.id
      );
    },
    [chatId, surfacesChatId]
  );

  const markDeferred = useCallback((id: string) => {
    setDeferredIds((prev) => new Set([...prev, id]));
  }, []);

  const setActiveSurface = useCallback((id: string) => {
    setActiveSurfaceId(id);
  }, []);

  const clearSurfaces = useCallback(() => {
    setSurfaces([]);
    setActiveSurfaceId(null);
    if (chatId) {
      try {
        localStorage.removeItem(storageKey(chatId));
      } catch {
        /* ignore */
      }
    }
  }, [chatId]);

  return {
    surfaces,
    activeSurfaceId,
    hasSurfaces: surfaces.length > 0,
    surfacesChatId,
    setSurface,
    setActiveSurface,
    clearSurfaces,
    deferredIds,
    markDeferred,
  };
}
