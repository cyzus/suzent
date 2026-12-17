/**
 * Minimal sandboxed preload for the click-through desktop CUA overlay window.
 * Exposes the overlay command stream, idle notification, interactive hit-box
 * reporting, and user-initiated stop/close control actions.
 */

import { contextBridge, ipcRenderer } from 'electron';

export interface OverlayInteractiveReport {
  hitRect: { x: number; y: number; width: number; height: number } | null;
  cardRect: { x: number; y: number; width: number; height: number } | null;
  dragging: boolean;
}

contextBridge.exposeInMainWorld('suzentOverlay', {
  onCommand: (listener: (payload: unknown) => void): (() => void) => {
    const handler = (_event: Electron.IpcRendererEvent, payload: unknown): void => {
      listener(payload);
    };
    ipcRenderer.on('suzent:overlay-command', handler);
    return () => {
      ipcRenderer.removeListener('suzent:overlay-command', handler);
    };
  },
  notifyIdle: (seq: number): void => {
    ipcRenderer.send('suzent:overlay-idle', seq);
  },
  sendControl: (action: 'stop' | 'close'): void => {
    if (action === 'stop' || action === 'close') {
      ipcRenderer.send('suzent:overlay-control', action);
    }
  },
  reportInteractiveState: (state: OverlayInteractiveReport): void => {
    ipcRenderer.send('suzent:overlay-interactive', state);
  },
});
