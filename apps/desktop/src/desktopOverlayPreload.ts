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

export type OverlayControlAction =
  | 'stop'
  | 'close'
  | 'toggle_mute'
  | 'mute'
  | 'unmute'
  | 'hangup';

const VALID_CONTROL_ACTIONS = new Set<string>([
  'stop',
  'close',
  'toggle_mute',
  'mute',
  'unmute',
  'hangup',
]);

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
  sendControl: (action: OverlayControlAction): void => {
    if (typeof action === 'string' && VALID_CONTROL_ACTIONS.has(action)) {
      ipcRenderer.send('suzent:overlay-control', action);
    }
  },
  reportInteractiveState: (state: OverlayInteractiveReport): void => {
    ipcRenderer.send('suzent:overlay-interactive', state);
  },
});
