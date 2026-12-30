import { afterEach, expect, it, vi } from 'vitest';
import { LocalDictation } from './localDictation';

class WorkerStub {
  postMessage = vi.fn();
  terminate = vi.fn();
  onmessage!: (event: { data: { type: string; text?: string } }) => void;
}

function start() {
  const worker = new WorkerStub();
  vi.stubGlobal(
    'Worker',
    class {
      constructor() {
        return worker;
      }
    }
  );
  vi.stubGlobal('document', { baseURI: 'https://localhost/' });
  const text = vi.fn();
  const error = vi.fn();
  const session = new LocalDictation('zh-Hans', text, error);
  return { worker, session, text, error };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('orders audio before stop and accepts revisions until finalization', async () => {
  const { worker, session, text } = start();
  const pcm = new Int16Array([1, 2]);
  session.send(pcm);
  worker.onmessage({ data: { type: 'text', text: '你' } });
  expect(text).toHaveBeenCalledWith('你');
  const result = session.stop();
  expect(worker.postMessage.mock.calls).toEqual([[{ language: 'zh-Hans' }], [pcm], ['stop']]);
  worker.onmessage({ data: { type: 'done', text: '你好' } });
  expect(await result).toBe('你好');
  expect(worker.terminate).toHaveBeenCalledOnce();
});

it('terminates a stalled worker even when it becomes ready after stop', async () => {
  vi.useFakeTimers();
  const { worker, session } = start();
  const result = session.stop();
  worker.onmessage({ data: { type: 'ready' } });
  vi.advanceTimersByTime(180000);
  expect(await result).toBeNull();
  expect(worker.terminate).toHaveBeenCalledOnce();
});

it('reports model errors and releases the worker', () => {
  const { worker, error } = start();
  worker.onmessage({ data: { type: 'error' } });
  expect(error).toHaveBeenCalledOnce();
  expect(worker.terminate).toHaveBeenCalledOnce();
});
