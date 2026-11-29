import { afterEach, expect, it, vi } from 'vitest';
import { copyHostFilePath } from './api';

afterEach(() => vi.unstubAllGlobals());

it('copies the resolved host location for the open chat and mounts', async () => {
  const path = 'C:\\projects\\enoxian\\check.md';
  const fetch = vi.fn().mockResolvedValue(Response.json({ path }));
  const writeText = vi.fn();
  vi.stubGlobal('fetch', fetch);
  vi.stubGlobal('navigator', { clipboard: { writeText } });
  await copyHostFilePath('/workspace/check.md', 'chat', ['mount']);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
    path: '/workspace/check.md',
    chat_id: 'chat',
    volumes: ['mount'],
  });
  expect(writeText).toHaveBeenCalledWith(path);
});

it('keeps the clipboard intact if the host path cannot be resolved', async () => {
  const writeText = vi.fn();
  vi.stubGlobal('navigator', { clipboard: { writeText } });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
  await expect(copyHostFilePath('/workspace/missing.md', 'chat')).rejects.toThrow();
  expect(writeText).not.toHaveBeenCalled();
});
