/**
 * Minimal sandboxed preload for the click-through desktop CUA overlay window.
 * Exposes only the one-way overlay command stream and idle notification.
 */

import { contextBridge, ipcRenderer } from 'electron';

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
});
