import { afterEach, expect, it, vi } from 'vitest';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
});

async function setup(stalled) {
  let release;
  const pending = new Promise((resolve) => {
    release = resolve;
  });
  const event = () => ({ addListener: vi.fn() });
  const api = {
    debugger: {
      attach: vi.fn(() => (stalled === 'attach' ? pending : Promise.resolve())),
      detach: vi.fn(async () => {}),
      sendCommand: vi.fn(async (_, method) => (method === 'Runtime.evaluate' ? pending : {})),
      onEvent: event(),
      onDetach: event(),
    },
    tabs: {
      get: vi.fn(async () => ({ url: 'https://example.com', title: 'Example' })),
      query: vi.fn(async () => []),
    },
    runtime: {
      onMessage: event(),
      onStartup: event(),
      getURL: (path) => 'chrome-extension://' + 'a'.repeat(32) + '/' + path,
      sendNativeMessage: vi.fn(async () => ({ url: 'ws://127.0.0.1:8000/ws/browser-extension' })),
    },
    storage: {
      local: {
        set: vi.fn(async () => {}),
        remove: vi.fn(async () => {}),
        get: vi.fn(async () => ({
          pairing: { url: 'ws://127.0.0.1:8000/ws/browser-extension', token: 'token' },
        })),
      },
    },
    action: { setBadgeText: vi.fn() },
    alarms: { create: vi.fn(), onAlarm: event() },
  };
  const sockets = [];
  class Socket {
    static OPEN = 1;
    static CONNECTING = 0;
    readyState = 1;
    sent = [];
    constructor() {
      sockets.push(this);
      queueMicrotask(() => this.onopen?.());
    }
    send(data) {
      const message = JSON.parse(data);
      this.sent.push(message);
      if (message.token === 'token')
        queueMicrotask(() => this.onmessage?.({ data: JSON.stringify({ type: 'ready' }) }));
    }
    close() {
      this.readyState = 3;
      this.onclose?.({ code: 1011 });
    }
    command(id, action, params = {}) {
      this.onmessage({ data: JSON.stringify({ id, action, params }) });
    }
  }
  vi.stubGlobal('chrome', api);
  vi.stubGlobal('WebSocket', Socket);
  vi.stubGlobal('navigator', { userAgent: 'Edg/123' });
  await import('../../../extensions/browser/worker.js');
  await vi.waitFor(() => expect(sockets).toHaveLength(1));
  return { api, sockets, release };
}

it.each(['evaluate', 'attach'])(
  'disconnect bypasses a stalled %s and reconnect starts a fresh queue',
  async (stalled) => {
    const { api, sockets, release } = await setup(stalled);
    const original = sockets[0];
    original.command(1, 'select', { id: 'tab-1' });
    await vi.waitFor(() => expect(api.debugger.attach).toHaveBeenCalled());
    if (stalled === 'evaluate') {
      await vi.waitFor(() => expect(original.sent.some((message) => message.id === 1)).toBe(true));
      original.command(2, 'cdp', { method: 'Runtime.evaluate' });
      await vi.waitFor(() =>
        expect(api.debugger.sendCommand).toHaveBeenCalledWith({ tabId: 1 }, 'Runtime.evaluate', {})
      );
    }
    original.close();
    await vi.waitFor(() => expect(api.debugger.detach).toHaveBeenCalledWith({ tabId: 1 }));
    api.alarms.onAlarm.addListener.mock.calls[0][0]();
    await vi.waitFor(() => expect(sockets).toHaveLength(2));
    sockets[1].command(3, 'tabs');
    await vi.waitFor(() => expect(sockets[1].sent.some((message) => message.id === 3)).toBe(true));
    release({});
    sockets[1].command(4, 'status');
    await vi.waitFor(() => expect(sockets[1].sent.some((message) => message.id === 4)).toBe(true));
    expect(sockets[1].sent.find((message) => message.id === 4).result.selected).toBe(false);
    expect(sockets[1].sent.some((message) => message.id === 1 || message.id === 2)).toBe(false);
    sockets[1].close();
  }
);

it('an explicit disconnect cancels a pending authenticated pairing', async () => {
  const { api, sockets } = await setup();
  const listener = api.runtime.onMessage.addListener.mock.calls[0][0];
  const pairing = new Promise((resolve) =>
    listener(
      { type: 'pair', origin: 'http://127.0.0.1:8000', token: 'a'.repeat(43) },
      { url: 'http://127.0.0.1:8000/browser/extension/connect' },
      resolve
    )
  );
  await vi.waitFor(() => expect(sockets).toHaveLength(2));
  await new Promise((resolve) =>
    listener({ type: 'disconnect' }, { url: api.runtime.getURL('popup.html') }, resolve)
  );
  sockets[1].onmessage({ data: JSON.stringify({ type: 'ready' }) });
  expect(await pairing).toEqual({ ok: false });
  expect(api.storage.local.set).not.toHaveBeenCalled();
  expect(api.storage.local.remove).toHaveBeenCalledWith('pairing');
  expect(sockets.every((socket) => socket.readyState === 3)).toBe(true);
});

it('switches badge between ON and LIVE and lets the popup release a tab without unpairing', async () => {
  const { api, sockets } = await setup();
  const socket = sockets[0];
  const listener = api.runtime.onMessage.addListener.mock.calls[0][0];

  expect(api.action.setBadgeText).toHaveBeenLastCalledWith({ text: 'ON' });

  socket.command(10, 'select', { id: 'tab-7' });
  await vi.waitFor(() => expect(socket.sent.some((message) => message.id === 10)).toBe(true));
  expect(api.action.setBadgeText).toHaveBeenCalledWith({ text: 'LIVE' });
  expect(api.action.setBadgeText).toHaveBeenCalledWith({ tabId: 7, text: 'LIVE' });

  const activeStatus = await new Promise((resolve) =>
    listener({ type: 'status' }, { url: api.runtime.getURL('popup.html') }, resolve)
  );
  expect(activeStatus).toEqual({
    connected: true,
    controlling: true,
    tab: { id: 'tab-7', title: 'Example', url: 'https://example.com' },
  });

  const releasedStatus = await new Promise((resolve) =>
    listener({ type: 'release' }, { url: api.runtime.getURL('popup.html') }, resolve)
  );
  expect(releasedStatus).toEqual({
    connected: true,
    controlling: false,
    tab: null,
  });
  expect(api.debugger.detach).toHaveBeenCalledWith({ tabId: 7 });
  expect(api.storage.local.remove).not.toHaveBeenCalled();
  expect(socket.readyState).toBe(1);
  expect(socket.sent).toContainEqual({ type: 'event', method: 'detached', params: {} });
  expect(api.action.setBadgeText).toHaveBeenCalledWith({ tabId: 7, text: '' });
  expect(api.action.setBadgeText).toHaveBeenLastCalledWith({ text: 'ON' });

  // Subsequent backend status and tab selection on the same paired socket must still succeed
  socket.command(11, 'status');
  await vi.waitFor(() => expect(socket.sent.some((message) => message.id === 11)).toBe(true));
  expect(socket.sent.find((message) => message.id === 11).result).toEqual({ selected: false });

  socket.command(12, 'select', { id: 'tab-9' });
  await vi.waitFor(() => expect(socket.sent.some((message) => message.id === 12)).toBe(true));
  expect(socket.sent.find((message) => message.id === 12).error).toBeUndefined();
  expect(api.debugger.attach).toHaveBeenCalledWith({ tabId: 9 }, '1.3');
  expect(api.action.setBadgeText).toHaveBeenCalledWith({ tabId: 9, text: 'LIVE' });
  socket.close();
});
