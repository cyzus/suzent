const STATUS_SIDEBAR_KEY = 'suzent.sidebar.statusOpen';

/** Whether chats open with the status sidebar beside them: yes, until the user closes it. */
export function readStatusSidebarOpen(): boolean {
  try {
    return window.localStorage.getItem(STATUS_SIDEBAR_KEY) !== 'false';
  } catch {
    return true;
  }
}

export function writeStatusSidebarOpen(open: boolean): void {
  try {
    window.localStorage.setItem(STATUS_SIDEBAR_KEY, String(open));
  } catch {
    // Remembering is a convenience; without storage chats open with the sidebar.
  }
}
