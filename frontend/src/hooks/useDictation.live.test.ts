import { afterEach, describe, expect, it, vi } from 'vitest';
import { LiveDictation } from './useDictation';

class FakeSocket {
  static OPEN = 1;
  static last: FakeSocket;
  readyState = 1;
  binaryType = '';
  sent: unknown[] = [];
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    FakeSocket.last = this;
  }
  send(data: unknown) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  receive(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
}

afterEach(() => vi.unstubAllGlobals());

const start = (onText = vi.fn()) => {
  vi.stubGlobal('WebSocket', FakeSocket);
  const live = new LiveDictation(onText);
  return { live, socket: FakeSocket.last, onText };
};

describe('LiveDictation', () => {
  it('holds audio until the server is ready, then sends stop after it', async () => {
    const { live, socket } = start();
    expect(socket.url.toString()).toContain('/ws/dictate');
    live.send(new Int16Array([1, 2]));
    expect(socket.sent).toHaveLength(0);
    const done = live.stop();
    socket.receive({ type: 'ready' });
    expect(socket.sent).toHaveLength(2);
    expect(socket.sent[1]).toBe(JSON.stringify({ type: 'stop' }));
    socket.receive({ type: 'done', text: 'hello there' });
    await expect(done).resolves.toBe('hello there');
  });

  it('passes the text so far along while recording', () => {
    const { socket, onText } = start();
    socket.receive({ type: 'ready' });
    socket.receive({ type: 'text', text: 'hel' });
    socket.receive({ type: 'text', text: 'hello' });
    expect(onText).toHaveBeenLastCalledWith('hello');
  });

  it('resolves null when the session fails, so the clip can be sent whole', async () => {
    const { live, socket } = start();
    socket.receive({ type: 'ready' });
    const done = live.stop();
    socket.receive({ type: 'error', code: 'failed' });
    await expect(done).resolves.toBeNull();
    const { live: dropped, socket: closed } = start();
    closed.onclose?.();
    await expect(dropped.stop()).resolves.toBeNull();
  });
});
