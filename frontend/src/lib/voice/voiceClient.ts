import { getWebSocketUrl } from '../api';
import { withAuthQuery } from '../authToken';
import { parseVoiceServerMessage, type VoiceServerMessage } from './types';

export interface VoiceClientCallbacks {
  onMessage?: (message: VoiceServerMessage) => void;
  onAudio?: (audio: ArrayBuffer) => void;
  onClose?: (unexpected: boolean) => void;
  onError?: () => void;
}

type WebSocketConstructor = new (url: string) => WebSocket;

export class VoiceClient {
  private socket: WebSocket | null = null;
  private ready = false;
  private stopping = false;

  constructor(
    private readonly callbacks: VoiceClientCallbacks = {},
    private readonly Socket: WebSocketConstructor = WebSocket
  ) {}

  /** ``projectId`` only places a new chat; an existing chat keeps its project. */
  connect(chatId: string | null, projectId: string | null = null): void {
    this.stopping = false;
    const url = getWebSocketUrl('/ws/voice');
    if (chatId) url.searchParams.set('chat_id', chatId);
    else if (projectId) url.searchParams.set('project_id', projectId);
    const socket = new this.Socket(withAuthQuery(url.toString()));
    socket.binaryType = 'arraybuffer';
    socket.onmessage = (event: MessageEvent<string | ArrayBuffer | Blob>) => {
      if (event.data instanceof ArrayBuffer) {
        if (this.ready) this.callbacks.onAudio?.(event.data);
        return;
      }
      if (typeof event.data !== 'string') return;
      const message = parseVoiceServerMessage(event.data);
      if (!message) return;
      if (message.type === 'ready') this.ready = true;
      if (
        message.type === 'closed' ||
        (message.type === 'voice_control' && message.action === 'hangup')
      ) {
        this.stopping = true;
      }
      this.callbacks.onMessage?.(message);
    };
    socket.onerror = () => this.callbacks.onError?.();
    socket.onclose = () => {
      const unexpected = !this.stopping;
      this.ready = false;
      this.socket = null;
      this.callbacks.onClose?.(unexpected);
    };
    this.socket = socket;
  }

  sendAudio(audio: Int16Array | ArrayBuffer): boolean {
    if (!this.ready || this.socket?.readyState !== WebSocket.OPEN) return false;
    const buffer = audio instanceof Int16Array ? audio.slice().buffer : audio;
    this.socket.send(buffer);
    return true;
  }

  interrupt(playedMs: number): void {
    this.sendJson({ type: 'interrupt', played_ms: Math.max(0, Math.round(playedMs)) });
  }

  /** Diagnostics for the server log (mic settings, echo gate stats). */
  sendInfo(info: Record<string, string | number | boolean | null>): void {
    this.sendJson({ type: 'client_info', info });
  }

  /** Enable or disable host-side ~1fps live screen watching + UI element tracking. */
  setScreenWatch(enabled: boolean, app?: string): void {
    this.sendJson({ type: 'screen_watch', enabled, ...(app ? { app } : {}) });
  }

  /** Notify the voice bridge of microphone mute state so the desktop overlay stays synchronized. */
  setMuted(muted: boolean): void {
    this.sendJson({ type: 'mute', muted: Boolean(muted) });
  }

  stop(): void {
    this.stopping = true;
    this.sendJson({ type: 'stop' });
    this.ready = false;
  }

  close(): void {
    this.stopping = true;
    this.ready = false;
    this.socket?.close();
    this.socket = null;
  }

  private sendJson(
    message:
      | { type: 'interrupt'; played_ms: number }
      | { type: 'stop' }
      | { type: 'mute'; muted: boolean }
      | { type: 'screen_watch'; enabled: boolean; app?: string }
      | { type: 'client_info'; info: Record<string, string | number | boolean | null> }
  ): void {
    if (!this.ready || this.socket?.readyState !== WebSocket.OPEN) return;
    this.socket.send(JSON.stringify(message));
  }
}
