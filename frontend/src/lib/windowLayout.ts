function windowStorage(): Storage | undefined {
  try {
    return window.sessionStorage;
  } catch {
    // Browser privacy settings can disable storage for this origin.
    return undefined;
  }
}

export function readWindowLayout(): {
  chatId: string | null;
  secondary: boolean;
  sidebarOpen: boolean;
} {
  const requested = new URLSearchParams(window.location.search).get('openChat');
  const storage = windowStorage();
  const chatId = requested || storage?.getItem('suzent.chatWindow') || null;
  const saved = storage?.getItem('suzent.sidebarOpen');
  return {
    chatId,
    secondary: !!chatId,
    sidebarOpen: !requested && (saved == null ? !chatId : saved === 'true'),
  };
}

export function rememberSidebar(open: boolean): void {
  windowStorage()?.setItem('suzent.sidebarOpen', String(open));
}

export function rememberWindowChat(chatId: string): void {
  windowStorage()?.setItem('suzent.chatWindow', chatId);
}
