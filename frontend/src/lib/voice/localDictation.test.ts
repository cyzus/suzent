import { afterEach, expect, it, vi } from 'vitest';
import { LocalDictation } from './localDictation';

function start() {
  const invoke = vi.fn().mockResolvedValue(undefined);
  const off = vi.fn();
  const on = vi.fn().mockReturnValue(off);
  vi.stubGlobal('window', { suzentDesktop: { invoke, on } });
  const text = vi.fn();
  const error = vi.fn();
  const session = new LocalDictation('zh-Hans', text, error);
  const id = invoke.mock.calls[0][1].id;
  const receive = (type: string, value?: string) => on.mock.calls[0][1]({ type, text: value, id });
  return { session, invoke, receive, text, error, off };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('orders PCM before stop and accepts revisions until finalization', async () => {
  const { session, invoke, receive, text, off } = start();
  const pcm = new Int16Array([1, 2]);
  session.send(pcm);
  receive('text', '你');
  expect(text).toHaveBeenCalledWith('你');
  const result = session.stop();
  expect(invoke.mock.calls.map(([, args]) => args.action)).toEqual(['start', 'audio', 'stop']);
  expect(new Int16Array(invoke.mock.calls[1][1].pcm)).toEqual(pcm);
  receive('done', '你好');
  expect(await result).toBe('你好');
  expect(off).toHaveBeenCalledOnce();
});

it('terminates a stalled native session even when ready arrives after stop', async () => {
  vi.useFakeTimers();
  const { session, receive, invoke } = start();
  const result = session.stop();
  receive('ready');
  vi.advanceTimersByTime(180000);
  expect(await result).toBeNull();
  expect(invoke.mock.calls.at(-1)?.[1].action).toBe('cancel');
});

it('reports local errors once and ignores late results', () => {
  const { receive, error, text } = start();
  receive('error');
  receive('text', 'stale');
  expect(error).toHaveBeenCalledOnce();
  expect(text).not.toHaveBeenCalled();
});
