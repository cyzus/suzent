import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readdir, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { gzipSync } from 'node:zlib';
import { managePacks } from '../src/dictationPacks';

test('offline packs share VAD, reuse verified downloads and clean up on deletion or failure', async (t) => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'tinyasr-test-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const cache = path.join(root, 'cache');
  const base = 'https://example.org/';
  const archives = new Map<string, Buffer>();
  const files: Record<string, { size: number; sha256: string }> = {};
  for (const name of ['silero_vad.onnx', 'zh.tzf', 'en-es-it-pt.tzf']) {
    const bytes = gzipSync(name);
    archives.set(base + name + '.gz', bytes);
    files[name] = { size: name.length, sha256: createHash('sha256').update(bytes).digest('hex') };
  }
  await writeFile(path.join(root, 'models.json'), JSON.stringify({ base, files }));
  const request = t.mock.method(globalThis, 'fetch', async (url: string) =>
    new Response(Uint8Array.from(archives.get(url)!))
  );
  const run = (action: string, pack = '') => managePacks(root, cache, action, pack);
  assert.deepEqual(await run('packs'), []);
  await assert.rejects(run('download', '../other'));
  assert.equal(request.mock.callCount(), 0);
  assert.deepEqual(await run('download', 'zh'), ['zh']);
  assert.deepEqual(await run('download', 'en'), ['zh', 'en']);
  await run('download', 'zh');
  assert.equal(request.mock.callCount(), 3);
  assert.deepEqual(await run('delete', 'zh'), ['en']);
  assert.deepEqual(await run('delete', 'en'), []);
  assert.deepEqual(await readdir(cache), []);
  archives.set(base + 'silero_vad.onnx.gz', gzipSync('wrong'));
  await assert.rejects(run('download', 'en'), /checksum/);
  assert.deepEqual(await readdir(cache), []);
});
