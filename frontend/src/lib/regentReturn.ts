import { useSyncExternalStore } from 'react';
import { FOCAL_CHAT_ID } from './focalAgent';

// The chat last opened from Regent's board, so its header can offer the way
// back. Module state because the board and the header sit in separate trees.
let openedFromRegent: string | null = null;
const listeners = new Set<() => void>();

function set(chatId: string | null): void {
  if (openedFromRegent === chatId) return;
  openedFromRegent = chatId;
  listeners.forEach((listener) => listener());
}

export function markOpenedFromRegent(chatId: string): void {
  set(chatId);
}

/** Take back a mark whose chat failed to open. */
export function unmarkOpenedFromRegent(chatId: string): void {
  if (openedFromRegent === chatId) set(null);
}

/** Forget the way back once the user has moved on to some other chat. */
export function forgetRegentReturnUnless(chatId: string | null): void {
  if (openedFromRegent && openedFromRegent !== chatId) set(null);
}

// While Regent is on screen, it opens chats in its side panel. Module state so
// the chat list, which sits outside the chat window, can reach it too.
let besideRegent: ((chatId: string) => void) | null = null;

export function setRegentSidePanelOpener(open: ((chatId: string) => void) | null): void {
  besideRegent = open;
}

/** Opens the chat beside Regent when Regent is on screen; false when it is not. */
export function openBesideRegent(chatId: string): boolean {
  if (!besideRegent || chatId === FOCAL_CHAT_ID) return false;
  besideRegent(chatId);
  return true;
}

export function getOpenedFromRegent(): string | null {
  return openedFromRegent;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The chat opened from Regent's board, or null. */
export function useOpenedFromRegent(): string | null {
  return useSyncExternalStore(subscribe, getOpenedFromRegent, () => null);
}

// Track which chat is currently open in Regent's side Peek panel so the left
// thread board can highlight the active item without prop-drilling across trees.
let activePeekChatId: string | null = null;
const peekListeners = new Set<() => void>();

export function setRegentPeekChatId(chatId: string | null): void {
  if (activePeekChatId === chatId) return;
  activePeekChatId = chatId;
  peekListeners.forEach((listener) => listener());
}

function subscribePeek(listener: () => void): () => void {
  peekListeners.add(listener);
  return () => peekListeners.delete(listener);
}

export function useRegentPeekChatId(): string | null {
  return useSyncExternalStore(
    subscribePeek,
    () => activePeekChatId,
    () => null
  );
}

// Shared Regent console navigation state so the right panel ("Watching") can
// interactively filter the left thread board or switch to the Projects tab.
export type RegentLeftMode = 'threads' | 'projects';

export interface RegentConsoleNavState {
  leftMode: RegentLeftMode;
  projectFilter: string;
}

let consoleNav: RegentConsoleNavState = { leftMode: 'threads', projectFilter: '' };
const navListeners = new Set<() => void>();

function emitNav(): void {
  navListeners.forEach((listener) => listener());
}

export function setRegentLeftMode(leftMode: RegentLeftMode): void {
  if (consoleNav.leftMode === leftMode) return;
  consoleNav = { ...consoleNav, leftMode };
  emitNav();
}

export function setRegentConsoleProjectFilter(projectFilter: string): void {
  if (consoleNav.projectFilter === projectFilter && consoleNav.leftMode === 'threads') return;
  consoleNav = { leftMode: 'threads', projectFilter };
  emitNav();
}

function subscribeNav(listener: () => void): () => void {
  navListeners.add(listener);
  return () => navListeners.delete(listener);
}

export function useRegentConsoleNav(): RegentConsoleNavState {
  return useSyncExternalStore(
    subscribeNav,
    () => consoleNav,
    () => consoleNav
  );
}
